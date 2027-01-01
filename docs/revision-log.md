# Revision log (audit trail)

Chronological record of protocol findings and code changes. Wire-level facts
live in the topic pages; this log records *when* and *how* they were
established. Paths: [protocol.md](protocol.md), [layout-blocks.md](layout-blocks.md),
[lighting.md](lighting.md), [firmware.md](firmware.md).

## 2026-12-30 — protocol from captures + Ghidra

- Initial protocol spec from captures + Ghidra (crypto, framing, flash,
  skystar, opcodes, replies).
- First live read-only contact on the real device (Linux hidraw): handshake
  (65-byte write with leading `0x00` report-ID) works, version returned, all
  13 GETs well-formed. Live state SET payload matched a captured `0x06` frame
  exactly.
- Live writes verified with user consent: `0x06` SET brightness 100→99→100
  (ack `01`, readback confirmed); `0x11` SET sub0 group0 → (0,1,1), readback
  confirmed, original table restored byte-exactly. Offline: all 142 captured
  config frames rebuild byte-identically from `(op, payload, rand)`.
- Decoded `0x16`/`0x17` lighting-effect modes and `0x0f` restore-default;
  added `lighting-mode` CLI command. New CLI commands: `get`, `set`,
  `lighting`, `lighting-set`, `lighting-mode`, `knob` (read-only); `knob-set`
  refused without `--experimental` (unknown 12-byte `0x0d` tail).
- Decoded `0x0d`/`0x0e` field map from `FUN_14001e660` / `FUN_140002670` /
  `FUN_140003980` (button key codes, 4-key combos in C, VOL flags, opaque
  token) and the `0x11`/`0x12` lighting table layout and swatch mapping;
  cross-checked against `work/decrypted_config.txt` and
  `captures/action-log-merged.txt`. Dumps: `work/dump_lightcmd.out`,
  `work/dump_lighttab.out`, `work/dump_e660.out`, `work/dump_mwctor.out`,
  `work/refs_lightnames.out`, `work/refs_swatch.out`, `work/refs_mwarray.out`,
  `work/refs_lighttab_fn.out`, `work/refs_layout.out`, `work/refs_btnrgb.out`.
- Round 2 (offline): exact swatch order k=0..17 from the MainWindow ctor
  widget arrays (k7 = TextBackground/"All 8 lights"), `0x0c` mode values
  00..03 from the combo items in `FUN_140028470`, tab1 A[7..10] from slot
  `FUN_140021d20` (action-log labels for VOL-L/VOL-R reverse were swapped),
  tab3 (Steam) field map from `FUN_140021d20` / `FUN_1400227f0`. Dumps:
  `work/dump_knobslots.out`, `work/dump_modeswitch.out`, `work/refs_voLL.out`,
  `work/refs_all8.out`, `work/refs_knob.out`; added `ListFuncs.java`.
- `0x06` field map completed from `FUN_14001edf0` / `FUN_14001ef10` /
  `FUN_140027aa0` / `FUN_140027c20` (`work/dump_stateui.out`,
  `work/refs_statefields.out`).

## 2026-12-30 — GUI

- Built the PySide6 GUI (worker thread, readback-verified SETs, activity log),
  tested offscreen against the live device; `tools/offline_selftest.py`
  round-trips all captured SET payloads (ALL OK).
- GUI polish #1 (UI only): Light Setup mirrors the original exe geometry and
  labels; colour bars under swatches; keyboard tabs gain a help header and a
  per-row "Record…" key-combination capture dialog; tab-2 rows renamed to the
  knob-rotation semantics (VOLR/VOLL = VOL-L CW/CCW, VORR/VORL = VOL-R CW/CCW).
- GUI polish #2 (UI only): keyboard tabs use readable key-name `QComboBox`
  pickers (Key 1 + Keys 2–4) instead of hex spinboxes; `_KEY_NAMES` extended
  (PrintScreen … Keypad Enter); Light Setup side group shows/hides the inactive
  swatch set instead of greying it out.
- Knob-time placement: moved "Reverse Delay" and "Keyboard Hold Time" into a
  "Knob time" group on the Keyboard tab (matches the original exe). Noted that
  `lineEditBreathDownTime` (@ui+0x628, default '200' ms) has no identified wire
  field — added to the open questions.
- GUI polish #3 (UI only): coloured status dot (green/amber/red) via
  `_set_status(text, color)`; activity-log header with Clear; live "Will send"
  preview column; "●" on Apply when dirty; "%" suffix on brightness. Commit `f4dfe23`.
- GUI polish #4 (UI only): persistent Mode bar on top, Globe setup as a
  persistent panel above the tabs, five tabs total; bars disable when
  disconnected. Commits `a0a191e` + `ea1caf2`.
- GUI polish #5 (UI only): tooltips on labels and controls via
  `_FastTooltipStyle` (250 ms wake-up); Light Setup re-laid out with Qt layouts
  (no absolute geometry).
- GUI polish #6 (UI only): `SideLightDiagram` — a ~70° V (left `\`, right `/`,
  each bar 35° from vertical) painted with the live side colours.
- GUI polish #7 (UI only): Light Setup compacted into a 2×2 grid. Commit `97dd188`.

## 2026-12-30 — firmware RE, round 1

- Imported `work/flash_img.bin` into Ghidra (ARM:LE:32:Cortex, base 0x0).
  Located command dispatcher `FUN_00007c70`, lighting storage
  `DAT_00008490 + sub*0x30`, mode bytes, LED apply `FUN_0000a26c`, gradient
  render `FUN_00009504`. Firmware LED model has only Left/Right/Center Side
  (no gradient sub-LEDs) → the reported "left gradient ignores colour" is
  firmware-side. Dumps: `work/dump_fw_cmd.out`, `work/dump_fw_light.out`,
  `work/dump_fw_color.out`, `work/refs_lightmem.out`, `work/refs_gradslots.out`.
