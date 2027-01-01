# F2PE-Options wire protocol (reverse-engineered)

This is the core reference: interfaces, framing, encryption/handshake, the
opcode table and reply formats. Sibling pages hold the deeper material:

| topic | page |
|---|---|
| Layout-tab blocks (`0x0d`/`0x0e`): key maps, knobs, Steam | [layout-blocks.md](layout-blocks.md) |
| Lighting table (`0x11`/`0x12`) and effect modes (`0x16`/`0x17`) | [lighting.md](lighting.md) |
| Flash transfer (`0x04`), `.skystar` container, firmware internals, hidden opcodes | [firmware.md](firmware.md) |
| Safety rules for live device work | [`AGENTS.md`](../AGENTS.md) |

Everything here was recovered offline from the USB captures in `captures/`
(USBPcap, Windows 11, F2PE 1CCF:1014), static analysis of
`F2PE-Options-V2.2.exe` and the decrypted firmware image (`work/flash_img.bin`)
(Ghidra project in `work/ghidra`), and live read-only probing (handshake + GET
queries only) of the real device. Claims were verified byte-for-byte against
the captured corpus unless marked live. See [reverse-engineering.md](reverse-engineering.md)
for the corpus, tooling and method.

## 1. Interfaces / endpoints

The controller exposes 3 HID interfaces. In **eAcloud mode** (VID:PID `1CCF:1014`,
bcdDevice 0x0200):

| Interface | Endpoints | Role |
|---|---|---|
| 0 | `0x84` IN (64B) | gamepad joystick report (Windows: 10-byte report id 1: 13 buttons + hat + X/Y/Z/Rz) |
| 1 | `0x03` OUT (64B) | HID descriptor 34 bytes; **unused by the app**; not bound by Linux usbhid ("couldn't find an input interrupt endpoint") |
| 2 | `0x81` IN (64B), `0x02` OUT (64B) | **the control channel**: all app writes go to EP `0x02`, all command/poll replies arrive on EP `0x81`. Report descriptor: usage page 0xFF00, usage 0x01, 64×8-bit input + output, **no report IDs** |

On Linux, interface 2 is bound by `hid-generic` and shows up as a hidraw node.
Interface 0 is another hidraw node (gamepad). Locate them by sysfs, not by
number:

```
for h in /sys/class/hidraw/hidraw*; do
  readlink -f $h/device; cat $h/device/uevent | grep -E 'HID_NAME|HID_PHYS'
  xxd $h/device/report_descriptor   # vendor channel starts 06 00 ff 09 01 a1 01 ...
done
```

The control node is the one whose report descriptor starts with
`06 00 ff 09 01 a1 01 19 01 29 40 15 00 26 ff 00 75 08 95 40 81 00 …`
(usage page 0xFF00, 64×8-bit). `find_vendor_hidraw_info()` matches this via
`is_vendor_descriptor()` — a 22-byte prefix test (`VENDOR_DESC_PREFIX` in
`f2pe/core.py`) that accepts both the eAcloud descriptor (`VENDOR_DESC`) and
the Steam one (`STEAM_VENDOR_DESC` below).

