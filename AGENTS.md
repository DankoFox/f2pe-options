# F2PE-Options native Linux port

Native Linux reimplementation of Gamo2's `F2PE-Options-V2.2.exe` (FAUCETWO
Portable config/flash tool, VID:PID 1CCF:1014). The Windows app is a Qt5 GUI
that talks to the controller over HID; the wire protocol has been fully
reverse-engineered offline from the captures in `captures/` and from the binary
itself. See `docs/protocol.md` for the authoritative protocol specification.

## Ground rules (for agents working here)

- **Never send exploratory writes to the device.** The controller is plugged
  into this Linux machine and holds the latest firmware
  (`SS1010_SV1_V24_RC_20250124`). Start read-only (handshake + GET queries only).
  Any SET command must first be generated and validated offline (`--dry-run`,
  checksum + AES round-trip + match against `work/decrypted_config.txt`).
- **Flashing is last-resort.** `f2pe.py flash` defaults to dry-run;
  `--flash` requires explicit confirmation, image length `<= 0x19000`, checksum
  verification, and must only use the vendor channel interface.
- **Do not write to the wrong hidraw node.** The vendor control channel is the
  F2PE hidraw node whose report descriptor is
  `06 00 ff 09 01 a1 01 19 01 29 40 15 00 26 ff 00 75 08 95 40 81 00 19 01 29 40 91 00 c0`
  (interface 2, endpoints `0x81` IN / `0x02` OUT). Interface 0 is the gamepad
  (`hidraw1` style, report ID 1). Locate by sysfs every time, not by number —
  numbers shift when other USB HID devices re-enumerate.
- **No process may hold the vendor channel while the Windows app is running**
  (the device has one host connection at a time; it is on Linux now).
- Do not commit/publish firmware dumps or keys outside this project.

## Environment

- Host: EndeavourOS (Arch), Python 3.13, `.venv/` has `hidapi`, `pefile`,
  `capstone`; pure-python AES in `tools/aes.py`.
- Ghidra 12.2 at `/opt/ghidra`; project `work/ghidra` named `F2PE`, analyzed
  `F2PE-Options-V2.2.exe`. Headless usage:

  ```
  /opt/ghidra/support/analyzeHeadless work/ghidra F2PE \
    -process F2PE-Options-V2.2.exe -noanalysis \
    -scriptPath "$PWD/tools/ghidra_scripts" -postScript Dump.java 0x140003310
  ```
  (pyghidra does NOT work here — Java 25 issue; use the Java scripts.)
- Captures (USBPcap + Wireshark 5 on Windows 11) in `captures/`:
  `config.pcapng` (284 MB, 14:14:14–14:44:14), `config-2.pcapng` (724 MB,
  14:44:14–15:38:19), `config-merged.pcapng` (1008 MB, chronological merge),
  `flash.pcapng` (127 MB, 15:40:29+), `action-log-merged.txt` (timeline),
  `write-timeline.txt` (every non-poll write). t=0 of config-merged =
  14:14:14.67. Device address history: addr2 = 1CCF:1014 eAcloud (until
  t≈2714) → addr5 = 0E8F:1223 Keyboard&Mouse (K&M and Keyboard-only share
  0E8F:1223, told apart by the USB product string "F2PE keyboard&mouse mode" vs
  "F2PE keyboard mode") → addr6 = 1CCF:1014 → addr7 =
  1CCF:1014 post-flash. Capture wall clock lags the action log by ~1–2 s.

## Layout

```
f2pe/                          installable package: core.py (CLI+library), gui.py, aes.py, icon.png
pyproject.toml                 packaging: console scripts f2pe / f2pe-gui, [gui] extra
README.md                      user-facing install/usage/limitations/releasing
f2pe-gui                       checkout launcher (system python3 + PySide6)
packaging/                     standalone build: PyInstaller specs + entry points,
                               Dockerfile.ubuntu22.04, build_standalone.sh,
                               build_appimage.sh, build_deb.sh, build_in_docker.sh,
                               icons, f2pe-gui.desktop, aur/ (f2pe-options-bin + update-aur.sh)
.github/workflows/release.yml  tag v* -> standalone + wheel/sdist -> GitHub Release (+ optional AUR push)
F2PE-Options-V2.2.exe          Windows app (PE32+ x64, Qt5, statically linked hidapi) [ignored]
SS1010_SV1_V24_RC_20250124.skystar   firmware container (AES-ECB, 0x4B000 bytes) [ignored]
languagepack.xml               UI labels (EN/中文/JA)
captures/                      action logs/timeline tracked; raw *.pcapng ignored
docs/protocol.md               protocol spec (read this first)
docs/screenshots/              README screenshots
tools/                         analysis scripts (see docs §8) + compatibility shims
                               (f2pe.py, f2pe_gui.py, aes.py -> f2pe package)
tools/ghidra_scripts/          Survey.java, Dump.java, RefsTo.java
work/                          decrypted corpora, Ghidra project, dumps (*.out) [ignored]
build-standalone/, dist-standalone/, dist-python/   build output [ignored]
```