- **Firmware lighting commit quirk:** the `0x11` handler re-renders LEDs only
  when sub == 4; single-sub writes were stored but never rendered. Added
  `f2pe.commit_lighting()` (re-send sub 4) to CLI `lighting-set` and GUI
  `op_set_lighting`.

## 2026-12-30 — modes and device handling

- Mode switch `0x0c` is now fire-and-forget (`Device.set_noreply`): the device
  reboots before the ack, which previously raised `OSError: [Errno 5] EIO`.
  Added `find_vendor_hidraw_info()` and mode detection in the GUI status bar
  with auto-reconnect after a switch.
- Auto-detect: the GUI polls the USB bus every 1 s, auto-connects on plug-in,
  disables the UI when unplugged ("Not connected — waiting for controller…"),
  and re-reads on a VID:PID change. `op_close` releases the stale node.
- Steam mode is a DualShock 4 spoof (`054C:05C4`, no vendor control channel).
  Added `f2pe.detect_steam_ds4()`; the tool now explains the physical key combo
  (hold Start+FX-L+FX-R+BT-A >3 s) instead of "node not found". Physical mode
  combos (hold >3 s, lights flash on success): BT-A = eAcloud, BT-B = K&M,
  BT-C = Keyboard, BT-D = Steam; Start+FX-L+FX-R alone shows the current mode.
- Mode-PID corrections (two intermediate fixes, then the definitive one):
  Keyboard & Mouse and Keyboard-only **share `0E8F:1223`** and are distinguished
  only by the USB product string. `find_vendor_hidraw_info()` returns
  `(path, vid, pid, product)`; `resolve_mode(vid, pid, product)` maps
  `1CCF:1014` → eAcloud, `054C:05C4` → Steam, `0E8F` + "mouse" → K&M,
  `0E8F` + "keyboard" → Keyboard-only. `MODE_BY_PID` reduced to the two
  unambiguous PIDs (fallback only). Commit `980f93b` (intermediate).
- Mode-scoped tab gating: gameplay tabs (K&M / Keyboard / Steam) are editable
  only in the matching mode, with an explanatory notice otherwise; Steam is
  greyed out in the mode combo and its tab shows a WIP notice.

## 2026-12-30 — packaging and releasing

- Code moved into the installable `f2pe` package (`core.py`, `gui.py`,
  `aes.py`); `pyproject.toml` + `MANIFEST.in` add console scripts `f2pe` and
  `f2pe-gui` and the `[gui]` extra; `tools/` keeps compatibility shims. Wheel
  and sdist verified to exclude the vendor binary, firmware container, raw
  captures and `work/`. Commit `f934302`.
- Standalone release packaging: PyInstaller builds (onefile CLI, onedir Qt6 GUI)
  in an Ubuntu 22.04 Docker container (glibc 2.35 baseline) produce a tarball,
  AppImage and `.deb` under `dist-standalone/`. `libexpat.so.1` is filtered out
  of the GUI bundle so system libfontconfig works on Arch. App icon
  `f2pe/icon.png`. AUR template + `update-aur.sh`; `.github/workflows/release.yml`
  publishes a GitHub Release on tag `v*` and optionally pushes AUR with the
  `AUR_SSH_PRIVATE_KEY` secret. Commit `5d24616`.
- AUR template pointed at the published `v0.1.0` tarball and repo slug. Commit `4af7527`.

## 2026-12-31 — firmware RE, round 2 + live probe

- MCU = Nuvoton NuMicro M480 (Cortex-M4F; peripheral bases + IRQ handlers match
  `M480.h`). Dispatcher `FUN_00007c70` census: 21 implemented opcodes incl.
  hidden `0x09`/`0x0a`/`0x13`/`0x19`; `0x02`/`0x09` = version strings; `0x0d`
  does not validate the token; RAM/config map + helpers.
- Live read-only probe (Windows hidapi, handshake + GETs): op `0x09` →
  bootloader version `SS900_FPS_BOOT_V001_RC_20230424`; `0x0e 01` token is
  per-session random. Commit `4b0c8a9`.

## 2027-01-01 — documentation restructure

- `docs/protocol.md` split into focused topic pages; safety rules consolidated
  in `AGENTS.md`; user-facing install/usage/release material moved from
  `README.md` into `docs/`. No code or wire facts changed. Commit `88fdb51`.

## 2027-01-01 — live `0x0d` verification

- Windows hidapi live probe (`work/probe_win.py`, eAcloud 1CCF:1014, product
  "Sky Star"): read-only burst matched the 2026-12-31 probe (version V24, state
  brightness 45 / debounce 8, K&M A unchanged). `0x0d` RMW write verified:
  GET 0x0e 01 → A[7] (VOL-L axis) 00→01 → SET 0x0d → empty ack → readback
  shows only A[7] changed and a new random token tail → restore echoing the
  latest GET's token → A byte-identical to the original.
- `knob-set` no longer gated behind `--experimental` and now verifies by
  readback. Doc pointers in `f2pe/gui.py` fixed (`docs/layout-blocks.md`,
  `docs/open-questions.md`); stale claims corrected in `f2pe/core.py`
  (`--dry-run` only for `flash`), `f2pe/gui.py` (built on `f2pe.core`) and
  `udev/99-f2pe-rules` (0E8F:1223). Probe note:
  `work/notes/live-2027-01-01-0d-rmw.txt`.

## 2027-01-01 — Breath Down Time identified; `probe_win.py` promoted

