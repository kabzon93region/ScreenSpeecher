from __future__ import annotations

import pytest
from PIL import ImageGrab

from screenspeecher.capture import normalize_selection, take_screenshot


@pytest.mark.parametrize(
    "args,expected",
    [
        ((10, 20, 110, 220, 1920, 1080), (10, 20, 100, 200)),
        ((110, 220, 10, 20, 1920, 1080), (10, 20, 100, 200)),
        ((-50, -30, 100, 80, 1920, 1080), (0, 0, 100, 80)),
        ((1900, 1000, 2100, 1200, 1920, 1080), (1900, 1000, 20, 80)),
        ((2000, 1200, -50, -30, 1920, 1080), (0, 0, 1920, 1080)),
        ((-100, -100, -10, -10, 1920, 1080), None),
        ((10, 10, 12, 40, 1920, 1080), None),
        ((10, 10, 50, 12, 1920, 1080), None),
        ((10, 10, 13, 13, 1920, 1080), (10, 10, 3, 3)),
        ((0, 0, 1920, 1080, 1920, 1080), (0, 0, 1920, 1080)),
    ],
)
def test_normalize_selection(args, expected) -> None:
    assert normalize_selection(*args) == expected


def test_normalize_selection_rejects_invalid_screen_size() -> None:
    assert normalize_selection(0, 0, 100, 100, 0, 1080) is None
    assert normalize_selection(0, 0, 100, 100, 1920, 0) is None


def test_normalize_selection_respects_custom_min_size() -> None:
    assert normalize_selection(0, 0, 10, 10, 100, 100, min_size=10) == (0, 0, 10, 10)
    assert normalize_selection(0, 0, 10, 10, 100, 100, min_size=11) is None


def test_take_screenshot_uses_pillow_without_optional_mouse_dependencies(monkeypatch):
    calls = []

    def fake_grab(**kwargs):
        calls.append(kwargs)
        return "screenshot"

    monkeypatch.setattr(ImageGrab, "grab", fake_grab)
    assert take_screenshot((10, 20, 30, 40)) == "screenshot"
    assert calls[-1] == {"bbox": (10, 20, 40, 60), "all_screens": False}
    assert take_screenshot() == "screenshot"
    assert calls[-1] == {"all_screens": False}
