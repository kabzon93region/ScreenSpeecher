from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np
import pytest

from screenspeecher.audio import AudioPlayer


class FakeStream:
    def __init__(self, render, samplerate: int, channels: int) -> None:
        self.render = render
        self.samplerate = samplerate
        self.channels = channels
        self.active = False
        self.start_event = threading.Event()
        self.stop_event = threading.Event()
        self.close_event = threading.Event()
        self.start_count = 0
        self.stop_count = 0
        self.close_count = 0

    def start(self) -> None:
        if self.active:
            raise RuntimeError("stream already active")
        self.active = True
        self.start_count += 1
        self.start_event.set()

    def stop(self) -> None:
        self.stop_count += 1
        self.active = False
        self.stop_event.set()

    def close(self) -> None:
        self.close_count += 1
        self.active = False
        self.close_event.set()

    def pump(self, frames: int) -> tuple[bool, np.ndarray]:
        output = np.zeros((frames, self.channels), dtype=np.float32)
        keep_going = self.render(output, frames)
        return bool(keep_going), output


class FakeBackend:
    def __init__(self, files: dict[Path, tuple[np.ndarray, int]] | None = None, *,
                 fail_read: BaseException | None = None,
                 fail_open: BaseException | None = None,
                 read_gate: threading.Event | None = None) -> None:
        self.files = files or {}
        self.fail_read = fail_read
        self.fail_open = fail_open
        self.read_gate = read_gate
        self.streams: list[FakeStream] = []
        self.read_paths: list[Path] = []
        self.lock = threading.Lock()

    def read_audio(self, path: Path) -> tuple[np.ndarray, int]:
        if self.read_gate is not None:
            self.read_gate.wait(3)
        if self.fail_read is not None:
            raise self.fail_read
        with self.lock:
            self.read_paths.append(path)
        try:
            return self.files[path]
        except KeyError as exc:
            raise FileNotFoundError(str(path)) from exc

    def open_stream(self, samplerate: int, channels: int, render) -> FakeStream:
        if self.fail_open is not None:
            raise self.fail_open
        if self.read_gate is not None and not self.read_gate.is_set():
            # read_audio already waited, kept for clarity
            pass
        stream = FakeStream(render, samplerate, channels)
        with self.lock:
            self.streams.append(stream)
        return stream

    def stream_count(self) -> int:
        with self.lock:
            return len(self.streams)

    def stream(self, index: int) -> FakeStream:
        with self.lock:
            return self.streams[index]


