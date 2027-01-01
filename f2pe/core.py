#!/usr/bin/env python3
"""f2pe - native Linux control tool for the Gamo2 FAUCETWO Portable (F2PE).

Protocol reference: docs/protocol.md. Every command except `flash --dry-run`
talks to the device; `--dry-run` is only implemented for `flash` (prints the
frames that would be sent, touches nothing). Live use requires access to the
vendor hidraw node (root or udev rule; see udev/99-f2pe.rules).

Only the vendor control interface (usage page 0xFF00, no report IDs, 64-byte
in/out reports) is ever opened.
"""
import argparse
import glob
import json
import os
import random
import select
import struct
import sys
import time

from . import aes, leds

KSTATIC = bytes.fromhex('07080c4336575936200c090000000000')
# eAcloud-mode vendor report descriptor (interface 2).
VENDOR_DESC = bytes.fromhex(
    '0600ff0901a10119012940150026ff00750895408100190129409100c0')
# Steam-mode vendor report descriptor (interface 1 of the DualShock 4 identity,
# 054C:05C4): same collection, but repeats `15 00 26 ff 00 75 08 95 40` before
# the output collection.
STEAM_VENDOR_DESC = bytes.fromhex(
    '0600ff0901a10119012940150026ff0075089540810019012940150026ff00750895409100c0')
# Common prefix of both descriptors (usage page 0xFF00, usage 1, 64x8-bit input
# report). The vendor node is matched structurally on this prefix — an exact
# byte match would miss the Steam-mode descriptor.
VENDOR_DESC_PREFIX = bytes.fromhex(
    '0600ff0901a10119012940150026ff00750895408100')


def is_vendor_descriptor(rd):
    """True if rd is the F2PE vendor control report descriptor.

    Accepts both the eAcloud (VENDOR_DESC) and the Steam (STEAM_VENDOR_DESC)
    variants, which share the prefix VENDOR_DESC_PREFIX and differ only in an
    extra input-limits block before the output collection.
    """
    return rd.startswith(VENDOR_DESC_PREFIX)


# Mode switch (opcode 0x0c) value <-> USB VID:PID. eAcloud is the default;
# each other mode re-enumerates under its own PID. 1223/1225 are tentative
# (only 1CCF:1014 and 0E8F:1223 are confirmed from captures/live).
# NOTE: Keyboard & Mouse and Keyboard-only BOTH enumerate as 0E8F:1223 (see
# resolve_mode) — the USB product string is the real discriminator. This map is
# a fallback only and must not be used as the primary mode source.
MODE_NAMES = ['eAcloud', 'Keyboard & Mouse', 'Keyboard', 'Steam']
MODE_BY_PID = {
    (0x1ccf, 0x1014): 0,   # eAcloud
    (0x054c, 0x05c4): 3,   # Steam = DualShock 4 identity, vendor channel on if 1
}
# In Steam mode the controller presents as a Sony DualShock 4 (054c:05c4);
# its interface 1 IS the 0xFF00 vendor control channel (matched by
# is_vendor_descriptor), so the tool reaches it normally over USB.

# ---------------------------------------------------------------- framing

def build_frame(op, payload=b'', rand=None):
    if len(payload) > 57:
        raise ValueError('payload too long')
    n = 2 + len(payload)
    f = bytearray(64)
    f[0] = n
    f[1] = op
    f[2] = random.randrange(256) if rand is None else rand
    f[3:3 + len(payload)] = payload
    f[63] = sum(f[1:n + 1]) & 0xff
    return bytes(f)


def build_handshake1(rand=None, R=None):
    R = os.urandom(16) if R is None else R
    f = bytearray(64)
    f[0] = 0x12
    f[1] = 0x01
    f[2] = random.randrange(256) if rand is None else rand
    f[3:19] = R
    f[63] = sum(f[1:0x12 + 1]) & 0xff
    return bytes(f), R


def frame_ok(pt):
    n = pt[0]
    return 2 <= n <= 62 and pt[63] == (sum(pt[1:n + 1]) & 0xff)


def parse_frame(pt):
    if not frame_ok(pt):
        raise ValueError('bad frame/checksum: ' + pt[:8].hex())
    n = pt[0]
    return pt[1], pt[2], pt[3:n + 1]


# ---------------------------------------------------------------- hidraw

def find_vendor_hidraw():
    return find_vendor_hidraw_info()[0]


def detect_steam_ds4():
    """Return (vid, pid) if the controller is enumerating as a DualShock 4
    (Steam mode), else None. Only used for the no-vendor-node error hint: in
    Steam mode the vendor channel is interface 1 of the DS4 identity and is
    normally found, so a DS4 without a vendor node means the enumeration is
    incomplete (replug) or it is a genuine Sony pad."""
    for u in glob.glob('/sys/bus/usb/devices/*/idVendor'):
        try:
            vid = int(open(u, 'rb').read().strip(), 16)
            pid = int(open(os.path.join(os.path.dirname(u), 'idProduct'), 'rb').read().strip(), 16)
        except (OSError, ValueError):
            continue
        if (vid, pid) == (0x054c, 0x05c4):
            return vid, pid
    return None