- Offline static RE of `F2PE-Options-V2.2.exe` (capstone disassembly of
  `.text`, no Ghidra needed): `lineEditBreathDownTime` (@ui+0x628, objectName
  string @0x140052ce8) gets default text `200` in retranslateUi
  (translate("MainWindow","200")); slot 0x140027e00 reads it with
  QString::toInt(base 10) into dev+0x210 and queues `FUN_1400034d0`, which
  sends op `0x14` with payload `<u16 BE id @dev+0x20e><u16 BE value @dev+0x210>`
  (len 6, waits ack op 0x14). dev+0x20e/0x210 are initialized from the `0x15`
  GET reply (`00 08 01 f4` → id 0x0008, value 500 ms); read-all formats
  dev+0x210 back into the line edit; `checkBoxBulbs` (@ui+0x5c8) gates the
  widget. So **the 0x14/0x15 edit pair IS the Breath Down Time (ms)** and
  capture action 2.10 (500→250→500) was this field.
- `tools/probe_win.py` promoted from `work/` (Windows hidapi live probe;
  read(n, 0) blocks on this binding → non-blocking + 2 ms poll loop).
- Steam combo item strings located in `.rdata` at `0x140053024..` (Square,
  Fork, Circle, Triangle, L1/R1/L2/R2/L3/R3, Share, Options, Touch Pad, PS
  button, POV …, stick directions, L2 5th/R2 6th Axis) — see
  `docs/open-questions.md` item 1.

## 2027-01-01 — live UI + USB verification of Breath Down Time

- Capture: elevated `tshark -i \\.\USBPcap2` on Windows while the original
  `F2PE-Options-V2.2.exe` was driven through its UI (`work/breath-verify.pcapng`,
  decrypted in `work/breath-decrypted.txt`). Startup burst included `GET 0x15`
  (`02 15 rand`, len 2); toggling **Bulbs Effect** sent `0x06` SET
  payload[1] 0→1 (it enables the breath field); editing the **Breath Down
  Time** field sent `0x14` `00 08 00 02` (2 ms, accidental) then `00 08 00 fa`
  (250 ms). Device restored to bulbs=0 / breath=500 via `tools/probe_win.py`
  (acks `01` / empty; readbacks `00002d…` / `000801f4`).
- `tools/ui_auto_win.ps1` written and verified: UIA AutomationIds are the Qt
  objectName paths; the success popup is a `QMessageBox` inside the main
  window's UIA subtree (`Success` / `OK`); toggle via TogglePattern, edit via
  SetFocus + SendKeys only after foreground + `HasKeyboardFocus` checks.
- Note: GET `0x15`/`0x16`/`0x18` requests are len=2 (empty payload), only
  `0x06`/`0x0b` carry a `0x00` byte — corrected in `docs/protocol.md`.

## 2027-01-01 — Steam tab verified live; Steam mode has a vendor channel

- Static: `FUN_140003980` (0x0d sender) uses payload len 0x32 for tabs 1/2
  and **0x11 (17) = `[03][A3]` for tab 3**; firmware `0x0d` handler @0x7ef4:
  tab 3 copies 16 B `frame+4` → `cfg+0x2c`, no C/B copy, no len-50 check.
- Live probe RMW on tab 3: GET 0x0e 03 → flip A3[0] 0→1 → SET 0x0d
  `03 0101...` → empty ack → readback shows only the flipped byte → restore →
  byte-identical.