def wait_until(predicate: Callable[[], bool], timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


DATA = np.array([[0.1], [0.2], [0.3], [0.4]], dtype=np.float32)
PATH1 = Path("C:/fake/one.wav")
PATH2 = Path("C:/fake/two.wav")


def make_backend(**kwargs) -> FakeBackend:
    files = {PATH1: (DATA, 48000), PATH2: (DATA + 1.0, 48000)}
    return FakeBackend(files, **kwargs)


@pytest.fixture
def player():
    backend = make_backend()
    audio = AudioPlayer(backend=backend)
    try:
        yield audio, backend
    finally:
        audio.close(timeout=3)


def test_play_is_non_blocking_and_renders_audio() -> None:
    gate = threading.Event()
    backend = make_backend(read_gate=gate)
    player = AudioPlayer(backend=backend)
    try:
        started = time.perf_counter()
        player.play(PATH1)
        elapsed = time.perf_counter() - started
        assert elapsed < 0.2
        assert backend.stream_count() == 0

        gate.set()
        assert wait_until(lambda: backend.stream_count() == 1)
        stream = backend.stream(0)
        assert stream.start_event.wait(2)
        assert stream.samplerate == 48000
        assert stream.channels == 1
        assert player.is_playing

        keep, first = stream.pump(2)
        assert keep is True
        assert np.allclose(first[:, 0], [0.1, 0.2])
        keep, second = stream.pump(2)
        assert keep is False
        assert np.allclose(second[:, 0], [0.3, 0.4])
        assert wait_until(lambda: not player.is_playing)
        assert wait_until(stream.close_event.is_set)
    finally:
        player.close(timeout=3)


def test_pause_and_resume_preserve_position(player) -> None:
    audio, backend = player
    audio.play(PATH1)
    assert wait_until(lambda: backend.stream_count() == 1)
    stream = backend.stream(0)
    assert stream.start_event.wait(2)

    keep, first = stream.pump(1)
    assert keep is True
    assert first[0, 0] == pytest.approx(0.1)
    assert audio.pause() is True
    assert audio.is_paused
    assert audio.is_playing

    keep, paused = stream.pump(2)
    assert keep is True
    assert np.allclose(paused, 0.0)
    assert audio.resume() is True
    assert not audio.is_paused
    keep, resumed = stream.pump(3)
    assert keep is False
    assert np.allclose(resumed[:, 0], [0.2, 0.3, 0.4])
    assert wait_until(lambda: not audio.is_playing)


def test_stop_stops_playback_and_is_idempotent(player) -> None:
    audio, backend = player
    audio.play(PATH1)
    assert wait_until(lambda: backend.stream_count() == 1)
    stream = backend.stream(0)
    assert stream.start_event.wait(2)
    assert audio.stop() is True
    assert not audio.is_playing
    assert wait_until(stream.close_event.is_set)
    assert audio.stop() is False


def test_new_play_replaces_current_audio(player) -> None:
    audio, backend = player
    audio.play(PATH1)
    assert wait_until(lambda: backend.stream_count() == 1)
    first = backend.stream(0)
    assert first.start_event.wait(2)
    stream_keep, _ = first.pump(1)
    assert stream_keep is True

    audio.play(PATH2)
    assert audio.is_playing
    assert wait_until(lambda: backend.stream_count() == 2)
    second = backend.stream(1)
    assert second.start_event.wait(2)
    assert first.close_event.wait(2)
    keep, output = second.pump(4)
    assert keep is False
    assert np.allclose(output[:, 0], DATA[:, 0] + 1.0)
    assert wait_until(lambda: not audio.is_playing)


def test_device_error_is_logged_and_consumable(caplog) -> None:
    backend = make_backend(fail_open=RuntimeError("no output device"))
    audio = AudioPlayer(backend=backend)
    error: BaseException | None = None
    try:
        with caplog.at_level(logging.ERROR, logger="screenspeecher.audio"):
            audio.play(PATH1)
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                error = audio.consume_error()
                if error is not None:
                    break
                time.sleep(0.01)
            assert error is not None
            assert "no output device" in str(error)
            assert not audio.is_playing
            assert "Audio playback failed" in caplog.text
            assert audio.consume_error() is None
    finally:
        audio.close(timeout=3)


def test_missing_file_error_does_not_break_player(player) -> None:
    audio, backend = player
    missing = Path("C:/fake/missing.wav")
    audio.play(missing)
    error: BaseException | None = None
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        error = audio.consume_error()
        if error is not None:
            break
        time.sleep(0.01)
    assert isinstance(error, FileNotFoundError)
    assert not audio.is_playing

    audio.play(PATH1)
    assert wait_until(lambda: backend.stream_count() == 1)
    stream = backend.stream(0)
    assert stream.start_event.wait(2)
    stream.pump(4)
    assert wait_until(lambda: not audio.is_playing)


def test_controls_without_playback_are_false(player) -> None:
    audio, _ = player
    assert not audio.is_playing
    assert not audio.is_paused
    assert audio.stop() is False
    assert audio.pause() is False
    assert audio.resume() is False
    assert audio.consume_error() is None


def test_close_stops_worker_and_rejects_new_playback() -> None:
    audio = AudioPlayer(backend=make_backend())
    audio.play(PATH1)
    assert audio.close(timeout=3)
    assert not audio.is_playing
    with pytest.raises(RuntimeError):
        audio.play(PATH1)
    assert audio.close(timeout=3)
