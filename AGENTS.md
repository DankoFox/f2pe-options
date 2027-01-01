# AGENTS.md — operational map for AI coding agents

Native Linux reimplementation of Gamo2's `F2PE-Options-V2.2.exe`
(config/lighting/firmware tool for the FAUCETWO Portable controller, USB HID
vendor channel). The wire protocol was reverse-engineered offline; this file is
the high-signal map. Load other docs only via the table at the bottom.

## Safety rules — read before touching device code

- **Never send exploratory writes to the device.** Start read-only
  (handshake + GET). Any new SET path must first be validated offline
  (`f2pe flash --dry-run`, `tools/offline_selftest.py`, byte-match against
  `work/decrypted_config.txt`).
- **Never send hidden opcodes `0x0a` (bootloader-region flash writer), `0x13`
  or `0x19`.** `f2pe set <op> <hex>` forwards *any* opcode with no guard —
  never invoke it with those ops, and do not add a named command for them.
- **Only open the vendor control hidraw node**, located by sysfs report
  descriptor (`VENDOR_DESC`, interface 2, EP `0x81` IN / `0x02` OUT). Never by
  `/dev/hidrawN` number; never interface 0 (gamepad) or interface 1.
- **Flashing is last-resort.** Keep the gates: `--flash` explicit, image length
  `<= 0x19000`, `--force` for a same-version reflash, checksum verify.
- **One host connection at a time.** No process may hold the vendor channel
  while another tool (GUI, CLI, the Windows app) is using it.
- Do not commit or publish firmware dumps, decrypted corpora, captures or
  keys. `work/`, `*.skystar`, `*.exe`, `*.pcapng`, `*.bin` are git-ignored.
- `0x0d` layout-block writes are read-modify-write only: echo the 12-byte
  token from the **latest** `0x0e 01` reply unchanged (it changes per GET;
  verified live 2027-01-01).

## Commands

Host: Linux, Python ≥ 3.9 (dev host uses 3.13). `.venv/` holds the analysis
deps (`hidapi`, `pefile`, `capstone`); PySide6 lives in the system `python3`,
not in `.venv`. There is **no linter and no pytest suite** configured — the
checks are the self-tests below.

```sh
# checks (offline, no device)
python3 tools/offline_selftest.py          # round-trips every captured SET payload -> ALL OK
python3 -m f2pe selftest                    # flash frames vs. capture (needs work/decrypted_flash.txt
                                            #   and SS1010_SV1_V24_RC_20250124.skystar in the CWD)
python3 f2pe/aes.py                         # pure-python AES FIPS self-test
QT_QPA_PLATFORM=offscreen python3 tools/f2pe_gui.py   # headless GUI smoke test (needs a display-less Qt)

# CLI, read-only
python3 -m f2pe info | state | lighting | lighting-mode | knob

# Python package
python3 -m pip install -e ".[gui]"          # editable install (CLI + GUI)
python3 -m build --outdir dist-python        # wheel + sdist

# standalone binaries (PyInstaller; Docker gives the glibc 2.35 release build)
./packaging/build_in_docker.sh --all        # tar.gz + AppImage + .deb -> dist-standalone/
./packaging/build_standalone.sh --all       # same, directly on the host

# Ghidra (headless; pyghidra is broken on this host)
/opt/ghidra/support/analyzeHeadless work/ghidra F2PE -process F2PE-Options-V2.2.exe \
  -noanalysis -scriptPath "$PWD/tools/ghidra_scripts" -postScript Dump.java 0x140003310
```