## Key protocol facts (short form; full detail in docs/protocol.md)

- Control channel = interface 2 (vendor HID usage page 0xFF00, no report IDs,
  64-byte reports): host writes 64-byte frames to EP `0x02`, replies arrive on
  EP `0x81`. On Linux use the matching hidraw node; hidraw write needs a
  leading report-ID `0x00` byte (65-byte write) and read returns 64 bytes.
- Frame: `[len=2+N][op][rand][payload N][zeros][checksum=sum(frame[1..len])&0xff]`.
- Handshake: plaintext pkt1 `12 01 rand R16`; **session key C = AES128_ECB(R, Kstatic)**,
  `Kstatic = 07080c4336575936200c090000000000`. pkt1 reply + pkt2 (`02 02 rand`)
  + all non-poll commands are AES-128-ECB under C. Then 13 GET queries.
- Poll (op 0x10, plaintext, ~60 Hz): `0e 10 seq "get key data"`; reply `0d 10 seq ... 99`.
- GETs: `06` config state (14 B: brightness payload[2], debounce [5], booleans
  [1],[4],[13], sensitivity/KD/last [11..13]); `0e 01/02/03` config blocks;
  `12 00..04` lighting tables (49 B = sub + 12 floats); `15` edit field; `16`
  lighting mode; `18` 30-byte block; `0b` 1 byte.
- SETs: `06` (14 B state), `0c` mode select (`00` eAcloud / `01` Keyboard&Mouse;
  device reboots), `0d` knob/axis 50-byte block, `0f` restore defaults,
  `11` lighting colors (5-frame bursts, sub 0..4 + 12 floats), `14` numeric
  edit (`00 08 <u16 BE>`), `17` lighting mode per zone (4 B).
- Flash (op 0x04): payload `[type][offset u32 LE][data<=52]`: type1 start
  (`offset = bin_len`), type2 chunks of 52 bytes, type3 `[03][sum(bin)&0xff]`,
  type4 commit → device reboots and re-handshakes.
- `.skystar`: 0x4B000 bytes AES-ECB(Kstatic); decrypted JSON at 0, firmware
  binary at 0x19000 (len from JSON `bin_len`, ≤ 0x19000). For V24
  `bin_len=57508`, image identical to `work/flash_img.bin[:57508]`.
- Firmware = **Nuvoton NuMicro M480 (Cortex-M4F)**; dispatcher `FUN_00007c70`
  implements 21 opcodes: app-visible ones + hidden 0x09 (GET → bootloader
  version `SS900_FPS_BOOT_V001_RC_20230424`), 0x0a (flash writer for the
  bootloader region 0x0..0x3000 — never send), 0x13 (timer state), 0x19
  (SET twin of 0x18). 0x0d does not validate the 12-byte layout token.
  Census + RAM map: docs/protocol.md §4e.

## Common commands

One-time host setup for non-root access (hidraw nodes are root:root 0600):

```sh
sudo cp udev/99-f2pe.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw
```

```sh
# offline decrypt / verify against captures
python3 tools/decrypt_capture.py            # -> work/decrypted_config.txt
python3 tools/decrypt_flash.py              # -> work/decrypted_flash.txt, work/flash_img.bin
python3 tools/decrypt_replies.py captures/config.pcapng work/replies_config.txt

# offline round-trip of every captured SET payload -> ALL OK
python3 tools/offline_selftest.py

# native CLI (stdlib + tools/aes.py; works from .venv or system python3)
.venv/bin/python tools/f2pe.py info
.venv/bin/python tools/f2pe.py state
.venv/bin/python tools/f2pe.py set-state --brightness 80
.venv/bin/python tools/f2pe.py lighting-mode
.venv/bin/python tools/f2pe.py flash SS1010_SV1_V24_RC_20250124.skystar --dry-run

# GUI (PySide6 lives in system python3, NOT in .venv)
./f2pe-gui                                  # == python3 tools/f2pe_gui.py
QT_QPA_PLATFORM=offscreen python3 tools/f2pe_gui.py   # headless test
```

