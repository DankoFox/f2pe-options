# Open questions, verified status and next steps

What is known, what has been verified on the real device, and what is left.
History of how each item was resolved: [revision-log.md](revision-log.md).

## Verified on the live device

| what | status |
|---|---|
| Handshake (65-byte hidraw write with leading `0x00` report-ID), all 13 GETs | verified 2026-12-30 (Linux `/dev/hidraw6`) and 2026-12-31 (Windows hidapi) |
| Version `SS1010_SV1_V24_RC_20250124`; bootloader version via hidden GET `0x09` = `SS900_FPS_BOOT_V001_RC_20230424` | verified |
| `0x06` SET (brightness 100→99→100, ack `01`, readback) | verified 2026-12-30, with user consent |
| `0x11` SET (sub0 group0 colour edit, readback, original table restored byte-exactly) | verified 2026-12-30, with user consent |
| `0x0c` mode switch eAcloud ↔ Keyboard & Mouse (device reboots and re-enumerates) | verified |
| `0x0c` mode switch eAcloud ↔ Steam, full round-trip from Linux | verified 2027-01-01: `mode steam` (set_noreply), re-enumeration as `054C:05C4`, vendor node found on interface 1, `0x0b` → `03`, `0e 03` default A3, `knob-set --tab 3 --byte 1=1` (Square→Fork) RMW readback OK, `set 0x0f 03` restore → default A3, `mode eacloud`, final `0x0b` → `00` |
| `0x0d` SET (layout-tab block RMW) | verified 2027-01-01 (Windows hidapi, eAcloud): GET 0x0e 01 → A[7] 00→01 → SET 0x0d → empty ack → readback shows only A[7] changed → restore echoing the latest token → A byte-identical (token changes on every GET, firmware ignores it) |
| `0x14` SET + `0x15` GET (Breath Down Time, edit id `0x0008`, value u16 BE ms) | verified live 2027-01-01 with the **original Windows app + USBPcap capture**: toggling Bulbs Effect → `0x06` SET payload[1] 0→1; editing the field sent `0x14` `00 08 00 02` then `00 08 00 fa`; `0x15` reads `00 08 01 f4` (500 ms). Re-driven end-to-end by `tools/ui_auto_win.ps1` |
| Steam layout (`0x0d` tab 3, 17 B `[03][A3]`) + Steam-mode vendor channel | verified live 2027-01-01: probe RMW flip A3[0]→readback→restore; original app in Steam mode (Steam tab enabled) changed PS4 A Square→Fork → `0x0e 03` readback `03 01 01 02…`; `0x0b` → `03`; `0x0c 00` over the Steam-mode vendor channel back to eAcloud |
| `0x04` flash from this tool | **never executed live**; frame builder validated offline against the capture (`f2pe selftest`) |
| Offline: all 142 captured config frames rebuild byte-identically from `(op, payload, rand)` | `tools/offline_selftest.py` → `ALL OK` |

## Done

- Crypto, framing, handshake key derivation, reply decryption, flash protocol,
  `.skystar` container ([protocol.md](protocol.md), [firmware.md](firmware.md)).
- `0x06` global state, all 14 bytes mapped ([protocol.md §4](protocol.md)).
- `0x0d`/`0x0e` layout-tab field maps for tabs 1–3 incl. the 12-byte token
  ([layout-blocks.md](layout-blocks.md)).
- `0x11`/`0x12` lighting table, swatch order and defaults; `0x16`/`0x17`
  effect-mode enum ([lighting.md](lighting.md)).
- `0x0f` restore-defaults values, `0x0c` mode-select values.
- Firmware: MCU identification, full dispatcher census incl. hidden opcodes,
  RAM/config map ([firmware.md](firmware.md)).
- `0x0d` layout-tab RMW write live-verified (2027-01-01); `knob-set` gate removed,
  readback verification added.
- **Breath Down Time** (Bulbs Effect time, ms) = `0x14`/`0x15` edit pair, id
  `0x0008`: `lineEditBreathDownTime` (@ui+0x628, default text `200`) → slot
  `0x140027e00` (`toInt` base 10 → dev+0x210) → `FUN_1400034d0` sends
  `<u16 BE id><u16 BE value>`; id/value loaded from the `0x15` GET reply;
  UI default `200` is overwritten on read-all with the device's value (live:
  500 ms). `checkBoxBulbs` (@ui+0x5c8) gates the widget. Confirmed by offline
  disassembly of the exe (2027-01-01).
- Linux hidraw access (udev rule, 65-byte write), GUI with all tabs, packaging
  (wheel/sdist, PyInstaller tarball/AppImage/deb, AUR template, CI).
- **Steam tab combo item lists extracted** (2027-01-01, from retranslateUi
  FUN_140028470): PS4 button combos and the digital knob CCW/CW combos share
  the same 30-item list (Square, Fork, Circle, Triangle, L1..R3, Share,
  Options, Touch Pad, PS button, POV UP/Down/Left/Right, stick directions,
  L2 5th/R2 6th Axis L/R); analog knob combos have 6 items — full tables in
  [layout-blocks.md](layout-blocks.md).
