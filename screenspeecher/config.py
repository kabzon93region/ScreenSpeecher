"""Paths, modes and limits for ScreenSpeecher."""
from __future__ import annotations

import json
import logging
import math
import os
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, Mapping, Optional, Tuple, Union

logger = logging.getLogger(__name__)

APP_NAME = "ScreenSpeecher"
IS_FROZEN = bool(getattr(sys, "frozen", False))
# In a PyInstaller build resources live beside the extracted package (or in
# _internal for onedir); in a source checkout they live in the project root.
PROJECT_ROOT = (
    Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    if IS_FROZEN else Path(__file__).resolve().parent.parent
)
VALID_UPSCALE_MODES: Tuple[str, ...] = ("quality", "balanced", "fast")
VALID_DEVICES: Tuple[str, ...] = ("auto", "cpu", "cuda")
VALID_TTS_RATES: Tuple[str, ...] = ("medium", "fast")
VALID_TTS_SPEAKERS: Tuple[str, ...] = (
    "xenia", "kseniya", "baya", "aidar", "eugene",
)
DEFAULT_UPSCALE_MODE = "balanced"
DEFAULT_DEVICE = "auto"
DEFAULT_TTS_RATE = "fast"
DEFAULT_TTS_SPEAKER = "xenia"
PREFS_FILENAME = "settings.json"

ENV_UPSCALE_MODE = "SCREENSPEECHER_UPSCALE_MODE"
ENV_DEVICE = "SCREENSPEECHER_DEVICE"
ENV_KEEP_DEBUG_IMAGES = "SCREENSPEECHER_KEEP_DEBUG_IMAGES"
ENV_RETENTION_DAYS = "SCREENSPEECHER_RETENTION_DAYS"
ENV_MAX_STORAGE_MB = "SCREENSPEECHER_MAX_STORAGE_MB"
ENV_MAX_TTS_CHARS = "SCREENSPEECHER_MAX_TTS_CHARS"
ENV_TTS_CHUNK_CHARS = "SCREENSPEECHER_TTS_CHUNK_CHARS"
ENV_TTS_RATE = "SCREENSPEECHER_TTS_RATE"
ENV_UPSCALE_MAX_OUTPUT_MP = "SCREENSPEECHER_UPSCALE_MAX_OUTPUT_MP"
ENV_BALANCED_SR_MAX_PIXELS = "SCREENSPEECHER_BALANCED_SR_MAX_PIXELS"
ENV_BALANCED_LANCZOS_MAX_PIXELS = "SCREENSPEECHER_BALANCED_LANCZOS_MAX_PIXELS"


