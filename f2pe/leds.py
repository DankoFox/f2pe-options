"""HID Support LED-control helpers (eAcloud mode, interface 1 EP 0x03).

The 22-byte report layout is documented in docs/firmware.md §3 ("HID Support
byte"): bytes 0..6 scale the seven button LEDs (0..255), bytes 7..9/10..12 are
direct RGB for side strip A/B, bytes 13..15/16..18 are direct RGB for
Center1/Center2, and bytes 19..21 are the side fallback RGB when a side's
direct RGB is 000.  The firmware auto-reverts to configured lighting ~3000
ticks after the last report.

This module is stdlib-only: the USB transport uses ctypes + libusb-1.0.
"""
import ctypes
import ctypes.util
import colorsys
import math
import struct
import time

LED_REPORT_LEN = 22
LED_BUTTONS = ('BT-A', 'BT-B', 'BT-C', 'BT-D', 'FX-L', 'FX-R', 'Start')

# key -> friendly title / description for the GUI (CLI uses the key names).
PATTERN_INFO = {
    'breathe': {'title': 'Breathe',
                'desc': 'Soft pulse across all lights (about 2.4 s per cycle at 100 % speed).'},
    'wave': {'title': 'Wave',
             'desc': 'Hue wave moving around the side strips and centre lights; buttons alternate.'},
    'aurora': {'title': 'Aurora',
               'desc': 'Slow pastel drift with gentle button breathing.'},
    'rainbow': {'title': 'Rainbow',
                'desc': 'Full chromatic hue cycle with phase-shifted zones and pulsing buttons.'},
    'comet': {'title': 'Comet',
              'desc': 'A bright colour chases around the four light zones with a soft tail.'},
    'chase': {'title': 'Chase',
              'desc': 'Stepped colour chase; one zone and matching button pattern highlight at a time.'},
    'police': {'title': 'Police',
               'desc': 'Alternating red/blue side and centre flash with pulsing buttons.'},
    'fire': {'title': 'Fire',
             'desc': 'Warm orange/red/yellow flicker; each zone and button shimmers separately.'},
    'strobe': {'title': 'Strobe',
               'desc': 'Fast white/pitch-black flash (use at 15–20 Hz).'},
    'alt': {'title': 'Alternate',
            'desc': 'Two-colour alternation: palette swaps every ~0.5 s at 100 %.'},
    'reactive': {'title': 'Reactive Input',
                 'desc': 'Pressed buttons brighten; knob/QEI values shift the hue and centre touch.'},
    'off': {'title': 'Off',
            'desc': 'Send black to all LEDs for the playback duration.'},
}
PATTERNS = tuple(PATTERN_INFO.keys())

# Curated starting points shown in the GUI preset dropdown.
PATTERN_PRESETS = [
    {'name': 'Calm Breathe', 'pattern': 'breathe', 'speed': 100, 'rate': 10, 'seconds': 12},
    {'name': 'Ocean Wave', 'pattern': 'wave', 'speed': 100, 'rate': 10, 'seconds': 12},
    {'name': 'Aurora Drift', 'pattern': 'aurora', 'speed': 100, 'rate': 10, 'seconds': 15},
    {'name': 'Rainbow Flow', 'pattern': 'rainbow', 'speed': 100, 'rate': 12, 'seconds': 12},
    {'name': 'Comet Chase', 'pattern': 'comet', 'speed': 100, 'rate': 15, 'seconds': 12},
    {'name': 'Stepped Chase', 'pattern': 'chase', 'speed': 100, 'rate': 12, 'seconds': 10},
    {'name': 'Police Flash', 'pattern': 'police', 'speed': 100, 'rate': 15, 'seconds': 8},
    {'name': 'Campfire', 'pattern': 'fire', 'speed': 100, 'rate': 12, 'seconds': 12},
    {'name': 'Strobe Alert', 'pattern': 'strobe', 'speed': 100, 'rate': 20, 'seconds': 5},
    {'name': 'Reactive Input', 'pattern': 'reactive', 'speed': 100, 'rate': 15, 'seconds': 15},
]

