# F2PE Options — native Linux port

Native Linux reimplementation of Gamo2's `F2PE-Options-V2.2.exe` — the
configuration, lighting and firmware tool for the **FAUCETWO Portable**
controller. The Windows app's HID protocol was reverse-engineered offline from
USB captures and the binary; this tool talks to the controller directly over
Linux `hidraw` (no Windows binary, no hidapi dependency for the CLI).

| Main window | Light Setup | Keyboard & Mouse |
|---|---|---|
| ![Main window](docs/screenshots/main-window.png) | ![Light Setup](docs/screenshots/light-setup.png) | ![Keyboard & Mouse](docs/screenshots/keyboard.png) |

## Requirements

- Linux with `hidraw` support. The vendor control channel is USB interface 2
  (HID usage page `0xFF00`, 64-byte reports).
- **Prebuilt binaries:** x86_64, glibc ≥ 2.35 (Ubuntu 22.04+, Debian 12+,
  Fedora 36+, Arch/EndeavourOS). No Python needed.
- **Python package:** Python ≥ 3.9. The CLI and library are stdlib-only;
  the GUI needs `PySide6` ≥ 6.4 (`pip install ".[gui]"`).
- Non-root access needs the included udev rule (step 2 below).

## Quick start

**1. Get the tool** — pick one:

```sh
sudo apt install ./f2pe-options_<ver>_amd64.deb        # Debian/Ubuntu (installs the udev rule too)
yay -S f2pe-options-bin                               # Arch/EndeavourOS (AUR)
./f2pe-options-<ver>-x86_64.AppImage                  # any glibc ≥ 2.35 distro
python3 -m venv .venv && .venv/bin/pip install ".[gui]"   # from a source checkout
```

**2. Allow non-root access** (skip if you installed the `.deb` or AUR package):

```sh
sudo cp udev/99-f2pe.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw
```

Then replug the controller.

**3. Run it:**

```sh
f2pe-gui                 # GUI
f2pe info                # CLI: handshake + read everything
f2pe state               # decoded global settings
```

## Before you use it

- **One connection at a time.** Close the GUI before running CLI commands, and
  never run the vendor Windows app alongside.
- **Steam mode caveat.** In Steam mode the controller presents as a DualShock 4;
  its vendor channel is on interface 1 with a different report descriptor,
  which the current Linux tool does not match yet — hold
  **Start + FX-L + FX-R + BT-A for ~3 s** to return to eAcloud.
- **Don't flash unless recovering.** The controller already runs the latest
  firmware; `flash` refuses without an explicit `--flash`.

All limitations and fixes: [docs/troubleshooting.md](docs/troubleshooting.md).

## Documentation

| doc | contents |
|---|---|
| [`AGENTS.md`](AGENTS.md) | operational map for AI agents and contributors: rules, commands, invariants |
| [docs/installation.md](docs/installation.md) | every install path (deb, AUR, AppImage, tarball, pip) |
| [docs/usage.md](docs/usage.md) | GUI tabs and the full CLI command reference |
| [docs/architecture.md](docs/architecture.md) | module layers, request flow, Python API, mode detection |
| [docs/protocol.md](docs/protocol.md) | wire protocol: interfaces, framing, encryption, opcodes, replies |
| [docs/layout-blocks.md](docs/layout-blocks.md) | keyboard/knob/Steam layout blocks (`0x0d`/`0x0e`) |
| [docs/lighting.md](docs/lighting.md) | lighting table and effect modes (`0x11`/`0x12`/`0x16`/`0x17`) |
| [docs/firmware.md](docs/firmware.md) | flash transfer, `.skystar` container, firmware internals |
| [docs/reverse-engineering.md](docs/reverse-engineering.md) | capture corpus, Ghidra workflow, analysis scripts |
| [docs/open-questions.md](docs/open-questions.md) | what is verified, what is open, next steps |
| [docs/revision-log.md](docs/revision-log.md) | audit trail of findings and changes |
| [docs/releasing.md](docs/releasing.md) | packaging, CI, GitHub Release and AUR publishing |
| [docs/troubleshooting.md](docs/troubleshooting.md) | symptom → fix, known limitations |

## License

No `LICENSE` file yet; do not redistribute the binaries publicly before one
is added. Firmware images, decrypted dumps and keys are never distributed.
