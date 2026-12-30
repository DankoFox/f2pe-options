#!/usr/bin/env python3
"""Compatibility shim: ``import aes`` in tools/*.py resolves to ``f2pe.aes``."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from f2pe.aes import *  # noqa: F401,F403,E402
from f2pe.aes import (decrypt_block, ecb_decrypt, ecb_encrypt,  # noqa: F401,E402
                      encrypt_block, expand_key)
