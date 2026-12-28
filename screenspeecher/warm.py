"""Preload the RUAccent stress model used by the application.

Install.ps1 runs this during setup so the first capture does not need network
access and the model download is visible in the installation log.
"""
from __future__ import annotations

import time

from loguru import logger

from screenspeecher.stresser import load_ruaccent_stresser, ruaccent_workdir


def main() -> int:
    workdir = ruaccent_workdir()
    logger.info("Preloading RUAccent stress model into {}", workdir)
    started = time.perf_counter()
    try:
        stresser = load_ruaccent_stresser()
        sample = stresser.stress_text("Все уже давно спали.")
    except Exception:
        logger.exception("RUAccent stress model could not be loaded")
        return 1
    logger.info(
        "RUAccent stress model ready in {:.2f}s; sample={}",
        time.perf_counter() - started,
        sample,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
