#!/usr/bin/env python3
"""Stream a pcapng/USBPcap file and extract selected USB packets.

USBPcap pseudo-header (v2, 28 bytes):
  u16 headerLen; u64 irpId; u32 status; u16 function; u8 info;
  u16 bus; u16 device; u8 endpoint; u8 transfer; u32 dataLen
  info bit0: 0 = host->device (FDO), 1 = device->host (PDO)
  transfer: 0 iso, 1 interrupt, 2 control, 3 bulk
"""
import argparse
import json
import mmap
import struct
import sys
import time

EPB = 6
IDB = 1
SHB = 0x0A0D0D0A


def iter_epbs(mm):
    n = len(mm)
    off = 0
    while off + 12 <= n:
        bt, bl = struct.unpack_from('<II', mm, off)
        if bl < 12 or off + bl > n:
            # resync on corrupt block
            off += 4
            continue
        if bt == EPB:
            iface, tshi, tslo, cap, orig = struct.unpack_from('<IIIII', mm, off + 8)
            data = mm[off + 28: off + 28 + cap]
            yield (tshi << 32) | tslo, iface, data
        off += bl


def parse_usb(data):
    if len(data) < 27:
        return None
    hl = struct.unpack_from('<H', data, 0)[0]
    if hl < 27 or hl > len(data):
        return None
    irp = struct.unpack_from('<Q', data, 2)[0]
    status = struct.unpack_from('<I', data, 10)[0]
    func = struct.unpack_from('<H', data, 14)[0]
    info = data[16]
    bus, dev = struct.unpack_from('<HH', data, 17)
    ep = data[21]
    xfer = data[22]
    dlen = struct.unpack_from('<I', data, 23)[0]
    payload = bytes(data[hl:hl + dlen]) if dlen else b''
    return dict(irp=irp, status=status, func=func, info=info, bus=bus,
                dev=dev, ep=ep, xfer=xfer, dlen=dlen, payload=payload)


def fmt_ts(ts_us):
    # epoch microseconds -> "HH:MM:SS.mmm"
    sec = ts_us // 1_000_000
    ms = (ts_us % 1_000_000) // 1000
    t = time.localtime(sec)
    return time.strftime('%H:%M:%S', t) + f'.{ms:03d}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pcapng')
    ap.add_argument('--mode', choices=['summary', 'writes', 'all02', 'handshake'], default='summary')
    ap.add_argument('--out', default='-')
    ap.add_argument('--ep', type=lambda s: int(s, 0), default=0x02)
    ap.add_argument('--from-t', type=float, default=None, help='relative seconds from capture start')
    ap.add_argument('--to-t', type=float, default=None)
    ap.add_argument('--dev', type=int, default=None)
    ap.add_argument('--no-poll', action='store_true')
    ap.add_argument('--max', type=int, default=0)
    args = ap.parse_args()

    out = sys.stdout if args.out == '-' else open(args.out, 'w')
    with open(args.pcapng, 'rb') as f:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        t0 = None
        counts = {}
        n = 0
        first = {}
        for ts, iface, data in iter_epbs(mm):
            u = parse_usb(data)
            if u is None:
                continue
            if t0 is None:
                t0 = ts
            rel = (ts - t0) / 1e6
            key = (u['dev'], u['ep'], 'IN' if u['info'] & 1 else 'OUT', u['xfer'], u['dlen'])
            counts[key] = counts.get(key, 0) + 1
            if args.mode == 'summary':
                if key not in first:
                    first[key] = (rel, u['payload'][:32].hex())
                continue
            if u['ep'] != args.ep:
                continue
            if args.dev is not None and u['dev'] != args.dev:
                continue
            if args.from_t is not None and rel < args.from_t:
                continue
            if args.to_t is not None and rel > args.to_t:
                continue
            if args.no_poll and u['payload'][:2] == b'\x0e\x10':
                continue
            if args.mode == 'writes':
                if u['info'] & 1:  # device->host
                    continue
            rec = dict(t=round(rel, 6), wall=fmt_ts(ts), dev=u['dev'], ep=u['ep'],
                       dir='IN' if u['info'] & 1 else 'OUT', xfer=u['xfer'],
                       n=u['dlen'], hex=u['payload'].hex())
            out.write(json.dumps(rec) + '\n')
            n += 1
            if args.max and n >= args.max:
                break
        if args.mode == 'summary':
            for k in sorted(counts):
                print(k, counts[k], 'first:', first.get(k))
        mm.close()
    if out is not sys.stdout:
        out.close()
        print(f'wrote {n} records to {args.out}', file=sys.stderr)


if __name__ == '__main__':
    main()
