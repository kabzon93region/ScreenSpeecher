"""Russian stress-mark support for the Python 3.13 prototype.

The application originally used ``russian-text-stresser`` from a pinned
GitHub URL.  That project declares ``Requires-Python: <3.11`` and pins
spaCy 3.4 / pydantic 1.x, so it cannot be installed on a supported Python.
This prototype swaps it for the actively maintained RUAccent package (ONNX
Runtime, CPU) while keeping the same ``stress_text`` interface.

RUAccent emits the ``+`` stress marker already understood by Silero TTS, so
``TextProcessor.add_stress_plus`` leaves its output intact.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from loguru import logger

RUACCENT_MODEL = "small"
RUACCENT_THREADS = 4


class RuAccentStresser:
    """Adapter exposing the old ``stress_text`` interface over RUAccent."""

    def __init__(self, accentizer: Any) -> None:
        self._accentizer = accentizer

    def stress_text(self, text: str) -> str:
        if not text:
            return text
        return self._accentizer.process_all(text)


def ruaccent_workdir() -> Path:
    configured = os.environ.get("SCREENSPEECHER_RUACCENT_DIR")
    if configured:
        return Path(configured)
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / ".screenspeecher"
    return base / "ScreenSpeecher" / "ruaccent"


def _env_choice(name: str, default: str) -> str:
    value = os.environ.get(name, default).strip()
    return value or default


def load_ruaccent_stresser() -> RuAccentStresser:
    """Lazily import RUAccent and load the selected v2 model tier."""
    from ruaccent import RUAccent

    model = _env_choice("SCREENSPEECHER_RUACCENT_MODEL", RUACCENT_MODEL)
    threads_raw = _env_choice("SCREENSPEECHER_RUACCENT_THREADS", str(RUACCENT_THREADS))
    try:
        threads = max(1, int(threads_raw))
    except ValueError:
        logger.warning("Invalid SCREENSPEECHER_RUACCENT_THREADS={!r}; using {}",
                       threads_raw, RUACCENT_THREADS)
        threads = RUACCENT_THREADS
    workdir = ruaccent_workdir()
    workdir.mkdir(parents=True, exist_ok=True)
    logger.info("Loading RUAccent: model={} threads={} dir={}", model, threads, workdir)
    accentizer = RUAccent()
    accentizer.load(
        model=model,
        use_dictionary=False,
        threads=threads,
        workdir=str(workdir),
    )
    logger.info("RUAccent loaded: model={}", model)
    return RuAccentStresser(accentizer)


__all__ = [
    "RUACCENT_MODEL",
    "RUACCENT_THREADS",
    "RuAccentStresser",
    "load_ruaccent_stresser",
    "ruaccent_workdir",
]
