#!/usr/bin/env python3
"""Compatibility shim: ``python3 tools/f2pe.py ...`` runs the packaged CLI.

The implementation now lives in the installable ``f2pe`` package (``f2pe/core.py``).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from f2pe.core import *  # noqa: F401,F403,E402
from f2pe.core import main  # noqa: F401,E402

if __name__ == '__main__':
    main()
