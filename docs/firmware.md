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
- Per-op firmware behaviour agrees with protocol §4: 0x06 GET/SET (validation ranges:
  bulbs<2, brightness<0x65 (stored /100.0), reverse-delay<0xc9, HID<2,
  debounce<0xc9, steam-reverse<0xc9, hold times BE u16 !=0 <1000,
  sensitivity<5 — change calls `FUN_0000a9a4(FUN_00003644())` /
  `FUN_0000a9f4(FUN_00003680())` —, KD<6 && !=0, anti-touch<2); 0x0b GET mode;
  0x0c SET mode (same value → ack; else store + `FUN_0000a26c(1)` +
  `FUN_0000732c()` reboot; ≥4 → error); 0x0d SET / 0x0e GET layout blocks;
  0x0f restore defaults (0xff → `FUN_0000a7a0` + `FUN_00009504`; else
  `FUN_0000a624(tab)`); 0x10 poll (copies input state from 0x20001814+4..+0xe);
  0x11 SET lighting (`0x20002228+sub*0x30`; sub<5; sub==4 →
  `FUN_00009504`/`FUN_00001698`/`FUN_0000a26c(1)`), 0x12 GET; 0x13 hidden SET
  (state @0x20001714+0x980: byte 1, u16 BE frame[3..4] → +0x981, byte frame[5]
  → +0x983, u32 500 → +0x984; returns ack, no validation); 0x14/0x15 edit
  pair = **Breath Down Time** (BE u16 id @cfg+0x122 = `0x0008`, value ms
  @cfg+0x124; handlers 0x815a/0x8184); 0x16/0x17 lighting-effect modes;
  0x18 GET (handler 0x824e: 24 B from 0x20002350 → reply, then u32
  [cfg+0x17c], u16 [cfg+0x180]; 30-byte reply) / 0x19 hidden SET (handler
  0x827c: reverse, then `FUN_00001698` + `FUN_0000a26c(1)` LED re-render);
  0x04 flash (see §1); 0x0a hidden bootloader-region twin (flash 0x0..0x3000).
- Per-op jump targets (2027-01-01): 0x01→0x7cf4, 0x02→0x7d14, 0x04→0x7d54,
  0x06→0x82a6, 0x09→0x7d34, 0x0a→0x7e12, 0x0b→0x7ee6, 0x0c→0x7ec2,
  0x0d→0x7ef4, 0x0e→0x7fc8, 0x0f→0x8030, 0x10→0x80a0, 0x11→0x80d4,
  0x12→0x810e, 0x13→0x8136, 0x14→0x815a, 0x15→0x8184, 0x16→0x81dc,
  0x17→0x821e, 0x18→0x824e, 0x19→0x827c; unsupported ops →0x7dc4.
- **0x0d does NOT validate the 12-byte token** — firmware memcpys the whole
  33-byte C+B block (`frame+0x14`) to `0x20002379` blindly (tab 1) /
  `0x20002379+0x21` (tab 2).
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
+0x14d lighting-effect modes, +0x122/+0x124 edit id/value (BE u16), +0x164
30-byte 0x18/0x19 block (24 B + u32 @+0x17c + u16 @+0x180), +0x182 kb hold BE u16, +0x184 steam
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

## 4. Hidden opcodes — never send

### The 0x18/0x19 block (30 B) and 0x13 hidden trigger — decoded 2027-01-01

Disassembly of the handlers (see the jump-target list in §3) gives the block
layout:

| offset | size | storage | live default (GET 0x18) |
|---|---|---|---|
| 0 | 24 | `0x20002350` (= cfg+0x164) | six LE f32: `0.0, 1.0, 1.0, 120.0, 1.0, 1.0` |
| 24 | 4 | cfg+0x17c | `28 00 f0 00` (LE u32 `0x00f00028`; u16s 40 and 240) |
| 28 | 2 | cfg+0x180 | `64 00` (LE u16 100) |

- `0x18` GET (handler 0x824e): `memcpy` 24 B from `0x20002350` to the reply,
  then copies the u32 at cfg+0x17c and u16 at cfg+0x180; reply length 0x1e.
- `0x19` SET (handler 0x827c): reverse — stores the 24 B to `0x20002350`,
  the u32 to cfg+0x17c and the u16 to cfg+0x180, then calls
  `FUN_00001698` + `FUN_0000a26c(1)` (same LED re-render path as lighting SET
  sub 4). Never send.
- `0x13` (handler 0x8136): sets byte `1` at `0x20001714+0x980`, stores
  frame[3..4] as BE u16 at +0x981, frame[5] at +0x983, and the constant
  `0x1f4` (500) as u32 at +0x984; acks with no validation. Never send.
- Semantics of both are unknown; the 0x18 values look like LED calibration /
  effect parameters (gains and timings), and the earlier config-map offsets
  `+0x140/+0x144` were a base slip — they are offsets from the lighting-table
  base `0x20002228` (`+0x140` = `0x20002368` = cfg+0x17c).

Implemented in firmware, never sent by the vendor app, never exposed by our
tool's named commands:

| op | what it does | why it is forbidden |
|---|---|---|
| `0x0a` | flash writer for the **bootloader region** (flash 0x0..0x3000), same state machine as 0x04 | can brick the bootloader |
| `0x13` | hidden timer/state trigger (state @0x20001714+0x980: 1, u16 BE frame[3..4], byte frame[5], u32 500) | semantics unknown |
| `0x19` | hidden SET twin of 0x18 (writes 24 B @0x20002350 = cfg+0x164 + u32 cfg+0x17c + u16 cfg+0x180, re-renders LEDs) | semantics unknown |
| `0x09` | GET → bootloader version string | harmless (read-only); the only hidden op that was probed live |

`f2pe set <op> <hex>` forwards **any** opcode without a guard — the only thing
standing between an agent and `0x0a` is the rule in `AGENTS.md`.
