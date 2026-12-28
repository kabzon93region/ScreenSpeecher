"""Tests for settings defaults, environment overrides and validation."""
from __future__ import annotations

import json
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
    ENV_TTS_RATE,
    ENV_UPSCALE_MAX_OUTPUT_MP,
    ENV_UPSCALE_MODE,
    Settings,
    load_settings,
    load_tts_rate_preference,
    load_tts_speaker_preference,
    preferences_path,
    save_tts_rate_preference,
    save_tts_speaker_preference,
)


def test_defaults_are_relative_to_project_and_balanced():
    root = Path(config.__file__).resolve().parent.parent
    assert config.PROJECT_ROOT == root
    assert config.DEFAULT_UPSCALE_MODE == "balanced"
    assert config.DEFAULT_DEVICE == "auto"
    assert config.DEFAULT_TTS_RATE == "fast"
    assert config.DEFAULT_TTS_SPEAKER == "xenia"
    assert config.VALID_TTS_RATES == ("medium", "fast")
    assert config.VALID_TTS_SPEAKERS == (
        "xenia", "kseniya", "baya", "aidar", "eugene",
    )
    assert root / "russian-dict.txt" == Settings().dict_path
    assert root / "model.pt" == Settings().tts_model_path
    assert root / "Worked" == Settings().worked_dir
    assert root / "tmp" == Settings().temp_dir
    assert Settings().upscale_mode == "balanced"
    assert Settings().device == "auto"
    assert Settings().tts_rate == "fast"
    assert Settings().tts_speaker == "xenia"


def test_local_app_data_and_logs_dir_from_env():
    env = {"LOCALAPPDATA": r"X:\FakeLocal"}
    settings = load_settings(env)
    assert settings.local_app_data_dir == Path(r"X:\FakeLocal") / "ScreenSpeecher"
    assert settings.logs_dir == settings.local_app_data_dir / "logs"


def test_frozen_settings_use_local_app_data_for_work_dirs(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "IS_FROZEN", True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    settings = Settings()
    local = tmp_path / "ScreenSpeecher"
    assert settings.worked_dir == local / "Worked"
    assert settings.temp_dir == local / "tmp"
    assert settings.dict_path == config.PROJECT_ROOT / "russian-dict.txt"
    other = load_settings({"LOCALAPPDATA": str(tmp_path / "other")})
    assert other.worked_dir == tmp_path / "other" / "ScreenSpeecher" / "Worked"
    assert other.temp_dir == tmp_path / "other" / "ScreenSpeecher" / "tmp"


def test_valid_environment_overrides():
    env = {
        ENV_UPSCALE_MODE: "fast",
        ENV_DEVICE: "cpu",
        ENV_KEEP_DEBUG_IMAGES: "true",
        ENV_RETENTION_DAYS: "14",
        ENV_MAX_STORAGE_MB: "750",
        ENV_MAX_TTS_CHARS: "5000",
        ENV_TTS_CHUNK_CHARS: "300",
        ENV_TTS_RATE: "medium",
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
    assert settings.tts_rate == "medium"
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
        ENV_TTS_RATE: "ludicrous",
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
    assert settings.tts_rate == "fast"
    assert settings.upscale_max_output_mp == 4.0
    assert settings.balanced_sr_max_pixels == 90000
    assert settings.balanced_lanczos_max_pixels == 250000
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == 11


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


def test_tts_rate_preference_roundtrip(tmp_path):
    local = tmp_path / "local"
    assert load_tts_rate_preference(local) is None
    assert not preferences_path(local).exists()

    save_tts_rate_preference(local, "medium")
    assert load_tts_rate_preference(local) == "medium"
    path = preferences_path(local)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"tts_rate": "medium"}

    save_tts_rate_preference(local, "fast")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["tts_rate"] == "fast"


def test_tts_rate_preference_keeps_other_keys_and_ignores_invalid_files(tmp_path, caplog):
    local = tmp_path / "local"
    local.mkdir()
    path = local / "settings.json"
    path.write_text('{"theme": "dark", "tts_rate": "bad"}', encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="screenspeecher.config"):
        assert load_tts_rate_preference(local) is None
    assert any("invalid saved tts_rate" in record.getMessage() for record in caplog.records)

    path.write_text('{"theme": "dark", "tts_rate": "fast"}', encoding="utf-8")
    save_tts_rate_preference(local, "medium")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"theme": "dark", "tts_rate": "medium"}

    path.write_text("{not json", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="screenspeecher.config"):
        assert load_tts_rate_preference(local) is None
    save_tts_rate_preference(local, "fast")
    assert json.loads(path.read_text(encoding="utf-8")) == {"tts_rate": "fast"}


def test_tts_rate_preference_rejects_unknown_rate(tmp_path):
    with pytest.raises(ValueError):
        save_tts_rate_preference(tmp_path, "turbo")


def test_removed_very_fast_rate_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        save_tts_rate_preference(tmp_path, "x-fast")
    local = tmp_path / "local"
    local.mkdir()
    (local / "settings.json").write_text('{"tts_rate": "x-fast"}', encoding="utf-8")
    assert load_tts_rate_preference(local) is None


def test_tts_speaker_preference_roundtrip_and_validation(tmp_path):
    local = tmp_path / "local"
    assert load_tts_speaker_preference(local) is None
    save_tts_speaker_preference(local, "baya")
    assert load_tts_speaker_preference(local) == "baya"
    path = preferences_path(local)
    assert json.loads(path.read_text(encoding="utf-8")) == {"tts_speaker": "baya"}

    save_tts_rate_preference(local, "medium")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"tts_speaker": "baya", "tts_rate": "medium"}
    save_tts_speaker_preference(local, "xenia")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"tts_speaker": "xenia", "tts_rate": "medium"}

    with pytest.raises(ValueError):
        save_tts_speaker_preference(local, "robot")
    path.write_text('{"tts_speaker": "robot"}', encoding="utf-8")
    assert load_tts_speaker_preference(local) is None
