# F2PE Options — native Linux port

Native Linux reimplementation of Gamo2's `F2PE-Options-V2.2.exe` — configuration,
lighting and firmware tool for the **FAUCETWO Portable** controller (USB
`1CCF:1014` in eAcloud mode; `0E8F:1223` in Keyboard & Mouse / Keyboard-only
modes, distinguished by USB product string; `054C:05C4` in Steam mode, where the
controller presents as a DualShock 4). The Windows app's HID protocol was
reverse-engineered offline from USB captures and the binary; everything here
talks to the controller directly over Linux `hidraw` (no Windows binary, no
hidapi dependency for the CLI).

| Main window | Light Setup | Keyboard & Mouse |
|---|---|---|
| ![Main window](docs/screenshots/main-window.png) | ![Light Setup](docs/screenshots/light-setup.png) | ![Keyboard & Mouse](docs/screenshots/keyboard.png) |

- **Protocol specification:** [`docs/protocol.md`](docs/protocol.md) (authoritative, includes the audit/revision log and open questions)
- **Developer / agent notes:** [`AGENTS.md`](AGENTS.md)

## Requirements

- Linux with `hidraw` support (the vendor control channel is interface 2, HID
  usage page `0xFF00`, no report IDs, 64-byte reports).
- **Prebuilt binaries:** Linux **x86_64**, glibc **≥ 2.35** (Ubuntu 22.04+,
  Debian 12+, Fedora 36+, Arch/EndeavourOS, and other rolling/newer distros).
  No Python is needed on the target machine.
- **Python package:** Python **≥ 3.9** — the CLI and library are **stdlib-only**
  (pure-Python AES in `f2pe/aes.py`); `PySide6` ≥ 6.4 only for the GUI
  (`pip install ".[gui]"`).

## Installation

### Prebuilt release (no Python needed)

Release assets are self-contained PyInstaller binaries built on Ubuntu 22.04
(glibc 2.35 baseline) — **x86_64 only**. Pick whichever fits your distro:

| asset | what it is |
|---|---|
| `f2pe-options-<ver>-x86_64.AppImage` | Single-file GUI; `chmod +x` and run. The CLI is inside too (`--appimage-extract`). |
| `f2pe-options_<ver>_amd64.deb` | Debian/Ubuntu package: installs `f2pe` + `f2pe-gui`, udev rule, desktop entry and icons. |
| `f2pe-options-<ver>-linux-x86_64.tar.gz` | Portable prefix: `bin/f2pe`, `bin/f2pe-gui`, icons, desktop file, udev rule. |
| `f2pe-options-bin` (AUR) | Arch/EndeavourOS package built from the release tarball (see below). |
| `f2pe_options-<ver>-py3-none-any.whl` / `.tar.gz` | Python package for `pip` (CI builds these too). |

**Ubuntu / Debian:**

```sh
sudo apt install ./f2pe-options_0.1.0_amd64.deb
f2pe-gui                              # or: f2pe state
```

The package installs the udev rule and reloads it automatically; replug the
controller if the hidraw node was already present.

**Arch / EndeavourOS (AUR):**

```sh
yay -S f2pe-options-bin               # or: paru -S f2pe-options-bin
```