- **Steam mode is reachable**: `0x0c 03` re-enumerates the device as
  `054C:05C4` with interface 0 = DS4 gamepad and **interface 1 = vendor
  collection (usage page 0xFF00, usage 1, product "Sky Star")** whose report
  descriptor repeats `15 00 26 ff 00 75 08 95 40` before the output collection
  (not byte-equal to eAcloud's `VENDOR_DESC` — the old "no vendor channel in
  Steam mode" claim was wrong). Handshake + GETs work there: version V24,
  **`0x0b` → `03` (= current mode byte)**, 0x06/0x0e 01/02/03 all answered.
- Original app in Steam mode: mode combo `Steam Layout`, **Steam tab enabled**;
  changing `comboBoxPS4A` Square→Fork made the device's `0x0e 03` read
  `03 01 01 02 03 04 05 0b 00 00 1e 1e 00 00 1f 1f 00`. In eAcloud mode the
  Steam tab widgets are disabled (app gates gameplay tabs by mode). A3 restored
  to default via probe; `0x0c 00` over the Steam-mode vendor channel switched
  back to eAcloud (1CCF:1014) without the physical key combo. No success popup
  was observed in Steam mode (unlike eAcloud).
- `tools/probe_win.py` `find_vendor()` now filters vendor IDs (the Logitech
  receiver 046D:C548 also exposes usage page 0xFF00 / usage 1);
  `tools/ui_auto_win.ps1` gained `click:tab:<name-regex>` and a fixed default
  `-Exe` (PSScriptRoot is empty in PS5.1 param defaults).
- Device wedge note: after a few minutes idle HID writes returned -1 with blank
  product strings; `pnputil /restart-device` left it as VID_0000&PID_0002
  ("Device Descriptor Request Failed"), which only a physical replug cleared.

## 2027-01-01 — Steam combo item lists extracted

- Static parse of retranslateUi `FUN_140028470` (`setItemText(index,
  translate("MainWindow", …))` thunk @0x14004de38): PS4 button combos
  (0x370/0x340/0x348/0x350/0x358/0x360/0x368) and the digital knob CCW/CW
  combos (0x2f8/0x318/0x3b0/0x388) all share the same 30-item list
  (0 Square, 1 Fork, 2 Circle, 3 Triangle, 4 L1, 5 R1, 6 L2, 7 R2, 8 L3,
  9 R3, 10 Share, 11 Options, 12 Touch Pad, 13 PS button, 14 POV UP, 15 POV
  Down, 16 POV Left, 17 POV Right, 18–25 stick directions, 26–29 L2 5th/R2
  6th Axis L/R); analog knob combos (0x2e8/0x3c8) 6 items (LeftStick X/Y,
  RightStick Z, Z rotate, L2 X rotate, R2 Y rotate). Defaults decode to
  Square/Fork/Circle/Triangle/L1/R1/Options (Start = Options) and analog
  indices 0/1. Other combos confirmed: mode 0x5a8 (4), effect combos
  0x4b0/0x4d8/0x510/0x590, reverse-delay 0x280/0x3f8 (1..32 ms), mouse axis
  0xf0/0x108 (X/Y). Tables in `docs/layout-blocks.md`, `docs/lighting.md`.

## 2027-01-01 — Steam mode on Linux: discovery fix, tab-3 payload, editable Steam tab

Implements `docs/handoff-steam-mode.md` (removed after implementation) and
live-verifies the whole Steam path from Linux.

- **Vendor-node discovery**: `find_vendor_hidraw_info()` now matches by
  `is_vendor_descriptor()` — a 22-byte `VENDOR_DESC_PREFIX` shared by the
  eAcloud (`VENDOR_DESC`) and Steam (`STEAM_VENDOR_DESC`) descriptors — so the
  scan finds the vendor channel on interface 1 of `054C:05C4` (Steam mode)
  as well. The no-node message now explains the replug/physical-combo escape.
- **Tab-3 write**: `build_block(3, A, …)` emits the 17-byte `[03][A3]` payload
  (C/B ignored); `parse_block` accepts the 17-byte `0x0e 03` reply.
- **CLI**: `mode` gains `keyboard` and `steam` (all via `set_noreply`, device
  reboots before the ack); `knob-set` gains `--tab {1,2,3}`, tab-3 support,
  a byte-0 guard (the tab selector is not an editable field) and a
  tab-byte-unchanged assertion.
- **GUI**: the Steam tab is now fully editable — 7 PS4-action combos for
  BT-A…START, per-knob analog/digital radio pairs with reverse, analog axis
  or CCW/CW combos, raw-A3 hex view, Apply/Restore; mode gating unified with
  tabs 1–2; Steam WIP popups/gray-out removed.
- **udev**: `udev/99-f2pe.rules` grants the `wheel` group access to `054c:05c4`
  hidraw nodes (Steam mode).
- **Live verification (2027-01-01, Linux, user-approved)**: eAcloud baseline
  (V24, `0x0b`→`00`) → `mode steam` → re-enumeration as `054C:05C4` →
  vendor node found on interface 1 → `0x0b`→`03`, `0e 03` = default A3 →
  `knob-set --tab 3 --byte 1=1` (Square→Fork) readback OK → `set 0x0f 03`
  restore → default A3 → `mode eacloud` → `0x0b`→`00`.
- **Kernel finding** (root-caused from 6.18.71 sources, live-verified):
  `hid_playstation` claims `054C:05C4`, creates the hidraw nodes, then fails
  its DS4 GET FEATURE `0x18` probe (~5 s timeout, `-110`) and unbinds — the
  Steam vendor hidraw only exists during each doomed probe. Blacklisting the
  module is not enough: `hid_have_special_driver[]` makes `hid_generic`
  decline too. Workaround (temporary): blacklist file +
  `/sys/module/hid/parameters/ignore_special_drivers=1` + `drivers_probe` of
  both HID devices — documented in
  [troubleshooting.md](troubleshooting.md#steam-mode-hid_playstation-kills-the-vendor-hidraw).
- Docs updated: protocol.md §1 (prefix match), usage.md (mode choices,
  `knob-set --tab`, Steam tab row), architecture.md (mode-detection flow,
  API table), troubleshooting.md (Steam bullets + hid_playstation section),
  open-questions.md (next steps 1–2 done, live-verification row).

## 2027-01-01 — Bulbs Effect time: GUI field + readback-verified `edit`

- **GUI**: new "Bulbs Effect time" spinbox (50–5000 ms, 50 ms steps) in the
  Globe setup panel next to Brightness. Populated from the `0x15` reply during
  read-all, auto-applied on change via `0x14`, readback-verified through a new
  `set_edit` DeviceWorker op (never sent from the UI thread).
- **CLI**: `f2pe edit VALUE` now verifies the write — GET `0x15` after SET
  `0x14`, exits non-zero on mismatch. New helpers `build_edit(ms)`
  (`00 08 <u16 BE>`) and `parse_edit(raw)` (raw → ms, `None` for foreign ids)
  in `f2pe/core.py`, shared by CLI and GUI.
- **Offline selftest**: `0x14` corpus frames now round-trip through
  `parse_edit`/`build_edit`; explicit checks for the live default (500 ms,
  `000801f4`) and rejection of foreign ids.
- **Live verification (2027-01-01)**: baseline `0x15`→`000801f4` (500 ms) →
  `edit 250` readback `000800fa` verified → `get 0x15` confirms persistence →
  `edit 500` restored, verified.
- Docs updated: usage.md (Globe panel row, `edit` row/example),
  architecture.md (API table: edit-field helpers).

## 2027-01-01 — GUI: Bulbs Effect time gated by the Bulbs Effect tick

- The time spinbox now shares the checkbox's grid entry (checkbox + spinbox
  side by side) and is **enabled only while Bulbs Effect is ticked**
  (`_on_bulbs_toggled` syncs it on every toggle and on read-all populate).
  Unticked, it is grayed out but still shows the loaded `0x15` value.
- Docs updated: usage.md (Globe panel row).

- **GUI polish**: the Bulbs Effect time spinbox shows the bare number; the
  "ms" unit is a plain label beside it, outside the input box.

## 2027-01-01 — HID Support byte: live-tested, no observable effect

- **Experiment** (user-approved, live): toggled `0x06` payload[4]
  (`checkBoxHidSupport`, `f2pe set-state --field 4=0/1`, readback verified)
  in eAcloud and keyboard-only mode, comparing raw hidraw reports and evdev
  event streams.
- **eAcloud mode**: no USB re-enumeration, same hidraw nodes; evdev
  capabilities identical (BTN_TRIGGER..0x12c, X/Y/Z/RZ/HAT0X/HAT0Y); button
  presses emit the same MSC_SCAN + EV_KEY stream; knob sweeps ABS_X/ABS_Y
  0–255 — with HID on AND off.
- **Keyboard mode** (0E8F:1223, interface 0 = report-ID-2 keyboard with 44
  key-array slots): baseline-subtracted raw-report captures on the keyboard
  hidraw node show the tab-2 mapped keys for BT-A/B/C/D, FX-L/FX-R, Start
  (d/f/j/k/c/m/ENTER) with HID **off** (121 novel reports) and with HID **on**
  (1079 novel reports, redo after a first attempt where the user missed the
  press window). The constant ~92 reports/s background flood on that node is
  identical in both states.
- **Conclusion**: the HID Support byte has no observable behavioral effect in
  either testable mode; purpose unknown (possibly for the Spixxtxxls
  accessory). GUI tooltip updated to say so instead of the unverified guess.
- Device restored to eAcloud, HID off, state verified (`0x0b`→`00`,
  byte[4]=`00`).
- Capture tooling lives in `/tmp/opencode/` (`hidpress.py` = phased
  baseline-subtracted keyboard capture); not committed (session scratch).

- **GUI polish**: Key 2/3/4 combo columns in the Keyboard & Mouse and Keyboard
  tabs are now tucked behind a "Show extra key slots (Key 2–4)" toggle,
  hidden by default — the main use is Key 1 (main) + Record. Hidden slots
  still load/save/round-trip unchanged; the "Will send" preview keeps showing
  every key in the row. Docs: usage.md tab rows.

- **GUI redesign (Keyboard & Mouse / Keyboard tabs)**: replaced the tall
  one-widget-per-cell grid + outer scroll area with a compact QTableWidget —
  one row per button (Button | Key 1 (main) | Will send | Record), alternating
  row colors, self-scrolling; Key 2–4 are columns behind the same "Show extra
  key slots" toggle. Mode gating now hides the whole body (table + knob groups
  + Apply row) via a container widget, same as before. Help text reduced to a
  one-liner with the full text in its tooltip.
