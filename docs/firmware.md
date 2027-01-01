# Firmware: flash transfer, `.skystar` container, firmware internals

Part of the [wire protocol](protocol.md#4-command-opcodes-host--device-on-ep-0x02).
CLI: `f2pe flash FILE [--dry-run | --flash [--force]]`. Library: `load_firmware`,
`flash_frames`, `flash_selftest` in `f2pe/core.py`. Safety rules: [`AGENTS.md`](../AGENTS.md).

## 1. Flash transfer (opcode 0x04)

Device side: `FUN_140004890` (UpdateForSkystar), through `FUN_140003310`.
Payload format: `[type:1][offset:u32 LE][data:0..52 bytes]`; frame `len = 2 + payload`.
All frames encrypted under session key C.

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
re-flashed V24 over V24). Our tool refuses a same-version re-flash without
`--force`.

Firmware-side (dispatcher `FUN_00007c70`): type 1 `FUN_00001c5c(0x1d000,0x19000)`
(erase app region), type 2 `FUN_0000bd3c(off+0x1d000, ...)` 52 B chunk, type 3
verify `FUN_00001648(0x1d000,len)` → `FUN_00001c5c(0x39000,0x1000)` +
`FUN_00001ea4(0x39000, 0x5aa56789)` + `FUN_00001d40` + `FUN_0000a210`, type 4
`FUN_0000732c()` reboot.

## 2. `.skystar` file format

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

## 3. Firmware internals (decrypted `flash_img.bin`, Ghidra, 2026-12-31)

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
  len 0x12) and plaintext polls (op 0x10) bypass decryption — matches protocol §2/§3.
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
- Per-op firmware behaviour agrees with protocol §4 (offset map in §3
  "Config block"): 0x06 GET/SET (validation ranges: bulbs<2, brightness<0x65
  (stored /100.0), reverse-delay<0xc9, HID<2, debounce<0xc9, steam-reverse<0xc9,
  hold times !=0 and <1000 (1..999), sensitivity<5 (0..4) — change calls
  `FUN_0000a9a4(FUN_00003644())` / `FUN_0000a9f4(FUN_00003680())` after reading
  the raw knob samples —, KD (knob/QEI debounce) 1..5, anti-touch<2; SET then calls
  `FUN_000099c0` + `FUN_00009a88` + `FUN_0000a26c(1)`); 0x0b GET mode;
  0x0c SET mode (same value → ack; else store + `FUN_0000a26c(1)` +
  `FUN_0000732c()` reboot; ≥4 → error); 0x0d SET / 0x0e GET layout blocks
  (copy details below); 0x0f restore defaults (0xff → `FUN_0000a7a0` +
  `FUN_00009504`; else `FUN_0000a624(tab)`; calls `FUN_00009820` for tab 1,
  `FUN_00009868` for tab 0 (a624(3) also calls it for tab 3) and
  `FUN_0000a26c(1)`); 0x10 poll (11-byte
  input state from state+0x104..+0x10e, see §3); 0x11 SET lighting
  (`0x20002228+sub*0x30`; sub<5; sub==4 →
  `FUN_00009504`/`FUN_00001698`/`FUN_0000a26c(1)`), 0x12 GET; 0x13 hidden SET
  (state @0x20001714+0x980: byte 1, u16 BE frame[3..4] → +0x981, byte
  frame[5] → +0x983, u32 500 → +0x984; TMR0 ISR decrements +0x984 and clears
  +0x980 at expiry; +0x981/+0x983 have no readers found); 0x14/0x15
  edit pair = **Breath Down Time** (BE u16 id @cfg+0x15e = `0x0008`, value ms
  @cfg+0x160; handlers 0x815a/0x8184; both consumed by the lighting engines,
  see §5); 0x16/0x17 lighting-effect modes (4 mode bytes stored at
  cfg+0x15c/+0x162/+0x188/+0x189, not at the lighting-table-relative offsets);
  0x18 GET (handler 0x824e: 24 B from 0x20002350 → reply, then u32
  [cfg+0x17c], u16 [cfg+0x180]; 30-byte reply) / 0x19 hidden SET (handler
  0x827c: reverse, then `FUN_00001698` + `FUN_0000a26c(1)` LED re-render);
  0x04 flash (see §1); 0x0a hidden bootloader-region writer (flash
  0x0..0x3000, see §4).
- Per-op jump targets (2027-01-01): 0x01→0x7cf4, 0x02→0x7d14, 0x04→0x7d54,
  0x06→0x82a6, 0x09→0x7d34, 0x0a→0x7e12, 0x0b→0x7ee6, 0x0c→0x7ec2,
  0x0d→0x7ef4, 0x0e→0x7fc8, 0x0f→0x8030, 0x10→0x80a0, 0x11→0x80d4,
  0x12→0x810e, 0x13→0x8136, 0x14→0x815a, 0x15→0x8184, 0x16→0x81dc,
  0x17→0x821e, 0x18→0x824e, 0x19→0x827c; unsupported ops →0x7dc4.
