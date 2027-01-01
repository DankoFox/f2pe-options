#!/usr/bin/env python3
"""f2pe_gui - native Linux (PySide6/Qt6) configuration GUI for the Gamo2
FAUCETWO Portable (F2PE), built on f2pe.core.

Protocol reference: docs/protocol.md. Only the vendor control hidraw node is
ever opened (see AGENTS.md). All SETs are read-modify-write, echo firmware-
owned bytes unchanged, and every change is written to the activity log at the
bottom of the window.

Run with the system Python (has PySide6):
    python3 tools/f2pe_gui.py
"""
import colorsys
import os
import queue
import sys
import threading
import time

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QLinearGradient, QPainter,
                           QPen)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDialog,
    QFileDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QProxyStyle, QPushButton,
    QRadioButton, QScrollArea, QSlider, QSpinBox, QStyle, QTabWidget, QVBoxLayout, QWidget,
)

from . import core as f2pe  # noqa: E402
from . import leds as f2pe_leds  # noqa: E402


class _FastTooltipStyle(QProxyStyle):
    """Show tooltips quickly (Qt default wake-up delay is ~700 ms)."""

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_ToolTip_WakeUpDelay:
            return 250
        if hint == QStyle.StyleHint.SH_ToolTip_FallAsleepDelay:
            return 50
        return super().styleHint(hint, option, widget, returnData)

MODE_NAMES = ['eAcloud Layout', 'Keyboard & Mouse Layout', 'Keyboard Layout', 'Steam Layout']

# Gameplay tab shown after a mode switch (0 = Keyboard && Mouse,
# 1 = Keyboard, 2 = Steam); eAcloud has no layout tab.
MODE_TAB_INDEX = {1: 0, 2: 1, 3: 2}
# Why a gameplay tab is disabled when the controller is in a different mode.
MODE_TAB_NOTICES = {
    1: 'This tab configures the <b>Keyboard &amp; Mouse</b> layout. Switch the controller to '
       'Keyboard &amp; Mouse mode to edit it (Globe setup → Click to SWITCH, or hold '
       'Start+FX-L+FX-R+BT-B for 3 s).',
    2: 'This tab configures the <b>Keyboard-only</b> layout. Switch the controller to Keyboard '
       'mode to edit it (Globe setup → Click to SWITCH, or hold Start+FX-L+FX-R+BT-C for 3 s).',
    3: 'This tab configures the <b>Steam</b> layout. Switch the controller to Steam mode to '
       'edit it (Mode selector above, or hold Start+FX-L+FX-R+BT-D for 3 s).',
}
AXIS_NAMES = ['Mouse X-axis', 'Mouse Y-axis']

# display names follow the original exe (BT-A.., FX-L/FX-R, START); the last
# four of tab 2 are the knob-rotation actions: VOLR/VOLL = VOL-L CW/CCW,
# VORR/VORL = VOL-R CW/CCW (buttons BtnOnlyKeyBoardmapVOLL/VOLR/VORR/VORL).
BUTTONS_TAB1 = ['BT-A', 'BT-B', 'BT-C', 'BT-D', 'FX-L', 'FX-R', 'START']
BUTTONS_TAB2 = ['BT-A', 'BT-B', 'BT-C', 'BT-D', 'FX-L', 'FX-R', 'START',
                'VOL-L CW (VOLR)', 'VOL-L CCW (VOLL)',
                'VOL-R CW (VORR)', 'VOL-R CCW (VORL)']

# Steam tab (0x0d/0x0e tab 3): PS4 action lists from the original app's
# retranslateUi (docs/layout-blocks.md#tab-3--steam). "Fork" is the original
# app's own item text (presumably a typo for Cross).
STEAM_BUTTONS = ['BT-A', 'BT-B', 'BT-C', 'BT-D', 'FX-L', 'FX-R', 'START (Options)']
STEAM_COMBO_ITEMS = [
    'Square', 'Fork', 'Circle', 'Triangle', 'L1', 'R1', 'L2', 'R2', 'L3', 'R3',
    'Share', 'Options', 'Touch Pad', 'PS button', 'POV UP', 'POV Down',
    'POV Left', 'POV Right', 'LeftStick Left', 'LeftStick Right',
    'LeftStick Up', 'LeftStick Down', 'RightStick Left', 'RightStick Right',
    'RightStick Up', 'RightStick Down', 'L2 5th Axis Left', 'L2 5th Axis Right',
    'R2 6th Axis Left', 'R2 6th Axis Right',
]
STEAM_ANALOG_ITEMS = [
    'LeftStick X-axis', 'LeftStick Y-axis', 'RightStick Z-axis',
    'RightStick Z rotate-axis', 'L2 X rotate-axis', 'R2 Y rotate-axis',
]
# Captured default A3 (docs/layout-blocks.md): buttons 0..5,11 = Square..R1,
# Options; both knobs analog, reverse off, analog indices 0 (Left) / 1 (Right).
STEAM_A3_DEFAULT = bytes.fromhex('0001020304050b00001e1e00001f1f00')
STEAM_TAB_HELP = (
    'In Steam mode the controller enumerates as a DualShock 4. Every button sends a PS4 '
    'action (Square / Fork (Cross) / Circle / Triangle / L1..R3 / Share / Options / Touch '
    'Pad / PS button / POV / stick directions). Each knob is either an analog stick axis '
    'or a pair of digital actions (rotate CCW / CW). Edit, then click "Apply changes" to '
    'write the layout to the controller (SET 0x0d tab 3, verified by readback).'
)

KEY_TAB_HELP = (
    'What this tab does: every controller button can send up to four keyboard keys at the '
    'same time — the original app calls this "Map the keyboard value". Key 1 is the main '
    'key; Keys 2–4 are extra keys pressed together with it (key combinations, like '
    'Shift + 1). Values are USB HID keyboard usage codes in hex (0x07 = D, 0x09 = F, '
    '0x28 = Enter, 0xE1 = L-Shift, 0xE6 = R-Alt …); the "Keys sent" column shows the '
    'same codes by name. Edit a box, or click "Record…" to press a real key combination, '
    'then click "Apply changes" to write the layout to the controller.'
)
KNOB_TAB_HELP = (
    'In Keyboard & Mouse mode the two volume-knob side buttons (VOL-L / VOL-R) can act '
    'as a mouse axis. Axis picks Mouse X-axis or Mouse Y-axis for each knob; Reverse '
    'flips the direction of that axis.'
)
# Light Setup tab swatches: k (swatch index), group, label.
LIGHT_BUTTONS = [
    (12, 'buttons', 'VOL-L'),
    (6, 'buttons', 'START'),
    (13, 'buttons', 'VOL-R'),
    (0, 'buttons', 'BT-A'),
    (1, 'buttons', 'BT-B'),
    (2, 'buttons', 'BT-C'),
    (3, 'buttons', 'BT-D'),
    (4, 'buttons', 'FX-L'),
    (5, 'buttons', 'FX-R'),
    (7, 'fonts', 'All 8 lights'),
    (8, 'side', 'Left'),
    (9, 'side', 'Right'),
    (14, 'side', '\u2196'),    # Left0  ↖
    (15, 'side', '\u2199'),    # Left1  ↙
    (16, 'side', '\u2197'),    # Right0 ↗
    (17, 'side', '\u2198'),    # Right1 ↘
    (10, 'center', 'Center1'),
    (11, 'center', 'Center2'),
]
LIGHT_GROUPS = [
    ('buttons', 'Click to setup the Light of buttons'),
    ('fonts', 'Click to setup the Light of Fonts:'),
    ('side', 'Click to setup the Light of Side'),
    ('center', 'Click to setup the Light of Center'),
]

# LED Lab custom-report quick presets (buttons tuple + 5 RGB triples)
LED_RAW_PRESETS = [
    {'name': 'Colour map (test)',
     'buttons': (255,) * 7, 'side_a': (255, 0, 0), 'side_b': (0, 255, 0),
     'center1': (0, 0, 255), 'center2': (255, 255, 0), 'fallback': (255, 255, 255)},
    {'name': 'All white (full)',
     'buttons': (255,) * 7, 'side_a': (255, 255, 255), 'side_b': (255, 255, 255),
     'center1': (255, 255, 255), 'center2': (255, 255, 255), 'fallback': (255, 255, 255)},
    {'name': 'Cyan / Magenta',
     'buttons': (255,) * 7, 'side_a': (0, 255, 255), 'side_b': (0, 255, 255),
     'center1': (255, 0, 255), 'center2': (255, 0, 255), 'fallback': (255, 255, 255)},
    {'name': 'Warm glow',
     'buttons': (255,) * 7, 'side_a': (255, 120, 20), 'side_b': (255, 90, 0),
     'center1': (255, 180, 60), 'center2': (255, 140, 30), 'fallback': (255, 120, 20)},
    {'name': 'Alternating buttons',
     'buttons': (255, 0, 255, 0, 255, 0, 255),
     'side_a': (255, 0, 0), 'side_b': (0, 255, 0),
     'center1': (0, 0, 255), 'center2': (255, 255, 0), 'fallback': (255, 255, 255)},
    {'name': 'All off (dark)',
     'buttons': (0,) * 7, 'side_a': (0, 0, 0), 'side_b': (0, 0, 0),
     'center1': (0, 0, 0), 'center2': (0, 0, 0), 'fallback': (0, 0, 0)},
]

# Qt key code -> USB HID keyboard usage (page 0x07), for the key recorder.
QT_KEY_HID = {getattr(Qt.Key, 'Key_' + c): 0x04 + i for i, c in enumerate('ABCDEFGHIJKLMNOPQRSTUVWXYZ')}
QT_KEY_HID.update({getattr(Qt.Key, 'Key_' + c): 0x1E + i for i, c in enumerate('123456789')})
QT_KEY_HID.update({
    Qt.Key.Key_0: 0x27, Qt.Key.Key_Return: 0x28, Qt.Key.Key_Enter: 0x58,
    Qt.Key.Key_Escape: 0x29, Qt.Key.Key_Backspace: 0x2A, Qt.Key.Key_Tab: 0x2B,
    Qt.Key.Key_Space: 0x2C, Qt.Key.Key_Minus: 0x2D, Qt.Key.Key_Equal: 0x2E,
    Qt.Key.Key_BracketLeft: 0x2F, Qt.Key.Key_BracketRight: 0x30,
    Qt.Key.Key_Backslash: 0x31, Qt.Key.Key_Semicolon: 0x33,
    Qt.Key.Key_Apostrophe: 0x34, Qt.Key.Key_QuoteLeft: 0x35,
    Qt.Key.Key_Comma: 0x36, Qt.Key.Key_Period: 0x37, Qt.Key.Key_Slash: 0x38,
    Qt.Key.Key_CapsLock: 0x39, Qt.Key.Key_Insert: 0x49, Qt.Key.Key_Home: 0x4A,
    Qt.Key.Key_PageUp: 0x4B, Qt.Key.Key_Delete: 0x4C, Qt.Key.Key_End: 0x4D,
    Qt.Key.Key_PageDown: 0x4E, Qt.Key.Key_Right: 0x4F, Qt.Key.Key_Left: 0x50,
    Qt.Key.Key_Down: 0x51, Qt.Key.Key_Up: 0x52,
    Qt.Key.Key_Print: 0x46, Qt.Key.Key_ScrollLock: 0x47, Qt.Key.Key_Pause: 0x48,
    Qt.Key.Key_NumLock: 0x53, Qt.Key.Key_QuoteDbl: 0x34, Qt.Key.Key_NumberSign: 0x32,
    Qt.Key.Key_Less: 0x36, Qt.Key.Key_Greater: 0x37, Qt.Key.Key_Question: 0x38,
    Qt.Key.Key_ParenLeft: 0x26, Qt.Key.Key_ParenRight: 0x27, Qt.Key.Key_Exclam: 0x1E,
    Qt.Key.Key_At: 0x1F, Qt.Key.Key_Dollar: 0x21, Qt.Key.Key_Percent: 0x22,
    Qt.Key.Key_AsciiCircum: 0x23, Qt.Key.Key_Ampersand: 0x24, Qt.Key.Key_Asterisk: 0x25,
    Qt.Key.Key_Underscore: 0x2D, Qt.Key.Key_Plus: 0x2E, Qt.Key.Key_Bar: 0x31,
    Qt.Key.Key_Colon: 0x33, Qt.Key.Key_AsciiTilde: 0x35,
})
for _i in range(12):
    QT_KEY_HID[getattr(Qt.Key, 'Key_F%d' % (_i + 1))] = 0x3A + _i


MOD_KEYS = {Qt.Key.Key_Control: 0xE0, Qt.Key.Key_Shift: 0xE1,
            Qt.Key.Key_Alt: 0xE2, Qt.Key.Key_Meta: 0xE3}
MOD_USAGES = (0xE0, 0xE1, 0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7)

# Ordered list of keyboard key codes for the readable per-key picker.
KEY_ORDER = (
    [0x00]                                          # none
    + list(range(0xE0, 0xE8))                       # modifiers
    + list(range(0x04, 0x1E))                       # A..Z
    + list(range(0x1E, 0x28))                       # 1..9, 0
    + list(range(0x3A, 0x46))                       # F1..F12
    + [0x28, 0x58, 0x29, 0x2A, 0x2B, 0x2C, 0x39,
       0x2D, 0x2E, 0x2F, 0x30, 0x31, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38]
    + [0x53, 0x54, 0x55, 0x56, 0x57]                # NumLock, Keypad / * - +
    + [0x4F, 0x50, 0x51, 0x52,
       0x49, 0x4A, 0x4B, 0x4C, 0x4D, 0x4E,
       0x46, 0x47, 0x48]                            # arrows, Ins/Home/PgUp/Del/End/PgDn, Print/Scroll/Pause
)