- **Loud unsaved-changes state**: "Apply changes" now turns orange, bold, and
  gains a ● as soon as anything in the tab is edited (central `_mark_dirty`,
  used by the key rows and the Steam tab); the style and dot clear after a
  verified apply/restore. Previously it was just a barely-visible ● in the
  text.

## 2027-01-01 — GUI: keyboard tabs as controller-shaped pads

- The Keyboard & Mouse / Keyboard tabs drop the one-row-per-button table for a
  **pad grid that mirrors the physical controller** (the same idea as the Light
  Setup tab): one dark rounded card per button — bold name, Key 1 combo, green
  "will send" preview, ● Record — arranged START top-centre, BT-A..D, FX-L/R
  below. The Keyboard tab's VOL-L/VOL-R pads hold their CW/CCW rotation actions
  (7 button pads + 2 knob pads = 11 payload rows).
- Key 2–4 combos live inside each pad, still hidden by default behind the
  "Show extra key slots (Key 2–4)" toggle; the payload contract
  (`layout_widgets[tab]['spins']` in BUTTONS order, previews, apply/record
  helpers) is unchanged, so populate/apply round-trips as before.
- Pads hover-highlight amber (border), matching the dirty-Apply colour.
- Docs updated: usage.md (both tab rows).

- **Theme fix (same day)**: pads originally used hard-coded dark colors, which
  clashed with the light system palette and boxed every label (`QLabel`
  subclasses `QFrame`, so the bare `QFrame {}` rule matched the labels and
  combos stayed light on a dark card). `PAD_QSS` now uses `palette(...)` roles
  only (`window`/`mid`/`base`/`text`/`button`) and a `#pad` object-name
  selector, so the pads follow light and dark system themes like the rest of
  the window; amber hover edge kept.

- **Look aligned with the rest of the settings (same day)**: the per-button
  cards became plain native `QGroupBox`es titled with the button name (same
  group-box language as the Steam tab, Globe panel and Light Setup), the
  custom `PAD_QSS` card style/hover rules were dropped, preview text is plain
  monospace and the capture button is the normal `Record…` label. The outer
  wrapping "Controller" group was removed since each pad is a group box now.

- **Compact record buttons (same day)**: no per-button combo boxes or group
  boxes — each controller button is a small fixed-size record button displaying
  its current key(s) (`D`, `F`, …), arranged in tight centred rows like the
  Light Setup button group (tab 2 adds VOL-L/VOL-R as CW/CCW button pairs and
  START between them). Clicking a button opens the key-capture dialog; Key 2–4
  combo rows still hide behind the "Show extra key slots" toggle. The combos
  remain as hidden data model so the payload plumbing is untouched.

## 2027-01-01 — GUI: intuitive knob direction order + auto tab on mode switch

- Keyboard tab knob pairs now read **CCW on the left, CW on the right**
  (rotation direction: turn left = counter-clockwise, turn right = clockwise),
  with small CCW/CW captions under each button.
- After a successful mode switch (`_on_mode_done` with a reconnected device),
  the matching gameplay tab is selected automatically: Keyboard & Mouse → its
  tab (0), Keyboard → tab 1, Steam → tab 2 (new `MODE_TAB_INDEX` map in
  `f2pe/gui.py`). eAcloud has no layout tab, so the current tab is left alone.
