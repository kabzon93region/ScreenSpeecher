"""Paths, modes and limits for ScreenSpeecher."""
from __future__ import annotations

import logging
import math
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Mapping, Optional, Tuple, Union

logger = logging.getLogger(__name__)

APP_NAME = "ScreenSpeecher"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
VALID_UPSCALE_MODES: Tuple[str, ...] = ("quality", "balanced", "fast")
VALID_DEVICES: Tuple[str, ...] = ("auto", "cpu", "cuda")
DEFAULT_UPSCALE_MODE = "balanced"
DEFAULT_DEVICE = "auto"

ENV_UPSCALE_MODE = "SCREENSPEECHER_UPSCALE_MODE"
ENV_DEVICE = "SCREENSPEECHER_DEVICE"
ENV_KEEP_DEBUG_IMAGES = "SCREENSPEECHER_KEEP_DEBUG_IMAGES"
ENV_RETENTION_DAYS = "SCREENSPEECHER_RETENTION_DAYS"
ENV_MAX_STORAGE_MB = "SCREENSPEECHER_MAX_STORAGE_MB"
ENV_MAX_TTS_CHARS = "SCREENSPEECHER_MAX_TTS_CHARS"
ENV_TTS_CHUNK_CHARS = "SCREENSPEECHER_TTS_CHUNK_CHARS"
ENV_UPSCALE_MAX_OUTPUT_MP = "SCREENSPEECHER_UPSCALE_MAX_OUTPUT_MP"
ENV_BALANCED_SR_MAX_PIXELS = "SCREENSPEECHER_BALANCED_SR_MAX_PIXELS"
ENV_BALANCED_LANCZOS_MAX_PIXELS = "SCREENSPEECHER_BALANCED_LANCZOS_MAX_PIXELS"


def _local_app_data(env: Mapping[str, str]) -> Path:
    base = env.get("LOCALAPPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / "AppData" / "Local" / APP_NAME


@dataclass(frozen=True)
class Settings:
    project_root: Path = PROJECT_ROOT
    dict_path: Path = PROJECT_ROOT / "russian-dict.txt"
    tts_model_path: Path = PROJECT_ROOT / "model.pt"
    sr_weights_path: Path = PROJECT_ROOT / "RealESRGAN_x4plus_anime_6B.pth"
    worked_dir: Path = PROJECT_ROOT / "Worked"
    temp_dir: Path = PROJECT_ROOT / "tmp"
    local_app_data_dir: Path = field(
        default_factory=lambda: _local_app_data(os.environ)
    )
    logs_dir: Path = field(
        default_factory=lambda: _local_app_data(os.environ) / "logs"
    )
    upscale_mode: str = DEFAULT_UPSCALE_MODE
    upscale_max_output_mp: float = 4.0
    balanced_sr_max_pixels: int = 90_000
    balanced_lanczos_max_pixels: int = 250_000
    device: str = DEFAULT_DEVICE
    keep_debug_images: bool = False
    retention_days: int = 7
    max_storage_mb: int = 500
    max_tts_chars: int = 6000
    tts_chunk_chars: int = 350
    ocr_langs: Tuple[str, ...] = ("ru", "en")
    ocr_detect_network: str = "craft"
    ocr_recog_network: str = "standard"
    tts_speaker: str = "kseniya"
    tts_sample_rate: int = 48000
    download_timeout_s: float = 60.0
    download_retries: int = 3
    ocr_load_attempts: int = 3
    ocr_load_retry_delay_s: float = 2.0

    def ensure_directories(self) -> None:
        for path in (self.worked_dir, self.temp_dir, self.logs_dir,
                     self.local_app_data_dir):
            path.mkdir(parents=True, exist_ok=True)


def _env_int(env: Mapping[str, str], name: str, default: int,
             minimum: int, maximum: Optional[int] = None) -> int:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        logger.warning("ignoring invalid %s=%r; using %s", name, raw, default)
        return default
    if value < minimum or (maximum is not None and value > maximum):
        logger.warning("ignoring out-of-range %s=%r; using %s", name, raw, default)
        return default
    return value


def _env_float(env: Mapping[str, str], name: str, default: float,
               minimum: float, maximum: Optional[float] = None) -> float:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip().replace(",", "."))
    except ValueError:
        logger.warning("ignoring invalid %s=%r; using %s", name, raw, default)
        return default
    if not math.isfinite(value):
        logger.warning("ignoring non-finite %s=%r; using %s", name, raw, default)
        return default
    if value < minimum or (maximum is not None and value > maximum):
        logger.warning("ignoring out-of-range %s=%r; using %s", name, raw, default)
        return default
    return value


def _env_bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on", "да"}:
        return True
    if value in {"0", "false", "no", "off", "нет"}:
        return False
    logger.warning("ignoring invalid %s=%r; using %s", name, raw, default)
    return default


def _env_choice(env: Mapping[str, str], name: str, default: str,
                allowed: Tuple[str, ...]) -> str:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in allowed:
        return value
    logger.warning("ignoring invalid %s=%r; using %s", name, raw, default)
    return default


def load_settings(env: Optional[Mapping[str, str]] = None) -> Settings:
    """Build settings from defaults and optional environment overrides.

    Invalid values are reported and replaced by defaults so a typo in an
    environment variable cannot prevent the application from starting.
    """
    values = os.environ if env is None else env
    defaults = Settings()
    local_dir = _local_app_data(values)
    mode = _env_choice(values, ENV_UPSCALE_MODE, DEFAULT_UPSCALE_MODE,
                       VALID_UPSCALE_MODES)
    device = _env_choice(values, ENV_DEVICE, DEFAULT_DEVICE, VALID_DEVICES)
    max_tts_chars = _env_int(values, ENV_MAX_TTS_CHARS, defaults.max_tts_chars,
                             100, 100_000)
    chunk_chars = _env_int(values, ENV_TTS_CHUNK_CHARS, defaults.tts_chunk_chars,
                           50, max_tts_chars)
    return replace(
        defaults,
        local_app_data_dir=local_dir,
        logs_dir=local_dir / "logs",
        upscale_mode=mode,
        device=device,
        upscale_max_output_mp=_env_float(
            values, ENV_UPSCALE_MAX_OUTPUT_MP, defaults.upscale_max_output_mp,
            0.25, 64.0,
        ),
        balanced_sr_max_pixels=_env_int(
            values, ENV_BALANCED_SR_MAX_PIXELS, defaults.balanced_sr_max_pixels,
            0, 10_000_000,
        ),
        balanced_lanczos_max_pixels=_env_int(
            values, ENV_BALANCED_LANCZOS_MAX_PIXELS,
            defaults.balanced_lanczos_max_pixels, 0, 10_000_000,
        ),
        keep_debug_images=_env_bool(values, ENV_KEEP_DEBUG_IMAGES,
                                    defaults.keep_debug_images),
        retention_days=_env_int(values, ENV_RETENTION_DAYS,
                                defaults.retention_days, 1, 3650),
        max_storage_mb=_env_int(values, ENV_MAX_STORAGE_MB,
                                defaults.max_storage_mb, 10, 100_000),
        max_tts_chars=max_tts_chars,
        tts_chunk_chars=chunk_chars,
    )


__all__ = [
    "Settings", "load_settings", "PROJECT_ROOT", "VALID_UPSCALE_MODES",
    "VALID_DEVICES", "DEFAULT_UPSCALE_MODE", "DEFAULT_DEVICE",
]
