# Reverse-engineering: corpus, tooling, method

How the protocol in [protocol.md](protocol.md) was recovered, and how to
re-run the analysis. Everything under `work/`, the raw `*.pcapng` captures,
the vendor `.exe` and the `.skystar` are **not tracked** (`.gitignore`); copy
them in locally to use the offline scripts.

## Analysis inputs (local only)

| input | what it is |
|---|---|
| `F2PE-Options-V2.2.exe` | Windows app (PE32+ x64, Qt5, statically linked hidapi) |
| `SS1010_SV1_V24_RC_20250124.skystar` | firmware container (AES-ECB, 0x4B000 bytes; format in [firmware.md](firmware.md)) |
| `captures/*.pcapng` | raw USB captures (USBPcap + Wireshark 5 on Windows 11), 100s of MB |
| `work/` | Ghidra project, decrypted corpora, dumps (`*.out`), `flash_img.bin`, previews |
| `.venv/` | analysis deps: `hidapi`, `pefile`, `capstone` (PySide6 is **not** here — the GUI runs on system `python3`) |

Tracked in git: `captures/action-log-merged.txt` (every UI action with
wall-clock timestamps), `captures/action-log.txt`,
`captures/write-timeline.txt` (every non-poll write), `captures/README.txt`
(the original capture notes — superseded by protocol.md where they disagree:
the K&M/Keyboard PID is `0E8F:1223`, not 1224, and the control-channel replies
arrive on EP `0x81`, not `0x84`).

## Capture corpus

| file | size | time span |
|---|---|---|
| `config.pcapng` | 284 MB | 14:14:14–14:44:14 |
| `config-2.pcapng` | 724 MB | 14:44:14–15:38:19 |
| `config-merged.pcapng` | 1008 MB | chronological merge of the two above (t=0 = 14:14:14.67) |
| `flash.pcapng` | 127 MB | 15:40:29+ (flash session) |

Capture wall clock lags the action log by ~1–2 s.

USB device-address history (`usb.device_address`):

| addr | identity | period |
|---|---|---|
| 2 | `1CCF:1014` eAcloud | until t≈2714 |
| 5 | `0E8F:1223` Keyboard & Mouse | mode switch → reboot |
| 6 | `1CCF:1014` | switched back to eAcloud |
| 7 | `1CCF:1014` | post-flash reboot |

K&M and Keyboard-only share `0E8F:1223`; they are told apart by the USB product
string (`F2PE keyboard&mouse mode` vs `F2PE keyboard mode`).

### Config-session timeline (config-merged t=0 at 14:14:14.67)

- 14:14:23 connect handshake + query burst
- 14:16–14:23 UI exploration before BATCH1 (op 0x06 dumps, op 0x0c)
- 14:29:23 brightness 45→100 → op 0x06 (14:29:25, payload[2]=0x64)
- 14:29:49 debounce 6→13 → op 0x06 (payload[5]=0x0d)
- 14:31:57..14:32:17 checkbox toggles → op 0x06 toggling payload[4], [1], [13]
- 14:32:21 edit 500→250 → op 0x14 `00 08 00 fa`; 14:32:26 → `00 08 01 f4`
- 14:34:18 fonts light Close → op 0x17 `00 01 03 01`
- 14:45:57..14:46:06 lighting mode ops
- 14:46:55..14:51:29 combo walks (sensitivity/KD) → op 0x06 bursts
- 14:59:28 mode switch to K&M → op 0x0c `01` on addr2, device reboots → addr5 (0E8F:1223)
- 15:00:31..15:12:49 knob-map writes → op 0x0d (7 writes)
- 15:27:26 switch back to eAcloud → op 0x0c `00` on addr5; reboot → addr6 (1CCF:1014)
- 15:34:37..15:35:38 light colours → op 0x11 5-frame bursts (6 colours = 30 writes)
- 15:35:47 restore default → op 0x0f `ff`, op 0x06
- 15:41:10..15:41:20 flash → 1109 op 0x04 frames on addr6, then reboot → addr7

