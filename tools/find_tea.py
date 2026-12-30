#!/usr/bin/env python3
"""Locate crypto constants in the exe and disassemble around them."""
import pefile, capstone, struct, sys

EXE = 'F2PE-Options-V2.2.exe'
pe = pefile.PE(EXE, fast_load=True)
base = pe.OPTIONAL_HEADER.ImageBase
print('image base', hex(base))
secs = [(s.Name.rstrip(b'\0').decode(), s.VirtualAddress, s.Misc_VirtualSize, s.PointerToRawData, s.SizeOfRawData) for s in pe.sections]
for s in secs:
    print(s)

data = open(EXE, 'rb').read()

def off_to_va(off):
    for name, va, vsz, raw, rsz in secs:
        if raw <= off < raw + rsz:
            return base + va + (off - raw)
    return None

def va_to_off(va):
    rva = va - base
    for name, va, vsz, raw, rsz in secs:
        if va <= rva < va + rsz:
            return raw + (rva - va)
    return None

def find_all(pat):
    out = []
    i = 0
    while True:
        i = data.find(pat, i)
        if i < 0:
            break
        out.append(i)
        i += 1
    return out

for name, pat in [('TEA delta', struct.pack('<I', 0x9E3779B9)),
                  ('CRC32 poly', struct.pack('<I', 0xEDB88320)),
                  ('get key data', b'get key data')]:
    hits = find_all(pat)
    print(f'\n{name}: {len(hits)} hits')
    for h in hits[:20]:
        va = off_to_va(h)
        print(f'  file {h:#x} va {va and hex(va)}')
