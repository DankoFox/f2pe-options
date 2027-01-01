#!/usr/bin/env python3
"""Offline validation of the payload helpers in tools/f2pe.py against the
decrypted capture corpus (work/decrypted_config.txt).

Every captured config frame must round-trip byte-for-byte through
parse_state/build_state, parse_block/build_block and parse_lighting/
build_lighting, and the vendor-descriptor + tab-3 (Steam) block helpers must
behave as verified live. No device access; exits non-zero on any mismatch.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import f2pe  # noqa: E402

LINE = re.compile(r'\[\s*\d+\]\s+t=\s*[\d.]+\s+(\S+)\s+op=0x([0-9a-f]+)\s+len=\s*(\d+)\s+([0-9a-f]+)')


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else 'work/decrypted_config.txt'
    counts = {}
    bad = 0
    for line in open(path):
        m = LINE.search(line)
        if not m:
            continue
        status, op, ln, hx = m.group(1), int(m.group(2), 16), int(m.group(3)), m.group(4)
        if status != 'OK':
            continue
        fr = bytes.fromhex(hx[:128])
        payload = fr[3:3 + (fr[0] - 2)]
        kind = None
        if op == 0x06 and len(payload) == 14:
            kind = 'state'
            ok = f2pe.build_state(f2pe.parse_state(payload)) == payload
        elif op == 0x0d and len(payload) == 50:
            kind = 'block'
            t, A, C, B = f2pe.parse_block(payload)
            ok = f2pe.build_block(t, A, C, B) == payload
            if ok:
                d = f2pe.parse_state(payload[:0]) if False else None
        elif op == 0x11 and len(payload) == 49:
            kind = 'lighting'
            s, fl = f2pe.parse_lighting(payload)
            ok = f2pe.build_lighting(s, fl) == payload
        elif op == 0x17 and len(payload) == 4:
            kind = 'lighting_mode'
            ok = all(payload[i] < len(names) for i, (_, names) in enumerate(f2pe.EFFECT_NAMES))
        elif op == 0x0c and len(payload) == 1:
            kind = 'mode'
            ok = payload[0] in (0, 1, 2, 3)
        elif op == 0x0f and len(payload) == 1:
            kind = 'restore'
            ok = payload[0] in (0xff, 1, 2, 3)
        elif op == 0x14 and len(payload) == 4:
            kind = 'edit'
            ok = f2pe.build_edit(f2pe.parse_edit(payload)) == payload
        if kind is None:
            continue
        counts[kind] = counts.get(kind, 0) + 1
        if not ok:
            bad += 1
            print('MISMATCH %s op=%#x payload=%s' % (kind, op, payload.hex()))

    # live-verified state payload (see AGENTS.md) must match too
    live = bytes.fromhex('00016408010d0800c800c8000301')
    st = f2pe.parse_state(live)
    if f2pe.build_state(st) != b'\x01' + live[1:]:
        bad += 1
        print('MISMATCH live state payload')

    # vendor descriptor: the structural match must accept both the eAcloud and
    # the Steam-mode descriptor and reject non-vendor / truncated descriptors
    steam_desc = bytes.fromhex(
        '0600ff0901a10119012940150026ff0075089540810019012940150026ff00750895409100c0')
    for nm, rd in (('eAcloud', f2pe.VENDOR_DESC), ('Steam', steam_desc)):
        if not f2pe.is_vendor_descriptor(rd):
            bad += 1
            print('MISMATCH is_vendor_descriptor(%s) did not match' % nm)
    for nm, rd in (('empty', b''), ('truncated', f2pe.VENDOR_DESC[:21]),
                   ('gamepad', bytes.fromhex('05010905a1010901a100'))):
        if f2pe.is_vendor_descriptor(rd):
            bad += 1
            print('MISMATCH is_vendor_descriptor(%s) should not match' % nm)
    if not (f2pe.is_vendor_descriptor(f2pe.STEAM_VENDOR_DESC)
            and f2pe.STEAM_VENDOR_DESC == steam_desc):
        bad += 1
        print('MISMATCH STEAM_VENDOR_DESC constant')

    # tab-3 (Steam) block: build must return the 17-byte [03][A3] payload
    # (C/B not required) and parse must round-trip it
    a3 = bytes.fromhex('0001020304050b00001e1e00001f1f00')
    p3 = f2pe.build_block(3, a3, b'', None)
    if p3 != bytes([3]) + a3 or len(p3) != 17:
        bad += 1
        print('MISMATCH build_block tab 3: %s' % p3.hex())
    if f2pe.parse_block(p3) != (3, a3, b'', None):
        bad += 1
        print('MISMATCH parse_block tab 3 round-trip')

    # bulbs-effect time (opcode 0x14/0x15): live-verified device default 500 ms
    if (f2pe.build_edit(500) != bytes.fromhex('000801f4')
            or f2pe.parse_edit(bytes.fromhex('000801f4')) != 500):
        bad += 1
        print('MISMATCH edit helpers (0x14/0x15)')
    if f2pe.parse_edit(bytes.fromhex('000901f4')) is not None:
        bad += 1
        print('MISMATCH parse_edit accepted foreign id')

    # HID Support LED report helper (interface-1 EP 0x03, eAcloud)
    import f2pe.leds as leds
    rep = leds.build_led_report(
        buttons=(255, 0, 255, 0, 255, 0, 255),
        side_a=(255, 0, 0), side_b=(0, 255, 0),
        center1=(0, 0, 255), center2=(255, 255, 0),
        fallback=(255, 255, 255))
    expect = bytes.fromhex('ff00ff00ff00ffff000000ff000000ffffff00ffffff')
    if rep != expect or len(rep) != leds.LED_REPORT_LEN:
        bad += 1
        print('MISMATCH build_led_report: %s' % rep.hex())
    if leds.parse_led_report(rep) != {
            'buttons': [255, 0, 255, 0, 255, 0, 255],
            'side_a': (255, 0, 0), 'side_b': (0, 255, 0),
            'center1': (0, 0, 255), 'center2': (255, 255, 0),
            'fallback': (255, 255, 255)}:
        bad += 1
        print('MISMATCH parse_led_report')
    for badargs in ({'buttons': (255,) * 6}, {'side_a': (256, 0, 0)},
                    {'center1': (-1, 0, 0)}):
        try:
            leds.build_led_report(**badargs)
        except ValueError:
            pass
        else:
            bad += 1
            print('MISMATCH build_led_report accepted %r' % (badargs,))
    for name in leds.PATTERNS:
        for t in (0.0, 0.37, 1.25):
            pp = b'\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00' if name == 'reactive' else None
            rr = leds.pattern_report(name, t, pp)
            if len(rr) != leds.LED_REPORT_LEN or any(not 0 <= x <= 255 for x in rr):
                bad += 1
                print('MISMATCH LED pattern %s t=%s' % (name, t))
    rp = leds.pattern_report('reactive', 0.0, b'\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00')
    if rp[0] != 255 or rp[1] != 96:
        bad += 1
        print('MISMATCH reactive LED button flags: %s' % rp[:7].hex())

    print('offline selftest:', ', '.join('%s=%d' % kv for kv in sorted(counts.items())),
          '->', 'ALL OK' if bad == 0 else '%d BAD' % bad)
    return 0 if bad == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
