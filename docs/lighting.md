# Lighting (`0x11`/`0x12` table, `0x16`/`0x17` effect modes)

Part of the [wire protocol](protocol.md#4-command-opcodes-host--device-on-ep-0x02).
CLI: `f2pe lighting`, `f2pe lighting-set`, `f2pe lighting-mode`. Library:
`parse_lighting` / `build_lighting` / `commit_lighting` in `f2pe/core.py`.

## Colour table (`0x11` SET / `0x12` GET)

5 sub-tables × 12 LE floats = 4 HSV triples each = 20 colour slots. Triple
`k = sub*4 + group` (k=0..19); `H` = hue degrees 0..360, `S`/`V` 0..1.

- The UI shows 18 swatches in fixed order k = 0..17 (from FUN_14001bc70
  MainWindow ctor: display labels `mainwindow+0x68` = `param_1[0xd..0x1e]` copied
  from ui offsets; click buttons `mainwindow+0xf8` = `param_1[0x1f..0x30]`):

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
  floats (`SWATCH_SUB_COUNT = [12, 12, 12, 12, 7]`).
- Display: `QColor::fromHsvF((H+1)/360, S, V)` → stylesheet
  `background-color:rgb(r,g,b);` (FUN_14001f1e0 / FUN_140027490).
- Cross-checked against the 15:34–15:35 colour sweep: k0 = BT-A (red 0,1,1),
  k7 = "All 8 lights" = TextBackground (green 120,1,1), k8 = Left (yellow
  60,1,1), k9 = Right (magenta 300,1,1), k10 = Center1 (blue 240,1,1),
  k11 = Center2 (cyan 180,1,1) — all consistent with the table above.
- Captured default table (k=0..19):
  `0..3=(44.7,0.2,1.0)` warm white; `4,5=(30.7,0.76,0.9)`; `6=(51.9,0.78,1.0)`;
  `7=(0.0,0.0,0.78)`; `8,9=(320.0,1.0,1.0)`; `10=(30.7,0.76,0.9)`;
  `11=(45.1,0.6,1.0)`; `12=(205.8,0.78,1.0)`; `13=(336.0,0.78,1.0)`;
  `14=(30.7,0.76,0.9)`; `15=(45.1,0.6,1.0)`; `16=(30.7,0.76,0.9)`;
  `17=(45.1,0.6,1.0)`; `18,19` = garbage/NaN (unused).
- Live device tables differ from these defaults (user's custom colours).

## Effect modes (`0x16` GET / `0x17` SET)

4 bytes `[b0 b1 b2 b3]`, one byte per Light-setup combo (UI→dev via
FUN_14001efb0 reading combo currentIndex):

| byte | light group | values |
|---|---|---|
| b0 | fonts | 0 = Close, 1 = Open |
| b1 | buttons / START | 0 = Solid color, 1 = Animation effects |
| b2 | side | 0 = Solid color, 1 = Solid color breathing effect, 2 = Gradient color, 3 = Gradient color breathing effect |
| b3 | center | 0 = Solid color, 1 = Breathing effect |

Defaults after restore `00 01 02 00` (fonts Close, buttons Animation, side
Gradient color, center Solid color) = live device GET 0x16. Verified against
writes t=1204.212 (fonts→Close), 1902.608 (side→2), 2043.388 (buttons→0),
2053.394 (fonts→1), 2099.349 (side→2), 2109.305 (side→1), 2119.237 (side→0),
2137.932 (center→0).

The combo item lists (retranslateUi FUN_140028470) match the enums above:
buttons ui+0x4b0 = `Solid color, Animation effects`; fonts ui+0x4d8 =
`Close, Open`; side ui+0x510 = `Solid color, Solid color breathing effect,
Gradient color, Gradient color breathing effect`; center ui+0x590 =
`Solid color, Breathing effect`.

## Firmware-side lighting model

From the decrypted firmware image (`work/flash_img.bin`, ARM Cortex-M4F, Nuvoton
M480 — see [firmware.md](firmware.md)), imported into Ghidra (ARM:LE:32:Cortex,
base 0x0):

- Command dispatcher = `FUN_00007c70` (switch on `frame[1]` opcode); the
  lighting table received via 0x11 is stored linearly at `DAT_00008490 +
  sub*0x30` (48 B / 12 LE floats per sub) — confirming `k = sub*4 + group` and
  the slot addresses: Left0Side = lighting+0xA8, Left1Side = +0xB4,
  Right0Side = +0xC0, Right1Side = +0xCC. The 0x16/0x17 mode bytes are
  **absolute config offsets** cfg+0x15c (fonts, lighting+0x120),
  cfg+0x162 (buttons, lighting+0x126), cfg+0x188 (side, lighting+0x14c),
  cfg+0x189 (center, lighting+0x14d) — config base 0x200021ec, lighting table
  base 0x20002228 = cfg+0x3c. The 0x17 handler stores the four bytes directly
  at those cfg offsets and triggers `FUN_0000a26c(1)` + `FUN_000093a4` +
  state+0x9d9=1.
- The firmware's physical LED model (debug-name table @0x4840, dead data) is
  only: BT-A..D, FX-L/R, Start, 'Light of Left Side R/G/B', 'Light of Right Side
  R/G/B', 'Light of Center1/2 R/G/B', 'Light of Side R/G/B' — **there are no
  Left0/Left1/Right0/Right1 physical LEDs**; the gradient slots are control
  points. Gradient rendering is `FUN_00009504`: it reads the four RGB triplets
  from `DAT_00009814` = `0x200022d0` (lighting+0xa8 = cfg+0xe4) at offsets
  0, 0xc, 0x18, 0x24 — Left0Side, Left1Side, Right0Side, Right1Side — and
  pairs them **adjacently**: Left0→Left1 produces the 7-pixel ramp at
  `0x200020fc`, Right0→Right1 the ramp at `0x20002150` (each 7×3 floats;
  per-channel step `(end-start)/6`). `FUN_00000914` consumes the first ramp
  with LED-index array `0x20000d17` and the second with `0x20000d1e` when side
  mode is 2/3. The two ramp step values are also computed in `FUN_00009ac4`
  from cfg+0x14c..+0x158 (defaults 0.0,1.0,0.0,1.0) divided by 187.0.
- **Breath Down Time / edit pair consumers:** cfg+0x15e (wire `0x14`/`0x15`
  id, default 8) is a ramp-up step divisor in `FUN_0000682c`
  (`step = intensity * brightness / (float)cfg+0x15e`), and cfg+0x160
  (value ms, default 500) is the slower fade divisor:
  `step = intensity * brightness / (float)(cfg+0x160 + 8)` in
  `FUN_0000682c`, and the same with `((cfg+0x160 + 8) >> 3)` in the breath
  ramp of `FUN_000058a4` (≈6× slower). Changing either field changes LED fade
  timing; `0x14` SET calls `FUN_0000a26c(1)`.
- **Config persistence / LED apply:** `FUN_0000a26c(1)` saves the 0x1d0-byte
  config block at flash 0x38000..0x387ff (`0x800` B, 0xff padded) via FMC
  erase/write, and calls `FUN_0000a21c`/`FUN_00001df0` (LED apply); boot init
  reads the same block back into cfg. `FUN_00009504` gradient output is used by
  `FUN_00000914` (side/center engine) and `FUN_000058a4` (button/Start engine).
- **Root cause of "left gradient has no effect":** the dispatcher stores every
  0x11 sub but only re-renders the LEDs when sub == 4 is written
  (`if (param_1[3] == 4) { FUN_00009504(); FUN_00001698(); FUN_0000a26c(1); }`).
  The reference app always sends the full sub0..4 burst, masking this; a
  sub0..3-only edit is stored but never rendered until a later sub-4 write. Our
  tool mirrors the app by re-sending sub 4 after any sub != 4 change
  (`f2pe.commit_lighting()`).
- The host tool is byte-identical to the reference app and the firmware stores
  the left-gradient writes (GET 0x12 readback proves it). The pairing of the
  four control points is now resolved: `FUN_00009504` reads them in table
  order and pairs adjacent entries (`Left0→Left1`, `Right0→Right1`), writing
  two separate 7-pixel ramps (`0x200020fc`, `0x20002150`); see the firmware
  model section above. The GUI's V-diagram placement is therefore consistent
  with the firmware's side-gradient ordering.
