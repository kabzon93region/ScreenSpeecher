"""Tests for settings defaults, environment overrides and validation."""
from __future__ import annotations

import logging
from pathlib import Path

import pytest

from screenspeecher import config
from screenspeecher.config import (
    ENV_BALANCED_LANCZOS_MAX_PIXELS,
    ENV_BALANCED_SR_MAX_PIXELS,
    ENV_DEVICE,
    ENV_KEEP_DEBUG_IMAGES,
    ENV_MAX_STORAGE_MB,
    ENV_MAX_TTS_CHARS,
    ENV_RETENTION_DAYS,
    ENV_TTS_CHUNK_CHARS,
    ENV_UPSCALE_MAX_OUTPUT_MP,
    ENV_UPSCALE_MODE,
    Settings,
    load_settings,
)


def test_defaults_are_relative_to_project_and_balanced():
    root = Path(config.__file__).resolve().parent.parent
    assert config.PROJECT_ROOT == root
    assert config.DEFAULT_UPSCALE_MODE == "balanced"
    assert config.DEFAULT_DEVICE == "auto"
    assert root / "russian-dict.txt" == Settings().dict_path
    assert root / "model.pt" == Settings().tts_model_path
    assert root / "Worked" == Settings().worked_dir
    assert root / "tmp" == Settings().temp_dir
    assert Settings().upscale_mode == "balanced"
    assert Settings().device == "auto"


def test_local_app_data_and_logs_dir_from_env():
    env = {"LOCALAPPDATA": r"X:\FakeLocal"}
    settings = load_settings(env)
    assert settings.local_app_data_dir == Path(r"X:\FakeLocal") / "ScreenSpeecher"
    assert settings.logs_dir == settings.local_app_data_dir / "logs"


def test_valid_environment_overrides():
    env = {
        ENV_UPSCALE_MODE: "fast",
        ENV_DEVICE: "cpu",
        ENV_KEEP_DEBUG_IMAGES: "true",
        ENV_RETENTION_DAYS: "14",
        ENV_MAX_STORAGE_MB: "750",
        ENV_MAX_TTS_CHARS: "5000",
        ENV_TTS_CHUNK_CHARS: "300",
        ENV_UPSCALE_MAX_OUTPUT_MP: "2,5",
        ENV_BALANCED_SR_MAX_PIXELS: "12345",
        ENV_BALANCED_LANCZOS_MAX_PIXELS: "54321",
    }
    settings = load_settings(env)
    assert settings.upscale_mode == "fast"
    assert settings.device == "cpu"
    assert settings.keep_debug_images is True
    assert settings.retention_days == 14
    assert settings.max_storage_mb == 750
    assert settings.max_tts_chars == 5000
    assert settings.tts_chunk_chars == 300
    assert settings.upscale_max_output_mp == 2.5
    assert settings.balanced_sr_max_pixels == 12345
    assert settings.balanced_lanczos_max_pixels == 54321


@pytest.mark.parametrize("raw, expected", [
    ("1", True), ("true", True), ("YES", True), ("on", True), ("да", True),
    ("0", False), ("false", False), ("NO", False), ("off", False), ("нет", False),
])
def test_boolean_environment_values(raw, expected):
    assert load_settings({ENV_KEEP_DEBUG_IMAGES: raw}).keep_debug_images is expected


def test_invalid_values_fall_back_with_warning(caplog):
    env = {
        ENV_UPSCALE_MODE: "turbo",
        ENV_DEVICE: "gpu-magic",
        ENV_KEEP_DEBUG_IMAGES: "maybe",
        ENV_RETENTION_DAYS: "0",
        ENV_MAX_STORAGE_MB: "1",
        ENV_MAX_TTS_CHARS: "abc",
        ENV_TTS_CHUNK_CHARS: "49",
        ENV_UPSCALE_MAX_OUTPUT_MP: "inf",
        ENV_BALANCED_SR_MAX_PIXELS: "-1",
        ENV_BALANCED_LANCZOS_MAX_PIXELS: "not-a-number",
    }
    with caplog.at_level(logging.WARNING, logger="screenspeecher.config"):
        settings = load_settings(env)
    assert settings.upscale_mode == "balanced"
    assert settings.device == "auto"
    assert settings.keep_debug_images is False
    assert settings.retention_days == 7
    assert settings.max_storage_mb == 500
    assert settings.max_tts_chars == 6000
    assert settings.tts_chunk_chars == 350
    assert settings.upscale_max_output_mp == 4.0
    assert settings.balanced_sr_max_pixels == 90000
    assert settings.balanced_lanczos_max_pixels == 250000
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == 10


def test_chunk_limit_uses_validated_max_tts_chars():
    settings = load_settings({ENV_MAX_TTS_CHARS: "200", ENV_TTS_CHUNK_CHARS: "250"})
    assert settings.max_tts_chars == 200
    # 250 > max_tts_chars, so the chunk value is rejected and the default is used.
    assert settings.tts_chunk_chars == 350


def test_nan_float_is_rejected(caplog):
    with caplog.at_level(logging.WARNING, logger="screenspeecher.config"):
        settings = load_settings({ENV_UPSCALE_MAX_OUTPUT_MP: "nan"})
    assert settings.upscale_max_output_mp == 4.0
    assert any("non-finite" in record.getMessage() for record in caplog.records)


def test_ensure_directories_creates_all_paths(tmp_path):
    settings = Settings(
        worked_dir=tmp_path / "Worked",
        temp_dir=tmp_path / "tmp",
        local_app_data_dir=tmp_path / "local",
        logs_dir=tmp_path / "local" / "logs",
    )
    settings.ensure_directories()
    for path in (settings.worked_dir, settings.temp_dir,
                 settings.local_app_data_dir, settings.logs_dir):
        assert path.is_dir()