def find_vendor_hidraw_info():
    """Return (path, vid, pid, product) of the F2PE vendor control hidraw node."""
    for h in sorted(glob.glob('/sys/class/hidraw/hidraw*')):
        dev = os.path.join(h, 'device')
        try:
            rd = open(os.path.join(dev, 'report_descriptor'), 'rb').read()
        except OSError:
            continue
        if not is_vendor_descriptor(rd):
            continue
        usbdev = os.path.join(dev, '..', '..')  # .../1-10 (the USB device)
        vid = pid = None
        product = ''
        try:
            vid = int(open(os.path.join(usbdev, 'idVendor'), 'rb').read().strip(), 16)
        except (OSError, ValueError):
            pass
        try:
            pid = int(open(os.path.join(usbdev, 'idProduct'), 'rb').read().strip(), 16)
        except (OSError, ValueError):
            pass
        try:
            product = open(os.path.join(usbdev, 'product'), 'rb').read().strip().decode('utf-8', 'replace')
        except OSError:
            product = ''
        return '/dev/' + os.path.basename(h), vid, pid, product
    return None, None, None, ''


def resolve_mode(vid, pid, product=''):
    """Return the F2PE mode index (0..3) from the USB identity, or None.

    Keyboard & Mouse and Keyboard-only BOTH enumerate as 0E8F:1223 and are
    distinguished by the USB product string ("F2PE keyboard&mouse mode" vs
    "F2PE keyboard mode"), NOT by the PID. Steam mode presents as a Sony
    DualShock 4 (054C:05C4) whose interface 1 is the vendor control channel."""
    if (vid, pid) == (0x1ccf, 0x1014):
        return 0
    if (vid, pid) == (0x054c, 0x05c4):
        return 3
    if vid == 0x0e8f:
        p = (product or '').lower()
        if 'mouse' in p:
            return 1  # Keyboard & Mouse
        if 'keyboard' in p:
            return 2  # Keyboard-only
    return MODE_BY_PID.get((vid, pid))


class Device:
    def __init__(self, path=None, prefix=b'\x00', verbose=False):
        self.path = path or find_vendor_hidraw()
        if not self.path:
            ds4 = detect_steam_ds4()
            if ds4:
                raise SystemExit('controller is in Steam mode (DualShock 4 %04X:%04X) '
                                 'but its vendor control channel was not found — replug '
                                 'it, or hold Start+FX-L+FX-R+BT-A for 3 s to return '
                                 'to eAcloud' % ds4)
            raise SystemExit('F2PE vendor control hidraw node not found')
        self.prefix = prefix
        self.verbose = verbose
        self.fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
        self.key = None

    def close(self):
        os.close(self.fd)

    def _wr(self, frame):
        self.drain()
        os.write(self.fd, self.prefix + frame)

    def drain(self):
        while True:
            r, _, _ = select.select([self.fd], [], [], 0)
            if not r:
                return
            try:
                os.read(self.fd, 256)
            except (BlockingIOError, OSError):
                return

    def _rd(self, timeout=1.0):
        r, _, _ = select.select([self.fd], [], [], timeout)
        if not r:
            raise TimeoutError('no reply from device')
        raw = os.read(self.fd, 256)
        if len(raw) == 65:
            raw = raw[1:]
        return raw[:64]

    # -- protocol

    def handshake(self):
        """Plaintext pkt1, derive C, pkt2; returns version string."""
        pkt1, R = build_handshake1()
        self.key = aes.block_encrypt(R, KSTATIC)
        self._wr(pkt1)
        pt = aes.ecb_decrypt(self._rd(), self.key)
        op, _, _ = parse_frame(pt)
        if op != 0x01:
            raise ValueError('unexpected pkt1 reply op %#x' % op)
        op2, _, pay = self._cmd(0x02, b'', rand=random.randrange(256))
        if op2 != 0x02:
            raise ValueError('unexpected pkt2 reply op %#x' % op2)
        return pay.decode('ascii', 'replace')

    def _cmd(self, op, payload=b'', rand=None):
        """Encrypted request/response. Returns (op, rand_echo, payload)."""
        if self.key is None:
            self.handshake()
        f = build_frame(op, payload, rand)
        self._wr(aes.ecb_encrypt(f, self.key))
        pt = aes.ecb_decrypt(self._rd(), self.key)
        return parse_frame(pt)

    def get(self, op, payload):
        rop, _, pay = self._cmd(op, payload)
        if rop != op:
            raise ValueError('reply op %#x != request %#x' % (rop, op))
        return pay

    def set(self, op, payload):
        rop, _, pay = self._cmd(op, payload)
        if rop != op:
            raise ValueError('reply op %#x != request %#x' % (rop, op))
        return pay

    def set_noreply(self, op, payload=b'', rand=None):
        """Send an encrypted command without waiting for a reply.

        Used for commands that reboot the device (mode switch 0x0c), where the
        firmware may reset before the ack is written back to the host.
        """
        if self.key is None:
            self.handshake()
        f = build_frame(op, payload, rand)
        self._wr(aes.ecb_encrypt(f, self.key))

    def poll(self, seq=0):
        f = build_frame(0x10, bytes([seq]) + b'get key data', rand=0x10)
        # poll: frame[0]=0x0e, frame[1]=0x10, frame[2]=seq, frame[3..]=text
        # build_frame puts rand at [2] -> pass seq as rand and payload=text
        f = build_frame(0x10, b'get key data', rand=seq)
        f = bytearray(f)
        f[1] = 0x10
        f[2] = seq
        f[3:15] = b'get key data'
        f[63] = sum(f[1:0x0e + 1]) & 0xff
        self._wr(bytes(f))
        return self._rd()


