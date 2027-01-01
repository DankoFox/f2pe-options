# Installation

Quick start lives in the [README](../README.md#quick-start); this page has every
install path in detail. Prerequisites are summarised in the
[README](../README.md#requirements).

## Prebuilt binaries (no Python needed)

Release assets are self-contained PyInstaller binaries built on Ubuntu 22.04
(glibc 2.35 baseline), x86_64 only. Download them from the GitHub releases page.

| asset | what it is |
|---|---|
| `f2pe-options-<ver>-x86_64.AppImage` | single-file GUI; the CLI is inside too |
| `f2pe-options_<ver>_amd64.deb` | Debian/Ubuntu package: `f2pe` + `f2pe-gui`, udev rule, desktop entry, icons |
| `f2pe-options-<ver>-linux-x86_64.tar.gz` | portable prefix: `bin/f2pe`, `bin/f2pe-gui`, icons, desktop file, udev rule |
| `f2pe-options-bin` (AUR) | Arch/EndeavourOS package built from the release tarball |
| `f2pe_options-<ver>-py3-none-any.whl` / `.tar.gz` | Python package for `pip` |

### Debian / Ubuntu (`.deb`)

```sh
sudo apt install ./f2pe-options_<ver>_amd64.deb
f2pe-gui                      # or: f2pe state
```

The package installs the udev rule and reloads it automatically; replug the
controller if the hidraw node was already present.

### Arch / EndeavourOS (AUR)

```sh
yay -S f2pe-options-bin       # or: paru -S f2pe-options-bin
```

The AUR package only exists once it has been published (see
[releasing.md](releasing.md#aur)). Until then use the AppImage or tarball, or
build the package locally with `makepkg` from `packaging/aur/f2pe-options-bin/`.

### AppImage (any glibc ≥ 2.35 distro)

```sh
chmod +x f2pe-options-<ver>-x86_64.AppImage
./f2pe-options-<ver>-x86_64.AppImage
```

If FUSE is unavailable run it with `--appimage-extract-and-run` (or install
`libfuse2`/`fuse2`). To run the bundled CLI, extract the AppImage with
`--appimage-extract` and use `squashfs-root/usr/bin/f2pe`.

### Portable tarball

```sh
tar xzf f2pe-options-<ver>-linux-x86_64.tar.gz
f2pe-options-<ver>-linux-x86_64/bin/f2pe --help
f2pe-options-<ver>-linux-x86_64/bin/f2pe-gui
```

Neither the AppImage nor the tarball installs the udev rule automatically —
install it once by hand (it ships as `share/udev/99-f2pe.rules` in the tarball
and `usr/share/udev/99-f2pe.rules` inside the extracted AppImage):

```sh
sudo cp 99-f2pe.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw
```

The rule also grants `wheel` access to the 1CCF:1014 usbfs device node, needed
by the `f2pe leds` HID Support LED-control endpoint (interface 1 EP `0x03`).

The same two commands apply to a source checkout with
`udev/99-f2pe.rules`. Replug the controller afterwards if needed. See
[troubleshooting.md](troubleshooting.md#hidraw-permission-denied) if access is
still denied.

## Python package (`pip`)

Requires Python ≥ 3.9. The CLI and library are stdlib-only; the GUI needs the
`[gui]` extra (PySide6 ≥ 6.4).

From a checkout:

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

This installs the importable `f2pe` package and two console scripts: `f2pe`
(CLI) and `f2pe-gui` (GUI). Commands are described in [usage.md](usage.md).

## Without installing (from a checkout)

```sh
./f2pe-gui                          # PySide6 from the system python3
python3 -m f2pe state               # CLI from the checkout
python3 tools/f2pe.py state         # legacy shim, kept for existing scripts
```

## Next steps

- [usage.md](usage.md) — GUI tabs and CLI commands
- [troubleshooting.md](troubleshooting.md) — access problems and known limitations
