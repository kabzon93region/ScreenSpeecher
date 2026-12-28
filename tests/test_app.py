"""UI integration tests with fake loaders, OCR/TTS/audio and a hidden Tk root."""
from __future__ import annotations

import gc
import json
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from screenspeecher.app import (
    ScreenSpeecherApp,
    TTS_RATE_LABELS,
    UI_BG,
    UI_BUTTON,
    UI_MUTED,
    UI_TEXT,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
)
from screenspeecher.config import ENV_TTS_RATE, Settings
from screenspeecher.state import AppState, ComponentStatus, Readiness
from screenspeecher.textproc import TextProcessor
from screenspeecher.upscale import Plan, UpscaleOutcome
from tests.helpers import FirstVowelStresser

pytestmark = pytest.mark.filterwarnings("ignore")


class FakeHotkey:
    def __init__(self, fail=False):
        self.fail = fail
        self.combo = None
        self.callback = None
        self.registered = []
        self.removed = []
        self.next_id = 1

    def add_hotkey(self, combo, callback):
        if self.fail:
            raise RuntimeError("hotkey registration is denied")
        self.combo = combo
        self.callback = callback
        self.registered.append(combo)
        hotkey_id = self.next_id
        self.next_id += 1
        return hotkey_id

    def remove_hotkey(self, hotkey_id):
        self.removed.append(hotkey_id)

    def press(self):
        assert self.callback is not None
        self.callback()


class FakeAudio:
    """Audio double for TTS pipeline tests: playback finishes immediately."""

    def __init__(self):
        self.played = []
        self.stop_calls = 0
        self.error = None
        self.closed = False

    @property
    def is_playing(self):
        return False

    @property
    def is_paused(self):
        return False

    def play(self, path):
        self.played.append(str(path))
        if self.closed:
            raise RuntimeError("AudioPlayer is closed")

    def pause(self):
        return False

    def resume(self):
        return False

    def stop(self):
        self.stop_calls += 1
        return True

    def consume_error(self):
        error = self.error
        self.error = None
        return error

    def close(self, timeout=2.0):
        self.closed = True
        return True


class FakeUpscaler:
    def __init__(self, fail_load=False):
        self.fail_load = fail_load
        self.load_calls = 0
        self.loaded = False
        self.model_loaded = False
        self.process_calls = []

    def load_model(self):
        self.load_calls += 1
        if self.fail_load:
            raise RuntimeError("weights are offline")
        self.loaded = True
        self.model_loaded = True

    def process(self, image, mode="balanced"):
        self.process_calls.append((image.size, mode))
        return UpscaleOutcome(image.copy(), Plan(False, 1, "test"), False, None, mode)


class FakeReader:
    def __init__(self, lines):
        self.lines = lines
        self.calls = []
        self.fail = False

    def readtext(self, image):
        self.calls.append(getattr(image, "shape", type(image).__name__))
        if self.fail:
            raise RuntimeError("ocr engine exploded")
        return [[None, line, 0.99] for line in self.lines]


class FakeTtsModel:
    def __init__(self):
        self.calls = []

    def synthesize(self, text):
        self.calls.append(text)
        return np.full(1600, 0.1, dtype=np.float32)


class BlockingTtsModel(FakeTtsModel):
    def __init__(self, started, release):
        super().__init__()
        self.started = started
        self.release = release

    def synthesize(self, text):
        self.started.set()
        assert self.release.wait(5.0)
        return super().synthesize(text)


class RateTtsModel(FakeTtsModel):
    def __init__(self):
        super().__init__()
        self.rate = "fast"
        self.rate_calls = []

    def set_rate(self, rate):
        self.rate_calls.append(rate)
        self.rate = rate


def _settings(tmp_path, mode="fast"):
    return Settings(
        worked_dir=tmp_path / "Worked",
        temp_dir=tmp_path / "tmp",
        dict_path=tmp_path / "dictionary.txt",
        tts_model_path=tmp_path / "model.pt",
        sr_weights_path=tmp_path / "sr.pth",
        local_app_data_dir=tmp_path / "local",
        logs_dir=tmp_path / "local" / "logs",
        upscale_mode=mode,
        keep_debug_images=False,
        retention_days=7,
        max_storage_mb=500,
    )