# ---------------------------------------------------------------- config state

STATE_FIELDS = [
    ('lead', 0), ('flag1', 1), ('brightness', 2), ('x3', 3), ('flag4', 4),
    ('debounce', 5), ('x6', 6), ('x7', 7), ('x8', 8), ('x9', 9),
    ('x10', 10), ('x11', 11), ('x12', 12), ('x13', 13),
]


def state_get(dev):
    return dev.get(0x06, b'\x00')


def state_set(dev, st):
    if len(st) != 14:
        raise ValueError('state must be 14 bytes')
    st = bytearray(st)
    st[0] = 1
    return dev.set(0x06, bytes(st))


REVERSE_DELAY_MS = [1, 2, 4, 8, 16, 32]
SENSITIVITY_NAMES = ['Default', '1', '2', '3']
# KD = knob/QEI debounce window (cfg+0x18c raw 3/4/5 ms; not keyboard debounce).
KNOB_DEBOUNCE_NAMES = ['Default', '4ms', '5ms']
KB_DEBOUNCE_NAMES = KNOB_DEBOUNCE_NAMES  # backwards-compatible alias


def parse_state(b):
    """Decode the 14-byte 0x06 state block (GET reply or SET payload)."""
    if len(b) != 14:
        return None
    return {
        'lead': b[0],
        'bulbs': b[1],
        'brightness': b[2],
        'reverse_delay': bit_index(b[3]),
        'hid_support': b[4],
        'debounce': b[5],
        'steam_reverse_delay': bit_index(b[6]),
        'keyboard_hold': (b[7] << 8) | b[8],
        'steam_hold': (b[9] << 8) | b[10],
        'sensitivity': b[11],
        # KD (knob/QEI debounce) — keep the old kb_debounce key too for API compat.
        'knob_debounce': (b[12] - 3) if 3 <= b[12] <= 5 else 0,
        'kb_debounce': (b[12] - 3) if 3 <= b[12] <= 5 else 0,
        'anti_touch': b[13],
    }


def bit_index(mask):
    """Index of the single bit in a 1<<n mask (0 if none)."""
    for i in range(8):
        if mask == (1 << i):
            return i
    return 0


def build_state(d):
    """Build the 14-byte 0x06 SET payload from parsed fields (byte0 forced 1)."""
    out = bytearray(14)
    out[0] = 1
    out[1] = d['bulbs'] & 0xff
    out[2] = d['brightness'] & 0xff
    out[3] = (1 << (d['reverse_delay'] & 7)) & 0xff
    out[4] = d['hid_support'] & 0xff
    out[5] = d['debounce'] & 0xff
    out[6] = (1 << (d['steam_reverse_delay'] & 7)) & 0xff
    h = int(d['keyboard_hold']) & 0xffff
    out[7], out[8] = h >> 8, h & 0xff
    h = int(d['steam_hold']) & 0xffff
    out[9], out[10] = h >> 8, h & 0xff
    out[11] = d['sensitivity'] & 0xff
    out[12] = (int(d.get('knob_debounce', d.get('kb_debounce', 0))) + 3) & 0xff
    out[13] = d['anti_touch'] & 0xff
    return bytes(out)


# Layout-tab block (0x0d SET / 0x0e GET): [tab][A16][C32][B1] (tab 1/2),
# tab 3 (Steam) GET payload is [tab][A16] (17 bytes).

def parse_block(raw):
    """Return (tab, A, C, B) from a 0x0d payload or 0x0e reply payload."""
    if len(raw) < 17:
        raise ValueError('layout block too short: %d' % len(raw))
    tab = raw[0]
    A = bytes(raw[1:17])
    if len(raw) >= 50:
        return tab, A, bytes(raw[17:49]), raw[49]
    return tab, A, b'', None


def build_block(tab, A, C, B):
    """Build a 0x0d SET payload: tab 1/2 = [tab][A16][C32][B1] (50 bytes),
    tab 3 (Steam) = [03][A3 16] (17 bytes, no C/B)."""
    if len(A) != 16:
        raise ValueError('A must be 16 bytes')
    if tab == 3:
        return bytes([3]) + bytes(A)
    if len(C) != 32 or B is None:
        raise ValueError('C (32 bytes) and B are required for a 0x0d payload')
    return bytes([tab]) + bytes(A) + bytes(C) + bytes([B])


TAB_NAMES = {1: 'Keyboard & Mouse', 2: 'Keyboard', 3: 'Steam'}