def _key_choice_list():
    out = []
    for code in KEY_ORDER:
        if code == 0:
            out.append(('— none —', 0))
        else:
            nm = f2pe.key_name(code)
            if nm.startswith('0x'):
                continue  # skip codes we have no friendly name for
            out.append((nm, code))
    return out


KEY_CHOICES = _key_choice_list()
KEY_CODE_TO_INDEX = {code: i for i, (_nm, code) in enumerate(KEY_CHOICES)}


class KeyCaptureDialog(QDialog):
    """Record a key combination (up to 4 keys, modifiers included); accepted when
    all keys are released — like the original app's 'press keys, release' recorder."""

    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.codes = []
        self._last = []
        self._held = {}
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lb = QLabel('Press the key combination (up to 4 keys at the same time),\n'
                    'then release all keys to confirm.  Esc = cancel.')
        lb.setWordWrap(True)
        lay.addWidget(lb)
        self.lbl = QLabel('-')
        self.lbl.setFont(QFont('monospace'))
        self.lbl.setStyleSheet('font-size: 14pt; padding: 8px; border: 1px solid #888;')
        lay.addWidget(self.lbl)
        hint = QLabel('Modifier keys (Ctrl / Shift / Alt / Meta) count as keys too, '
                      'just like in the original app.')
        hint.setWordWrap(True)
        hint.setStyleSheet('color: #888;')
        lay.addWidget(hint)

    def _show(self):
        self.lbl.setText(' + '.join('%s (0x%02x)' % (f2pe.key_name(c), c)
                                    for c in (self.codes or self._last)) or '-')

    def _update_codes(self):
        vals = list(self._held.values())
        mods = sorted(v for v in vals if v in MOD_USAGES)
        keys = [v for v in vals if v not in MOD_USAGES]
        self.codes = (mods + keys)[:4]
        self._show()

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        h = QT_KEY_HID.get(ev.key())
        if h is None:
            h = MOD_KEYS.get(ev.key())
        if h is not None:
            self._held[ev.key()] = h
            self._update_codes()
            if self.codes:
                self._last = list(self.codes)

    def keyReleaseEvent(self, ev):
        if ev.isAutoRepeat():
            return
        self._held.pop(ev.key(), None)
        self._update_codes()
        if not self._held and self._last:
            self.codes = list(self._last)
            self.accept()


# ------------------------------------------------------------------ worker
class LedColorButton(QPushButton):
    """Small colour button for the LED Lab (click -> QColorDialog)."""

    def __init__(self, text, color=(0, 0, 0), on_change=None):
        super().__init__(text)
        self._label = text
        self.color = tuple(color)
        self._on_change = on_change
        self.setFixedSize(172, 28)
        self.clicked.connect(self._pick)
        self._refresh()

    def _refresh(self):
        r, g, b = self.color
        self.setText('%s  #%02x%02x%02x' % (self._label, r, g, b))
        fg = '#000' if (r * 299 + g * 587 + b * 114) > 150000 else '#fff'
        self.setStyleSheet('background-color: rgb(%d,%d,%d); color: %s;' % (r, g, b, fg))
        self.setToolTip('%s — RGB(%d, %d, %d) #%02x%02x%02x — click to pick'
                        % (self._label, r, g, b, r, g, b))

    def set_color(self, color):
        self.color = tuple(max(0, min(255, int(x))) for x in color)
        self._refresh()
        if self._on_change:
            self._on_change()

    def _pick(self):
        col = QColorDialog.getColor(QColor(*self.color), self, 'LED colour')
        if col.isValid():
            self.set_color((col.red(), col.green(), col.blue()))


class DeviceWorker(QThread):
    done = Signal(int, object)
    failed = Signal(int, str)
    progress = Signal(int, int, str)

    def __init__(self):
        super().__init__()
        self.q = queue.Queue()
        self.dev = None
        self.version = None
        self.vid = None
        self.pid = None
        self.mode = None
        self._next = 1
        self._cur = None
        self._cbs = {}
        self._fw_cache = {}

    def submit(self, name, cb, *args, **kw):
        rid = self._next
        self._next += 1
        self.q.put((rid, name, args, kw))
        self._cbs[rid] = cb
        return rid

    def shutdown(self):
        self.q.put(None)

    def close_device(self):
        if self.dev is not None:
            try:
                self.dev.close()
            except Exception:
                pass
            self.dev = None

    def _open(self):
        path, vid, pid, product = f2pe.find_vendor_hidraw_info()
        if not path:
            ds4 = f2pe.detect_steam_ds4()
            if ds4:
                raise RuntimeError('controller is in Steam mode (DualShock 4 '
                                   '%04X:%04X) but its vendor control channel '
                                   'was not found — replug it, or hold '
                                   'Start+FX-L+FX-R+BT-A for 3 s to return to '
                                   'eAcloud' % ds4)
            raise RuntimeError('F2PE vendor control hidraw node not found '
                               '(is the controller plugged in?)')
        try:
            dev = f2pe.Device(path)
        except PermissionError:
            raise RuntimeError('permission denied on %s (install udev/99-f2pe.rules '
                               'or run as root)' % path)
        try:
            ver = dev.handshake()
        except Exception:
            dev.close()
            raise
        self.dev = dev
        self.version = ver
        self.vid, self.pid = vid, pid
        self.mode = f2pe.resolve_mode(vid, pid, product)
        return dev

    def _ensure_dev(self):
        # (Re)open the vendor channel if it is not currently held. Raises a
        # clean RuntimeError (surfaced as "ERROR: …") instead of crashing on
        # a None device when the controller is unplugged.
        if self.dev is None:
            self._open()
        return self.dev

    def _read_all(self):
        dev = self.dev
        out = {'path': dev.path, 'version': self.version,
               'vid': self.vid, 'pid': self.pid, 'mode': self.mode}
        out['state'] = dev.get(0x06, b'\x00')
        out['b0b'] = dev.get(0x0b, b'\x00')
        out['blocks'] = {
            1: dev.get(0x0e, b'\x01'),
            2: dev.get(0x0e, b'\x02'),
            3: dev.get(0x0e, b'\x03'),
        }
        out['lighting'] = [dev.get(0x12, bytes([s])) for s in range(5)]
        out['lighting_mode'] = dev.get(0x16, b'')
        out['v15'] = dev.get(0x15, b'')
        out['v18'] = dev.get(0x18, b'')
        return out

    def _reconnect(self, timeout=15.0):
        self.close_device()
        end = time.time() + timeout
        last = None
        while time.time() < end:
            path, vid, pid, product = f2pe.find_vendor_hidraw_info()
            if path:
                try:
                    dev = f2pe.Device(path)
                    try:
                        ver = dev.handshake()
                    except Exception:
                        dev.close()
                        raise
                    self.dev = dev
                    self.version = ver
                    self.vid, self.pid = vid, pid
                    self.mode = f2pe.resolve_mode(vid, pid, product)
                    return True
                except Exception as e:  # noqa
                    last = e
            time.sleep(0.4)
        self.dev = None
        self.vid = self.pid = self.mode = None
        return False

    # -- operations (executed in the worker thread)

    def op_read_all(self):
        if self.dev is None:
            self._open()
        return self._read_all()

    def op_close(self):
        self.close_device()
        self.vid = self.pid = self.mode = None
        return True

    def op_set_state(self, d):
        dev = self._ensure_dev()
        payload = f2pe.build_state(d)
        dev.set(0x06, payload)
        return {'sent': payload, 'state': dev.get(0x06, b'\x00')}

    def op_set_edit(self, ms):
        dev = self._ensure_dev()
        payload = f2pe.build_edit(ms)
        dev.set(0x14, payload)
        raw = dev.get(0x15, b'')
        return {'sent': payload, 'reply': raw, 'value': f2pe.parse_edit(raw)}

    def op_set_lighting(self, sub, floats):
        dev = self._ensure_dev()
        payload = f2pe.build_lighting(sub, floats)
        dev.set(0x11, payload)
        if sub != 4:
            # firmware only re-renders LEDs when sub 4 is written; re-send it
            dev.set(0x11, bytes(dev.get(0x12, b'\x04')))
        return {'sent': payload, 'sub': sub, 'table': dev.get(0x12, bytes([sub]))}

    def op_set_lighting_mode(self, b4):
        dev = self._ensure_dev()
        payload = bytes(b4)
        dev.set(0x17, payload)
        return {'sent': payload, 'mode': dev.get(0x16, b'')}

    def op_set_block(self, tab, A, C, B):
        dev = self._ensure_dev()
        payload = f2pe.build_block(tab, A, C, B)
        dev.set(0x0d, payload)
        return {'sent': payload, 'tab': tab, 'block': dev.get(0x0e, bytes([tab]))}

    def op_restore(self, val):
        dev = self._ensure_dev()
        dev.set(0x0f, bytes([val]))
        # the reference app re-handshakes after a restore-defaults command
        self.version = dev.handshake()
        return self._read_all()

    def op_set_mode(self, val):
        # The controller reboots on a real mode change, usually before the ack
        # is written back — send without waiting for a reply, then reconnect.
        dev = self._ensure_dev()
        dev.set_noreply(0x0c, bytes([val]))
        ok = self._reconnect()
        if not ok:
            return {'reconnected': False, 'requested': val}
        out = self._read_all()
        out['reconnected'] = True
        out['requested'] = val
        return out

    def op_firmware_info(self, path):
        st = os.stat(path)
        key = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
        hit = self._fw_cache.get(key)
        if hit is not None:
            return hit
        info, img = f2pe.load_firmware(path)
        frames = list(f2pe.flash_frames(img))
        sample = [f[:22].hex() for _, f in frames[:2] + frames[-2:]]
        res = {'info': info, 'len': len(img), 'frames': len(frames),
               'checksum': sum(img) & 0xff, 'sample': sample}
        self._fw_cache[key] = res
        return res

    def op_led_play(self, spec):
        """Run a temporary HID Support LED override (LED Lab)."""
        dev = self._ensure_dev()
        mode = dev.get(0x0b, b'')
        if mode != b'\x00':
            raise RuntimeError(
                'LED Lab requires eAcloud mode (0x0b=%s); switch with the mode '
                'selector first' % (mode.hex() or '?'))
        transport = f2pe_leds.LedTransport()
        transport.open()
        prev_hid = None
        try:
            raw = dev.get(0x06, b'\x00')
            if len(raw) != 14:
                raise RuntimeError('unexpected state len %d' % len(raw))
            prev_hid = raw[4]
            if prev_hid != 1:
                st = f2pe.parse_state(raw)
                st['hid_support'] = 1
                dev.set(0x06, f2pe.build_state(st))
                if dev.get(0x06, b'\x00')[4:5] != b'\x01':
                    raise RuntimeError('HID Support readback mismatch')
            stop = spec.get('stop')
            rate = float(spec.get('rate', 10.0))
            seconds = float(spec.get('seconds', 10.0))
            kind = spec.get('kind', 'pattern')
            pattern = spec.get('pattern')
            speed = float(spec.get('speed', 1.0))
            report = spec.get('report')
            if report is not None and len(bytes(report)) != f2pe_leds.LED_REPORT_LEN:
                raise RuntimeError('LED report must be %d bytes' % f2pe_leds.LED_REPORT_LEN)
            t0 = time.monotonic()
            sent = 0
            seq = 0
            while True:
                if stop is not None and stop.is_set():
                    break
                t = time.monotonic() - t0
                if seconds > 0 and t >= seconds:
                    break
                poll = None
                if kind == 'pattern' and pattern == 'reactive':
                    try:
                        op, _, pay = f2pe.parse_frame(dev.poll(seq & 0xff))
                        if op == 0x10 and len(pay) >= 11:
                            poll = pay
                    except Exception:
                        pass
                    seq += 1
                rep = (bytes(report) if kind == 'raw'
                       else f2pe_leds.pattern_report(pattern, t * speed, poll))
                transport.send(rep)
                sent += 1
                delay = t0 + sent / rate - time.monotonic()
                if delay > 0:
                    if stop is not None and stop.wait(delay):
                        break
                    if stop is None:
                        time.sleep(delay)
            return {'sent': sent, 'elapsed': time.monotonic() - t0,
                    'prev_hid': prev_hid, 'stopped': bool(stop and stop.is_set())}
        finally:
            if prev_hid is not None and prev_hid != 1:
                try:
                    cur = dev.get(0x06, b'\x00')
                    if len(cur) == 14:
                        st = f2pe.parse_state(cur)
                        st['hid_support'] = prev_hid
                        dev.set(0x06, f2pe.build_state(st))
                except Exception:
                    pass
            transport.close()

    def op_flash(self, path, force):
        info, img = f2pe.load_firmware(path)
        frames = list(f2pe.flash_frames(img))
        total = len(frames)
        if self.version == info.get('Version') and not force:
            raise RuntimeError('device already runs %s (reflash not confirmed)' % self.version)
        dev = self._ensure_dev()
        for i, (kind, f) in enumerate(frames):
            dev.set(0x04, f[3:f[0] + 1])
            if i % 25 == 0 or i == total - 1:
                self.progress.emit(i + 1, total, kind)
        self.close_device()
        ok = self._reconnect(timeout=25.0)
        if not ok:
            return {'reconnected': False}
        out = self._read_all()
        out['reconnected'] = True
        return out

    def run(self):
        try:
            while True:
                item = self.q.get()
                if item is None:
                    break
                rid, name, args, kw = item
                self._cur = rid
                try:
                    res = getattr(self, 'op_' + name)(*args, **kw)
                except Exception as e:  # noqa
                    self.failed.emit(rid, str(e) or e.__class__.__name__)
                else:
                    self.done.emit(rid, res)
        finally:
            self.close_device()