- **0x0d/0x0e token and payload copies** (2027-01-01, live-verified): the
  12-byte tail (`C[21..31]+B`, bytes 38..49 of the 50-byte payload) is **not
  generated or validated** — it is the stale tail of the 64-byte static reply
  buffer `0x20003a34`. The 0x0e handler writes only payload bytes 0..37
  (tab + A16 + C21 on tab 1; tab + A16 + C33 on tab 2) and never touches
  `r5+0x29..r5+0x34`; the common epilogue encrypts all 64 B in place with
  AES-ECB (`FUN_00001814` → `FUN_0000178c`), so the next GET's untouched tail
  is the previous reply's AES ciphertext at `0x29..0x34`. Live proof:
  `tok2 == raw_reply1[0x29:0x35]` and `tok3 == raw_reply2[0x29:0x35]`.
  On SET, tab 1 copies only **21 B** (`C[0..20]`, the 7×3 extra key codes)
  from `frame+0x14` → `0x20002379` (cfg+0x18d) when payload length is 50 and
  ignores the 12-byte tail; tab 2 copies the full **33 B** (`C[0..31]+B`)
  from `frame+0x14` → `0x2000239a` (cfg+0x1ae). Tab 3 copies only A3 16 B →
  cfg+0x2c. `0x0e 01`/`0x0e 02` reply payload is 50 B (reply length byte 0x34
  = 52 = op/rand header 2 + payload 50; handler adds 0x21, common tail adds
  0x11); `0x0e 03` is 17 B.
  Tab-1 A[11..15] (cfg+0x17..0x1b) are not written by the firmware defaults
  (`FUN_0000a624(1)` writes only 11 bytes) and no direct readers were found;
  they are opaque NVM/stale bytes echoed back (live `ff ff ff 07 09`).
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
| 0x8094 / 0x8518 | 0x200021ec | **config block base** (NVM copy @ flash 0x38000) |
| 0x8098 | 0x20002379 | layout tab1 C[0..20] (0x15 B = cfg+0x18d); tab2 @+0x21 = 0x2000239a (cfg+0x1ae, 0x21 B) |
| 0x809c / 0x8494 | 0x20001714 | misc state (0x980.. op 0x13; 0x9c0/0x9c4/0x9d4 animation; 0x9d9 dirty flag; 0x9e0.. QEI debounce) |
| 0x8488 | 0x20001814 | poll input state = state+0x100 (handler copies state+0x104/+0x108/+0x10c/+0x10e) |
| 0x5344 | 0x20001714 | state base (also in 0x53xx/0x58xx/... literals) |
| 0x5334 | 0x40004880 | GPIO pin-data base for the 7 button inputs read by `FUN_00004f2c` |
| 0x5330 | 0x20000bf4 | button debounce counters (7 bytes), plus 0x20000c02 stable flags and 0x20000bfb shadow |
| - | `0x20000bba` | HID Support report-received flag (set by `FUN_00001bdc`, cleared by `FUN_0000ab50`) |
| 0x8490 | 0x20002228 | lighting table (config+0x3c), 5 × 0x30 |
| 0x8498 | 0x20002350 | 30-byte block for 0x18/0x19 (cfg+0x164) |
| 0x849c | 0x42c80000 | float 100.0 |
| 0x851c | 0x20003a35 | reply buf+1 |

Config block @0x200021ec (`0x1d0` = 464 B, copied from flash 0x38000 at boot):