# HID keyboard usage (page 0x07) names for the common key codes seen on the wire.
_KEY_NAMES = {
    0x04: 'A', 0x05: 'B', 0x06: 'C', 0x07: 'D', 0x08: 'E', 0x09: 'F',
    0x0a: 'G', 0x0b: 'H', 0x0c: 'I', 0x0d: 'J', 0x0e: 'K', 0x0f: 'L',
    0x10: 'M', 0x11: 'N', 0x12: 'O', 0x13: 'P', 0x14: 'Q', 0x15: 'R',
    0x16: 'S', 0x17: 'T', 0x18: 'U', 0x19: 'V', 0x1a: 'W', 0x1b: 'X',
    0x1c: 'Y', 0x1d: 'Z', 0x1e: '1', 0x1f: '2', 0x20: '3', 0x21: '4',
    0x22: '5', 0x23: '6', 0x24: '7', 0x25: '8', 0x26: '9', 0x27: '0',
    0x28: 'Enter', 0x29: 'Esc', 0x2a: 'Backspace', 0x2b: 'Tab',
    0x2c: 'Space', 0x2d: '-', 0x2e: '=', 0x2f: '[', 0x30: ']', 0x31: '\\',
    0x33: ';', 0x34: "'", 0x35: '`', 0x36: ',', 0x37: '.', 0x38: '/',
    0x39: 'CapsLock', 0x3a: 'F1', 0x3b: 'F2', 0x3c: 'F3', 0x3d: 'F4',
    0x3e: 'F5', 0x3f: 'F6', 0x40: 'F7', 0x41: 'F8', 0x42: 'F9',
    0x43: 'F10', 0x44: 'F11', 0x45: 'F12', 0x46: 'PrintScreen',
    0x47: 'ScrollLock', 0x48: 'Pause', 0x49: 'Insert', 0x4a: 'Home',
    0x4b: 'PageUp', 0x4c: 'Delete', 0x4d: 'End', 0x4e: 'PageDown',
    0x4f: 'Right', 0x50: 'Left', 0x51: 'Down', 0x52: 'Up',
    0x53: 'NumLock', 0x54: 'Keypad /', 0x55: 'Keypad *', 0x56: 'Keypad -',
    0x57: 'Keypad +', 0x58: 'Keypad Enter', 0xe0: 'L-Ctrl', 0xe1: 'L-Shift',
    0xe2: 'L-Alt', 0xe3: 'L-Gui', 0xe4: 'R-Ctrl', 0xe5: 'R-Shift',
    0xe6: 'R-Alt', 0xe7: 'R-Gui',
}


def key_name(code):
    if code == 0:
        return '-'
    return _KEY_NAMES.get(code, '0x%02x' % code)


def parse_lighting(raw):
    """Return (sub, 12 floats) from a 0x12 reply payload / 0x11 SET payload."""
    if len(raw) < 49:
        raise ValueError('lighting table too short: %d' % len(raw))
    return raw[0], list(struct.unpack('<12f', raw[1:49]))


def build_lighting(sub, floats):
    if len(floats) != 12:
        raise ValueError('need 12 floats')
    return bytes([sub]) + struct.pack('<12f', *floats)


def parse_edit(raw):
    """Decode the 0x15 GET reply -> Bulbs Effect time in ms (None if not id 0x0008)."""
    if len(raw) < 4 or raw[0] != 0x00 or raw[1] != 0x08:
        return None
    return struct.unpack('>H', raw[2:4])[0]


def build_edit(ms):
    """Build the 0x14 SET payload: Bulbs Effect (breath) time in ms, u16 BE, id 0x0008."""
    return b'\x00\x08' + struct.pack('>H', ms)


def commit_lighting(dev):
    """Re-send lighting sub 4 so the firmware re-renders the LEDs.

    The firmware dispatcher (FUN_00007c70, case 0x11) stores every received
    sub at DAT_00008490 + sub*0x30, but only triggers the LED apply
    (FUN_00009504 gradient render + FUN_0000a26c hardware write) when sub == 4.
    The reference app always sends the full sub0..4 burst, which masks this;
    a sub0..3-only edit would otherwise be stored but never rendered.
    """
    dev.set(0x11, bytes(dev.get(0x12, b'\x04')))


SWATCH_NAMES = [
    'BT-A', 'BT-B', 'BT-C', 'BT-D', 'FX_L', 'FX_R', 'Start',
    'TextBackground (All 8 lights)', 'LeftSide', 'RightSide', 'Center1',
    'Center2', 'LeftKnob', 'RightKnob', 'Left0Side', 'Left1Side',
    'Right0Side', 'Right1Side',
]

SWATCH_SUB_COUNT = [12, 12, 12, 12, 7]   # sub 4 carries only 7 usable floats


# ---------------------------------------------------------------- firmware

def load_firmware(path):
    """Return (info dict, image bytes) from .skystar or raw .bin."""
    data = open(path, 'rb').read()
    if path.lower().endswith('.skystar') or len(data) == 0x4B000:
        if len(data) != 0x4B000:
            raise ValueError('skystar must be 0x4B000 bytes')
        dec = aes.ecb_decrypt(data, KSTATIC)
        end = dec.index(b'\x00')
        info = json.loads(dec[:end].decode('utf-8'))
        L = int(info['bin_len'])
        if not 0 < L <= 0x19000:
            raise ValueError('bad bin_len %d' % L)
        return info, dec[0x19000:0x19000 + L]
    return {'Version': 'raw', 'bin_len': str(len(data))}, data


def flash_frames(img):
    """Yield (kind, plaintext frame) for the op 0x04 sequence."""
    L = len(img)
    if not 0 < L <= 0x19000:
        raise ValueError('image too large: %d' % L)
    def fr(payload):
        return build_frame(0x04, payload, rand=0)
    yield ('start', fr(b'\x01' + struct.pack('<I', L)))
    for off in range(0, L, 52):
        yield ('chunk', fr(b'\x02' + struct.pack('<I', off) + img[off:off + 52]))
    yield ('checksum', fr(b'\x03' + bytes([sum(img) & 0xff])))
    yield ('commit', fr(b'\x04'))


