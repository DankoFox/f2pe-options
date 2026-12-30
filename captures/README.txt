F2PE USB CAPTURE PACKAGE - 2026-12-30
======================================
Device: F2PE controller, USB VID 1CCF PID 1014 (eAcloud mode)
        In Keyboard&Mouse mode the SAME device re-enumerates as VID 0E8F PID 1223 (different USB identity!)
Environment: Windows 11, Wireshark 5.0.1 + USBPcap 1.5.4.0 (extcap via tshark), hub = Intel USB 3.10 xHCI root hub ("\\.\USBPcap2"), controller on root port 3.

FILES (this folder)
- config.pcapng     (284 MB)   capture 1: 14:14:14 - 14:44:14 local time
- config-2.pcapng   (724 MB)   capture 2: 14:44:14 - 15:38:19
- config-merged.pcapng (1008 MB)  both of the above merged chronologically - analysis can use just this one
- flash.pcapng      (127 MB)   firmware flash session: ~15:40:55 - ~15:55
- action-log-merged.txt        every UI action with wall-clock timestamps (+ corrections/annotations)
- write-timeline.txt           every config-write packet: wall-clock time + payload hex prefix
- README.txt                   this file

USBPCAP DEVICE ADDRESS HISTORY (usb.device_address field)
- addr 2 : 1CCF:1014 eAcloud    - all of config.pcapng; config-2 until t=896.6 (14:59:11)
- addr 5 : 0E8F:1224 K&M mode   - config-2 t=897.2 - t=2575.6 (mode switched by user, device rebooted)
- addr 6 : 1CCF:1014 eAcloud    - config-2 t=2575.6 (15:27:26) - end; flash.pcapng until t=51.8
- addr 7 : 1CCF:1014 post-flash - flash.pcapng t=51.8 - end (flash reboot)

PROTOCOL OBSERVATIONS
1. The app continuously polls the device with 64-byte interrupt OUT reports (EP 0x02):
   format: 0e 10 <seq> "get key data" <zero pad> <checksum>   (~10ms interval)
   Responses come back on EP 0x84 (interrupt IN), game-pad input reports on EP 0x81.
2. On connect (app start or device arrival) there is a ~17-25 packet binary handshake burst
   (looks like key exchange - later config writes appear encrypted/obfuscated).
3. Config writes are single 64-byte reports on EP 0x02. Light color changes produce
   5-write bursts. One write per setting change. Timing: see write-timeline.txt.
4. Mode switch (eAcloud <-> Keyboard&Mouse) = one write, then the DEVICE REBOOTS and
   re-enumerates under the other VID:PID. Captured in both directions.
5. Firmware flash sequence (flash.pcapng, times relative to its start):
   - t=15.4  Update clicked (15:41:10 local)
   - t=25    app popup (auto-dismissed)
   - t=41.9-51.8  1126 non-poll 64-byte writes (~72 KB payload) = firmware transfer
   - t=51.8  device reboot, re-enumerates as 1CCF:1014 addr 7
   - after   app reconnect handshake + stream resumes
   NOTE: .skystar file is 307,200 bytes but only ~72 KB crossed the wire -
   compare payloads against the file to determine encoding (diff/compression/padding).
6. App quirks worth knowing: a success popup after every write blocks real mouse/keyboard
   input until OK is clicked; UI automation value reads lag behind by seconds-to-minutes.
   The wire is the ground truth (write-timeline.txt).

SUGGESTED WIRESHARK DISPLAY FILTERS
- All host->device reports:      usb.device_address == N and usb.endpoint_address == 0x02 and usb.data_len > 0
- Config writes (no polls):      same + !(usbhid.data[0:2] == 0e:10)   (polls all start 0e 10)
- Enumerations:                  usb.idVendor == 0x1ccf  or  usb.idVendor == 0x0e8f

SEMANTIC MAPPING
Cross-reference write-timeline.txt (what happened on the wire, when) with
action-log-merged.txt (what setting was changed, when) - the timestamps line up
to within a second. Guide actions coverage:
  a) connect/auto-read  - captured (config.pcapng t~9s: 3 control reads + handshake)
  b) brightness 100     - captured
  c) debounce 13        - captured
  d) remap BT-A -> Z    - captured (real keypress; injected keys are rejected by the app)
  e) knobs (VOL axes + reverse) - partially: user's manual changes at config-2 t~960-975
  f) button light pure red - captured (5-write burst) + 5 more distinct colors
  g) mode switch        - captured BOTH directions with full re-enumerations
  + all combos walked through every item, checkboxes, edit field, restore default,
    + complete firmware flash

COPY TO ANALYSIS MACHINE
Copy this entire captures\ folder to e.g.:
  /home/danko/Downloads/F2PE-Options-V2.2/captures/
along with the firmware file SS1010_SV1_V24_RC_20250124.skystar for payload comparison.