- Docs updated: usage.md (Keyboard tab row, gameplay-tab note).

## 2027-01-01 — Firmware: 0x18/0x19 block + 0x13 decoded, handler map, handoff

- Decoded the dispatcher TBB (`0x7cd6`, table `0x7cda`) for all 21
  implemented opcodes and recorded the handler addresses in
  [firmware.md](firmware.md). Fixed the 0x18/0x19 storage offsets:
  the 24-byte block is at `0x20002350` = cfg+0x164 (config base
  `0x200021ec`), followed by u32 cfg+0x17c and u16 cfg+0x180 — the old
  `cfg+0x140/+0x144` was a base slip from the lighting-table base
  `0x20002228`. Documented the 30-byte live default (six LE floats
  `0,1,1,120,1,1` + `0x00f00028` + `100`) and the SET re-render calls
  (`FUN_00001698` + `FUN_0000a26c(1)`).
- Documented the hidden `0x13` trigger state: byte 1 at `0x20001714+0x980`,
  BE u16 frame[3..4] at +0x981, byte frame[5] at +0x983, u32 500 at +0x984
  (never send). Semantics of both remain unknown guesses.
- Added [handoff-firmware-open-questions.md](handoff-firmware-open-questions.md)
  for the continuation session (state, safety rules, verified facts, handler
  map, tooling, target list) and linked it from open-questions.md next steps.
- Also committed the pending usage.md note about auto-selecting the matching
  gameplay tab after a mode switch.

## 2027-01-01 — Firmware follow-up: hidden-block consumers, token, Breath Down Time, QEI/NVM

- **0x18/0x19 block consumers**: six floats at cfg+0x164..+0x178 have no
  reader anywhere (full xref/constant/literal scan + undecoded-region scan);
  cfg+0x17c (u16 40) = Start-animation trigger interval, cfg+0x17e (u16 240) =
  fade divisor (`>>3` = 30 steps) in `FUN_000058a4` 13-LED sequence;
  cfg+0x180 copied to write-only state+0x9d4. Init forces tail to 40/240/100
  every boot. `0x13` state block @0x20001714+0x980..+0x984 is write-only/dead.
- **Token solved**: 12-byte tail `C[21..31]+B` is stale `0x20003a34` reply
  buffer tail (previous AES ciphertext at 0x29..0x34), not generated or
  validated; live-proven token N+1 == raw reply N ciphertext tail. `0x0d` tab1
  copies only 21 B C[0..20] → cfg+0x18d; tab2 copies 33 B → cfg+0x1ae. Tab1
  A[11..15] (cfg+0x17..+0x1b): not written by defaults, no readers, opaque NVM
  echo (live `ff ff ff 07 09`).
- **Breath Down Time**: corrected config offsets: edit id cfg+0x15e (default
  8), value cfg+0x160 (default 500, ms), not cfg+0x122/+0x124. Both consumed:
  cfg+0x15e ramp-up divisor in `FUN_0000682c`; cfg+0x160 slower divisor in
  `FUN_0000682c` and `((cfg+0x160+8)>>3)` in `FUN_000058a4`.
- **0x16/0x17 mode bytes** confirmed at absolute cfg+0x15c/+0x162/+0x188/
  +0x189 (lighting table-relative +0x120/+0x126/+0x14c/+0x14d); 0x06 full
  field map/validation recorded (cfg+0x182 kb hold, +0x184 steam rev delay,
  +0x186 steam hold, +0x18a magic 0x12, +0x18b sensitivity, +0x18c KD,
  +0x1cf anti-touch).
- **Gradient pairing resolved**: `FUN_00009504` pairs adjacent points
  Left0→Left1 and Right0→Right1, writing 7-pixel ramps to 0x200020fc /
  0x20002150; `FUN_00000914` uses LED-index arrays 0x20000d17 / 0x20000d1e.
  `FUN_00009ac4` timers/steps and cfg+0x14c..+0x158 gradient endpoints mapped.
- **Input/QEI, NVM, bootloader**: QEI handlers 0x8b68/0x8c2c and 0x10 poll
  layout decoded (bytes 7..8/9..10 = raw QEI0/QEI1 big-endian; bytes 0..6
  input flags) plus 0x9820/0x9868/0x99c0 pointer setup; config NVM at flash
  0x38000..0x387ff (`FUN_0000a26c`), app-update magic 0x5aa56789 at 0x39000;
  0x0a bootloader writer range 0x0..0x3000 (no magic write); mode-combo
  detector `FUN_00005468` decoded; `.cyacd2` filter appears unused (no parser
  found). Docs updated: firmware.md, lighting.md, layout-blocks.md,
  protocol.md, open-questions.md, handoff banner.

## 2027-01-02 — Firmware: HID Support purpose + 0x10 input flag writer

- **HID Support (`cfg+0x09`) purpose found**: when mode != Steam and
  `cfg+0x09==1`, USBD endpoint slot 4 handler `FUN_00001bdc` (INTSTS EPEVT4,
  BUFSEG4 0x400c0540) receives host reports from eAcloud interface 1's HID OUT
  endpoint `0x03` (64 B, report descriptor length 34 B), copies to state+0x79
  (length state+0xb9), sets flag `0x20000bba`. `FUN_0000ab50` in eAcloud mode
  compares against the previous report (state+0xba), sets `state+0x4c=2`, and
  `FUN_00002adc` renders the LED output directly from the report: bytes 0..6 =
  brightness scalars for 7 button LEDs; 7..9 / 10..12 = side strip A/B RGB
  (LED arrays 0x20000d17 / 0x20000d1e); 13..15 / 16..18 = Center1/Center2 RGB
  (array 0x20000d25); 19..21 = side fallback RGB; rendered in GRB order.
  `FUN_0000aba4` holds the override for 3000 ticks then `FUN_00001860` restores
  the configured lighting. Explains the live no-effect result in keyboard
  modes (no EP 0x03) and Steam (explicit skip).
