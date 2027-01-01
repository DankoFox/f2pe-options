# Architecture

Code-level map of the `f2pe` package and the build pipeline. Protocol facts:
[protocol.md](protocol.md). Rules for changing code: [`AGENTS.md`](../AGENTS.md).

## Layers

```
 entry points                     package                     OS
┌──────────────────┐
│ f2pe  (console)   │──┐
│ python -m f2pe    │  │        ┌──────────────────┐
│ tools/f2pe.py *   │  ├───────▶│  f2pe/core.py    │──▶ /dev/hidrawN (vendor
│ packaging/        │  │        │  framing, crypto  │    control interface 2,
│   entry_cli.py    │  │        │  session, Device, │    located via sysfs by
└──────────────────┘  │        │  parsers/builders,│    report descriptor
                      │        │  argparse CLI     │
┌──────────────────┐  │        └────────┬─────────┘
│ f2pe-gui (console)│  │                 │
│ ./f2pe-gui        │  ├───────▶┌────────┴─────────┐
│ tools/f2pe_gui.py*│  │        │  f2pe/gui.py     │  PySide6 (optional [gui] extra)
│ packaging/        │  │        │  DeviceWorker    │  imports core as `f2pe`
│   entry_gui.py    │  │        │  MainWindow      │
└──────────────────┘  │        └────────┬─────────┘
                      │                 │
                      │        ┌────────┴─────────┐
                      ├───────▶│  f2pe/aes.py     │  pure-Python AES-128-ECB
                      │        └──────────────────┘   (no third-party deps)
                      │        ┌──────────────────┐
                      └───────▶│  f2pe/leds.py    │  stdlib+ctypes libusb-1.0:
                               │  LED report/pat- │  eAcloud interface-1 EP 0x03
                               │  terns, transport│  (HID Support LED control)
                               └──────────────────┘
* compatibility shims: add the repo root to sys.path and re-export the package
```

- `f2pe/__init__.py` re-exports `core` and defines `__version__` (the single
  version source).
- `f2pe/core.py` is **stdlib-only** and must stay that way: the CLI runs with
  any Python ≥ 3.9 and nothing installed.
- `f2pe/gui.py` is the only module that imports PySide6; it is importable only
  when the `[gui]` extra is installed. It never opens hidraw itself — it goes
  through `core.Device`.
- `tools/f2pe.py`, `tools/f2pe_gui.py`, `tools/aes.py` are shims kept for the
  analysis scripts and existing invocations; put real code in `f2pe/`.

## Request flow

```
CLI command / GUI worker op
   │
   ▼
Device(path)             os.open(path, O_RDWR|O_NONBLOCK); path from
   │                     find_vendor_hidraw() (report-descriptor match)
   ├── handshake()       plaintext pkt1 (R) ──▶ C = AES128_ECB(R, KSTATIC)
   │                     pkt2 ──▶ version string
   ├── get(op, payload)  ─┐
   ├── set(op, payload)   ├─ _cmd(): build_frame ─▶ aes.ecb_encrypt(frame, C)
   ├── set_noreply(...)   │          ─▶ write prefix b'\x00' + frame (65 bytes)
   └── poll(seq)          │          ◀─ read 64 bytes ─▶ aes.ecb_decrypt
                           │          ─▶ parse_frame ─▶ (op, rand_echo, payload)
                           │          reply op must equal request op
                           └ set_noreply skips the read (mode switch reboots
                             the device before the ack)
```

Every write drains stale input first (`drain()`), then writes 65 bytes (the
report-ID placeholder `0x00` followed by the 64-byte frame). Replies longer than
`len+1` carry residual bytes that `parse_frame` ignores.

The GUI wraps this in `DeviceWorker(QThread)`: `op_read_all`, `op_close`,
`op_set_state`, `op_set_lighting`, `op_set_lighting_mode`, `op_set_block`,
`op_restore`, `op_set_mode`, `op_firmware_info`, `op_flash`. Each SET op is a
read-modify-write that echoes firmware-owned bytes unchanged and verifies the
result by readback. The GUI never sends a SET from the UI thread.

## Public API (`f2pe.core`)

