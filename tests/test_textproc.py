"""Fast characterization tests for screenspeecher.textproc.

The expected values in tests/fixtures/textproc_golden.json were recorded from
the pre-refactor monolith with a tiny dictionary and a deterministic fake
stresser. Known legacy oddities (for example "превет" -> "прервет" and the
grammar of decimal fractions) are intentionally not asserted as desired
behaviour; see tasks/plan.md, section 7.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from screenspeecher.textproc import TextProcessor, create_text_processor
from tests.helpers import (DICT_CASES, GOLDEN_PATH, PROCESS_CASES, SMALL_WORDS,
                           FirstVowelStresser)

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = json.loads((ROOT / GOLDEN_PATH).read_text(encoding="utf-8"))


def make_processor(stresser: FirstVowelStresser | None = None) -> TextProcessor:
    return TextProcessor(SMALL_WORDS, stresser or FirstVowelStresser())


def test_golden_file_matches_case_definitions() -> None:
    for field, cases in (("dict_cases", DICT_CASES), ("process_cases", PROCESS_CASES)):
        golden_cases = GOLDEN[field]
        assert [item["name"] for item in golden_cases] == [item["name"] for item in cases]
        assert [item["input"] for item in golden_cases] == [item["text"] for item in cases]
    assert GOLDEN["dictionary"] == list(SMALL_WORDS)


@pytest.mark.parametrize("case", GOLDEN["dict_cases"], ids=lambda item: item["name"])
def test_dictionary_correction_matches_legacy(case: dict) -> None:
    stresser = FirstVowelStresser()
    processor = make_processor(stresser)
    assert processor.correct_text(case["input"]) == case["expected"]
    assert stresser.calls == []


@pytest.mark.parametrize("case", GOLDEN["process_cases"], ids=lambda item: item["name"])
def test_process_text_matches_legacy(case: dict) -> None:
    stresser = FirstVowelStresser()
    processor = make_processor(stresser)
    assert processor.process_text(case["input"]) == case["expected"]
    assert len(stresser.calls) == 1


def test_correction_cache_is_bounded_and_reused() -> None:
    processor = make_processor()
    first = processor.correct_word("приветь")
    info_before = processor._correct_cached.cache_info()
    second = processor.correct_word("приветь")
    info_after = processor._correct_cached.cache_info()
    assert first == second == "привет"
    assert info_before.misses == 1 and info_before.hits == 0
    assert info_after.misses == 1 and info_after.hits == 1
    assert info_after.maxsize == 10000


def test_candidate_index_tolerates_empty_dictionary_entries_in_custom_set() -> None:
    processor = TextProcessor({"привет", ""}, FirstVowelStresser())
    assert processor.words == {"привет", ""}
    assert processor.correct_word("привет") == "привет"
    assert processor.correct_word("приветь") == "привет"


def test_fuzzy_matching_uses_first_letter_group() -> None:
    processor = TextProcessor({"приветливый"}, FirstVowelStresser())
    # 'м' and 'п' are in the same OCR confusion group. The query also has an
    # extra final letter, so direct single-letter group replacement does not
    # find the word; the fuzzy stage must search the group's first-letter bucket.
    assert processor.correct_word("мриветливыйх") == "приветливый"


def test_fuzzy_matching_uses_length_window_two() -> None:
    processor = TextProcessor({"привет"}, FirstVowelStresser())
    assert processor.correct_word("приветик") == "привет"


def test_correct_word_preserves_case_rules() -> None:
    processor = make_processor()
    assert processor.correct_word("привет") == "привет"
    assert processor.correct_word("ПРИВЕТ") == "ПРИВЕТ"
    assert processor.correct_word("Привет") == "Привет"
    assert processor.correct_word("нир") == "мир"
    assert processor.correct_word("НИР") == "МИР"
    assert processor.correct_word("test123") == "test123"


def test_stress_is_applied_after_number_expansion() -> None:
    stresser = FirstVowelStresser()
    processor = make_processor(stresser)
    processor.process_text("Цена 150 рублей.")
    assert len(stresser.calls) == 1
    assert "сто пятьдесят" in stresser.calls[0]
    assert "150" not in stresser.calls[0]


def test_add_stress_plus_replaces_combining_acute() -> None:
    class FixedStresser:
        def stress_text(self, text: str) -> str:
            return "Це́на и́ли"

    processor = TextProcessor([], FixedStresser())
    assert processor.add_stress_plus("Цена или") == "Ц+ена +или"


def test_fix_endings() -> None:
    processor = make_processor()
    assert processor.fix_endings("Привет") == "Привет."
    assert processor.fix_endings("Привет.") == "Привет."
    assert processor.fix_endings("Привет?") == "Привет?"


def test_empty_dictionary_disables_correction_only() -> None:
    stresser = FirstVowelStresser()
    processor = TextProcessor([], stresser)
    assert processor.correct_text("привет 123") == "привет 123"
    assert processor.process_text("2-3 дня.") == "+от дв+а д+о тр+и дн+я … "


def test_factory_loads_normalized_dictionary(tmp_path: Path) -> None:
    dictionary = tmp_path / "small.txt"
    dictionary.write_text(" Привет \n\nМИР\n мир\n", encoding="utf-8")
    stresser = FirstVowelStresser()
    processor = create_text_processor(dictionary, lambda: stresser)
    assert processor.words == {"привет", "мир"}
    assert processor.stresser is stresser
    assert processor.correct_text("нир") == "мир"


def test_factory_tolerates_missing_dictionary(tmp_path: Path) -> None:
    stresser = FirstVowelStresser()
    processor = create_text_processor(tmp_path / "missing.txt", lambda: stresser)
    assert processor.words == set()
    assert processor.correct_text("привет") == "привет"
    assert processor.stresser is stresser


def test_normalize_recognized_text_restores_sentence_boundaries() -> None:
    words = {"из", "их", "не", "это", "ны", "он", "окно", "я"}
    processor = TextProcessor(words, FirstVowelStresser())
    raw = (
        "Итак, я продолжу  Планета Аленга представляет собой весьма интересное явление "
        "с точки зрения космической этнографии Уже восемь лет мы изучаем племена "
        "нензолов, живущие здесь Одно Из иХ поселений находится совсем недалеко, "
        "на другом конце озера, - он указал рукой в окно  - До нас здесь были биологи "
        "и хорошо изучили их организмы  He вдаваясь в термины, скажу, что это нечто "
        "среднее между ортодальным гунаноидом, драдическим медведем и палеопигнеем  "
        "Впрочем, для нас важно не ЭтО-"
    )
    expected = (
        "Итак, я продолжу. Планета Аленга представляет собой весьма интересное явление "
        "с точки зрения космической этнографии. Уже восемь лет мы изучаем племена "
        "нензолов, живущие здесь. Одно из их поселений находится совсем недалеко, "
        "на другом конце озера, — он указал рукой в окно. — До нас здесь были биологи "
        "и хорошо изучили их организмы. Не вдаваясь в термины, скажу, что это нечто "
        "среднее между ортодальным гунаноидом, драдическим медведем и палеопигнеем. "
        "Впрочем, для нас важно не это."
    )
    normalized = processor.normalize_recognized_text(raw)
    assert normalized == expected
    assert processor.normalize_recognized_text(normalized) == expected


def test_normalize_recognized_text_repairs_homoglyphs_and_case() -> None:
    processor = TextProcessor(
        {"в", "он", "окно", "из", "их", "не", "термины"}, FirstVowelStresser(),
    )
    raw = "ОH указал рукой В ОкнО И3 ИХ He вдаваясь В термины."
    assert processor.normalize_recognized_text(raw) == (
        "Он указал рукой в окно из их не вдаваясь в термины."
    )


def test_normalize_recognized_text_keeps_paragraphs_and_clean_text() -> None:
    processor = make_processor()
    assert processor.normalize_recognized_text(
        "Первый абзац\n\nвторой абзац"
    ) == "Первый абзац.\n\nВторой абзац."
    assert processor.normalize_recognized_text(
        "- Привет, - сказал он."
    ) == "— Привет, — сказал он."
    assert processor.normalize_recognized_text(
        "Это тест. Всё хорошо!"
    ) == "Это тест. Всё хорошо!"
    assert processor.normalize_recognized_text(
        "он пришёл Я ушёл"
    ) == "Он пришёл. Я ушёл."


def test_fresh_import_does_not_load_heavy_models() -> None:
    code = (
        "import sys; import screenspeecher.textproc; "
        "heavy = sorted({'torch', 'easyocr', 'ruaccent', 'pymorphy3', "
        "'onnxruntime', 'sounddevice', 'soundfile'} & set(sys.modules)); "
        "print(','.join(heavy))"
    )
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    completed = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == ""
