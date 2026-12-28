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

# OCR often returns Latin look-alikes and digits inside Cyrillic words
# ("ОH", "И3", "He", "0рганизмы"). Map them before dictionary correction.
_OCR_LATIN_HOMOGLYPHS: dict[str, str] = {
    "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "K": "К",
    "M": "М", "O": "О", "P": "Р", "T": "Т", "X": "Х", "Y": "У",
    "a": "а", "c": "с", "e": "е", "k": "к", "o": "о", "p": "р",
    "x": "х", "y": "у",
}
_OCR_HOMOGLYPHS = str.maketrans({
    **_OCR_LATIN_HOMOGLYPHS, "0": "о", "3": "з",
})
_OCR_DIGIT_HOMOGLYPHS = str.maketrans({"0": "о", "3": "з"})
_OCR_DIGIT_CHARS = frozenset({"0", "3"})
_OCR_WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9]+(?:-[A-Za-zА-Яа-яЁё0-9]+)*")
_CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")

_OCR_ACRONYMS = frozenset({
    "СССР", "США", "РФ", "МГУ", "НЛО", "НАТО", "ООН", "ИИ", "ИТ", "ПК",
    "ТВ", "ДНК", "РНК", "МЧС", "ВДВ", "ФСБ", "ЦРУ", "ЕС", "АЭС", "ТЭЦ",
    "ГОСТ", "ГИБДД", "ОМОН", "МВД", "ЕГЭ", "ОГЭ", "СМИ", "БПЛА", "ПВО",
    "ЗОЖ", "СТО", "ВИЧ", "СПИД", "IQ", "API", "URL", "HTTP", "PDF", "ID",
    "IP", "USB", "CPU", "GPU", "RAM", "SSD", "HDD", "AI", "ML", "IT",
})
_FUNCTION_POS = frozenset({"PREP", "CONJ", "PRCL", "ADVB", "NPRO", "PRED"})
_NAME_GRAMMEMES = frozenset({"Name", "Surn", "Patr", "Geox", "Orgn", "Trad"})
_BLOCKING_LEFT_POS = frozenset({"NPRO", "NUMR", "PREP", "CONJ", "PRCL"})
_LEFT_NOUN_POS = frozenset({"NOUN", "ADJF", "PRTF"})
# Conservative sentence starts used only where punctuation is absent.  Words
# such as «как», «что», «если» are frequent inside a clause, so an accidental
# capital there must not add a false full stop.
_GAP_STARTERS = frozenset({
    "а", "но", "и", "он", "она", "оно", "они", "мы", "вы", "я", "ты",
    "это", "этот", "эта", "эти", "тот", "та", "те", "одно", "один", "одна",
    "одни", "уже", "ещё", "еще", "впрочем", "однако", "поэтому", "тогда",
    "теперь", "здесь", "там", "потом", "затем", "сначала", "снова", "опять",
    "вдруг", "наконец", "кажется", "конечно", "вероятно", "наверное",
    "правда", "ведь", "вот", "так", "итак", "также", "тоже", "кроме",
    "после", "перед", "через", "между", "около", "вокруг", "вместо", "до",
    "не", "ни", "да", "нет", "можно", "нужно", "надо", "его", "её", "ее",
    "их", "мой", "моя", "мои", "твой", "свой", "своя", "свои", "наш",
    "наша", "наши", "ваш", "ваша", "ваши", "кто", "где", "куда", "откуда",
    "почему", "зачем", "сколько", "какой", "какая", "какие", "который",
    "которая", "которые", "все", "весь", "вся", "каждый", "каждая",
    "другой", "другая", "другие", "много", "мало", "несколько", "больше",
    "меньше", "лучше", "хуже", "первый", "второй", "вторая", "третий",
    "новый", "новая", "новые", "старый", "старая", "старые", "хорошо",
    "плохо", "спасибо", "пожалуйста", "извините", "простите", "привет",
    "здравствуйте", "давайте", "давай", "смотри", "послушай", "знаешь",
    "видишь", "понимаешь", "представь", "скажи", "ответь", "подожди",
    "стой", "помоги", "помогите",
})

_COMMA_BOUNDARY_RE = re.compile(
    r"(?P<prev>[А-Яа-яЁёA-Za-z]+(?:-[А-Яа-яЁёA-Za-z]+)*)"
    r"\s*(?P<punct>[,;])\s*(?P<dash>[—–-]\s*)?"
    r"(?P<next>[А-ЯЁ][а-яё]*)\b"
)
_DASH_BOUNDARY_RE = re.compile(
    r"(?P<prev>[А-Яа-яЁёA-Za-z]+(?:-[А-Яа-яЁёA-Za-z]+)*)"
    r"\s+—\s+(?P<next>[А-ЯЁ][а-яё]*)\b"
)
_GAP_BOUNDARY_RE = re.compile(
    r"(?P<prev>[А-Яа-яЁёA-Za-z]+(?:-[А-Яа-яЁёA-Za-z]+)*)"
    r"(?P<space> +)(?P<next>[А-ЯЁ][а-яё]*)\b"
)
_TERMINAL_RE = re.compile(r"[.!?…](?:[»\"')\]}]+)?$")


