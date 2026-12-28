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
import re
from pathlib import Path
from typing import Any, Optional

from loguru import logger
from pymorphy3 import MorphAnalyzer

from screenspeecher.config import IS_FROZEN, PROJECT_ROOT

RUACCENT_MODEL = "small"
RUACCENT_THREADS = 4

# RUAccent's homograph model reads a bare "все" before an adverb + a plural
# verb too often as "всё" (e.g. "и все уже давно спали").  Before calling it we
# pin only those occurrences that look unmistakably plural: nothing but
# adverbs up to an indicative plural intransitive verb.  RUAccent never
# touches a word that already contains "+", so the marker survives.
_VSE_RE = re.compile(r"(?<![А-Яа-яЁё-])[Вв][Сс][Ее](?![А-Яа-яЁё-])")
_CLAUSE_END_RE = re.compile(r"[.,;:!?…–—\n()]")
_WORD_RE = re.compile(r"[А-Яа-яЁё]+")
_VSE_MAX_WORDS = 8
_VSE_BLOCKING_ADVERBS = frozenset(
    {"ещё", "еще", "равно", "больше", "меньше", "лучше", "хуже"}
)
_MORPH: Optional[MorphAnalyzer] = None


def _morph_analyzer() -> MorphAnalyzer:
    global _MORPH
    if _MORPH is None:
        _MORPH = MorphAnalyzer()
    return _MORPH


def _is_plural_intransitive_verb(word: str) -> bool:
    """Return True for an indicative plural intransitive verb.

    Imperative homographs such as "пришли!" are ignored: they have no
    past/present/future tag.  A word with both plural and singular indicative
    readings is left to RUAccent.
    """
    parses = _morph_analyzer().parse(word)
    indicative = [
        item for item in parses
        if item.tag.POS == "VERB"
        and "impr" not in item.tag
        and any(tag in item.tag for tag in ("past", "pres", "futr"))
    ]
    if not indicative:
        return False
    plural = [item for item in indicative if "plur" in item.tag]
    singular = [item for item in indicative if "sing" in item.tag]
    return bool(plural and not singular and all("intr" in item.tag for item in plural))


def _should_pin_plural_vse(text: str, start: int) -> bool:
    tail = text[start:]
    clause_end = _CLAUSE_END_RE.search(tail)
    if clause_end:
        tail = tail[:clause_end.start()]
    words = _WORD_RE.findall(tail)[:_VSE_MAX_WORDS]
    for word in words:
        parses = _morph_analyzer().parse(word)
        if _is_plural_intransitive_verb(word):
            return True
        if any(item.tag.POS == "ADVB" for item in parses):
            if word.lower() in _VSE_BLOCKING_ADVERBS:
                return False
            continue
        return False
    return False


def _premark_plural_vse(text: str) -> str:
    matches = list(_VSE_RE.finditer(text))
    if not matches:
        return text
    replacements = []
    for match in matches:
        if _should_pin_plural_vse(text, match.end()):
            token = match.group(0)
            replacements.append((match.start(), match.end(), token[:-1] + "+" + token[-1]))
    for start, end, replacement in reversed(replacements):
        text = text[:start] + replacement + text[end:]
    return text


class RuAccentStresser:
    """Adapter exposing the old ``stress_text`` interface over RUAccent."""

    def __init__(self, accentizer: Any) -> None:
        self._accentizer = accentizer

    def stress_text(self, text: str) -> str:
        if not text:
            return text
        return self._accentizer.process_all(_premark_plural_vse(text))


def ruaccent_workdir() -> Path:
    configured = os.environ.get("SCREENSPEECHER_RUACCENT_DIR")
    if configured:
        return Path(configured)
    if IS_FROZEN:
        bundled = PROJECT_ROOT / "ruaccent"
        if bundled.is_dir():
            return bundled
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / ".screenspeecher"
    return base / "ScreenSpeecher" / "ruaccent"


def _env_choice(name: str, default: str) -> str:
    value = os.environ.get(name, default).strip()
    return value or default


_RUACCENT_REQUIRED_DIRS = {
    "small": ("homograph_small", "stress_small"),
    "medium": ("homograph_medium", "stress_small"),
    "large": ("homograph_large", "stress_big"),
    "cascade": ("homograph_small", "homograph_large", "stress_small", "stress_big"),
}


def _local_ruaccent_root(base: Path, model: str) -> Path:
    """Find an already downloaded model tree so startup does not need network.

    RUAccent's v2 downloader puts files below ``<base>/ruaccent--accentuator-v2/
    <revision>/`` but its local-first check only looks directly in the passed
    directory.  Passing that revision directory makes repeated startup
    genuinely offline.  A base directory that already contains the tier files
    (or a custom cache layout) is used as is.
    """
    required = _RUACCENT_REQUIRED_DIRS.get(model)
    if required is None:
        return base
    candidates = [base]
    repo_cache = base / "ruaccent--accentuator-v2"
    if repo_cache.is_dir():
        candidates.extend(sorted(path for path in repo_cache.iterdir() if path.is_dir()))
    for candidate in candidates:
        if all((candidate / name).is_dir() for name in required):
            return candidate
    return base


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
    base_workdir = ruaccent_workdir()
    base_workdir.mkdir(parents=True, exist_ok=True)
    workdir = _local_ruaccent_root(base_workdir, model)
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
