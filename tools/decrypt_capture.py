#!/usr/bin/env python3
"""Decrypt the captured F2PE config writes using the recovered session protocol.

Protocol (see docs/protocol.md):
  * Plaintext handshake packet 1: [0x12][0x01][rand][R:16 bytes][zeros][checksum@63]
    where R = 16 random session-key seed bytes.
  * Session key C = AES-128-ECB-encrypt(R, Kstatic), Kstatic = 07080c4336575936200c090000000000.
  * Every other non-poll 64-byte write is AES-128-ECB(C) over a plaintext frame
    [len][opcode][payload...][checksum@63]; checksum = sum(pt[1:len+1]) & 0xff.
"""
import json
import sys

sys.path.insert(0, 'tools')
import aes

KSTATIC = bytes.fromhex('07080c4336575936200c090000000000')


def frame_ok(pt):
    if pt[63] != (sum(pt[1:pt[0] + 1]) & 0xff):
        return False
    return True


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else 'work/writes_config.jsonl'
    ws = [json.loads(l) for l in open(path)]
    key = None
    dev = None
    ok = bad = skipped = 0
    for i, w in enumerate(ws):
        b = bytes.fromhex(w['hex'])
        if w['dev'] != dev:
            dev = w['dev']
            key = None
            print(f'=== device addr {dev} at t={w["t"]:.3f}')
        if b[0] == 0x12 and b[1] == 0x01:
            R = b[3:19]
            key = aes.block_encrypt(R, KSTATIC)
            print(f'[{i:4d}] t={w["t"]:9.3f} HANDSHAKE1 R={R.hex()} key={key.hex()}')
            ok += 1
            continue
        if key is None:
            skipped += 1
            print(f'[{i:4d}] t={w["t"]:9.3f} NO KEY {b.hex()[:32]}')
            continue
        pt = aes.ecb_decrypt(b, key)
        good = frame_ok(pt)
        if good:
            ok += 1
        else:
            bad += 1
        n = pt[0]
        frames = ' '.join(pt[j:j + 8].hex() for j in range(0, 64, 8))
        tag = 'OK ' if good else 'BAD'
        print(f'[{i:4d}] t={w["t"]:9.3f} {tag} op={pt[1]:#04x} len={n:2d} {pt.hex()}')
    print(f'total={len(ws)} ok={ok} bad={bad} skipped={skipped}')


if __name__ == '__main__':
    main()
