# F2PE-Options — native Linux port

Native Linux reimplementation of Gamo2's `F2PE-Options-V2.2.exe` (FAUCETWO
Portable config / firmware tool, USB `1CCF:1014` eAcloud mode, `0E8F:1223`
Keyboard & Mouse and Keyboard modes (distinguished by USB product string),
`054C:05C4` Steam mode (DualShock 4 spoof). The Windows app's HID protocol was reverse-engineered
from USB captures (`captures/`) and from the binary itself; everything here
runs natively on Linux over hidraw.

- **Protocol spec:** [`docs/protocol.md`](docs/protocol.md) (authoritative;
  includes the audit/revision log in §11 and remaining open questions in §9)
- **Agent notes / ground rules:** [`AGENTS.md`](AGENTS.md)
- **Captures:** `captures/` (USBPcap + action logs from the Windows session)

## Quick start

One-time host setup so the hidraw nodes are writable by the `wheel` group:

```sh
sudo cp udev/99-f2pe.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw
```

The vendor control channel is the hidraw node whose report descriptor is
usage page `0xFF00` (interface 2, endpoints `0x81` IN / `0x02` OUT). Both
tools locate it by sysfs every time — never rely on `/dev/hidrawN` numbers.

### GUI

```sh
./f2pe-gui            # or: python3 tools/f2pe_gui.py
```

Requires PySide6 (installed for the system `python3`). Tabs:

| tab | what it does |
|---|---|
| Globe setup | bulbs effect, brightness, HID support, debounce, sensitivity, KD debounce, anti-touch — auto-applied on change with readback; layout mode switcher (`0x0c`, device reboots) |
| Keyboard && Mouse | key mapping per button (up to 4 simultaneous keys: Key 1 main + Keys 2–4, readable key-name pickers), **Record…** captures a real key combination, VOL-L/VOL-R axis + reverse; apply / restore defaults |
| Keyboard | key mapping for the keyboard-only layout (7 buttons + 4 knob-rotation actions VOL-L/VOL-R CW/CCW, key-name pickers), **Knob time** group (Reverse Delay + Hold Time), Record… capture, apply / restore defaults |
| Steam | read-only decode of the Steam/PS4 layout block |
| Light Setup | laid out like the original exe: buttons group (VOL-L/START/VOL-R, BT-A..D, FX-L/FX-R), fonts group (All 8 lights), side group (Left/Right or ↖↙↗↘ "0/1" side buttons shown/hidden by the side effect), center group (Center1/2); each button has a colour bar and opens a colour picker (`0x11`/`0x12`); effect combos (`0x16`/`0x17`) sit beside their groups; Restore default |
| Firmware | preview a `.skystar` (or raw bin) offline, then flash with confirmation + progress |

Gameplay tabs (Keyboard && Mouse / Keyboard / Steam) are only editable when the
controller is in that exact mode — otherwise a notice explains why and how to
switch. Steam is greyed out in the mode combo (work in progress).

Every SET is verified by reading the value back; a timestamped activity log
is shown at the bottom. The device must not be in use by another program.

### CLI

```sh
.venv/bin/python tools/f2pe.py info                 # handshake + all GET queries
.venv/bin/python tools/f2pe.py state                # decoded global state
.venv/bin/python tools/f2pe.py lighting             # lighting table (HSV)
.venv/bin/python tools/f2pe.py lighting-mode        # lighting-effect modes
.venv/bin/python tools/f2pe.py knob                 # layout-tab block 0x0e 01
.venv/bin/python tools/f2pe.py get 18               # raw GET
.venv/bin/python tools/f2pe.py set-state --brightness 80
.venv/bin/python tools/f2pe.py flash SS1010_SV1_V24_RC_20250124.skystar --dry-run
```

`f2pe.py` is stdlib-only (plus `tools/aes.py`) and works from `.venv` or the
system interpreter. `flash` defaults to dry-run; a real flash needs `--flash`
(and `--force` to reflash the same version). The device currently runs
`SS1010_SV1_V24_RC_20250124` — the same version as the shipped `.skystar`, so
there is normally no reason to flash.

## Offline verification

```sh
python3 tools/offline_selftest.py          # round-trips every captured SET payload -> ALL OK
python3 tools/f2pe.py selftest             # 1109/1109 flash frames match capture
python3 tools/decrypt_capture.py           # config writes -> work/decrypted_config.txt
python3 tools/decrypt_flash.py             # flash writes -> work/decrypted_flash.txt, work/flash_img.bin
python3 tools/decrypt_replies.py captures/config.pcapng work/replies_config.txt
```

## Layout

```
F2PE-Options-V2.2.exe              Windows app (PE32+ x64, Qt5, hidapi)
SS1010_SV1_V24_RC_20250124.skystar firmware container (AES-ECB, 0x4B000 bytes)
f2pe-gui                           GUI launcher
tools/                             f2pe.py, f2pe_gui.py, offline_selftest.py,
                                   aes.py, decrypt_*.py, usbpcap_extract.py,
                                   ghidra_scripts/
udev/99-f2pe.rules                 hidraw permissions
docs/protocol.md                   protocol specification + audit log
captures/                          USB captures + action logs (Windows)
work/                              decrypted corpora, Ghidra project, dumps
```

## Notes on the protocol (short form)

See `docs/protocol.md` for the full detail. Frames are 64 bytes on EP `0x02`
(host→device) / `0x81` (replies): `[len][op][rand][payload][zeros][checksum]`
with `checksum = sum(frame[1..len]) & 0xff`. After a plaintext handshake
(`12 01 rand R16`), the session key is `AES128_ECB(R, Kstatic)` and all
non-poll commands are AES-128-ECB encrypted under it. Polling (op `0x10`) is
plaintext. `.skystar` files are AES-ECB encrypted with the same static key:
a JSON header at offset 0 and the firmware image at `0x19000`.

## Safety

- Read-only first; every SET is a single 64-byte encrypted frame with ack +
  readback.
- Don't flash unless recovering (firmware already latest).
- Don't hold the vendor hidraw node while another tool is using the device.
- Don't commit firmware dumps or keys outside this project.
