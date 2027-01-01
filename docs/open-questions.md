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
| `0x0d` SET (layout-tab block RMW) | verified 2027-01-01 (Windows hidapi, eAcloud): GET 0x0e 01 → A[7] 00→01 → SET 0x0d → empty ack → readback shows only A[7] changed → restore echoing the latest token → A byte-identical (token changes on every GET, firmware ignores it) |
| `0x14` SET + `0x15` GET (Breath Down Time, edit id `0x0008`, value u16 BE ms) | verified live 2027-01-01 with the **original Windows app + USBPcap capture**: toggling Bulbs Effect → `0x06` SET payload[1] 0→1; editing the field sent `0x14` `00 08 00 02` then `00 08 00 fa`; `0x15` reads `00 08 01 f4` (500 ms). Re-driven end-to-end by `tools/ui_auto_win.ps1` |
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

## Still open

1. **Steam tab combo item lists** — candidate item strings are already in the
   exe `.rdata` at `0x140053024..`: `Square, Fork, Circle, Triangle, L1, R1, L2,
   R2, L3, R3, Share, Options, Touch Pad, PS button, POV UP/Down/Left/Right,
   LeftStick/RightStick Left/Right/Up/Down, L2 5th Axis Left/Right, R2 6th Axis
   Left/Right` (analog axis list at `0x140052f90`: `LeftStick X/Y-axis,
   RightStick Z-axis, RightStick Z rotate-axis, L2 X rotate-axis, R2 Y
   rotate-axis`). Defaults `00 01 02 03 04 05 0b` would then be Square, Fork,
   Circle, Triangle, L1, R1, Options (PS4 Start). Confirm the exact addItem
   order in `FUN_140028470` and the digital knob CW/CCW combo list. Needed to
   make the Steam tab editable. Live sync only.
2. **`0x18`/`0x19` block** (30 B; firmware stores it at `0x20002350`), hidden
   `0x13` timer (500 constant), `0x0b` GET → 1 byte.
3. **The 12-byte token's generation rule** (firmware `0x0d` ignores it — stored
   blindly); meaning of tab1 A[11..15] (firmware-owned, echoed back).
4. **`0E8F:1223` control channel** — confirmed live that the vendor node is
   still found by report descriptor in Keyboard mode; keep an eye on it.
5. **`.cyacd2` support** (alternative Cypress PSoC bootloader format in the
   vendor file dialog) — not captured, unknown handling in the exe.
6. **Firmware RE still to do**: input path / `0x10` reply generator at
   `0x20001814`; QEI knob engine (IRQ84/85, `FUN_00003644`/`FUN_00003680`);
   lighting engine details; mode machine + USB identity descriptors; NVM
   persistence map; bootloader (`0x0a` path, `SS900_FPS_BOOT` string).
7. **Left/right pairing of the four gradient control points** in firmware
   (`DAT_00009814`) — unresolved, so the GUI's V diagram places them by
   convention ([lighting.md](lighting.md)).

## Next steps (suggested order)

1. Steam tab control — extract the combo item lists from `FUN_140028470`.
2. Optional GUI polish: redesign the layout closer to the original exe, in
   smaller sections.

## Non-code follow-ups

- No `LICENSE` file yet — the AUR package marks the license as `custom`; add
  one before distributing binaries publicly.
- The AUR package `f2pe-options-bin` has not been published (template and
  automation are ready — see [releasing.md](releasing.md)).
- No i18n: the GUI is English-only; `languagepack.xml` (EN/中文/JA) is kept as
  a reference from the original app.