- **0x10 poll flag bytes 0..6 writer found**: `FUN_00004f2c` (main-loop tick,
  called from 0xc604) debounces 7 active-low GPIO inputs at `0x40004880`
  offsets 0x00/0x4c/0x48/0x44/0x10/0x04/0x40 into state+0x104..+0x10a, with
  debounce counters 0x20000bf4[0..6], callbacks 0x20000d88..da0 and anti-touch
  gating (cfg+0x1cf, state+0xacc..0xad6). Docs updated: firmware.md,
  protocol.md, open-questions.md.
- **Live poll mapping + HID report descriptor** (same day): read-only `0x10`
  poll with physical presses confirmed bytes 0..6 = BT-A/B/C/D/FX-L/FX-R/Start
  and bytes 7..8 / 9..10 = left/right QEI raw samples (live knob turns changed
  them; high byte metadata 0x02/0x03, low byte count). Decoded eAcloud
  interface-1 HID Support report descriptor @0xd8fb (34 B): no Report ID,
  22-byte Output report (22 × 8-bit usages 1..22) + 1-byte const Input; stray
  local StringMin/StringMax entries (`79 08 89 08`) ignored by parsers. The
  22-byte output matches the 22-byte LED payload used by `FUN_00002adc`.
  Docs updated: firmware.md, protocol.md, open-questions.md.
- **USB descriptor reference + physical mode-combo decode** (same day):
  documented all four USB config descriptor sets and their report descriptors:
  eAcloud @0xd91d (iface0 @0xd88c 111 B gamepad 0x84 IN; iface1 @0xd8fb 34 B
  HID Support 0x03 OUT; iface2 @0xcab4 29 B vendor 0x81 IN/0x02 OUT), K&M
  @0xdb39 (iface0 @0xd9fc 60 B, iface1 @0xda38 65 B, vendor), Keyboard-only
  @0xe005 (iface0 @0xdf44 65 B, vendor), Steam @0xddbf (iface0 @0xdbdc 483 B
  DS4 with 0x84 IN/0x03 OUT, vendor); device descriptors @0xca7c (1CCF:1014)
  and @0xde08 (054C:05C4). Decoded `FUN_00005468` physical chords (active-low
  GPIO words at 0x40004880): Start+FX-L+FX-R+BT-A/B/C/D = eAcloud/K&M/
  Keyboard/Steam after 3000 ticks; Start+FX-L+FX-R alone = show current mode;
  function returns early in eAcloud when anti-touch is enabled. Docs updated:
  firmware.md, open-questions.md.

## 2027-01-02 — Correction: TMR0 ISR consumers + mode-switch overlap bug

- Found the TMR0 ISR (`IRQ32` vector `0xf02d`; file offset `0xb02c`):
  increments tick `0x20000bec`, decrements state+0x18 (mode-switch countdown),
  state+8, state+0x984 (0x13 trigger countdown, clears state+0x980 flag at 0),
  and state+0x9d4 (cfg+0x180 hold countdown; while nonzero forces
  state+0x9c4=4). Corrected earlier "write-only/dead" claims: 0x13's
  +0x980/+0x984 and cfg+0x180 are live timer-driven state; +0x981/+0x983
  still have no readers found.
- Documented mode-switch state machine and a real overlap bug: adding an
  extra BT button before the 3-button show-current-mode countdown finishes
  causes `FUN_0000172c` to apply cfg mode and then overwrite state+3 from 2 to
  3 in the same call. On release state+3==2 is missed, so state+0x280 never
  runs, `FUN_0000a26c(1)` is never called and no reset happens: cfg mode is
  changed in RAM only while USB identity/NVM remain old (appears bricked until
  replug or a normal 0x0c mode switch). Docs updated: firmware.md,
  open-questions.md.

## 2027-01-02 — HID Support LED control live-verified

- Enabled `0x06` HID Support in eAcloud and sent 22-byte interrupt OUT reports
  to interface-1 endpoint `0x03` via libusb (temporary write access to the
  usbfs node; no hidraw node exists for that interface). Verified all report
  fields match firmware decode: button brightness bytes 0..6 (alternating
  255/0 lit exactly BT-A, BT-C, FX-L, Start; 128 dimmed all), side A/B RGB
  bytes 7..12, Center1/2 bytes 13..18, direct side RGB overrides fallback
  bytes 19..21, and side RGB 000 falls back to bytes 19..21 (white). Reports
  stopped → lighting reverted after ~3000 ticks. Restored HID Support=0 and
  verified state back to original `00002d0800080800c800c8000401`; mode stayed
  eAcloud. Docs updated: firmware.md, protocol.md, open-questions.md.

## 2027-01-02 — GUI text fixes: KD = knob/QEI debounce, HID Support purpose

- `FUN_00003f60` compares `cfg+0x18c` (KD) as the minimum tick gap between
  accepted QEI/knob transitions, and cfg+0x18b (Sensitivity) scales QEI counts;
  KD is **knob/QEI debounce**, not keyboard debounce (the exe object name
  `comboBoxKbDebounce` / original `KD:` label is misleading). GUI label changed
  from “Keyboard Debounce (KD)” to “Knob Debounce (KD)”, tooltip clarified,
  core gains `KNOB_DEBOUNCE_NAMES` with `KB_DEBOUNCE_NAMES` alias and
  `knob_debounce` state key (legacy `kb_debounce` kept). Updated HID Support
  tooltip to describe the verified eAcloud HID LED-control endpoint instead
  of “no observable effect / purpose unknown”. Also recorded the live HID LED
  report validation in protocol/open-questions/firmware docs.

