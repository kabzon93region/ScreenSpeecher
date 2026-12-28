"""EasyOCR loading with retries/device fallback and recognition helpers."""
from __future__ import annotations

import inspect
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Sequence, Tuple

from screenspeecher.config import IS_FROZEN, PROJECT_ROOT, Settings
from screenspeecher.upscale import resolve_device

logger = logging.getLogger(__name__)

ReaderFactory = Callable[..., Any]

# EasyOCR's default gap threshold splits a text line into many short boxes, so
# sentence punctuation at box edges is often lost. A larger threshold merges
# boxes that belong to one visual line before recognition.
_OCR_WIDTH_THS = 2.0
# Tiny synthetic boxes (for example in unit tests) are not real text lines.
_MIN_LAYOUT_LINE_HEIGHT = 4.0
# A paragraph gap is a jump in line centres well above the usual line pitch.
_PARAGRAPH_EXTRA_GAP_FACTOR = 0.5
_MIN_PARAGRAPH_EXTRA_GAP = 3.0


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


class _Entry:
    __slots__ = ("line", "bounds", "center", "x0", "x1", "y0", "y1")

    def __init__(self, line: OcrLine, bounds: Tuple[float, float, float, float]) -> None:
        self.line = line
        self.bounds = bounds
        self.x0, self.y0, self.x1, self.y1 = bounds
        self.center = (self.y0 + self.y1) / 2.0


def _default_reader_factory(languages: Sequence[str], **kwargs: Any) -> Any:
    import easyocr

    return easyocr.Reader(list(languages), **kwargs)


def _create_reader(
    settings: Settings, factory: ReaderFactory, *, gpu: bool,
) -> Any:
    kwargs: dict[str, Any] = {
        "gpu": gpu,
        "detect_network": settings.ocr_detect_network,
        "recog_network": settings.ocr_recog_network,
        "verbose": False,
    }
    if IS_FROZEN:
        kwargs["model_storage_directory"] = str(PROJECT_ROOT / "models" / "easyocr")
        kwargs["download_enabled"] = False
    return factory(list(settings.ocr_langs), **kwargs)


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


def _readtext(reader: Any, image: Any) -> Any:
    """Call EasyOCR while keeping simple test readers compatible."""
    method = reader.readtext
    parameters: Sequence[inspect.Parameter]
    try:
        parameters = tuple(inspect.signature(method).parameters.values())
    except (TypeError, ValueError):
        parameters = ()
    accepts_width = any(p.name == "width_ths" for p in parameters)
    accepts_kwargs = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters)
    if accepts_width or accepts_kwargs:
        return method(image, width_ths=_OCR_WIDTH_THS)
    return method(image)


def _item_bounds(item: Any) -> Optional[Tuple[float, float, float, float]]:
    if not isinstance(item, (list, tuple)) or not item:
        return None
    bbox = item[0]
    try:
        xs = [float(point[0]) for point in bbox]
        ys = [float(point[1]) for point in bbox]
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    if not xs or not ys:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def _group_entries(entries: Sequence[_Entry]) -> Optional[List[dict]]:
    """Group OCR boxes into visual lines ordered top-to-bottom."""
    heights = sorted(entry.y1 - entry.y0 for entry in entries)
    if not heights:
        return None
    typical_height = heights[len(heights) // 2]
    max_center_delta = max(1.0, typical_height * 0.5)
    groups: List[dict] = []
    for entry in sorted(entries, key=lambda item: (item.center, item.x0)):
        best: Optional[dict] = None
        best_delta = max_center_delta
        for group in groups:
            delta = abs(entry.center - group["center"])
            if delta <= best_delta:
                best = group
                best_delta = delta
        if best is None:
            groups.append({
                "entries": [entry],
                "center": entry.center,
                "y0": entry.y0,
                "y1": entry.y1,
            })
        else:
            best["entries"].append(entry)
            count = len(best["entries"])
            best["center"] += (entry.center - best["center"]) / count
            best["y0"] = min(best["y0"], entry.y0)
            best["y1"] = max(best["y1"], entry.y1)
    for group in groups:
        group["entries"].sort(key=lambda item: item.x0)
    groups.sort(key=lambda item: item["center"])
    return groups


def recognize(reader: Any, image: Any) -> OcrResult:
    """Run OCR, group boxes into visual lines and keep paragraph gaps."""
    raw = _readtext(reader, image)
    lines: List[OcrLine] = []
    entries: List[_Entry] = []
    for item in raw or []:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        text = str(item[1])
        confidence = float(item[2]) if len(item) > 2 else 0.0
        if not text:
            continue
        line = OcrLine(text=text, confidence=confidence)
        lines.append(line)
        bounds = _item_bounds(item)
        if bounds is not None:
            entries.append(_Entry(line, bounds))
    if not lines:
        return OcrResult(text="", lines=())

    groups = _group_entries(entries) if len(entries) == len(lines) else None
    if groups is None:
        return OcrResult(text=" ".join(line.text for line in lines),
                         lines=tuple(lines))

    heights = sorted(entry.y1 - entry.y0 for entry in entries)
    typical_height = heights[len(heights) // 2]
    paragraph_breaks: List[bool] = [False] * len(groups)
    if typical_height >= _MIN_LAYOUT_LINE_HEIGHT and len(groups) >= 2:
        spacings = [
            groups[index]["center"] - groups[index - 1]["center"]
            for index in range(1, len(groups))
        ]
        sorted_spacings = sorted(spacings)
        typical_spacing = sorted_spacings[(len(sorted_spacings) - 1) // 2]
        min_extra = max(
            typical_height * _PARAGRAPH_EXTRA_GAP_FACTOR,
            _MIN_PARAGRAPH_EXTRA_GAP,
        )
        for index in range(1, len(groups)):
            spacing = spacings[index - 1]
            box_gap = groups[index]["y0"] - groups[index - 1]["y1"]
            is_break = spacing > typical_spacing + min_extra
            if len(groups) == 2 and box_gap > typical_height * 0.5:
                is_break = True
            paragraph_breaks[index] = is_break

    text_parts: List[str] = []
    layout_lines: List[OcrLine] = []
    for index, group in enumerate(groups):
        group_entries = group["entries"]
        group_text = " ".join(entry.line.text for entry in group_entries)
        confidence = sum(
            entry.line.confidence for entry in group_entries
        ) / len(group_entries)
        layout_lines.append(
            OcrLine(text=group_text, confidence=round(confidence, 6))
        )
        if index:
            text_parts.append("\n\n" if paragraph_breaks[index] else " ")
        text_parts.append(group_text)
    layout_text = "".join(text_parts).strip()
    logger.debug(
        "OCR layout: boxes=%d lines=%d paragraphs=%d",
        len(entries), len(groups), sum(1 for flag in paragraph_breaks if flag),
    )
    return OcrResult(text=layout_text, lines=tuple(layout_lines))


__all__ = [
    "OcrLine", "OcrLoadError", "OcrResult", "load_reader", "recognize",
]
