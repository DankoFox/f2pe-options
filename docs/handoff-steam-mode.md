# Handoff — Steam mode support on Linux

Goal: make the Linux tool discover the controller in Steam mode and make the
Steam tab editable. All facts below were verified live 2027-01-01 (Windows,
probe + original app; see [revision-log.md](revision-log.md) and
[protocol.md](protocol.md) §1).

## Facts to rely on

- Steam mode = `054C:05C4` (DualShock 4 identity). HID interface 0 = DS4
  gamepad (usage page 1, usage 5); **interface 1 = the vendor control channel**
  (`usage_page 0xFF00`, usage `0x01`, product "Sky Star").
- Steam-mode vendor report descriptor (differs from eAcloud's `VENDOR_DESC`,
  which lacks the repeated `1500 26ff00 7508 9540` block before the output
  collection):
  `0600ff0901a10119012940150026ff0075089540810019012940150026ff00750895409100c0`
  (eAcloud: `0600ff0901a10119012940150026ff00750895408100190129409100c0`).
  The protocol works identically in Steam mode: handshake → V24; `0x0b` → `03`;
  `0x06`, `0x0e 01/02/03` all answered.
- `0x0b` GET returns the current mode byte: `00` eAcloud, `03` Steam
  (01/02 = K&M / Keyboard, not observed live yet).
- `0x0d` layout write for **tab 3** is a **17-byte payload** `[03][A3 16]`
  (acks empty); firmware copies 16 B `A3` → `cfg+0x2c`; `0x0e 03` reply is 17
  bytes (`03` + `A3`). Verified: probe RMW flip/readback/restore, and the
  original app in Steam mode changed `comboBoxPS4A` Square→Fork → readback
  `03 01 01 02 03 04 05 0b 00 00 1e 1e 00 00 1f 1f 00`.
- Tab-3 field map + combo item lists (30-item PS4/digital list, 6-item analog
  list, defaults): [layout-blocks.md](layout-blocks.md#tab-3--steam).
- `0x0c` mode switch works both ways: `03` eAcloud→Steam, `00` Steam→eAcloud
  (fire-and-forget; the device reboots and re-enumerates). No physical key
  combo is needed once the vendor node is found.
- The original app gates gameplay tabs by mode: the Steam tab is disabled in
  eAcloud mode and enabled in Steam mode. No success popup was observed for a
  Steam-mode change (unlike eAcloud).

## Tasks

1. **Vendor descriptor match** — `f2pe/core.py`
   - `find_vendor_hidraw_info()` currently requires `rd == VENDOR_DESC` (exact
     64-byte descriptor) — this is why Steam mode was reported as unreachable.
     Match structurally instead, e.g. a pure helper
     `is_vendor_descriptor(rd)` checking the common prefix
     `06 00 ff 09 01 a1 01 19 01 29 40 15 00 26 ff 00 75 08 95 40 81 00`
     (or at least `06 00 ff 09 01 a1 01`), accepting both descriptors. Keep
     `VENDOR_DESC` for tests.
   - `resolve_mode(0x054c, 0x05c4)` already returns 3.
   - `detect_steam_ds4()` / CLI / GUI messages: with the fix, a Steam-mode
     device has a vendor node and is ordinary; keep the "hold
     Start+FX-L+FX-R+BT-A" hint only for the no-vendor-node case.
2. **Tab-3 block payload** — `f2pe/core.py`
   - `build_block(tab, A, C, B)`: for `tab == 3` return `bytes([3]) + bytes(A)`
     (17 B) instead of requiring C/B. `parse_block()` already handles 17-byte
     replies → `(3, A, b'', None)`.
   - CLI `knob-set` currently hard-codes tab 1 (`dev.get(0x0e, b'\x01')`, 50-byte
     check) — give it a `--tab` option (GET `0x0e <tab>`, build with
     `build_block`, verify readback by GET).
   - CLI `mode` choices are `eacloud|km` only — add `steam` (0x03) and
     `keyboard` (0x02).
3. **Steam tab in the GUI** — `f2pe/gui.py`
   - `_build_tab_steam()` (~line 865) is a read-only reference label: replace
     with editable controls — PS4 button combos A/B/C/D/FX_L/FX_R/Start (30-item
     list), per-side knob: analog/digital radio, reverse checkbox, analog
     combo (6-item list), digital CCW/CW combos (30-item list), Apply /
     Restore default.
   - Remove the Steam WIP overrides: `MODE_TAB_NOTICES[3]`, `_apply_mode_gating()`
     forcing `steam_body.setVisible(False)` (~line 1122), mode combo item 3
     disabled (~line 590), `_switch_mode` WIP popup (~line 1417). Steam should
     follow the same mode-gating as the other gameplay tabs.
   - `op_set_block(tab, A, C, B)` → use the new `build_block` for tab 3;
     verify by GET `0x0e 03` readback. `_populate_steam(raw)` → fill the
     controls; `_steam_block`-style builder → A3.
4. **Verify**
   - Offline (any OS): `python3 tools/offline_selftest.py` → ALL OK;
     `python3 -m py_compile f2pe/*.py`; extend the self-test with
     `is_vendor_descriptor` for both descriptors and `build_block(3, A, ...)`
     → 17 bytes.
   - Live (Linux): eAcloud `f2pe info/state` works; switch to Steam (GUI mode
     combo or `f2pe mode steam`); `f2pe info` works via `054C:05C4` interface 1
     (uid 0x0b should read `03`); GUI Steam tab enabled and editable; change a
     PS4 combo → GET `0x0e 03` readback changed; restore default; switch back
     to eAcloud (`0x0c 00`).
   - Note: on Windows the HID stack wedged after a few minutes idle (writes
     `-1`; needed a physical replug) — Linux hidraw/sysfs is not affected.

## Windows-only helpers (dev tools, not part of the Linux runtime)

- `tools/probe_win.py` — hidapi live probe (`read`, `get <op> [hex]`,
  `rmw0d`); non-blocking read + poll loop; vendor filter (`1CCF`/`0E8F`).
- `tools/ui_auto_win.ps1` — drives the original Windows app via UIA
  (`click:<aid>`, `click:tab:<name>`, `type:<aid>:<text>`, `ok`, `launch`).
- Notes: `work/notes/live-2027-01-01-*.txt` (not tracked).
