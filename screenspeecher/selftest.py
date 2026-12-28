"""Offline diagnostic for the packaged application resources.

Usage (from a source checkout or a built executable)::

    ScreenSpeecher.exe --self-test --report path/to/report.json

The check loads every bundled model and verifies that the heavy dependencies
can actually run without network access.  It is used by the release build
verification and by support requests; it does not start the GUI event loop.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from screenspeecher import __version__
from screenspeecher.config import IS_FROZEN, PROJECT_ROOT, load_settings


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ScreenSpeecher --self-test",
        description="Verify the bundled ScreenSpeecher resources offline.",
    )
    parser.add_argument("--self-test", action="store_true", help="run the checks")
    parser.add_argument(
        "--report", type=Path, default=None,
        help="where to write the JSON report (default: logs/self-test.json)",
    )
    return parser


def _image_bytes_check(paths: Dict[str, Path]) -> Dict[str, Any]:
    details: Dict[str, Any] = {}
    for label, path in paths.items():
        if not path.exists():
            raise FileNotFoundError(f"{label}: {path}")
        if path.is_file():
            size = path.stat().st_size
            if size <= 0:
                raise ValueError(f"{label}: empty file {path}")
            details[label] = {"path": str(path), "bytes": size}
        else:
            details[label] = {"path": str(path), "dir": True}
    return details


def _check_ocr(settings: Any) -> Dict[str, Any]:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    from screenspeecher.ocr import recognize, load_reader

    reader = load_reader(settings, cuda_available=False)
    image = Image.new("RGB", (520, 140), "white")
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 44)
    except OSError:
        font = ImageFont.load_default()
    ImageDraw.Draw(image).text((12, 24), "Проверка OCR 123", fill="black", font=font)
    bgr = np.asarray(image)[:, :, ::-1].copy()
    result = recognize(reader, bgr)
    return {
        "language": list(settings.ocr_langs),
        "detect_network": settings.ocr_detect_network,
        "recog_network": settings.ocr_recog_network,
        "recognized": result.text,
    }


def _check_tts(settings: Any) -> Dict[str, Any]:
    from screenspeecher.tts import load_tts

    tts = load_tts(settings)
    audio = tts.synthesize("Проверка связи.")
    if audio.ndim != 1 or audio.size == 0:
        raise ValueError("TTS returned empty audio")
    return {
        "speaker": tts.speaker,
        "rate": tts.rate,
        "samples": int(audio.size),
        "seconds": round(float(audio.size) / float(tts.sample_rate), 3),
    }


def _check_stresser() -> Dict[str, Any]:
    from screenspeecher.stresser import load_ruaccent_stresser

    stresser = load_ruaccent_stresser()
    text = "Молоко и все пришли."
    stressed = stresser.stress_text(text)
    if "+" not in stressed:
        raise ValueError(f"RUAccent returned no stress mark: {stressed!r}")
    return {"input": text, "output": stressed}


def _check_dictionary(settings: Any) -> Dict[str, Any]:
    from screenspeecher.textproc import load_dictionary

    words = load_dictionary(settings.dict_path)
    if len(words) < 100_000:
        raise ValueError(f"dictionary is unexpectedly small: {len(words)} words")
    return {"words": len(words), "path": str(settings.dict_path)}


def _check_upscaler(settings: Any) -> Dict[str, Any]:
    from PIL import Image

    from screenspeecher.upscale import Upscaler

    upscaler = Upscaler(settings.sr_weights_path, device_preference="cpu")
    upscaler.load_model()
    outcome = upscaler.process(Image.new("RGB", (64, 64), "white"), mode="balanced")
    return {
        "loaded_device": upscaler.loaded_device,
        "input": [64, 64],
        "output": list(outcome.image.size),
        "used_sr": bool(outcome.used_sr),
    }


def _check_audio() -> Dict[str, Any]:
    import sounddevice as sd
    import soundfile as sf

    version, description = sd.get_portaudio_version()
    devices = sd.query_devices() or []
    return {
        "sounddevice": sd.__version__,
        "portaudio": description,
        "soundfile": sf.__version__,
        "libsndfile": sf.__libsndfile_version__,
        "output_devices": sum(
            1 for item in devices if int(item.get("max_output_channels", 0)) > 0
        ),
    }


def _check_tk() -> Dict[str, Any]:
    import tkinter as tk

    root = tk.Tk()
    try:
        root.withdraw()
        root.update_idletasks()
        geometry = root.geometry()
    finally:
        root.destroy()
    return {"geometry": geometry, "tcl": tk.TclVersion, "tk": tk.TkVersion}


def _check_capture() -> Dict[str, Any]:
    from screenspeecher.capture import get_screen_size, take_screenshot

    width, height = get_screen_size()
    if width <= 0 or height <= 0:
        raise ValueError(f"invalid screen size: {width}x{height}")
    crop_width, crop_height = min(64, width), min(64, height)
    shot = take_screenshot((0, 0, crop_width, crop_height))
    if shot.size != (crop_width, crop_height):
        raise ValueError(f"unexpected screenshot size: {shot.size}")
    return {"screen": f"{width}x{height}", "screenshot": list(shot.size)}


def _run(name: str, checks: List[Dict[str, Any]], function: Callable[[], Any]) -> None:
    started = time.perf_counter()
    try:
        detail = function()
        ok = True
        error = None
    except Exception as exc:  # noqa: BLE001 - diagnostic report should contain every failure
        ok = False
        detail = None
        error = {
            "type": type(exc).__name__,
            "message": str(exc),
            "traceback": traceback.format_exc(),
        }
    checks.append({
        "name": name,
        "ok": ok,
        "seconds": round(time.perf_counter() - started, 3),
        "detail": detail,
        "error": error,
    })


def main(argv: Optional[Sequence[str]] = None) -> int:
    # A windowed PyInstaller build has no console streams. Libraries may write
    # warnings to stderr, so route them to the null device in that case.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    args = _parser().parse_args(list(argv) if argv is not None else None)
    settings = load_settings()
    settings.ensure_directories()
    report_path = args.report or (settings.logs_dir / "self-test.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    checks: List[Dict[str, Any]] = []

    resources = {
        "tts_model": Path(settings.tts_model_path),
        "sr_weights": Path(settings.sr_weights_path),
        "dictionary": Path(settings.dict_path),
        "icon": PROJECT_ROOT / "assets" / "ScreenSpeecher.ico",
    }
    if IS_FROZEN:
        easyocr_dir = PROJECT_ROOT / "models" / "easyocr"
        resources["easyocr_craft"] = easyocr_dir / "craft_mlt_25k.pth"
        resources["easyocr_cyrillic"] = easyocr_dir / "cyrillic_g2.pth"
        ruaccent_dir = PROJECT_ROOT / "ruaccent"
        resources["ruaccent"] = ruaccent_dir
        resources["ruaccent_small"] = (
            ruaccent_dir / "ruaccent--accentuator-v2" / "main"
        )
    _run("resources", checks, lambda: _image_bytes_check(resources))
    _run("dictionary", checks, lambda: _check_dictionary(settings))
    _run("ocr", checks, lambda: _check_ocr(settings))
    _run("tts", checks, lambda: _check_tts(settings))
    _run("ruaccent", checks, _check_stresser)
    _run("upscaler", checks, lambda: _check_upscaler(settings))
    _run("audio", checks, _check_audio)
    _run("tkinter", checks, _check_tk)
    _run("capture", checks, _check_capture)

    report = {
        "version": __version__,
        "frozen": IS_FROZEN,
        "project_root": str(PROJECT_ROOT),
        "report_path": str(report_path),
        "ok": all(check["ok"] for check in checks),
        "checks": checks,
    }
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return 0 if report["ok"] else 1


__all__ = ["main"]
