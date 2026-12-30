#!/usr/bin/env python3
"""Decrypt EP 0x81 command replies and pair them with the EP 0x02 requests.

Reply frame layout is the same as requests:
    [len][opcode][rand_echo][payload: len-2 bytes][..][checksum@63]
(rand_echo repeats frame[2] of the request; checksum = sum(frame[1:len+1]) & 0xff)

Polls (op 0x10) are plaintext and are skipped.

Usage: decrypt_replies.py <pcapng> [<out.txt>]
"""
import mmap
import sys

sys.path.insert(0, 'tools')
import aes
from usbpcap_extract import iter_epbs, parse_usb

KSTATIC = bytes.fromhex('07080c4336575936200c090000000000')


def frame_ok(pt):
    n = pt[0]
    return 2 <= n <= 62 and pt[63] == (sum(pt[1:n + 1]) & 0xff)


def main():
    path = sys.argv[1]
    out = sys.stdout if len(sys.argv) < 3 else open(sys.argv[2], 'w')
    keys = {}       # dev -> session key
    pending = {}    # dev -> list of (t, op, rand, hex) requests awaiting reply
    t0 = None
    with open(path, 'rb') as f:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        for ts, iface, data in iter_epbs(mm):
            u = parse_usb(data)
            if u is None or u['dlen'] != 64:
                continue
            if t0 is None:
                t0 = ts
            rel = (ts - t0) / 1e6
            b = u['payload']
            dev = u['dev']
            if u['ep'] == 0x02 and not (u['info'] & 1):
                if b[:2] == b'\x0e\x10':      # poll
                    continue
                if b[0] == 0x12 and b[1] == 0x01:
                    R = b[3:19]
                    keys[dev] = aes.block_encrypt(R, KSTATIC)
                    pending.setdefault(dev, []).append((rel, 0x01, b[2], b.hex(), True))
                    continue
                key = keys.get(dev)
                if key is None:
                    continue
                pt = aes.ecb_decrypt(b, key)
                if frame_ok(pt):
                    n = pt[0]
                    pending.setdefault(dev, []).append((rel, pt[1], pt[2], pt[3:n + 1].hex(), False))
            elif u['ep'] == 0x81 and (u['info'] & 1):
                if b[:2] == b'\x0d\x10':      # poll reply
                    continue
                key = keys.get(dev)
                if key is None:
                    continue
                pt = aes.ecb_decrypt(b, key)
                ok = frame_ok(pt)
                n = pt[0]
                pay = pt[3:n + 1].hex() if ok else ''
                q = pending.get(dev) or []
                req = q.pop(0) if q else None
                if req:
                    out.write(f"t={req[0]:9.3f} dev={dev} REQ op={req[1]:#04x} rand={req[2]:#04x}"
                              f" payload={req[3]}\n")
                out.write(f"t={rel:9.3f} dev={dev} RSP {'OK ' if ok else 'BAD'} op={pt[1]:#04x}"
                          f" len={n:2d} payload={pay}\n")
        mm.close()
    if out is not sys.stdout:
        out.close()


if __name__ == '__main__':
    main()