## Current state / next steps

- Done: crypto & framing cracked and verified (100% of captured corpus),
  flash protocol, skystar format, GET/SET opcode mapping, reply decryption.
- Live read-only contact VERIFIED on the real device (2026-12-30, /dev/hidraw6):
  handshake (65-byte write with leading 0x00 report-ID) works, version
  `SS1010_SV1_V24_RC_20250124` returned, all 13 GETs return well-formed data.
  Live state: brightness 100, debounce 13, raw `00016408010d0800c800c8000301`;
  its SET payload `01016408010d0800c800c8000301` matches a captured 0x06 SET
  frame exactly. `tools/f2pe.py state` auto-handshakes when needed.
  **No SET command has been sent to the device yet.**
- Live writes VERIFIED (2026-12-30, with user consent):
  * `0x06` SET: brightness 100→99→100, ack `01`, state readback confirmed.
  * `0x11` SET: sub0 lighting table group0 → (0,1,1), ack empty, readback
    confirmed, original table restored byte-exactly.
  * Offline: all 142 captured config frames rebuild byte-identically from
    (op, payload, rand); live state SET payload matches captured corpus.
- New CLI commands: `get OP [hex]`, `set OP hex`, `lighting`, `lighting-set
  SUB [--hsv h,s,v]... [--float i=v]...` (RMW from GET 0x12; sub4 only first
  7 floats are meaningful, tail bytes preserved), `knob` (read-only),
  `lighting-mode [--set b0,b1,b2,b3]` (GET 0x16 / SET 0x17, RMW readback).
  Verified read-only on the live device: `0x16 -> 00010200` = fonts Close,
  buttons Animation effects, side Gradient color, center Solid color.
  `knob-set` is REFUSED unless `--experimental`: the 12-byte tail of the 0x0d
  payload has unknown semantics (changes on every GET 0x0e 01 reply, differs
  from the captured SET tail) — do not write 0x0d until this is understood.
- Decoded (see docs/protocol.md §4, §4c, §4d):
  * `0x16`/`0x17` = lighting-effect mode bytes `[fonts(0=Close,1=Open),
    buttons(0=Solid,1=Animation), side(0=Solid,1=Solid breathing,2=Gradient,
    3=Gradient breathing), center(0=Solid,1=Breathing)]` (defaults `00 01 02 00`
    = live device).
  * `0x0d`/`0x0e` = layout-tab block `[tab 1/2/3 = K&M/Keyboard/Steam][A16][C32][B1]`
    (FUN_140003980 writes it, FUN_140002670 parses GET reply, FUN_14001e660 is
    the UI map-button handler). Tab1: A[0..6] = key codes for buttons
    A,B,C,D,FX_L,FX_R,Start (HID usages: 0x07=d, 0x09=f, 0x0d=j, 0x0e=k,
    0x06=c, 0x10=m, 0x28=Enter, 0x1d=z); C[0..20] = 3 extra key codes per
    button (4-key combos); A[7]=VOL-L axis combo (0 Mouse X, 1 Mouse Y),
    A[8]=VOL-L reverse, A[9]=VOL-R axis combo, A[10]=VOL-R reverse (slot
    FUN_140021d20); A[11..13] = ff ff ff, A[14..15] = 07 09 (firmware-owned).
    C[21..31]+B = 12-byte device token from the last GET 0x0e 01 reply,
    echoed unchanged in SET. Tab2: A[7..10] = VOLR/VOLL/VORR/VORL key codes,
    extra keys in C[21..31]+B. Tab3 (Steam): 16-byte A3 — A3[0..6] = PS4
    button combos, A3[7]/A3[11] = left/right knob mode (0 analog, 1 digital),
    A3[8]/A3[12] = knob reverse, A3[9..10]/A3[13..14] = left/right knob
    outputs (analog: combo index+0x1e; digital: CCW/CW combos), A3[15] unused.
  * `0x11`/`0x12` = lighting table: 5 subs × 12 LE floats = 20 HSV triples
    (H degrees, S/V 0..1), k = sub*4 + group; exact swatch order k=0..17 from
    MainWindow ctor widget arrays: BT-A, BT-B, BT-C, BT-D, FX_L, FX_R, Start,
    TextBackground ("All 8 lights"), LeftSide, RightSide, Center1, Center2,
    LeftKnob, RightKnob, Left0Side, Left1Side, Right0Side, Right1Side
    (k18/19 unused garbage); see docs/protocol.md §4d.
  * `0x0f` = restore defaults for tab: 1 K&M, 2 Keyboard-only, 3 Steam,
    `ff` lighting defaults (app sends ff); triggers re-handshake.
  * `0x0c` = mode select 1 byte: 0 eAcloud, 1 Keyboard&Mouse, 2 Keyboard-only,
    3 Steam (combo items "eAcloud Layout"/"Keyboard & Mouse Layout"/
    "Keyboard Layout"/"Steam Layout"); only 00/01 captured live.
  * `0x06` SET fully mapped (see docs §4): [1] Bulbs Effect, [2] brightness,
    [3] Reverse Delay `1<<idx` (1/2/4/8/16/32 ms), [4] HID Support,
    [5] Debounce ms, [6] Steam Reverse Delay `1<<idx`, [7..8] Keyboard Hold
    Time BE u16, [9..10] Steam Hold Time BE u16, [11] Sensitivity 0..3,
    [12] KD Debounce idx+3 (Default/4ms/5ms), [13] Anti-accidental touch.