@functools.lru_cache(maxsize=1)
def _morph_analyzer() -> Any:
    import pymorphy3

    return pymorphy3.MorphAnalyzer()


def _token_parse(word: str) -> Any:
    parses = _morph_analyzer().parse(word.lower())
    return parses[0] if parses else None


def _has_name_grammeme(parse: Any) -> bool:
    return bool(parse.tag.grammemes & _NAME_GRAMMEMES)


def _capitalize_sentences(text: str) -> str:
    chars = list(text)
    expect_upper = True
    length = len(chars)
    for index, char in enumerate(chars):
        if expect_upper:
            if char.isalpha():
                chars[index] = char.upper()
                expect_upper = False
            elif char.isdigit():
                expect_upper = False
            continue
        if char in ".!?…":
            if char == "…":
                expect_upper = True
            else:
                next_char = chars[index + 1] if index + 1 < length else ""
                if (not next_char or next_char.isspace()
                        or next_char in "»\"')]}—–-"):
                    expect_upper = True
    return "".join(chars)


def _is_sentence_start(text: str, index: int) -> bool:
    prefix = text[:index].rstrip()
    while prefix and prefix[-1] in "»\"')]}":
        prefix = prefix[:-1].rstrip()
    if prefix.endswith(("—", "–", "-")):
        prefix = prefix[:-1].rstrip()
        while prefix and prefix[-1] in "»\"')]}":
            prefix = prefix[:-1].rstrip()
    return not prefix or prefix[-1] in ".!?…"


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
    # OCR text cleanup and punctuation restoration
    # ------------------------------------------------------------------
    def normalize_recognized_text(self, text: str) -> str:
        """Clean OCR output and restore sentence boundaries before TTS.

        EasyOCR often loses tiny punctuation marks on game screenshots.  The
        visual line structure and capitalization are usually preserved better,
        so this step repairs look-alike characters and inserts sentence stops
        where a new title-case clause clearly starts.  Dictionary correction
        still runs separately afterwards.
        """
        if not text or not text.strip():
            return ""
        paragraphs: List[str] = []
        for raw_paragraph in re.split(r"\n+", text):
            paragraph = raw_paragraph.strip()
            if not paragraph or not re.search(r"[0-9A-Za-zА-Яа-яЁё]", paragraph):
                continue
            normalized = self._normalize_paragraph(paragraph)
            if normalized:
                paragraphs.append(normalized)
        if not paragraphs:
            return re.sub(r"\s+", " ", text).strip()
        return "\n\n".join(paragraphs)

    def _normalize_paragraph(self, paragraph: str) -> str:
        text = re.sub(r"[ \t\u00a0]+", " ", paragraph)
        has_cyrillic = bool(_CYRILLIC_RE.search(text))
        text = _OCR_WORD_RE.sub(
            lambda match: self._repair_ocr_token(match.group(0), has_cyrillic),
            text,
        )
        text = self._normalize_punctuation_spacing(text)
        text = self._restore_sentence_boundaries(text)
        text = self._normalize_word_case(text)
        text = _capitalize_sentences(text)
        text = re.sub(r" {2,}", " ", text).strip()
        return self._finish_paragraph(text)

    def _repair_ocr_token(self, token: str, cyrillic_context: bool = False) -> str:
        if not _CYRILLIC_RE.search(token):
            if not cyrillic_context or not token.isascii() or not token.isalpha():
                return token
            if not all(char in _OCR_LATIN_HOMOGLYPHS for char in token):
                return token
            mapped = token.translate(_OCR_HOMOGLYPHS)
            if not mapped or not self._looks_common(mapped.lower()):
                return token
            return mapped
        latin = [char for char in token if char.isascii() and char.isalpha()]
        digits = [char for char in token if char.isdigit()]
        if latin:
            if not all(char in _OCR_LATIN_HOMOGLYPHS for char in latin):
                return token
            if not all(char in _OCR_DIGIT_CHARS for char in digits):
                return token
            return token.translate(_OCR_HOMOGLYPHS)
        if digits:
            if not all(char in _OCR_DIGIT_CHARS for char in digits):
                return token
            return token.translate(_OCR_DIGIT_HOMOGLYPHS)
        return token

    def _normalize_punctuation_spacing(self, text: str) -> str:
        text = re.sub(r"^[ \t]*[-–—−][ \t]*", "— ", text)
        text = re.sub(r"\s*,\s*[-–—−]\s*", ", — ", text)
        text = re.sub(r"(?<=[.!?…])\s*[-–—−]\s*", " — ", text)
        text = re.sub(r"\s+[-–—−]\s+", " — ", text)
        text = re.sub(r" +([,.;:!?…])", r"\1", text)
        text = re.sub(r"([,;:!?…])(?=[A-Za-zА-Яа-яЁё])", r"\1 ", text)
        text = re.sub(r"\.(?=[A-ZА-ЯЁ])", ". ", text)
        text = re.sub(r"([«(\[])\s+", r"\1", text)
        text = re.sub(r"\s+([»)\]])", r"\1", text)
        return re.sub(r" {2,}", " ", text).strip()

    def _restore_sentence_boundaries(self, text: str) -> str:
        def comma_repl(match: "re.Match[str]") -> str:
            previous, following = match.group("prev"), match.group("next")
            if (self._is_function_start(following)
                    or self._is_verb_to_noun(previous, following)):
                separator = " — " if match.group("dash") else " "
                return f"{previous}.{separator}{following}"
            return match.group(0)

        def dash_repl(match: "re.Match[str]") -> str:
            previous, following = match.group("prev"), match.group("next")
            if (self._is_gap_starter(following)
                    and not self._blocks_mid_sentence_split(previous)):
                return f"{previous}. — {following}"
            return match.group(0)

        def gap_repl(match: "re.Match[str]") -> str:
            previous, following = match.group("prev"), match.group("next")
            if self._blocks_mid_sentence_split(previous):
                return match.group(0)
            if (self._is_gap_starter(following)
                    or self._is_verb_to_noun(previous, following, persons_only=True)):
                return f"{previous}. {following}"
            return match.group(0)

        text = _COMMA_BOUNDARY_RE.sub(comma_repl, text)
        text = _DASH_BOUNDARY_RE.sub(dash_repl, text)
        for _ in range(3):
            updated = _GAP_BOUNDARY_RE.sub(gap_repl, text)
            if updated == text:
                break
            text = updated
        return text

    def _is_function_start(self, word: str) -> bool:
        if word == "Я":
            return True
        if len(word) < 2 or not word[0].isupper() or not word[1:].islower():
            return False
        parse = _token_parse(word)
        if parse is None or _has_name_grammeme(parse):
            return False
        if parse.tag.POS in _FUNCTION_POS:
            return True
        return bool(parse.tag.grammemes & {"Apro", "Anum"})

    def _is_gap_starter(self, word: str) -> bool:
        if word == "Я":
            return True
        if len(word) < 2 or not word[0].isupper() or not word[1:].islower():
            return False
        return word.lower() in _GAP_STARTERS

    def _is_verb_to_noun(
        self, previous: str, following: str, *, persons_only: bool = False,
    ) -> bool:
        if len(following) < 2 or not following[0].isupper() or not following[1:].islower():
            return False
        previous_parse = _token_parse(previous)
        if previous_parse is None or previous_parse.tag.POS != "VERB":
            return False
        if persons_only and not (previous_parse.tag.grammemes & {"1per", "2per"}):
            return False
        following_parse = _token_parse(following)
        if following_parse is None or _has_name_grammeme(following_parse):
            return False
        tag = following_parse.tag
        return tag.POS in _LEFT_NOUN_POS and tag.case == "nomn"

    def _blocks_mid_sentence_split(self, previous: str) -> bool:
        parse = _token_parse(previous)
        if parse is None:
            return False
        tag = parse.tag
        if tag.POS in _BLOCKING_LEFT_POS:
            return True
        return bool(tag.grammemes & {"Apro", "Anum"})

    def _looks_common(self, lowered: str) -> bool:
        if self.words:
            return lowered in self.words
        parse = _token_parse(lowered)
        return bool(parse and parse.tag.POS is not None
                    and not _has_name_grammeme(parse))

    def _normalize_word_case(self, text: str) -> str:
        def repl(match: "re.Match[str]") -> str:
            token = match.group(0)
            if not _CYRILLIC_RE.search(token):
                return token
            at_sentence_start = _is_sentence_start(text, match.start())
            parts = token.split("-")
            return "-".join(
                self._normalize_token_part(
                    part, at_sentence_start and index == 0,
                )
                for index, part in enumerate(parts)
            )

        return _OCR_WORD_RE.sub(repl, text)

    def _normalize_token_part(self, part: str, sentence_start: bool) -> str:
        if not part or not _CYRILLIC_RE.search(part):
            return part
        if any(char.isdigit() for char in part):
            return part
        if any(char.isascii() and char.isalpha() for char in part):
            return part
        if part == "Я" or part in _OCR_ACRONYMS:
            return part
        lowered = part.lower()
        common = self._looks_common(lowered)
        if len(part) == 1:
            return lowered
        if part.isupper():
            return lowered if common else part
        titlecase = part[0].isupper() and part[1:].islower()
        if titlecase:
            if sentence_start:
                return part
            if not common:
                return part
            parse = _token_parse(part)
            if parse is None or _has_name_grammeme(parse):
                return part
            tag = parse.tag
            if tag.POS in _FUNCTION_POS or (tag.grammemes & {"Apro", "Anum"}):
                return lowered
            return part
        # Mixed lowercase/uppercase inside a word is an OCR artefact.
        if common:
            return lowered
        return part

    def _finish_paragraph(self, paragraph: str) -> str:
        text = paragraph.strip()
        if not text:
            return text
        if _TERMINAL_RE.search(text):
            return text
        if text[-1] in ",;:—–-":
            text = text[:-1].rstrip()
        if text and not _TERMINAL_RE.search(text):
            text += "."
        return text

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
