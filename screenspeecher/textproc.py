"""Text preparation pipeline for ScreenSpeecher.

The module is deliberately cheap to import: the large dictionary file is
loaded by :func:`create_text_processor` (or by the application's background
loader), not at import time.
"""
from __future__ import annotations

import difflib
import functools
import re
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Sequence, Set, Tuple, Union

from loguru import logger
from num2words import num2words

RUS_LETTERS_PATTERN = re.compile(r"[А-Яа-яЁё]+")
LATIN_OR_DIGIT_RE = re.compile(r"[A-Za-z0-9]")

# Fuzzy matching no longer scans the whole 1.5M-word dictionary. Candidates
# are restricted to the first letter or its OCR-confusion group and lengths
# within +/-2. The exact legacy SequenceMatcher comparison and cutoff are kept.
FUZZY_CUTOFF = 0.85
FUZZY_LENGTH_WINDOW = 2
CORRECTION_CACHE_SIZE = 10_000

# Keep the historical group order and contents: later groups overwrite earlier
# mappings for letters such as «в» and «э». This preserves the original
# correction behaviour.
_GROUPS: Sequence[Set[str]] = (
    set("ийнмпл"),
    set("осеёэф"),
    set("взэ"),
    set("шщ"),
    set("ьъ"),
    set("бв"),
    set("хж"),
)
CHAR_TO_GROUP: dict[str, Set[str]] = {
    char: group for group in _GROUPS for char in group
}

UNITS: dict[str, str] = {
    "см": "сантиметр",
    "мм": "миллиметр",
    "м": "метр",
    "кг": "килограмм",
    "г": "грамм",
    "л": "литр",
    "ч": "час",
    "мин": "минута",
    "сек": "секунда",
}