- Packaging (2026-12-30): code lives in installable package `f2pe/`
  (`core.py`, `gui.py`, `aes.py`, console scripts `f2pe` / `f2pe-gui`,
  optional extra `[gui]` = PySide6); `pyproject.toml` + `MANIFEST.in` added;
  `tools/f2pe.py`, `tools/f2pe_gui.py`, `tools/aes.py` are compatibility
  shims; `tools/offline_selftest.py` imports the package from repo root.
  Tested wheel + sdist build (`python3 -m build --no-isolation`) and install
  in a temp venv (CLI + GUI start offscreen); sdist excludes vendor binaries,
  firmware, captures and `work/`. README rewritten with install/usage/
  limitations; screenshots in `docs/screenshots/`.
- GUI BUILT: `f2pe/gui.py` (shim `tools/f2pe_gui.py`; PySide6, run with
  system `python3` or `./f2pe-gui`; `.venv` has no PySide6). Layout: status bar → persistent Mode
  selector bar → persistent Globe setup panel (two-column, applies to every
  mode) → 5 tabs (Keyboard & Mouse / Keyboard / Steam read-only / Light Setup /
  Firmware); worker thread, all
  SETs verified by readback, activity log. Tested offscreen against the live
  device (read-all, state decode, lighting-mode, swatches, blocks, firmware
  preview; live brightness 100→99→100 restored to 100). Screenshots
  `work/gui_preview_globe.png`, `work/gui_preview_light.png`.
  `tools/offline_selftest.py` round-trips every captured SET payload -> ALL OK.
  `README.md` added.
- GUI polish (2026-12-30, UI only): Light Setup tab mirrors the original exe
  geometry/labels (groups: buttons [VOL-L/START/VOL-R, BT-A..D, FX-L/FX-R],
  fonts [All 8 lights], side [Left/Right or ↖↙↗↘ disabled by side mode],
  center [Center1/2], combos at (270,35), Restore default at (391,538));
  color bars under buttons show live colour. Keyboard tabs have a help header
  and per-row "Record…" key-combination capture dialog; tab-2 rows named
  VOL-L CW/CCW (VOLR/VOLL), VOL-R CW/CCW (VORR/VORL). Docs §11 updated.