| cfg offset | field |
|---|---|
| +0x00 | mode (0 eAcloud, 1 K&M, 2 Keyboard, 3 Steam) |
| +0x01 | bulbs effect |
| +0x04 | float brightness (0..1, wire value/100.0) |
| +0x08 | reverse delay (1<<index ms) |
| +0x09 | HID support |
| +0x0a | debounce |
| +0x0c / +0x1c / +0x2c | layout A16 tabs 1/2/3 (tab1/2 defaults write only the first 11 bytes, A[11..15] untouched) |
| +0x13/+0x14/+0x15/+0x16 | tab1 A[7] VOL-L axis, A[8] VOL-L reverse, A[9] VOL-R axis, A[10] VOL-R reverse |
| +0x33/+0x34/+0x37/+0x38 | tab3 A3[7] left digital, A3[8] left reverse, A3[11] right digital, A3[12] right reverse |
| +0x3c | lighting table, 5 × 0x30 = 0xf0 B (sub*0x30, 12 LE floats each) |
| +0x12c, +0x12e | u16 runtime timers, 1500 (0x5dc) |
| +0x134, +0x138 | float breath range endpoints (0.0, 1.0) |
| +0x13c, +0x140 | float ramp range endpoints (0.0, 1.0) |
| +0x144..+0x14a | four u16 runtime timers, 1500 |
| +0x14c..+0x158 | four floats: two gradient endpoint pairs (0.0,1.0,0.0,1.0) used by `FUN_00009ac4`/`FUN_00000914` |
| +0x15c | fonts mode (0 Close, 1 Open) |
| +0x15e | **edit id / ramp-up divisor** (u16, default 8; host reads `0x0008`) |
| +0x160 | **Breath Down Time value** (u16 ms, default 500, init clamp 8..9999) |
| +0x162 | buttons mode (0 Solid, 1 Animation) |
| +0x164..+0x178 | six LE floats of the 0x18/0x19 block (defaults 0,1,1,120,1,1; unconsumed) |
| +0x17c | u16 sequence trigger interval (init forces 40) |
| +0x17e | u16 sequence fade divisor (init forces 240) |
| +0x180 | u16 sequence post-fade hold count (init forces 100; copied to state+0x9d4 and decremented by the TMR0 ISR, which sets state+0x9c4=4 while it runs) |
| +0x182 | u16 keyboard hold time (wire BE u16, default 200, 1..999) |
| +0x184 | u8 Steam reverse delay (default 8, 0..200) |
| +0x186 | u16 Steam hold time (wire BE u16, default 200, 1..999) |
| +0x188 | side mode (0..3) |
| +0x189 | center mode (0..1) |
| +0x18a | magic byte `0x12` (if not 0x12, boot resets config to defaults) |
| +0x18b | sensitivity (0..4) |
| +0x18c | KD knob/QEI debounce (1..5 ticks; `FUN_00003f60` rejects QEI transitions closer than this) |
| +0x18d..+0x1ad | layout tab1 stored block (33 B region; only C[0..20] 21 B written via 0x0d) |
| +0x1ae..+0x1ce | layout tab2 stored block (33 B: C[0..31]+B) |
| +0x1cf | anti-touch (0/1) |

Config init/validation at `0x8cec..0x90ba`: copies 0x1d0 B from flash
0x38000; validates/defaults all fields; if cfg+0x18a != 0x12 resets to
defaults (`FUN_0000a7a0` + `FUN_0000a624(1..3)` + save); sets runtime fields
above; fills 0xff bytes in the layout blocks with 0; initialises the
0x18-block floats if first u32 == 0xffffffff and **always forces**
cfg+0x17c=40, +0x17e=240, +0x180=100; then calls `FUN_00009ac4`,
`FUN_00001698`, `FUN_00009504`, `FUN_0000a26c(1)` on reset.

### Input path and poll (`0x10`)

`0x10` reply payload = 11 bytes copied from state `0x20001814`:
bytes 0..3 = state+0x104..+0x107, bytes 4..7 = state+0x108..+0x10b,
bytes 8..9 = state+0x10c..+0x10d, byte 10 = state+0x10e.
The two QEI sample handlers (`0x8b68` left, `0x8c2c` right) write:
left high byte → +0x10b, left low byte → +0x10c; right high → +0x10d,
right low → +0x10e. So poll bytes 7..8 = raw left QEI 16-bit value big-endian
and bytes 9..10 = raw right QEI 16-bit value big-endian. Bytes 0..6 are the
debounced button/digital-input flags at +0x104..+0x10a.

**Writer of bytes 0..6 = `FUN_00004f2c`** (called every main-loop tick from
`0xc604`): on each new tick (`0x20000bec` vs shadow `0x20000cb8`) it debounces
7 active-low GPIO inputs read from `0x40004880` using counters at
`0x20000bf4[0..6]`, then writes stable states (`raw ^ 1`) to:

| state byte | poll byte | GPIO offset | button (live-verified) |
|---|---|---|---|
| +0x104 | 0 | +0x00 | BT-A |
| +0x105 | 1 | +0x4c | BT-B |
| +0x106 | 2 | +0x48 | BT-C |
| +0x107 | 3 | +0x44 | BT-D |
| +0x108 | 4 | +0x10 | FX-L |
| +0x109 | 5 | +0x04 | FX-R |
| +0x10a | 6 | +0x40 | Start |

It mirrors each state to `0x20000c02[0..6]` and invokes function-pointer
callbacks `0x20000d88..0x20000da0` on transitions; with anti-touch enabled
(cfg+0x1cf==1) it also runs release-delay counters state+0xacc/+0xad0/+0xad4
(and flags +0xace/+0xad2/+0xad6) gating the last three buttons. The poll
bytes are consumed by the font/button LED code (`0x4320`/`0x90f4`) and the
lighting engines as per-button active flags.