## 2027-01-02 — CLI: `f2pe leds raw` / `f2pe leds play` HID LED control

- Added `f2pe/leds.py` (stdlib-only; ctypes libusb-1.0 transport for eAcloud
  interface-1 EP `0x03`, 22-byte report builder/parser, built-in patterns
  breathe/wave/rainbow/alt/reactive with 0x10 poll input) and CLI subcommands:
  - `f2pe leds raw --buttons B0..B6 --side-a R,G,B ... --seconds N --rate HZ`
  - `f2pe leds play PATTERN [--seconds N] [--rate HZ]`
  - `--dry-run` prints the 22-byte report without touching the device.
  Both commands require eAcloud mode, open/claim interface 1 before touching
  config, temporarily set HID Support on (verified readback), always restore
  the previous HID Support byte in `finally` (including Ctrl-C), and rely on
  the firmware’s 3000-tick auto-revert if the host dies. No forbidden hidden
  opcodes used (only 0x06/0x0b reads/writes and plaintext 0x10 polls for
  reactive).
- `udev/99-f2pe.rules` now grants usbfs node access for 1CCF:1014 to `wheel`
  (HID Support LED interface has no hidraw node); docs/installation updated.
- Added offline self-test coverage for report layout/ranges and all patterns;
  live smoke-tested `leds raw`, `leds play breathe` and `leds play reactive`
  on the controller (HID Support restored to 0, state unchanged).
- Added `--speed` multiplier to `leds play` (default 1.0; e.g. `--speed 0.25`
  is 4× slower) for easier visual inspection; docs/usage updated.

## 2027-01-02 — LED channel map, per-pixel limit, exe hidden-string hunt

- Decoded the 39-slot LED model: HSV working table `0x200030c4` (39×12 B)
  converted by `FUN_00004160` to GRB byte buffer `0x20002fbc` (117 B);
  scattered RAM arrays at `0x20000d00..` (flash file offset `0xd750`):
  buttons `d00..d06` = `10,0f,0e,0d,18,16,02`; text/background `d07..d0e` =
  `0c..05` (lighting k=7 in `FUN_000090f4`); remaining base `d0f..d16` =
  `15,14,12,11,00,01,03,04`; side strip A `d17..d1d` = `20..26`; side strip B
  `d1e..d24` = `19..1f`; centers `d25..d26` = `13,17`; Start-sequence sets
  `d27..d33` and `d34..d40` (13 slots each).
- Per-pixel limit: side strips are the only 7-pixel groups; normal gradient
  produces a linear 7-step ramp from two endpoint colours, HID override sets
  all 7 to one RGB; no interface writes arbitrary per-pixel values to the
  output table/buffer.
- Exe hidden-feature/languagepack hunt: no hidden device features. Found
  legacy fallback labels `Work with button light` (fonts/background combo Open
  fallback) and `Delay Report Start` (anti-touch checkbox fallback), retranslate
  text `HID light Support`, internal combo object names
  `comboBoxBackgroundLightBind`/`comboBoxStartLightMode` (no third mode), and
  `FUN_14001b640` single-instance/`tasklist` guard (mutex `StakStar`, scans
  competing configurator process names). Docs updated: firmware.md,
  reverse-engineering.md, open-questions.md.

## 2027-01-02 — Release v0.2.0

- Bumped `__version__` to `0.2.0` (new `f2pe leds` HID LED control CLI, GUI
  KD/HID text fixes, mode-switch overlap documentation, USB/LED maps, and the
  earlier lighting/reverse-engineering updates). Tag `v0.2.0` marks this
  release commit.

## 2027-01-02 — GUI: LED Lab tab (post-v0.2.0 development)

- Added a sixth GUI tab **LED Lab** (built on `f2pe.leds`/`DeviceWorker.op_led_play`):
  pattern selector (`breathe`/`wave`/`rainbow`/`alt`/`reactive`), speed/duration/
  rate controls, 7 button-brightness spinboxes, RGB colour buttons for Side A/B +
  Center1/Center2 + side fallback, live 22-byte report preview, Play/Send/Stop.
  Enabled only in eAcloud mode when connected; temporary HID Support is enabled
  and restored in `finally`; UI blocks read-all/poll-detect while playback runs;
  Stop is responsive via a threading.Event; window close stops playback. Live
  offscreen smoke test played `alt` (5 reports/1 s) and restored state.
  Docs updated: usage.md, architecture.md, open-questions.md.

## 2027-01-02 — GUI LED Lab polish + new pattern modes

- Added new reusable patterns in `f2pe/leds.py`: `aurora`, `comet`, `chase`,
  `police`, `fire`, `strobe`, `off` plus `PATTERN_INFO` friendly titles/descriptions
  and `PATTERN_PRESETS` recommended starting points; CLI/offline tests pick them
  up automatically.
- Reworked the LED Lab UI for clarity: controller-mode badge with one-click
  “Switch to eAcloud” when in another mode, recommended-preset dropdown that
  fills mode/speed/duration/rate, friendly effect-mode dropdown with live
  description, speed slider with × value, clearer playback/status row, custom
  raw report quick presets, All 255/Half/All 0 shortcuts, colour buttons showing
  hex values, and live 22-byte preview. Controls stay gated to eAcloud and
  locked during playback; Stop/close restore HID Support safely.
- Offscreen live tests: instantiated all tabs, preset/mode coupling, custom raw
  preset preview, played `aurora` at 50 % (5 reports/1 s, HID restored), and
  verified Stop cancels and restores HID Support. Docs updated: usage.md.