In **Keyboard & Mouse mode** and **Keyboard-only mode** the device re-enumerates
as `0E8F:1223` — both modes share this PID and are told apart only by the USB
product string: `F2PE keyboard&mouse mode` vs `F2PE keyboard mode` (confirmed by
a live Linux `lsusb`/sysfs test; the capture addr5 string "F2PE keyboard mode"
is Keyboard-only). In **Steam mode** it re-enumerates as a Sony DualShock 4
(`054C:05C4`) with two HID interfaces: interface 0 = DS4 gamepad (usage page 1,
usage 5) and **interface 1 = the vendor control channel** (`usage_page 0xFF00`,
`usage 0x01`, product "Sky Star") — the same protocol works there (handshake,
GET/SET verified live 2027-01-01). Its report descriptor is NOT byte-identical
to the eAcloud one: it repeats `15 00 26 ff 00 75 08 95 40` before the output
collection —
`06 00 ff 09 01 a1 01 19 01 29 40 15 00 26 ff 00 75 08 95 40 81 00 19 01 29 40 15 00 26 ff 00 75 08 95 40 91 00 c0`
(`STEAM_VENDOR_DESC` in `f2pe/core.py`). `is_vendor_descriptor()` matches both
descriptors by their common 22-byte prefix, so the same scan finds the vendor
node in either mode. Note the kernel quirk: `hid_playstation` also claims
`054C:05C4`, so a stock kernel exposes the Steam vendor hidraw only during a
~5 s doomed probe — see [troubleshooting.md](troubleshooting.md#steam-mode-hid_playstation-kills-the-vendor-hidraw)
for the workaround. The device reboots on every mode switch and after flashing.

## 2. Frame format (64 bytes, EP 0x02 / EP 0x81)

Every host→device write on EP 0x02 is a 64-byte frame:

```
offset  size  meaning
0       1     len = 2 + len(payload)          (# bytes covered by checksum: frame[1..len])
1       1     opcode
2       1     rand = rand() & 0xff            (thunk 0x67e8e; ignored by device except handshake echo)
3..len  N     payload (N = len-2, N <= 59)
len+1..62     zero padding
63      1     checksum = sum(frame[1 .. len]) & 0xff
```

* `rand` is the low byte of CRT `rand()`; it is not validated by the device
  (frames decrypt & validate with arbitrary values in the corpus), only the
  handshake pkt1 rand byte is echoed in the reply.
* `len` is 0x12 (18) for handshake pkt1, 3 for empty-payload commands, up to
  0x34..0x0b for flash chunks etc. Max payload 57 (flash chunks carry 52 data
  bytes + 5 header).
* The Windows app calls `hid_write(handle, buf, 0x41)` with a 65-byte
  buffer; since the interface has no report IDs the first byte is the report-ID
  placeholder and the wire payload is the 64-byte frame. On Linux hidraw the
  same convention applies: write **65 bytes** = `00` + frame (verified live);
  read returns the 64-byte frame without a report ID.

### Polling (opcode 0x10, plaintext)

The app polls continuously (captured ~60 Hz; Windows ~10 ms):

```
0e 10 <seq> 67 65 74 20 6b 65 79 20 64 61 74 61 00 ...
   ^op ^seq "get key data"
```
`len = 0x0e = 14`, payload = 11 bytes `seq + "get key data"` (12 bytes incl. seq; no NUL needed... captured bytes are `seq 'get key data'` = 12 bytes).
checksum = (0x10 + seq + 0x63) & 0xff = (seq + 0x73) & 0xff.

Reply on EP 0x81 (plaintext, 64 bytes): `0d 10 <seq> <constant body...> 99`
e.g. `0d 10 16 00000000000000 0312035b5e5ac4985fac3d5f6073aa3443c9bf0de0cbff40721fb812615e9799c1d60d3da151b527ee3a6d212bda13e0855e911033 99`.
This reply is the *button/key state* refresh and is ignored by the config UI
logic. Opcode 0x10 is the only command that is NOT encrypted (both directions):
`FUN_140003310` skips `FUN_140001c00/FUN_140001c50` when opcode == 0x10.

Verified: 5001/5001 poll requests, 148/148 config writes (incl. 6 handshake pkt1),
1124/1124 flash-session writes have valid checksums.

## 3. Encryption

* **Kstatic** (hardcoded, used everywhere): `07080c4336575936200c090000000000`
  (from the stack immediates 0x430c0807, 0x36595736, 0x0c20, 9 in the
  handshake function; same key decrypts the `.skystar` file).
* **AES-128-ECB** (pure-python implementation in `f2pe/aes.py`; S-box at
  `0x14006a700`, inv S-box `0x14006a800`, round keys `0x14006a900`/`0x14006a9a0`,
  key expansion `FUN_1400011f0`, block encrypt `FUN_140001870`, ECB encrypt
  `FUN_140001c00`, ECB decrypt `FUN_140001c50`).
* **Handshake** (`FUN_140002670`): every time the device enumerates the app sends

  pkt1 (plaintext, 64 B): `12 01 <rand> <R:16> 00...00 <checksum@63>`
  (`len = 0x12`, payload 16 bytes = `R` at frame[3:19], checksum covers bytes 1..18)

  **Session key** `C = AES-128-ECB-encrypt(R, Kstatic)` — the device derives the
  same key from R; the app installs C as its AES key ("secure" key = ciphertext
  of R under Kstatic).

  The device replies on EP 0x81 with a 64-byte **encrypted** frame under C, same
  layout as requests: `[len][opcode][rand_echo][payload: len-2 bytes][..][checksum@63]`
  (`rand_echo` repeats frame[2] of the request, `len=2` means empty payload).
  Decrypted pkt1 reply: `02 01 06 ...` → `len=2, op=0x01, rand_echo=0x06`, empty
  payload, checksum 0x07 (bytes after len+1 are residual plaintext and must be
  ignored). The app does NOT check any reply payload for pkt1 beyond the ack.

  pkt2 (encrypted under C): plaintext `02 02 <rand>` (len=2, payload empty);
  its reply is `len=28, op=0x02, rand_echo`, payload = ASCII device version:
  `53 53 31 30 31 30 5f 53 56 31 5f 56 32 34 5f 52 43 5f 32 30 32 35 30 31 32 34`
  = `SS1010_SV1_V24_RC_20250124`.

  Then the app sends an **info query burst** (each encrypted under C):
  - `06` (empty), `0b` (empty), `0e` ×3 (payload `01`, `02`, `03`), `12` ×5
    (payload `00`..`04`), `15`, `16`, `18` (empty payloads). These are GETs; the
    device answers on EP 0x81 with the state blobs (encrypted under C).

  pkt1 and pkt2 are each sent **twice** at startup (identical R, identical C).

  Session keys recovered from the captures:

  | capture addr | wall time | R | C |
  |---|---|---|---|
  | 2 | config-merged t=9.062 | `fd41aac4a7da6062cca87ac4d447b7fe` | `d8ee9ab15d061e62a12d877f833e6100` |
  | 5 (0E8F:1223 K&M) | t=2714.717 | `0121690a6a6e2a0ecd3e109aab5ec18f` | `65fec67fa64881f78dd86950948d05f2` |
  | 6 (back in eAcloud) | t=4393.062 | `7331e9dae793ca5e23c3c603aa0f8620` | `27989ca358637b9e58b3cb800a356d57` |
  | 7 (post-flash reboot, flash.pcapng t=52.008) | — | `be50adcd735b4709e3ea45527ef6c51e` | `da90465e6c973dc9aad683a7798b8ad9` |

* All non-poll, non-pkt1 frames (requests and replies) are a full 64-byte
  AES-ECB block under the current session key C.

## 4. Command opcodes (host → device on EP 0x02)

Decoded from `work/decrypted_config.txt` and the action log
(`captures/action-log-merged.txt`). "payload" is the decrypted frame[3:len+1].
Multi-byte integers are big-endian unless noted.

| op | dir | payload (len) | meaning |
|---|---|---|---|
| 0x10 | poll | seq + "get key data" (12) | plaintext key state poll; reply payload is 11 bytes from state 0x20001814: bytes 0..6 = BT-A, BT-B, BT-C, BT-D, FX-L, FX-R, Start (0/1), bytes 7..8 = raw left QEI 16-bit BE (high byte has metadata bits 0x02/0x03, low byte count), bytes 9..10 = raw right QEI 16-bit BE (live-verified 2027-01-02; see [firmware.md](firmware.md#input-path-and-poll-0x10)) |
| 0x01 | handshake pkt1 reply | — | device → host after pkt1 (encrypted under C) |
| 0x02 | GET | empty (0) | handshake pkt2 & **version query**: firmware handler copies the version string → reply payload 26 B ASCII `SS1010_SV1_V24_RC_20250124` (captured; sent 2× at connect). The static firmware pointer 0x4400 does not resolve to the string (see [firmware.md](firmware.md)). |
| 0x06 | GET/SET | 1 byte `00` = GET; 14 bytes = full config state push | **Global config state** (SET built by FUN_140004620 from dev fields; widget→field mapping from FUN_14001edf0 / FUN_14001ef10 / FUN_140027c20 / FUN_140027aa0, dump `work/dump_stateui.out`): [0]=01 const (GET reply 00); [1]=dev+0x31 `checkBoxBulbs` ("Bulbs Effect"); [2]=dev+0x32 `spinBoxBrightness` 0..100; [3]=dev+0x33 `comboBoxReverseDelay` → `1<<index` (index 0..5 = 1/2/4/8/16/32 ms); [4]=dev+0x34 `checkBoxHidSupport` (**purpose resolved & live-verified 2027-01-02**: enables the eAcloud interface-1 HID OUT endpoint `0x03` handler (USBD EP slot 4) so a host/accessory can send a **22-byte** output report that directly drives the LEDs; keyboard/K&M descriptors have no EP 0x03 and Steam skips it, so live toggling there shows no observable effect — see [firmware.md](firmware.md#hid-support-byte-cfg0x09--purpose-resolved)); [5]=dev+0x35 `spinBoxDebounceTime` (ms); [6]=dev+0x234 `comboBoxSteamReverseDelay` → `1<<index`; [7..8]=dev+0x232 `lineEditKeyboardHoldTime` BE u16 ms; [9..10]=dev+0x236 `lineEditSteamHoldTime` BE u16 ms; [11]=dev+0x23a `comboBoxQeiInterval` **sensitivity** 0..3 (Default/1/2/3); [12]=dev+0x23b `comboBoxKbDebounce` **KD = knob/QEI debounce** (legacy object-name misnomer; comparator is `FUN_00003f60`'s minimum tick gap between accepted QEI transitions) combo index + 3 (Default=0x03, 4ms=0x04, 5ms=0x05); [13]=dev+0x23c `checkBoxDelayFrFxStart` (FX-R+FX-L+START anti-accidental touch). Typical payload `01 01 64 08 01 0d 08 00 c8 00 c8 00 04 01`; live GET `00 01 64 08 01 0d 08 00 c8 00 c8 00 03 01` = bulbs on, brightness 100, reverse delay 8 ms, HID support on, debounce 13, steam reverse 8 ms, keyboard hold 200, steam hold 200, sensitivity Default, KD Default, anti-touch on. Parsed by `f2pe.parse_state` / built by `build_state`. |
| 0x0b | GET | 1 byte `00` | **current mode** → reply 1 byte: `00` eAcloud (captured), `03` Steam (live 2027-01-01); 01/02 = K&M/Keyboard (not observed) |
| 0x0c | SET | 1 byte | **mode select** (FUN_1400044b0; caller FUN_140027d90 = `BtnChangeModeBtn` click slot reads combo `ui+0x5a8` currentIndex → `dev+0x30` → 0x0c). Combo items in retranslateUi FUN_140028470: `0="eAcloud Layout"`, `1="Keyboard & Mouse Layout"`, `2="Keyboard Layout"`, `3="Steam Layout"`. So `00`=eAcloud, `01`=Keyboard&Mouse (captured 14:59:28 on addr2, 15:27:26 `00` back on addr5), `02`=Keyboard-only, `03`=Steam (not captured; device re-enumerates). |
| 0x0d | SET | 50 bytes = `[tab 01][A 16][C 32][B 1]` | **layout-tab write** (FUN_140003980). `tab` = dev+0x1b: 1 = K&M (tabKeyboardMouse), 2 = Keyboard-only (tabKeyboard), 3 = Steam (tabSteam). Field sources: tab1 A=dev+0x37..0x46, C=dev+0x57..0x76, B=dev+0x77; tab2 A=dev+0x47..0x56, C=dev+0x78..0x97, B=dev+0x98; tab3 A=dev+0x99..0xa8 (16 B only, no C/B). Full field map in [layout-blocks.md](layout-blocks.md). All 7 captured 0x0d writes are tab 1: A=`1d 09 0d 0e 06 10 28 00 00 01 00 ff ff ff 07 09`, C=`00×21 8a5827de3465c380b7cb95`, B=`86` (C+B tail = the 12-byte token echoed from the GET 0x0e 01 reply). |
| 0x0e | GET | 1 byte `01`,`02`,`03` | read layout-tab block (same layout as 0x0d payload): 01 = K&M tab, 02 = Keyboard-only tab, 03 = Steam tab → reply payload 50 / 50 / 17 bytes (see §5, [layout-blocks.md](layout-blocks.md)). Parsed by FUN_140002670 at connect (initial sync) into dev+0x37..0xa8. |
| 0x0f | SET | 1 byte | **restore defaults for a layout tab** (FUN_140003670 sends dev+0x1b): 1 = K&M tab (UI button `BtnDefaultKeyMouse`), 2 = Keyboard-only (`BtnDefaultOnlyKey`), 3 = Steam (`BtnDefaultKeyPS4`), `ff` = lighting defaults (UI `SetRgbDefault`, also sets dev+0x1c=1). Handler FUN_14001e660. Captured: `ff` at 15:35:47 followed by GET burst. After ack the app re-handshakes (FUN_140002670). |
| 0x11 | SET | 49 bytes ×5 frames (`00`..`04` + 12 LE floats) | **lighting table** (FUN_140003b90, caller FUN_140027490 = swatch click handler): 5-frame burst, sub-index 0..4 then 12 floats = 4 HSV triples (hue degrees 0..360, sat 0..1, val 0..1). Each swatch click re-sends all 5 subs. See [lighting.md](lighting.md). |
| 0x12 | GET | 1 byte `00`..`04` | 5-item read burst → reply payload = 49 bytes `[sub 0..4][12 LE floats]` (lighting table, [lighting.md](lighting.md)). Parsed by FUN_140002670 into dev+0xec + sub*48 (5×4 HSV triples). |
| 0x14 | SET | 4 bytes = `<u16 BE id><u16 BE value>` | **Breath Down Time** (ms, Bulbs Effect time): app `lineEditBreathDownTime` (@ui+0x628, default text `200`) → slot `0x140027e00` parses the text base 10 → dev+0x210, then `FUN_1400034d0` sends id (dev+0x20e, `0x0008`) + value (dev+0x210, u16 BE). Captured: `00 08 00fa` (250), `00 08 01f4` (500) — action 2.10 edit 500→250→500 at 14:32:21/26 is this field. The widget is enabled/disabled by the Bulbs Effect checkbox (`checkBoxBulbs` @ui+0x5c8, `0x06` payload[1]). Firmware stores id at cfg+0x15e and value at cfg+0x160 (native u16); both are consumed by the lighting engines as fade ramp divisors (see [firmware.md](firmware.md#5-lighting-engines-breath-down-time-gradient-pairing)). |
| 0x15 | GET | empty | **Breath Down Time** read → 4 bytes `00 08 <u16 BE value>`: edit-field id (dev+0x20e) + value in ms (dev+0x210); live 2027-01-01 = `00 08 01 f4` (500 ms) |
| 0x16 | GET | empty | **lighting-effect modes** → 4 bytes `[b0 b1 b2 b3]`, equal to last 0x17 SET payload; defaults `00 01 02 00` (enum in [lighting.md](lighting.md)) |
| 0x17 | SET | 4 bytes `[b0 b1 b2 b3]` | **lighting-effect modes**, one byte per Light-setup combo (UI→dev via FUN_14001efb0 reading combo currentIndex); enum + verified writes in [lighting.md](lighting.md) |
| 0x18 | GET | empty | query (30-byte block; firmware details in [firmware.md](firmware.md)) |
| 0x04 | FLASH | `[type][offset u32 LE][data]` | firmware transfer, see [firmware.md](firmware.md) |
| 0x09 | GET (hidden) | empty | **bootloader version string** — firmware handler identical to 0x02 but copies the RAM string at 0x20001998. Never sent by the app; **live 2026-12-31 → 31 B ASCII `SS900_FPS_BOOT_V001_RC_20230424`** |
| 0x0a | FLASH (hidden) | `[type][offset u32 LE][data]` | **flash writer for the bootloader region (flash 0x0..0x3000)**, same type1/2/3/4 state machine as 0x04. Never sent by the app — **never send** ([firmware.md](firmware.md)) |
| 0x13 | SET (hidden) | ≥ 3 bytes | hidden timer/state-machine trigger: state@0x20001714+0x980=1, u16@+0x981 = frame[3..4], u8@+0x983 = frame[5], u32@+0x984 = 500. Write-only/dead in this firmware build; never sent by the app |
| 0x19 | SET (hidden) | 24 B + 6 B | hidden SET twin of 0x18: memcpy 0x18 B → 0x20002350 (cfg+0x164); u32 → cfg+0x17c; u16 → cfg+0x180; then FUN_00001698 / FUN_0000a26c(1). The 6 floats have no reader; cfg+0x17c (default 40) and cfg+0x17e (240) drive the Start-button sequence fade in FUN_000058a4; cfg+0x180 is write-only. Never sent by the app |
| 0x08/0x05/0x03/0x07/0x1a+ | — | — | TBB default → error reply `03 05 <rand> 01` (op 0x05) |

Full decrypted listing: `work/decrypted_config.txt` (148 frames) and
`work/decrypted_flash.txt` (1124 frames).

## 5. Device replies (EP 0x81) and GET state

Every request gets exactly one 64-byte reply on EP 0x81 (poll replies are
plaintext `0d 10 <seq> ... 99`; everything else is AES-ECB under C). Reply
frame: `[len][opcode][rand_echo][payload len-2][checksum@63]`.
`tools/decrypt_replies.py <pcapng> <out>` produces the paired request/reply
listing (`work/replies_config.txt`, `work/replies_config2.txt`), verified 100%
(`OK` for every reply).

**Acks for SETs** (payload empty unless noted):

| request op | reply |
|---|---|
| 0x06 SET (14-byte payload) | `len=3, op=0x06, payload=01` |
| 0x0c, 0x14, 0x17, 0x0d, 0x11 | `len=2, op=<same>, payload empty` |
| 0x0f (restore defaults) | `len=2, op=0x0f, payload empty` |

**GET replies** (captured at the startup query burst, addr2 t=9.08–9.16):

| request | reply payload |
|---|---|
| `0x06` (empty) | 14 bytes = full config state: `00 01 2d 08 01 06 08 00 c8 00 c8 00 04 01` (brightness=0x2d, debounce=0x06 at the time; leading byte `00` here vs `01` in the SET version of the same 14 bytes) |
| `0x0b` | 1 byte: current mode (`00` eAcloud, `03` Steam live) |
| `0x0e 01` | 50 bytes (`[tab 01][A16][C32][B1]`, same layout as 0x0d SET payload): `01 07 09 0d 0e 06 10 28 00 00 01 00 ff ff ff 07 09 00×21` + 12-byte tail. K&M layout tab. Observed A[0] = 0x07 at start and after K&M reboot (14:59:12), 0x1d after reboot back to eAcloud (15:27:10) and on the live device, identical to the 0x0d SET value. **The 12-byte tail is not state or random**: the firmware never writes it; it is the stale tail of the 64-byte reply buffer (`0x20003a34+0x29..+0x34`) left over from the previous AES-ECB-encrypted reply (live-verified 2027-01-01: token N+1 == raw ciphertext reply N at offsets 0x29..0x35). `0x0d` ignores it on tab 1. |
| `0x0e 02` | 50 bytes: `02` + A16 `07 09 0d 0e 06 10 28 1a 14 13 12 ff ff 00 01 00` + 33 zero bytes (tail bytes are written by 0x0d tab 2, so unlike tab 1 the full 33-byte C+B block is real payload and returned). Keyboard layout tab. |
| `0x0e 03` | 17 bytes: `03 00 01 02 03 04 05 0b 00 00 1e 1e 00 00 1f 1f 00`. Steam layout tab. |
| `0x12 00..04` | 49 bytes each = `[sub][12 LE floats]` (lighting table, defaults e.g. `00 d3d23242 cdcc4c3e 0000803f …`) |
| `0x15` | 4 bytes `00 08 01 f4` = edit-field id 0x0008, value 500 = Breath Down Time ms (matches the 0x14 SET payload) |
| `0x16` | 4 bytes = lighting-effect modes `[fonts, buttons, side, center]` (same as 0x17 SET payload): startup `01 01 03 01` (Open/Animation/GCB/Breathing); after restore-default and on live device `00 01 02 00` (Close/Animation/Gradient color/Solid color) |
| `0x18` | 30 bytes: `00000000 0000803f 0000803f 0000f042 0000803f 0000803f 2800 f000 6400` |

Notes:
- The query burst order after handshake: `06`, `0b`, `0e 01`, `0e 02`, `0e 03`,
  `12 00`..`12 04`, `15`, `16`, `18` (13 GETs). The app sends each once per
  connect.
- GET request frames: `0x06` and `0x0b` carry a single `0x00` payload byte
  (`[03][op][rand][00]`, len=3); `0x15`, `0x16` and `0x18` carry an empty payload
  (`[02][op][rand]`, len=2). Seen in the corpus and the 2027-01-01 live capture.
- Warning: replies longer than `len+1` contain uninitialised/residual plaintext
  (the API only reads `len` bytes); ignore everything after the payload.
