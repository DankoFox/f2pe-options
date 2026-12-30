# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: standalone ``f2pe-gui`` (Qt6/PySide6, directory bundle)."""
import os
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

# Only QtCore / QtGui / QtWidgets are used; drop the rest of PySide6 to keep
# the bundle small (the PySide6 hook otherwise pulls in much of Qt).
EXCLUDES = [
    'PyQt5', 'PyQt6', 'tkinter',
    'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuickControls2',
    'PySide6.QtQuickWidgets', 'PySide6.QtQuick3D',
    'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.Qt3DInput',
    'PySide6.Qt3DLogic', 'PySide6.Qt3DAnimation', 'PySide6.Qt3DExtras',
    'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets',
    'PySide6.QtWebEngineQuick', 'PySide6.QtWebChannel',
    'PySide6.QtWebSockets',
    'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets',
    'PySide6.QtSql', 'PySide6.QtTest', 'PySide6.QtDesigner', 'PySide6.QtHelp',
    'PySide6.QtPdf', 'PySide6.QtPdfWidgets',
    'PySide6.QtOpenGL', 'PySide6.QtOpenGLWidgets',
    'PySide6.QtSvg', 'PySide6.QtSvgWidgets', 'PySide6.QtXml',
    'PySide6.QtNetwork', 'PySide6.QtDBus', 'PySide6.QtConcurrent',
    'PySide6.QtPrintSupport', 'PySide6.QtSensors', 'PySide6.QtSerialPort',
    'PySide6.QtPositioning', 'PySide6.QtBluetooth', 'PySide6.QtNfc',
    'PySide6.QtCharts', 'PySide6.QtDataVisualization', 'PySide6.QtGraphs',
    'PySide6.QtHttpServer', 'PySide6.QtSpatialAudio',
    'PySide6.QtTextToSpeech', 'PySide6.QtUiTools', 'PySide6.QtScxml',
    'PySide6.QtStateMachine', 'PySide6.QtRemoteObjects',
    'PySide6.QtLocalClientBus',
]

a = Analysis(
    [str(ROOT / 'packaging' / 'entry_gui.py')],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ROOT / 'f2pe' / 'icon.png'), 'f2pe')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)
# Do not bundle libexpat: Qt loads the system libfontconfig, and on newer
# distros (e.g. Arch) system fontconfig requires a newer libexpat ABI than
# the Ubuntu 22.04 build box ships. Every desktop distro has libexpat anyway.
a.binaries = [entry for entry in a.binaries
              if os.path.basename(entry[0]) != 'libexpat.so.1']

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='f2pe-gui',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='f2pe-gui',
)
