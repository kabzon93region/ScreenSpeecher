"""EasyOCR loading with retries/device fallback and recognition helpers."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Sequence, Tuple

from screenspeecher.config import Settings
from screenspeecher.upscale import resolve_device

logger = logging.getLogger(__name__)

ReaderFactory = Callable[..., Any]


class OcrLoadError(RuntimeError):
    """EasyOCR could not be initialized (models missing, network, CUDA...)."""


@dataclass(frozen=True)
class OcrLine:
    text: str
    confidence: float


@dataclass(frozen=True)
class OcrResult:
    text: str
    lines: Tuple[OcrLine, ...]


def _default_reader_factory(languages: Sequence[str], **kwargs: Any) -> Any:
    import easyocr

    return easyocr.Reader(list(languages), **kwargs)


def _create_reader(
    settings: Settings, factory: ReaderFactory, *, gpu: bool,
) -> Any:
    return factory(
        list(settings.ocr_langs),
        gpu=gpu,
        detect_network=settings.ocr_detect_network,
        recog_network=settings.ocr_recog_network,
        verbose=False,
    )


def load_reader(
    settings: Settings,
    *,
    reader_factory: Optional[ReaderFactory] = None,
    cuda_available: Optional[bool] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """Create EasyOCR Reader with retries and CUDA -> CPU fallback.

    Every CUDA failure is retried on CPU before raising.  A separate clear
    exception is used so the UI can show the reason and offer a Retry button.
    """
    factory = reader_factory or _default_reader_factory
    resolved_device, device_reason = resolve_device(
        settings.device, cuda_available=cuda_available
    )
    if device_reason:
        logger.warning("EasyOCR device: %s", device_reason)
    devices = ["cuda", "cpu"] if resolved_device == "cuda" else ["cpu"]
    attempts = max(1, int(settings.ocr_load_attempts))
    delay = max(0.0, float(settings.ocr_load_retry_delay_s))
    last_error: Optional[BaseException] = None
    total_attempts = 0
    for device in devices:
        for attempt in range(1, attempts + 1):
            total_attempts += 1
            try:
                reader = _create_reader(settings, factory, gpu=(device == "cuda"))
                if device == "cpu" and resolved_device == "cuda":
                    logger.warning("EasyOCR is running on CPU after CUDA failure")
                logger.info("EasyOCR loaded (device=%s, attempt=%d)", device, attempt)
                return reader
            except Exception as exc:  # noqa: BLE001 - wrapped into OcrLoadError
                last_error = exc
                logger.warning(
                    "EasyOCR load failed on %s (attempt %d/%d): %s",
                    device, attempt, attempts, exc,
                )
                if attempt < attempts and delay:
                    sleep(delay)
    raise OcrLoadError(
        f"Не удалось загрузить EasyOCR после {total_attempts} попыток: {last_error}"
    ) from last_error


def recognize(reader: Any, image: Any) -> OcrResult:
    """Run OCR and join lines with spaces in the traditional order."""
    raw = reader.readtext(image)
    lines: List[OcrLine] = []
    for item in raw or []:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        text = str(item[1])
        confidence = float(item[2]) if len(item) > 2 else 0.0
        if text:
            lines.append(OcrLine(text=text, confidence=confidence))
    return OcrResult(
        text=" ".join(line.text for line in lines),
        lines=tuple(lines),
    )


__all__ = [
    "OcrLine", "OcrLoadError", "OcrResult", "load_reader", "recognize",
]
