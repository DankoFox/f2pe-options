#!/usr/bin/env python3
"""Decrypt the flash session writes (flash.pcapng) and inspect the firmware
transfer plaintext."""
import json
import sys

sys.path.insert(0, 'tools')
import aes

KSTATIC = bytes.fromhex('07080c4336575936200c090000000000')
# session key for dev addr 6 (from handshake at config-2 t=4393.06)
KEY6 = bytes.fromhex('27989ca358637b9e58b3cb800a356d57')

ws = [json.loads(l) for l in open('work/writes_flash.jsonl')]
key = KEY6
ok = bad = 0
out = []
for i, w in enumerate(ws):
    b = bytes.fromhex(w['hex'])
    if b[:2] == b'\x12\x01':
        R = b[3:19]
        key = aes.block_encrypt(R, KSTATIC)
        print(f'[{i}] t={w["t"]} dev={w["dev"]} HANDSHAKE R={R.hex()} key={key.hex()}')
        continue
    pt = aes.ecb_decrypt(b, key)
    good = pt[63] == (sum(pt[1:pt[0] + 1]) & 0xff) if pt[0] <= 63 else False
    ok += good
    bad += not good
    out.append((i, w['t'], w['dev'], good, pt))
print('ok', ok, 'bad', bad, 'total', len(ws))
for i, t, dev, good, pt in out[:12]:
    print(f'[{i}] t={t:.3f} d={dev} {"OK" if good else "BAD"} op={pt[1]:#04x} len={pt[0]:2d} {pt[:40].hex()}')
print('...')
for i, t, dev, good, pt in out[-8:]:
    print(f'[{i}] t={t:.3f} d={dev} {"OK" if good else "BAD"} op={pt[1]:#04x} len={pt[0]:2d} {pt[:40].hex()}')
# opcode histogram
from collections import Counter
print('opcodes:', Counter(pt[1] for _, _, _, g, pt in out if g).most_common())
# dump all
with open('work/decrypted_flash.txt', 'w') as f:
    for i, t, dev, good, pt in out:
        f.write(f'[{i:4d}] t={t:9.3f} d={dev} {"OK" if good else "BAD"} op={pt[1]:#04x} len={pt[0]:2d} {pt.hex()}\n')