Live read-only poll probe (2027-01-02, Keyboard-only mode) confirmed the order:
pressing BT-A/B/C/D/FX-L/FX-R/Start alone set poll bytes 0..6 one at a time
(`0100..`, `0001..`, ..., `......01`), and turning the knobs updated bytes
7..8 (left QEI) and 9..10 (right QEI). The QEI high byte carries the sample
metadata bits (bit 1 = new sample, bit 0 = direction: `0x02`/`0x03`), while
the low byte is the position count; idle/previous values persist when no new
QEI edge is accepted.

### HID Support byte (`cfg+0x09`) — purpose resolved

`FUN_00001bdc` is the USBD endpoint handler for hardware EP slot 4
(`USBD_INTSTS` EPEVT4 = bit 20, BUFSEG4 at `0x400c0540` + SRAM base
`0x400c0100`, length register +4). In the eAcloud descriptor (config @
`0xd91d`) this is **interface 1's HID OUT endpoint `0x03`** (HID report
descriptor length 34 B, 64-byte interrupt OUT). The handler is gated by:

```
if (mode != 3 /* Steam */ && cfg+0x09 == 1 /* HID Support */) { read report ... }
```

and on a packet copies up to 64 bytes into state+0x79 with length at
state+0xb9, sets flag `0x20000bba`, and resets endpoint length to 0x40.
`FUN_0000ab50` consumes the flag (`state+0x78=1`); in eAcloud mode (`cfg+0==0`)
if the packet differs from the previous report (state+0xba, memcmp of length)
it sets `state+0x4c=2` and copies it to state+0xba. State+0x4c==2 switches the
LED update path (`FUN_0000a360`) to `FUN_00002adc`, which renders the output
LED buffer `0x20002fbc` directly from the report (in GRB channel order):

| report bytes | meaning |
|---|---|
| 0..6 | brightness scalars 0..255 for the 7 button LEDs (BT-A/B/C/D/FX_L/FX_R/Start); each scales the configured colour's V by byte/255 |
| 7..9 | RGB direct colour for side strip group A (LED-index array `0x20000d17`, same as Left gradient output) |
| 10..12 | RGB direct colour for side strip group B (LED-index array `0x20000d1e`, Right gradient output) |
| 13..15 | RGB direct colour for Center1 (lighting entry 10 / array `0x20000d25[0]`) |
| 16..18 | RGB direct colour for Center2 (lighting entry 11 / array `0x20000d25[1]`) |
| 19..21 | fallback RGB for a side strip whose 7..9 / 10..12 triple is all zero |
| 22..63 | not consumed by the renderer |

The corresponding eAcloud interface-1 HID report descriptor is at `0xd8fb`
(34 bytes, `wDescriptorLength=0x22`) right before the eAcloud config
descriptor at `0xd91d`:

```
05 01 09 00 a1 01 15 00 25 01 26 ff 00 19 01 29 16
79 08 89 08 95 16 75 08 91 02 95 01 75 08 81 03 c0
```

Effective decode: Generic Desktop usage page (0x01), usage 0, Application
collection, logical min 0 / logical max 255, usages 1..0x16 (22 usages),
Report Count 22 × Report Size 8 → **22-byte Output (Data,Var,Abs) report**
(no Report ID), plus Report Count 1 × Report Size 8 → 1-byte constant Input
report. The `79 08 89 08` bytes are stray local String-Min/Max items (8/8,
ignored by standard HID parsers) and the duplicate `25 01`/`26 ff 00` leaves
logical max 255; match the 22-byte payload consumed by `FUN_00002adc`
exactly. (A second same-shaped 34-byte descriptor at `0xca90` describes a
31-usage/31-byte output report; it is not referenced by the eAcloud config.)