# HID Support lives on eAcloud interface 1 endpoint 0x03 OUT.
EA_VID = 0x1ccf
EA_PID = 0x1014
EA_INTERFACE = 1
EA_EP_OUT = 0x03


def _u8(v):
    v = int(v)
    if not 0 <= v <= 255:
        raise ValueError('LED value out of range 0..255: %r' % (v,))
    return v


def _rgb(c):
    if len(c) != 3:
        raise ValueError('colour must be 3 values r,g,b')
    return bytes(_u8(x) for x in c)


def build_led_report(buttons=(255,) * 7, side_a=(0, 0, 0), side_b=(0, 0, 0),
                     center1=(0, 0, 0), center2=(0, 0, 0), fallback=(0, 0, 0)):
    """Build a 22-byte HID LED report."""
    if len(buttons) != 7:
        raise ValueError('buttons must be 7 values 0..255')
    return (bytes(_u8(x) for x in buttons) + _rgb(side_a) + _rgb(side_b) +
            _rgb(center1) + _rgb(center2) + _rgb(fallback))


def parse_led_report(data):
    """Decode a 22-byte HID LED report into named fields."""
    data = bytes(data)
    if len(data) < LED_REPORT_LEN:
        raise ValueError('LED report too short: %d' % len(data))
    b = data[:LED_REPORT_LEN]
    return {
        'buttons': list(b[0:7]),
        'side_a': tuple(b[7:10]),
        'side_b': tuple(b[10:13]),
        'center1': tuple(b[13:16]),
        'center2': tuple(b[16:19]),
        'fallback': tuple(b[19:22]),
    }


def hsv_rgb(h, s=1.0, v=1.0):
    """HSV (h degrees, s/v 0..1) -> integer (r, g, b) 0..255."""
    r, g, b = colorsys.hsv_to_rgb((float(h) % 360.0) / 360.0,
                                  max(0.0, min(1.0, float(s))),
                                  max(0.0, min(1.0, float(v))))
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def _scale_rgb(rgb, f):
    return tuple(max(0, min(255, int(round(c * f)))) for c in rgb)


