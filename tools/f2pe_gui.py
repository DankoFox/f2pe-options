#!/usr/bin/env python3
"""Compatibility shim: ``python3 tools/f2pe_gui.py`` runs the packaged GUI.

The implementation now lives in the installable ``f2pe`` package (``f2pe/gui.py``).
Needs PySide6 (``pip install "f2pe-options[gui]"``).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from f2pe.gui import *  # noqa: F401,F403,E402
from f2pe.gui import main  # noqa: F401,E402

if __name__ == '__main__':
    main()