def flash_selftest():
    """Compare generated plaintext frames against work/decrypted_flash.txt."""
    import re
    cap = []
    for line in open('work/decrypted_flash.txt'):
        m = re.match(r'\[\s*(\d+)\] .*? d=(\d+) OK op=0x04 len=\s*(\d+) ([0-9a-f]+)', line)
        if not m:
            continue
        fr = bytes.fromhex(m.group(4)[:128])
        if m.group(2) != '6':
            continue
        cap.append(fr)
    info, img = load_firmware('SS1010_SV1_V24_RC_20250124.skystar')
    gen = [f for _, f in flash_frames(img)]
    if len(gen) != len(cap):
        print('count mismatch: gen %d cap %d' % (len(gen), len(cap)))
        return False
    ok = 0
    for i, (g, c) in enumerate(zip(gen, cap)):
        # compare len, opcode, payload (bytes 0..len), ignore rand byte 2
        gb = bytearray(g); cb = bytearray(c)
        gb[2] = 0; cb[2] = 0
        gb[63] = 0; cb[63] = 0
        if gb == cb:
            ok += 1
        else:
            print('mismatch at', i, g[:24].hex(), c[:24].hex())
            if i > 3:
                break
    print('flash selftest: %d/%d frames match captured plaintext (rand/checksum masked)' % (ok, len(gen)))
    return ok == len(gen)


# ---------------------------------------------------------------- commands

def cmd_state(args, dev):
    st = state_get(dev)
    d = {n: st[i] for n, i in STATE_FIELDS}
    print('raw   :', st.hex())
    print('brightness = %d  debounce = %d' % (d['brightness'], d['debounce']))
    print('flags : ' + ' '.join('%s=%02x' % (n, v) for n, v in d.items()))
    if args.json:
        print(json.dumps(d))


def cmd_info(args, dev):
    ver = dev.handshake()
    print('device version:', ver)
    for op, pay in [(0x06, b'\x00'), (0x0b, b'\x00'),
                    (0x0e, b'\x01'), (0x0e, b'\x02'), (0x0e, b'\x03')] + \
                   [(0x12, bytes([i])) for i in range(5)] + \
                   [(0x15, b''), (0x16, b''), (0x18, b'')]:
        try:
            r = dev.get(op, pay)
            print('  op=%02x %s -> %s' % (op, pay.hex() or '-', r.hex()))
        except Exception as e:  # noqa
            print('  op=%02x %s -> ERROR %s' % (op, pay.hex() or '-', e))


def cmd_set_state(args, dev):
    cur = bytearray(dev.get(0x06, b'\x00'))
    if len(cur) != 14:
        raise SystemExit('unexpected state len %d' % len(cur))
    if args.brightness is not None:
        cur[2] = args.brightness & 0xff
    if args.debounce is not None:
        cur[5] = args.debounce & 0xff
    for spec in args.field or []:
        i, v = spec.split('=')
        cur[int(i, 0)] = int(v, 0)
    print('state SET payload:', (b'\x01' + bytes(cur[1:])).hex())
    r = state_set(dev, cur)
    print('ack:', r.hex() or '(empty)')


def cmd_mode(args, dev):
    val = {'eacloud': 0, 'km': 1, 'keyboard': 2, 'steam': 3}[args.mode]
    print('mode SET payload:', bytes([val]).hex())
    # fire-and-forget: the device reboots before the ack is written back
    dev.set_noreply(0x0c, bytes([val]))
    print('sent (no reply expected; device will reboot/re-enumerate)')


def cmd_edit(args, dev):
    pl = build_edit(args.value)
    print('0x14 SET payload:', pl.hex())
    r = dev.set(0x14, pl)
    print('ack:', r.hex() or '(empty)')
    raw = dev.get(0x15, b'')
    print('0x15 readback:', raw.hex())
    got = parse_edit(raw)
    if got is None:
        raise SystemExit('unexpected 0x15 reply: %s' % raw.hex())
    if got != args.value:
        raise SystemExit('readback mismatch: sent %d ms, read %d ms' % (args.value, got))
    print('verified: %d ms' % got)


def cmd_restore(args, dev):
    print('0x0f SET payload: ff')
    r = dev.set(0x0f, b'\xff')
    print('ack:', r.hex() or '(empty)')


def cmd_get(args, dev):
    pl = bytes.fromhex(args.hex) if args.hex else b''
    r = dev.get(int(args.op, 0), pl)
    print(r.hex())


def cmd_set(args, dev):
    pl = bytes.fromhex(args.hex)
    print('SET op=%#04x payload: %s' % (int(args.op, 0), pl.hex()))
    r = dev.set(int(args.op, 0), pl)
    print('ack:', r.hex() or '(empty)')


def _lighting_table(raw):
    if len(raw) < 49:
        raise ValueError('short lighting table (%d bytes)' % len(raw))
    return list(struct.unpack('<12f', raw[1:49]))


def cmd_lighting(args, dev):
    for sub in range(5):
        r = dev.get(0x12, bytes([sub]))
        try:
            fl = _lighting_table(r)
        except Exception as e:  # noqa
            print('sub %d: %s  (%s)' % (sub, r.hex(), e))
            continue
        groups = ' '.join('(%.2f,%.2f,%.2f)' % tuple(fl[i:i + 3]) for i in range(0, 12, 3))
        print('sub %d: %s' % (sub, groups))