def _wait_for(root, predicate, timeout=6.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if predicate():
            return True
        time.sleep(0.01)
    root.update()
    return bool(predicate())


def _loaders(textproc=None, ocr=None, tts=None):
    return {
        "textproc": lambda: textproc if textproc is not None else object(),
        "ocr": lambda: ocr if ocr is not None else object(),
        "tts": lambda: tts if tts is not None else object(),
    }


@pytest.fixture
def root():
    try:
        root = tk.Tk()
    except tk.TclError as exc:  # pragma: no cover - depends on the desktop session
        pytest.skip("Tk is unavailable: %s" % exc)
    root.withdraw()
    # Tests must never flash a real window; overlay restoration calls deiconify.
    root.deiconify = lambda: None
    try:
        yield root
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
        # Collect the closed app's command/widget cycles on the main thread.
        # Letting a worker thread run them would make Tcl callbacks run from
        # the wrong thread and can terminate the interpreter.
        gc.collect()


def _make_app(root, settings, *, loaders=None, upscaler=None, audio=None,
              hotkey=None, notifier=None, start_loading=True):
    notifications = []
    if notifier is None:
        def notify(kind, title, message):
            notifications.append((kind, title, message))
    else:
        notify = notifier
    app = ScreenSpeecherApp(
        root, settings,
        loaders=loaders if loaders is not None else _loaders(),
        upscaler=upscaler if upscaler is not None else FakeUpscaler(),
        audio=audio if audio is not None else FakeAudio(),
        hotkey_backend=hotkey if hotkey is not None else FakeHotkey(),
        notifier=notify,
        start_loading=start_loading,
    )
    return app, notifications


def test_loading_success_enables_capture_and_buttons(root, tmp_path):
    hotkey = FakeHotkey()
    app, notifications = _make_app(root, _settings(tmp_path), hotkey=hotkey)
    try:
        assert app._state.state is AppState.LOADING
        assert not app._readiness.is_ready()
        assert app.capture_button["state"] == tk.DISABLED
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        assert app._readiness.is_ready()
        assert app.capture_button["state"] == tk.NORMAL
        assert app.retry_button["state"] == tk.DISABLED
        assert app._readiness.status("sr") is ComponentStatus.DISABLED
        assert hotkey.registered == ["ctrl+alt+x"]
        assert notifications == []
        # The SR thread must not start in fast mode.
        assert app._sr_thread is None
    finally:
        app.close()


def test_capture_is_blocked_until_required_components_are_ready(root, tmp_path):
    import threading

    release = threading.Event()
    loaders = _loaders()
    original_ocr = loaders["ocr"]

    def slow_ocr():
        assert release.wait(2.0)
        return original_ocr()

    loaders["ocr"] = slow_ocr
    app, _ = _make_app(root, _settings(tmp_path), loaders=loaders)
    try:
        assert _wait_for(root, lambda: app._active_kind == "load")
        assert app._state.state is AppState.LOADING
        assert app.capture_button["state"] == tk.DISABLED
        # Even the hotkey path must not capture before readiness.
        app._ui_events.put("capture")
        root.update()
        time.sleep(0.1)
        root.update()
        assert app._state.state is AppState.LOADING
        release.set()
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        assert app.capture_button["state"] == tk.NORMAL
    finally:
        release.set()
        app.close()


def test_failed_required_load_shows_retry_and_retry_loads_only_failed(root, tmp_path):
    ocr_attempts = {"count": 0}
    fail = {"ocr": True}

    def ocr_loader():
        ocr_attempts["count"] += 1
        if fail["ocr"]:
            raise RuntimeError("EasyOCR models are missing")
        return "reader-ok"

    loaders = _loaders(ocr=object())
    loaders["ocr"] = ocr_loader
    app, notifications = _make_app(root, _settings(tmp_path), loaders=loaders)
    try:
        assert _wait_for(root, lambda: app._state.state is AppState.ERROR)
        assert app._readiness.status("ocr") is ComponentStatus.FAILED
        assert app._readiness.status("textproc") is ComponentStatus.READY
        assert app._readiness.status("tts") is ComponentStatus.READY
        assert app.capture_button["state"] == tk.DISABLED
        assert app.retry_button["state"] == tk.NORMAL
        assert any("Ошибка загрузки" in item[1] for item in notifications)

        fail["ocr"] = False
        app.retry_loading()
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        assert app._readiness.is_ready()
        assert app._readiness.errors == {}
        assert ocr_attempts["count"] == 2
        assert app.reader == "reader-ok"
        assert app.capture_button["state"] == tk.NORMAL
        assert app.retry_button["state"] == tk.DISABLED
    finally:
        app.close()


def test_optional_sr_failure_keeps_capture_available_and_can_be_retried(root, tmp_path):
    upscaler = FakeUpscaler(fail_load=True)
    app, _ = _make_app(root, _settings(tmp_path, mode="balanced"), upscaler=upscaler)
    try:
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        assert _wait_for(root, lambda: app._readiness.status("sr") is ComponentStatus.FAILED)
        assert app._readiness.is_ready()
        assert app.capture_button["state"] == tk.NORMAL
        assert app.retry_button["state"] == tk.NORMAL
        assert "без увеличения" in app.detail_label.cget("text")
        assert upscaler.load_calls == 1

        upscaler.fail_load = False
        app.retry_loading()
        assert _wait_for(root, lambda: app._readiness.status("sr") is ComponentStatus.READY)
        assert app.retry_button["state"] == tk.DISABLED
        assert app._state.state is AppState.IDLE
        assert upscaler.load_calls == 2
    finally:
        app.close()


def test_hotkey_registration_failure_is_visible_but_app_still_works(root, tmp_path):
    hotkey = FakeHotkey(fail=True)
    app, _ = _make_app(root, _settings(tmp_path), hotkey=hotkey)
    try:
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        assert "не зарегистрирована" in app.detail_label.cget("text")
        assert app.capture_button["state"] == tk.NORMAL
    finally:
        app.close()


def test_hotkey_callback_only_enqueues_and_ui_processes_it(root, tmp_path):
    hotkey = FakeHotkey()
    app, _ = _make_app(root, _settings(tmp_path), hotkey=hotkey)
    started = []
    app._start_selection = lambda: started.append(True)
    try:
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        hotkey.press()
        # The keyboard callback must not run Tk or state changes itself.
        assert started == []
        assert _wait_for(root, lambda: started == [True])
    finally:
        app.close()


def _capture_loaders(lines, textproc=None):
    new_textproc = textproc or TextProcessor(
        ["привет", "мир", "кот", "дом"], FirstVowelStresser(),
    )
    reader = FakeReader(lines)
    tts = FakeTtsModel()
    loaders = {
        "textproc": lambda: new_textproc,
        "ocr": lambda: reader,
        "tts": lambda: tts,
    }
    return loaders, reader, tts, new_textproc


def _run_selection_and_wait(root, app, tmp_path, timeout=8.0):
    screenshot = Image.new("RGB", (100, 60), "white")
    app._set_state(AppState.SELECTING)
    app._full_screenshot = screenshot
    app._selection_start = (10, 10)
    app._finish_selection(60, 40)
    assert app._state.state in {AppState.PROCESSING, AppState.SPEAKING}
    assert _wait_for(root, lambda: app._state.state is AppState.IDLE, timeout=timeout)
    return screenshot


def test_capture_job_saves_files_and_produces_audio(root, tmp_path):
    loaders, reader, tts, textproc = _capture_loaders(["Привет мир 150"])
    audio = FakeAudio()
    upscaler = FakeUpscaler()
    settings = _settings(tmp_path)
    app, notifications = _make_app(
        root, settings, loaders=loaders, upscaler=upscaler, audio=audio,
    )
    try:
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        _run_selection_and_wait(root, app, tmp_path)
        assert reader.calls and isinstance(reader.calls[0], tuple)
        assert upscaler.process_calls == [((50, 30), "fast")]
        assert tts.calls
        plain_tts = tts.calls[0].replace("+", "")
        assert "пятьдесят" in plain_tts
        assert "150" not in tts.calls[0]
        assert audio.played
        assert notifications == []
        task_dirs = list(settings.worked_dir.iterdir())
        assert len(task_dirs) == 1
        task_dir = task_dirs[0]
        for name in ("crop.png", "recognized.txt", "corrected.txt",
                     "processed.txt", "audio.wav"):
            assert (task_dir / name).is_file(), name
        assert (task_dir / "recognized.txt").read_text(encoding="utf-8") == "Привет мир 150"
        assert not (task_dir / "full_screenshot.png").exists()
        assert not (task_dir / "upscaled.png").exists()
        assert list(settings.temp_dir.iterdir()) == []
        assert "символов" in app.status_label.cget("text")
        assert app.retry_button["state"] == tk.DISABLED
        assert app._last_audio_path == str(task_dir / "audio.wav")
    finally:
        app.close()


def test_stop_cancels_active_capture_and_returns_to_idle(root, tmp_path):
    import threading

    started = threading.Event()
    release = threading.Event()
    tts = BlockingTtsModel(started, release)
    reader = FakeReader(["Привет"])
    textproc = TextProcessor(["привет"], FirstVowelStresser())
    loaders = {
        "textproc": lambda: textproc,
        "ocr": lambda: reader,
        "tts": lambda: tts,
    }
    audio = FakeAudio()
    settings = _settings(tmp_path)
    app, notifications = _make_app(
        root, settings, loaders=loaders, audio=audio,
    )
    try:
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        screenshot = Image.new("RGB", (100, 60), "white")
        app._set_state(AppState.SELECTING)
        app._full_screenshot = screenshot
        app._selection_start = (10, 10)
        app._finish_selection(60, 40)
        assert _wait_for(root, started.is_set)
        app.stop_current()
        release.set()
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        assert "Остановлено" in app.status_label.cget("text")
        assert audio.stop_calls >= 1
        assert notifications == []
        assert list(settings.temp_dir.iterdir()) == []
        task_dir = next(iter(settings.worked_dir.iterdir()))
        assert (task_dir / "crop.png").is_file()
        assert not (task_dir / "audio.wav").exists()
    finally:
        release.set()
        app.close()


def test_capture_with_empty_text_returns_to_idle_and_informs_user(root, tmp_path):
    loaders, reader, tts, textproc = _capture_loaders([])
    settings = _settings(tmp_path)
    app, notifications = _make_app(root, settings, loaders=loaders)
    try:
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        _run_selection_and_wait(root, app, tmp_path)
        assert app._state.state is AppState.IDLE
        assert "не распознан" in app.status_label.cget("text")
        assert any(item[0] == "info" for item in notifications)
        task_dir = next(iter(settings.worked_dir.iterdir()))
        assert (task_dir / "crop.png").is_file()
        assert (task_dir / "recognized.txt").is_file()
        assert not (task_dir / "audio.wav").exists()
        assert not tts.calls
    finally:
        app.close()


def test_capture_error_returns_to_idle_and_reports_stage(root, tmp_path):
    loaders, reader, tts, textproc = _capture_loaders(["Привет"])
    reader.fail = True
    settings = _settings(tmp_path)
    app, notifications = _make_app(root, settings, loaders=loaders)
    try:
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        _run_selection_and_wait(root, app, tmp_path)
        assert app._state.state is AppState.IDLE
        errors = [item for item in notifications if item[0] == "error"]
        assert errors
        assert "распознавание" in errors[0][2]
        assert "ocr engine exploded" in errors[0][2]
        task_dir = next(iter(settings.worked_dir.iterdir()))
        assert (task_dir / "crop.png").is_file()
        assert not (task_dir / "audio.wav").exists()
        assert app.capture_button["state"] == tk.NORMAL
    finally:
        app.close()


def test_replay_button_path_uses_audio_player(root, tmp_path):
    loaders, reader, tts, textproc = _capture_loaders(["Привет"])
    settings = _settings(tmp_path)
    replay_audio = FakeAudio()
    # Make the player look like a completed replay between polls.
    app, _ = _make_app(root, settings, loaders=loaders, audio=replay_audio)
    try:
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
        _run_selection_and_wait(root, app, tmp_path)
        assert app._last_audio_path and Path(app._last_audio_path).is_file()
        app.replay_audio()
        assert replay_audio.played
        assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
    finally:
        app.close()


def test_close_removes_hotkey_and_stops_worker(root, tmp_path):
    hotkey = FakeHotkey()
    app, _ = _make_app(root, _settings(tmp_path), hotkey=hotkey)
    assert _wait_for(root, lambda: app._state.state is AppState.IDLE)
    app.close()
    assert hotkey.removed == [1]
    assert app._active_token is None
    assert not app.runner._thread.is_alive()


def test_error_is_cleared_when_component_resets():
    readiness = Readiness()
    readiness.set_status("ocr", ComponentStatus.FAILED, "boom")
    assert readiness.errors["ocr"] == "boom"
    readiness.reset_component("ocr")
    assert readiness.status("ocr") is ComponentStatus.PENDING
    assert "ocr" not in readiness.errors


def test_window_has_compact_dark_layout_and_speed_selector(root, tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_TTS_RATE, raising=False)
    app, _ = _make_app(root, _settings(tmp_path), start_loading=False)
    try:
        assert root.cget("bg") == UI_BG
        assert app.status_label.cget("bg") == UI_BG
        assert app.status_label.cget("fg") == UI_TEXT
        assert app.detail_label.cget("fg") == UI_MUTED
        assert app.speed_var.get() == TTS_RATE_LABELS["fast"]
        assert set(TTS_RATE_LABELS) == {"medium", "fast"}
        assert app.speed_menu.cget("bg") == UI_BUTTON
        assert root.wm_geometry().startswith(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        assert app.retry_button.winfo_manager() == ""
    finally:
        app.close()


def test_long_status_expands_then_collapses_window(root, tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_TTS_RATE, raising=False)
    app, _ = _make_app(root, _settings(tmp_path), start_loading=False)
    try:
        root.update_idletasks()
        app._show_status("Ошибка: " + "очень длинное сообщение " * 12, "error")
        root.update()
        expanded = app._window_height
        assert expanded > WINDOW_HEIGHT

        app._show_status("Готово.", "info")
        root.update()
        assert app._window_height == WINDOW_HEIGHT
    finally:
        app.close()


def test_speed_selection_updates_model_and_persists(root, tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_TTS_RATE, raising=False)
    settings = _settings(tmp_path)
    app, _ = _make_app(root, settings, start_loading=False)
    model = RateTtsModel()
    app.tts_model = model
    try:
        app._on_speed_label(TTS_RATE_LABELS["medium"])
        assert app._tts_rate == "medium"
        assert model.rate == "medium"
        assert model.rate_calls == ["medium"]
        preference = settings.local_app_data_dir / "settings.json"
        data = json.loads(preference.read_text(encoding="utf-8"))
        assert data == {"tts_rate": "medium"}
    finally:
        app.close()


def test_saved_speed_preference_is_loaded(root, tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_TTS_RATE, raising=False)
    settings = _settings(tmp_path)
    local = settings.local_app_data_dir
    local.mkdir(parents=True, exist_ok=True)
    (local / "settings.json").write_text(
        json.dumps({"tts_rate": "medium"}), encoding="utf-8",
    )
    app, _ = _make_app(root, settings, start_loading=False)
    try:
        assert app._tts_rate == "medium"
        assert app.speed_var.get() == TTS_RATE_LABELS["medium"]
    finally:
        app.close()


def test_env_speed_overrides_saved_preference(root, tmp_path, monkeypatch):
    monkeypatch.setenv(ENV_TTS_RATE, "medium")
    settings = replace(_settings(tmp_path), tts_rate="medium")
    local = settings.local_app_data_dir
    local.mkdir(parents=True, exist_ok=True)
    (local / "settings.json").write_text(
        json.dumps({"tts_rate": "fast"}), encoding="utf-8",
    )
    app, _ = _make_app(root, settings, start_loading=False)
    try:
        assert app._tts_rate == "medium"
        assert app.speed_var.get() == TTS_RATE_LABELS["medium"]
    finally:
        app.close()


def test_legacy_very_fast_preference_falls_back_to_fast(root, tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_TTS_RATE, raising=False)
    settings = _settings(tmp_path)
    local = settings.local_app_data_dir
    local.mkdir(parents=True, exist_ok=True)
    (local / "settings.json").write_text(
        json.dumps({"tts_rate": "x-fast"}), encoding="utf-8",
    )
    app, _ = _make_app(root, settings, start_loading=False)
    try:
        assert app._tts_rate == "fast"
        assert app.speed_var.get() == TTS_RATE_LABELS["fast"]
    finally:
        app.close()