# ------------------------------------------------------------------ widgets
class SwatchButton(QPushButton):
    """Original-exe style: a named button; the small bar under it shows the colour."""

    def __init__(self, idx, name):
        super().__init__(name)
        self.idx = idx
        self.bar = None
        self.color = QColor(0, 0, 0)
        self.extra_tip = ''
        self.setToolTip('Light: %s (swatch k=%d)' % (name, idx))
        f = QFont()
        f.setPointSize(8)
        self.setFont(f)

    def set_hsv(self, h, s, v):
        h = max(0.0, min(360.0, float(h)))
        s = max(0.0, min(1.0, float(s)))
        v = max(0.0, min(1.0, float(v) if v == v else 0.0))
        c = QColor.fromHsvF(max(0.0, min(1.0, (h + 1.0) / 360.0)), s, v)
        if not c.isValid():
            c = QColor(0, 0, 0)
        self.color = c
        if self.bar is not None:
            self.bar.setStyleSheet('background-color: rgb(%d, %d, %d); '
                                   'border: 1px solid #333;' % (c.red(), c.green(), c.blue()))
        self.setToolTip('%s%s: HSV(%.0f° %.2f %.2f)  #%02x%02x%02x'
                        % (f2pe.SWATCH_NAMES[self.idx], self.extra_tip, h, s, v,
                           c.red(), c.green(), c.blue()))


class SideLightDiagram(QWidget):
    """V-shaped side-light preview following the controller outline:
    left bar '\\' and right bar '/'. Swatch buttons sit on the bar ends in
    gradient mode or the bar centres in solid mode, and the bars show the live
    colours so the side-light effect is immediately visible."""

    # ~70° V opening (each bar 35° from vertical), matching the controller outline
    W, H = 320, 136
    LEFT = (61, 18, 128, 114)    # x0,y0 (upper-outer) -> x1,y1 (lower-inner)
    RIGHT = (192, 114, 259, 18)  # x0,y0 (lower-inner) -> x1,y1 (upper-outer)

    def __init__(self, swatches, parent=None):
        super().__init__(parent)
        self.swatches = swatches
        self.gradient = False
        self.setFixedSize(self.W, self.H)

    def set_gradient(self, on):
        self.gradient = bool(on)
        self.update()

    def _col(self, k):
        return self.swatches[k].color

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cap = Qt.PenCapStyle.RoundCap
        # faint rails (visible even when a colour is black)
        p.setPen(QPen(QColor('#4a4a4a'), 18, Qt.PenStyle.SolidLine, cap))
        for (x0, y0, x1, y1) in (self.LEFT, self.RIGHT):
            p.drawLine(x0, y0, x1, y1)
        if self.gradient:
            # left bar: Left0 (top) -> Left1 (bottom); right bar: Right1 (bottom) -> Right0 (top)
            specs = [(self.LEFT, 14, 15), (self.RIGHT, 17, 16)]
        else:
            specs = [(self.LEFT, 8, 8), (self.RIGHT, 9, 9)]
        for (x0, y0, x1, y1), k0, k1 in specs:
            g = QLinearGradient(x0, y0, x1, y1)
            g.setColorAt(0.0, self._col(k0))
            g.setColorAt(1.0, self._col(k1))
            p.setPen(QPen(QBrush(g), 12, Qt.PenStyle.SolidLine, cap))
            p.drawLine(x0, y0, x1, y1)


