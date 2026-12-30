#!/usr/bin/env python3
import sys, json
sys.path.insert(0, 'tools')
import aes

KS = bytes.fromhex('07080c4336575936200c090000000000')
ws = [json.loads(l) for l in open('work/writes_config.jsonl')]
w1 = bytes.fromhex(ws[0]['hex'])
w2 = bytes.fromhex(ws[1]['hex'])
R = w1[3:19]
C = aes.block_encrypt(R, KS)
print('R (wire key bytes):', R.hex())
print('C = E_Ks(R)       :', C.hex())


def try_key(name, key, blob):
    pt = aes.ecb_decrypt(blob, key)
    ok = (sum(pt[1:pt[0] + 1]) & 0xff) == pt[63] if pt[0] <= 63 else False
    print(f'--- {name} key={key.hex()}')
    print('   pt:', pt.hex())
    print('   byte0=%#x byte1=%#x checksum_ok=%s' % (pt[0], pt[1], ok))


try_key('R', R, w2)
try_key('C', C, w2)

# device response to first handshake
d1 = bytes.fromhex('48e438d00721ddf09a16a4ae6522d7419de3aa885e21dc667460573cda934532d1aa959795a4653202422fe0c3b9db71ef7dbc4a31f548abdeffe3b1d6a05945')
try_key('R', R, d1)
try_key('C', C, d1)