Decrypted listings: `work/decrypted_config.txt` (148 frames),
`work/decrypted_flash.txt` (1124 frames), `work/replies_config*.txt`.

## Ghidra

Ghidra 12.2 at `/opt/ghidra`. Project `work/ghidra`, name `F2PE`, holds the
analysed `F2PE-Options-V2.2.exe`; the firmware image is imported separately
(`work/flash_img.bin`, ARM:LE:32:Cortex, base 0x0).

```sh
/opt/ghidra/support/analyzeHeadless work/ghidra F2PE \
  -process F2PE-Options-V2.2.exe -noanalysis \
  -scriptPath "$PWD/tools/ghidra_scripts" -postScript Dump.java 0x140003310
```

pyghidra does **not** work on the analysis host (Java 25 issue) — use the Java
scripts. Outputs are saved as `work/*.out`.

| script | usage |
|---|---|
| `Survey.java` | overview of the program |
| `Dump.java <hex VA...>` | decompile listed functions |
| `RefsTo.java <addr>` | references to an address |
| `FieldRefs.java <offsets...>` | references to struct/ui offsets |
| `ListFuncs.java <lo> <hi>` | list functions in an address range |

String VA mapping for the exe: file offset = VA − 0x140000000 − 0x400 (text)
or − 0x4b600 for `.rdata`.

## Analysis scripts (`tools/`)

