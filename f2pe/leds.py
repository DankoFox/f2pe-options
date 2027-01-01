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
PATTERNS = ('breathe', 'wave', 'rainbow', 'alt', 'reactive')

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