def cmd_lighting_set(args, dev):
    sub = args.sub
    cur = bytearray(dev.get(0x12, bytes([sub])))
    if len(cur) < 49:
        raise SystemExit('unexpected lighting table len %d' % len(cur))
    fl = list(struct.unpack('<12f', cur[1:49]))
    vals = []
    for g in args.hsv or []:
        h, s, v = (float(x) for x in g.split(','))
        vals += [h, s, v]
    for spec in args.float or []:
        i, v = spec.split('=')
        fl[int(i)] = float(v)
    if vals:
        # sub 4 only carries 7 usable floats; the rest of its GET payload is
        # uninitialised stack data, so those bytes are preserved as-is.
        maxf = 7 if sub == 4 else 12
        if len(vals) > maxf:
            raise SystemExit('too many floats for sub %d (max %d)' % (sub, maxf))
        fl[:len(vals)] = vals
    cur[1:49] = struct.pack('<12f', *fl)
    print('0x11 SET sub=%d payload: %s' % (sub, cur.hex()))
    r = dev.set(0x11, bytes(cur))
    print('ack:', r.hex() or '(empty)')
    if sub != 4:
        commit_lighting(dev)
        print('re-sent sub4 to trigger the firmware LED re-render')


EFFECT_NAMES = [
    ('fonts', ['Close', 'Open']),
    ('buttons', ['Solid color', 'Animation effects']),
    ('side', ['Solid color', 'Solid color breathing effect', 'Gradient color',
              'Gradient color breathing effect']),
    ('center', ['Solid color', 'Breathing effect']),
]

LIGHTING_MODE_DEFAULT = bytes([0, 1, 2, 0])


def cmd_lighting_mode(args, dev):
    cur = dev.get(0x16, b'')
    if len(cur) != 4:
        raise SystemExit('unexpected 0x16 reply len %d' % len(cur))
    if not args.set:
        desc = ', '.join('%s=%s' % (name, names[cur[i]]) if cur[i] < len(names)
                         else '%s=?%d' % (name, cur[i])
                         for i, (name, names) in enumerate(EFFECT_NAMES))
        print('0x16 lighting-effect modes: %s  (%s)' % (cur.hex(), desc))
        return
    new = bytes(int(x, 0) for x in args.set.split(','))
    if len(new) != 4:
        raise SystemExit('--set needs 4 comma-separated bytes: fonts,buttons,side,center')
    for i, (name, names) in enumerate(EFFECT_NAMES):
        if new[i] >= len(names):
            raise SystemExit('%s index %d out of range 0..%d' % (name, new[i], len(names) - 1))
    if new == cur:
        print('0x16 unchanged:', cur.hex())
        return
    print('0x17 SET payload: %s' % new.hex())
    r = dev.set(0x17, new)
    print('ack:', r.hex() or '(empty)')
    rb = dev.get(0x16, b'')
    print('readback 0x16:', rb.hex(), 'OK' if rb == new else 'MISMATCH')


def cmd_knob(args, dev):
    cur = dev.get(0x0e, b'\x01')
    print('0x0e 01 (%d bytes): %s' % (len(cur), cur.hex()))
    if args.offset is not None:
        print('byte[%d] = %#04x' % (args.offset, cur[args.offset]))


def cmd_knob_set(args, dev):
    tab = args.tab
    cur = bytearray(dev.get(0x0e, bytes([tab])))
    want = 17 if tab == 3 else 50
    if len(cur) != want:
        raise SystemExit('unexpected 0x0e %02d len %d' % (tab, len(cur)))
    for spec in args.byte or []:
        i, v = spec.split('=')
        i = int(i, 0)
        if i == 0:
            raise SystemExit('byte 0 is the tab selector; edit fields start at 1 (A[0])')
        cur[i] = int(v, 0)
    t, A, C, B = parse_block(bytes(cur))
    if t != tab:
        raise SystemExit('tab byte changed %d -> %d; refusing' % (tab, t))
    payload = build_block(t, A, C, B)
    print('0x0d SET payload: %s' % payload.hex())
    r = dev.set(0x0d, payload)
    print('ack:', r.hex() or '(empty)')
    back = dev.get(0x0e, bytes([tab]))
    bad = []
    for spec in args.byte or []:
        i, v = spec.split('=')
        if len(back) != want or back[int(i, 0)] != int(v, 0):
            bad.append(spec)
    print('readback:', 'OK' if not bad else 'MISMATCH %s' % ', '.join(bad))
    if bad:
        raise SystemExit(1)


def _leds_parse_rgb(spec, opt):
    if spec is None:
        return (0, 0, 0)
    parts = spec.split(',')
    if len(parts) != 3:
        raise SystemExit('%s needs R,G,B (3 values 0..255)' % opt)
    try:
        vals = tuple(int(x, 0) for x in parts)
    except ValueError:
        raise SystemExit('%s needs integer R,G,B values' % opt)
    for v in vals:
        if not 0 <= v <= 255:
            raise SystemExit('%s value out of range 0..255: %r' % (opt, v))
    return vals


