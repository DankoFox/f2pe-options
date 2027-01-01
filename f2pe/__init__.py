"""F2PE Options — native Linux config/lighting/firmware tool for the Gamo2
FAUCETWO Portable controller.

Protocol reference: ``docs/protocol.md`` in the source repository.
Python API: everything from :mod:`f2pe.core` (frames, crypto, parsers,
``Device``, the CLI ``main``) is re-exported here.
"""
from .core import *  # noqa: F401,F403
from .core import main  # noqa: F401

__version__ = '0.2.0'
