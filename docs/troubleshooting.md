# Troubleshooting and known limitations

## Symptom → cause → fix

### hidraw permission denied

Cause: hidraw nodes are `root:root 0600` by default. Fix: install the udev rule
once and replug the controller:

```sh
sudo cp udev/99-f2pe.rules /etc/udev/rules.d/      # or share/udev/99-f2pe.rules from the tarball
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw
```

The `.deb` and AUR packages do this automatically.

### "F2PE vendor hidraw node not found"

- Controller unplugged, or the udev rule is missing (see above).
- The controller is in **Steam mode**: it enumerates as a Sony DualShock 4
  (`054C:05C4`); the vendor control channel is on interface 1 with a slightly
  different report descriptor (see [protocol.md](protocol.md#1-interfaces--endpoints)).
  Older builds of this tool match the descriptor byte-exactly and miss it —
  hold **Start + FX-L + FX-R + BT-A for ~3 s** to return to eAcloud (physical
  mode combos, hold >3 s; the lights flash on success: BT-A = eAcloud,
  BT-B = Keyboard & Mouse, BT-C = Keyboard, BT-D = Steam; Start+FX-L+FX-R alone
  shows the current mode).
- Never hard-code `/dev/hidrawN`: the numbers shift when other USB HID devices
  re-enumerate. The tool locates the vendor node by its report descriptor every
  time.

### The GUI and the CLI fight over the device

Cause: the device accepts **one host connection at a time**. Fix: close the
GUI before running CLI commands; never run the vendor Windows app alongside.
If the controller was unplugged mid-command, stop and restart the tool.

### Mode switch raises `OSError: [Errno 5] EIO`

Expected: the device reboots before the ack is written. The tool sends the mode
switch (`0x0c`) without waiting for a reply and the GUI auto-reconnects once
the device re-enumerates. Only eAcloud ↔ Keyboard & Mouse switches have been
verified live.

### Keyboard & Mouse and Keyboard-only look identical

Both enumerate as `0E8F:1223`; they are distinguished only by the USB product
string (`F2PE keyboard&mouse mode` vs `F2PE keyboard mode`). `resolve_mode()`
uses the product string; `MODE_BY_PID` is a fallback for the two unambiguous
PIDs only. The udev rule matches both `1223` and `1224`.

### A lighting edit is stored but has no visible effect

Firmware quirk: the `0x11` handler stores every sub-table but only re-renders
the LEDs when sub 4 is written. The vendor app always sends all five subs.
`f2pe.commit_lighting()` re-sends sub 4 after any edit — call it after any new
lighting write path ([lighting.md](lighting.md#firmware-side-lighting-model)).

### `flash` refuses

- Without `--flash` it refuses by design; use `--dry-run` to preview.
- Same version already on the device: add `--force`.
- Image larger than `0x19000` bytes: rejected, no override.
- The controller already runs the latest firmware; flashing is last-resort and
  a bad flash is not proven recoverable.

### `f2pe selftest` fails in a packaged build

It compares generated flash frames against `work/decrypted_flash.txt` and
reads `SS1010_SV1_V24_RC_20250124.skystar`; neither is distributed. Run it from
a checkout with both files present; `info`, `state`, `lighting`, … work
normally everywhere.

### `--dry-run` errors with "requires a device"

`--dry-run` is only implemented for `flash`. All other commands need the device
because they read the current state first.

### AppImage does not start

FUSE is missing. Run with `--appimage-extract-and-run` or install
`libfuse2`/`fuse2`.

### GUI crashes at start on a newer distro (fontconfig/libexpat)

The GUI bundle deliberately excludes `libexpat.so.1` so the system
libfontconfig loads. If you build the bundle yourself, keep that filter in
`packaging/f2pe-gui.spec`.

### GUI will not start from `.venv`

`PySide6` is not in `.venv`. Use the system `python3` / `./f2pe-gui`, or
`pip install ".[gui]"` into the venv. For headless tests set
`QT_QPA_PLATFORM=offscreen`.

### Older distro, ARM, or musl

Prebuilt binaries need x86_64 and glibc ≥ 2.35. On anything else use the
Python package.

### pyghidra fails on the analysis host

Java 25 incompatibility. Use the Java headless scripts in
`tools/ghidra_scripts/` ([reverse-engineering.md](reverse-engineering.md#ghidra)).

## Known limitations

- **Linux only** — the tool accesses `/dev/hidraw*` via sysfs.
- **Steam mode** exposes the vendor channel on interface 1 (different report
  descriptor, see [protocol.md](protocol.md#1-interfaces--endpoints)); the
  current Linux `find_vendor_hidraw_info()` matches the descriptor byte-exactly
  and therefore does not see it yet. The Steam layout path (`0x0d` tab 3,
  17-byte payload `[03][A3]`), its field map and combo item lists are verified
  live (2027-01-01); the GUI Steam tab is still read-only pending the Linux fix.
- **Read-only / undecoded blocks:** `0x18` is displayed raw (semantics not fully
  decoded); the Breath Down Time is the `0x14`/`0x15` edit pair
  ([protocol.md §4](protocol.md#4-command-opcodes-host--device-on-ep-0x02)).
- **Only the V24 firmware was tested.**
- **Read-only / undecoded blocks:** `0x0b`, `0x15` (edit field) and `0x18` are
  displayed raw; the Breath Down Time field is not in the 14-byte `0x06`
  payload ([open-questions.md](open-questions.md)).
- **Gradient control-point pairing** in firmware memory is unresolved, so the
  GUI's V diagram places Left0/Left1 and Right0/Right1 by convention.
- **No i18n** — English only; `languagepack.xml` is a reference.
- **No `LICENSE` file** — the AUR package is marked `custom`.
- **Firmware dumps, keys and the vendor binary are not distributed.** Do not
  commit or publish firmware images, decrypted dumps or keys outside this
  project.