The AUR packaging lives in [`packaging/aur/`](packaging/aur) and is published as
`f2pe-options-bin` once pushed to AUR (see [Releasing](#releasing)). Until then,
use the AppImage or tarball below, or build the package locally with `makepkg`.

**AppImage (any glibc ≥ 2.35 distro):**

```sh
chmod +x f2pe-options-0.1.0-x86_64.AppImage
./f2pe-options-0.1.0-x86_64.AppImage
```

If FUSE is unavailable, run it with `--appimage-extract-and-run` (or install
`libfuse2`/`fuse2`). The AppImage starts the GUI; extract it
(`./f2pe-options-0.1.0-x86_64.AppImage --appimage-extract`) to run the bundled
CLI from `squashfs-root/usr/bin/f2pe`.

**Portable tarball:**

```sh
tar xzf f2pe-options-0.1.0-linux-x86_64.tar.gz
f2pe-options-0.1.0-linux-x86_64/bin/f2pe --help
f2pe-options-0.1.0-linux-x86_64/bin/f2pe-gui
```

For non-root access with the AppImage or tarball, install the udev rule once
(`f2pe-options-0.1.0-linux-x86_64/share/udev/99-f2pe.rules` in the tarball;
extract the AppImage to find `usr/share/udev/99-f2pe.rules`):

```sh
sudo cp 99-f2pe.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw
```

### Python package (pip)

From a checkout (or clone of this repository):

```sh
python3 -m venv .venv
.venv/bin/pip install ".[gui]"      # omit [gui] for CLI-only
.venv/bin/f2pe --help
.venv/bin/f2pe-gui
```

Or with `pipx` / `uv`:

```sh
pipx install ".[gui]"               # or: uv tool install ".[gui]"
```

For development use an editable install:

```sh
.venv/bin/pip install -e ".[gui]"
```

This installs the importable `f2pe` package and two console scripts:

| command | what it does |
|---|---|
| `f2pe` | CLI: global state, lighting, layout blocks, firmware preview/flash |
| `f2pe-gui` | PySide6 GUI (needs the `[gui]` extra) |

The repository can also be used **without installing**:

```sh
./f2pe-gui                          # PySide6 from the system python3
python3 -m f2pe state               # CLI from the checkout
python3 tools/f2pe.py state         # same, legacy shim kept for existing scripts
```

### udev rules (non-root access)

The hidraw nodes are `root:root 0600` by default. Install the included rule so
your desktop user can access the controller:

```sh
sudo cp udev/99-f2pe.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw
```

Replug the controller if needed. Both tools locate the vendor hidraw node by its
sysfs report descriptor every time — never rely on `/dev/hidrawN` numbers (they
shift when other HID devices re-enumerate).

## Usage

### GUI

```sh
f2pe-gui                 # or ./f2pe-gui from the checkout
```

Layout: status bar (colored status dot + **Read all**) → persistent **Mode**
selector → persistent **Globe setup** panel → five tabs → activity log with
**Clear**. The controller is auto-detected, auto-reconnects after a mode switch,
and the UI disables when it is unplugged.

| tab | what it does |
|---|---|
| *(Globe setup panel)* | Always visible because it applies to every mode: Bulbs Effect, Brightness, HID Support, Debounce Time, KD Debounce, Sensitivity, FX-R+FX-L+START Anti-accidental touch — applied on change with readback verification |
| Keyboard && Mouse | Key mapping per button (up to 4 simultaneous keys: Key 1 main + Keys 2–4, readable key-name pickers), **Record…** captures a real key combination, VOL-L/VOL-R axis + reverse; apply / restore defaults |
| Keyboard | Key mapping for the keyboard-only layout (7 buttons + 4 knob-rotation actions VOL-L/VOL-R CW/CCW, key-name pickers), **Knob time** group (Reverse Delay + Hold Time), Record… capture, apply / restore defaults |
| Steam | Read-only decode of the Steam/PS4 layout block (work in progress) |
| Light Setup | Compact 2×2 grid: buttons, fonts ("All 8 lights"), side, center. Each swatch has a colour bar and opens a colour picker (`0x11`/`0x12`); effect combos (`0x16`/`0x17`) sit below each group; Restore default. The side group draws a ~70° V following the controller outline (left `\`, right `/`) and previews the live side colours — solid modes put Left/Right on the bar centres, gradient modes put Left0/Left1 and Right0/Right1 on the bar ends. |
| Firmware | Preview a `.skystar` (or raw `.bin`) offline (dry-run), then flash with explicit confirmation and progress |

- Gameplay tabs (Keyboard && Mouse / Keyboard / Steam) are editable only when the
  controller is in that exact mode; otherwise a styled notice explains why and how
  to switch. Steam is greyed out in the mode combo (work in progress).
- Every SET is verified by reading the value back; a timestamped activity log is
  shown at the bottom.
- The device has **one host connection at a time** — close the GUI before running
  CLI commands, and do not run the Windows app simultaneously.

### CLI

The `f2pe` CLI works with `--path /dev/hidrawN` to override auto-detection and
`--dry-run` for offline behavior where supported.

```sh
f2pe info                           # handshake + all GET queries
f2pe state                          # decoded global state (--json for JSON)
f2pe lighting                       # lighting table (HSV swatches)
f2pe lighting-mode                  # lighting-effect modes
f2pe knob                           # layout-tab block 0x0e 01 (read-only)
f2pe get 18                         # raw GET
f2pe set-state --brightness 80      # (also --debounce, --field idx=value)
f2pe lighting-set 0 --hsv 30,0.7,1  # pixel edit with readback
f2pe lighting-mode --set 0,1,2,0    # fonts/buttons/side/center effects
f2pe flash PATH/TO/FILE.skystar --dry-run
```

Every SET is a single encrypted frame verified by readback. `flash` defaults to
dry-run; a real flash requires `--flash` (and `--force` to reflash the same
version).

## Limitations and known issues

- **Linux only.** The tool accesses `/dev/hidraw*` directly via sysfs; it does
  not run on Windows or macOS.
- **Prebuilt binaries are x86_64 only and need glibc ≥ 2.35.** They are built
  in an Ubuntu 22.04 container, so Ubuntu 22.04+, Debian 12+, Fedora 36+ and
  Arch work, but older LTS releases, musl distros (Alpine) and ARM machines do
  not. Use the Python package on those platforms.
- **Exclusive access.** Only one host process can use the vendor control channel
  at a time. Do not hold it while the original Windows app or the gamepad driver
  is using it; if the controller is unplugged, stop and restart the tool.
- **Steam mode cannot be configured over USB.** In Steam Layout the controller
  re-enumerates as a Sony DualShock 4 (`054C:05C4`) and exposes **no vendor
  control channel**. To leave Steam mode, hold
  **Start + FX-L + FX-R + BT-A for ~3 s**; the physical mode combos are
  BT-A = eAcloud, BT-B = Keyboard & Mouse, BT-C = Keyboard, BT-D = Steam.
  The Steam tab is read-only/WIP because the Steam layout SET was never
  captured and the PS4 combo item names are not extracted yet.
- **Keyboard & Mouse and Keyboard-only share `0E8F:1223`.** They are told apart
  by the USB product string (`F2PE keyboard&mouse mode` vs `F2PE keyboard
  mode`). The PID map for mode detection is partly tentative — only
  `1CCF:1014` (eAcloud) and `0E8F:1223` were confirmed live; `0x0c` mode
  switching was only verified for eAcloud ↔ Keyboard & Mouse. Switching modes
  reboots/re-enumerates the controller (the GUI auto-reconnects).
- **Firmware flashing is last-resort.** The controller already runs the latest
  firmware (`SS1010_SV1_V24_RC_20250124`) matching the shipped `.skystar`, so
  there is normally no reason to flash. Flashing is rejected for images larger
  than `0x19000` bytes and requires explicit confirmation; re-flashing the same
  version needs `--force`. Only the V24 firmware was tested; a bad flash is not
  proven recoverable.
- **Unknown/read-only blocks.** `0x0b`, `0x15` (edit field) and `0x18` are
  read-only displays (semantics not fully decoded). The Breath Down Time field
  is not present in the 14-byte `0x06` payload.
- **`knob-set` is experimental.** The tail of the `0x0d` payload has unknown
  semantics; the CLI refuses it unless `--experimental` is passed. Use the GUI's
  Keyboard tabs (which echo the device token) instead.
- **Lighting gradient details.** The firmware re-renders LEDs only when sub 4
  is written — `f2pe.commit_lighting()` handles this by re-sending sub 4 after
  any edit. The firmware's physical model has no separate gradient sub-LEDs
  (four control points are interpolated along the left/right side bars); the
  exact pairing of the four control points in firmware memory was not fully
  resolved, so the V diagram places Left0/Left1 and Right0/Right1 by convention.
- **No i18n yet.** The GUI is English-only for now; `languagepack.xml` is kept
  as a reference from the original app.
- **Standalone `f2pe selftest` needs the analysis corpus.** The offline
  self-test compares against `work/decrypted_flash.txt`, which is not
  distributed, so it fails in the prebuilt `.deb`/AUR/tarball unless run from a
  checkout with that file. `f2pe info/state/lighting/...` work normally.
- **No repository LICENSE file yet.** The AUR package therefore marks the
  license as `custom`; add a LICENSE before distributing binaries publicly.
- **AUR package needs a one-time publish.** `packaging/aur/` is ready, but an
  AUR package only exists after someone with an AUR account pushes it (or the
  release workflow pushes it using the `AUR_SSH_PRIVATE_KEY` secret).
- **Firmware dumps and keys are not distributed.** Do not commit or publish
  firmware images, decrypted dumps, or keys outside this project. The original
  Windows binary, `.skystar` firmware container, `.pcapng` captures and the
  `work/` analysis directory are deliberately excluded (see below).

## Repository contents

Kept in git / sdist (small source, docs and reference logs):

```
f2pe/                      installable package (core.py CLI/library, gui.py, aes.py,
                           icon.png)
pyproject.toml             package metadata; console scripts f2pe / f2pe-gui
tools/                     analysis + offline verification scripts, Ghidra scripts,
                           and compatibility shims (f2pe.py, f2pe_gui.py, aes.py)
f2pe-gui                   launcher for the checkout (needs system python3 + PySide6)
packaging/                 standalone release tooling: PyInstaller specs, entry points,
                           Dockerfile.ubuntu22.04, build_standalone.sh,
                           build_appimage.sh, build_deb.sh, build_in_docker.sh,
                           icons, f2pe-gui.desktop, aur/ (f2pe-options-bin)
.github/workflows/         release.yml: tag v* → build artifacts, GitHub Release,
                           optional AUR push
udev/99-f2pe.rules         hidraw permissions rule
docs/protocol.md           authoritative protocol specification + audit log
docs/screenshots/          UI screenshots used in this README
AGENTS.md                  agent/developer ground rules and current state
README.md                  this file
languagepack.xml           original UI labels (EN/中文/JA, reference)
captures/                  action logs + timeline summaries (no raw pcapng)
```

Not tracked (large / vendor / derived files, excluded from the package and
repository — re-create locally if you need the offline analysis scripts):

```
F2PE-Options-V2.2.exe              Windows app (vendor binary)
SS1010_SV1_V24_RC_20250124.skystar  firmware container
captures/*.pcapng                   raw USB captures (100s of MB)
work/                               Ghidra project, decrypted dumps, firmware image, previews
.venv/, build/, dist/, *.egg-info/  local environments / build output
build-standalone/, dist-standalone/, dist-python/   standalone/wheel/sdist output
```

## Offline verification

With the local analysis corpus present (`captures/` pcaps + `work/` decrypted
dumps, not distributed):

```sh
python3 tools/offline_selftest.py          # round-trips every captured SET payload -> ALL OK
python3 -m f2pe selftest                   # flash frame builder matches capture
python3 tools/decrypt_capture.py           # config writes -> work/decrypted_config.txt
python3 tools/decrypt_flash.py             # flash writes -> work/flash_img.bin
python3 tools/decrypt_replies.py captures/config.pcapng work/replies_config.txt
```

The `tools/` scripts still import `aes`/`f2pe` as before; they resolve to the
`f2pe` package through the compatibility shims.

## Releasing

Standalone binaries are built inside an Ubuntu 22.04 container so they run on
any glibc ≥ 2.35 distro without Python:

```sh
./packaging/build_in_docker.sh --all
```

Outputs under `dist-standalone/`:

- `f2pe-options-<ver>-linux-x86_64.tar.gz` — portable prefix
- `f2pe-options-<ver>-x86_64.AppImage` — single-file GUI
- `f2pe-options_<ver>_amd64.deb` — Debian/Ubuntu package

On a Linux host with Python ≥ 3.10 and `pip`, `./packaging/build_standalone.sh
--all` builds directly (without Docker); `--appimage`/`--deb` pick individual
formats.

### GitHub Release + AUR automation

[`.github/workflows/release.yml`](.github/workflows/release.yml) runs on
`workflow_dispatch` and on `v*` tags. It builds the standalone artifacts in
Docker, builds the wheel and sdist, uploads them as workflow artifacts, and on a
tag creates a GitHub Release with all five files attached. To cut a release:

```sh
git tag v0.1.0
git push origin v0.1.0
```

To let the workflow also update the AUR package `f2pe-options-bin`, add an
`AUR_SSH_PRIVATE_KEY` repository secret (an SSH private key whose public key is
registered in your AUR account). Without the secret the AUR step is skipped.
The workflow renders `PKGBUILD`/`.SRCINFO` from the release tarball using
`packaging/aur/update-aur.sh` and pushes to
`ssh://aur@aur.archlinux.org/f2pe-options-bin.git`.

Manual AUR publish (replace `DankoFox/F2PE-Options` with your GitHub
`owner/repo` if different):

```sh
./packaging/aur/update-aur.sh DankoFox/F2PE-Options 0.1.0
git clone ssh://aur@aur.archlinux.org/f2pe-options-bin.git /tmp/f2pe-options-bin \
  || { mkdir /tmp/f2pe-options-bin && cd /tmp/f2pe-options-bin && git init -b master \
       && git remote add origin ssh://aur@aur.archlinux.org/f2pe-options-bin.git && cd -; }
cp packaging/aur/f2pe-options-bin/PKGBUILD packaging/aur/f2pe-options-bin/.SRCINFO \
   /tmp/f2pe-options-bin/
git -C /tmp/f2pe-options-bin add PKGBUILD .SRCINFO
git -C /tmp/f2pe-options-bin commit -m "Initial import: 0.1.0"
git -C /tmp/f2pe-options-bin push origin master
```

`update-aur.sh` regenerates `.SRCINFO` in the exact format produced by
`makepkg --printsrcinfo`; if you edit the PKGBUILD by hand, re-run it (or
`makepkg --printsrcinfo > .SRCINFO`) before pushing.

## Protocol notes (short form)

See `docs/protocol.md` for the full detail. Frames are 64 bytes on EP `0x02`
(host→device) / EP `0x81` (replies): `[len][op][rand][payload][zeros][checksum]`
with `checksum = sum(frame[1..len]) & 0xff`. After a plaintext handshake
(`12 01 rand R16`), the session key is `C = AES128_ECB(R, Kstatic)` and all
non-poll commands are AES-128-ECB encrypted under `C`. Polling (op `0x10`) is
plaintext. `.skystar` files are AES-ECB encrypted with the same static key: a
JSON header at offset 0 and the firmware image at `0x19000`.

## Safety

- Read-only first; every SET is a single 64-byte encrypted frame with ack and
  readback verification.
- Don't flash unless recovering — the controller already runs the latest
  firmware.
- Don't hold the vendor hidraw node while another tool is using the device.
- Don't commit or publish firmware dumps or keys outside this project.
