from __future__ import annotations

from dataclasses import replace

import pytest

from screenspeecher.config import Settings
from screenspeecher.ocr import OcrLine, OcrLoadError, OcrResult, load_reader, recognize


class DummyReader:
    def __init__(self, result=None) -> None:
        self.result = result or []
        self.images = []

    def readtext(self, image):
        self.images.append(image)
        return self.result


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