**Live-verified 2027-01-02** (eAcloud mode, `0x06` HID Support=1, 22-byte
interrupt OUT transfers to EP `0x03` at 5 Hz via libusb): bytes 0..6
controlled the 7 button LEDs (`[255,0,255,0,255,0,255]` lit exactly BT-A,
BT-C, FX-L, Start; all `128` visibly dimmed them), bytes 7..9/10..12/
13..15/16..18 produced red/green/blue/yellow on the two side strips and
Center1/Center2 as listed, nonzero direct side RGB overrode the fallback
bytes, and forcing side RGB to `0,0,0` with bytes 19..21=white made both side
strips white. After the reports stopped, normal lighting returned ~3000
ticks later. HID Support was then restored to 0; no config/other state
changed. (The eAcloud interface-1 HID class has no Linux hidraw node — no
input endpoint; a test used usbfs/libusb after temporarily granting write
access to the device's `/dev/bus/usb/...` node.)

So **HID Support enables a PC/accessory host to drive the LEDs directly**
through the otherwise-unused interface-1 OUT endpoint. `FUN_0000aba4` runs a
3000-tick hold timer (`state+0x78` 1→2, counter `0x20000e1c`; on expiry calls
`FUN_00001860`, which restores working button colours from cfg and sets
state+0x4c=1, then rescans the GPIO buttons into `0x20000c02` and sets
state+0x9d9=1). Keyboard-only/K&M descriptors have no EP `0x03`, and Steam
mode skips the handler, explaining why live toggling in those modes showed
no effect; the "Spixxtxxls" tooltip is consistent with an external HID LED
controller accessory.

QEI handlers `0x8b68`/`0x8c2c` operate on a 16-bit sample: bit 9 = new sample
flag, bit 8 = direction; debounce counter (state+0x9e2/+0x9e3, reset on
direction change, accept after 3) then stores sample in state+0x68/+0x69.
Direction invert via low byte `0xff - low`: left if mode==1 && cfg+0x14==1,
or mode==3 && cfg+0x34==1 && cfg+0x33==0; right if mode==1 && cfg+0x16==1,
or mode==3 && cfg+0x38==1 && cfg+0x37==0. Then calls callbacks through
function pointers `0x20000de0/0x20000de8` (left) and
`0x20000de4/0x20000dec` (right). `FUN_00003644`/`FUN_00003680` read the
current raw left/right knob counters.

### Mode-combo detector (`FUN_00005468`)

The physical mode combos are decoded from `FUN_00005468` (2027-01-02). It
reads the same active-low GPIO pin-data words at `0x40004880` as the button
scanner (`raw == 0` = pressed; word offsets: `0x00` BT-A, `0x04` FX-R,
`0x10` FX-L, `0x40` Start, `0x44` BT-D, `0x48` BT-C, `0x4c` BT-B). If
anti-touch `cfg+0x1cf == 1` and current mode `cfg+0 == 0` (eAcloud), the
function returns immediately (physical combos disabled in eAcloud).

Each chord must hold for **3000 ticks** (counter `0x20000e14`; chord state
byte `0x20000e18`). On success, unless the current cfg mode already equals
the target:

| held chord | target mode | `state[0]` value (mode+1) |
|---|---|---|
| Start + FX-L + FX-R + BT-A | eAcloud (0) | 1 |
| Start + FX-L + FX-R + BT-B | Keyboard & Mouse (1) | 2 |
| Start + FX-L + FX-R + BT-C | Keyboard-only (2) | 3 |
| Start + FX-L + FX-R + BT-D | Steam (3) | 4 |
| Start + FX-L + FX-R alone | show current mode (no switch) | unchanged |

For a mode switch it writes `state[0] = target+1`, `state[3] = 1`,
`state[0x18] = 1000` (pending-switch countdown/timeout) and returns; a
mode-switch consumer elsewhere performs the actual cfg write/reboot (the
exact consumer was not traced here). The no-BT chord writes `state[3]=1`, `state[0x18]=1000`,
`state[0x1c]=1` (show-current-mode flash). When `state[3]==3`, the function
also syncs raw button states into `0x20000c02[0..6]` and sets `state+0x9d9=1`;
when `state[3]==2` it sets `state+0x280=0x32` and clears `state[3]`. Releasing
or mismatching the chord resets `0x20000e18=0` and `0x20000e14=0`. This matches
the physically documented behavior (Start+FX-L+FX-R+BT-A leaves Steam to
eAcloud; BT-B/C/D select K&M/Keyboard/Steam; Start+FX-L+FX-R alone shows the
current mode).

**Countdown / reboot sequence (and the show-mode overlap bug):** the TMR0
ISR (`0xb02c`) decrements the request timer `state+0x18` once per tick.
`FUN_0000172c` (main loop) checks when it reaches 0:

1. If `state[0] != 0`: copies `cfg+0 = state[0] - 1`, sets `state[3] = 2`
   and clears `state[0]`.
2. If `state+0x1c == 1`: clears `state+0x1c` and sets `state[3] = 3`.
3. On chord release, `FUN_00005468`'s reset path sees `state[3] == 2` →
   sets `state+0x280 = 0x32` (50) and clears `state[3]`.
4. `FUN_00001adc` counts `state+0x280` down; when it hits 0 it calls
   `FUN_0000a26c(1)` (NVM save + LED commit), waits 500 ticks (`0x20000bec`),
   then writes `SYSRESETREQ` to `0xE000ED0C` (software reset) — this is the
   automatic "reflash"/reboot, no replug needed.

If the 3-button **show current mode** chord (which sets `state+0x1c = 1`)
is followed *too quickly* by adding an extra BT button for a mode switch, both
step 1 and step 2 fire in the same `FUN_0000172c` call: step 2 overwrites
`state[3] = 2` with `3`. On release the `state[3] == 2` branch is skipped, so
`state+0x280` never starts: step 1 has already changed the live `cfg+0` in
RAM, but `FUN_0000a26c(1)` is never called and the chip never resets. The
device then runs with the new mode value in RAM while still enumerated under
the old USB identity (looks stuck/broken); unplugging/replugging reloads the
old saved NVM config/mode, and a normal 0x0c mode switch also fixes it. Wait
for the show-mode countdown to finish (or avoid chaining the show-mode step
and instead hold the full 4-button chord directly).

### USB descriptor tables in the image

| mode | device descriptor | config descriptor | interfaces / endpoints / report descriptors |
|---|---|---|---|
| eAcloud (0) | @`0xca7c` `1CCF:1014`, bcdDevice `0x0200`, iProduct=1 | @`0xd91d`, 91 B, 3 interfaces | iface0 HID, 0x84 IN (int 1), report 111 B @`0xd88c`; iface1 HID, **0x03 OUT** (int 1), report 34 B @`0xd8fb` (HID Support LED output); iface2 vendor, 0x81 IN + 0x02 OUT (int 0), report 29 B @`0xcab4` |
| Keyboard & Mouse (1) | no standalone 0E8F:1223 blob; ASCII product `F2PE keyboard&mouse mode` @`0x25ec` | @`0xdb39`, 91 B, 3 interfaces | iface0 HID, 0x84 IN, report 60 B @`0xd9fc`; iface1 HID, 0x85 IN, report 65 B @`0xda38`; iface2 vendor 0x81 IN/0x02 OUT, report 29 B @`0xcab4` |
| Keyboard-only (2) | no standalone 0E8F:1223 blob; ASCII product `F2PE keyboard mode` @`0x9fb0` | @`0xe005`, 66 B, 2 interfaces | iface0 HID, 0x84 IN, report 65 B @`0xdf44`; iface1 vendor 0x81 IN/0x02 OUT, report 29 B @`0xcab4` |
| Steam (3) | @`0xde08` `054C:05C4`, bcdDevice `0x0200`, iProduct=2 | @`0xddbf`, 73 B, 2 interfaces | iface0 HID, 0x84 IN + **0x03 OUT**, report 483 B @`0xdbdc` (DS4 gamepad); iface1 vendor 0x81 IN/0x02 OUT, report 29 B @`0xcab4` |

All four configs use HID class `03` per interface with report type `0x22`;
the vendor report is `06 00 FF 09 01 A1 01 ...` (usage page FF00, input/output
64 B). eAcloud also has ASCII product `F2PE eacloud mode` @`0x255c`; UTF-16
strings present around the descriptor blocks include `Sky Star` @`0xcad8`,
`LED_01R` @`0xcd48`, `SkyStarF2 HID1` @`0xd5c8`, `F2 eAcloud` @`0xd97c`/
`0xd9bc` (and `0xde20`/`0xde60`), `F2 HIcloud` @`0xda79`..`0xdaf9`/`0xdf85`/
`0xdfc5`; exact string-index mapping was not traced. A second 34-byte report
descriptor at `0xca90` (31-byte output report) is not referenced by any of the
four config descriptors (legacy/unused).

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

## 4. Hidden opcodes — never send

### The 0x18/0x19 block (30 B) and 0x13 hidden trigger — decoded 2027-01-01

Disassembly of the handlers (see the jump-target list in §3) gives the block
layout:

| offset | size | storage | live default (GET 0x18) |
|---|---|---|---|
| 0 | 24 | `0x20002350` (= cfg+0x164) | six LE f32: `0.0, 1.0, 1.0, 120.0, 1.0, 1.0` |
| 24 | 4 | cfg+0x17c (u16) + cfg+0x17e (u16) | `28 00 f0 00`: trigger interval 40, fade divisor 240 |
| 28 | 2 | cfg+0x180 | `64 00` (LE u16 100; post-fade hold count) |

- `0x18` GET (handler 0x824e): `memcpy` 24 B from `0x20002350` to the reply,
  then copies the u32 at cfg+0x17c and u16 at cfg+0x180; reply length 0x1e.
- `0x19` SET (handler 0x827c): reverse — stores the 24 B to `0x20002350`,
  the u32 to cfg+0x17c and the u16 to cfg+0x180, then calls
  `FUN_00001698` + `FUN_0000a26c(1)` (same LED re-render path as lighting SET
  sub 4). Never send.
- **Consumers (confirmed 2027-01-01)**: the six floats cfg+0x164..+0x178 have
  **no reader anywhere** in the image (Ghidra xrefs + full constant/literal
  scan + manual scan of the undecoded 0x8520..0x90dc gaps); they are stored and
  echoed by 0x18/0x19 but unused. The tail is consumed only by the main
  lighting engine `FUN_000058a4` (Start-button animation sequence): when
  buttons mode cfg+0x162==1 and state+0x9c4==2, tick counter `0x20000bec`
  modulo u16 cfg+0x17c (40) starts a 13-step sequence over LED index arrays
  `0x20000d27`/`0x20000d34`; after 13 steps it computes the fade step
  `brightness(cfg+4) * cfg+0x8c / (float)(cfg+0x17e >> 3)` (default 30 steps)
  and state 3 decrements 13 LED intensities until the first reaches 0, then
  copies u16 cfg+0x180 to state+0x9d4 and sets dirty flag state+0x4c=1.
  The **TMR0 ISR** (vector IRQ32 `0xf02d`; file offset `0xb02c` in the base-0
  image) then decrements state+0x9d4 each tick; while it remains nonzero it
  sets state+0x9c4=4, so state 4 is reachable and `FUN_00001830` +
  `FUN_000090f4` run during the 100-tick hold window. Config init overwrites
  cfg+0x17c/+0x17e/+0x180 to 40/240/100 every boot, so 0x19 writes to the tail
  cannot persist a reboot.
- `0x13` (handler 0x8136): sets byte `1` at `0x20001714+0x980`, stores
  frame[3..4] as BE u16 at +0x981, frame[5] at +0x983, and the constant
  `0x1f4` (500) as u32 at +0x984; acks with no validation. **The TMR0 ISR**
  decrements u32 +0x984 each tick and, when it reaches 0, clears the flag byte
  at +0x980 to 0; +0x981/+0x983 still have no readers found (so this behaves
  like a 500-tick one-shot trigger/status). Never send.
- The earlier config-map offsets `+0x140/+0x144` were a base slip — they are
  offsets from the lighting-table base `0x20002228` (`+0x140` = `0x20002368`
  = cfg+0x17c).

Implemented in firmware, never sent by the vendor app, never exposed by our
tool's named commands:

| op | what it does | why it is forbidden |
|---|---|---|
| `0x0a` | flash writer for the **bootloader region** (flash 0x0..0x3000): type1 erases 0x0..0x3000 and stores expected length; type2 writes chunks at frame offset directly (no base); type3 verifies flash 0..len and reboots; type `0x0a` in payload[0] is a reboot request (0x732c) | can brick the bootloader |
| `0x13` | hidden 500-tick timer trigger (state @0x20001714+0x980 flag 1, +0x984 countdown 500 decremented by TMR0 ISR, clears flag at 0; +0x981/+0x983 unread) | unused by app; semantics of u16/u8 fields unknown |
| `0x19` | hidden SET twin of 0x18 (writes 24 B @0x20002350 = cfg+0x164 + u32 cfg+0x17c + u16 cfg+0x180, re-renders LEDs); tail only affects Start animation | reserved/experimental |
| `0x09` | GET → bootloader version string (@RAM 0x20001998) | harmless (read-only); the only hidden op that was probed live |

`f2pe set <op> <hex>` forwards **any** opcode without a guard — the only thing
standing between an agent and `0x0a` is the rule in `AGENTS.md`.

Bootloader version string: the live device returns
`SS900_FPS_BOOT_V001_RC_20230424`; the app image contains the prefix
`SS900_FPS_BOOT` at offset `0x362c` followed by pointer `0x20001998`
(state+0x284). The suffix `_V001_RC_20230424` is not present in the app
image, so the full string is supplied at runtime (by the bootloader into that
shared RAM area); the static origin remains unresolved.

## 5. Lighting engines, Breath Down Time, gradient pairing

- `FUN_000058a4` (called each cycle from `FUN_00001a38`): 7 button LEDs +
  Start animation sequence and side/center effects. Uses cfg+0x15c (fonts
  mode), cfg+0x162 (buttons/START animation mode), cfg+0x160 Breath Down Time
  for fade ramps:
  `step = (entry_intensity * brightness) / ((cfg+0x160 + 8) >> 3)`.
- `FUN_0000682c` (also from `FUN_00001a38`): second lighting engine (transition
  states); uses `cfg+0x15e` as step divisor for ramp-up
  `step = (entry_intensity * brightness) / (float)cfg+0x15e`, and cfg+0x160
  as divisor for the slower ramp `step = intensity * brightness /
  (float)(cfg+0x160 + 8)`. Thus `0x14`/`0x15` edit id is not merely an echo:
  changing cfg+0x15e changes transition timing.
- `FUN_00000914` (called from `FUN_000058a4`): center/side effects; reads
  cfg+0x188 (side mode; 0 solid, 1 breathing, 2 gradient, 3 gradient
  breathing), cfg+0x189 (center mode; 0 solid/1 breathing), cfg+0x134/+0x138
  range endpoints, runtime accumulators at state+0x9e8..; writes working
  color table `0x200030c4` and sets dirty flag state+0x4c=1.
- `FUN_00009ac4` (init + offsets): sets runtime timers state+0x98c/+0x98e/
  +0x998/+0x99a=1500; computes ramp steps from cfg+0x13c/+0x140 and
  cfg+0x134/+0x138 into state+0x190..+0x1a0; computes two gradient endpoint
  steps `(end-start)/187.0` from cfg+0x14c..+0x158 into `0x200020b8`/
  `0x200020c0`.
- **Gradient pairing resolved**: `FUN_00009504` reads four RGB triplets at
  lighting+0xa8/+0xb4/+0xc0/+0xcc (= cfg+0xe4/+0xf0/+0xfc/+0x108:
  Left0Side, Left1Side, Right0Side, Right1Side). It pairs **adjacent** points:
  Left0→Left1 generates the 7-pixel ramp at `0x200020fc`, Right0→Right1 the
  ramp at `0x20002150` (0x200020fc+0x54), each interpolated over 7 steps with
  `(end-start)/6` per channel. `FUN_00000914` consumes the first ramp with
  LED index array `0x20000d17` and the second with `0x20000d1e`.

### LED channel map and per-pixel limits (2027-01-02)

The firmware has **39 RGB LED output slots**. `0x200030c4` is a 39-entry HSV
triplet working table (468 B) converted by `FUN_00004160(..., count=0x27,
dest=0x20002fbc)` into a 117-byte byte buffer at `0x20002fbc` in GRB channel
order (one 3-byte triple per slot). The RAM LED index arrays at
`0x20000d00..` are initialized by the boot scatter copy (file offset `0xd750`,
part of the 0x1654-byte `.data` image copied to RAM 0x20000000):

| RAM array | slot IDs | meaning |
|---|---|---|
| `0x20000d00..d06` (7) | `10 0f 0e 0d 18 16 02` | 7 button LEDs (BT-A/B/C/D/FX_L/FX_R/Start order) |
| `0x20000d07..d0e` (8) | `0c 0b 0a 09 08 07 06 05` | text/background "All 8 lights" (k=7 colour; `FUN_000090f4`) |
| `0x20000d0f..d16` (8) | `15 14 12 11 00 01 03 04` | remaining 8 base channels (used in `0x4320`/`0x2adc`; likely knob/other LEDs, exact split unconfirmed) |
| `0x20000d17..d1d` (7) | `20 21 22 23 24 25 26` | side strip A (7 pixels) |
| `0x20000d1e..d24` (7) | `19 1a 1b 1c 1d 1e 1f` | side strip B (7 pixels) |
| `0x20000d25..d26` (2) | `13 17` | Center1, Center2 |
| `0x20000d27..d33` (13) | `08 07 06 05 01 00 19..1f` | Start animation sequence set 1 (13 slots) |
| `0x20000d34..d40` (13) | `09 0a 0b 0c 03 04 20..26` | Start animation sequence set 2 (13 slots) |

Per-pixel capability is limited to the two side strips:
- In normal gradient modes `FUN_00009504` computes a **linear 7-step ramp**
  between two endpoints (left0→left1 / right0→right1) and writes it into
  `0x200020fc` / `0x20002150`; `FUN_00000914` copies those 7 values to
  side-strip A/B slots. It is a 2-colour linear gradient, not arbitrary
  7-pixel data.
- HID Support `FUN_00002adc` writes the **same single RGB colour across all 7**
  slots of each side strip; its report has no per-pixel positions.
- No protocol command, hidden opcode/field, or external report writes
  arbitrary individual slot values into `0x200030c4`/`0x20002fbc`; the 39-slot
  buffer is computed internally from group colours/effects. The six `0x18`
  floats and `0x13` state fields do not touch these arrays.
- Bottom line: arbitrary **per-LED** control is not available in this firmware
  build; per-group colour (HID override) and 7-step side gradients are the
  maximum granularity.

## 6. Non-volatile storage

- Config block (`0x1d0` B) persists at **flash 0x38000..0x387ff** (0x800 B
  region; bytes after 0x1d0 are 0xff padding). `FUN_0000a26c(1)` pads a
  stack buffer to 0x800 B, copies cfg, calls `FUN_0000a21c`, erases 0x38000
  region (`FUN_00001d54`), writes 0x200 words via `FUN_00001ea4`, finishes
  with `FUN_00001d40`. Boot init `0x8cec` reads the same 0x38000 region and
  copies the first 0x1d0 B into cfg. Callers: 0x06 SET, 0x0c mode set,
  0x0d/0x0f/0x11/0x14/0x16/0x17/0x19 writes, init reset.
- App firmware update (`0x04` type 3 after checksum verify) erases 0x39000
  page, writes magic `0x5aa56789` at 0x39000, then reboots; `0x0a` type 3
  only verifies + reboots (no magic write). The app image is written at
  flash 0x1d000..0x36000 (length <=0x19000); bootloader region 0x0..0x3000.