- **Steam tab wire path verified** (2027-01-01): `0x0d` tab 3 is a 17-byte
  payload `[03][A3]` (app sender drops to len 0x11 for tab 3; firmware 0x7ef4
  copies 16 B A3 → `cfg+0x2c`); probe RMW flip/readback/restore and the
  original app in Steam mode (Steam tab enabled, PS4 A Square→Fork →
  `0x0e 03` = `03 01 01 02…`) both confirm it. **Steam mode has a vendor
  channel** on interface 1 of `054C:05C4` (usage page 0xFF00, report descriptor
  with an extra `15 00 26 ff 00 75 08 95 40` block before the output collection);
  handshake + GET/SET work there, `0x0b` returns the mode byte (`03` Steam,
  `00` eAcloud), and `0x0c` over it switches back to eAcloud without the
  physical combo. The original app gates gameplay tabs by mode (Steam tab
  disabled while in eAcloud).
- **Steam mode fully implemented on Linux** (2027-01-01): descriptor-prefix
  vendor-node discovery (`is_vendor_descriptor`), CLI `mode steam`/`knob-set
  --tab 3`, editable GUI Steam tab — all live-verified end-to-end (see the
  `0x0c` eAcloud ↔ Steam row above). Kernel caveat: `hid_playstation` claims
  `054C:05C4` and unbinds after a failed DS4 probe; workaround in
  [troubleshooting.md](troubleshooting.md#steam-mode-hid_playstation-kills-the-vendor-hidraw).
- **HID Support byte (`0x06` payload[4]) live-tested** (2027-01-01): toggled
  0↔1 in eAcloud and keyboard mode with readback verification — **no
  observable behavioral effect**. eAcloud: same hidraw nodes, identical
  evdev capabilities (13 joystick buttons + X/Y/Z/RZ/HAT0X/HAT0Y),
  identical MSC_SCAN + EV_KEY event streams for buttons, knob sweeps
  ABS_X/ABS_Y 0–255 either way. Keyboard mode (0E8F:1223, interface 0 =
  report-ID-2 keyboard, 44 key-array slots): both HID on and off, the
  interface emits the tab-2 mapped keys for every button press (d/f/j/k/c/m/
  ENTER, baseline-subtracted raw-report capture on the hidraw node). Purpose
  unknown; the "Spixxtxxls" accessory tooltip guess is unverified. The device
  was restored to eAcloud, HID off, after testing.
- **Hidden `0x18`/`0x19` block + `0x13` trigger disassembled** (2027-01-01):
  handler addresses for every opcode mapped from the dispatcher TBB;
  `0x18`/`0x19` is a 30-byte block (24 B @`0x20002350` = cfg+0x164, u32
  cfg+0x17c, u16 cfg+0x180; SET re-renders LEDs via `FUN_00001698` +
  `FUN_0000a26c(1)`); `0x13` writes a 6-field state block at
  `0x20001714+0x980` with a hard-coded 500 constant. Layout in
  [firmware.md](firmware.md#the-0x1819-block-30-b-and-0x13-hidden-trigger--decoded-2027-01-01);
  semantics still unknown. See
  [handoff-firmware-open-questions.md](handoff-firmware-open-questions.md).

## Still open

1. **`0x18`/`0x19` block semantics** (30 B; layout decoded: 24 B six floats
   @cfg+0x164, u32 cfg+0x17c, u16 cfg+0x180; SET re-renders LEDs) and the
   **hidden `0x13` trigger** (state @`0x20001714+0x980`, hard-coded 500) —
   who reads those values and what they control.
2. **The 12-byte token's generation rule** (firmware `0x0d` ignores it — stored
   blindly); meaning of tab1 A[11..15] (firmware-owned, echoed back).
3. **`0E8F:1223` control channel** — confirmed live that the vendor node is
   still found by report descriptor in Keyboard mode; keep an eye on it.
4. **`.cyacd2` support** (alternative Cypress PSoC bootloader format in the
   vendor file dialog) — not captured, unknown handling in the exe.
5. **Firmware RE still to do**: input path / `0x10` reply generator at
   `0x20001814`; QEI knob engine (IRQ84/85, `FUN_00003644`/`FUN_00003680`);
   lighting engine details; mode machine + USB identity descriptors; NVM
   persistence map; bootloader (`0x0a` path, `SS900_FPS_BOOT` string); consumer
   of the Breath Down Time value (`cfg+0x124`).
6. **Left/right pairing of the four gradient control points** in firmware
   (`DAT_00009814`) — unresolved, so the GUI's V diagram places them by
   convention ([lighting.md](lighting.md)).

## Next steps (suggested order)

1. Resume the firmware investigation from
   [handoff-firmware-open-questions.md](handoff-firmware-open-questions.md)
   (0x18/0x19 consumers, 0x13 fields, token rule, tab1 A[11..15], cfg+0x124
   consumer, QEI/input/lighting engine).
2. Optional GUI polish: redesign the layout closer to the original exe, in
   smaller sections.

## Non-code follow-ups

- No `LICENSE` file yet — the AUR package marks the license as `custom`; add
  one before distributing binaries publicly.
- The AUR package `f2pe-options-bin` has not been published (template and
  automation are ready — see [releasing.md](releasing.md)).
- No i18n: the GUI is English-only; `languagepack.xml` (EN/中文/JA) is kept as
  a reference from the original app.
