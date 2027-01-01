#!/usr/bin/env python3
"""Live probe for the F2PE vendor control channel over Windows hidapi.

Complements the Linux-only f2pe CLI: talks to the vendor collection (usage
page 0xFF00 / usage 0x01, interface 2) through `hidapi` while reusing the
framing/crypto helpers from `f2pe.core`. Mode-independent (1CCF:1014 eAcloud
or 0E8F:1223 keyboard modes); the device must not be held by another process.

Windows caveat: on the hidapi binding `read(n, 0)` blocks forever, so this
script switches the handle to non-blocking mode and polls in 2 ms steps.
The wire convention is the same as Linux: `00` report-ID byte + 64-byte frame.

Usage (with a Python that has `hidapi`):
    python tools/probe_win.py read                        # read-only: handshake + GET burst
    python tools/probe_win.py get <op> [hex]              # read-only raw GET
    python tools/probe_win.py rmw0d --byte 8=1 [--restore]  # GET 0x0e 01 -> modify -> SET 0x0d
"""
import argparse
import os
import sys
import time

import hid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from f2pe import core  # noqa: E402
from f2pe import aes  # noqa: E402


def find_vendor():
    # NOTE: other devices also expose usage page 0xFF00 / usage 1 (e.g. the
    # Logitech USB receiver 046D:C548), so filter on the F2PE vendor IDs too.
    for d in hid.enumerate():
        if (d.get('usage_page') == 0xFF00 and d.get('usage') == 0x01
                and d.get('vendor_id') in (0x1CCF, 0x0E8F)):
            return d
    return None


class WinDevice:
    def __init__(self):
        info = find_vendor()
        if not info:
            raise SystemExit('F2PE vendor collection (usage page 0xFF00) not found')
        if info.get('vendor_id') not in (0x1CCF, 0x0E8F):
            raise SystemExit('unexpected vendor %04X:%04X' % (info['vendor_id'], info['product_id']))
        self.info = info
        self.d = hid.device()
        self.d.open_path(info['path'])
        # NOTE: on this Windows binding read(n, 0) blocks forever; non-blocking mode
        # + a small poll loop is the only reliable way to drain/wait for replies.
        self.d.set_nonblocking(1)
        self.key = None

    def close(self):
        self.d.close()

    def drain(self):
        for _ in range(256):
            if not self.d.read(64):
                return

    def _wr(self, frame):
        self.drain()
        n = self.d.write(b'\x00' + bytes(frame))   # report-ID placeholder + 64-byte frame
        if n != 65:
            raise IOError('short hid write: %d' % n)

    def _rd(self, timeout=1.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            raw = self.d.read(64)
            if raw:
                raw = bytes(raw)
                if len(raw) == 65:
                    raw = raw[1:]
                return raw[:64]
            time.sleep(0.002)
        raise TimeoutError('no reply from device')

    def handshake(self):
        pkt1, R = core.build_handshake1()
        self.key = aes.block_encrypt(R, core.KSTATIC)
        self._wr(pkt1)
        pt = aes.ecb_decrypt(self._rd(), self.key)
        op, _, _ = core.parse_frame(pt)
        if op != 0x01:
            raise ValueError('unexpected pkt1 reply op %#x' % op)
        op2, _, pay = self._cmd(0x02, b'')
        if op2 != 0x02:
            raise ValueError('unexpected pkt2 reply op %#x' % op2)
        return pay.decode('ascii', 'replace')

    def _cmd(self, op, payload=b'', rand=None):
        if self.key is None:
            self.handshake()
        f = core.build_frame(op, payload, rand)
        self._wr(aes.ecb_encrypt(f, self.key))
        return core.parse_frame(aes.ecb_decrypt(self._rd(), self.key))

    def get(self, op, payload=b''):
        rop, _, pay = self._cmd(op, payload)
        if rop != op:
            raise ValueError('reply op %#x != request %#x' % (rop, op))
        return pay

    def set(self, op, payload):
        rop, _, pay = self._cmd(op, payload)
        if rop != op:
            raise ValueError('reply op %#x != request %#x' % (rop, op))
        return pay


def cmd_read(dev):
    ver = dev.handshake()
    print('VERSION:', ver)
    r0e01 = None
    for op, pl in [(0x06, b'\x00'), (0x0b, b'\x00'), (0x0e, b'\x01'), (0x0e, b'\x02'),
                   (0x0e, b'\x03'), (0x16, b'')] + [(0x12, bytes([i])) for i in range(5)] + \
                  [(0x15, b''), (0x18, b'')]:
        r = dev.get(op, pl)
        print('op=%02x %s -> len=%d %s' % (op, pl.hex() or '-', len(r), r.hex()))
        if op == 0x0e and pl == b'\x01':
            r0e01 = r
    if r0e01:
        print('0x0e 01 split: tab=%d A=%s C=%s B=%s' % (
            r0e01[0], r0e01[1:17].hex(), r0e01[17:49].hex(), r0e01[49:].hex()))


def get_0e01(dev):
    r = dev.get(0x0e, b'\x01')
    if len(r) != 50:
        raise SystemExit('unexpected 0x0e 01 reply len %d' % len(r))
    print('0x0e 01: tab=%d A=%s C=%s B=%s' % (r[0], r[1:17].hex(), r[17:49].hex(), r[49:].hex()))
    return r


def cmd_get(dev, args):
    pl = bytes.fromhex(args.hex) if args.hex else b''
    r = dev.get(int(args.op, 0), pl)
    print('%s' % r.hex())


def cmd_rmw0d(dev, args):
    print('device: %04X:%04X product=%r' % (
        dev.info['vendor_id'], dev.info['product_id'], dev.info.get('product_string')))
    print('version:', dev.handshake())
    orig = get_0e01(dev)
    cur = bytearray(orig)
    for spec in args.byte or []:
        i, v = spec.split('=')
        cur[int(i, 0)] = int(v, 0)
    print('0x0d SET payload (modified): %s' % cur.hex())
    ack = dev.set(0x0d, bytes(cur))
    print('ack: %s' % (ack.hex() or '(empty)'))
    time.sleep(0.15)
    back = get_0e01(dev)
    print('diff vs original (idx: orig -> back):')
    for i in range(50):
        if back[i] != orig[i]:
            print('  [%d] %02x -> %02x' % (i, orig[i], back[i]))
    if args.restore:
        res = bytearray(back)
        for spec in args.byte or []:
            i = int(spec.split('=')[0], 0)
            res[i] = orig[i]
        print('restore payload: %s' % res.hex())
        ack2 = dev.set(0x0d, bytes(res))
        print('restore ack: %s' % (ack2.hex() or '(empty)'))
        time.sleep(0.15)
        final = get_0e01(dev)
        print('A section restored: %s' % (final[1:17] == orig[1:17]))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('read')
    p = sub.add_parser('get'); p.add_argument('op'); p.add_argument('hex', nargs='?')
    p = sub.add_parser('rmw0d')
    p.add_argument('--byte', action='append', help='idx=val (0-based index into the 50-byte payload)')
    p.add_argument('--restore', action='store_true')
    args = ap.parse_args()

    dev = WinDevice()
    try:
        if args.cmd == 'read':
            cmd_read(dev)
        elif args.cmd == 'get':
            cmd_get(dev, args)
        elif args.cmd == 'rmw0d':
            cmd_rmw0d(dev, args)
    finally:
        dev.close()


if __name__ == '__main__':
    main()