Non-root device access needs the udev rule installed once — see the
[README quick start](README.md#quick-start).

## Directory map

```
f2pe/core.py        CLI + library: framing, AES session, hidraw Device, parsers/builders (stdlib-only)
f2pe/gui.py         PySide6 GUI (DeviceWorker thread, MainWindow); the only PySide6 importer
f2pe/aes.py         pure-Python AES-128-ECB
f2pe/__init__.py    re-exports core; __version__ = single version source
tools/              analysis scripts (need the local corpus) + compatibility shims
                    f2pe.py / f2pe_gui.py / aes.py -> re-export the f2pe package
tools/probe_win.py  Windows hidapi live probe (read-only burst, get, 0x0d RMW)
tools/ui_auto_win.ps1  Windows UI automation for the original exe (UIA + SendKeys)
tools/ghidra_scripts/  Survey, Dump, RefsTo, FieldRefs, ListFuncs (.java)
packaging/          PyInstaller specs + entry_*.py, build_*.sh, Dockerfile.ubuntu22.04,
                    icons, f2pe-gui.desktop, aur/ (PKGBUILD.in, .SRCINFO.in, update-aur.sh)
.github/workflows/release.yml   tag v* -> standalone + wheel/sdist -> GitHub Release (+ optional AUR)
udev/99-f2pe.rules  hidraw permissions for 1CCF:1014 and 0E8F:1223/1224
f2pe-gui            launcher: system python3 + tools/f2pe_gui.py
captures/           tracked action logs + write timeline (raw *.pcapng ignored)
languagepack.xml    original UI labels (EN/中文/JA), reference only
docs/               see the table below
work/               Ghidra project, decrypted corpora, dumps, flash_img.bin (ignored)
```

## Architectural invariants

- `f2pe/core.py` stays **stdlib-only**; third-party imports belong to `tools/`
  analysis scripts or `gui.py`. New dependencies need a justified `[gui]`-style extra.
- GUI code never opens hidraw directly and never sends a SET from the UI thread;
  it goes through `DeviceWorker` ops in `gui.py` → `core.Device`.
- Every SET is read-modify-write: read the block, modify the field, echo
  firmware-owned bytes unchanged, write, verify by readback.
- Any lighting write (`0x11`, sub != 4) must be followed by
  `commit_lighting(dev)` — the firmware only re-renders LEDs on a sub-4 write.
- Mode switch (`0x0c`) uses `Device.set_noreply` (device reboots before the ack);
  the GUI auto-reconnects on VID:PID change.
- Mode detection: `resolve_mode(vid, pid, product)` — Keyboard & Mouse and
  Keyboard-only share `0E8F:1223` and are told apart by the USB product string;
  `MODE_BY_PID` is a fallback only.
- `tools/*.py` shims must keep re-exporting the package; real code lives in `f2pe/`.
- Version is bumped only in `f2pe/__init__.py`.
- When a wire fact changes, update the matching page under `docs/` and add a
  line to `docs/revision-log.md`.

## Conventions

- Python 3.9-compatible syntax in `f2pe/`; module docstrings state the protocol
  reference; keep lines ≤ 100 chars; no new files at the repo root.
- Markdown docs: one fact, one home. Safety rules live here, commands live here,
  protocol facts live in `docs/`.

## Read when

| when | read |
|---|---|
| Touching frames, crypto, handshake, any opcode or reply | `docs/protocol.md` |
| Changing keyboard/knob/Steam layout mapping (`0x0d`/`0x0e`) | `docs/layout-blocks.md` |
| Changing lighting colours or effect modes (`0x11`/`0x12`/`0x16`/`0x17`) | `docs/lighting.md` |
| Touching flash, `.skystar`, firmware behaviour or hidden opcodes | `docs/firmware.md` |
| Adding a CLI command, GUI op, or needing the module/API/data-flow map | `docs/architecture.md` |
| Changing install paths, desktop entry, udev rule | `docs/installation.md` |
| Changing user-facing CLI commands or GUI tabs | `docs/usage.md` |
| Cutting a release or changing PyInstaller/CI/AUR | `docs/releasing.md` |
| Re-running capture analysis or Ghidra scripts | `docs/reverse-engineering.md` |
| Picking a task or asking "is X verified / done?" | `docs/open-questions.md` |
| Asking "why/when did behaviour X change?" | `docs/revision-log.md` |
| Hitting a device, hidraw, GUI or build error | `docs/troubleshooting.md` |

## Current focus

Open work is listed in `docs/open-questions.md`: extract the Steam combo item
lists, finish the firmware RE (input path, QEI, lighting engine, NVM map).