def pattern_report(name, t, poll_payload=None):
    """Return a 22-byte LED report for built-in pattern *name* at time *t* s.

    poll_payload is the 11-byte 0x10 poll payload (only needed by 'reactive').
    """
    if name == 'breathe':
        phase = 0.5 * (1.0 + math.sin(2.0 * math.pi * t / 2.4))
        br = int(round(20 + 235 * phase))
        return build_led_report(
            buttons=(br,) * 7,
            side_a=(0, br, br), side_b=(br, 0, br),
            center1=(br, br, 0), center2=(br, br, br),
            fallback=(br, br, br))
    if name == 'wave':
        h = (t * 90.0) % 360.0
        buttons = [255 if ((int(t * 8.0) - i) % 2 == 0) else 32 for i in range(7)]
        return build_led_report(
            buttons=buttons,
            side_a=hsv_rgb(h), side_b=hsv_rgb(h + 120.0),
            center1=hsv_rgb(h + 240.0), center2=hsv_rgb(h + 60.0),
            fallback=(255, 255, 255))
    if name == 'rainbow':
        h = (t * 120.0) % 360.0
        buttons = [int(round(127.5 + 127.5 * math.sin(
            2.0 * math.pi * (t * 1.5 - i / 7.0)))) for i in range(7)]
        return build_led_report(
            buttons=buttons,
            side_a=hsv_rgb(h), side_b=hsv_rgb(h + 90.0),
            center1=hsv_rgb(h + 180.0), center2=hsv_rgb(h + 270.0),
            fallback=(255, 255, 255))
    if name == 'alt':
        sel = int(t * 2.0) % 2
        if sel == 0:
            return build_led_report(
                buttons=(255, 0, 255, 0, 255, 0, 255),
                side_a=(255, 0, 0), side_b=(0, 255, 0),
                center1=(0, 0, 255), center2=(255, 255, 0),
                fallback=(255, 255, 255))
        return build_led_report(
            buttons=(0, 255, 0, 255, 0, 255, 0),
            side_a=(0, 255, 0), side_b=(0, 0, 255),
            center1=(255, 255, 0), center2=(255, 0, 0),
            fallback=(255, 255, 255))
    if name == 'aurora':
        b = 0.55 + 0.25 * math.sin(2.0 * math.pi * t / 6.0)
        def pastel(h):
            return hsv_rgb(h, 0.55, max(0.15, min(1.0, b)))
        buttons = [int(round(128 + 110 * math.sin(2.0 * math.pi * (t * 0.3 - i / 9.0))))
                   for i in range(7)]
        return build_led_report(
            buttons=buttons,
            side_a=pastel(t * 18.0), side_b=pastel(t * 18.0 + 70.0),
            center1=pastel(t * 18.0 + 140.0), center2=pastel(t * 18.0 + 210.0),
            fallback=pastel(t * 18.0 + 280.0))
    if name in ('comet', 'chase'):
        if name == 'comet':
            pos = (t * 0.8) % 4.0
            zones = []
            for i in range(4):
                d = min((pos - i) % 4.0, (i - pos) % 4.0)
                bright = max(0.0, 1.0 - d / 1.5)
                zones.append(hsv_rgb((t * 40.0 + i * 60.0) % 360.0, 1.0,
                                     0.15 + 0.85 * bright))
            buttons = [int(round(40 + 215 * max(0.0, 1.0 - abs(pos - (i % 4)) / 2.0)))
                       for i in range(7)]
        else:
            step = int(t * 3.0) % 4
            palette = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
            zones = []
            for i in range(4):
                c = palette[(i + step) % 4]
                f = 1.0 if i == step else 0.18
                zones.append(tuple(int(x * f) for x in c))
            buttons = [255 if (i + step) % 4 == 0 else 48 for i in range(7)]
        return build_led_report(
            buttons=buttons,
            side_a=zones[0], side_b=zones[1],
            center1=zones[2], center2=zones[3],
            fallback=(255, 255, 255))
    if name == 'police':
        phase = int(t * 4.0) % 2
        red, blue = (255, 0, 0), (0, 0, 255)
        side_a, side_b = (red, blue) if phase == 0 else (blue, red)
        center1, center2 = (red, blue) if phase == 0 else (blue, red)
        buttons = [255 if i % 2 == phase else 48 for i in range(7)]
        return build_led_report(
            buttons=buttons, side_a=side_a, side_b=side_b,
            center1=center1, center2=center2, fallback=(255, 255, 255))
    if name == 'fire':
        def flick(seed):
            v = (0.58 + 0.24 * math.sin(t * 9.0 + seed)
                 + 0.14 * math.sin(t * 17.3 + seed * 2.3)
                 + 0.04 * math.sin(t * 31.1 + seed * 4.1))
            return max(0.0, min(1.0, v))
        f1, f2, f3, f4 = (flick(i * 1.7) for i in range(4))
        return build_led_report(
            buttons=[int(round(80 + 175 * flick(i * 1.3))) for i in range(7)],
            side_a=(255, int(55 + 110 * f1), 0),
            side_b=(255, int(70 + 120 * f2), 0),
            center1=(255, int(110 + 115 * f3), int(20 + 45 * f3)),
            center2=(255, int(160 * f4), 30),
            fallback=(255, 120, 0))
    if name == 'strobe':
        on = int(t * 12.0) % 2 == 0
        z = (255, 255, 255) if on else (0, 0, 0)
        return build_led_report(
            buttons=(255,) * 7 if on else (0,) * 7,
            side_a=z, side_b=z, center1=z, center2=z, fallback=z)
    if name == 'off':
        return build_led_report()
    if name == 'reactive':
        pay = bytes(poll_payload) if poll_payload is not None else b'\x00' * 11
        flags = pay[0:7]
        qei_l = pay[8] if len(pay) > 8 else 0
        qei_r = pay[10] if len(pay) > 10 else 0
        h = (t * 90.0 + qei_l * 2.0 + qei_r * 3.0) % 360.0
        buttons = [255 if flags[i] else 96 for i in range(7)]
        return build_led_report(
            buttons=buttons,
            side_a=hsv_rgb(h), side_b=hsv_rgb(h + 120.0),
            center1=hsv_rgb(h + 240.0),
            center2=hsv_rgb(h + 60.0, 1.0, 1.0 if any(flags) else 0.65),
            fallback=(255, 255, 255))
    raise ValueError('unknown LED pattern %r (choose from %s)' %
                     (name, ', '.join(PATTERNS)))