- GUI polish #2 (2026-12-30, UI only): keyboard tabs now use readable key-name
  QComboBox pickers instead of hex spinboxes (Key 1 main + Keys 2–4, up to 4
  held together; Record… fills them from a real key combination); `f2pe.py`
  `_KEY_NAMES` extended (PrintScreen/ScrollLock/Pause/Insert/Home/PageUp/
  Delete/End/PageDown/NumLock/Keypad /*-+/Enter). Light Setup side group now
  show/hides the inactive set (solid Left/Right vs gradient ↖↙↗↘) instead of
  greying it out, so the two overlapping button sets no longer draw over each
  other. Screenshots `work/gui_preview_kb3.png`, `work/gui_preview_light3.png`.
- GUI polish #3 (2026-12-30, UI only): status bar has a colored status dot
  (green=connected, amber=busy/reconnecting, red=disconnected/error) via
  `_set_status(text,color)`; Activity log got a header with a Clear button;
  keyboard tabs now show a live 'Will send' preview column (joined key names
  per row) and the Apply button gains a '●' when there are unsaved changes;
  brightness spin shows a '%' suffix. Committed `f4dfe23`.
- GUI polish #4 (2026-12-30, UI only): mode selector moved to a persistent top
  bar; Globe setup became a persistent always-visible panel above the tabs
  (two-column compact grid) since it applies to every mode; tabs reduced to 5
  (Keyboard & Mouse / Keyboard / Steam / Light Setup / Firmware); mode bar +
  globe panel disable when disconnected. Committed `a0a191e` + `ea1caf2`.
- GUI polish #5 (2026-12-30, UI only): tooltips fixed so hovering labels works
  too (labels + controls both get the tip; `_FastTooltipStyle` proxy style cuts
  wake-up delay to 250 ms); globe checkboxes carry their own labels (no
  duplicate "Label: [ ] Label"); Light Setup tab re-laid out with Qt layouts
  (no absolute geometry): 590–620 px column centred in the scroll area, groups
  full width with 16 px inner margins, 12 px vertical spacing, buttons rows
  centred, effect combos right-aligned at 250 px, Restore default full-width
  under the groups; labels/tips on all groups/controls.
- GUI polish #6 (2026-12-30, UI only): Light Setup side group now shows a
  ~70° V-shaped diagram (`SideLightDiagram`, left bar '\', right bar '/', each
  bar 35° from vertical) painted with the live side colours. Solid modes put
  LeftSide/RightSide swatches on the bar centres; gradient modes put
  Left0/Left1 on the '\' ends and Right0/Right1 on the '/' ends. Colours
  update live after read/apply.
- GUI polish #7 (2026-12-30, UI only): Light Setup compacted into a 2x2 grid
  (buttons | side on top, fonts | center below); each group has its swatches
  centered above an effect row (label + expanding combo), Restore default
  spans both columns; page 760–1000 px wide.
- Next: relax `knob-set` refusal after a live-tested 0x0d RMW write
  (GET 0x0e 01 → modify A → SET, echoing C/B); Steam tab control (needs combo
  item lists); optional GUI polish (redesign layout closer to the original exe,
  possibly in smaller sections).
- Remaining lower-priority questions: Steam tab combo item lists/digital knob
  combo names, 0x0b/0x18 blocks, 0x14/0x15 edit ids, `.cyacd2`,
  0E8F:1223 K&M channel on Linux (keyboard modes share 0E8F:1223, use product string),
  Bulbs Effect / Breath Down Time wire field (lineEditBreathDownTime @ui+0x628,
  default '200' ms — not in the 14-byte 0x06 payload).
- Firmware RE (decrypted `work/flash_img.bin`, Cortex-M4F Nuvoton M480, Ghidra):
  command dispatcher `FUN_00007c70`, lighting storage `DAT_00008490 + sub*0x30`
  (Left0/Left1 @ +0xA8/+0xB4, Right0/Right1 @ +0xC0/+0xCC; mode bytes +0x120/
  +0x126/+0x14c/+0x14d), LED apply `FUN_0000a26c`, gradient render
  `FUN_00009504`. Physical LEDs are only Left/Right/Center Side — no gradient
  sub-LEDs. Confirms host tool is byte-correct; the reported "left gradient
  ignores color" is firmware-side. See docs/protocol.md §4d.
  **Root cause + fix (2026-12-30):** firmware dispatcher stores every 0x11 sub
  but only re-renders LEDs on sub==4; our single-sub writes exposed it (the
  vendor app sends all 5 subs). Fixed in `f2pe.commit_lighting()` (re-send
  sub 4) wired into CLI `lighting-set` and GUI `op_set_lighting`.
- Mode switch fix (2026-12-30): `0x0c` mode switch now fire-and-forget
  (`Device.set_noreply`) since the device reboots/re-enumerates (old code
  raised `OSError: [Errno 5] EIO` on the reply read). `find_vendor_hidraw_info()`
  returns (path, vid, pid); GUI detects the current mode from VID:PID
  (`MODE_BY_PID` 1CCF:1014=0 / 054C:05C4=3 Steam =
  DualShock 4 spoof; K&M and Keyboard-only share 0E8F:1223, told apart by the
  USB product string via `resolve_mode()`), shows `mode +
  %04X:%04X` in the status bar, sets the
  mode combo, and auto-reconnects after a switch. Verified offscreen: status
  `eAcloud Layout 1CCF:1014`, cb_mode index 0, worker mode 0.
- Auto-detect (2026-12-30): GUI now polls the USB bus (1 s QTimer) and
  auto-connects when the controller is plugged in, disables the whole tab UI
  when it is unplugged (status "Not connected — waiting for controller…"), and
  re-reads when it detects a VID:PID change (mode switch). Startup with no
  device still shows the error popup once, then keeps polling silently.
- Mode-gated tabs + Steam WIP (2026-12-30): gameplay tabs (Keyboard && Mouse,
  Keyboard, Steam) are only editable when the controller is in that exact mode;
  otherwise a styled notice explains why it is disabled and how to switch.
  Globe setup / Light Setup / Firmware stay always available. Steam is greyed
  out in the mode combo (not choosable) and its tab always shows a WIP notice.
- Steam mode = DS4 spoof (2026-12-30): in Steam Layout the controller
  re-enumerates as a genuine Sony DualShock 4 `054C:05C4` and exposes NO
  vendor control channel, so it cannot be reached over USB. `f2pe.detect_steam_ds4()`
  detects it and the CLI/GUI now print "hold Start+FX-L+FX-R+BT-A for 3 s to
  return to eAcloud" instead of "node not found". Physical mode combos
  (hold >3 s, lights flash on success): BT-A=eAcloud, BT-B=K&M, BT-C=Keyboard,
  BT-D=Steam; Start+FX-L+FX-R alone shows the current mode.
- Standalone Linux release packaging (2026-12-30): PyInstaller builds produce
  Python-free x86_64 binaries via `packaging/build_standalone.sh` (CLI onefile,
  GUI onedir, Qt plugins + icon included). `packaging/build_in_docker.sh` runs
  the build in an Ubuntu 22.04 container (glibc 2.35 baseline) and emits
  `dist-standalone/f2pe-options-<ver>-linux-x86_64.tar.gz`, `.AppImage` and
  `f2pe-options_<ver>_amd64.deb` (`packaging/build_appimage.sh`,
  `build_deb.sh`). App owns icon `f2pe/icon.png` (`packaging/icons/`).
  Key fix: `libexpat.so.1` is filtered out of the PyInstaller GUI bundle so
  system libfontconfig on newer distros (Arch) loads without ABI mismatch.
  Verified: tar CLI `f2pe selftest` OK, tar/AppImage GUI and CLI live read-only
  on `/dev/hidraw6`, `.deb` installed + GUI offscreen/xcb (xvfb) in clean
  Ubuntu 22.04, AUR PKGBUILD built with `makepkg` and `.SRCINFO` matches
  `makepkg --printsrcinfo`. AUR files in `packaging/aur/` (`PKGBUILD.in`,
  `.SRCINFO.in`, `update-aur.sh` -> `f2pe-options-bin/`), GitHub Actions
  `.github/workflows/release.yml` on tag `v*` creates a GitHub Release and
  optionally pushes AUR with `AUR_SSH_PRIVATE_KEY`. GitHub repo is
  `DankoFox/f2pe-options` (origin is `git@github.com:DankoFox/f2pe-options.git`);
  release `v0.1.0` is published and the committed AUR PKGBUILD/SRCINFO point at
  its tarball (sha256 `24285c19...`). Built artifacts are untracked under
  `dist-standalone/`; AUR not yet published.
- Firmware RE round 2 (2026-12-31, docs/protocol.md §4e): MCU = Nuvoton
  NuMicro M480 (Cortex-M4F; peripheral bases + IRQ handlers 16-21/32/40/42/
  53/84/85 match M480.h). Dispatcher FUN_00007c70 census: 21 opcodes
  implemented (0x01,02,04,06,09,0a,0b,0c,0d,0e,0f,10,11,12,13,14,15,16,17,
  18,19; hidden 0x09/0x0a/0x13/0x19 never sent by the app). Live read-only
  probe 2026-12-31 (Windows hidapi): handshake + GETs OK; op 0x09 →
  `SS900_FPS_BOOT_V001_RC_20230424` (bootloader version); state brightness
  45, debounce 8; 0x0e 01 token per-session random. Remaining: input path
  (0x10 reply generator @0x20001814), QEI knob engine (IRQ84/85,
  FUN_00003644/3680), lighting engine, mode machine/USB descriptors, NVM
  map, 0x13/0x18/0x19 semantics, 0x14/0x15 edit id meaning.
