# Handoff — firmware open questions (continuation session)

> **Superseded (2027-01-01 follow-up):** the open targets in this brief were
> investigated; see [firmware.md](firmware.md),
> [open-questions.md](open-questions.md) and the 2027-01-01 revision-log
> entry. Key corrections: Breath Down Time offsets are cfg+0x15e (id) and
> cfg+0x160 (value), not cfg+0x122/+0x124; the 12-byte layout token is stale
> reply-buffer ciphertext (not stored/validated); mode bytes are cfg+0x15c/
> +0x162/+0x188/+0x189; the 0x18 six floats are unconsumed and 0x13 is
> write-only. The text below is the original session brief kept for history.

Goal: keep reverse-engineering the firmware (`work/flash_img.bin`) to resolve
the remaining items in [open-questions.md](open-questions.md#still-open).
Everything in this handoff was established 2027-01-01 by disassembling the
decrypted image with capstone; nothing was sent to the device except
read-only GETs (and earlier live tests recorded in the docs).

## Current state

- Repo: HEAD `1cd552c` (GUI keyboard-tab polish). Working tree clean apart
  from the documentation/handoff commit that added this file. Version is not
  bumped on doc changes.
- Firmware analysis files (git-ignored, local): `work/flash_img.bin` (57512 B;
  valid image 57508 B, last 4 B zero padding), `work/skystar_decrypted.bin`,
  `work/decrypted_config.txt`. Disassembly uses `capstone` from `.venv/`.
- Kernel workaround for Steam mode is **active** on this host:
  `/sys/module/hid/parameters/ignore_special_drivers=1`, hid_playstation not
  loaded, `/etc/modprobe.d/f2pe-steam.conf` blacklists it. Without it the
  Steam-mode vendor hidraw disappears after ~5 s (see
  [troubleshooting.md](troubleshooting.md#steam-mode-hid_playstation-kills-the-vendor-hidraw)).
- Device state: the controller was left in Keyboard-only mode (`0E8F:1223`)
  with HID Support = 0 by earlier GUI/live work. Check with
  `python3 -m f2pe info` and `python3 -m f2pe state`; switch back with
  `python3 -m f2pe mode eacloud` if desired. Mode switches are
  fire-and-forget (`set_noreply`); the device reboots and re-enumerates.
- `/tmp/opencode/*.py` scripts used during the previous session are scratch
  only and not part of the repo — recreate small helpers as needed.

## Safety rules (from AGENTS.md — read it first)

- **Never send** hidden opcodes `0x0a`, `0x13`, `0x19`: `f2pe set` forwards
  any opcode with no guard. Read-only GETs are the only live probes allowed;
  `GET 0x18` is safe and was already probed live (default below).
- No exploratory writes. Any new SET path must be validated offline
  (`tools/offline_selftest.py`, byte-match against `work/decrypted_config.txt`,
  `f2pe flash --dry-run`).
- One host connection at a time (no GUI + CLI concurrently; GUI goes through
  `DeviceWorker` ops only).
- Do not commit firmware dumps, captures, decrypted corpora or keys (`work/`,
  `*.skystar`, `*.exe`, `*.pcapng`, `*.bin` are git-ignored).
- Every wire fact goes into `docs/` and gets a line in
  `docs/revision-log.md`. Version lives only in `f2pe/__init__.py`.

## Verified facts from this session

### Dispatcher and handler addresses (base 0x0, Thumb / Cortex-M4F)

`FUN_00007c70` switches on frame[1] via `tbb [pc, r0]` at `0x7cd6`, table at
`0x7cda`, one byte per op (0..0x19), target = `0x7cda + 2*byte`. The table
entries are `b` stubs at `0x7e9e..0x7ebc` jumping to the handlers:

| op | handler | op | handler | op | handler |
|---|---|---|---|---|---|
| 0x01 | 0x7cf4 | 0x0c | 0x7ec2 | 0x16 | 0x81dc |
| 0x02 | 0x7d14 | 0x0d | 0x7ef4 | 0x17 | 0x821e |
| 0x04 | 0x7d54 | 0x0e | 0x7fc8 | 0x18 | 0x824e |
| 0x06 | 0x82a6 | 0x0f | 0x8030 | 0x19 | 0x827c |
| 0x09 | 0x7d34 | 0x10 | 0x80a0 | unsupported | 0x7dc4 |
| 0x0a | 0x7e12 | 0x11 | 0x80d4 | | |
| 0x0b | 0x7ee6 | 0x12 | 0x810e | | |
| | | 0x13 | 0x8136 | | |
| | | 0x14 | 0x815a | | |
| | | 0x15 | 0x8184 | | |

### 0x18 GET / 0x19 hidden SET — 30-byte block

Storage: 24 bytes at `0x20002350` (= config base `0x200021ec` + `0x164`),
u32 at cfg+0x17c (`0x20002368`), u16 at cfg+0x180 (`0x2000236c`).

- `0x18` GET (0x824e): `memcpy` 24 B from `0x20002350` to reply+3;
  reply length becomes 0x18; copies u32 `[cfg+0x17c]` to reply+0x1b and u16
  `[cfg+0x180]` to reply+0x1f; length += 6 → 0x1e (30 B).
- `0x19` SET (0x827c): `memcpy` 24 B from frame+3 to `0x20002350`; stores
  frame+0x1b u32 → cfg+0x17c and frame+0x1f u16 → cfg+0x180; calls
  `FUN_00001698` then `FUN_0000a26c(1)` (same LED re-render/apply path as
  lighting SET sub 4). **Never send.**
- Live default (read-only GET 2026-12-31):
  `00000000 0000803f 0000803f 0000f042 0000803f 0000803f 2800 f000 6400`
  = six little-endian floats `0.0, 1.0, 1.0, 120.0, 1.0, 1.0`, then
  `28 00 f0 00` (LE u32 `0x00f00028`; also readable as u16 40 and 240),
  then `64 00` (LE u16 100).
- Guess: LED calibration / effect parameters (gains or gamma in the floats,
  timing/threshold in the tail); unverified.
- Note: earlier docs listed these as `cfg+0x140/+0x144` — that was a base
  slip; `0x20002228` is the lighting-table base (cfg+0x3c), so `+0x140` from
  there is cfg+0x17c. Fixed in [firmware.md](firmware.md).

### 0x13 hidden trigger

Handler `0x8136`: writes byte `1` to `0x20001714+0x980` (literal base
`0x20001714`, see literal 0x809c/0x8494), stores frame[3..4] as BE u16 at
+0x981, frame[5] as byte at +0x983, and constant `0x1f4` (500) as u32 at
+0x984; returns ack with no validation. **Never send.** Semantics unknown
(possibly a timer/demo trigger; 500 suggests a period in ms).

### 0x14/0x15 edit pair (Breath Down Time)

Handlers `0x815a` (SET) / `0x8184` (GET). SET reads BE u16 id from
frame[3..4] → cfg+0x122 and BE u16 value from frame[5..6] → cfg+0x124, then
calls `FUN_0000a26c(1)`. GET reads them back and returns 4 B payload
(id `0x0008` = Breath Down Time, ms; live default 500). Confirms earlier
Windows-capture findings; `f2pe edit` verifies via GET readback.

### Base-offset convention (important)

Handlers load the literal at `0x8490` = `0x20002228` (lighting table,
cfg+0x3c) and do `subs #0x3c` to reach the config base `0x200021ec`.
Config-field offsets documented as `cfg+0xNN` are relative to `0x200021ec`.
When reading the lighting-effect-mode offsets (`+0x120/+0x126/+0x14c/+0x14d`
in firmware.md), double-check which base the handler uses before drawing
conclusions.

### Already documented elsewhere (don't redo)

- Dispatcher framing/crypto, config map, RAM literal table, live probe:
  [firmware.md §3](firmware.md).
- Hidden opcode table and why forbidden: [firmware.md §4](firmware.md).
- 0x0d token: firmware blind-copies the 33-byte C+B block to `0x20002379`
  (tab 1) / +0x21 (tab 2); does not validate the token.
- `0x06` validation ranges, `0x0c` mode switch reboot, `0x10` poll copies
  input state from `0x20001814+4..+0xe`, `0x11/0x12` lighting table, `0x15`
  edits: see firmware.md §3.
- Remaining open list: [open-questions.md](open-questions.md#still-open).

## Investigation targets (suggested order)

1. **0x18/0x19 consumers.** Find all readers of `0x20002350`, `cfg+0x17c`,
   `cfg+0x180` (and `FUN_00001698` / `FUN_0000a26c` callers). Decide whether
   the six floats are colour/gradient/gain parameters and what the u32/u16
   tail controls. Use Ghidra (import `work/flash_img.bin`, ARM:LE:32:Cortex,
   base 0x0) or capstone xref scanning for literals `0x20002350`, `0x20002368`,
   `0x2000236c`, and offsets 0x164/0x17c/0x180.
2. **0x13 state consumers.** Find readers of `0x20001714+0x980..+0x984`
   (IRQ handlers: TMR0 at 0xf02d, USBD 0xf551, QEI0/1 0xca99/0xcac1 — check
   timer ISR and main loop). Determine what the u16 at +0x981 and byte at
   +0x983 are and whether 500 is a period/count.
3. **Breath Down Time consumer.** Find readers of `cfg+0x124` (and
   `cfg+0x122`); likely the lighting breath effect in `FUN_00009504` /
   `FUN_0000a26c`. Relate to the `0x18` block.
4. **12-byte token + tab1 A[11..15].** Check whether anything reads
   `0x20002379` after `0x0d` (maybe a Bluetooth/companion channel or USB
   response), and who reads tab-1 bytes 11..15 (cfg+0x0c+11..15).
5. **Remaining firmware RE from open-questions:** input path / `0x10` reply
   generator at `0x20001814`; QEI knob engine (IRQ84/85,
   `FUN_00003644`/`FUN_00003680`); lighting engine details; mode machine and
   USB identity descriptors; NVM persistence map; bootloader (`0x0a` path,
   `SS900_FPS_BOOT`) — analysis only, never send `0x0a`; gradient control
   point pairing (`DAT_00009814`); HID Support byte purpose (no observable
   effect found in eAcloud/keyboard mode); `.cyacd2` handling in the exe.
6. **Optional live probes** (read-only only): `python3 -m f2pe get 0x18`
   confirms the block; `python3 -m f2pe info` shows the current mode. If a
   test needs a different mode, `python3 -m f2pe mode eacloud|km|keyboard|steam`
   (Steam needs the kernel workaround above). Never hold two connections.

## Tooling

```sh
# checks
python3 tools/offline_selftest.py
python3 -m f2pe selftest
python3 -m py_compile f2pe/*.py

# read-only live probes (one host connection at a time)
python3 -m f2pe info
python3 -m f2pe state
python3 -m f2pe get 0x18

# disassembly with capstone (base 0)
.venv/bin/python - <<'EOF'
from capstone import *
img = open('work/flash_img.bin', 'rb').read()
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
for i in md.disasm(img[0x824e:0x827c], 0x824e):
    print('%04x: %s %s' % (i.address, i.mnemonic, i.op_str))
EOF
```

Ghidra headless is available (`/opt/ghidra/support/analyzeHeadless`); the
project currently holds the Windows exe, so import the firmware as a new
program (processor `ARM:LE:32:Cortex`, base 0x0) for xref work if needed.

## Deliverables before closing the next session

- Update [firmware.md](firmware.md) with hard facts (handlers, addresses,
  semantics once proven), [open-questions.md](open-questions.md) (move
  resolved items to **Done**, adjust the still-open list), and add a
  `docs/revision-log.md` entry per wire/firmware fact learned.
- Commit with a clear message (no version bump for docs/RE work).
- If a live experiment changed device state, restore it (note current state
  above) and record the verification in open-questions/revision-log.
