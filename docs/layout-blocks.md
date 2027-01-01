# Layout-tab blocks (`0x0d` SET / `0x0e` GET)

Part of the [wire protocol](protocol.md#4-command-opcodes-host--device-on-ep-0x02).
Decoded from the UI map-button handler `FUN_14001e660` (writes 4 bytes per
button: 1 byte into A + 3 bytes into C) and from `FUN_140002670` (stores the
GET reply into `dev+0x37..0xa8`).

50-byte payload: `[tab][A 16][C 32][B 1]`. `tab` = 1 Keyboard & Mouse,
2 Keyboard-only, 3 Steam (tab 3 has A only, 16 bytes; its GET reply is 17 bytes).
Parsed by `f2pe.parse_block` / built by `f2pe.build_block`; written by the
CLI `knob-set` and the GUI keyboard tabs.

## Tab 1 — Keyboard & Mouse

`A`=dev+0x37..0x46, `C`=dev+0x57..0x76, `B`=dev+0x77.

| field | meaning | UI object |
|---|---|---|
| A[0..6] | first key code of buttons A,B,C,D,FX_L,FX_R,Start | `BtnKeyBoardmapA`..`Start` |
| C[0..20] | extra 3 key codes per button (3 each, same order) → up to 4-key combos | label text `labelMapA`..`labelMapStart` |
| A[7] | VOL-L rotate axis: 0=Mouse X-axis, 1=Mouse Y-axis | `ComboBoxMouseVOLL` (ui+0x108, dev+0x3e) |
| A[8] | VOL-L reverse flag (bool) | `checkBoxVoLL` (ui+0x110, dev+0x3f) |
| A[9] | VOL-R rotate axis: 0=Mouse X-axis, 1=Mouse Y-axis | `ComboBoxMouseVOLR` (ui+0xf0, dev+0x40) |
| A[10] | VOL-R reverse flag (bool) | `checkBoxVOLR` (ui+0x128, dev+0x41) |
| A[11..13] | `ff ff ff` in live GET reply (opaque NVM/echo bytes; firmware defaults do not write A[11..15] and no reader was found) | |
| A[14..15] | `07 09` in live GET reply (same opaque bytes) | |
| C[21..31]+B | 12-byte **stale reply-buffer tail** (not a token; firmware 0x0e never writes it, 0x0d ignores it) | |

Key codes are USB HID keyboard usages (page 0x07): 0x07=d, 0x09=f, 0x0d=j,
0x0e=k, 0x06=c, 0x10=m, 0x28=Enter, 0x1d=z (remap BT-A→Z at 14:53), 0xe2 seen once
(LeftAlt modifier). Default K&M A = `07 09 0d 0e 06 10 28 00 00 01 00 ff ff ff 07 09`
(d f j k c m Enter; A[7]=0 Mouse X, A[8]=0 rev off, A[9]=1 Mouse Y, A[10]=0 rev off).
A[7..10] are written by slot FUN_140021d20 (sources: ComboBoxMouseVOLL→0x3e,
checkBoxVoLL→0x3f, ComboBoxMouseVOLR→0x40, checkBoxVOLR→0x41). Capture note:
merged t=3194.721 (A[10] 00→01) and t=3400.171 (A[8] 00→01) were labelled
swapped in the automation action log ("VOL-L-Reverse" / "VOL-R-Reverse"); the
code mapping above is authoritative.

## Tab 2 — Keyboard-only

`A`=dev+0x47..0x56, `C`=dev+0x78..0x97, `B`=dev+0x98.

A[0..6] = buttons A..Start (same as tab 1); A[7]/A[8]/A[9]/A[10] = VOL-R,
VOL-L, VOL-R-right, VOL-L-left? key codes mapped by `BtnOnlyKeyBoardmapVOLR`
(dev+0x4e), `...VOLL` (0x4f), `...VORR` (0x50), `...VORL` (0x51); the extra 3 key
codes live in C[21..23], C[24..26], C[27..29], C[30..31]+B (so B = 4th byte of
the last button). A[11..15] (`ff ff 00 01 00` live) are not written by the
firmware defaults and are opaque/echoed. Captured default: `07 09 0d 0e 06 10 28 1a 14 13 12 ff ff 00 01 00`
(0x1a=w, 0x14=q, 0x13=p, 0x12=o). Firmware stores tab 2's full 33-byte C+B
block at cfg+0x1ae.

## Tab 3 — Steam

`A`=dev+0x99..0xa8 only (16 B, no C/B; reply 17 bytes).
Captured default `00 01 02 03 04 05 0b 00 00 1e 1e 00 00 1f 1f 00` →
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

Combo item lists (populated in retranslateUi FUN_140028470 with
`setItemText(index, translate("MainWindow", …))`):

- **Analog knob combos** — `comboBoxLeftKnobAnalogOutput` (ui+0x2e8) and
  `comboBoxRightKnobAnalogOutput` (ui+0x3c8), 6 items: 0 `LeftStick X-axis`,
  1 `LeftStick Y-axis`, 2 `RightStick Z-axis`, 3 `RightStick Z rotate-axis`,
  4 `L2 X rotate-axis`, 5 `R2 Y rotate-axis`.
- **PS4 button combos** — A/B/C/D/FX_L/FX_R/Start (ui+0x370/0x340/0x348/0x350/
  0x358/0x360/0x368) — and the **digital knob combos** — left CCW/CW
  (ui+0x2f8/0x318), right CCW/CW (ui+0x3b0/0x388) — all 15 share the same
  30-item list:

  `0 Square, 1 Fork, 2 Circle, 3 Triangle, 4 L1, 5 R1, 6 L2, 7 R2, 8 L3,
  9 R3, 10 Share, 11 Options, 12 Touch Pad, 13 PS button, 14 POV UP,
  15 POV Down, 16 POV Left, 17 POV Right, 18 LeftStick Left,
  19 LeftStick Right, 20 LeftStick Up, 21 LeftStick Down,
  22 RightStick Left, 23 RightStick Right, 24 RightStick Up,
  25 RightStick Down, 26 L2 5th Axis Left, 27 L2 5th Axis Right,
  28 R2 6th Axis Left, 29 R2 6th Axis Right`

  ("Fork" is the app's own item text, presumably a typo for Cross.)

Default decode: A,B,C,D,FX_L,FX_R,Start = idx 0..5,11 = Square, Fork, Circle,
Triangle, L1, R1, **Options** (PS4 Start = Options); both knobs analog
(A3[7]=A3[11]=0), reverse off, left analog index 0x1e→0 = LeftStick X-axis,
right analog index 0x1f→1 = LeftStick Y-axis.

## The 12-byte tail (previously called "the token")

`C[21..31]+B` in tab 1 is **not** generated or validated by the firmware — it
is stale data in the static 64-byte reply buffer `0x20003a34`. The 0x0e 01 GET
handler writes only payload bytes 0..37 (tab + A16 + 21 B of C); the last 12
payload bytes (buffer `0x29..0x34`) are left untouched, then the dispatcher
encrypts the whole 64-byte buffer in place with AES-ECB. On the next GET, the
untouched tail holds the previous reply's ciphertext, which the host decrypts
and sees as 12 pseudo-random bytes. Live verification 2027-01-01: for
consecutive raw encrypted replies `raw1/raw2` and decrypted payloads
`pt2/pt3`, `pt2[0x29:0x35] == raw1[0x29:0x35]` and
`pt3[0x29:0x35] == raw2[0x29:0x35]` (both true). Earlier observations of a
constant token for a whole K&M session and occasional changes are just the
previous reply's ciphertext (a session with only polls/config GETs may repeat
the same buffer content until another 0x0e reply is encrypted).

On 0x0d SET, tab 1 copies only the first 21 bytes (`C[0..20]` = 7×3 extra key
codes) to cfg+0x18d (when payload len is 50) and ignores the 12-byte tail; tab
2 copies all 33 bytes `C[0..31]+B` to cfg+0x1ae (and 0x0e 02 returns all 33
bytes). `f2pe knob-set` still does the RMW GET 0x0e 01 → modify A → SET 0x0d
and echoes the tail harmlessly; verified live 2027-01-01: flipping A[7] changed
only that byte and restoring the original byte returned A byte-identically.
