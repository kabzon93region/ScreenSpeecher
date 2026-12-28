"""Slow check: real Silero fast speech is shorter but still intermediate."""
from __future__ import annotations

from dataclasses import replace

import pytest

from screenspeecher.config import Settings
from screenspeecher.tts import load_tts

pytestmark = pytest.mark.slow

TEXT = "Вс+е уж+е давн+о сп+али."


def test_real_silero_fast_rate_shortens_audio() -> None:
    settings = replace(Settings(), tts_rate="medium")
    if not settings.tts_model_path.is_file():
        pytest.skip("Silero model.pt is not installed")
    model = load_tts(settings)
    normal = model.synthesize(TEXT)
    model.set_rate("fast")
    fast = model.synthesize(TEXT)
    assert len(normal) > 0
    ratio = len(fast) / len(normal)
    assert 0.84 <= ratio <= 0.93, ratio