class LedTransportError(RuntimeError):
    """libusb/usbfs error while opening or writing the LED endpoint."""


class LedTransport:
    """Interrupt-OUT transport for the eAcloud HID Support endpoint (EP 0x03)."""

    def __init__(self, vid=EA_VID, pid=EA_PID):
        self.vid, self.pid = vid, pid
        self.lib = None
        self.ctx = None
        self.handle = None

    def _load(self):
        name = ctypes.util.find_library('usb-1.0') or 'libusb-1.0.so.0'
        try:
            lib = ctypes.CDLL(name)
        except OSError as e:
            raise LedTransportError('libusb-1.0 not found (%s)' % e)
        lib.libusb_init.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
        lib.libusb_open_device_with_vid_pid.argtypes = [
            ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16]
        lib.libusb_open_device_with_vid_pid.restype = ctypes.c_void_p
        lib.libusb_claim_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libusb_release_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libusb_close.argtypes = [ctypes.c_void_p]
        lib.libusb_exit.argtypes = [ctypes.c_void_p]
        lib.libusb_interrupt_transfer.argtypes = [
            ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_void_p, ctypes.c_int,
            ctypes.POINTER(ctypes.c_int), ctypes.c_uint]
        lib.libusb_error_name.argtypes = [ctypes.c_int]
        lib.libusb_error_name.restype = ctypes.c_char_p
        self.lib = lib

    def _err(self, rc):
        if self.lib:
            try:
                return self.lib.libusb_error_name(rc).decode('ascii', 'replace')
            except Exception:
                pass
        return 'rc=%d' % rc

    def open(self):
        self._load()
        ctx = ctypes.c_void_p()
        rc = self.lib.libusb_init(ctypes.byref(ctx))
        if rc:
            raise LedTransportError('libusb_init failed: %s' % self._err(rc))
        self.ctx = ctx
        h = self.lib.libusb_open_device_with_vid_pid(ctx, self.vid, self.pid)
        if not h:
            self.close()
            raise LedTransportError(
                'cannot open %04X:%04X via usbfs — requires eAcloud mode and write '
                'access to the USB device node (install udev/99-f2pe.rules or '
                'chmod the /dev/bus/usb/<bus>/<dev> node)' % (self.vid, self.pid))
        self.handle = h
        rc = self.lib.libusb_claim_interface(h, EA_INTERFACE)
        if rc:
            self.close()
            raise LedTransportError('claim interface %d failed: %s' %
                                    (EA_INTERFACE, self._err(rc)))
        return self

    def send(self, report, timeout_ms=500):
        if self.handle is None:
            raise LedTransportError('transport is not open')
        data = bytes(report)
        if len(data) != LED_REPORT_LEN:
            raise ValueError('LED report must be %d bytes' % LED_REPORT_LEN)
        buf = ctypes.create_string_buffer(data, len(data))
        transferred = ctypes.c_int(0)
        rc = self.lib.libusb_interrupt_transfer(
            self.handle, EA_EP_OUT, buf, len(data),
            ctypes.byref(transferred), int(timeout_ms))
        if rc:
            raise LedTransportError('interrupt transfer failed: %s' % self._err(rc))
        if transferred.value != len(data):
            raise LedTransportError('short LED transfer: %d/%d bytes' %
                                    (transferred.value, len(data)))
        return transferred.value

    def close(self):
        if self.lib is not None:
            if self.handle is not None:
                try:
                    self.lib.libusb_release_interface(self.handle, EA_INTERFACE)
                except Exception:
                    pass
                try:
                    self.lib.libusb_close(self.handle)
                except Exception:
                    pass
                self.handle = None
            if self.ctx is not None:
                try:
                    self.lib.libusb_exit(self.ctx)
                except Exception:
                    pass
                self.ctx = None

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()
        return False
