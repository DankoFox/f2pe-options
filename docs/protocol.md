# F2PE-Options wire protocol (reverse-engineered)

Everything here was recovered offline from the USB captures in `captures/`
(USBPcap, Windows 11, F2PE 1CCF:1014), static analysis of
`F2PE-Options-V2.2.exe` and the decrypted firmware image (`work/flash_img.bin`)
(Ghidra project in `work/ghidra`), and live read-only probing (handshake + GET
queries only) of the real device. Claims were verified byte-for-byte against
the captured corpus unless marked live.

## 1. Interfaces / endpoints

The controller exposes 3 HID interfaces. In **eAcloud mode** (VID:PID `1CCF:1014`,
bcdDevice 0x0200):

| Interface | Endpoints | Role |
|---|---|---|
| 0 | `0x84` IN (64B) | gamepad joystick report (Windows: 10-byte report id 1: 13 buttons + hat + X/Y/Z/Rz) |
| 1 | `0x03` OUT (64B) | HID descriptor 34 bytes; **unused by the app**; not bound by Linux usbhid ("couldn't find an input interrupt endpoint") |
| 2 | `0x81` IN (64B), `0x02` OUT (64B) | **the control channel**: all app writes go to EP `0x02`, all command/poll replies arrive on EP `0x81`. Report descriptor: usage page 0xFF00, usage 0x01, 64×8-bit input + output, **no report IDs** |

On Linux, interface 2 is bound by `hid-generic` and shows up as a hidraw node
(`hidraw6` at time of writing). Interface 0 is another hidraw node (`hidraw1`,
gamepad). Locate them by sysfs, not by number:

```
for h in /sys/class/hidraw/hidraw*; do
  readlink -f $h/device; cat $h/device/uevent | grep -E 'HID_NAME|HID_PHYS'
  xxd $h/device/report_descriptor   # vendor channel starts 06 00 ff 09 01 a1 01 ...
done
```

The control node is the one whose report descriptor is
`06 00 ff 09 01 a1 01 19 01 29 40 15 00 26 ff 00 75 08 95 40 81 00 19 01 29 40 91 00 c0`.