def _leds_parse_buttons(spec):
    if spec is None:
        return (255,) * 7
    parts = spec.split(',')
    if len(parts) != 7:
        raise SystemExit('--buttons needs 7 comma-separated values (BT-A,B,C,D,FX-L,FX-R,Start)')
    try:
        vals = tuple(int(x, 0) for x in parts)
    except ValueError:
        raise SystemExit('--buttons needs integer values 0..255')
    for v in vals:
        if not 0 <= v <= 255:
            raise SystemExit('--buttons value out of range 0..255: %r' % (v,))
    return vals


def _leds_check_duration(secs, rate):
    if not (0 < secs <= 3600):
        raise SystemExit('--seconds must be > 0 and <= 3600')
    if not (0.1 <= rate <= 100):
        raise SystemExit('--rate must be between 0.1 and 100 Hz')


def _leds_require_ea_cloud(dev):
    mode = dev.get(0x0b, b'')
    if mode != b'\x00':
        raise SystemExit(
            'f2pe leds requires eAcloud mode (0x0b=%s); switch with '
            "'f2pe mode eacloud' first" % (mode.hex() or '?'))


def _leds_set_hid(dev, val):
    raw = state_get(dev)
    if len(raw) != 14:
        raise RuntimeError('unexpected state len %d' % len(raw))
    st = parse_state(raw)
    if st['hid_support'] == val:
        return
    st['hid_support'] = val
    state_set(dev, build_state(st))
    back = state_get(dev)
    if len(back) != 14 or back[4] != val:
        raise RuntimeError('HID Support readback mismatch: %s' % back.hex())


def _leds_run(dev, args, make_report, reactive=False):
    if args.dry_run:
        pay = b'\x00' * 11 if reactive else None
        rep = make_report(0.0, pay)
        print('LED report:', rep.hex())
        print('  decode:', leds.parse_led_report(rep))
        return
    if dev is None:
        raise SystemExit('device required')
    _leds_require_ea_cloud(dev)
    secs = float(args.seconds)
    rate = float(args.rate)
    _leds_check_duration(secs, rate)
    transport = leds.LedTransport()
    transport.open()
    prev_hid = None
    try:
        raw = state_get(dev)
        if len(raw) != 14:
            raise SystemExit('unexpected state len %d' % len(raw))
        prev_hid = raw[4]
        if prev_hid != 1:
            _leds_set_hid(dev, 1)
            print('HID Support: enabled temporarily')
        else:
            print('HID Support: already on')
        t0 = time.monotonic()
        sent = 0
        seq = 0
        while True:
            now = time.monotonic()
            t = now - t0
            if t >= secs:
                break
            poll = None
            if reactive:
                try:
                    op, _, pay = parse_frame(dev.poll(seq & 0xff))
                    if op == 0x10 and len(pay) >= 11:
                        poll = pay
                except Exception as e:  # noqa
                    print('poll error:', e)
                seq += 1
            transport.send(make_report(t, poll))
            sent += 1
            target = t0 + sent / rate
            dt = target - time.monotonic()
            if dt > 0:
                time.sleep(dt)
        print('sent %d LED report(s) at %.1f Hz (%.2f s)' %
              (sent, rate, time.monotonic() - t0))
    finally:
        if prev_hid is not None and prev_hid != 1:
            try:
                _leds_set_hid(dev, prev_hid)
                print('HID Support: restored to %d' % prev_hid)
            except Exception as e:  # noqa
                print('warning: failed to restore HID Support: %s' % e)
        transport.close()


def cmd_leds_raw(args, dev):
    report = leds.build_led_report(
        buttons=_leds_parse_buttons(args.buttons),
        side_a=_leds_parse_rgb(args.side_a, '--side-a'),
        side_b=_leds_parse_rgb(args.side_b, '--side-b'),
        center1=_leds_parse_rgb(args.center1, '--center1'),
        center2=_leds_parse_rgb(args.center2, '--center2'),
        fallback=_leds_parse_rgb(args.fallback, '--fallback'))
    if args.dry_run:
        print('LED report:', report.hex())
        print('  decode:', leds.parse_led_report(report))
        return
    _leds_run(dev, args, lambda t, _p: report)


def cmd_leds_play(args, dev):
    speed = float(getattr(args, 'speed', 1.0))
    if not (0.05 <= speed <= 20):
        raise SystemExit('--speed must be between 0.05 and 20')

    def make_report(t, poll):
        return leds.pattern_report(args.pattern, t * speed, poll)
    _leds_run(dev, args, make_report, reactive=(args.pattern == 'reactive'))


def cmd_flash(args, dev):
    info, img = load_firmware(args.file)
    frames = list(flash_frames(img))
    print('version %s  len %d  frames %d' % (info.get('Version'), len(img), len(frames)))
    if args.dry_run:
        for i, (k, f) in enumerate(frames[:3] + frames[-3:]):
            print('  %-8s %s' % (k, f[:22].hex()))
        print('  ... %d frames total, checksum %02x' % (len(frames), sum(img) & 0xff))
        return
    if not args.flash:
        raise SystemExit('refusing to flash without --flash (use --dry-run to preview)')
    ver = dev.handshake()
    print('device version:', ver)
    if args.allow_downgrade is False and ver == info.get('Version') and not args.force:
        raise SystemExit('device already runs this version; use --force to reflash')
    ack_bad = 0
    for i, (k, f) in enumerate(frames):
        r = dev.set(0x04, f[3:f[0] + 1])
        try:
            parse_frame  # noqa
        except Exception:
            pass
        if i % 200 == 0:
            print('  %d/%d %s' % (i, len(frames), k))
    print('flash sent; waiting for device reboot...')


