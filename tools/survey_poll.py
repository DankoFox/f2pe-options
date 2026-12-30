#!/usr/bin/env python3
"""Survey poll framing + handshake framing from config.pcapng."""
import sys, mmap, json
sys.path.insert(0, 'tools')
from usbpcap_extract import iter_epbs, parse_usb

def crc8(data, poly=0x07, init=0x00):
    c = init
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ poly) & 0xff if c & 0x80 else (c << 1) & 0xff
    return c

polls = []
resp = {}
with open('captures/config.pcapng', 'rb') as f:
    mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    t0 = None
    for ts, iface, data in iter_epbs(mm):
        u = parse_usb(data)
        if u is None:
            continue
        if t0 is None:
            t0 = ts
        rel = (ts - t0) / 1e6
        if u['dev'] != 2 or u['dlen'] == 0:
            continue
        if u['ep'] == 0x02 and u['payload'][:2] == b'\x0e\x10':
            polls.append((rel, u['payload']))
        elif u['ep'] == 0x81:
            resp[u['payload'][:2]] = resp.get(u['payload'][:2], 0) + 1
        if len(polls) >= 20 and rel > 10:
            pass
    mm.close()

print('polls captured:', len(polls))
for rel, p in polls[:5]:
    seq = p[2]
    s = sum(p[:-1]) & 0xff
    print(f'{rel:.6f} seq={seq:02x} last={p[-1]:02x} sum={s:02x} xor={__import__("functools").reduce(lambda a,b:a^b,p[:-1],0):02x} crc8={crc8(p[:-1]):02x}')
    print('   ', p.hex())

# sequence increment behavior
seqs = [p[2] for _, p in polls[:40]]
print('seqs:', [hex(x) for x in seqs[:20]])
print('resp prefix histogram (first 2 bytes -> count):', resp)