def _local_app_data(env: Mapping[str, str]) -> Path:
    base = env.get("LOCALAPPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / "AppData" / "Local" / APP_NAME


def _default_data_dir(name: str) -> Path:
    """Return the writable task directory (source root or LocalAppData)."""
    if IS_FROZEN:
        return _local_app_data(os.environ) / name
    return PROJECT_ROOT / name


@dataclass(frozen=True)
class Settings:
    project_root: Path = PROJECT_ROOT
    dict_path: Path = PROJECT_ROOT / "russian-dict.txt"
    tts_model_path: Path = PROJECT_ROOT / "model.pt"
    sr_weights_path: Path = PROJECT_ROOT / "RealESRGAN_x4plus_anime_6B.pth"
    worked_dir: Path = field(default_factory=lambda: _default_data_dir("Worked"))
    temp_dir: Path = field(default_factory=lambda: _default_data_dir("tmp"))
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
    tts_speaker: str = DEFAULT_TTS_SPEAKER
    tts_sample_rate: int = 48000
    tts_rate: str = DEFAULT_TTS_RATE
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


def preferences_path(local_app_data_dir: Union[str, Path]) -> Path:
    """Return the JSON file used for small user preferences."""
    return Path(local_app_data_dir) / PREFS_FILENAME


def _load_tts_preference(local_app_data_dir: Union[str, Path], key: str,
                         allowed: Tuple[str, ...]) -> Optional[str]:
    path = preferences_path(local_app_data_dir)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        logger.warning("Cannot read preferences %s: %s", path, exc)
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.warning("Ignoring invalid preferences %s: %s", path, exc)
        return None
    if not isinstance(data, dict):
        logger.warning("Ignoring invalid preferences %s: expected an object", path)
        return None
    value = data.get(key)
    if value is None:
        return None
    if value not in allowed:
        logger.warning("Ignoring invalid saved %s=%r in %s", key, value, path)
        return None
    return str(value)


def _save_tts_preference(local_app_data_dir: Union[str, Path], key: str,
                         value: str, allowed: Tuple[str, ...],
                         label: str) -> None:
    if value not in allowed:
        raise ValueError(f"Unsupported {label}: {value!r}")
    path = preferences_path(local_app_data_dir)
    data: Dict[str, object] = {}
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        pass
    except OSError as exc:
        logger.warning("Cannot read preferences %s: %s; replacing", path, exc)
    else:
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError as exc:
            logger.warning("Invalid preferences %s: %s; replacing", path, exc)
        else:
            if isinstance(loaded, dict):
                data = loaded
            else:
                logger.warning("Invalid preferences %s: expected an object; replacing", path)
    data[key] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    try:
        tmp_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        tmp_path.replace(path)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError as cleanup_exc:
            logger.warning("Cannot remove temporary preferences %s: %s",
                           tmp_path, cleanup_exc)
        raise


def load_tts_rate_preference(local_app_data_dir: Union[str, Path]) -> Optional[str]:
    """Read the saved speaking speed, returning ``None`` if absent/invalid."""
    return _load_tts_preference(local_app_data_dir, "tts_rate", VALID_TTS_RATES)


def save_tts_rate_preference(local_app_data_dir: Union[str, Path],
                             rate: str) -> None:
    """Persist ``rate`` atomically while keeping other preference keys."""
    _save_tts_preference(local_app_data_dir, "tts_rate", rate,
                         VALID_TTS_RATES, "TTS rate")


def load_tts_speaker_preference(
    local_app_data_dir: Union[str, Path],
) -> Optional[str]:
    """Read the saved voice, returning ``None`` if it is absent/invalid."""
    return _load_tts_preference(local_app_data_dir, "tts_speaker",
                                VALID_TTS_SPEAKERS)


def save_tts_speaker_preference(local_app_data_dir: Union[str, Path],
                                speaker: str) -> None:
    """Persist ``speaker`` atomically while keeping other preference keys."""
    _save_tts_preference(local_app_data_dir, "tts_speaker", speaker,
                         VALID_TTS_SPEAKERS, "TTS speaker")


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
    tts_rate = _env_choice(values, ENV_TTS_RATE, DEFAULT_TTS_RATE, VALID_TTS_RATES)
    max_tts_chars = _env_int(values, ENV_MAX_TTS_CHARS, defaults.max_tts_chars,
                             100, 100_000)
    chunk_chars = _env_int(values, ENV_TTS_CHUNK_CHARS, defaults.tts_chunk_chars,
                           50, max_tts_chars)
    return replace(
        defaults,
        local_app_data_dir=local_dir,
        logs_dir=local_dir / "logs",
        worked_dir=(local_dir / "Worked" if IS_FROZEN else defaults.worked_dir),
        temp_dir=(local_dir / "tmp" if IS_FROZEN else defaults.temp_dir),
        upscale_mode=mode,
        device=device,
        tts_rate=tts_rate,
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
    "Settings", "load_settings", "PROJECT_ROOT", "IS_FROZEN", "VALID_UPSCALE_MODES",
    "VALID_DEVICES", "VALID_TTS_RATES", "VALID_TTS_SPEAKERS",
    "DEFAULT_UPSCALE_MODE", "DEFAULT_DEVICE", "DEFAULT_TTS_RATE",
    "DEFAULT_TTS_SPEAKER", "PREFS_FILENAME", "preferences_path",
    "load_tts_rate_preference", "save_tts_rate_preference",
    "load_tts_speaker_preference", "save_tts_speaker_preference",
]
