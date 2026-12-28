"""Entry point for ScreenSpeecher.

The application lives in the :mod:`screenspeecher` package.  This thin module
keeps the historical ``python ScreenSpeecher.py`` launch command working.
"""
from __future__ import annotations

import sys

from screenspeecher.app import main


if __name__ == "__main__":
    if "--self-test" in sys.argv[1:]:
        from screenspeecher.selftest import main as self_test_main

        raise SystemExit(self_test_main(sys.argv[1:]))
    raise SystemExit(main())
