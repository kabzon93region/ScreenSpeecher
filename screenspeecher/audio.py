"""Non-blocking audio playback with pause/resume/stop support.

A single daemon playback thread reads files and runs the output stream, so
``play()`` returns immediately and never blocks the Tk thread.  The backend is
injectable: tests use a fake stream, while the application uses sounddevice.
"""
from __future__ import annotations

import itertools
import logging
import queue
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Protocol, Tuple, Union

import numpy as np

logger = logging.getLogger(__name__)

RenderCallback = Callable[[np.ndarray, int], bool]


class StreamHandle(Protocol):
    active: bool

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def close(self) -> None: ...


class AudioBackend(Protocol):
    def read_audio(self, path: Path) -> Tuple[np.ndarray, int]: ...

    def open_stream(self, samplerate: int, channels: int,
                    render: RenderCallback) -> StreamHandle: ...


class SoundDeviceBackend:
    """Default backend backed by soundfile and sounddevice."""

    def read_audio(self, path: Path) -> Tuple[np.ndarray, int]:
        import soundfile as sf

        data, samplerate = sf.read(str(path), dtype="float32", always_2d=True)
        return np.asarray(data, dtype=np.float32), int(samplerate)

    def open_stream(self, samplerate: int, channels: int,
                    render: RenderCallback) -> StreamHandle:
        import sounddevice as sd

        def callback(outdata: np.ndarray, frames: int, time_info: Any,
                     status: Any) -> None:
            if status:
                logger.warning("audio output status: %s", status)
            try:
                keep_going = render(outdata, frames)
            except Exception:
                logger.exception("audio render callback failed")
                raise sd.CallbackAbort
            if not keep_going:
                raise sd.CallbackStop

        return sd.OutputStream(
            samplerate=samplerate, channels=channels, dtype="float32",
            callback=callback,
        )


@dataclass
class _Session:
    session_id: int
    path: Path
    lock: threading.Lock = field(default_factory=threading.Lock)
    stop_event: threading.Event = field(default_factory=threading.Event)
    finished_event: threading.Event = field(default_factory=threading.Event)
    started_event: threading.Event = field(default_factory=threading.Event)
    data: Optional[np.ndarray] = None
    position: int = 0
    samplerate: int = 0
    channels: int = 0
    paused: bool = False
    active: bool = True
    error: Optional[BaseException] = None
    stream: Optional[StreamHandle] = None