class TextProcessor:
    """Dictionary correction, number expansion, stress marks and TTS pauses."""

    def __init__(self, words: Iterable[str], stresser: Any) -> None:
        if isinstance(words, (set, frozenset)):
            # The factory already normalises the large dictionary; reuse its
            # set instead of duplicating tens of megabytes.
            self.words: Set[str] = words  # type: ignore[assignment]
        else:
            self.words = {
                word.strip().lower() for word in words if word and word.strip()
            }
        self.stresser = stresser
        self._candidate_buckets = self._build_candidate_buckets()
        # A bounded per-instance LRU cache. Unknown words are rare in ordinary
        # text, but repeated screen captures often contain the same words.
        self._correct_cached = functools.lru_cache(
            maxsize=CORRECTION_CACHE_SIZE
        )(self._correct_word_uncached)

    def _build_candidate_buckets(self) -> Dict[Tuple[str, int], List[str]]:
        buckets: Dict[Tuple[str, int], List[str]] = {}
        for word in self.words:
            if not word:
                continue
            key = (word[0], len(word))
            bucket = buckets.get(key)
            if bucket is None:
                buckets[key] = [word]
            else:
                bucket.append(word)
        return buckets

    # ------------------------------------------------------------------
    # Dictionary correction
    # ------------------------------------------------------------------
    def correct_word(self, word: str) -> str:
        """Correct one Russian word (cached result of the legacy rules)."""
        return self._correct_cached(word)

    def _correct_word_uncached(self, word: str) -> str:
        """Correct one Russian word using the dictionary.

        Rules (unchanged from the original implementation):
        1. Latin letters or digits are returned untouched.
        2. An all-caps word is checked in lowercase and returned in uppercase.
        3. Title-case words are skipped to protect proper names.
        4. Exact lookup, single-letter group replacements, fuzzy matching
           (difflib, cutoff 0.85; candidates share the first letter or its
           confusion group and a length within +/-2) and glue splitting are
           tried in that order.
        """
        if not self.words or not word:
            return word
        if LATIN_OR_DIGIT_RE.search(word):
            return word

        orig_upper = word.isupper()
        if word[0].isupper() and not orig_upper:
            return word

        lowered = word.lower()
        if lowered in self.words:
            return lowered.upper() if orig_upper else lowered

        for index, char in enumerate(lowered):
            group = CHAR_TO_GROUP.get(char)
            if group is None:
                continue
            for alternative in group:
                if alternative == char:
                    continue
                candidate = lowered[:index] + alternative + lowered[index + 1:]
                if candidate in self.words:
                    return candidate.upper() if orig_upper else candidate

        candidate = self._find_close_word(lowered)
        if candidate is not None:
            return candidate.upper() if orig_upper else candidate

        if len(lowered) > 5:
            for index in range(2, len(lowered) - 1):
                left, right = lowered[:index], lowered[index:]
                if left in self.words and right in self.words:
                    result = f"{left} {right}"
                    if orig_upper:
                        return " ".join(part.upper() for part in result.split())
                    return result
        return word.upper() if orig_upper else word

    def _find_close_word(self, lowered: str) -> str | None:
        """Return the best fuzzy dictionary match using the candidate index.

        The comparison mirrors difflib.get_close_matches(..., n=1,
        cutoff=0.85): the same SequenceMatcher quick-ratio filters and the same
        (score, word) tie-breaking. Only the enormous candidate list is
        narrowed, which is what makes dictionary correction fast.
        """
        word_length = len(lowered)
        first_char = lowered[0]
        first_chars = {first_char}
        first_chars.update(CHAR_TO_GROUP.get(first_char, ()))
        best_key: Tuple[float, str] | None = None
        best_word: str | None = None
        matcher = difflib.SequenceMatcher()
        matcher.set_seq2(lowered)
        for candidate_length in range(
            word_length - FUZZY_LENGTH_WINDOW,
            word_length + FUZZY_LENGTH_WINDOW + 1,
        ):
            if candidate_length <= 0:
                continue
            for candidate_first in first_chars:
                bucket = self._candidate_buckets.get(
                    (candidate_first, candidate_length)
                )
                if not bucket:
                    continue
                for candidate in bucket:
                    matcher.set_seq1(candidate)
                    if matcher.real_quick_ratio() < FUZZY_CUTOFF:
                        continue
                    if matcher.quick_ratio() < FUZZY_CUTOFF:
                        continue
                    score = matcher.ratio()
                    if score < FUZZY_CUTOFF:
                        continue
                    key = (score, candidate)
                    if best_key is None or key > best_key:
                        best_key = key
                        best_word = candidate
        return best_word

    def correct_text(self, text: str) -> str:
        """Apply dictionary correction to every Cyrillic word in *text*."""
        if not self.words:
            return text
        correct = self._correct_cached

        def repl(match: "re.Match[str]") -> str:
            return correct(match.group(0))

        return RUS_LETTERS_PATTERN.sub(repl, text)

    # ------------------------------------------------------------------
    # Stress and TTS formatting
    # ------------------------------------------------------------------
    def add_stress_plus(self, text: str) -> str:
        """Add the plus stress marker expected by Silero TTS."""
        stressed = self.stresser.stress_text(text)
        stressed = re.sub(r"([АЕЁИОУЫЭЮЯаеёиоуыэюя])́", r"+\1", stressed)
        stressed = stressed.replace("́", "")
        return stressed

    def fix_endings(self, text: str) -> str:
        """Add a final full stop when it is missing."""
        if not re.search(r"[.!?…]$", text.strip()):
            text += "."
        return text

    def prepare_text_for_tts(self, text: str) -> str:
        """Insert pauses and a final ellipsis for Silero TTS."""
        if not re.search(r"[.!?…]$", text.strip()):
            text = text.rstrip() + "."

        text = re.sub(r"([!:?…])\s+", r"… ", text)
        text = re.sub(r"([.])\s+", r". … ", text)
        text = re.sub(r"\s-\s", " … - ", text)
        text = re.sub(r"\s—\s", " … — ", text)
        text = re.sub(r"\n\s*\n", "\n … … \n", text)

        text = text.rstrip()
        if not text.endswith(" … "):
            text = re.sub(r"[\.…]*$", "", text).rstrip() + " … "
        return text

    # ------------------------------------------------------------------
    # Full number/unit/stress/pause pipeline
    # ------------------------------------------------------------------
    def process_text(self, text: str) -> str:
        """Convert ranges/numbers/units, add stress and TTS pauses.

        Dictionary correction is a separate step (:meth:`correct_text`), just
        as in the original application: the saved "-dict.txt" file is the
        output of that first step.
        """
        def range_replacer(match: "re.Match[str]") -> str:
            n1, n2 = match.group(1), match.group(2)
            try:
                n1w = num2words(int(n1), lang="ru")
                n2w = num2words(int(n2), lang="ru")
                return f"от {n1w} до {n2w}"
            except Exception:
                return match.group(0)

        text = re.sub(r"(\d+)-(\d+)", range_replacer, text)

        def decimal_replacer(match: "re.Match[str]") -> str:
            int_part, frac_part = match.group(1), match.group(2)
            try:
                int_words = num2words(int(int_part), lang="ru")
                frac_words = num2words(int(frac_part.lstrip("0") or "0"), lang="ru")
                return f"{int_words} и {frac_words}"
            except Exception:
                return match.group(0)

        text = re.sub(r"(?<!\d)(-?\d+)[\.,](\d+)", decimal_replacer, text)

        def num_replacer(match: "re.Match[str]") -> str:
            token = match.group(0)
            if token.lstrip("-").isdigit():
                try:
                    return num2words(int(token), lang="ru")
                except Exception:
                    return token
            return token

        text = re.sub(r"(?<!\d)-(\d+)|\b\d+\b", num_replacer, text)

        for short, full in UNITS.items():
            text = re.sub(rf"\b{short}(?=[\.,:;\s]|$)", full, text)

        text = text.rstrip()
        if text.endswith(". "):
            text = text[:-1] + "... "

        text = self.add_stress_plus(text)
        text = self.prepare_text_for_tts(text)
        return text


def load_dictionary(path: Union[str, Path]) -> Set[str]:
    """Load a newline-separated dictionary, normalised to lowercase."""
    dictionary_path = Path(path)
    if not dictionary_path.is_file():
        logger.warning(
            f"Файл словаря {dictionary_path.name} не найден, коррекция слов отключена."
        )
        return set()
    words: Set[str] = set()
    with dictionary_path.open("r", encoding="utf-8") as stream:
        for line in stream:
            word = line.strip().lower()
            if word:
                words.add(word)
    return words


def create_text_processor(
    dictionary_path: Union[str, Path],
    stresser_factory: Callable[[], Any],
) -> TextProcessor:
    """Load the dictionary and stresser and build a :class:`TextProcessor`."""
    words = load_dictionary(dictionary_path)
    stresser = stresser_factory()
    return TextProcessor(words, stresser)


__all__ = ["TextProcessor", "create_text_processor", "load_dictionary"]
