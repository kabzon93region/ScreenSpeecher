from __future__ import annotations

from dataclasses import replace

import pytest

from screenspeecher import ocr
from screenspeecher.config import Settings
from screenspeecher.ocr import OcrLine, OcrLoadError, OcrResult, load_reader, recognize


class DummyReader:
    def __init__(self, result=None) -> None:
        self.result = result or []
        self.images = []

    def readtext(self, image):
        self.images.append(image)
        return self.result


class LayoutReader:
    def __init__(self, items) -> None:
        self.items = items
        self.calls = []

    def readtext(self, image, width_ths=None):
        self.calls.append((image, width_ths))
        return self.items


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def make_settings(**overrides) -> Settings:
    defaults = {
        "ocr_load_attempts": 2,
        "ocr_load_retry_delay_s": 0.0,
    }
    defaults.update(overrides)
    return replace(Settings(), **defaults)


def test_reader_receives_settings_and_device() -> None:
    calls = []

    def factory(languages, **kwargs):
        calls.append((languages, kwargs))
        return DummyReader()

    reader = load_reader(make_settings(), reader_factory=factory, cuda_available=False)
    assert isinstance(reader, DummyReader)
    languages, kwargs = calls[0]
    assert languages == ["ru", "en"]
    assert kwargs == {
        "gpu": False,
        "detect_network": "craft",
        "recog_network": "standard",
        "verbose": False,
    }


def test_frozen_reader_uses_bundled_models_without_download(monkeypatch, tmp_path) -> None:
    calls = []

    def factory(languages, **kwargs):
        calls.append((languages, kwargs))
        return DummyReader()

    monkeypatch.setattr(ocr, "IS_FROZEN", True)
    monkeypatch.setattr(ocr, "PROJECT_ROOT", tmp_path)
    load_reader(make_settings(), reader_factory=factory, cuda_available=False)
    assert calls[0][1]["model_storage_directory"] == str(tmp_path / "models" / "easyocr")
    assert calls[0][1]["download_enabled"] is False


def test_reader_retries_then_succeeds_with_delay() -> None:
    calls = []
    sleeps = []

    def factory(languages, **kwargs):
        calls.append(kwargs)
        if len(calls) < 3:
            raise RuntimeError("model download hiccup")
        return DummyReader()

    settings = make_settings(ocr_load_attempts=3, ocr_load_retry_delay_s=0.5)
    reader = load_reader(settings, reader_factory=factory, cuda_available=False,
                         sleep=sleeps.append)
    assert isinstance(reader, DummyReader)
    assert len(calls) == 3
    assert sleeps == [0.5, 0.5]


def test_reader_failure_raises_clear_error() -> None:
    calls = []

    def factory(languages, **kwargs):
        calls.append(kwargs)
        raise RuntimeError("no network")

    settings = make_settings(ocr_load_attempts=2)
    with pytest.raises(OcrLoadError) as info:
        load_reader(settings, reader_factory=factory, cuda_available=False)
    assert "2" in str(info.value)
    assert "no network" in str(info.value)
    assert len(calls) == 2


def test_cuda_failure_falls_back_to_cpu() -> None:
    gpu_flags = []

    def factory(languages, **kwargs):
        gpu_flags.append(kwargs["gpu"])
        if kwargs["gpu"]:
            raise RuntimeError("CUDA out of memory")
        return DummyReader()

    settings = make_settings(ocr_load_attempts=2)
    reader = load_reader(settings, reader_factory=factory, cuda_available=True)
    assert isinstance(reader, DummyReader)
    assert gpu_flags == [True, True, False]


def test_cuda_requested_but_unavailable_goes_straight_to_cpu() -> None:
    gpu_flags = []

    def factory(languages, **kwargs):
        gpu_flags.append(kwargs["gpu"])
        return DummyReader()

    settings = make_settings(device="cuda")
    reader = load_reader(settings, reader_factory=factory, cuda_available=False)
    assert isinstance(reader, DummyReader)
    assert gpu_flags == [False]


def test_recognize_joins_lines_and_keeps_confidences() -> None:
    reader = DummyReader([
        ([[0, 0], [1, 0], [1, 1], [0, 1]], "Привет", 0.9),
        ([[0, 2], [1, 2], [1, 3], [0, 3]], "мир", 0.8),
    ])
    result = recognize(reader, "image-path")
    assert reader.images == ["image-path"]
    assert result == OcrResult(
        text="Привет мир",
        lines=(OcrLine("Привет", 0.9), OcrLine("мир", 0.8)),
    )


def test_recognize_handles_empty_and_short_items() -> None:
    reader = DummyReader([
        ([[0, 0]], "one"),
        ([[0, 0]], ""),
        "malformed",
    ])
    result = recognize(reader, "x")
    assert result.text == "one"
    assert tuple(line.text for line in result.lines) == ("one",)


def test_recognize_empty_result() -> None:
    assert recognize(DummyReader([]), "x") == OcrResult(text="", lines=())


def test_recognize_merges_line_boxes_and_detects_paragraph_gap() -> None:
    reader = LayoutReader([
        (_box(0, 50, 100, 60), "Третья строка", 0.7),
        (_box(0, 0, 90, 10), "Первая", 0.9),
        (_box(100, 1, 200, 11), "строка", 0.8),
        (_box(0, 12, 100, 22), "Вторая строка", 0.6),
    ])
    result = recognize(reader, "image-path")
    assert reader.calls == [("image-path", 2.0)]
    assert result.text == "Первая строка Вторая строка\n\nТретья строка"
    assert result.lines == (
        OcrLine("Первая строка", 0.85),
        OcrLine("Вторая строка", 0.6),
        OcrLine("Третья строка", 0.7),
    )


def test_recognize_does_not_invent_paragraphs_for_tiny_boxes() -> None:
    reader = LayoutReader([
        (_box(0, 0, 10, 1), "Первая", 0.9),
        (_box(0, 3, 10, 4), "Вторая", 0.8),
    ])
    result = recognize(reader, "image-path")
    assert result.text == "Первая Вторая"