def main():
    ap = argparse.ArgumentParser(description='F2PE native control tool')
    ap.add_argument('--path', help='vendor hidraw path (auto-detected)')
    ap.add_argument('--dry-run', action='store_true', help='never touch the device')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('selftest'); p.set_defaults(fn=cmd_selftest)
    p = sub.add_parser('info'); p.set_defaults(fn=cmd_info)
    p = sub.add_parser('state'); p.add_argument('--json', action='store_true'); p.set_defaults(fn=cmd_state)
    p = sub.add_parser('set-state'); p.add_argument('--brightness', type=int)
    p.add_argument('--debounce', type=int); p.add_argument('--field', action='append')
    p.set_defaults(fn=cmd_set_state)
    p = sub.add_parser('mode'); p.add_argument('mode', choices=['eacloud', 'km', 'keyboard', 'steam'])
    p.set_defaults(fn=cmd_mode)
    p = sub.add_parser('edit'); p.add_argument('value', type=int); p.set_defaults(fn=cmd_edit)
    p = sub.add_parser('restore'); p.set_defaults(fn=cmd_restore)
    p = sub.add_parser('get'); p.add_argument('op'); p.add_argument('hex', nargs='?'); p.set_defaults(fn=cmd_get)
    p = sub.add_parser('set'); p.add_argument('op'); p.add_argument('hex'); p.set_defaults(fn=cmd_set)
    p = sub.add_parser('lighting'); p.set_defaults(fn=cmd_lighting)
    p = sub.add_parser('lighting-set'); p.add_argument('sub', type=int)
    p.add_argument('--hsv', action='append'); p.add_argument('--float', action='append')
    p.set_defaults(fn=cmd_lighting_set)
    p = sub.add_parser('lighting-mode'); p.add_argument('--set', metavar='b0,b1,b2,b3',
        help='fonts(0 Close,1 Open),buttons(0 Solid,1 Animation),side(0-3),center(0-1)')
    p.set_defaults(fn=cmd_lighting_mode)
    p = sub.add_parser('knob'); p.add_argument('--offset', type=int); p.set_defaults(fn=cmd_knob)
    p = sub.add_parser('knob-set'); p.add_argument('--byte', action='append')
    p.add_argument('--tab', type=int, choices=[1, 2, 3], default=1,
                   help='layout tab: 1 K&M, 2 Keyboard, 3 Steam (17-byte block)')
    p.set_defaults(fn=cmd_knob_set)
    p = sub.add_parser('leds', help='HID Support LED control (eAcloud mode only)')
    lsub = p.add_subparsers(dest='leds_cmd', required=True)
    lr = lsub.add_parser('raw', help='send a raw 22-byte LED report')
    lr.add_argument('--buttons', metavar='B0,B1,B2,B3,B4,B5,B6',
                    help='button brightness 0..255 (default 255 each)')
    lr.add_argument('--side-a', metavar='R,G,B')
    lr.add_argument('--side-b', metavar='R,G,B')
    lr.add_argument('--center1', metavar='R,G,B')
    lr.add_argument('--center2', metavar='R,G,B')
    lr.add_argument('--fallback', metavar='R,G,B')
    lr.add_argument('--seconds', type=float, default=1.0)
    lr.add_argument('--rate', type=float, default=10.0)
    lr.add_argument('--dry-run', action='store_true', dest='dry_run_leds')
    lr.set_defaults(fn=cmd_leds_raw)
    lp = lsub.add_parser('play', help='play a built-in LED pattern')
    lp.add_argument('pattern', choices=list(leds.PATTERNS))
    lp.add_argument('--seconds', type=float, default=8.0)
    lp.add_argument('--rate', type=float, default=10.0)
    lp.add_argument('--speed', type=float, default=1.0,
                    help='animation speed multiplier (e.g. 0.25 = 4x slower)')
    lp.add_argument('--dry-run', action='store_true', dest='dry_run_leds')
    lp.set_defaults(fn=cmd_leds_play)
    p = sub.add_parser('flash'); p.add_argument('file'); p.add_argument('--flash', action='store_true')
    p.add_argument('--force', action='store_true'); p.add_argument('--dry-run', action='store_true', dest='dry_run_flash')
    p.set_defaults(fn=cmd_flash, allow_downgrade=False)
    args = ap.parse_args()
    args.dry_run = (args.dry_run or getattr(args, 'dry_run_flash', False)
                    or getattr(args, 'dry_run_leds', False))

    if args.cmd == 'selftest':
        sys.exit(0 if flash_selftest() else 1)
    if args.cmd == 'flash' and args.dry_run:
        cmd_flash(args, None)
        return
    if args.cmd == 'leds' and args.dry_run:
        args.fn(args, None)
        return
    if args.dry_run:
        raise SystemExit('dry-run for this command requires a device to read current state')
    path = args.path or find_vendor_hidraw()
    if not path:
        raise SystemExit('F2PE vendor hidraw node not found (is the controller plugged in?)')
    print('using', path)
    dev = Device(path)
    try:
        args.fn(args, dev)
    finally:
        dev.close()


def cmd_selftest(args=None):
    sys.exit(0 if flash_selftest() else 1)


if __name__ == '__main__':
    main()
