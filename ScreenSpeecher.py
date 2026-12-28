"""Entry point for ScreenSpeecher.

The application lives in the :mod:`screenspeecher` package.  This thin module
keeps the historical ``python ScreenSpeecher.py`` launch command working.
"""
from __future__ import annotations

from screenspeecher.app import main


if __name__ == "__main__":
    raise SystemExit(main())