| area | functions |
|---|---|
| Framing | `build_frame(op, payload, rand)`, `build_handshake1()`, `parse_frame(pt)`, `frame_ok(pt)` |
| Device discovery | `find_vendor_hidraw_info()` → `(path, vid, pid, product)`, `find_vendor_hidraw()`, `is_vendor_descriptor(rdesc)`, `VENDOR_DESC`, `STEAM_VENDOR_DESC`, `VENDOR_DESC_PREFIX`, `detect_steam_ds4()`, `resolve_mode(vid, pid, product)` |
| Transport | `Device(path, prefix, verbose)`: `handshake()`, `get()`, `set()`, `set_noreply()`, `poll()`, `close()` |
| Global state (`0x06`) | `state_get`, `state_set`, `parse_state`, `build_state`, `STATE_FIELDS`, `REVERSE_DELAY_MS`, `SENSITIVITY_NAMES`, `KNOB_DEBOUNCE_NAMES` (alias `KB_DEBOUNCE_NAMES`) |
| Layout blocks (`0x0d`/`0x0e`) | `parse_block`, `build_block(tab, A, C, B)`, `TAB_NAMES`, `key_name`, `_KEY_NAMES` |
| Lighting (`0x11`/`0x12`/`0x17`) | `parse_lighting`, `build_lighting(sub, floats)`, `commit_lighting(dev)`, `SWATCH_NAMES`, `SWATCH_SUB_COUNT`, `EFFECT_NAMES`, `LIGHTING_MODE_DEFAULT` |
| Edit field (`0x14`/`0x15`) | `parse_edit(raw)` (raw → ms, `None` for foreign ids), `build_edit(ms)` (→ `00 08 <u16 BE>`) |
| HID LEDs (`f2pe.leds`) | `build_led_report`, `parse_led_report`, `pattern_report`, `LED_BUTTONS`, `PATTERNS`, `hsv_rgb`; `LedTransport` (ctypes libusb-1.0, interface 1 EP `0x03` OUT) |
| Firmware | `load_firmware(path)` → `(json_info, image)`, `flash_frames(img)`, `flash_selftest()` |
| CLI | `main()`, `cmd_*` per subcommand |

## Mode detection

```
find_vendor_hidraw_info()  scans /sys/class/hidraw/*, matches is_vendor_descriptor()
                           (22-byte VENDOR_DESC_PREFIX — accepts the eAcloud and Steam
                           descriptors), reads idVendor/idProduct/product from the
                           parent USB device
        │
        ▼
resolve_mode(vid, pid, product)
   1CCF:1014            → 0 eAcloud
   054C:05C4            → 3 Steam (DualShock 4 spoof; the vendor collection is on
                            interface 1 and IS matched by the prefix test — verified
                            live 2027-01-01; detect_steam_ds4() is only the no-node
                            fallback hint)
   0E8F:* + "mouse"    → 1 Keyboard & Mouse     ┐ same PID 0E8F:1223, told apart
   0E8F:* + "keyboard" → 2 Keyboard-only        ┘ by the USB product string
   otherwise           → MODE_BY_PID fallback, else None
```

`MODE_BY_PID` only contains the two unambiguous PIDs and is a fallback; the
product string is the real discriminator for the keyboard modes. `MODE_NAMES`
indexes 0..3.

## GUI structure (`f2pe.gui`)

`MainWindow` hosts a persistent mode bar, a persistent Globe-setup panel and a
`QTabWidget` with six tabs (Keyboard && Mouse, Keyboard, Steam, Light Setup,
LED Lab, Firmware), plus an activity log. Helpers: `KeyCaptureDialog` (captures
a real key combination → HID usages, max 4 keys), `SwatchButton` (colour swatch
with live colour bar), `SideLightDiagram` (V-shaped side-light preview),
`LedColorButton` (LED Lab RGB picker), `FastTooltipStyle` proxy style. `DeviceWorker`
has `op_led_play` for the LED Lab (temporary HID Support + 22-byte EP 0x03
reports, auto-restore in finally); controls are gated to eAcloud mode and
polling/read-all is skipped while playback runs. The GUI polls the USB bus once
per second to auto-connect and to detect mode changes.

## Build pipeline

```
f2pe/__init__.py (__version__) ◀── single version source
        │
        ├── pyproject.toml ──▶ pip install .[gui] ──▶ console scripts f2pe / f2pe-gui
        │                └──▶ python -m build ──▶ wheel + sdist (dist-python/)
        │
        └── packaging/build_standalone.sh (or build_in_docker.sh)
                 ├── f2pe-cli.spec  (onefile, entry_cli.py)
                 ├── f2pe-gui.spec  (onedir,  entry_gui.py; PySide6 trimmed,
                 │                  libexpat filtered out)
                 └── stage dir ──▶ tar.gz ──▶ AppImage (build_appimage.sh)
                                          └──▶ .deb    (build_deb.sh)
```

Details: [releasing.md](releasing.md).