class AudioPlayer:
    """Queue-based player: **is_playing** is a read-only property.

    ``play()`` replaces any current audio and returns immediately.  Pause keeps
    the output stream active but writes silence, so resuming continues at the
    exact frame.  ``is_playing`` is True for an active session, including a
    paused one, and becomes False on natural end, stop or an error.  Playback
    errors are logged and can be retrieved once via :meth:`consume_error` for
    display in the UI.
    """

    def __init__(self, backend: Optional[AudioBackend] = None) -> None:
        self._backend: AudioBackend = backend or SoundDeviceBackend()
        self._lock = threading.RLock()
        self._requests: "queue.Queue[Optional[_Session]]" = queue.Queue()
        self._current: Optional[_Session] = None
        self._last_error: Optional[BaseException] = None
        self._closed = False
        self._ids = itertools.count(1)
        self._thread = threading.Thread(
            target=self._run, name="ScreenSpeecher-audio", daemon=True
        )
        self._thread.start()

    # ------------------------------------------------------------------
    # Public API (main thread)
    # ------------------------------------------------------------------
    def play(self, path: Union[str, Path]) -> None:
        audio_path = Path(path)
        with self._lock:
            if self._closed:
                raise RuntimeError("AudioPlayer is closed")
            previous = self._current
            if previous is not None:
                previous.stop_event.set()
                previous.active = False
            session = _Session(session_id=next(self._ids), path=audio_path)
            self._current = session
            self._requests.put(session)

    def pause(self) -> bool:
        with self._lock:
            session = self._current
            if session is None or not session.active or session.finished_event.is_set():
                return False
            if session.stop_event.is_set():
                return False
            session.paused = True
            return True

    def resume(self) -> bool:
        with self._lock:
            session = self._current
            if session is None or not session.active or session.finished_event.is_set():
                return False
            if session.stop_event.is_set():
                return False
            session.paused = False
            return True

    def stop(self) -> bool:
        with self._lock:
            session = self._current
            if session is None:
                return False
            was_active = session.active and not session.stop_event.is_set()
            session.stop_event.set()
            session.active = False
            return was_active

    def consume_error(self) -> Optional[BaseException]:
        with self._lock:
            error = self._last_error
            self._last_error = None
            return error

    @property
    def is_playing(self) -> bool:
        with self._lock:
            session = self._current
            if session is None:
                return False
            return bool(
                session.active
                and not session.stop_event.is_set()
                and not session.finished_event.is_set()
            )

    @property
    def is_paused(self) -> bool:
        with self._lock:
            session = self._current
            return bool(
                session is not None
                and session.paused
                and session.active
                and not session.finished_event.is_set()
                and not session.stop_event.is_set()
            )

    def close(self, timeout: float = 2.0) -> bool:
        with self._lock:
            if self._closed:
                thread = self._thread
            else:
                self._closed = True
                session = self._current
                if session is not None:
                    session.stop_event.set()
                    session.active = False
                self._requests.put(None)
                thread = self._thread
        thread.join(timeout=timeout)
        return not thread.is_alive()

    # ------------------------------------------------------------------
    # Playback worker
    # ------------------------------------------------------------------
    def _run(self) -> None:
        while True:
            session = self._requests.get()
            if session is None:
                break
            with self._lock:
                if self._closed or self._current is not session:
                    session.active = False
                    continue
            self._play_session(session)

    def _play_session(self, session: _Session) -> None:
        stream: Optional[StreamHandle] = None
        try:
            data, samplerate = self._backend.read_audio(session.path)
            with session.lock:
                if session.stop_event.is_set():
                    return
                array = np.asarray(data, dtype=np.float32)
                if array.ndim == 1:
                    array = array[:, None]
                if array.ndim != 2:
                    raise ValueError("audio data must be a 1D or 2D array")
                session.data = array
            with self._lock:
                if self._closed or self._current is not session:
                    return
            if int(samplerate) <= 0 or array.shape[1] < 1:
                raise ValueError("invalid audio format")
            with session.lock:
                session.samplerate = int(samplerate)
                session.channels = int(array.shape[1])
                if session.stop_event.is_set():
                    return
            stream = self._backend.open_stream(
                int(samplerate), int(array.shape[1]),
                lambda outdata, frames: self._render_safe(session, outdata, frames),
            )
            with session.lock:
                session.stream = stream
            with self._lock:
                if self._closed or self._current is not session:
                    return
            with session.lock:
                if session.stop_event.is_set():
                    return
            stream.start()
            session.started_event.set()
            while not session.stop_event.wait(0.05):
                if session.finished_event.is_set():
                    break
                if getattr(stream, "active", True) is False:
                    if session.finished_event.is_set():
                        break
                    raise RuntimeError("audio stream stopped unexpectedly")
            if not session.finished_event.is_set() and not session.stop_event.is_set():
                if getattr(stream, "active", True) is False:
                    raise RuntimeError("audio stream stopped unexpectedly")
        except BaseException as exc:  # noqa: BLE001 - delivered to the UI as an error
            with session.lock:
                session.error = exc
                session.finished_event.set()
            self._record_error(exc)
            logger.exception("Audio playback failed for %s", session.path)
        finally:
            if stream is not None:
                try:
                    stream.stop()
                except Exception as exc:  # noqa: BLE001 - cleanup best effort
                    logger.warning("Failed to stop audio stream: %s", exc)
                try:
                    stream.close()
                except Exception as exc:  # noqa: BLE001 - cleanup best effort
                    logger.warning("Failed to close audio stream: %s", exc)
            with self._lock:
                session.active = False

    def _record_error(self, error: BaseException) -> None:
        with self._lock:
            self._last_error = error

    def _render_safe(self, session: _Session, outdata: np.ndarray, frames: int) -> bool:
        try:
            return self._render(session, outdata, frames)
        except BaseException as exc:  # noqa: BLE001 - propagate to backend, deliver to UI
            with session.lock:
                session.error = exc
                session.finished_event.set()
            self._record_error(exc)
            logger.exception("Audio render callback failed for %s", session.path)
            raise

    def _render(self, session: _Session, outdata: np.ndarray, frames: int) -> bool:
        target = outdata.reshape(-1, 1) if outdata.ndim == 1 else outdata
        with session.lock:
            target.fill(0)
            if session.stop_event.is_set() or not session.active:
                return False
            if session.paused:
                return True
            data = session.data
            if data is None:
                return True
            available = int(target.shape[0])
            count = min(int(frames), available)
            remaining = data.shape[0] - session.position
            if remaining <= 0:
                session.finished_event.set()
                return False
            take = min(count, remaining)
            if take > 0:
                target[:take, :] = data[session.position:session.position + take, :]
                session.position += take
            if session.position >= data.shape[0]:
                session.finished_event.set()
                return False
            return True


__all__ = ["AudioBackend", "AudioPlayer", "SoundDeviceBackend"]
