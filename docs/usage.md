# Usage

Install first ([installation.md](installation.md) or the
[README quick start](../README.md#quick-start)). Protocol background:
[protocol.md](protocol.md).

The device has **one host connection at a time**: close the GUI before running
CLI commands, and never run the vendor Windows app at the same time.

## GUI (`f2pe-gui`)

Layout: status bar (coloured status dot + **Read all**) → persistent **Mode**
selector → persistent **Globe setup** panel → six tabs → activity log with
**Clear**. The controller is auto-detected, the GUI auto-reconnects after a
mode switch, and the UI disables when the controller is unplugged.

| tab | what it does |
|---|---|
| *(Globe setup panel)* | Always visible because it applies to every mode: Bulbs Effect (tick to enable — the time-in-ms spinbox beside it unlocks for input, op 0x14/0x15), Brightness, HID Support, Debounce Time, Knob Debounce (KD), Sensitivity, FX-R+FX-L+START anti-accidental touch — applied on change with readback verification |
| Keyboard && Mouse | Key mapping per button as compact **record buttons** arranged like the physical controller (START top centre, BT-A..D, FX-L/FX-R below, like the Light Setup button rows): each button shows its current key(s), click to record; Key 2–4 behind the "Show extra key slots" toggle (default hidden, shown as extra combo rows under each button); VOL-L/VOL-R axis + reverse group; apply / restore defaults |
| Keyboard | Same compact controller-shaped record buttons, with the VOL-L/VOL-R rotation actions as paired buttons — CCW on the left, CW on the right (7 button buttons + 2 knob pairs = 11 rows); Key 2–4 behind the same toggle, **Knob time** group (Reverse Delay + Hold Time), apply / restore defaults |
| Steam | PS4 button mapping for the Steam layout: BT-A…BT-D, FX-L, FX-R, START map to PS4 actions (30-item combo), and both knobs run in analog (stick-axis) or digital (rotation-action) mode with reverse; apply / restore defaults. Fields per [layout-blocks.md](layout-blocks.md#tab-3--steam) |
| Light Setup | 2×2 grid: buttons, fonts ("All 8 lights"), side, center. Each swatch shows a colour bar and opens a colour picker; effect combos sit below each group; Restore default. The side group draws a ~70° V following the controller outline and previews the live side colours |
| LED Lab | Temporary HID Support LED override (eAcloud only): controller-mode badge + one-click “Switch to eAcloud” when in another mode; **recommended preset** dropdown (Calm Breathe, Ocean Wave, Aurora Drift, Rainbow Flow, Comet Chase, Stepped Chase, Police Flash, Campfire, Strobe Alert, Reactive Input); **effect mode** dropdown (Breathe, Wave, Aurora, Rainbow, Comet, Chase, Police, Fire, Strobe, Alternate, Reactive Input, Off) with live description; speed slider (5–300 %), duration/rate, Play/Stop/status. **Custom raw report** group: quick preset dropdown (colour map, all white, cyan/magenta, warm glow, alternating buttons, all off), 7 brightness spinboxes + All 255/Half/All 0 shortcuts, 5 RGB colour buttons with hex labels (Side A/B, Center1/2, fallback), live 22-byte report preview, Send custom report. Auto-enables HID Support and restores it on stop/error/close; firmware auto-reverts lighting ~3 s after reports stop. Needs the usbfs udev rule (shipped in `udev/99-f2pe.rules`) or write access to the device's `/dev/bus/usb` node |
| Firmware | Preview a `.skystar` (or raw `.bin`) offline, then flash with explicit confirmation and progress |

- Gameplay tabs (Keyboard && Mouse / Keyboard / Steam) are editable only when
  the controller is in that exact mode; otherwise a notice explains why and how
  to switch. After a successful mode switch the matching gameplay tab is
  selected automatically (eAcloud has no layout tab, so the tab is left as is).
- Every SET is verified by reading the value back; a timestamped activity log
  is shown at the bottom.

## CLI (`f2pe`)

Global options: `--path /dev/hidrawN` overrides auto-detection of the vendor
hidraw node; `--dry-run` is only implemented for `flash` (every other command
needs the device and exits with an error under `--dry-run`).

```sh
f2pe info                           # handshake + all GET queries
f2pe state [--json]                 # decoded global state
f2pe set-state --brightness 80     # also --debounce N, --field idx=value
f2pe lighting                       # lighting table (HSV swatches)
f2pe lighting-set 0 --hsv 30,0.7,1  # edit a swatch (repeatable), or --float i=v
f2pe lighting-mode [--set 0,1,2,0]  # read / set fonts,buttons,side,center effects
f2pe knob [--offset N]              # layout-tab block 0x0e 01 (read-only)
f2pe knob-set --tab 3 --byte 1=1    # layout block RMW; --tab 1|2|3 (3 = Steam),
                                    #   0-based payload index 1 = A[0] (Square->Fork)
f2pe mode eacloud|km|keyboard|steam  # switch mode (the device reboots)
f2pe edit 250                       # Bulbs Effect time in ms (op 0x14, readback-verified)
f2pe restore                        # restore defaults
f2pe leds raw --buttons 255,0,255,0,255,0,255 --side-a 255,0,0 --side-b 0,255,0 --center1 0,0,255 --center2 255,255,0 --fallback 255,255,255 --seconds 2
f2pe leds play breathe --seconds 8  # also: wave, aurora, rainbow, comet, chase, police, fire, strobe, alt, reactive, off; --speed 0.25 = slower
f2pe leds raw --buttons 255,0,0,0,0,0,0 --dry-run   # preview the 22-byte report offline
f2pe get 18 [hex]                   # raw GET
f2pe set <op> <hex>                 # raw SET — see the warning below
f2pe flash FILE.skystar --dry-run   # preview the frames, touch nothing
f2pe flash FILE.skystar --flash     # real flash (add --force to reflash the same version)
f2pe selftest                       # offline flash-frame self-test (needs the analysis corpus)
```

| command | notes |
|---|---|
| `info` | handshake + the 13-GET query burst, decoded |
| `state` | global config block (op `0x06`); `--json` for machine-readable output |
| `set-state` | `--brightness`, `--debounce`, repeatable `--field idx=value`; readback verified |
| `lighting` / `lighting-set SUB` | table read / read-modify-write edit with `--hsv h,s,v` or `--float i=v` (repeatable); sub 4 has only 7 meaningful floats, the tail is preserved; re-sends sub 4 so the firmware renders the change |
| `lighting-mode` | GET `0x16` / SET `0x17`; `--set b0,b1,b2,b3` = fonts, buttons, side, center (values in [lighting.md](lighting.md#effect-modes-0x16-get--0x17-set)) |
| `knob` / `knob-set` | layout-tab block; `knob-set [--tab 1\|2\|3] --byte idx=value` (0-based into the payload: 0=tab, 1..16=A; byte 0 is rejected) does GET→modify→SET, echoes the token from the latest GET, and verifies by readback; `--tab 3` edits the 17-byte Steam block |
| `mode` | `eacloud`, `km`, `keyboard` or `steam`; fire-and-forget because the device reboots. In Steam mode the vendor channel is on interface 1 of `054C:05C4` — see [troubleshooting.md](troubleshooting.md#steam-mode-hid_playstation-kills-the-vendor-hidraw) if no node is found |
| `edit VALUE` | op `0x14` numeric edit field (id `0x0008`) — the Bulbs Effect (breath) time in ms; verified by `0x15` readback (device default 500) |
| `leds raw` / `leds play` | HID Support direct LED control (eAcloud only, interface-1 EP `0x03` via usbfs/libusb): `raw` sends a custom 22-byte report (`--buttons` 7 values + RGB flags + `--seconds`/`--rate`); `play` runs `breathe`, `wave`, `rainbow`, `alt` or `reactive` (uses plaintext `0x10` poll) and accepts `--speed`. Automatically enables HID Support and restores its previous value afterward; reports stop → firmware reverts to normal lighting after ~3 s. `--dry-run` prints the report without touching the device. Requires `udev/99-f2pe.rules` (includes the usbfs rule) or write access to `/dev/bus/usb/<bus>/<dev>` |
| `restore` | op `0x0f` restore defaults |
| `get` / `set` | raw opcode access; **`set` forwards any opcode with no safety guard — never send `0x0a`, `0x13` or `0x19`** ([firmware.md](firmware.md#4-hidden-opcodes--never-send)) |
| `flash` | gates: image length ≤ `0x19000`, explicit `--flash`, `--force` for a same-version reflash |
| `selftest` | rebuilds the captured flash frames offline; needs `work/decrypted_flash.txt` and `SS1010_SV1_V24_RC_20250124.skystar` in the working directory, so it fails in packaged builds |

Every SET is a single encrypted frame verified by readback. Field layouts:
[protocol.md](protocol.md) (state), [layout-blocks.md](layout-blocks.md),
[lighting.md](lighting.md).
