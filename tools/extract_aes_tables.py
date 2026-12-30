#!/usr/bin/env python3
"""Extract AES tables from the exe .data section and sanity check them."""
import pefile

pe = pefile.PE('F2PE-Options-V2.2.exe', fast_load=True)
base = pe.OPTIONAL_HEADER.ImageBase
data = open('F2PE-Options-V2.2.exe', 'rb').read()
secs = [(s.Name.rstrip(b'\0').decode(), s.VirtualAddress, s.SizeOfRawData, s.PointerToRawData) for s in pe.sections]

def va_to_off(va):
    rva = va - base
    for name, vaddr, rsz, raw in secs:
        if vaddr <= rva < vaddr + rsz:
            return raw + (rva - vaddr)
    raise ValueError(hex(va))

def get(va, n):
    o = va_to_off(va)
    return data[o:o+n]

AES_SBOX = bytes.fromhex(
    '637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0'
    'b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275'
    '09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf'
    'd0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2'
    'cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb'
    'e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08'
    'ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e'
    'e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16')
print('S-box candidates:')
sbox = get(0x14006a700, 256)
print('  0x14006a700 == AES sbox:', sbox == AES_SBOX)
inv_sbox = get(0x14006a800, 256)
print('  0x14006a800 == AES inv sbox:', inv_sbox == bytes([AES_SBOX.index(i) for i in range(256)]))

print('\n0x14006a8e0..0x14006aa00:')
d = get(0x14006a8e0, 0x120)
for i in range(0, len(d), 16):
    print(f'  {0x14006a8e0+i:09x}: {d[i:i+16].hex()}')

# candidate key schedule at 0x14006a900 and 0x14006a9a0
print('\npotential key (enc) @6a900:', get(0x14006a900, 16).hex())
print('round key 1 @6a910:', get(0x14006a910, 16).hex())
print('potential key (dec) @6a9a0:', get(0x14006a9a0, 16).hex())
open('work/aes_enc_keys.bin', 'wb').write(get(0x14006a900, 176))
open('work/aes_dec_keys.bin', 'wb').write(get(0x14006a9a0, 176))