# ------------------------------------------------------------------ main window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('F2PE Options — FAUCETWO Portable (Linux native)')
        self.resize(980, 820)
        self.state = None
        self.bulb_time = None
        self.blocks = {}
        self.lighting = []          # list of 5 lists of 12 floats
        self.lighting_mode = None   # bytes(4)
        self.version = None
        self.loading = False
        self.pending_state = False
        self.flashing = False
        self.connected = False          # vendor channel open + populated
        self.current_mode = None         # resolved mode index (0 = eAcloud)
        self._led_playing = False
        self._led_stop = None
        self._reconnecting = False       # true during mode switch / flash (skip auto-close)
        self._silent = set()             # rids whose failure must not pop a dialog
        self.worker = DeviceWorker()
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.progress.connect(self._on_flash_progress)
        self.worker.start()

        self._build_ui()
        self._set_connected(False)
        self._schedule_read_all()

        # poll for (un)plug and mode changes; auto-connect when the controller appears
        self._detect_timer = QTimer(self)
        self._detect_timer.timeout.connect(self._poll_detect)
        self._detect_timer.start(1000)

    # ---------- UI construction
    def _build_ui(self):
        central = QWidget()
        v = QVBoxLayout(central)

        top = QHBoxLayout()
        self.dot = QLabel('●')
        self.dot.setStyleSheet('color: #888; font-size: 15px;')
        top.addWidget(self.dot)
        self.status = QLabel('Connecting…')
        self.status.setStyleSheet('font-weight: bold;')
        top.addWidget(self.status, 1)
        self.btn_read = QPushButton('Read all')
        self.btn_read.setToolTip('Re-read all settings, layout blocks, lighting colours and firmware info from the controller')
        self.btn_read.clicked.connect(self._schedule_read_all)
        top.addWidget(self.btn_read)
        v.addLayout(top)

        # Persistent mode selector (always visible, mirrors the original app's
        # top-level mode switch). Reboots + re-enumerates on switch.
        mode_bar = QHBoxLayout()
        mode_bar.addWidget(QLabel('<b>Mode:</b>'))
        self.cb_mode = QComboBox()
        self.cb_mode.addItems(MODE_NAMES)
        self.cb_mode.setToolTip('Controller layout mode. Switching reboots the '
                                'controller and it re-enumerates under a new USB identity.')
        self.btn_mode = QPushButton('Switch mode')
        self.btn_mode.setToolTip('Apply the selected mode (opcode 0x0c). The controller '
                                 'reboots and the tool auto-reconnects.')
        self.btn_mode.clicked.connect(self._on_mode_clicked)
        mode_bar.addWidget(self.cb_mode)
        mode_bar.addWidget(self.btn_mode)
        mode_bar.addStretch(1)
        v.addLayout(mode_bar)

        # Globe setup: global params apply to every mode — keep it always visible.
        v.addWidget(self._build_globe_panel())

        self.tabs = QTabWidget()
        v.addWidget(self.tabs, 1)
        self._build_tab_layout(1)
        self._build_tab_layout(2)
        self._build_tab_steam()
        self._build_tab_light()
        self._build_tab_led_lab()
        self._build_tab_firmware()

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(400)
        self.log.setFixedHeight(130)
        self.log.setPlaceholderText('Activity log')
        log_bar = QHBoxLayout()
        log_bar.addWidget(QLabel('<b>Activity log</b>'))
        log_bar.addStretch(1)
        btn_clear = QPushButton('Clear')
        btn_clear.clicked.connect(self.log.clear)
        log_bar.addWidget(btn_clear)
        v.addLayout(log_bar)
        v.addWidget(self.log)

        self.setCentralWidget(central)

    def _set_status(self, text, color='#ccc'):
        self.dot.setStyleSheet('color: %s; font-size: 15px;' % color)
        self.status.setText(text)

    def _build_globe_panel(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 4)

        g1 = QGroupBox('Globe setup — applies to every mode (opcode 0x06)')
        grid = QGridLayout(g1)
        self.cb_bulbs = QCheckBox('Bulbs Effect')
        self.sp_bright = QSpinBox(); self.sp_bright.setRange(0, 100); self.sp_bright.setSuffix(' %')
        self.sp_bulb_time = QSpinBox()
        self.sp_bulb_time.setRange(50, 5000)
        self.sp_bulb_time.setSingleStep(50)
        self.cb_hid = QCheckBox('HID Support')
        self.sp_deb = QSpinBox(); self.sp_deb.setRange(0, 30); self.sp_deb.setSuffix(' ms')
        self.cb_anti = QCheckBox('FX-R+FX-L+START Anti-accidental touch')
        self.cb_sens = QComboBox(); self.cb_sens.addItems(f2pe.SENSITIVITY_NAMES)
        self.cb_kd = QComboBox(); self.cb_kd.addItems(f2pe.KNOB_DEBOUNCE_NAMES)
        tips = {
            self.cb_bulbs: 'Button bulb glow/flash effect — tick to enable, then set '
                           'the time beside it',
            self.sp_bright: 'Button bulb brightness, 0–100',
            self.sp_bulb_time: 'Bulbs Effect (breath) time in ms — editable only while '
                                'Bulbs Effect is ticked. Opcode 0x14 SET / 0x15 GET '
                                '(device default 500)',
            self.cb_hid: 'Enable the external HID LED-control endpoint '
                          '(eAcloud mode only; direct 22-byte LED reports, '
                          'auto-reverts)',
            self.sp_deb: 'Key debounce time in ms',
            self.cb_kd: 'Knob/QEI debounce (KD) — minimum interval between '
                        'accepted knob transitions; use 4–5 ms if erratic',
            self.cb_sens: 'Knob sensitivity (Default / 1 / 2 / 3)',
            self.cb_anti: 'FX-R+FX-L+START anti-accidental touch',
        }
        for wd_, tip_ in tips.items():
            wd_.setToolTip(tip_)

        def add_labeled(row, col, text, wd, tip):
            """Add a label + control pair; tooltip on BOTH so hovering anywhere works."""
            lab = QLabel(text + ':')
            lab.setToolTip(tip)
            lab.setBuddy(wd)
            grid.addWidget(lab, row, col)
            grid.addWidget(wd, row, col + 1)

        # Two-column compact grid: checkboxes carry their own label (no duplicate);
        # right column = label + control; last row spans the full width.
        # The bulbs time spinbox shares the checkbox's entry: enabled only while
        # Bulbs Effect is ticked (synced by _on_bulbs_toggled). Unit sits outside.
        bulb_row = QHBoxLayout()
        bulb_row.setContentsMargins(0, 0, 0, 0)
        bulb_row.addWidget(self.sp_bulb_time)
        lbl_ms = QLabel('ms')
        lbl_ms.setToolTip(tips[self.sp_bulb_time])
        bulb_row.addWidget(lbl_ms)
        bulb_w = QWidget()
        bulb_w.setLayout(bulb_row)
        grid.addWidget(self.cb_bulbs, 0, 0)
        grid.addWidget(bulb_w, 0, 1)
        add_labeled(0, 2, 'Brightness', self.sp_bright, tips[self.sp_bright])
        grid.addWidget(self.cb_hid, 1, 0, 1, 2)
        add_labeled(1, 2, 'Debounce Time', self.sp_deb, tips[self.sp_deb])
        add_labeled(2, 0, 'Knob Debounce (KD)', self.cb_kd, tips[self.cb_kd])
        add_labeled(2, 2, 'Sensitivity', self.cb_sens, tips[self.cb_sens])
        grid.addWidget(self.cb_anti, 3, 0, 1, 4)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        self.sp_bulb_time.setEnabled(self.cb_bulbs.isChecked())
        lay.addWidget(g1)

        g2 = QGroupBox('Other device blocks (read-only)')
        gl = QHBoxLayout(g2)
        self.lbl_0b = QLabel('-'); self.lbl_15 = QLabel('-'); self.lbl_18 = QLabel('-')
        block_specs = [
            ('0x0b', self.lbl_0b, 'Device block 0x0b (read-only, opcode 0x0b)'),
            ('0x15', self.lbl_15, 'Device edit field (read-only, opcode 0x15)'),
            ('0x18', self.lbl_18, 'Device block 0x18 (read-only, opcode 0x18)'),
        ]
        for i, (op, lab, tip) in enumerate(block_specs):
            lab.setStyleSheet('color: #888; font-family: monospace;')
            lab.setToolTip(tip)
            key = QLabel('<b>%s:</b>' % op)
            key.setToolTip(tip)
            gl.addWidget(key); gl.addWidget(lab)
            if i < len(block_specs) - 1:
                gl.addSpacing(16)
        gl.addStretch(1)
        lay.addWidget(g2)
        lay.addStretch(1)

        for wd, sig in [(self.cb_bulbs, 'stateChanged'), (self.cb_hid, 'stateChanged'),
                        (self.cb_anti, 'stateChanged'), (self.sp_bright, 'valueChanged'),
                        (self.sp_deb, 'valueChanged'), (self.cb_sens, 'currentIndexChanged'),
                        (self.cb_kd, 'currentIndexChanged')]:
            getattr(wd, sig).connect(self._on_state_edit)
        self.sp_bulb_time.valueChanged.connect(self._on_bulb_time_edit)
        self.cb_bulbs.stateChanged.connect(self._on_bulbs_toggled)

        self.globe_panel = w
        return w

    def _build_tab_layout(self, tab):
        """Keyboard & Mouse (tab 1) or Keyboard-only (tab 2) layout editor.

        One plain group box per controller button, arranged like the physical
        device; Key 2/3/4 combos are tucked behind the "extra key slots" toggle.
        """
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(8, 8, 8, 8)
        notice = QLabel()
        notice.setWordWrap(True)
        notice.setStyleSheet('color: #f0d28a; background: #3a3220; padding: 10px; '
                             'border: 1px solid #6b5a30; border-radius: 4px;')
        outer.addWidget(notice)

        names = BUTTONS_TAB1 if tab == 1 else BUTTONS_TAB2
        title = 'Keyboard & Mouse layout (0x0e/0x0d tab 1)' if tab == 1 \
            else 'Keyboard layout (0x0e/0x0d tab 2)'

        top = QHBoxLayout()
        top.addWidget(QLabel('<b>%s</b>' % title))
        top.addStretch(1)
        extra_toggle = QCheckBox('Show extra key slots (Key 2–4)')
        extra_toggle.setToolTip('Unhide the Key 2/3/4 columns — up to 4 keys can be '
                                 'sent together when a button is held')
        top.addWidget(extra_toggle)
        outer.addLayout(top)

        help_lbl = QLabel('Pick a key per button, or Record… a real key press, then '
                          'click Apply changes to write it to the controller. '
                          'Hover for details.')
        help_lbl.setWordWrap(True)
        help_lbl.setStyleSheet('color: #aaa;')
        help_lbl.setToolTip(KEY_TAB_HELP + ('' if tab == 1 else
            '\n\nThe last four rows map the rotation actions of the VOL-L and VOL-R '
            'knobs (clockwise / counter-clockwise) in Keyboard-only mode.'))
        outer.addWidget(help_lbl)

        # ---- compact record-button grid (like the Light Setup button rows):
        # each controller button is one small button showing its current key(s);
        # clicking it records a real key combination. The combos behind it are
        # kept (hidden) so the payload plumbing is unchanged; Key 2-4 combos
        # sit behind the "extra key slots" toggle.
        self._preview_lbls = getattr(self, '_preview_lbls', {})
        previews = self._preview_lbls.setdefault(tab, [])
        spins = []
        extra_widgets = []          # Key 2-4 combo stacks, hidden until toggled
        content = {}                # payload name -> (row combos, display button)

        def key_combo(nm, k):
            cb = QComboBox()
            for label, code in KEY_CHOICES:
                cb.addItem(label, code)
            cb.setToolTip('%s — key %d' % (nm, k + 1))
            return cb

        def rec_button(nm, row):
            btn = QPushButton('-')
            btn.setFixedSize(92, 26)
            btn.setToolTip('%s — click to record a key combination' % nm)
            btn.clicked.connect(lambda _c=False, nm=nm, row=row:
                                self._record_row(0, nm, row))
            return btn

        def make_pad(nm):
            """One controller button: record button showing its key(s) + caption."""
            row = [key_combo(nm, k) for k in range(4)]
            btn = rec_button(nm, row)
            cap = QLabel(nm)
            cap.setAlignment(Qt.AlignHCenter)
            cap.setStyleSheet('font-size: 8pt;')
            w_ = QWidget()
            v = QVBoxLayout(w_)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(1)
            v.addWidget(btn, 0, Qt.AlignHCenter)
            v.addWidget(cap, 0, Qt.AlignHCenter)
            extra = QWidget()
            ev = QVBoxLayout(extra)
            ev.setContentsMargins(0, 0, 0, 0)
            ev.setSpacing(2)
            for cb in row[1:]:
                cb.setFixedWidth(92)
                ev.addWidget(cb)
            extra_widgets.append(extra)
            extra.setVisible(False)
            v.addWidget(extra)
            content[nm] = (row, btn, extra)
            return w_

        def make_knob_pad(nm, cw_nm, ccw_nm):
            """A VOL knob: CCW on the left, CW on the right (turn direction)."""
            w_ = QWidget()
            v = QVBoxLayout(w_)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(2)
            t = QLabel(nm)
            t.setAlignment(Qt.AlignHCenter)
            t.setStyleSheet('font-size: 8pt; font-weight: bold;')
            v.addWidget(t)
            h = QHBoxLayout()
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            for lbl, sub_nm in (('CCW', ccw_nm), ('CW', cw_nm)):
                row = [key_combo(sub_nm, k) for k in range(4)]
                btn = rec_button(sub_nm, row)
                col = QVBoxLayout()
                col.setContentsMargins(0, 0, 0, 0)
                col.setSpacing(1)
                col.addWidget(btn, 0, Qt.AlignHCenter)
                l_ = QLabel(lbl)
                l_.setAlignment(Qt.AlignHCenter)
                l_.setStyleSheet('font-size: 8pt;')
                col.addWidget(l_)
                extra = QWidget()
                ev = QVBoxLayout(extra)
                ev.setContentsMargins(0, 0, 0, 0)
                ev.setSpacing(2)
                for cb in row[1:]:
                    cb.setFixedWidth(92)
                    ev.addWidget(cb)
                extra_widgets.append(extra)
                extra.setVisible(False)
                col.addWidget(extra)
                h.addLayout(col)
                content[sub_nm] = (row, btn, extra)
            v.addLayout(h)
            return w_

        def hrow(widgets, spacing=12):
            r = QWidget()
            h = QHBoxLayout(r)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(spacing)
            h.addStretch(1)
            for wd in widgets:
                h.addWidget(wd)
            h.addStretch(1)
            return r

        pads = {nm: make_pad(nm) for nm in
                ('BT-A', 'BT-B', 'BT-C', 'BT-D', 'FX-L', 'FX-R', 'START')}
        rows = QVBoxLayout()
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(8)
        if tab == 1:
            rows.addWidget(hrow([pads['START']]))
        else:
            rows.addWidget(hrow([
                make_knob_pad('VOL-L', 'VOL-L CW (VOLR)', 'VOL-L CCW (VOLL)'),
                pads['START'],
                make_knob_pad('VOL-R', 'VOL-R CW (VORR)', 'VOL-R CCW (VORL)'),
            ], 18))
        rows.addWidget(hrow([pads[nm] for nm in ('BT-A', 'BT-B', 'BT-C', 'BT-D')],
                            10))
        rows.addWidget(hrow([pads['FX-L'], pads['FX-R']], 16))

        for nm in names:                    # register in payload order
            row, btn, extra = content[nm]
            spins.append(row)
            previews.append(btn)
            for cb in row:
                cb.currentIndexChanged.connect(
                    lambda _=False, rr=row, p=btn, t=tab:
                    self._on_row_key_edit(rr, p, t))

        extra_toggle.toggled.connect(lambda on, ws=extra_widgets:
                                      [wd.setVisible(on) for wd in ws])
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        g = QGroupBox('Button mapping (click a button to record its key)')
        gv = QVBoxLayout(g)
        gv.setContentsMargins(12, 8, 12, 10)
        gv.addLayout(rows)
        bl.addWidget(g)
        bl.addStretch(1)

        self.layout_widgets = getattr(self, 'layout_widgets', {})
        knobs = None
        if tab == 1:
            kg = QGroupBox('VOL-L / VOL-R knobs (acted as a mouse axis in this mode)')
            kh = QGridLayout(kg)
            self.kb_axis_l = QComboBox(); self.kb_axis_l.addItems(AXIS_NAMES)
            self.kb_axis_r = QComboBox(); self.kb_axis_r.addItems(AXIS_NAMES)
            self.kb_rev_l = QCheckBox('Reverse (VOL-L)')
            self.kb_rev_r = QCheckBox('Reverse (VOL-R)')
            kh.addWidget(QLabel('VOL-L axis:'), 0, 0); kh.addWidget(self.kb_axis_l, 0, 1)
            kh.addWidget(self.kb_rev_l, 0, 2)
            kh.addWidget(QLabel('VOL-R axis:'), 1, 0); kh.addWidget(self.kb_axis_r, 1, 1)
            kh.addWidget(self.kb_rev_r, 1, 2)
            bl.addWidget(kg)
            knobs = (self.kb_axis_l, self.kb_rev_l, self.kb_axis_r, self.kb_rev_r)
        if tab == 2:
            ktg = QGroupBox('Knob time (reverse delay / hold time)')
            kth = QGridLayout(ktg)
            self.cb_rev = QComboBox(); self.cb_rev.addItems(['%d ms' % x for x in f2pe.REVERSE_DELAY_MS])
            self.sp_hold = QSpinBox(); self.sp_hold.setRange(0, 65535); self.sp_hold.setSuffix(' ms')
            self.cb_rev.setToolTip('Reverse Delay (1<<index): how long a reversed knob waits')
            self.sp_hold.setToolTip('Hold time: how long a knob key press is held (ms)')
            for txt, wd in (('Reverse Delay:', self.cb_rev), ('Hold time:', self.sp_hold)):
                lb = QLabel(txt)
                lb.setToolTip(wd.toolTip())
                lb.setBuddy(wd)
                row = kth.rowCount()
                kth.addWidget(lb, row, 0); kth.addWidget(wd, row, 1)
            bl.addWidget(ktg)
            self.cb_rev.currentIndexChanged.connect(self._on_state_edit)
            self.sp_hold.valueChanged.connect(self._on_state_edit)
        self.lbl_fwown = QLabel('-')
        self.lbl_fwown.setWordWrap(True)
        self.lbl_fwown.setStyleSheet('color: #888; font-family: monospace;')
        bl.addWidget(QLabel('Firmware-owned bytes (A[11..15]) and token — echoed back unchanged:'))
        bl.addWidget(self.lbl_fwown)

        btn_row = QHBoxLayout()
        b_apply = QPushButton('Apply changes')
        b_apply.setToolTip('Send this tab\'s layout block to the controller (SET 0x0d, verified by readback)')
        b_apply.clicked.connect(lambda: self._apply_block(tab))
        b_def = QPushButton('Restore defaults for this tab')
        b_def.setToolTip('Restore the default button/key mapping for this tab (opcode 0x0f)')
        b_def.clicked.connect(lambda: self._restore_clicked(tab))
        btn_row.addWidget(b_apply); btn_row.addWidget(b_def); btn_row.addStretch(1)
        bl.addLayout(btn_row)
        self._btn_apply = getattr(self, '_btn_apply', {})
        self._btn_apply[tab] = b_apply
        outer.addWidget(body, 1)
        self.layout_widgets[tab] = {'spins': spins, 'knobs': knobs,
                                    'fwown': self.lbl_fwown,
                                    'notice': notice, 'scroll': body,
                                    'mode': tab}
        self.tabs.addTab(w, 'Keyboard && Mouse' if tab == 1 else 'Keyboard')

    def _key_code(self, cb):
        return cb.currentData()

    def _set_key_code(self, cb, code):
        idx = KEY_CODE_TO_INDEX.get(code & 0xff)
        if idx is None:
            # Unknown code (no friendly name): keep the picker but append it so the
            # value is still shown/editable rather than silently dropped.
            if cb.findData(code) < 0:
                cb.addItem(f2pe.key_name(code), code)
            idx = cb.findData(code)
        cb.setCurrentIndex(idx)

    def _record_row(self, row, nm, rowspins):
        dlg = KeyCaptureDialog(self, 'Record key combination — %s' % nm)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.codes:
            return
        codes = list(dlg.codes) + [0] * (4 - len(dlg.codes))
        for cb, c in zip(rowspins, codes):
            self._set_key_code(cb, c)
        self.log_line('recorded %s: %s (not sent — click Apply changes)'
                      % (nm, ', '.join(f2pe.key_name(c) for c in codes)))

    def _row_codes(self, rowspins):
        return [(self._key_code(cb) or 0) & 0xff for cb in rowspins]

    def _refresh_row_preview(self, preview, rowspins):
        names = [f2pe.key_name(c) for c in self._row_codes(rowspins) if c]
        preview.setText(' + '.join(names) if names else '-')

    def _on_row_key_edit(self, rowspins, preview, tab):
        self._refresh_row_preview(preview, rowspins)
        if not self.loading:
            self._mark_dirty(tab)

    def _mark_dirty(self, tab):
        """Loud unsaved-changes state: orange Apply button, bold, with a dot."""
        b = self._btn_apply.get(tab) if getattr(self, '_btn_apply', None) else None
        if b is None:
            return
        b.setText('Apply changes ●')
        b.setStyleSheet('QPushButton { background: #e6a700; color: #1a1a1a; '
                        'font-weight: bold; }')

    def _clear_dirty(self, tab):
        b = self._btn_apply.get(tab) if getattr(self, '_btn_apply', None) else None
        if b is None:
            return
        b.setText('Apply changes')
        b.setStyleSheet('')

    def _build_tab_steam(self):
        """Steam layout editor (0x0e/0x0d tab 3, 17-byte block [03][A3])."""
        w = QWidget()
        outer = QVBoxLayout(w)
        notice = QLabel()
        notice.setWordWrap(True)
        notice.setStyleSheet('color: #f0d28a; background: #3a3220; padding: 10px; '
                             'border: 1px solid #6b5a30; border-radius: 4px;')
        outer.addWidget(notice)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)

        help_lbl = QLabel(STEAM_TAB_HELP)
        help_lbl.setWordWrap(True)
        help_lbl.setStyleSheet('color: #ccc; background: #2b2b2b; padding: 6px;')
        lay.addWidget(help_lbl)

        g = QGroupBox('Steam layout (0x0e/0x0d tab 3) — PS4 button mapping')
        grid = QGridLayout(g)
        grid.addWidget(QLabel('<b>Controller button</b>'), 0, 0)
        grid.addWidget(QLabel('<b>PS4 action</b>'), 0, 1)
        btn_combos = []
        for i, nm in enumerate(STEAM_BUTTONS):
            grid.addWidget(QLabel('<b>%s</b>' % nm.split(' (')[0]), i + 1, 0)
            cb = QComboBox()
            cb.addItems(STEAM_COMBO_ITEMS)
            cb.setToolTip('%s — PS4 action (A3[%d])' % (nm, i))
            cb.currentIndexChanged.connect(self._on_steam_edit)
            grid.addWidget(cb, i + 1, 1)
            btn_combos.append(cb)
        lay.addWidget(g)

        knobs = {}
        knob_groups = []
        for side, base, label in (('left', 7, 'Left knob (VOL-L)'),
                                  ('right', 11, 'Right knob (VOL-R)')):
            kg = QGroupBox(label)
            kh = QGridLayout(kg)
            rb_analog = QRadioButton('Analog (stick axis)')
            rb_digital = QRadioButton('Digital (rotation actions)')
            rev = QCheckBox('Reverse')
            cb_analog = QComboBox()
            cb_analog.addItems(STEAM_ANALOG_ITEMS)
            cb_ccw = QComboBox()
            cb_ccw.addItems(STEAM_COMBO_ITEMS)
            cb_cw = QComboBox()
            cb_cw.addItems(STEAM_COMBO_ITEMS)
            rb_analog.setToolTip('A3[%d]: 0 = analog output' % base)
            rb_digital.setToolTip('A3[%d]: 1 = digital output (CCW/CW actions)' % base)
            rev.setToolTip('A3[%d]: flip the knob direction' % (base + 1))
            cb_analog.setToolTip('A3[%d]/A3[%d] = list index + 0x1e (analog mode)'
                                % (base + 2, base + 3))
            cb_ccw.setToolTip('A3[%d]: action sent on rotate CCW (digital mode)' % (base + 2))
            cb_cw.setToolTip('A3[%d]: action sent on rotate CW (digital mode)' % (base + 3))
            kh.addWidget(rb_analog, 0, 0)
            kh.addWidget(cb_analog, 0, 1)
            kh.addWidget(rev, 0, 2)
            kh.addWidget(rb_digital, 1, 0)
            lb_ccw = QLabel('rotate CCW:')
            lb_cw = QLabel('rotate CW:')
            kh.addWidget(lb_ccw, 1, 1)
            kh.addWidget(cb_ccw, 1, 2)
            kh.addWidget(lb_cw, 2, 1)
            kh.addWidget(cb_cw, 2, 2)

            def _sync(_checked=None, analog=rb_analog, a=cb_analog, d1=cb_ccw, d2=cb_cw,
                      l1=lb_ccw, l2=lb_cw):
                on = analog.isChecked()
                a.setEnabled(on)
                d1.setEnabled(not on)
                d2.setEnabled(not on)
                l1.setEnabled(not on)
                l2.setEnabled(not on)

            rb_analog.toggled.connect(_sync)
            rb_analog.toggled.connect(self._on_steam_edit)
            rb_digital.toggled.connect(self._on_steam_edit)
            rev.toggled.connect(self._on_steam_edit)
            for cb_ in (cb_analog, cb_ccw, cb_cw):
                cb_.currentIndexChanged.connect(self._on_steam_edit)
            knobs[side] = {'analog': rb_analog, 'digital': rb_digital, 'rev': rev,
                           'analog_combo': cb_analog, 'ccw': cb_ccw, 'cw': cb_cw}
            knob_groups.append(kg)
        krow = QHBoxLayout()
        for kg in knob_groups:
            krow.addWidget(kg)
        krow.addStretch(1)
        lay.addLayout(krow)

        self.lbl_steam = QLabel('-')
        self.lbl_steam.setFont(QFont('monospace'))
        self.lbl_steam.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_steam.setStyleSheet('color: #888;')
        lay.addWidget(QLabel('Raw block (GET 0x0e 03, 17 bytes):'))
        lay.addWidget(self.lbl_steam)

        btn_row = QHBoxLayout()
        b_apply = QPushButton('Apply changes')
        b_apply.setToolTip('Send the Steam layout block to the controller '
                           '(SET 0x0d tab 3, verified by readback)')
        b_apply.clicked.connect(lambda: self._apply_block(3))
        b_def = QPushButton('Restore defaults for this tab')
        b_def.setToolTip('Restore the default Steam/PS4 mapping for this tab (opcode 0x0f 3)')
        b_def.clicked.connect(lambda: self._restore_clicked(3))
        btn_row.addWidget(b_apply)
        btn_row.addWidget(b_def)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)
        lay.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll)

        self._btn_apply = getattr(self, '_btn_apply', {})
        self._btn_apply[3] = b_apply
        self.layout_widgets = getattr(self, 'layout_widgets', {})
        self.layout_widgets[3] = {'mode': 3, 'notice': notice, 'scroll': scroll,
                                  'btn_combos': btn_combos, 'knobs': knobs}
        self.tabs.addTab(w, 'Steam')

    def _build_tab_light(self):
        """Light Setup tab: same groups, labels and swatches as the original app,
        laid out with layouts so margins/spacing are even, rows are centred and
        the column stays centred as the window resizes."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setAlignment(Qt.AlignTop | Qt.AlignHCenter)

        page = QWidget()
        page.setMinimumWidth(760)
        page.setMaximumWidth(1000)
        page_lay = QGridLayout(page)
        page_lay.setContentsMargins(14, 12, 14, 12)
        page_lay.setHorizontalSpacing(12)
        page_lay.setVerticalSpacing(12)

        group_tips = {
            'buttons': 'Colours for the buttons (VOL-L / START / VOL-R, BT-A..D, FX-L/FX-R). Click a swatch to pick a colour.',
            'fonts': 'Colour of the text/background ("All 8 lights") behind the button labels.',
            'side': 'Colours of the side LEDs — Left/Right for solid modes, ↖↙↗↘ for gradient modes.',
            'center': 'Colours of the two center LEDs (Center1 / Center2).',
        }

        # ---- swatch buttons, each with its colour bar underneath
        self.swatches = [None] * 18
        self.swatch_bars = {}
        pairs = {}
        widths = {7: 220, 10: 72, 11: 72}   # wide "All 8 lights", wider Center1/2
        for k, grp, text in LIGHT_BUTTONS:
            b = SwatchButton(k, text)
            w = widths.get(k, 54)
            b.setFixedSize(w, 24)
            b.clicked.connect(lambda _c=False, idx=k: self._on_swatch_clicked(idx))
            bar = QLabel()
            bar.setFixedSize(210 if w > 100 else w - 16, 10)
            bar.setStyleSheet('background-color: rgb(0, 0, 0); border: 1px solid #333;')
            bar.setToolTip(f2pe.SWATCH_NAMES[k])
            b.bar = bar
            pair = QWidget()
            pv = QVBoxLayout(pair)
            pv.setContentsMargins(0, 0, 0, 0)
            pv.setSpacing(4)
            pv.addWidget(b, 0, Qt.AlignHCenter)
            pv.addWidget(bar, 0, Qt.AlignHCenter)
            pairs[k] = pair
            self.swatches[k] = b
            self.swatch_bars[k] = bar

        def hrow(keys, spacing=12):
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(spacing)
            h.addStretch(1)
            for k in keys:
                h.addWidget(pairs[k])
            h.addStretch(1)
            return row

        # buttons: three rows, centred over each other
        btn_left = QWidget()
        bl = QVBoxLayout(btn_left)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        bl.addWidget(hrow((12, 6, 13), 14))     # VOL-L  START  VOL-R
        bl.addWidget(hrow((0, 1, 2, 3), 10))    # BT-A  BT-B  BT-C  BT-D
        bl.addWidget(hrow((4, 5), 16))          # FX-L  FX-R

        fonts_left = hrow((7,))
        center_left = hrow((10, 11), 16)

        # side: a V-shaped diagram of the controller outline. Solid modes show
        # Left/Right on the bar centres; gradient modes show the 4 control
        # points at the bar ends (Left0/Left1 on '\', Right0/Right1 on '/').
        for k, tip in ((8, ' — left side bar of the V (solid)'),
                       (9, ' — right side bar of the V (solid)'),
                       (14, ' — left side bar, upper end (gradient)'),
                       (15, ' — left side bar, lower/inner end (gradient)'),
                       (16, ' — right side bar, upper end (gradient)'),
                       (17, ' — right side bar, lower/inner end (gradient)')):
            self.swatches[k].extra_tip = tip
        side_left = SideLightDiagram(self.swatches)
        self.side_diagram = side_left
        pos_grad = {14: (34, 4), 15: (101, 95), 16: (232, 4), 17: (165, 95)}
        pos_solid = {8: (68, 47), 9: (199, 47)}
        for k, (px, py) in {**pos_grad, **pos_solid}.items():
            pair = pairs[k]
            pair.setParent(side_left)
            pair.move(px, py)
            pair.show()
        self.side_solid_widgets = [pairs[8], pairs[9]]
        self.side_grad_widgets = [pairs[14], pairs[15], pairs[16], pairs[17]]

        titles = dict(LIGHT_GROUPS)
        left_by_key = {'buttons': btn_left, 'fonts': fonts_left,
                       'side': side_left, 'center': center_left}
        effect_by_key = {
            'buttons': (1, 'Light of START button effect:'),
            'fonts': (0, 'Light of fonts effect:'),
            'side': (2, 'Light of side effect:'),
            'center': (3, 'Light of center effect:'),
        }
        # 2x2 grid, balanced by row height: buttons|side on top, fonts|center below.
        cell_by_key = {'buttons': (0, 0), 'side': (0, 1),
                       'fonts': (1, 0), 'center': (1, 1)}
        combo_by_key = {}
        for key in ('buttons', 'side', 'fonts', 'center'):
            g = QGroupBox(titles[key])
            g.setToolTip(group_tips.get(key, ''))
            v = QVBoxLayout(g)
            v.setContentsMargins(12, 8, 12, 10)
            v.setSpacing(8)
            v.addWidget(left_by_key[key], 0, Qt.AlignHCenter)
            idx, text = effect_by_key[key]
            er = QHBoxLayout()
            er.setContentsMargins(0, 0, 0, 0)
            er.setSpacing(8)
            lb = QLabel(text)
            lb.setToolTip('Lighting effect for %s (opcode 0x17)' % key)
            cb = QComboBox()
            cb.addItems(f2pe.EFFECT_NAMES[idx][1])
            cb.setToolTip('Lighting effect for %s — options: %s'
                          % (key, ', '.join(f2pe.EFFECT_NAMES[idx][1])))
            cb.currentIndexChanged.connect(self._on_light_mode_edit)
            er.addWidget(lb)
            er.addWidget(cb, 1)
            v.addLayout(er)
            combo_by_key[key] = cb
            r, c = cell_by_key[key]
            page_lay.addWidget(g, r, c)
        page_lay.setColumnStretch(0, 1)
        page_lay.setColumnStretch(1, 1)

        # self.light_combos order = 0x16 byte order: 0 fonts, 1 buttons, 2 side, 3 center
        self.light_combos = [combo_by_key[k] for k in ('fonts', 'buttons', 'side', 'center')]
        self._update_side_widgets(0)   # default to solid until the device replies

        self.btn_rgb_default = QPushButton('Restore default')
        self.btn_rgb_default.setMinimumHeight(28)
        self.btn_rgb_default.setToolTip('Restore the lighting colours to the firmware defaults (opcode 0x0f 0xff)')
        self.btn_rgb_default.clicked.connect(lambda: self._restore_clicked(0xff))
        page_lay.addWidget(self.btn_rgb_default, 2, 0, 1, 2)
        page_lay.setRowStretch(3, 1)

        scroll.setWidget(page)
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.tabs.addTab(w, 'Light Setup')

    def _build_tab_firmware(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        g = QGroupBox('Firmware update (.skystar container or raw .bin)')
        gl = QGridLayout(g)
        self.ed_fw = QLineEdit()
        self.ed_fw.setToolTip('Path to a .skystar firmware container or a raw .bin image')
        b_browse = QPushButton('Browse…'); b_browse.clicked.connect(self._browse_fw)
        b_browse.setToolTip('Choose a firmware file (.skystar or .bin)')
        b_info = QPushButton('Preview (dry-run)'); b_info.clicked.connect(self._fw_preview)
        b_info.setToolTip('Inspect the firmware file offline: version, length, checksum — nothing is sent to the device')
        gl.addWidget(QLabel('File:'), 0, 0); gl.addWidget(self.ed_fw, 0, 1); gl.addWidget(b_browse, 0, 2)
        gl.addWidget(b_info, 1, 2)
        self.lbl_fw = QLabel('No file loaded. Flashing is only possible with explicit '
                             'confirmation and is refused when the device already runs the '
                             'same version unless you confirm a reflash.')
        self.lbl_fw.setWordWrap(True)
        gl.addWidget(self.lbl_fw, 1, 0, 1, 2)
        lay.addWidget(g)

        g2 = QGroupBox('Flash')
        h = QVBoxLayout(g2)
        self.fw_progress = QProgressBar(); self.fw_progress.setRange(0, 100); self.fw_progress.setValue(0)
        self.btn_flash = QPushButton('Flash firmware…')
        self.btn_flash.setToolTip('Flash the loaded firmware image to the controller (asks for confirmation; refuses same-version unless confirmed)')
        self.btn_flash.clicked.connect(self._on_flash_clicked)
        self.lbl_flash_stage = QLabel('-')
        h.addWidget(self.fw_progress); h.addWidget(self.lbl_flash_stage); h.addWidget(self.btn_flash)
        lay.addWidget(g2)
        lay.addStretch(1)
        self.tabs.addTab(w, 'Firmware')

    def _build_tab_led_lab(self):
        """LED Lab: temporary HID Support direct LED override (eAcloud only)."""
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)

        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(14, 10, 14, 0)
        self.lbl_led_mode = QLabel('Mode: not connected')
        self.lbl_led_mode.setStyleSheet('font-weight: bold; color: #888;')
        self.btn_led_switch_ea = QPushButton('Switch to eAcloud')
        self.btn_led_switch_ea.setToolTip('Switch the controller to eAcloud Layout '
                                          '(required for the HID LED endpoint)')
        self.btn_led_switch_ea.clicked.connect(self._on_led_switch_ea)
        self.btn_led_switch_ea.setVisible(False)
        mode_row.addWidget(self.lbl_led_mode)
        mode_row.addStretch(1)
        mode_row.addWidget(self.btn_led_switch_ea)
        outer.addLayout(mode_row)

        self.led_notice = QLabel()
        self.led_notice.setWordWrap(True)
        self.led_notice.setStyleSheet('color: #f0d28a; background: #3a3220; padding: 10px; '
                                      'border: 1px solid #6b5a30; border-radius: 4px;')
        self.led_notice.setText(
            'LED Lab needs the controller in <b>eAcloud Layout</b> mode: the HID '
            'Support LED endpoint exists only in the eAcloud USB descriptor. '
            'Switch mode here or with the Mode selector above; controls unlock '
            'automatically after the controller re-enumerates.')
        self.led_notice.setVisible(False)
        self.led_notice.setContentsMargins(14, 0, 14, 0)
        outer.addWidget(self.led_notice)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        page = QWidget()
        page.setMinimumWidth(780)
        page.setMaximumWidth(1000)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(10)

        intro = QLabel(
            'Temporary LED override through the eAcloud HID Support endpoint '
            '(interface 1, EP 0x03). HID Support is enabled automatically and restored '
            'when playback stops; the controller also auto-reverts to configured lighting '
            'about 3 s after reports stop. Nothing here is saved to the lighting settings.')
        intro.setWordWrap(True)
        intro.setStyleSheet('color: #aaa;')
        lay.addWidget(intro)

        eff = QGroupBox('Effect mode')
        eg = QGridLayout(eff)
        eg.setColumnStretch(1, 1)
        self.led_preset = QComboBox()
        self.led_preset.addItem('Custom settings')
        for pr in f2pe_leds.PATTERN_PRESETS:
            self.led_preset.addItem(pr['name'] + '  (recommended)')
        self.led_preset.setToolTip('Recommended starting point: sets effect mode, speed, '
                                   'duration and refresh rate in one click')
        self.led_preset.currentIndexChanged.connect(self._on_led_preset_changed)
        self.lbl_led_preset_desc = QLabel('Custom: choose an effect mode below and tune the settings.')
        self.lbl_led_preset_desc.setWordWrap(True)
        self.lbl_led_preset_desc.setStyleSheet('color: #888;')
        eg.addWidget(QLabel('Preset:'), 0, 0)
        eg.addWidget(self.led_preset, 0, 1, 1, 4)
        eg.addWidget(self.lbl_led_preset_desc, 1, 0, 1, 5)

        self.led_pattern = QComboBox()
        for key in f2pe_leds.PATTERNS:
            info = f2pe_leds.PATTERN_INFO[key]
            self.led_pattern.addItem('%s — %s' % (info['title'], key), key)
        self.led_pattern.setToolTip('Effect style to stream (use the Preset row above for '
                                    'recommended combinations)')
        self.led_pattern.currentIndexChanged.connect(self._on_led_pattern_changed)
        self.led_pattern_desc = QLabel('')
        self.led_pattern_desc.setWordWrap(True)
        self.led_pattern_desc.setStyleSheet('color: #aaa;')
        eg.addWidget(QLabel('Mode:'), 2, 0)
        eg.addWidget(self.led_pattern, 2, 1, 1, 4)
        eg.addWidget(self.led_pattern_desc, 3, 0, 1, 5)

        self.led_speed = QSlider(Qt.Orientation.Horizontal)
        self.led_speed.setRange(5, 300)
        self.led_speed.setSingleStep(5)
        self.led_speed.setPageStep(25)
        self.led_speed.setValue(100)
        self.led_speed.setToolTip('Animation speed (5–300 %; 100 % = normal, 25 % = 4× slower)')
        self.led_speed.valueChanged.connect(self._on_led_speed_changed)
        self.lbl_led_speed = QLabel('100 % (1.00×)')
        self.lbl_led_speed.setMinimumWidth(110)
        eg.addWidget(QLabel('Speed:'), 4, 0)
        eg.addWidget(self.led_speed, 4, 1, 1, 3)
        eg.addWidget(self.lbl_led_speed, 4, 4)

        self.led_seconds = QSpinBox()
        self.led_seconds.setRange(1, 600)
        self.led_seconds.setValue(10)
        self.led_seconds.setSuffix(' s')
        self.led_seconds.setToolTip('How long to keep sending reports before auto-stop')
        self.led_rate = QSpinBox()
        self.led_rate.setRange(1, 50)
        self.led_rate.setValue(10)
        self.led_rate.setSuffix(' Hz')
        self.led_rate.setToolTip('Report refresh rate: 10 Hz is smooth; 15–25 Hz suits '
                                 'fast patterns such as strobe or police')
        self.led_seconds.valueChanged.connect(self._mark_led_custom)
        self.led_rate.valueChanged.connect(self._mark_led_custom)
        eg.addWidget(QLabel('Duration:'), 5, 0)
        eg.addWidget(self.led_seconds, 5, 1)
        eg.addWidget(QLabel('Rate:'), 5, 2)
        eg.addWidget(self.led_rate, 5, 3)
        self.btn_led_play = QPushButton('▶ Play effect')
        self.btn_led_play.setToolTip('Start the selected effect (eAcloud only)')
        self.btn_led_play.clicked.connect(self._on_led_play)
        self.btn_led_stop = QPushButton('■ Stop')
        self.btn_led_stop.setEnabled(False)
        self.btn_led_stop.setToolTip('Stop playback now (HID Support is restored automatically)')
        self.btn_led_stop.clicked.connect(self._on_led_stop)
        self.lbl_led_status = QLabel('Idle')
        self.lbl_led_status.setStyleSheet('color: #888;')
        eg.addWidget(self.btn_led_play, 6, 0, 1, 2)
        eg.addWidget(self.btn_led_stop, 6, 2)
        eg.addWidget(self.lbl_led_status, 6, 3, 1, 2)
        lay.addWidget(eff)

        raw = QGroupBox('Custom raw report')
        rg = QGridLayout(raw)
        rg.setColumnStretch(1, 1)
        self.led_custom_preset = QComboBox()
        self.led_custom_preset.addItem('Custom report')
        for rp in LED_RAW_PRESETS:
            self.led_custom_preset.addItem(rp['name'])
        self.led_custom_preset.setToolTip('Quick-fill the raw report with a useful test/colour preset')
        self.led_custom_preset.currentIndexChanged.connect(self._on_led_custom_preset_changed)
        rg.addWidget(QLabel('Quick preset:'), 0, 0)
        rg.addWidget(self.led_custom_preset, 0, 1, 1, 3)
        qrow = QHBoxLayout()
        self.btn_led_all255 = QPushButton('All 255')
        self.btn_led_half = QPushButton('Half (128)')
        self.btn_led_all0 = QPushButton('All 0')
        for b, v in ((self.btn_led_all255, 255), (self.btn_led_half, 128),
                     (self.btn_led_all0, 0)):
            b.setToolTip('Set all 7 button brightness values to %d' % v)
            b.clicked.connect(lambda _c=False, val=v: self._set_led_buttons_all(val))
            qrow.addWidget(b)
        qrow.addStretch(1)
        rg.addLayout(qrow, 0, 4, 1, 4)

        rg.addWidget(QLabel('<b>Button brightness</b> (0–255, scales each configured colour):'),
                     1, 0, 1, 8)
        self.led_btn_spins = []
        for i, nm in enumerate(f2pe_leds.LED_BUTTONS):
            sp = QSpinBox()
            sp.setRange(0, 255)
            sp.setValue(255)
            sp.setToolTip('%s LED brightness scalar (0–255)' % nm)
            sp.valueChanged.connect(self._on_led_button_changed)
            row = 2 + i // 4
            col = (i % 4) * 2
            rg.addWidget(QLabel(nm), row, col)
            rg.addWidget(sp, row, col + 1)
            self.led_btn_spins.append(sp)

        rg.addWidget(QLabel('<b>Zone colours</b> (click a colour to pick RGB):'),
                     4, 0, 1, 8)
        self.led_color_btns = {}
        color_specs = [
            ('side_a', 'Side A (left)'),
            ('side_b', 'Side B (right)'),
            ('center1', 'Center1'),
            ('center2', 'Center2'),
            ('fallback', 'Side fallback'),
        ]
        colors_grid = QGridLayout()
        for i, (key, label) in enumerate(color_specs):
            btn = LedColorButton(label, (0, 0, 0), self._on_led_color_changed)
            self.led_color_btns[key] = btn
            colors_grid.addWidget(btn, i // 3, i % 3)
        rg.addLayout(colors_grid, 5, 0, 1, 8)

        self.lbl_led_preview = QLabel('-')
        self.lbl_led_preview.setFont(QFont('monospace'))
        self.lbl_led_preview.setStyleSheet('color: #888;')
        self.lbl_led_preview.setToolTip('22-byte report that will be sent to interface-1 EP 0x03')
        self.btn_led_send = QPushButton('▶ Send custom report')
        self.btn_led_send.setToolTip('Send the raw report above (eAcloud only)')
        self.btn_led_send.clicked.connect(self._on_led_send)
        rg.addWidget(QLabel('Report:'), 6, 0)
        rg.addWidget(self.lbl_led_preview, 6, 1, 1, 5)
        rg.addWidget(self.btn_led_send, 6, 6, 1, 2)
        lay.addWidget(raw)
        lay.addStretch(1)

        self._led_edit_widgets = [
            self.led_preset, self.led_pattern, self.led_speed, self.led_seconds,
            self.led_rate, self.btn_led_play,
            self.led_custom_preset, self.btn_led_all255, self.btn_led_half,
            self.btn_led_all0, *self.led_btn_spins, *self.led_color_btns.values(),
            self.btn_led_send,
        ]
        self._led_ui_loading = False
        scroll.setWidget(page)
        outer.addWidget(scroll, 1)
        self.led_lab_panel = scroll
        self._led_update_pattern_desc()
        self._update_led_preview()
        self.tabs.addTab(w, 'LED Lab')

    def _led_update_pattern_desc(self):
        key = self.led_pattern.currentData()
        info = f2pe_leds.PATTERN_INFO.get(key, {})
        self.led_pattern_desc.setText(info.get('desc', ''))

    def _led_update_speed_label(self):
        v = self.led_speed.value()
        self.lbl_led_speed.setText('%d %% (%.2f×)' % (v, v / 100.0))

    def _mark_led_custom(self, *_):
        if self._led_ui_loading:
            return
        if self.led_preset.currentIndex() != 0:
            self._led_ui_loading = True
            try:
                self.led_preset.setCurrentIndex(0)
            finally:
                self._led_ui_loading = False
        self.lbl_led_preset_desc.setText('Custom: choose an effect mode and tune the settings.')

    def _on_led_preset_changed(self, idx):
        if self._led_ui_loading:
            return
        if idx <= 0:
            self.lbl_led_preset_desc.setText(
                'Custom: choose an effect mode and tune the settings.')
            return
        pr = f2pe_leds.PATTERN_PRESETS[idx - 1]
        self._led_ui_loading = True
        try:
            ci = self.led_pattern.findData(pr['pattern'])
            if ci >= 0:
                self.led_pattern.setCurrentIndex(ci)
            self.led_speed.setValue(int(pr['speed']))
            self.led_seconds.setValue(int(pr['seconds']))
            self.led_rate.setValue(int(pr['rate']))
        finally:
            self._led_ui_loading = False
        self._led_update_pattern_desc()
        self._led_update_speed_label()
        info = f2pe_leds.PATTERN_INFO.get(pr['pattern'], {})
        self.lbl_led_preset_desc.setText(
            'Recommended: <b>%s</b> — %s' % (pr['name'], info.get('desc', '')))

    def _on_led_pattern_changed(self, *_):
        if hasattr(self, 'led_pattern_desc'):
            self._led_update_pattern_desc()
        self._mark_led_custom()

    def _on_led_speed_changed(self, *_):
        if hasattr(self, 'lbl_led_speed'):
            self._led_update_speed_label()
        self._mark_led_custom()

    def _mark_led_custom_raw(self):
        if self._led_ui_loading:
            return
        if self.led_custom_preset.currentIndex() != 0:
            self._led_ui_loading = True
            try:
                self.led_custom_preset.setCurrentIndex(0)
            finally:
                self._led_ui_loading = False

    def _on_led_custom_preset_changed(self, idx):
        if self._led_ui_loading:
            return
        if idx <= 0:
            return
        rp = LED_RAW_PRESETS[idx - 1]
        self._led_ui_loading = True
        try:
            for sp, val in zip(self.led_btn_spins, rp['buttons']):
                sp.setValue(val)
            for key in ('side_a', 'side_b', 'center1', 'center2', 'fallback'):
                self.led_color_btns[key].set_color(rp[key])
        finally:
            self._led_ui_loading = False
        self._update_led_preview()

    def _set_led_buttons_all(self, val):
        self._led_ui_loading = True
        try:
            for sp in self.led_btn_spins:
                sp.setValue(val)
        finally:
            self._led_ui_loading = False
        self._mark_led_custom_raw()
        self._update_led_preview()

    def _on_led_button_changed(self, *_):
        self._mark_led_custom_raw()
        self._update_led_preview()

    def _on_led_color_changed(self):
        self._mark_led_custom_raw()
        self._update_led_preview()

    def _led_custom_report(self):
        return f2pe_leds.build_led_report(
            buttons=tuple(sp.value() for sp in self.led_btn_spins),
            side_a=self.led_color_btns['side_a'].color,
            side_b=self.led_color_btns['side_b'].color,
            center1=self.led_color_btns['center1'].color,
            center2=self.led_color_btns['center2'].color,
            fallback=self.led_color_btns['fallback'].color,
        )

    def _update_led_preview(self, *_):
        if not hasattr(self, 'lbl_led_preview'):
            return
        try:
            rep = self._led_custom_report()
            self.lbl_led_preview.setText(rep.hex())
        except Exception as e:  # noqa
            self.lbl_led_preview.setText('invalid: %s' % e)

    def _update_led_lab_enabled(self):
        if not hasattr(self, 'led_lab_panel'):
            return
        mode = self.current_mode
        connected = bool(self.connected)
        ready = bool(connected and mode == 0)
        if not connected:
            self.lbl_led_mode.setText('Mode: not connected')
            self.lbl_led_mode.setStyleSheet('font-weight: bold; color: #888;')
        elif mode == 0:
            self.lbl_led_mode.setText('Controller mode: eAcloud — HID LED endpoint ready')
            self.lbl_led_mode.setStyleSheet('font-weight: bold; color: #4caf50;')
        elif mode is not None and 0 <= mode < len(MODE_NAMES):
            self.lbl_led_mode.setText('Controller mode: %s — LED Lab needs eAcloud'
                                      % MODE_NAMES[mode])
            self.lbl_led_mode.setStyleSheet('font-weight: bold; color: #e6a700;')
        else:
            self.lbl_led_mode.setText('Controller mode: unknown')
            self.lbl_led_mode.setStyleSheet('font-weight: bold; color: #e6a700;')
        wrong_mode = bool(connected and mode not in (None, 0))
        self.btn_led_switch_ea.setVisible(wrong_mode)
        self.btn_led_switch_ea.setEnabled(bool(wrong_mode and not self._led_playing))
        self.led_notice.setVisible(wrong_mode)
        self.led_lab_panel.setEnabled(ready)
        for wd in self._led_edit_widgets:
            wd.setEnabled(not self._led_playing)
        self.btn_led_stop.setEnabled(bool(ready and self._led_playing))

    def _on_led_switch_ea(self):
        if self._led_playing or not self.connected:
            return
        self.cb_mode.setCurrentIndex(0)
        self._on_mode_clicked()

    def _start_led_playback(self, spec, label):
        if self._led_playing or not self.connected:
            return
        if self.current_mode != 0:
            QMessageBox.warning(self, 'LED Lab', 'LED Lab requires eAcloud mode.')
            return
        stop = threading.Event()
        self._led_stop = stop
        self._led_playing = True
        spec = dict(spec)
        spec['stop'] = stop
        self._update_led_lab_enabled()
        self.lbl_led_status.setText('Starting %s…' % label)
        self.lbl_led_status.setStyleSheet('color: #aaa;')
        self.log_line('LED Lab: start %s' % label)
        self._submit('led_play', spec, cb=self._on_led_play_done)

    def _on_led_play(self):
        if self._led_playing:
            return
        pattern = self.led_pattern.currentData()
        speed = self.led_speed.value() / 100.0
        title = f2pe_leds.PATTERN_INFO.get(pattern, {}).get('title', pattern)
        self._start_led_playback(
            {'kind': 'pattern', 'pattern': pattern, 'speed': speed,
             'seconds': self.led_seconds.value(), 'rate': self.led_rate.value()},
            'effect %s' % title)

    def _on_led_send(self):
        if self._led_playing:
            return
        try:
            rep = self._led_custom_report()
        except Exception as e:  # noqa
            QMessageBox.warning(self, 'LED Lab', str(e))
            return
        self._start_led_playback(
            {'kind': 'raw', 'report': rep,
             'seconds': self.led_seconds.value(), 'rate': self.led_rate.value()},
            'custom report')

    def _on_led_stop(self):
        if self._led_stop is not None:
            self._led_stop.set()
            self.lbl_led_status.setText('Stopping…')
            self.btn_led_stop.setEnabled(False)

    def _on_led_play_done(self, res):
        self._led_playing = False
        self._led_stop = None
        self._update_led_lab_enabled()
        if isinstance(res, dict):
            self.lbl_led_status.setText(
                'Done — %d report(s), %.1f s%s (HID Support restored)' %
                (res.get('sent', 0), res.get('elapsed', 0.0),
                 ', stopped early' if res.get('stopped') else ''))
            self.lbl_led_status.setStyleSheet('color: #4caf50;')
            self.log_line('LED Lab: done, sent %d report(s) in %.2f s (HID Support restored)'
                          % (res.get('sent', 0), res.get('elapsed', 0.0)))

    # ---------- worker plumbing
    def _submit(self, name, *args, cb=None, silent=False, **kw):
        rid = self.worker.submit(name, cb, *args, **kw)
        if silent:
            self._silent.add(rid)
        return rid

    def _on_done(self, rid, res):
        self._silent.discard(rid)
        cb = self.worker._cbs.pop(rid, None)
        if cb:
            cb(res)

    def _on_failed(self, rid, msg):
        silent = rid in self._silent
        self._silent.discard(rid)
        cb = self.worker._cbs.pop(rid, None)
        self.log_line('ERROR: ' + msg)
        if self._led_playing:
            self._led_playing = False
            self._led_stop = None
            if hasattr(self, 'lbl_led_status'):
                self.lbl_led_status.setText('Error — see log')
                self.lbl_led_status.setStyleSheet('color: #e05a5a;')
            self._update_led_lab_enabled()
        if self._reconnecting:
            self._reconnecting = False
        if self.flashing:
            self._flash_finished(False, msg)
        if not silent:
            QMessageBox.warning(self, 'F2PE', msg)
        if cb is None and self.state is None:
            self._set_status('Not connected — ' + msg, '#e05a5a')
            self._set_connected(False)

    def _set_connected(self, enabled):
        self.connected = enabled
        self.tabs.setEnabled(enabled)
        self.globe_panel.setEnabled(enabled)
        self.cb_mode.setEnabled(enabled)
        self.btn_mode.setEnabled(enabled)
        self.btn_read.setEnabled(True)  # always allow a manual retry
        self._update_led_lab_enabled()

    def _update_mode_gating(self, mode):
        """Enable only the gameplay tab matching the controller's current mode.
        Lighting, Globe setup and Firmware stay enabled; disabled gameplay tabs
        show a notice explaining why."""
        for info in self.layout_widgets.values():
            on = (mode == info['mode'])
            info['scroll'].setVisible(on)
            info['notice'].setVisible(not on)
            if not on:
                info['notice'].setText(MODE_TAB_NOTICES[info['mode']])

    def _poll_detect(self):
        """Periodically watch the USB bus: auto-connect on plug-in, disable the
        UI on unplug, and re-read when the controller changes mode."""
        if self.flashing or self._reconnecting or self._led_playing:
            return
        try:
            path, vid, pid, product = f2pe.find_vendor_hidraw_info()
        except Exception:
            path = None
        if path:
            if not self.connected:
                self._set_status('Controller detected — connecting…', '#e6a700')
                self._submit('read_all', cb=self._on_bundle, silent=True)
            else:
                # device already open: detect a mode/identity change and re-read
                w = self.worker
                if (vid, pid) != (w.vid, w.pid):
                    self._set_status('Controller changed mode — re-reading…', '#e6a700')
                    self._submit('read_all', cb=self._on_bundle, silent=True)
        else:
            if self.connected:
                self._set_status('Not connected — waiting for controller…', '#e05a5a')
                self._set_connected(False)
                self._submit('close', silent=True)

    def log_line(self, text):
        self.log.appendPlainText(time.strftime('%H:%M:%S ') + text)

    # ---------- read / populate
    def _schedule_read_all(self):
        self._set_status('Reading device…', '#e6a700')
        self._submit('read_all', cb=self._on_bundle)

    def _on_bundle(self, b):
        if not isinstance(b, dict):
            return
        self._set_connected(True)
        self.version = b.get('version')
        mode = b.get('mode')
        vid, pid = b.get('vid'), b.get('pid')
        if vid is not None and pid is not None:
            idtxt = '  %04X:%04X' % (vid, pid)
        else:
            idtxt = ''
        mode_name = MODE_NAMES[mode] if mode is not None else 'unknown mode'
        self._set_status('Connected: %s   %s   (%s%s)' % (self.version, b.get('path'), mode_name, idtxt), '#4caf50')
        self._populate_state(b['state'])
        self._populate_bulb_time(b['v15'])
        self._populate_blocks(b['blocks'])
        self._populate_lighting(b['lighting'])
        self._populate_light_mode(b['lighting_mode'])
        self.lbl_0b.setText(b['b0b'].hex() or '-')
        self.lbl_15.setText(b['v15'].hex() or '-')
        self.lbl_18.setText(b['v18'].hex() or '-')
        if mode is not None and 0 <= mode < len(f2pe.MODE_NAMES):
            self.cb_mode.setCurrentIndex(mode)
        self.current_mode = mode
        self._update_mode_gating(mode)
        self._update_led_lab_enabled()
        self.log_line('read all: version=%s state=%s  mode=%s%s'
                      % (self.version, b['state'].hex(), mode_name, idtxt))
        if b.get('reconnected') is False:
            self._set_status('Device did not re-enumerate yet — press "Read all" to retry', '#e6a700')

    def _populate_state(self, raw):
        st = f2pe.parse_state(raw)
        if st is None:
            return
        self.loading = True
        try:
            self.state = st
            self.cb_bulbs.setChecked(bool(st['bulbs']))
            self.sp_bright.setValue(st['brightness'])
            self.cb_hid.setChecked(bool(st['hid_support']))
            self.sp_deb.setValue(st['debounce'])
            self.cb_rev.setCurrentIndex(st['reverse_delay'])
            self.cb_sens.setCurrentIndex(min(st['sensitivity'], self.cb_sens.count() - 1))
            self.cb_kd.setCurrentIndex(st.get('knob_debounce', st['kb_debounce']))
            self.sp_hold.setValue(st['keyboard_hold'])
            self.cb_anti.setChecked(bool(st['anti_touch']))
        finally:
            self.loading = False

    def _state_from_widgets(self):
        return {
            'bulbs': 1 if self.cb_bulbs.isChecked() else 0,
            'brightness': self.sp_bright.value(),
            'reverse_delay': self.cb_rev.currentIndex(),
            'hid_support': 1 if self.cb_hid.isChecked() else 0,
            'debounce': self.sp_deb.value(),
            'steam_reverse_delay': self.state['steam_reverse_delay'] if self.state else 0,
            'keyboard_hold': self.sp_hold.value(),
            'steam_hold': self.state['steam_hold'] if self.state else 200,
            'sensitivity': self.cb_sens.currentIndex(),
            'knob_debounce': self.cb_kd.currentIndex(),
            'kb_debounce': self.cb_kd.currentIndex(),
            'anti_touch': 1 if self.cb_anti.isChecked() else 0,
        }

    def _on_state_edit(self, *_):
        if self.loading or self.state is None:
            return
        d = self._state_from_widgets()
        if all(d[k] == self.state[k] for k in d):
            return
        self._submit('set_state', d, cb=self._on_state_set)

    def _populate_bulb_time(self, raw):
        ms = f2pe.parse_edit(raw)
        if ms is None:
            return
        self.loading = True
        try:
            self.bulb_time = ms
            self.sp_bulb_time.setValue(min(max(ms, self.sp_bulb_time.minimum()),
                                            self.sp_bulb_time.maximum()))
        finally:
            self.loading = False

    def _on_bulbs_toggled(self, *_):
        # time spinbox accepts input only while the effect itself is enabled
        self.sp_bulb_time.setEnabled(self.cb_bulbs.isChecked())

    def _on_bulb_time_edit(self, *_):
        if self.loading or self.bulb_time is None:
            return
        ms = self.sp_bulb_time.value()
        if ms == self.bulb_time:
            return
        self._submit('set_edit', ms, cb=self._on_edit_set)

    def _on_edit_set(self, res):
        ms = res.get('value')
        self.log_line('0x14 SET %s -> ack, readback %s (%s ms)'
                      % (res['sent'].hex(), res['reply'].hex(), ms if ms is not None else '?'))
        if ms is None:
            self._set_status('Bulbs Effect time: unexpected 0x15 readback %s' % res['reply'].hex(),
                            '#e6a700')
        else:
            self._populate_bulb_time(res['reply'])

    def _on_state_set(self, res):
        self.log_line('0x06 SET %s -> ack, readback %s' % (res['sent'].hex(), res['state'].hex()))
        self._populate_state(res['state'])

    def _populate_blocks(self, blocks):
        self.blocks = {}
        for tab in (1, 2, 3):
            raw = blocks.get(tab)
            if raw:
                try:
                    self.blocks[tab] = f2pe.parse_block(raw)
                except Exception as e:  # noqa
                    self.log_line('block %d parse error: %s' % (tab, e))
        for tab in (1, 2):
            wd = self.layout_widgets[tab]
            if tab not in self.blocks:
                continue
            t, A, C, B = self.blocks[tab]
            names = BUTTONS_TAB1 if tab == 1 else BUTTONS_TAB2
            self.loading = True
            try:
                for i in range(len(names)):
                    rowspins = wd['spins'][i]
                    codes = [A[i], C[3 * i], C[3 * i + 1], C[3 * i + 2] if 3 * i + 2 < len(C) else (B or 0)]
                    if tab == 2 and 3 * i + 2 >= len(C):
                        codes[3] = B or 0
                    for cb, code in zip(rowspins, codes):
                        self._set_key_code(cb, code)
                if tab == 1 and wd['knobs']:
                    axl, revl, axr, revr = wd['knobs']
                    axl.setCurrentIndex(A[7] & 1)
                    revl.setChecked(bool(A[8] & 1))
                    axr.setCurrentIndex(A[9] & 1)
                    revr.setChecked(bool(A[10] & 1))
                tail = 'A[11..15]=%s  token(C[21..31]+B)=%s' % (
                    A[11:16].hex(), (C[21:32] + bytes([B or 0])).hex() if C else '-')
                wd['fwown'].setText(tail)
                for rowspins, pv in zip(wd['spins'], self._preview_lbls.get(tab, [])):
                    self._refresh_row_preview(pv, rowspins)
                self._clear_dirty(tab)
            finally:
                self.loading = False
        raw3 = blocks.get(3)
        if raw3:
            self._populate_steam(raw3)

    def _populate_steam(self, raw):
        """Fill the Steam tab controls from a GET 0x0e 03 reply (17 bytes)."""
        if 3 not in self.layout_widgets:
            return
        try:
            t, A, C, B = f2pe.parse_block(raw)
        except Exception:
            self.lbl_steam.setText('unparseable: ' + raw.hex())
            return
        wd = self.layout_widgets[3]
        self.loading = True
        try:
            for i, cb in enumerate(wd['btn_combos']):
                self._set_combo_index(cb, A[i], 'A3[%d]' % i)
            for side, base in (('left', 7), ('right', 11)):
                kw = wd['knobs'][side]
                digital = bool(A[base] & 1)
                kw['digital'].setChecked(digital)
                kw['analog'].setChecked(not digital)
                kw['rev'].setChecked(bool(A[base + 1] & 1))
                if digital:
                    self._set_combo_index(kw['ccw'], A[base + 2], 'A3[%d]' % (base + 2))
                    self._set_combo_index(kw['cw'], A[base + 3], 'A3[%d]' % (base + 3))
                else:
                    ai = A[base + 2] - 0x1e
                    self._set_combo_index(kw['analog_combo'], ai, 'A3[%d]-0x1e' % (base + 2))
            self.lbl_steam.setText(raw.hex())
            self._clear_dirty(3)
        finally:
            self.loading = False

    def _set_combo_index(self, cb, idx, what):
        """Set a combo index, clamping + logging out-of-range device values."""
        if idx < 0 or idx >= cb.count():
            self.log_line('steam: %s value %d (0x%02x) out of range 0..%d — clamped'
                          % (what, idx, idx & 0xff, cb.count() - 1))
            idx = max(0, min(cb.count() - 1, idx))
        cb.setCurrentIndex(idx)

    def _on_steam_edit(self, *_):
        if not self.loading:
            self._mark_dirty(3)

    def _apply_steam_block(self):
        if 3 not in self.blocks:
            return
        t, A_old, C_old, B_old = self.blocks[3]
        wd = self.layout_widgets[3]
        A = bytearray(A_old)
        for i, cb in enumerate(wd['btn_combos']):
            A[i] = cb.currentIndex()
        for side, base in (('left', 7), ('right', 11)):
            kw = wd['knobs'][side]
            digital = kw['digital'].isChecked()
            A[base] = 1 if digital else 0
            A[base + 1] = 1 if kw['rev'].isChecked() else 0
            if digital:
                A[base + 2] = kw['ccw'].currentIndex()
                A[base + 3] = kw['cw'].currentIndex()
            else:
                ai = (kw['analog_combo'].currentIndex() + 0x1e) & 0xff
                A[base + 2] = ai
                A[base + 3] = ai
        self._submit('set_block', 3, bytes(A), b'', None, cb=self._on_block_set)

    def _apply_block(self, tab):
        if self.state is None or tab not in self.blocks:
            return
        if tab == 3:
            self._apply_steam_block()
            return
        t, A_old, C_old, B_old = self.blocks[tab]
        wd = self.layout_widgets[tab]
        names = BUTTONS_TAB1 if tab == 1 else BUTTONS_TAB2
        A = bytearray(A_old)
        C = bytearray(C_old)
        B = B_old
        for i in range(len(names)):
            rowspins = wd['spins'][i]
            codes = [(self._key_code(sp) or 0) & 0xff for sp in rowspins]
            A[i] = codes[0]
            for k in range(3):
                pos = 3 * i + k
                if pos < 32:
                    C[pos] = codes[k + 1]
                else:
                    B = codes[k + 1]
        if tab == 1 and wd['knobs']:
            axl, revl, axr, revr = wd['knobs']
            A[7] = axl.currentIndex(); A[8] = 1 if revl.isChecked() else 0
            A[9] = axr.currentIndex(); A[10] = 1 if revr.isChecked() else 0
        try:
            payload = f2pe.build_block(tab, bytes(A), bytes(C), B)
        except Exception as e:  # noqa
            QMessageBox.warning(self, 'F2PE', str(e))
            return
        self._submit('set_block', tab, bytes(A), bytes(C), B, cb=self._on_block_set)

    def _on_block_set(self, res):
        self.log_line('0x0d SET (tab %d) %s' % (res['tab'], res['sent'].hex()))
        self.blocks[res['tab']] = f2pe.parse_block(res['block'])
        self._populate_blocks({res['tab']: res['block']})
        self.log_line('  readback %s' % res['block'].hex())

    def _populate_lighting(self, tables):
        self.lighting = []
        for raw in tables:
            try:
                sub, fl = f2pe.parse_lighting(raw)
            except Exception:
                fl = [0.0] * 12
            self.lighting.append(fl)
        for k, b in enumerate(self.swatches):
            sub, g = divmod(k, 4)
            fl = self.lighting[sub]
            if 3 * g + 2 < len(fl):
                b.set_hsv(fl[3 * g], fl[3 * g + 1], fl[3 * g + 2])
        self.side_diagram.update()

    def _populate_light_mode(self, raw):
        if len(raw) != 4:
            return
        self.loading = True
        try:
            self.lighting_mode = raw
            for i, cb in enumerate(self.light_combos):
                cb.setCurrentIndex(min(raw[i], cb.count() - 1))
        finally:
            self.loading = False
        self._update_side_widgets(raw[2])

    def _update_side_widgets(self, side_idx):
        """Show Left/Right for solid side modes (0,1), the four gradient-direction
        buttons for gradient modes (2,3). Only the active set is laid out."""
        solid = side_idx < 2
        for wd in self.side_solid_widgets:
            wd.setVisible(solid)
        for wd in self.side_grad_widgets:
            wd.setVisible(not solid)
        self.side_diagram.set_gradient(not solid)

    def _on_light_mode_edit(self, *_):
        if self.loading or self.lighting_mode is None:
            return
        new = bytes(cb.currentIndex() for cb in self.light_combos)
        if new == self.lighting_mode:
            return
        self._submit('set_lighting_mode', new, cb=self._on_light_mode_set)

    def _on_light_mode_set(self, res):
        rb = res['mode']
        self.log_line('0x17 SET %s -> readback %s %s' % (
            res['sent'].hex(), rb.hex(), 'OK' if rb == res['sent'] else 'MISMATCH'))
        if len(rb) == 4:
            self._populate_light_mode(rb)

    def _on_swatch_clicked(self, idx):
        if self.lighting_mode is None or not self.lighting:
            return
        sub, g = divmod(idx, 4)
        fl = self.lighting[sub]
        H, S, V = fl[3 * g], fl[3 * g + 1], fl[3 * g + 2]
        cur = QColor.fromHsvF(max(0.0, min(1.0, (H + 1.0) / 360.0)),
                              max(0.0, min(1.0, S)), max(0.0, min(1.0, V)))
        col = QColorDialog.getColor(cur, self, 'Colour: %s' % f2pe.SWATCH_NAMES[idx])
        if not col.isValid():
            return
        h, s, v = colorsys.rgb_to_hsv(col.redF(), col.greenF(), col.blueF())
        new = list(fl)
        new[3 * g], new[3 * g + 1], new[3 * g + 2] = h * 360.0, s, v
        self._submit('set_lighting', sub, new, cb=self._on_lighting_set)

    def _on_lighting_set(self, res):
        sub = res['sub']
        self.log_line('0x11 SET sub %d %s' % (sub, res['sent'].hex()))
        self.lighting[sub] = f2pe.parse_lighting(res['table'])[1]
        for k in range(sub * 4, min(sub * 4 + 4, 18)):
            g = k - sub * 4
            fl = self.lighting[sub]
            self.swatches[k].set_hsv(fl[3 * g], fl[3 * g + 1], fl[3 * g + 2])
        self.side_diagram.update()

    # ---------- mode switch / restore
    def _on_mode_clicked(self):
        val = self.cb_mode.currentIndex()
        if QMessageBox.question(self, 'Switch layout mode',
                                'Send mode switch "%s" (0x0c %02x)?\n\n'
                                'The controller reboots and re-enumerates under a new '
                                'VID:PID (e.g. 0E8F:1224 for Keyboard & Mouse). This tool '
                                'will reconnect automatically.' % (MODE_NAMES[val], val),
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                                ) != QMessageBox.StandardButton.Yes:
            return
        self.log_line('0x0c SET %02x (%s) — waiting for re-enumeration…' % (val, MODE_NAMES[val]))
        self._reconnecting = True
        self._submit('set_mode', val, cb=self._on_mode_done)

    def _on_mode_done(self, b):
        self._reconnecting = False
        if isinstance(b, dict) and b.get('reconnected'):
            self._on_bundle(b)
            req = b.get('requested')
            got = b.get('mode')
            if got in MODE_TAB_INDEX:
                self.tabs.setCurrentIndex(MODE_TAB_INDEX[got])
            if req is not None:
                rn = MODE_NAMES[req] if 0 <= req < len(MODE_NAMES) else '?'
                self.log_line('mode switch requested -> %s; now in %s' % (rn, MODE_NAMES[got] if got is not None else 'unknown'))
        elif isinstance(b, dict):
            req = b.get('requested', 0)
            self._set_status('Mode %s sent; controller not re-enumerated with a vendor channel yet'
                             % (MODE_NAMES[req] if 0 <= req < len(MODE_NAMES) else '?'), '#e6a700')
            self.log_line(self.status.text())

    def _restore_clicked(self, val):
        name = {0xff: 'lighting defaults', 1: 'Keyboard & Mouse defaults',
                2: 'Keyboard-only defaults', 3: 'Steam defaults'}.get(val, str(val))
        if QMessageBox.question(self, 'Restore defaults',
                                'Send restore-defaults (0x0f %02x) for %s?\n'
                                'This overwrites the current settings for that tab.' % (val, name),
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                                ) != QMessageBox.StandardButton.Yes:
            return
        self.log_line('0x0f SET %02x (%s)' % (val, name))
        self._submit('restore', val, cb=self._on_bundle)

    # ---------- firmware
    def _browse_fw(self):
        path, _ = QFileDialog.getOpenFileName(
            self, 'Select firmware', os.getcwd(),
            'Firmware (*.skystar *.bin *.cyacd2);;All files (*)')
        if path:
            self.ed_fw.setText(path)
            self._fw_preview()

    def _fw_preview(self):
        path = self.ed_fw.text().strip()
        if not path:
            return
        self.lbl_fw.setText('Decrypting container… (pure-python AES takes ~12 s)')
        self._submit('firmware_info', path, cb=self._on_fw_info)

    def _on_fw_info(self, r):
        info = r['info']
        self.fw_info = r
        txt = ('Version: %s\nbin_len: %d   frames: %d   checksum: 0x%02x\nsample frames:\n  %s'
               % (info.get('Version'), r['len'], r['frames'], r['checksum'],
                  '\n  '.join(r['sample'])))
        self.lbl_fw.setText(txt)
        return txt

    def _on_flash_clicked(self):
        path = self.ed_fw.text().strip()
        if not path:
            return
        if self.version is None:
            QMessageBox.warning(self, 'F2PE', 'Device not connected')
            return
        self.btn_flash.setEnabled(False)
        self.lbl_flash_stage.setText('Decrypting firmware container…')
        self._submit('firmware_info', path, cb=lambda r: self._confirm_flash(path, r))

    def _confirm_flash(self, path, r):
        self.btn_flash.setEnabled(True)
        self.lbl_flash_stage.setText('-')
        if not isinstance(r, dict):
            return
        info = r['info']
        ver = info.get('Version')
        msg = ('Flash "%s" (%d bytes, %d frames) to the controller?\n\n'
               'Device version: %s\nFile version:   %s\n\n'
               'Do not disconnect the controller during the transfer.' %
               (os.path.basename(path), r['len'], r['frames'], self.version, ver))
        if ver == self.version:
            msg += '\n\nThe device already runs this version — a reflash will be performed.'
        if QMessageBox.question(self, 'Confirm firmware flash', msg,
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                                ) != QMessageBox.StandardButton.Yes:
            return
        self.flashing = True
        self.btn_flash.setEnabled(False)
        self.fw_progress.setValue(0)
        self.lbl_flash_stage.setText('Flashing…')
        self.log_line('FLASH started: %s (%d frames)' % (path, r['frames']))
        self._submit('flash', path, True, cb=self._on_flash_done)

    def _on_flash_progress(self, i, total, kind):
        self.fw_progress.setValue(int(i * 100 / max(1, total)))
        self.lbl_flash_stage.setText('%d / %d (%s)' % (i, total, kind))

    def _on_flash_done(self, b):
        self.flashing = False
        self.btn_flash.setEnabled(True)
        if isinstance(b, dict) and b.get('reconnected'):
            self.fw_progress.setValue(100)
            self.lbl_flash_stage.setText('Done — device rebooted')
            self.log_line('FLASH complete; device reconnected, version=%s' % b.get('version'))
            self._on_bundle(b)
        else:
            self._flash_finished(False, 'device did not re-enumerate after flash; '
                                        'unplug/replug and press "Read all"')

    def _flash_finished(self, ok, msg):
        self.flashing = False
        self.btn_flash.setEnabled(True)
        self.lbl_flash_stage.setText(('Done' if ok else 'FAILED: ' + msg))

    def closeEvent(self, ev):
        if self._led_stop is not None:
            self._led_stop.set()
        self.worker.shutdown()
        self.worker.wait(3000)
        super().closeEvent(ev)


def _icon_path():
    """Locate the bundled window icon (source tree or PyInstaller bundle)."""
    base = getattr(sys, '_MEIPASS', None)
    cands = [os.path.join(os.path.dirname(os.path.abspath(__file__)), 'icon.png')]
    if base:
        cands += [os.path.join(base, 'f2pe', 'icon.png'),
                  os.path.join(base, 'icon.png')]
    for p in cands:
        if os.path.exists(p):
            return p
    return None


def main():
    app = QApplication(sys.argv)
    app.setApplicationName('f2pe-gui')
    app.setDesktopFileName('f2pe-gui')
    icon = _icon_path()
    if icon:
        app.setWindowIcon(QIcon(icon))
    app.setStyle(_FastTooltipStyle())
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
