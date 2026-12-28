"""Slow integration check: the refactored text pipeline reproduces the three
control texts recorded from the legacy monolith with the real dictionary and
the real RussianTextStresser.

Run with ``pytest -q -m slow`` (the default run excludes these tests).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from screenspeecher.textproc import create_text_processor

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_PATH = ROOT / "tests" / "fixtures" / "control_golden.json"

pytestmark = pytest.mark.slow


def test_real_control_texts_match_legacy_outputs() -> None:
    from russian_text_stresser.text_stresser import RussianTextStresser

    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    processor = create_text_processor(ROOT / "russian-dict.txt", RussianTextStresser)
    assert processor.words  # the real dictionary was actually loaded

    for item in golden["controls"]:
        text = (ROOT / item["input_file"]).read_text(encoding="utf-8")
        corrected = processor.correct_text(text)
        processed = processor.process_text(corrected)
        assert corrected == item["corrected"], item["input_file"]
        assert processed == item["processed"], item["input_file"]