| file | purpose | needs |
|---|---|---|
| `usbpcap_extract.py` | stream pcapng, parse USBPcap pseudo-header; `--mode summary/writes/all02/handshake` | captures |
| `survey_poll.py` | poll framing/checksum + handshake framing survey | captures |
| `test_handshake.py` | proves `C = AES(R, Kstatic)` against the capture | captures |
| `decrypt_capture.py` | decrypt config writes → `work/decrypted_config.txt` | captures |
| `decrypt_flash.py` | decrypt flash writes → `work/decrypted_flash.txt`, reconstructs `work/flash_img.bin` | captures |
| `decrypt_replies.py <pcapng> <out>` | decrypt EP 0x81 non-poll replies and pair them with requests → `work/replies_config*.txt` | captures |
| `offline_selftest.py` | round-trips every captured SET payload through the `f2pe` parsers/builders → `ALL OK` | `work/decrypted_config.txt` |
| `probe_win.py` | Windows hidapi live probe: read-only burst, raw GET, `0x0d` RMW with restore (non-blocking read + 2 ms poll loop; see note below) | hidapi + device |
| `ui_auto_win.ps1` | Windows UI automation for the original exe (UIA by Qt objectName + SendKeys; plan ops `launch/click/type/ok/close`; the success popup is a `QMessageBox` in the main window's UIA subtree; needs a foreground window and focus check) | exe + device |
| `extract_aes_tables.py` | extract AES tables from the exe `.data` section and sanity-check them | exe, `pefile` |
| `find_tea.py` | locate crypto constants in the exe and disassemble around them | exe, `pefile`, `capstone` |
| `ghidra_survey.py` | survey the Ghidra project (xrefs to key strings, imports, sections) | pyghidra (broken on this host) |
| `f2pe.py`, `f2pe_gui.py`, `aes.py` | compatibility shims that re-export the `f2pe` package | — |

`tools/f2pe.py` also exposes the library helpers used by the self-test:
`parse_state`/`build_state`, `parse_block`/`build_block`,
`parse_lighting`/`build_lighting`, `key_name`.

`tools/probe_win.py` is the Windows counterpart to the Linux `f2pe` CLI (the
Linux tool opens `/dev/hidraw*`, which does not exist on Windows). On the
`hidapi` binding `read(n, 0)` blocks forever, so the script switches the
handle to non-blocking mode and polls in 2 ms steps; the wire convention is
unchanged (`00` report-ID byte + 64-byte frame).

## Windows app internals (reference)

- Device object: +0x1f = session key C (16 B), +0x27 = rand echo bytes,
  +0x18..+0x1d flags, +0x20e/+0x210 params, +0x23d version string,
  +0x298 current state-fn pointer, +0x2a0/+0x2b0/+0x2b8/+0x2c0 (+0x2c0 = hidapi
  handle wrapper), +0x28c, +0x2c0.
- `FUN_140010110(hid, buf, 0x41)` = hid_write; `FUN_14000fef0` =
  hid_read_timeout.
- `FUN_140003310(dev, opcode, payload, plen, out_len*, ...)` = generic
  encrypted request/response: builds frame, checksum, encrypt unless 0x10,
  send, recv, decrypt unless 0x10, validate reply[1]==opcode & reply[0]<0x40,
  returns payload len = reply[0]-2.
- Command wrappers: 140002670 handshake, 140003050/34d0/3670/37f0/3980/3b90/
  44b0/4620 app commands, 140004130 poll, 140004890 flash, 140003310 generic.
  `FUN_1400034d0` = `0x14` sender (Breath Down Time): payload = u16 BE id
  @dev+0x20e + u16 BE value @dev+0x210, frame len 6, waits ack op 0x14.
  Slot `0x140027e00` = `lineEditBreathDownTime` handler (`QString::toInt`
  base 10 → dev+0x210, then sets the next state fn via `FUN_140004020`:
  dev+0x2a0 ← dev+0x298, dev+0x298 ← rdx). dev+0x20e/0x210 are loaded from
  the `0x15` GET reply bytes 0..1 / 2..3 (u16 BE).
- `FUN_140028470` = retranslateUi: combo items are set with `setItemText(idx,
  translate("MainWindow", text))` via the thunk at 0x14004de38; all combo item
  lists are tabulated in `docs/layout-blocks.md` (Steam) and `docs/lighting.md`.
- Mode gating: the app disables the three gameplay tab pages unless the device
  is in that mode (Steam tab disabled in eAcloud, enabled in Steam mode; the
  mode combo `ui+0x5a8` shows the current mode). `FUN_140003980` (`0x0d`
  sender) uses payload len `0x32` for tabs 1/2 and `0x11` (17) for tab 3.
- UI entry points: `FUN_14001b640` (UpdateForSkystar_), `FUN_140028030` (file
  dialog), `FUN_140005010` (skystar loader).
- `FUN_14001b640` process/single-instance guard: creates mutex `StakStar`
  (`CreateMutexW`; `ERROR_ALREADY_EXISTS` 0xb7 path), runs `tasklist\r\n` via
  QProcess and scans for competing config process names (`FPS EMP Gen2
  Options`, `ONTROLLER-options`, `TaikollerOptions`, `Nostroller  Options`,
  `UpdateForSkystar_`), then opens `F2PE Options V2.2`.
- Legacy/alternate UI strings in the exe fallback translation table (not
  exposed by the current languagepack/UI): `Work with button light` (fallback
  for `TabLabel4.combobox2_2`, the fonts/background effect combo's "Open"
  item; firmware fonts mode is only 0/1), `Delay Report Start` (fallback for
  `GLobeSetup.label8`, the anti-touch checkbox), and `HID light Support`
  (retranslateUi text for the HID support control; languagepack says
  `HID Support`). Internal combo object names: `comboBoxBackgroundLightBind` =
  fonts/background effect (Close/Open), `comboBoxStartLightMode` =
  buttons/START effect (Solid/Animation); no hidden third mode was found.
- `.cyacd2` appears only in the file-dialog filter; no Cypress parser strings
  or loader path exist.
- App quirks: a success popup after every write blocks real mouse/keyboard
  input until OK is clicked; UI automation value reads lag by seconds to
  minutes. The wire is the ground truth.