In **Keyboard & Mouse mode** and **Keyboard-only mode** the device re-enumerates
as `0E8F:1223` — both modes share this PID and are told apart only by the USB
product string: `F2PE keyboard&mouse mode` vs `F2PE keyboard mode` (confirmed by
a live Linux `lsusb`/sysfs test; the capture addr5 string "F2PE keyboard mode"
is Keyboard-only). The earlier "1224" in README line 18 is wrong. It reboots on
mode switch and after flashing.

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
* Wyrm: the Windows app calls `hid_write(handle, buf, 0x41)` with a 65-byte
  buffer; since the interface has no report IDs the first byte is the report-ID
  placeholder and the wire payload is the 64-byte frame. On Linux hidraw the
  same convention applies: write **65 bytes** = `00` + frame (verified: see
  `tools/probe_device.py`); read returns the 64-byte frame without a report ID.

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
* **AES-128-ECB** (pure-python implementation in `tools/aes.py`; S-box at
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
| 0x10 | poll | seq + "get key data" (12) | plaintext key state poll |
| 0x01 | handshake pkt1 reply | — | device → host after pkt1 (encrypted under C) |
| 0x02 | GET | empty (0) | handshake pkt2 & **version query**: firmware handler copies the version string → reply payload 26 B ASCII `SS1010_SV1_V24_RC_20250124` (captured; sent 2× at connect). The static firmware pointer 0x4400 does not resolve to the string (see §4e). |
| 0x06 | GET/SET | 1 byte `00` = GET; 14 bytes = full config state push | **Global config state** (SET built by FUN_140004620 from dev fields; widget→field mapping from FUN_14001edf0 / FUN_14001ef10 / FUN_140027c20 / FUN_140027aa0, dump `work/dump_stateui.out`): [0]=01 const (GET reply 00); [1]=dev+0x31 `checkBoxBulbs` ("Bulbs Effect"); [2]=dev+0x32 `spinBoxBrightness` 0..100; [3]=dev+0x33 `comboBoxReverseDelay` → `1<<index` (index 0..5 = 1/2/4/8/16/32 ms); [4]=dev+0x34 `checkBoxHidSupport`; [5]=dev+0x35 `spinBoxDebounceTime` (ms); [6]=dev+0x234 `comboBoxSteamReverseDelay` → `1<<index`; [7..8]=dev+0x232 `lineEditKeyboardHoldTime` BE u16 ms; [9..10]=dev+0x236 `lineEditSteamHoldTime` BE u16 ms; [11]=dev+0x23a `comboBoxQeiInterval` **sensitivity** 0..3 (Default/1/2/3); [12]=dev+0x23b `comboBoxKbDebounce` **KD** combo index + 3 (Default=0x03, 4ms=0x04, 5ms=0x05); [13]=dev+0x23c `checkBoxDelayFrFxStart` (FX-R+FX-L+START anti-accidental touch). Typical payload `01 01 64 08 01 0d 08 00 c8 00 c8 00 04 01`; live GET `00 01 64 08 01 0d 08 00 c8 00 c8 00 03 01` = bulbs on, brightness 100, reverse delay 8 ms, HID support on, debounce 13, steam reverse 8 ms, keyboard hold 200, steam hold 200, sensitivity Default, KD Default, anti-touch on. Parsed by `f2pe.parse_state` / built by `build_state`. |
| 0x0b | GET | 1 byte `00` | query → reply 1 byte `00` |
| 0x0c | SET | 1 byte | **mode select** (FUN_1400044b0; caller FUN_140027d90 = `BtnChangeModeBtn` click slot reads combo `ui+0x5a8` currentIndex → `dev+0x30` → 0x0c). Combo items in retranslateUi FUN_140028470: `0="eAcloud Layout"`, `1="Keyboard & Mouse Layout"`, `2="Keyboard Layout"`, `3="Steam Layout"`. So `00`=eAcloud, `01`=Keyboard&Mouse (captured 14:59:28 on addr2, 15:27:26 `00` back on addr5), `02`=Keyboard-only, `03`=Steam (not captured; device re-enumerates). |
| 0x0d | SET | 50 bytes = `[tab 01][A 16][C 32][B 1]` | **layout-tab write** (FUN_140003980). `tab` = dev+0x1b: 1 = K&M (tabKeyboardMouse), 2 = Keyboard-only (tabKeyboard), 3 = Steam (tabSteam). Field sources: tab1 A=dev+0x37..0x46, C=dev+0x57..0x76, B=dev+0x77; tab2 A=dev+0x47..0x56, C=dev+0x78..0x97, B=dev+0x98; tab3 A=dev+0x99..0xa8 (16 B only, no C/B). Full field map in §4c. All 7 captured 0x0d writes are tab 1: A=`1d 09 0d 0e 06 10 28 00 00 01 00 ff ff ff 07 09`, C=`00×21 8a5827de3465c380b7cb95`, B=`86` (C+B tail = the 12-byte token echoed from the GET 0x0e 01 reply, see §4c). |
| 0x0e | GET | 1 byte `01`,`02`,`03` | read layout-tab block (same layout as 0x0d payload): 01 = K&M tab, 02 = Keyboard-only tab, 03 = Steam tab → reply payload 50 / 50 / 17 bytes (see §4b, §4c). Parsed by FUN_140002670 at connect (initial sync) into dev+0x37..0xa8. |
| 0x0f | SET | 1 byte | **restore defaults for a layout tab** (FUN_140003670 sends dev+0x1b): 1 = K&M tab (UI button `BtnDefaultKeyMouse`), 2 = Keyboard-only (`BtnDefaultOnlyKey`), 3 = Steam (`BtnDefaultKeyPS4`), `ff` = lighting defaults (UI `SetRgbDefault`, also sets dev+0x1c=1). Handler FUN_14001e660. Captured: `ff` at 15:35:47 followed by GET burst. After ack the app re-handshakes (FUN_140002670). |
| 0x11 | SET | 49 bytes ×5 frames (`00`..`04` + 12 LE floats) | **lighting table** (FUN_140003b90, caller FUN_140027490 = swatch click handler): 5-frame burst, sub-index 0..4 then 12 floats = 4 HSV triples (hue degrees 0..360, sat 0..1, val 0..1). Each swatch click re-sends all 5 subs. Used by `f2pe.py lighting-set`; see §4d. |
| 0x12 | GET | 1 byte `00`..`04` | 5-item read burst → reply payload = 49 bytes `[sub 0..4][12 LE floats]` (lighting table, §4d). Parsed by FUN_140002670 into dev+0xec + sub*48 (5×4 HSV triples). |
| 0x14 | SET | 4 bytes `00 08 <u16 BE value>` | numeric edit field (e.g. `0008 00fa`=250, `0008 01f4`=500); action 2.10 edit 500→250→500 at 14:32:21/26 |
| 0x15 | GET | empty | query |
| 0x16 | GET | empty | **lighting-effect modes** → 4 bytes `[b0 b1 b2 b3]`, equal to last 0x17 SET payload; defaults `00 01 02 00` |
| 0x17 | SET | 4 bytes `[b0 b1 b2 b3]` | **lighting-effect modes**, one byte per Light-setup combo (UI→dev via FUN_14001efb0 reading combo currentIndex): b0 fonts-light effect (0=Close, 1=Open); b1 buttons/START-light effect (0=Solid color, 1=Animation effects); b2 side-light effect (0=Solid color, 1=Solid color breathing effect, 2=Gradient color, 3=Gradient color breathing effect); b3 center-light effect (0=Solid color, 1=Breathing effect). Defaults after restore `00 01 02 00` (fonts Close, buttons Animation, side Gradient color, center Solid color) = live device GET 0x16. Verified against writes t=1204.212 (fonts→Close), 1902.608 (side→2), 2043.388 (buttons→0), 2053.394 (fonts→1), 2099.349 (side→2), 2109.305 (side→1), 2119.237 (side→0), 2137.932 (center→0). |
| 0x18 | GET | empty | query |
| 0x04 | FLASH | `[type][offset u32 LE][data]` | firmware transfer, see §5 |
| 0x09 | GET (hidden) | empty | **bootloader version string** — firmware handler identical to 0x02 but copies the RAM string at 0x20001998. Never sent by the app; **live 2026-12-31 → 31 B ASCII `SS900_FPS_BOOT_V001_RC_20230424`** |
| 0x0a | FLASH (hidden) | `[type][offset u32 LE][data]` | **flash writer for the bootloader region (flash 0x0..0x3000)**, same type1/2/3/4 state machine as 0x04. Never sent by the app — **never send** (§4e) |
| 0x13 | SET (hidden) | ≥ 3 bytes | hidden timer/state-machine trigger: state@0x20001714+0x980=1, u16@+0x981 = frame[3..4], u8@+0x983 = frame[5], u32@+0x984 = 500. Semantics unknown; never sent by the app |
| 0x19 | SET (hidden) | 24 B + 6 B | hidden SET twin of 0x18: memcpy 0x18 B → 0x20002350; u32 → cfg+0x140; u16 → cfg+0x144; then FUN_00001698 / FUN_0000a26c(1). Never sent by the app |
| 0x08/0x05/0x03/0x07/0x1a+ | — | — | TBB default → error reply `03 05 <rand> 01` (op 0x05) |

Timeline of the config capture (wall clock, config-merged t=0 at 14:14:14.67):

- 14:14:23 connect handshake + query burst
- 14:16–14:23 UI exploration before BATCH1 (op 0x06 dumps, op 0x0c)
- 14:29:23 brightness 45→100 → op 0x06 (14:29:25, payload[2]=0x64)
- 14:29:49 debounce 6→13 → op 0x06 (payload[5]=0x0d)
- 14:31:57..14:32:17 checkbox toggles → op 0x06 toggling payload[4], [1], [13]
- 14:32:21 edit 500→250 → op 0x14 `00 08 00 fa`; 14:32:26 → `00 08 01 f4`
- 14:34:18 fonts light Close → op 0x17 `00 01 03 01`
- 14:45:57..14:46:06 lighting mode ops
- 14:46:55..14:51:29 combo walks (sensitivity/KD) → op 0x06 bursts
- 14:59:28 mode switch to K&M → op 0x0c `01` on addr2, device reboots → addr5 (0E8F:1223)
- 15:00:31..15:12:49 knob-map writes → op 0x0d (7 writes)
- 15:27:26 switch back to eAcloud → op 0x0c `00` on addr5; reboot → addr6 (1CCF:1014)
- 15:34:37..15:35:38 light colors → op 0x11 5-frame bursts (6 colors = 30 writes)
- 15:35:47 restore default → op 0x0f `ff`, op 0x06
- 15:41:10..15:41:20 flash → 1109 op 0x04 frames on addr6, then reboot → addr7

Full decrypted listing: `work/decrypted_config.txt` (148 frames) and
`work/decrypted_flash.txt` (1124 frames).

## 4b. Device replies (EP 0x81) and GET state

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
| `0x0b` | 1 byte `00` |
| `0x0e 01` | 50 bytes (`[tab 01][A16][C32][B1]`, same layout as 0x0d SET payload): `01 07 09 0d 0e 06 10 28 00 00 01 00 ff ff ff 07 09 00×21` + 12-byte tail. K&M layout tab. Observed A[0] = 0x07 at start and after K&M reboot (14:59:12), 0x1d after reboot back to eAcloud (15:27:10) and on the live device, identical to the 0x0d SET value. Tail varies per request (e.g. `9c3cc21263aaae7b2bf78658`, `8a5827de3465c380b7cb9586`, `bfc94f4207de6561c43f89c2`, `017c9fe523b5bdd3448e96ff`); unknown/rolling, not state. |
| `0x0e 02` | 50 bytes: `02` + A16 `07 09 0d 0e 06 10 28 1a 14 13 12 ff ff 00 01 00` + 33 zero bytes. Keyboard layout tab. |
| `0x0e 03` | 17 bytes: `03 00 01 02 03 04 05 0b 00 00 1e 1e 00 00 1f 1f 00`. Steam layout tab. |
| `0x12 00..04` | 49 bytes each = `[sub][12 LE floats]` (lighting table, defaults e.g. `00 d3d23242 cdcc4c3e 0000803f …`) |
| `0x15` | 4 bytes `00 08 01 f4` = edit-field id 0x0008, value 500 (matches the 0x14 SET payload) |
| `0x16` | 4 bytes = lighting-effect modes `[fonts, buttons, side, center]` (same as 0x17 SET payload): startup `01 01 03 01` (Open/Animation/GCB/Breathing); after restore-default and on live device `00 01 02 00` (Close/Animation/Gradient color/Solid color) |
| `0x18` | 30 bytes: `00000000 0000803f 0000803f 0000f042 0000803f 0000803f 2800 f000 6400` |

Notes:
- The query burst order after handshake: `06`, `0b`, `0e 01`, `0e 02`, `0e 03`,
  `12 00`..`12 04`, `15`, `16`, `18` (13 GETs). The app sends each once per
  connect.
- For GET requests with empty payload (`06`, `0b`, `15`, `16`, `18`) the
  decrypted request frame is `[03][op][rand]` (len=3, payload empty); the
  request payload shown as `00` for 0x06/0x0b in `decrypted_config.txt` is the
  single zero byte after the rand byte (frame[3]) — i.e. GET 06/0b carry one
  0x00 payload byte (`len=3` → 1-byte payload).
- Warning: replies longer than `len+1` contain uninitialised/residual plaintext
  (the API only reads `len` bytes); ignore everything after the payload.

## 4c. Layout-tab block (`0x0d` SET / `0x0e` GET) field map

50-byte payload: `[tab][A 16][C 32][B 1]`. Decoded from the UI map-button handler
`FUN_14001e660` (writes 4 bytes per button: 1 byte into A + 3 bytes into C) and
from `FUN_140002670` (stores the GET reply into `dev+0x37..0xa8`).

**Tab 1 — Keyboard&Mouse** (`A`=dev+0x37..0x46, `C`=dev+0x57..0x76, `B`=dev+0x77):

| field | meaning | UI object |
|---|---|---|
| A[0..6] | first key code of buttons A,B,C,D,FX_L,FX_R,Start | `BtnKeyBoardmapA`..`Start` |
| C[0..20] | extra 3 key codes per button (3 each, same order) → up to 4-key combos | label text `labelMapA`.. `labelMapStart` |
| A[7] | VOL-L rotate axis: 0=Mouse X-axis, 1=Mouse Y-axis | `ComboBoxMouseVOLL` (ui+0x108, dev+0x3e) |
| A[8] | VOL-L reverse flag (bool) | `checkBoxVoLL` (ui+0x110, dev+0x3f) |
| A[9] | VOL-R rotate axis: 0=Mouse X-axis, 1=Mouse Y-axis | `ComboBoxMouseVOLR` (ui+0xf0, dev+0x40) |
| A[10] | VOL-R reverse flag (bool) | `checkBoxVOLR` (ui+0x128, dev+0x41) |
| A[11..13] | `ff ff ff` (firmware-owned, only seen in GET replies) | |
| A[14..15] | `07 09` (firmware-owned, only seen in GET replies) | |
| C[21..31]+B | 12-byte opaque token from the last GET 0x0e 01 reply (echoed unchanged) | |

Key codes are USB HID keyboard usages (page 0x07): 0x07=d, 0x09=f, 0x0d=j,
0x0e=k, 0x06=c, 0x10=m, 0x28=Enter, 0x1d=z (remap BT-A→Z at 14:53), 0xe2 seen once
(LeftAlt modifier). Default K&M A = `07 09 0d 0e 06 10 28 00 00 01 00 ff ff ff 07 09`
(d f j k c m Enter; A[7]=0 Mouse X, A[8]=0 rev off, A[9]=1 Mouse Y, A[10]=0 rev off).
A[7..10] are written by slot FUN_140021d20 (sources: ComboBoxMouseVOLL→0x3e,
checkBoxVoLL→0x3f, ComboBoxMouseVOLR→0x40, checkBoxVOLR→0x41). Capture note:
merged t=3194.721 (A[10] 00→01) and t=3400.171 (A[8] 00→01) were labelled
swapped in the automation action log ("VOL-L-Reverse" / "VOL-R-Reverse"); the
code mapping above is authoritative.

**Tab 2 — Keyboard-only** (`A`=dev+0x47..0x56, `C`=dev+0x78..0x97, `B`=dev+0x98):
A[0..6] = buttons A..Start (same as tab 1); A[7]/A[8]/A[9]/A[10] = VOL-R,
VOL-L, VOL-R-right, VOL-L-left? key codes mapped by `BtnOnlyKeyBoardmapVOLR`
(dev+0x4e), `...VOLL` (0x4f), `...VORR` (0x50), `...VORL` (0x51); the extra 3 key
codes live in C[21..23], C[24..26], C[27..29], C[30..31]+B (so B = 4th byte of
the last button). Captured default: `07 09 0d 0e 06 10 28 1a 14 13 12 ff ff 00 01 00`
(0x1a=w, 0x14=q, 0x13=p, 0x12=o).

**Tab 3 — Steam** (`A`=dev+0x99..0xa8 only, 16 B, no C/B; reply 17 bytes):
captured default `00 01 02 03 04 05 0b 00 00 1e 1e 00 00 1f 1f 00` →
A3 = `00 01 02 03 04 05 0b 00 00 1e 1e 00 00 1f 1f 00`. Field map from slots
FUN_140021d20 / FUN_1400227f0 (UI sync via FUN_1400220c0):

| byte | meaning | UI object |
|---|---|---|
| A3[0..6] | PS4 button map combo indexes for A,B,C,D,FX_L,FX_R,Start | `comboBoxPS4A`(0x370) `PS4B`(0x340) `PS4C`(0x348) `PS4D`(0x350) `PS4FX_L`(0x358) `PS4FX_R`(0x360) `PS4Start`(0x368) |
| A3[7] | Left knob output mode: 0 = analog, 1 = digital | `radioButtonPS4Left1` (analog, 0x308) / `radioButtonPS4Left2` (digital, 0x310) |
| A3[8] | Left knob reverse flag | `checkBoxLeftKonbOutReverse` (0x328) |
| A3[9] | Left knob: analog mode = `comboBoxLeftKnobAnalogOutput`(0x2e8) index + 0x1e; digital mode = CCW combo `comboBoxLeftKnobDigitalOutputCCW`(0x2f8) index | |
| A3[10] | Left knob: analog mode = same analog index + 0x1e; digital mode = CW combo (0x318) index | |
| A3[11] | Right knob output mode: 0 = analog, 1 = digital | `radioButtonPS4Right1` (0x3a8) / `radioButtonPS4Right2` (0x380) |
| A3[12] | Right knob reverse flag | `checkBoxRightKonbOutReverse` (0x3b8) |
| A3[13] | Right knob: analog = `comboBoxRightKnobAnalogOutput`(0x3c8) index + 0x1e; digital = CCW combo `comboBoxRightKnobDigitalOutputCCW`(0x3b0) index | |
| A3[14] | Right knob: analog = analog index + 0x1e; digital = CW combo `comboBoxRightKnobDigitalOutputCW`(0x388) index | |
| A3[15] | unused (0) | |

Default decode: A,B,C,D,FX_L,FX_R,Start = combo 0..5,11; both knobs analog
(A3[7]=A3[11]=0), reverse off, left analog index 0x1e→0, right analog index
0x1f→1. Combo item lists (populated in retranslateUi FUN_140028470): analog
axis combos 0x2e8/0x3c8 = `LeftStick X-axis`, `LeftStick Y-axis`,
`RightStick Z-axis`, `RightStick Z rotate-axis`, `L2 X rotate-axis`,
`R2 Y rotate-axis` (6 items); digital combos contain `Square`, `Circle`,
`Triangle`, … (full list not yet extracted; combo indexes 0x0b=11 etc. of the
PS4 button combos not yet mapped to names).

The 12-byte token (`C[21..31]+B` in tab 1) is generated by the device: it is
constant within a session in K&M mode (captured `8a5827de3465c380b7cb9586` for
the whole K&M session) and changes occasionally on the live device — every GET
0x0e 01 may return a different value. The app stores it and echoes it back
unchanged in 0x0d SET. `f2pe.py knob-set` does the same RMW (GET → modify A →
SET), which is why `--experimental` is no longer strictly required (kept until
a live 0x0d write has been verified).

Firmware analysis (2026-12-31, §4e): 0x0d does **not** validate the token —
the firmware memcpys the whole 33-byte C+B block to `0x20002379` blindly
(tab1) / `0x20002379+0x21` (tab2). The token differs between every captured
session and the 2026-12-31 live probe → per-session/per-boot random, not a
checksum of the payload.

## 4d. Lighting table (`0x11` SET / `0x12` GET)

5 sub-tables × 12 LE floats = 4 HSV triples each = 20 color slots. Triple
`k = sub*4 + group` (k=0..19); `H` = hue degrees 0..360, `S`/`V` 0..1.

- UI shows 18 swatches in fixed order k = 0..17 (from FUN_14001bc70 MainWindow
  ctor: display labels `mainwindow+0x68` = `param_1[0xd..0x1e]` copied from
  ui offsets; click buttons `mainwindow+0xf8` = `param_1[0x1f..0x30]`):

  | k | element | click button | display label |
  |---|---|---|---|
  | 0 | BT-A | `BtnRgbA` (0x450) | `labelRgbA` (0x460) |
  | 1 | BT-B | `BtnRgbB` (0x448) | `0x468` |
  | 2 | BT-C | `BtnRgbC` (0x438) | `0x470` |
  | 3 | BT-D | `BtnRgbD` (0x430) | `0x478` |
  | 4 | FX_L | `BtnRgbFX_L` (0x420) | `0x480` |
  | 5 | FX_R | `BtnRgbFX_R` (0x428) | `0x488` |
  | 6 | Start | `BtnRgbStart` (0x440) | `labelRgbStart` (0x458) |
  | 7 | TextBackground ("All 8 lights" text in retranslateUi) | `BtnRgbTextBackground` (0x4c8) | `0x4d0` |
  | 8 | LeftSide | `BtnRgbLeftSide` (0x4f0) | `0x500` |
  | 9 | RightSide | `BtnRgbRightSide` (0x4f8) | `0x508` |
  | 10 | Center1 | `BtnRgbCenter1` (0x570) | `0x578` |
  | 11 | Center2 | `BtnRgbCenter2` (0x568) | `0x580` |
  | 12 | LeftKnob | `BtnRgbLeftKnob` (0x4a8) | `0x4a0` |
  | 13 | RightKnob | `BtnRgbRightKnob` (0x498) | `0x490` |
  | 14 | Left0Side | `BtnRgbLeft0Side` (0x550) | `0x548` |
  | 15 | Left1Side | `BtnRgbLeft1Side` (0x558) | `0x528` |
  | 16 | Right0Side | `BtnRgbRight0Side` (0x540) | `0x520` |
  | 17 | Right1Side | `BtnRgbRight1Side` (0x538) | `0x530` |

  k=18,19 unused / garbage in the last table — sub 4 carries only 7 valid
  floats.
- Display: `QColor::fromHsvF((H+1)/360, S, V)` → stylesheet
  `background-color:rgb(r,g,b);` (FUN_14001f1e0 / FUN_140027490).
- Cross-checked against the 15:34–15:35 color sweep: k0 = BT-A (red 0,1,1),
  k7 = "All 8 lights" = TextBackground (green 120,1,1), k8 = Left (yellow
  60,1,1), k9 = Right (magenta 300,1,1), k10 = Center1 (blue 240,1,1),
  k11 = Center2 (cyan 180,1,1) — all consistent with the table above.
- Captured default table (k=0..19):
  `0..3=(44.7,0.2,1.0)` warm white; `4,5=(30.7,0.76,0.9)`; `6=(51.9,0.78,1.0)`;
  `7=(0.0,0.0,0.78)`; `8,9=(320.0,1.0,1.0)`; `10=(30.7,0.76,0.9)`;
  `11=(45.1,0.6,1.0)`; `12=(205.8,0.78,1.0)`; `13=(336.0,0.78,1.0)`;
  `14=(30.7,0.76,0.9)`; `15=(45.1,0.6,1.0)`; `16=(30.7,0.76,0.9)`;
  `17=(45.1,0.6,1.0)`; `18,19` = garbage/NaN (unused).
- Live device tables differ from these defaults (user's custom colors).

### Firmware-side lighting model (decrypted `flash_img.bin`, ARM Cortex-M4F, Nuvoton M480)

The decrypted image (57512 B) was imported into Ghidra (ARM:LE:32:Cortex, base
0x0). Command dispatcher = `FUN_00007c70` (switch on `frame[1]` opcode); the
lighting table received via 0x11 is stored linearly at `DAT_00008490 +
sub*0x30` (48 B / 12 LE floats per sub) — confirming `k = sub*4 + group` and
the slot addresses: Left0Side = +0xA8, Left1Side = +0xB4, Right0Side = +0xC0,
Right1Side = +0xCC. Mode bytes (0x16/0x17) at +0x120 (fonts), +0x126
(buttons), +0x14c (side), +0x14d (center). The firmware's physical LED model
(debug-name table @0x4840, dead data) is only: BT-A..D, FX-L/R, Start,
'Light of Left Side R/G/B', 'Light of Right Side R/G/B', 'Light of Center1/2
R/G/B', 'Light of Side R/G/B' — **there are no Left0/Left1/Right0/Right1
physical LEDs**; the gradient slots are control points. Gradient rendering is
`FUN_00009504`: it reads four RGB triplets from `DAT_00009814` and produces two
7-step ramps (`FUN_0000c23c`), so the four "Side" control points are consumed
as two gradient endpoint pairs. LED apply = `FUN_0000a26c` (copies 0x1d0 B
from `DAT_0000a308`, calls `FUN_0000a21c` to trigger, streams 512 B to 0x38000
LED peripheral). **Root cause of "left gradient has no effect":** the dispatcher
stores every 0x11 sub but only re-renders the LEDs when sub == 4 is written
(`if (param_1[3] == 4) { FUN_00009504(); FUN_00001698(); FUN_0000a26c(1); }`).
The reference app always sends the full sub0..4 burst, masking this; a
sub0..3-only edit is stored but never rendered until a later sub-4 write. Our
tool now mirrors the app by re-sending sub 4 after any sub != 4 change
(`f2pe.commit_lighting()`). The host tool is byte-identical to the reference
app and the firmware stores the left-gradient writes (GET 0x12 readback proves
it); the left/right pairing of the four control points in `DAT_00009814` was
not fully resolved (no direct xrefs; accessed via MOVW/MOVT + offsets).


## 4e. Firmware internals (decrypted `flash_img.bin`, Ghidra, 2026-12-31)

### MCU

**Nuvoton NuMicro M480 series (Cortex-M4F)**. Peripheral literals in the image
match the M480 BSP header map: SYS 0x40000000 (+0x100), CLK 0x40000200,
GPIOA..F 0x40004000/40/80/c0/140, GPIO_PIN_DATA 0x40004800, GPIO_DBCTL
0x40004440 (M480-only), PDMA 0x40008000, FMC 0x4000C000, TIMER0-2
0x40050000/50100/51000, QSPI0 0x40060000, SPI0-2 0x40061000/62000/63000,
UART0-5 0x40070000..0x40075000, QEI0/1 0x400B0000/0x400B1000, USBD 0x400C0000
(+0x90, +0x100, +0x500..0x574), HSUSBD 0x40019000 (unused by the firmware),
OTG/HSOTG 0x4004D000/0x4004F000. M460-only peripherals (CRPT, KS, PSIO,
SPI4-10, UART8/9, I2C3/4, CANFD, ECAP2/3, GPIOI/J, ...) are never referenced →
M480 (`OpenNuvoton/m480bsp` `M480.h` + `*_reg.h` are the SFR reference).
Vector table: 110 words (16 system + 94 IRQs), code @0x1b8; real IRQ handlers
only at IRQ16 GPA 0x6ff9, 17 GPB 0x7007, 18 GPC 0x7015, 19 GPD 0x7225,
21 GPF 0x74d9, 32 TMR0 0xf02d, 40 PDMA 0xb825, 42 EADC00 0x47f1,
53 USBD 0xf551, 84 QEI0 0xca99, 85 QEI1 0xcac1 (all other vectors = default
handler 0x423b). Distinct MemManage/BusFault/UsageFault vectors → Cortex-M4F.

### Dispatcher `FUN_00007c70` — full opcode census

- Frame in r0: checksum = sum(frame[1..len]) compared at frame[0x3f].
- If the checksum is bad OR (not (op==0x01 && len==0x12) AND
  memcmp(frame+3,"get key data",13)!=0) the frame is decrypted in place
  (`FUN_00004ce0(frame,0x40)` → `FUN_00001814` → `FUN_0000178c` AES-ECB block);
  checksum re-checked, failure → error reply. Only handshake pkt1 (op 0x01,
  len 0x12) and plaintext polls (op 0x10) bypass decryption — matches §2/§3.
- Reply buffer `0x20003a34` (literal @0x8068): out[0]=0, out[1]=op,
  out[2]=rand, out[0]+=2; after payload out[0]+=payload len; checksum
  sum(out[1..len]) stored at out[63]; `FUN_00001814(buf,0x40)` encrypts the
  reply. Error reply = len 3, op 0x05, payload `01` (`03 05 <rand> 01`).
- Switch on frame[1] via TBB at 0x7cd6 (26-way table @0x7cda, ops 0..0x19):
  **21 opcodes implemented: 0x01, 0x02, 0x04, 0x06, 0x09, 0x0a, 0x0b, 0x0c,
  0x0d, 0x0e, 0x0f, 0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18,
  0x19**; 0x00/0x03/0x05/0x07/0x08/≥0x1a → error reply. Ops 0x09/0x0a/0x13/0x19
  are implemented in firmware but never sent by the app (hidden); 0x02 and
  0x09 are version GETs.
- Per-op firmware behaviour agrees with §4: 0x06 GET/SET (validation ranges:
  bulbs<2, brightness<0x65 (stored /100.0), reverse-delay<0xc9, HID<2,
  debounce<0xc9, steam-reverse<0xc9, hold times BE u16 !=0 <1000,
  sensitivity<5 — change calls `FUN_0000a9a4(FUN_00003644())` /
  `FUN_0000a9f4(FUN_00003680())` —, KD<6 && !=0, anti-touch<2); 0x0b GET mode;
  0x0c SET mode (same value → ack; else store + `FUN_0000a26c(1)` +
  `FUN_0000732c()` reboot; ≥4 → error); 0x0d SET / 0x0e GET layout blocks;
  0x0f restore defaults (0xff → `FUN_0000a7a0` + `FUN_00009504`; else
  `FUN_0000a624(tab)`); 0x10 poll (copies input state from 0x20001814+4..+0xe);
  0x11 SET lighting (`0x20002228+sub*0x30`; sub<5; sub==4 →
  `FUN_00009504`/`FUN_00001698`/`FUN_0000a26c(1)`), 0x12 GET; 0x14/0x15 edit
  pair (BE u16 id @cfg+0x122, value @cfg+0x124); 0x16/0x17 lighting-effect
  modes; 0x18 GET / 0x19 hidden SET (0x20002350 24 B + u32 cfg+0x140 + u16
  cfg+0x144); 0x04 flash (type1 `FUN_00001c5c(0x1d000,0x19000)`, type2
  `FUN_0000bd3c(off+0x1d000, ...)` 52 B chunk, type3 verify
  `FUN_00001648(0x1d000,len)` → `FUN_00001c5c(0x39000,0x1000)` +
  `FUN_00001ea4(0x39000, 0x5aa56789)` + `FUN_00001d40` + `FUN_0000a210`,
  type4 `FUN_0000732c()` reboot); 0x0a hidden bootloader-region twin
  (flash 0x0..0x3000).
- **0x0d does NOT validate the 12-byte token** — firmware memcpys the whole
  33-byte C+B block (`frame+0x14`) to `0x20002379` blindly (tab1) /
  `0x20002379+0x21` (tab2).
- 0x02/0x09 string puzzle: statically op 0x02 copies from literal pointer
  0x4400 (holds Thumb code, strlen 6) while the live device and the captures
  return the version string @0x400 (`SS1010_SV1_V24_RC_20250124`); op 0x09
  copies the RAM string @0x20001998, and live returns
  `SS900_FPS_BOOT_V001_RC_20230424` (bootloader version). Unresolved
  statically (runtime-patched literal / different build); live behaviour is
  authoritative.

### RAM map (literal-pool values)

| literal @ | value | meaning |
|---|---|---|
| 0x8068 | 0x20003a34 | reply buffer |
| 0x807c | 0x20000e28 | R/handshake scratch |
| 0x8080 | 0x20005a74 | R buffer (16 B) |
| 0x8084 | 0x00004400 | op 0x02 string ptr (static, see above) |
| 0x8088 | 0x20001998 | op 0x09 string ptr (RAM) |
| 0x808c | 0x20000e38 | flash length var |
| 0x8090 | 0x5aa56789 | magic (0x04 type3) |
| 0x8094 / 0x8518 | 0x200021ec | **config block base** |
| 0x8098 | 0x20002379 | layout tab1/2 C+B block (tab1 0x15 B, tab2 @+0x21 0x21 B) |
| 0x809c / 0x8494 | 0x20001714 | misc state (0x980.. op 0x13; 0x9d9 dirty flag) |
| 0x8488 | 0x20001814 | poll input state (u32 @+4, u32 @+8, u16 @+0xc, u8 @+0xe) |
| 0x8490 | 0x20002228 | lighting table (config+0x3c), 5 × 0x30 |
| 0x8498 | 0x20002350 | 30-byte block for 0x18/0x19 |
| 0x849c | 0x42c80000 | float 100.0 |
| 0x851c | 0x20003a35 | reply buf+1 |

Config block @0x200021ec: +0x00 mode, +0x01 bulbs, +0x04 float brightness
(SET = value/100.0), +0x08 reverse delay, +0x09 HID support, +0x0a debounce,
+0x0c/+0x1c/+0x2c A16 tabs 1/2/3, +0x3c lighting table, +0x120/+0x126/+0x14c/
+0x14d lighting-effect modes, +0x122/+0x124 edit id/value (BE u16), +0x140 u32
and +0x144 u16 (0x18/0x19 block tail), +0x182 kb hold BE u16, +0x184 steam
reverse delay, +0x186 steam hold BE u16, +0x18b sensitivity, +0x18c KD,
+0x1cf anti-touch.

Helpers: `FUN_00000298` strlen, `FUN_00000250` memcpy, `FUN_000002a6` memcmp,
`FUN_00001770` byte-sum checksum, `FUN_00001814(ptr,len)` per-16B-block
AES-ECB transform, `FUN_00000834(ptr)` copies 0x100 B from 0x106e0/0x107e0 to
stack (TBD), `FUN_00003644`/`FUN_00003680` read the knob/QEI counters.

### Live read-only probe 2026-12-31 (Windows hidapi, eAcloud 1CCF:1014)

Handshake pkt1 + pkt2; op 0x02 → `SS1010_SV1_V24_RC_20250124`; **op 0x09 →
`SS900_FPS_BOOT_V001_RC_20230424`** (bootloader version). GETs: 0x06 →
`00 00 2d 08 00 08 08 00 c8 00 c8 00 04 01` (bulbs 0, brightness 45,
rev-delay 8, HID 0, debounce 8, steam rev 8, kb hold 200, steam hold 200,
sensitivity 0, KD 4, anti-touch 1); 0x0b → `00`; 0x0e 01 → A
`07 09 0d 0e 06 10 28 00 00 01 00 ff ff ff 07 09`, C zeros, token
`fc0249212d76ac5f47e3458d`; 0x0e 02 → A
`07 09 0d 0e 06 10 28 1a 14 13 12 ff ff ff 00 01`; 0x0e 03 →
`00 01 02 03 04 05 0b 00 00 1e 1e 00 00 1f 1f 00`; 0x15 → `00 08 01 f4`;
0x16 → `01 01 02 00`; 0x18 → `00000000 0000803f 0000803f 0000f042 0000803f
0000803f 2800 f000 6400`. The 0x0e 01 token differs from every capture
session → per-session/per-boot random.


## 5. Firmware flash (opcode 0x04)

Device side: `FUN_140004890` (UpdateForSkystar), through `FUN_140003310`.
Payload format: `[type:1][offset:u32 LE][data:0..52 bytes]`; frame `len = 2 + payload`.
All frames encrypted under session key C, except none.

Sequence for image `bin` of length `L` (captured L = 57508 = 0xE0A4):

1. **type 1** start: payload `01 <L u32 LE>` → `01 a4 e0 00 00`, frame len 7.
2. **type 2** chunks: payload `02 <offset u32 LE> <52 bytes>` for offsets
   0, 52, 104, ... (< L); len = 2+5+52 = 59. Last partial chunk carries the
   remainder (48 bytes at offset 0xE074, len 55).
3. **type 3** checksum: payload `03 <chk>` where `chk = sum(bin) & 0xff`
   (captured 0x84); frame len 4.
4. **type 4** commit: payload `04`; frame len 3.
5. Device reboots and re-enumerates (new address, new handshake); the app
   reconnects and re-runs the info query burst.

The app checks the version string (device version at obj+0x23d split by `_`,
e.g. `SS1010_SV1_V24_RC_20250124`); same version is still accepted (our capture
re-flashed V24 over V24).

## 6. `.skystar` file format

File size exactly **0x4B000 (307,200)** bytes, AES-128-ECB encrypted with
**Kstatic**. Decrypted layout (`work/skystar_decrypted.bin`):

```
0x00000  JSON text (NUL-terminated): {"CLog":"","ELog":"","JLog":"","Type":"APP",
         "Version":"SS1010_SV1_V24_RC_20250124","bin_len":"57508"}
0x00065..0x18FFF  zeros
0x19000  firmware binary, length = bin_len (<= 0x19000 = 102400)
```

Loader `FUN_140005010` (called from `FUN_140028030`, the file dialog with
`firmware (*.skystar *. *.cyacd2)`): requires size 0x4B000, AES-decrypts whole
file with Kstatic, parses JSON, requires `bin_len <= 0x19000`, binary pointer =
entry+0x19000. The decrypted binary equals `work/flash_img.bin[:57508]`
(reconstructed from the wire; `work/flash_img.bin` is 57512 bytes, the last 4
bytes are zero padding).

Firmware contents: starts `48 9d 00 20 e9 41 ...` (vectors), contains ASCII
`SS1010_SV1_V24_RC_20250124`, `F2PE eacloud mode`, `F2PE keyboard&mouse mode`,
`SS900_FPS_BOOT`, `SkyStar F2 HID`, `Light of Left Side R`, and USB/HID
descriptors near the end.

## 7. Windows app internals (for reference)

- Device object: +0x1f = session key C (16 B), +0x27 = rand echo bytes,
  +0x18..+0x1d flags, +0x20e/+0x210 params, +0x23d version string,
  +0x298 current state-fn pointer, +0x2a0/+0x2b0/+0x2b8/+0x2c0 (+0x2c0 = hidapi
  handle wrapper), +0x28c, +0x2c0.
- `FUN_140010110(hid, buf, 0x41)` = hid_write; `FUN_14000fef0` =
  hid_read_timeout.
- `FUN_140003310(dev, opcode, payload, plen, out_len*, ...)` = generic
  encrypted request/response: builds frame, checksum, encrypt unless 0x10,
  send, recv, decrypt unless 0x10, validate reply[1]==opcode & reply[0]<0x40,
  returns payload len = reply[0]-2.
- Command wrappers: 140002670 handshake, 140003050/34d0/3670/37f0/3980/3b90/
  44b0/4620 app commands, 140004130 poll, 140004890 flash, 140003310 generic.
- UI entry points: `FUN_14001b640` (UpdateForSkystar_), `FUN_140028030` (file
  dialog), `FUN_140005010` (skystar loader).
- String VA mapping: file offset = VA - 0x140000000 - 0x400 (text) or -0x4b600
  for .rdata... (see `tools/ghidra_scripts`).
- Ghidra usage: project `work/ghidra` name `F2PE`:

```
cd /home/danko/Downloads/F2PE-Options-V2.2 && \
/opt/ghidra/support/analyzeHeadless work/ghidra F2PE \
  -process F2PE-Options-V2.2.exe -noanalysis \
  -scriptPath "$PWD/tools/ghidra_scripts" -postScript Dump.java 0x140004130 ...
```

Scripts: `Survey.java`, `Dump.java <hex VAs...>`, `RefsTo.java <addr>`,
`FieldRefs.java <offsets...>`, `ListFuncs.java <lo> <hi>`.
Outputs saved in `work/*.out`.

## 8. Tools

| file | purpose |
|---|---|
| `tools/usbpcap_extract.py` | stream pcapng, parse USBPcap pseudo-header; `--mode summary/writes/all02/handshake` |
| `tools/aes.py` | pure-python AES-128 ECB + FIPS self-test |
| `tools/test_handshake.py` | proves C = AES(R, Kstatic) against capture |
| `tools/decrypt_capture.py` | decrypt config writes → `work/decrypted_config.txt` |
| `tools/decrypt_flash.py` | decrypt flash writes → `work/decrypted_flash.txt`, reconstructs `work/flash_img.bin` |
| `tools/decrypt_replies.py` | decrypt EP 0x81 non-poll replies and pair them with requests → `work/replies_config*.txt` |
| `tools/survey_poll.py` | poll format/checksum analysis |
| `tools/f2pe.py` | native CLI over hidraw (handshake, info/state/lighting/lighting-set/lighting-mode/knob/get/set/mode/edit/restore, flash with `--dry-run`); also library helpers `parse_state`/`build_state`, `parse_block`/`build_block`, `parse_lighting`/`build_lighting`, `key_name` |
| `tools/f2pe_gui.py` | PySide6/Qt6 GUI on top of `f2pe.py` (run with system `python3`, which has PySide6; `.venv` does not): tabs Globe setup, Keyboard & Mouse, Keyboard, Steam (read-only), Light setup, Firmware; worker thread, auto readback verification, activity log |
| `tools/offline_selftest.py` | round-trips every captured SET payload through the f2pe.py parsers/builders → `ALL OK` |
| `f2pe-gui` | root launcher script for `tools/f2pe_gui.py` (`./f2pe-gui`) |
| `tools/ghidra_scripts/*.java` | Ghidra headless scripts: `Survey.java`, `Dump.java <VA...>`, `RefsTo.java <addr>`, `FieldRefs.java <offsets...>`, `ListFuncs.java <lo> <hi>` |
| `udev/99-f2pe.rules` | hidraw permissions for 1CCF:1014 (and 0E8F) |

## 9. Remaining questions / TODO

Done (see the relevant sections):

- EP 0x81 replies decrypted and paired with requests (§4b).
- Frame format, checksum, AES-128-ECB session layer, handshake key derivation
  (§2, §3); flash protocol (§5); `.skystar` container (§6).
- 0x16/0x17 = lighting-effect modes, 4 combo indexes (§4, verified against
  captured writes + live device GET).
- 0x0d/0x0e = layout-tab block `[tab][A16][C32][B1]`, field map in §4c:
  * tab1: A[0..6] = key codes for A,B,C,D,FX_L,FX_R,Start (+3 extra keys each
    in C[0..20]), A[7]=VOL-L axis (0 Mouse X / 1 Mouse Y), A[8]=VOL-L reverse,
    A[9]=VOL-R axis, A[10]=VOL-R reverse; A[11..15] firmware-owned.
  * tab2: A[0..6] + VOLR/VOLL/VORR/VORL at A[7..10], extra keys in C[21..31]+B.
  * tab3 (Steam): full field map (PS4 button combos, knob analog/digital
    modes, analog index+0x1e, CCW/CW combos, reverse flags) — see §4c.
  * 12-byte device token echoed in C[21..31]+B (tab1).
- 0x11/0x12 = lighting table 5×12 floats = 20 HSV triples, exact swatch order
  k=0..17 (BT-A, BT-B, BT-C, BT-D, FX_L, FX_R, Start, TextBackground/"All 8
  lights", LeftSide, RightSide, Center1, Center2, LeftKnob, RightKnob,
  Left0Side, Left1Side, Right0Side, Right1Side) and defaults (§4d).
- 0x0f = restore defaults for a layout tab (1/2/3) or lighting (0xff).
- 0x0c = mode select: 00 eAcloud, 01 Keyboard&Mouse, 02 Keyboard-only,
  03 Steam (combo items "eAcloud Layout", "Keyboard & Mouse Layout",
  "Keyboard Layout", "Steam Layout"; only 00/01 captured live).
- 0x06 field map complete (all 14 bytes: widgets + bitmask reverse-delay
  encoding, hold times, sensitivity, KD, anti-touch) — §4.
- Linux hidraw: 65-byte write (0x00 report-ID + 64-byte frame), 64-byte read;
  udev rule `udev/99-f2pe.rules`; live `info/state/lighting/lighting-mode`
  work; live SET 0x06, 0x11 verified.
- Firmware dispatcher census + MCU (2026-12-31, §4e): Nuvoton NuMicro M480
  (Cortex-M4F); 21 implemented opcodes incl. hidden 0x09 (GET → bootloader
  version `SS900_FPS_BOOT_V001_RC_20230424`), 0x0a (bootloader-region flash
  writer — never use), 0x13, 0x19; RAM/config map; 0x0d does not validate the
  token; 0x02 = version string; live read-only probe verified.

Still open / lower priority:

1. Steam tab combo item lists: names for PS4 button combo indexes (defaults
   `00 01 02 03 04 05 0b`) and the digital knob combos (`Square`, `Circle`,
   `Triangle`, …); analog axis combos known (6 items). Live sync only.
2. 0x18/0x19 block (30 B: `00000000 0000803f 0000803f 0000f042 0000803f
   0000803f 2800 f000 6400`; firmware stores it at 0x20002350, hidden 0x19
   also writes u32 @cfg+0x140 + u16 @cfg+0x144), hidden 0x13 timer (500
   constant), 0x15/0x14 edit field id 0x0008 (500 ↔ 250 ms) meaning
   (lineEditBreathDownTime hypothesis); 0x0b GET → 1 byte mode.
3. The 12-byte token's generation rule (firmware 0x0d ignores it — stored
   blindly); tab1 A[11..15] meanings (firmware-owned, echo back).
4. Check 0E8F:1223 K&M/Keyboard mode has the same vendor control channel on
   Linux (the vendor node moved to interface 1.1 in Keyboard mode but is still
   found by report descriptor — confirmed live).
5. `.cyacd2` support (alternative Cypress PSoC bootloader format in the
   dialog filter) — not captured, unknown handling in the exe.
6. `knob-set` currently refuses 0x0d without `--experimental`; the block
   layout is known now — relax after a live-tested write (GET 0x0e 01 →
   modify A → 0x0d SET, echoing C/B unchanged).
7. Firmware RE still to do (§4e has the map): input path / 0x10 reply
   generator at 0x20001814; QEI knob engine (IRQ84/85, FUN_00003644/3680);
   lighting engine details; mode machine + USB identity descriptors; NVM
   persistence map; bootloader (0x0a path, SS900_FPS_BOOT string).

## 10. Safety rules for live device work

- Device has latest firmware (SS1010_SV1_V24_RC_20250124), already flashed via
  Windows. Don't flash unless rebuilding/recovering.
- Read-only first: only send poll / GET frames; verify responses match capture
  formats before any SET.
- Any SET must be validated offline first: generated plaintext frame must
  pass checksum, encrypt/decrypt round-trip, and match a captured frame byte
  pattern for the same action.
- All flash code paths default to `--dry-run`; `--flash` requires explicit flag
  and must verify image checksum + version + `L <= 0x19000`.
- Never write to hidraw1 (gamepad) or interface 1 (unbound, EP 0x03).
- Never send the hidden firmware opcodes 0x0a (writes flash 0x0..0x3000, the
  bootloader region), 0x13 or 0x19 — the host tool must not expose them.

## 11. Revision log (audit trail)

- 2026-12-30: initial protocol spec from captures + Ghidra (crypto, framing,
  flash, skystar, opcodes, replies).
- 2026-12-30: decoded 0x16/0x17 lighting-effect modes (fonts/buttons/side/
  center), 0x0f = restore-default-tab; live read-only + live 0x06/0x11 SET
  verified; added `lighting-mode` CLI command; §4/§4b/§9 updated.
- 2026-12-30: decoded 0x0d/0x0e field map from FUN_14001e660 /
  FUN_140002670 / FUN_140003980 (button key codes, 4-key combos in C,
  VOL flags, opaque token) → §4c; decoded 0x11/0x12 lighting table layout
  and swatch mapping → §4d; all findings cross-checked against
  `work/decrypted_config.txt` timestamps and `captures/action-log-merged.txt`.
- New Ghidra dumps from this round: `work/dump_lightcmd.out`
  (FUN_140027490 swatch handler, FUN_140028470 retranslate, FUN_14001bc70
  MainWindow constructor), `work/dump_lighttab.out` (FUN_140032530 setupUi —
  widget-name ↔ ui-offset table), `work/dump_e660.out` (FUN_14001e660 map-button
  handler), `work/dump_mwctor.out` (main), `work/refs_lightnames.out`,
  `work/refs_swatch.out`, `work/refs_mwarray.out`, `work/refs_lighttab_fn.out`,
  `work/refs_layout.out`, `work/refs_btnrgb.out`.
- 2026-12-30 (round 2, offline only): resolved open items — exact swatch order
  k=0..17 from MainWindow ctor widget arrays (`mainwindow+0x68` display,
  `mainwindow+0xf8` click buttons; k7=TextBackground/"All 8 lights"), 0x0c mode
  values 00..03 from combo items in retranslateUi, tab1 A[7..10] from slot
  FUN_140021d20 (VOL-L/R axis + reverse, note action-log labels swapped),
  tab3 (Steam) field map from FUN_140021d20 / FUN_1400227f0. Dumps:
  `work/dump_knobslots.out` (FUN_140021d20, FUN_1400227f0, FUN_140022a40,
  FUN_1400220c0), `work/dump_modeswitch.out` (FUN_140027d90), `work/refs_voLL.out`,
  `work/refs_all8.out`, `work/refs_knob.out`; added `tools/ghidra_scripts/ListFuncs.java`
  (not run yet). §4, §4c, §4d, §8, §9 updated.
- 2026-12-30 (GUI round): 0x06 field map completed from FUN_14001edf0 /
  FUN_14001ef10 / FUN_140027aa0 / FUN_140027c20 (dump `work/dump_stateui.out`,
  `work/refs_statefields.out`); `tools/f2pe.py` got `parse_state`/`build_state`,
  `parse_block`/`build_block`, `parse_lighting`/`build_lighting`, `key_name`;
  `tools/offline_selftest.py` round-trips all captured SET payloads (ALL OK);
  built `tools/f2pe_gui.py` (PySide6, system python3) + `f2pe-gui` launcher;
  tested offscreen against the live device: read-all OK, state decode OK,
  lighting-mode/swatches/blocks OK, firmware preview OK, live brightness
  100→99→100 via GUI with readback (device left at 100). Screenshots:
  `work/gui_preview_globe.png`, `work/gui_preview_light.png`. README.md added.
  §4 (0x06), §8 (tools), §9 updated.
- 2026-12-30 (GUI polish round, UI-only, no new wire facts): Light Setup tab
  rebuilt with the original exe geometry (FUN_140032530 `setupUi` + labels from
  .rdata strings): group boxes at (10,15,586,156) buttons, (10,180,586,76)
  fonts, (10,265,586,76) side, (10,350,586,76) center, Restore default at
  (391,538,205,23); swatch buttons/color bars at their original positions
  (k8/k9 Left/Right vs k14..17 ↖↙↗↘ disabled per side mode 0/1 vs 2/3, as the
  original toggles them via FUN_14001efb0); effect combos at (270,35,266,22)
  under their original labels ("Light of START button effect:", "Light of
  fonts effect:", "Light of side effect:", "Light of center effect:").
  Keyboard tabs: explanatory header, column headers, per-row "Record…" key
  capture dialog (KeyCaptureDialog, Qt key -> HID usage, modifiers included,
  max 4 keys, accepts on full release), tab-2 rows renamed to the original
  knob-rotation semantics (VOLR/VOLL = VOL-L CW/CCW, VORR/VORL = VOL-R
  CW/CCW; consistent with BtnOnlyKeyBoardmap* slot FUN_140021d20/dev offsets).
  Live readback: tab1 A = Z,F,J,K,C,M,Enter (BT-A=Z persisted from the Windows
  session remap), tab2 A[7..10] = W,Q,P,O. Screenshots refreshed:
  `work/gui_preview_kb.png`, `work/gui_preview_kb2.png`,
  `work/gui_preview_light2.png`.
- 2026-12-30 (GUI polish #2, UI only): keyboard tabs changed from hex spinboxes
  to readable key-name QComboBox pickers (KEY_ORDER / KEY_CHOICES /
  KEY_CODE_TO_INDEX, Key 1 main + Keys 2–4, Record… fills them); `f2pe.py`
  `_KEY_NAMES` extended (0x46 PrintScreen … 0x58 Keypad Enter). Light Setup
  side group now show/hides the inactive set (solid k8/k9 vs gradient
  k14..k17) instead of setEnabled so the overlapping widgets stop drawing over
  each other. Live offscreen: BT-A picker = 'Z', tab2 rows = D / W; side idx 3
  → solid hidden, gradient shown. Screenshots `work/gui_preview_kb3.png`,
  `work/gui_preview_light3.png`.
- 2026-12-30 (firmware RE round): imported `work/flash_img.bin` into Ghidra
  (ARM:LE:32:Cortex, base 0x0, program `flash_img.bin`). Located command
  dispatcher `FUN_00007c70`, lighting storage `DAT_00008490 + sub*0x30`
  (Left0/Left1 @ +0xA8/+0xB4, Right0/Right1 @ +0xC0/+0xCC), mode bytes
  (+0x120/+0x126/+0x14c/+0x14d), LED apply `FUN_0000a26c`, gradient render
  `FUN_00009504` (4 control-point triplets → two 7-step ramps). Firmware LED
  model has only Left/Right/Center Side (no gradient sub-LEDs). Documented in
  §4d "Firmware-side lighting model". Dumps: `work/dump_fw_cmd.out`,
  `work/dump_fw_light.out`, `work/dump_fw_color.out`, `work/refs_lightmem.out`,
  `work/refs_gradslots.out`.
- 2026-12-30 (firmware lighting commit bug): identified that firmware 0x11
  handler re-renders LEDs only on sub==4 (work/dump_fw_cmd.out 303-313); our
  single-sub lighting writes stored but never rendered. Added
  `f2pe.commit_lighting()` (re-send sub 4) to CLI `lighting-set` and GUI
  `op_set_lighting`; fixed left-gradient "no effect". §4d updated.
- 2026-12-30 (mode-switch EIO fix + mode detection): `0x0c` switch now
  fire-and-forget via `Device.set_noreply` (device reboots/re-enumerates, so
  the reply read no longer raises `OSError: [Errno 5] EIO`). Added
  `find_vendor_hidraw_info()` returning (path, vid, pid) and `MODE_BY_PID`
  (1CCF:1014=0 eAcloud, 0E8F:1224=1 K&M, 0E8F:1223=2 Keyboard-only, 0E8F:1225=3
  Steam — 1223/1225 tentative). GUI now detects/shows the active mode + VID:PID
  in the status bar, sets the mode combo, and auto-reconnects after a switch.
- 2026-12-30 (auto-detect on plug-in): GUI gained a 1 s poll of
  `find_vendor_hidraw_info()`; auto-connects (read-all) when the controller
  appears, disables the tab UI + shows "Not connected — waiting for
  controller…" when it disappears, and re-reads on a VID:PID change. Startup
  with no device shows the error popup once then polls silently
  (`_submit(..., silent=True)`); `op_close` added to release the stale node.
- 2026-12-30 (Steam mode = DS4 spoof): in Steam Layout the controller
  re-enumerates as a genuine Sony DualShock 4 `054C:05C4` and exposes NO vendor
  control channel (hence `find_vendor_hidraw_info()` returns None and the tool
  can't switch it back). `MODE_BY_PID` corrected (054C:05C4=3 Steam, not
  0E8F:1225); added `f2pe.detect_steam_ds4()` and CLI/GUI now print "hold
  Start+FX-L+FX-R+BT-A for 3 s to return to eAcloud". Physical mode combos
  (hold >3 s): BT-A=eAcloud, BT-B=K&M, BT-C=Keyboard, BT-D=Steam;
  Start+FX-L+FX-R alone shows current mode.
- 2026-12-30 (K&M PID correction): `MODE_BY_PID` K&M/Keyboard PIDs were swapped.
  Keyboard & Mouse re-enumerates as `0E8F:1223` (README line 4 + action log +
  live test; README line 18's "1224" and the earlier §2/session-table notes were
  a typo). Corrected to 1CCF:1014=0 / 0E8F:1223=1 / 0E8F:1224=2 (Keyboard-only,
  tentative) / 054C:05C4=3 (Steam). Fixed §2, session-key table, mode-switch
  timeline, and AGENTS.md. Commit `980f93b`.
- 2026-12-30 (DEFINITIVE mode-PID resolution): live Linux `lsusb`/sysfs shows
  **Keyboard-only mode = `0E8F:1223`** with product string `F2PE keyboard mode`,
  and the firmware image contains `F2PE keyboard&mouse mode` (the K&M product
  string). So K&M and Keyboard-only **share PID `0E8F:1223`** and are
  distinguished ONLY by the USB product string. `find_vendor_hidraw_info()` now
  returns `(path, vid, pid, product)` and `resolve_mode(vid, pid, product)`
  maps: 1CCF:1014=0, 054C:05C4=3, 0E8F+`mouse` in product=1 (K&M), 0E8F+
  `keyboard` in product=2 (Keyboard-only). `MODE_BY_PID` reduced to the two
  unambiguous PIDs. This supersedes the earlier 1223/1224 PID swaps above.
- 2026-12-30 (mode-scoped tab gating + Steam WIP): gameplay tabs (K&M /
  Keyboard / Steam) now disabled with an explanatory notice unless the
  controller is in that exact mode; Steam greyed out in the mode combo and its
  tab always shows a WIP notice; Globe/Light/Firmware remain always available.
- 2026-12-30 (knob-time placement + Bulbs Effect): moved 'Reverse Delay' and
  'Keyboard Hold Time' out of Globe setup into a new 'Knob time' group on the
  Keyboard layout tab (matches original exe — comboBoxReverseDelay @ui+0x280,
  lineEditKeyboardHoldTime @ui+0x288). Documented 'Bulbs Effect' = button bulb
  glow effect toggle (0x06 payload[1]); noted the original exe pairs it with
  `lineEditBreathDownTime` (@ui+0x628, default '200' ms) whose wire field is
  NOT yet identified — added 'identify Bulbs Effect / Breath Down Time wire
  field' to the TODO list.
- 2026-12-30 (GUI polish #3, UI only): status bar colored dot (green/amber/red)
  via `_set_status(text,color)`; Activity log header + Clear button; keyboard
  tabs gained a live 'Will send' preview column (joined key names) and the
  Apply button shows '●' when there are unsaved changes; brightness '%' suffix.
  Committed `f4dfe23`.
- 2026-12-30 (GUI polish #4, UI only): mode selector moved to a persistent top
  bar; Globe setup became a persistent always-visible panel above the tabs
  (two-column compact grid) since it applies to every mode; tabs reduced to 5
  (Keyboard & Mouse / Keyboard / Steam / Light Setup / Firmware); mode bar +
  globe panel disable when disconnected. Committed `a0a191e` + `ea1caf2`.
- 2026-12-30 (GUI polish #5, UI only): tooltips fixed so hovering labels works
  too (labels + controls both get the tip; `_FastTooltipStyle` proxy style cuts
  wake-up delay to 250 ms); globe checkboxes carry their own labels (no
  duplicate "Label: [ ] Label"); Light Setup tab re-laid out with Qt layouts
  (no absolute geometry): 590–620 px column centred in the scroll area, groups
  full width with 16 px inner margins, 12 px vertical spacing, buttons rows
  centred, effect combos right-aligned at 250 px, Restore default full-width
  under the groups; labels/tips on all groups/controls.
- 2026-12-30 (GUI polish #6, UI only): Light Setup side group now shows a
  ~70° V-shaped diagram (`SideLightDiagram`, left bar `\`, right bar `/`, each
  bar 35° from vertical) painted with the live side colours: solid modes put
  LeftSide/RightSide swatches on the bar centres, gradient modes put
  Left0/Left1 on the `\` ends and Right0/Right1 on the `/` ends. Colours
  update live after read/apply.
- 2026-12-30 (GUI polish #7, UI only): Light Setup compacted into a 2x2 grid
  (buttons | side on top, fonts | center below); each group has its swatches
  centered above an effect row (label + expanding combo), Restore default
  spans both columns; page 760–1000 px wide.
- 2026-12-30 (packaging): code moved into installable package `f2pe/`
  (`core.py`, `gui.py`, `aes.py`); `pyproject.toml`/`MANIFEST.in` add console
  scripts `f2pe` + `f2pe-gui` and `[gui]` extra; `tools/` keeps compatibility
  shims; README rewritten with install, usage, repository contents and
  limitations; screenshots tracked in `docs/screenshots/`. sdist/wheel verified
  (no vendor binary, firmware container, raw captures or `work/`).
- 2026-12-30 (standalone release packaging): `packaging/` builds Python-free
  x86_64 binaries with PyInstaller in an Ubuntu 22.04 Docker container (glibc
  2.35 baseline): onefile CLI, onedir Qt6 GUI, `.tar.gz`, AppImage and `.deb`
  (`build_in_docker.sh --all` -> `dist-standalone/`). Bundle filters out
  libexpat so system libfontconfig works on Arch. App icon added
  (`f2pe/icon.png`). AUR `f2pe-options-bin` template + `update-aur.sh`
  (verified with `makepkg`, `.SRCINFO` matches `makepkg --printsrcinfo`);
  `.github/workflows/release.yml` publishes a GitHub Release on tag `v*` and
  optionally pushes AUR with `AUR_SSH_PRIVATE_KEY`. README gained prebuilt
  install + releasing instructions; build artifacts and `dist-standalone/`
  stay untracked. Verified: tarball CLI/GUI + AppImage offscreen + live
  read-only `f2pe state`, `.deb` and AUR `makepkg` package, clean Ubuntu 22.04
  install with GUI under offscreen and xvfb/xcb.
- 2026-12-31 (firmware RE round 2 + live probe): MCU = Nuvoton NuMicro M480
  (Cortex-M4F; peripheral bases + IRQ handlers match M480.h). Dispatcher
  FUN_00007c70 census: 21 implemented opcodes incl. hidden 0x09/0x0a/0x13/
  0x19; 0x02/0x09 = version strings; 0x0d does not validate the token; RAM/
  config map + helpers → new §4e. Live read-only probe (handshake + GETs):
  op 0x09 → bootloader version `SS900_FPS_BOOT_V001_RC_20230424`; GET values
  listed in §4e; 0x0e 01 token per-session random. AGENTS.md updated.
