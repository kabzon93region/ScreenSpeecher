"""Shared test doubles and golden-case inputs for the text pipeline.

Golden expected values are stored in ``tests/fixtures/textproc_golden.json`` and
were recorded from the pre-refactor ScreenSpeecher.py using exactly the
dictionary and stresser defined here.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

CYRILLIC_WORD_RE = re.compile(r"[А-Яа-яЁё]+")
VOWELS = frozenset("АЕЁИОУЫЭЮЯаеёиоуыэюя")

# A deliberately tiny dictionary: enough to exercise exact lookup, uppercase
# preservation, single-letter group substitutions, fuzzy matching and glue.
SMALL_WORDS: Sequence[str] = ("привет", "мир", "кот", "дом")


class FirstVowelStresser:
    """Deterministic fake stresser: marks the first vowel of each Cyrillic word.

    It adds a real combining acute so the production replacement logic in
    ``add_stress_plus`` (acute -> ``+``) is exercised as well.
    """

    def __init__(self) -> None:
        self.calls: List[str] = []

    def stress_text(self, text: str) -> str:
        self.calls.append(text)

        def mark(match: re.Match[str]) -> str:
            word = match.group(0)
            for index, char in enumerate(word):
                if char in VOWELS:
                    return word[: index + 1] + "\u0301" + word[index + 1:]
            return word

        return CYRILLIC_WORD_RE.sub(mark, text)


# Cases for correct_text()/correct_word() only.
DICT_CASES: Sequence[Dict[str, str]] = (
    {"name": "exact_lower", "text": "привет"},
    {"name": "exact_upper", "text": "ПРИВЕТ"},
    {"name": "title_case_skipped", "text": "Привет"},
    {"name": "group_replacement_lower", "text": "нир"},
    {"name": "group_replacement_upper", "text": "НИР"},
    {"name": "fuzzy_lower", "text": "приветь"},
    {"name": "fuzzy_upper", "text": "ПРИВЕТЬ"},
    {"name": "glue_lower", "text": "котдом"},
    {"name": "glue_upper", "text": "КОТДОМ"},
    {"name": "latin_and_digits", "text": "test123"},
    {"name": "mixed_punctuation", "text": "нир, приветь! котдом."},
    {"name": "title_and_upper_mix", "text": "Привет МИР нир"},
)

# Cases for process_text() (no dictionary step; the fake stresser is applied).
# Inputs intentionally include units, numbers, ranges, negatives, decimals,
# punctuation, dashes and paragraphs.
PROCESS_CASES: Sequence[Dict[str, str]] = (
    {"name": "range", "text": "Диапазон 2-3 дня."},
    {"name": "negative", "text": "Температура -15 градусов."},
    {"name": "decimal_comma", "text": "Вес 2,5 кг."},
    {"name": "decimal_dot", "text": "Значение 1.53 метра."},
    {"name": "decimal_leading_zero", "text": "Доля 0.05 литра."},
    {"name": "units", "text": "Длина 5 см, 3 мм, 2 м, 10 кг, 500 г, 3 л, 2 ч, 15 мин, 30 сек."},
    {"name": "large_number", "text": "Число 123456."},
    {"name": "sentences_punctuation", "text": "Это первое. Это второе? Хорошо!"},
    {"name": "dash_short", "text": "Да - нет."},
    {"name": "dash_long", "text": "Привет — мир."},
    {"name": "paragraphs", "text": "Первый абзац.\n\nВторой абзац."},
    {"name": "no_final_punctuation", "text": "Привет"},
    {"name": "latin_and_digits", "text": "Hello world 2026"},
    {"name": "ellipsis_input", "text": "Это тест… Продолжение."},
    {"name": "uppercase_words", "text": "ПРИВЕТ МИР 150"},
    {"name": "ranges_and_negative", "text": "2-3 кг, -4 градуса."},
)


def make_small_words() -> List[str]:
    return list(SMALL_WORDS)


def json_safe_cases(cases: Sequence[Dict[str, str]]) -> List[Dict[str, str]]:
    return [dict(case) for case in cases]


# Kept for callers that want to inspect the golden file.
GOLDEN_PATH = "tests/fixtures/textproc_golden.json"


def all_golden_case_names() -> List[str]:
    names: List[str] = []
    for case in (*DICT_CASES, *PROCESS_CASES):
        names.append(str(case["name"]))
    return names


def stresser_call_count(stresser: Any) -> int:
    calls = getattr(stresser, "calls", None)
    return len(calls) if calls is not None else -1
