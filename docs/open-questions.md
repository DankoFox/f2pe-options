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
- **Hidden opcode semantics resolved** (2027-01-01, corrected 2027-01-02):
  the `0x18`/`0x19` six floats (cfg+0x164..+0x178) are stored/echoed but have
  no firmware reader; tail cfg+0x17c (40) and cfg+0x17e (240) drive the
  Start-button 13-LED sequence/fade in `FUN_000058a4`; cfg+0x180 (100) is
  copied to state+0x9d4, decremented by the TMR0 ISR which sets state+0x9c4=4
  while nonzero; `0x13`'s state+0x984 countdown (500) is decremented by the
  TMR0 ISR and clears the +0x980 flag at expiry. Init forces tail values every
  boot. Details in
  [firmware.md](firmware.md#the-0x1819-block-30-b-and-0x13-hidden-trigger--decoded-2027-01-01).
- **Mode-switch state machine + show-mode overlap hazard** (2027-01-02):
  TMR0 ISR (`0xb02c`) decrements state+0x18; `FUN_0000172c` applies cfg mode
  (`state[0]-1`) and sets state+3=2 (or state+3=3 for show-mode); chord
  release sets state+0x280=50, `FUN_00001adc` saves NVM via `FUN_0000a26c(1)`,
  waits 500 ticks and resets the chip. If an extra BT button is added before
  the show-mode state+0x1c countdown finishes, `state+3=2` is overwritten by
  3 in the same `FUN_0000172c` call, so the save/reset is skipped: live cfg
  mode changes in RAM but NVM and USB identity stay old until replug/0x0c
  mode switch. See
  [firmware.md](firmware.md#mode-combo-detector-fun_00005468).
- **Layout token + tab1 A[11..15]** (2027-01-01): the 12-byte token is stale
  tail of the static 64-byte reply buffer (`0x20003a34+0x29..+0x34`, previous
  reply's AES ciphertext), live-proven; 0x0e never writes it and 0x0d tab 1
  ignores it (copies only 21 B C[0..20]); tab 2 copies all 33 B. Tab1
  A[11..15] are not written by firmware defaults and have no direct readers;
  opaque NVM/echo bytes. See
  [layout-blocks.md](layout-blocks.md#the-12-byte-tail-previously-called-the-token).
- **Breath Down Time consumer + offset fix** (2027-01-01): wire `0x14`/`0x15`
  edit id is cfg+0x15e (default 8) and value cfg+0x160 (default 500), not
  cfg+0x122/+0x124. Both are consumed as fade-step divisors in
  `FUN_0000682c` and `FUN_000058a4` (Breath Down Time uses `(value+8)>>3`).
  See [firmware.md](firmware.md#5-lighting-engines-breath-down-time-gradient-pairing).
- **Gradient control-point pairing resolved** (2027-01-01): `FUN_00009504`
  reads Left0Side/Left1Side/Right0Side/Right1Side and pairs adjacent entries
  (Left0→Left1, Right0→Right1) into two 7-pixel ramps at `0x200020fc` and
  `0x20002150`; `FUN_00000914` consumes them via LED arrays `0x20000d17` /
  `0x20000d1e`. See [lighting.md](lighting.md#firmware-side-lighting-model).
- **LED 39-channel map / per-pixel audit + exe hidden-feature hunt**
  (2027-01-02): decoded the 39 RGB output slots (`0x200030c4` HSV working table
  → 117-byte GRB buffer `0x20002fbc`) and all LED index arrays (`d00` buttons,
  `d07` 8 text/background, `d0f..d16` remaining 8 base channels, `d17`/`d1e`
  side pixels, `d25` centers, `d27`/`d34` 13-slot Start sequence sets).
  Arbitrary per-pixel control does **not** exist: side strips can only be a
  7-step linear gradient between two control points or a uniform HID colour;
  no protocol/report writes individual slots. Exe hunt found no hidden device
  feature — only legacy fallback labels (`Work with button light`,
  `Delay Report Start`), the `HID light Support` string, internal combo names
  (`comboBoxBackgroundLightBind`/`comboBoxStartLightMode`), and the
  `FUN_14001b640` single-instance/`tasklist` guard (mutex `StakStar`). See
  [firmware.md](firmware.md#led-channel-map-and-per-pixel-limits-2027-01-02)
  and [reverse-engineering.md](reverse-engineering.md#windows-app-internals-reference).
- **HID Support LED control live-verified** (2027-01-02): in eAcloud with
  HID Support=1, 22-byte OUT reports on interface-1 EP `0x03` directly drove
  all LED groups exactly as decoded (button brightness scalars 0..6, side
  strips A/B RGB 7..18, Center1/2, side fallback 19..21); timeout after
  ~3000 ticks restored configured lighting. HID Support restored to 0 after
  testing (state back to original). See
  [firmware.md](firmware.md#hid-support-byte-cfg0x09--purpose-resolved).
- **HID Support byte purpose + `0x10` input flag writer resolved** (2027-01-02):
  `FUN_00004f2c` debounces 7 GPIO inputs (`0x40004880` offsets 0/4/0x10/0x40/
  0x44/0x48/0x4c) into `state+0x104..+0x10a` (poll bytes 0..6), with
  anti-touch gating. `cfg+0x09=1` enables USBD EP-slot-4 handler
  `FUN_00001bdc` = eAcloud interface-1 HID OUT endpoint `0x03`: a host report
  drives LEDs directly via `FUN_00002adc` (bytes 0..6 button brightness, 7..18
  side/Center RGB, 19..21 side fallback), reverting after 3000 ticks via
  `FUN_00001860`. Keyboard/K&M descriptors lack EP 0x03 and Steam skips it,
  matching the live no-effect result. See
  [firmware.md](firmware.md#hid-support-byte-cfg0x09--purpose-resolved).
- **USB descriptor table reference + physical mode combos** (2027-01-02):
  documented device/config/interface/HID report descriptor offsets for all
  four modes (eAcloud, K&M, Keyboard-only, Steam) incl. which report
  descriptors belong to each interface. Decoded `FUN_00005468` combos:
  Start+FX-L+FX-R+BT-A/B/C/D switch to eAcloud/K&M/Keyboard/Steam (3000-tick
  hold; disabled in eAcloud when anti-touch is on), and
  Start+FX-L+FX-R alone shows the current mode. See
  [firmware.md](firmware.md#mode-combo-detector-fun_00005468) and
  [firmware.md](firmware.md#usb-descriptor-tables-in-the-image).
- **Poll button mapping + HID LED report descriptor live/static confirmed**
  (2027-01-02): live read-only `0x10` poll showed bytes 0..6 = BT-A/B/C/D/
  FX-L/FX-R/Start and bytes 7..8 / 9..10 = left/right QEI raw samples (high
  byte metadata 0x02/0x03, low byte count). The eAcloud HID Support report
  descriptor @`0xd8fb` (34 B) decodes to a no-Report-ID 22-byte Output report
  (22 usages × 8 bits), matching the 22-byte LED payload consumed by
  `FUN_00002adc`. See [firmware.md](firmware.md#hid-support-byte-cfg0x09--purpose-resolved).
- **Input/QEI, config persistence, bootloader region** (2027-01-01):
  QEI sample handlers `0x8b68`/`0x8c2c` write state+0x10b..0x10e so the 0x10
  poll returns raw QEI0/QEI1 16-bit values big-endian at payload bytes 7..10;
  pops decoded (0x9820 mouse axes, 0x9868 Steam layout, 0x99c0 knob hold
  config). Config persists at flash 0x38000..0x387ff (`FUN_0000a26c`); app
  update writes magic `0x5aa56789` at 0x39000; `0x0a` erases/writes bootloader
  region 0x0..0x3000 and differs (no magic write). Mode-combo detector
  `FUN_00005468` decoded (GPIO 0x40004880, 3000-tick hold, state target mode).
  See [firmware.md](firmware.md).

## Still open

1. **`0E8F:1223` control channel** — confirmed live that the vendor node is
   still found by report descriptor in Keyboard mode; keep an eye on it.
2. **`.cyacd2` support**: the exe file-dialog filter string mentions
   `*.cyacd2` and an `.skystar` extension, but no Cypress parser strings/code
   path were found; the known loader requires 0x4B000-byte `.skystar` with
   JSON, so `.cyacd2` appears to be an unused filter entry. Confirm only if a
   sample `.cyacd2` file becomes available.
3. **USB string-index mapping**: the descriptor blobs/configs are documented,
   but the exact string descriptor index → text table (and whether the
   keyboard-mode product string is synthesized from the ASCII literals at
   runtime) was not traced.
4. **Bootloader string origin**: app image holds `SS900_FPS_BOOT` at 0x362c
   (pointer 0x20001998); full live suffix `_V001_RC_20230424` is supplied at
   runtime, static origin unresolved.

## Next steps (suggested order)

1. Optional GUI polish: redesign the layout closer to the original exe, in
   smaller sections. A GUI “LED Lab” tab for the new `f2pe leds` feature
   (pattern preset + sliders/pickers + Stop/restore) is also a natural later
   addition.

## Non-code follow-ups

- No `LICENSE` file yet — the AUR package marks the license as `custom`; add
  one before distributing binaries publicly.
- The AUR package `f2pe-options-bin` has not been published (template and
  automation are ready — see [releasing.md](releasing.md)).
- No i18n: the GUI is English-only; `languagepack.xml` (EN/中文/JA) is kept as
  a reference from the original app.
