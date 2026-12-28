"""Tk application for ScreenSpeecher.

The UI thread only builds widgets, runs jobs through :class:`JobRunner`, and
processes queued events.  Model loading and capture processing happen on the
worker thread; background RealESRGAN preloading uses a separate daemon thread
so a slow optional download never delays the first capture.
"""
from __future__ import annotations

import gc
import os
import queue
import sys
import threading
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import messagebox
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Sequence, Tuple

from loguru import logger
from PIL import Image, ImageTk

from screenspeecher import __version__
from screenspeecher.audio import AudioPlayer
from screenspeecher.capture import enable_dpi_awareness, normalize_selection, take_screenshot
from screenspeecher.config import (
    DEFAULT_TTS_SPEAKER,
    ENV_TTS_RATE,
    Settings,
    load_settings,
    load_tts_rate_preference,
    load_tts_speaker_preference,
    save_tts_rate_preference,
    save_tts_speaker_preference,
)
from screenspeecher.instance import SingleInstanceLock
from screenspeecher.logging_setup import (
    install_exception_hooks,
    setup_logging,
    tk_exception_handler,
)
from screenspeecher.ocr import load_reader, recognize
from screenspeecher.state import (
    AppState,
    ComponentStatus,
    InvalidTransitionError,
    Readiness,
    REQUIRED_COMPONENTS,
    StateMachine,
    can_start_capture,
)
from screenspeecher.storage import TaskStorage
from screenspeecher.textproc import create_text_processor
from screenspeecher.tray import ICON_PATH, TrayController
from screenspeecher.tts import (
    TtsCancelled,
    TtsError,
    TtsPipeline,
    load_tts,
)
from screenspeecher.upscale import UpscalePolicy, Upscaler
from screenspeecher.winfocus import (
    get_foreground_window,
    get_window_handle,
    restore_foreground_window,
)
from screenspeecher.worker import JobCancelled, JobContext, JobProgress, JobRunner

WINDOW_TITLE = "ScreenSpeecher"
WINDOW_WIDTH = 560
WINDOW_HEIGHT = 130  # compact default; grows for wrapped status/detail text
WINDOW_MAX_HEIGHT = 260
HOTKEY = "ctrl+alt+x"
CAPTURE_DELAY_MS = 150
POLL_INTERVAL_MS = 50

UI_BG = "#11161d"
UI_BUTTON = "#212a35"
UI_BUTTON_ACTIVE = "#2d3947"
UI_BUTTON_DISABLED = "#182029"
UI_TEXT = "#e6edf3"
UI_MUTED = "#8b98a7"
UI_DISABLED_TEXT = "#5f6d7c"
UI_ACCENT = "#3b82f6"
UI_ACCENT_ACTIVE = "#2563eb"
UI_ERROR = "#ff7b72"
UI_WARNING = "#e3b341"
UI_FONT = ("Segoe UI", 9)
UI_FONT_STATUS = ("Segoe UI", 10)
UI_FONT_SMALL = ("Segoe UI", 8)

TTS_RATE_CHOICES: Tuple[Tuple[str, str], ...] = (
    ("medium", "Обычная"),
    ("fast", "Быстрая"),
)
TTS_RATE_LABELS = dict(TTS_RATE_CHOICES)
TTS_RATE_CODES = {label: code for code, label in TTS_RATE_CHOICES}
TTS_SPEAKER_CHOICES: Tuple[Tuple[str, str], ...] = (
    ("xenia", "Ксения (xenia)"),
    ("kseniya", "Ксения (kseniya)"),
    ("baya", "Бая (baya)"),
    ("aidar", "Айдар (aidar)"),
    ("eugene", "Евгений (eugene)"),
)
TTS_SPEAKER_LABELS = dict(TTS_SPEAKER_CHOICES)
TTS_SPEAKER_CODES = {label: code for code, label in TTS_SPEAKER_CHOICES}

COMPONENT_LABELS = {
    "textproc": "Текстовый процессор",
    "ocr": "Распознавание текста",
    "tts": "Озвучивание",
    "sr": "Апскейл",
}
COMPONENT_ATTRIBUTES = {
    "textproc": "text_processor",
    "ocr": "reader",
    "tts": "tts_model",
}
PROGRESS_MESSAGES = {
    "saving": "Сохранение фрагмента…",
    "upscale": "Увеличение изображения…",
    "ocr": "Распознавание текста…",
    "text": "Подготовка текста…",
    "tts": "Синтез речи…",
    "speaking": "Озвучивание…",
    "loading": "Загрузка моделей…",
}


class CaptureError(RuntimeError):
    """User-facing processing error with its stage and task id."""

    def __init__(self, stage: str, message: str, task_id: str = "?") -> None:
        super().__init__(message)
        self.stage = stage
        self.task_id = task_id


def _load_ru_stresser() -> Any:
    """Create the Russian stress adapter lazily (heavy imports stay in the worker)."""
    from screenspeecher.stresser import load_ruaccent_stresser

    return load_ruaccent_stresser()


class _KeyboardHotkeyBackend:
    """Tiny adapter over the global ``keyboard`` package."""

    def __init__(self) -> None:
        import keyboard

        self._keyboard = keyboard

    def add_hotkey(self, combo: str, callback: Callable[[], None]) -> Any:
        return self._keyboard.add_hotkey(combo, callback, suppress=False)

    def remove_hotkey(self, hotkey_id: Any) -> None:
        self._keyboard.remove_hotkey(hotkey_id)


def _default_notifier(kind: str, title: str, message: str) -> None:
    if kind == "error":
        messagebox.showerror(title, message)
    elif kind == "warning":
        messagebox.showwarning(title, message)
    else:
        messagebox.showinfo(title, message)


def _shorten(text: str, limit: int = 400) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _enable_dark_title_bar(root: tk.Tk) -> None:
    """Ask Windows to use a dark title bar; cosmetic failures are ignored."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        root.update_idletasks()
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        user32.GetParent.argtypes = [ctypes.c_void_p]
        user32.GetParent.restype = ctypes.c_void_p
        dwmapi.DwmSetWindowAttribute.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint,
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        hwnd = user32.GetParent(root.winfo_id())
        if not hwnd:
            logger.debug("Dark title bar skipped: top-level window is not created")
            return
        value = ctypes.c_int(1)
        for attribute in (20, 19):
            result = dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value),
            )
            if result == 0:
                return
        logger.debug("Dark title bar was rejected by DwmSetWindowAttribute")
    except Exception as exc:  # noqa: BLE001 - purely cosmetic Windows integration
        logger.debug("Cannot enable dark title bar: {}", exc)


class ScreenSpeecherApp:
    """Main window and controller."""

    def __init__(
        self,
        root: tk.Tk,
        settings: Settings,
        *,
        log_path: Optional[Path] = None,
        storage: Optional[TaskStorage] = None,
        runner: Optional[JobRunner] = None,
        audio: Optional[AudioPlayer] = None,
        upscaler: Optional[Upscaler] = None,
        loaders: Optional[Mapping[str, Callable[[], Any]]] = None,
        sr_loader: Optional[Callable[[], None]] = None,
        hotkey_backend: Optional[Any] = None,
        notifier: Optional[Callable[[str, str, str], None]] = None,
        tray: Optional[Any] = None,
        enable_tray: bool = False,
        start_loading: bool = True,
    ) -> None:
        self.root = root
        self.settings = settings
        self._tts_rate = self._resolve_initial_tts_rate()
        self._tts_speaker = self._resolve_initial_tts_speaker()
        self.log_path = Path(log_path) if log_path else None
        self.storage = storage or TaskStorage(
            settings.worked_dir, settings.temp_dir,
            retention_days=settings.retention_days,
            max_storage_mb=settings.max_storage_mb,
            keep_debug_images=settings.keep_debug_images,
        )
        self.runner = runner or JobRunner()
        self.audio = audio or AudioPlayer()
        self.upscaler = upscaler or self._create_upscaler()
        self._notifier = notifier or _default_notifier

        self._loaders: Dict[str, Callable[[], Any]] = {
            "textproc": self._load_text_processor,
            "ocr": lambda: load_reader(self.settings),
            "tts": lambda: load_tts(replace(
                self.settings, tts_rate=self._tts_rate,
                tts_speaker=self._tts_speaker,
            )),
        }
        if loaders:
            self._loaders.update(loaders)
        self._sr_loader = sr_loader or self._default_sr_loader

        self._readiness = Readiness()
        if settings.upscale_mode == "fast":
            self._readiness.set_status("sr", ComponentStatus.DISABLED)
        self._state = StateMachine(AppState.LOADING)
        self.text_processor: Any = None
        self.reader: Any = None
        self.tts_model: Any = None

        self._active_token: Optional[int] = None
        self._next_token = 0
        self._active_kind: Optional[str] = None
        self._active_context: Optional[JobContext] = None
        self._loading_components: Tuple[str, ...] = ()
        self._closing = False

        self._poll_after_id: Optional[str] = None
        self._fit_after_id: Optional[str] = None
        self._window_height = WINDOW_HEIGHT
        self._capture_after_id: Optional[str] = None
        self._sr_thread: Optional[threading.Thread] = None
        self._sr_loading = False
        self._sr_results: "queue.Queue[Tuple[str, Optional[BaseException]]]" = queue.Queue()

        self._ui_events: "queue.Queue[str]" = queue.Queue()
        self._hotkey_backend = hotkey_backend
        self._hotkey_id: Any = None
        self._hotkey_error: Optional[str] = None

        self._overlay: Optional[tk.Toplevel] = None
        self._overlay_canvas: Optional[tk.Canvas] = None
        self._overlay_photo: Optional[ImageTk.PhotoImage] = None
        self._overlay_image: Optional[Image.Image] = None
        self._full_screenshot: Optional[Image.Image] = None
        self._selection_start: Optional[Tuple[int, int]] = None
        self._selection_rect: Any = None
        self._last_audio_path: Optional[str] = None

        self._tray = tray
        self._tray_started = False
        self._hidden_in_tray = False
        self._pending_capture_source = "button"
        self._selection_window_context = False
        self._selection_hide_main_window = False
        self._restore_window_after_selection = False
        self._previous_foreground_hwnd = 0

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.report_callback_exception = tk_exception_handler
        if enable_tray:
            self._start_tray()

        self._register_hotkey()
        self._show_status("Загрузка моделей…")
        self._update_detail_label()
        self._refresh_ui()
        self._poll_after_id = self.root.after(POLL_INTERVAL_MS, self._poll)
        if start_loading:
            self.root.after(20, self._start_initial_loading)

    # ------------------------------------------------------------------
    # Construction helpers
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.root.title(WINDOW_TITLE)
        self.root.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self.root.resizable(False, False)
        self.root.configure(bg=UI_BG)
        self._apply_window_icon()
        self._button_kinds: Dict[tk.Button, str] = {}
        main = tk.Frame(self.root, bg=UI_BG)
        main.pack(fill=tk.BOTH, expand=True, padx=12, pady=8)

        button_row = tk.Frame(main, bg=UI_BG)
        button_row.pack(fill=tk.X)
        self.capture_button = self._make_button(
            button_row, "Вырезать область",
            lambda: self.request_capture("button"), primary=True,
        )
        self.stop_button = self._make_button(
            button_row, "Стоп", self.stop_current,
        )
        self.pause_button = self._make_button(
            button_row, "Пауза", self.toggle_pause,
        )
        self.replay_button = self._make_button(
            button_row, "Повторить звук", self.replay_audio,
        )
        for index, button in enumerate(
            (self.capture_button, self.stop_button, self.pause_button, self.replay_button)
        ):
            button.grid(
                row=0, column=index, padx=(0 if index == 0 else 6, 0), sticky="ew",
            )
        button_row.grid_columnconfigure(0, weight=2, uniform="actions")
        for index in range(1, 4):
            button_row.grid_columnconfigure(index, weight=1, uniform="actions")

        wrap = WINDOW_WIDTH - 40
        self.status_label = tk.Label(
            main, text="", anchor="w", justify="left", wraplength=wrap,
            font=UI_FONT_STATUS, bg=UI_BG, fg=UI_TEXT,
        )
        self.status_label.pack(fill=tk.X, pady=(8, 0))
        self.detail_label = tk.Label(
            main, text="", anchor="w", justify="left", wraplength=wrap,
            fg=UI_MUTED, font=UI_FONT_SMALL, bg=UI_BG,
        )
        self.detail_label.pack(fill=tk.X, pady=(0, 5))

        bottom_row = tk.Frame(main, bg=UI_BG)
        bottom_row.pack(fill=tk.X)
        speed_caption = tk.Label(
            bottom_row, text="Скорость речи:", bg=UI_BG, fg=UI_MUTED,
            font=UI_FONT_SMALL,
        )
        speed_caption.pack(side=tk.LEFT)
        self.speed_var = tk.StringVar(
            master=self.root, value=TTS_RATE_LABELS[self._tts_rate],
        )
        self.speed_menu = tk.OptionMenu(
            bottom_row, self.speed_var, *TTS_RATE_LABELS.values(),
            command=self._on_speed_label,
        )
        self.speed_menu.configure(
            bg=UI_BUTTON, fg=UI_TEXT, activebackground=UI_BUTTON_ACTIVE,
            activeforeground=UI_TEXT, disabledforeground=UI_DISABLED_TEXT,
            relief=tk.FLAT, bd=0, highlightthickness=0, font=UI_FONT_SMALL,
            padx=5, pady=1, indicatoron=True, direction="below",
            cursor="hand2",
        )
        menu = self.speed_menu["menu"]
        menu.configure(
            tearoff=0, bg=UI_BUTTON, fg=UI_TEXT,
            activebackground=UI_ACCENT, activeforeground="#ffffff",
            font=UI_FONT_SMALL, bd=0,
        )
        self.speed_menu.pack(side=tk.LEFT, padx=(6, 0))
        voice_caption = tk.Label(
            bottom_row, text="Голос:", bg=UI_BG, fg=UI_MUTED,
            font=UI_FONT_SMALL,
        )
        voice_caption.pack(side=tk.LEFT, padx=(12, 0))
        self.voice_var = tk.StringVar(
            master=self.root, value=TTS_SPEAKER_LABELS[self._tts_speaker],
        )
        self.voice_menu = tk.OptionMenu(
            bottom_row, self.voice_var, *TTS_SPEAKER_LABELS.values(),
            command=self._on_voice_label,
        )
        self.voice_menu.configure(
            bg=UI_BUTTON, fg=UI_TEXT, activebackground=UI_BUTTON_ACTIVE,
            activeforeground=UI_TEXT, disabledforeground=UI_DISABLED_TEXT,
            relief=tk.FLAT, bd=0, highlightthickness=0, font=UI_FONT_SMALL,
            padx=5, pady=1, indicatoron=True, direction="below",
            cursor="hand2",
        )
        voice_options = self.voice_menu["menu"]
        voice_options.configure(
            tearoff=0, bg=UI_BUTTON, fg=UI_TEXT,
            activebackground=UI_ACCENT, activeforeground="#ffffff",
            font=UI_FONT_SMALL, bd=0,
        )
        self.voice_menu.pack(side=tk.LEFT, padx=(6, 0))
        self.retry_button = self._make_button(
            bottom_row, "Повторить загрузку", self.retry_loading,
        )
        self.retry_button.pack(side=tk.RIGHT)
        _enable_dark_title_bar(self.root)
        self.root.bind(
            "<Map>", lambda _event: _enable_dark_title_bar(self.root), add="+",
        )
        self.root.bind("<Map>", self._on_root_map, add="+")
        self.root.bind("<Unmap>", self._on_root_unmap, add="+")
        self.root.after(50, lambda: _enable_dark_title_bar(self.root))

    def _apply_window_icon(self) -> None:
        try:
            if not ICON_PATH.is_file():
                logger.warning("Window icon file not found: {}", ICON_PATH)
                return
            self.root.iconbitmap(str(ICON_PATH))
        except Exception as exc:  # noqa: BLE001 - icon is cosmetic
            logger.warning("Cannot set window icon {}: {}", ICON_PATH, exc)

    def _make_button(
        self, parent: tk.Misc, text: str, command: Callable[[], None],
        *, primary: bool = False,
    ) -> tk.Button:
        button = tk.Button(
            parent, text=text, command=command, font=UI_FONT,
            relief=tk.FLAT, bd=0, highlightthickness=0,
            padx=8, pady=5, cursor="hand2",
        )
        self._button_kinds[button] = "primary" if primary else "secondary"
        self._apply_button_style(button, enabled=False)
        return button

    def _create_upscaler(self) -> Upscaler:
        policy = UpscalePolicy(
            max_output_mp=self.settings.upscale_max_output_mp,
            balanced_sr_max_pixels=self.settings.balanced_sr_max_pixels,
            balanced_lanczos_max_pixels=self.settings.balanced_lanczos_max_pixels,
        )
        return Upscaler(
            self.settings.sr_weights_path,
            policy=policy,
            device_preference=self.settings.device,
            download_timeout_s=self.settings.download_timeout_s,
            download_retries=self.settings.download_retries,
        )

    def _load_text_processor(self) -> Any:
        dictionary_path = Path(self.settings.dict_path)
        if not dictionary_path.is_file():
            raise RuntimeError(f"Файл словаря не найден: {dictionary_path}")
        processor = create_text_processor(dictionary_path, _load_ru_stresser)
        if not processor.words:
            raise RuntimeError(f"Словарь пуст: {dictionary_path}")
        return processor

    def _default_sr_loader(self) -> None:
        self.upscaler.load_model()

    # ------------------------------------------------------------------
    # Status, labels and controls (UI thread)
    # ------------------------------------------------------------------
    def _resolve_initial_tts_rate(self) -> str:
        if os.environ.get(ENV_TTS_RATE, "").strip():
            rate = self.settings.tts_rate
        else:
            stored = load_tts_rate_preference(self.settings.local_app_data_dir)
            rate = stored or self.settings.tts_rate
        if rate not in TTS_RATE_LABELS:
            logger.warning("Unknown TTS rate {!r}; using fast", rate)
            return "fast"
        return rate

    def _resolve_initial_tts_speaker(self) -> str:
        stored = load_tts_speaker_preference(self.settings.local_app_data_dir)
        speaker = stored or self.settings.tts_speaker
        if speaker not in TTS_SPEAKER_LABELS:
            logger.warning(
                "Unknown TTS speaker {!r}; using {}", speaker,
                DEFAULT_TTS_SPEAKER,
            )
            return DEFAULT_TTS_SPEAKER
        return speaker

    def _queue_window_fit(self) -> None:
        if self._closing or self._fit_after_id is not None:
            return
        try:
            self._fit_after_id = self.root.after_idle(self._fit_window_height)
        except tk.TclError:
            self._fit_after_id = None

    def _fit_window_height(self) -> None:
        self._fit_after_id = None
        if self._closing:
            return
        try:
            self.root.update_idletasks()
            requested = int(self.root.winfo_reqheight())
        except tk.TclError:
            return
        if requested <= 0:
            return
        target = max(WINDOW_HEIGHT, min(WINDOW_MAX_HEIGHT, requested + 2))
        if target == self._window_height:
            return
        try:
            self.root.geometry(f"{WINDOW_WIDTH}x{target}")
        except tk.TclError:
            return
        self._window_height = target

    def _apply_button_style(self, button: tk.Button, enabled: bool) -> None:
        kind = self._button_kinds.get(button, "secondary")
        if not enabled:
            background = UI_BUTTON_DISABLED
            foreground = UI_DISABLED_TEXT
            active_background = UI_BUTTON_DISABLED
            active_foreground = UI_DISABLED_TEXT
        elif kind == "primary":
            background = UI_ACCENT
            foreground = "#ffffff"
            active_background = UI_ACCENT_ACTIVE
            active_foreground = "#ffffff"
        else:
            background = UI_BUTTON
            foreground = UI_TEXT
            active_background = UI_BUTTON_ACTIVE
            active_foreground = UI_TEXT
        try:
            button.config(
                bg=background, fg=foreground,
                activebackground=active_background,
                activeforeground=active_foreground,
                disabledforeground=foreground,
            )
        except tk.TclError:
            pass

    def _apply_tts_rate(self) -> None:
        setter = getattr(self.tts_model, "set_rate", None)
        if not callable(setter):
            return
        try:
            setter(self._tts_rate)
        except Exception as exc:  # noqa: BLE001 - UI must stay responsive
            logger.warning("Cannot apply speech rate {}: {}", self._tts_rate, exc)

    def _apply_tts_speaker(self) -> None:
        setter = getattr(self.tts_model, "set_speaker", None)
        if not callable(setter):
            return
        try:
            setter(self._tts_speaker)
        except Exception as exc:  # noqa: BLE001 - UI must stay responsive
            logger.warning("Cannot apply TTS voice {}: {}", self._tts_speaker, exc)

    def _on_speed_label(self, label: str) -> None:
        rate = TTS_RATE_CODES.get(label)
        if rate is None:
            logger.warning("Unknown speech rate label: {}", label)
            return
        if rate == self._tts_rate:
            return
        self._tts_rate = rate
        self._apply_tts_rate()
        try:
            save_tts_rate_preference(self.settings.local_app_data_dir, rate)
        except OSError as exc:
            logger.warning("Cannot save speech rate preference: {}", exc)
        logger.info("Speech rate selected: {} ({})", label, rate)

    def _on_voice_label(self, label: str) -> None:
        speaker = TTS_SPEAKER_CODES.get(label)
        if speaker is None:
            logger.warning("Unknown TTS voice label: {}", label)
            return
        if speaker == self._tts_speaker:
            return
        self._tts_speaker = speaker
        self._apply_tts_speaker()
        try:
            save_tts_speaker_preference(
                self.settings.local_app_data_dir, speaker,
            )
        except OSError as exc:
            logger.warning("Cannot save TTS voice preference: {}", exc)
        logger.info("TTS voice selected: {} ({})", label, speaker)

    def _show_status(self, text: str, kind: str = "info") -> None:
        color = UI_TEXT
        if kind == "error":
            color = UI_ERROR
        elif kind == "warning":
            color = UI_WARNING
        try:
            self.status_label.config(text=text, fg=color)
        except tk.TclError:
            pass
        self._queue_window_fit()

    def _notify(self, kind: str, title: str, message: str) -> None:
        if self._hidden_in_tray and self._tray_started and self._tray is not None:
            try:
                self._tray.notify(message, title)
            except Exception as exc:  # noqa: BLE001 - notifications must not crash the UI
                logger.warning("Tray notification failed ({}): {}", title, exc)
            else:
                logger.info("Tray notification: {} ({})", title, kind)
            return
        try:
            self._notifier(kind, title, message)
        except Exception as exc:  # noqa: BLE001 - notifications must not crash the UI
            logger.exception("Notification failed: {}", exc)

    def _log_hint(self) -> str:
        if self.log_path is None:
            return ""
        return f"\nПодробности в журнале: {self.log_path}"

    def _update_detail_label(self) -> None:
        parts = []
        if self._hotkey_error:
            parts.append("Горячая клавиша не зарегистрирована (см. журнал)")
        else:
            parts.append(f"Горячая клавиша: {HOTKEY.upper()}")
        status = self._readiness.status("sr")
        if status is ComponentStatus.READY:
            parts.append("Апскейл готов")
        elif status is ComponentStatus.FAILED:
            parts.append("Апскейл недоступен — работаем без увеличения")
        elif status is ComponentStatus.DISABLED:
            parts.append("Апскейл выключен (быстрый режим)")
        elif self._sr_loading:
            parts.append("Апскейл: загрузка…")
        else:
            parts.append("Апскейл: ожидание")
        try:
            self.detail_label.config(text="   |   ".join(parts))
        except tk.TclError:
            pass
        self._queue_window_fit()

    def _set_button(self, button: tk.Button, enabled: bool,
                    text: Optional[str] = None) -> None:
        try:
            button.config(state=tk.NORMAL if enabled else tk.DISABLED)
            if text is not None and button.cget("text") != text:
                button.config(text=text)
        except tk.TclError:
            pass
        self._apply_button_style(button, enabled)

    def _set_retry_visible(self, visible: bool) -> None:
        try:
            shown = bool(self.retry_button.winfo_manager())
            if visible and not shown:
                self.retry_button.pack(side=tk.RIGHT)
            elif not visible and shown:
                self.retry_button.pack_forget()
        except tk.TclError:
            pass

    def _refresh_ui(self) -> None:
        if self._closing:
            return
        state = self._state.state
        ready = self._readiness.is_ready()
        capture_enabled = bool(
            ready and can_start_capture(state) and self._overlay is None
        )
        self._set_button(self.capture_button, capture_enabled)
        stop_enabled = state in {AppState.SELECTING, AppState.PROCESSING, AppState.SPEAKING}
        self._set_button(self.stop_button, stop_enabled)
        pause_enabled = state is AppState.SPEAKING and self.audio.is_playing
        pause_text = "Продолжить" if self.audio.is_paused else "Пауза"
        self._set_button(self.pause_button, pause_enabled, text=pause_text)
        replay_enabled = bool(
            state is AppState.IDLE
            and self._active_token is None
            and self._last_audio_path
            and Path(self._last_audio_path).is_file()
        )
        self._set_button(self.replay_button, replay_enabled)
        pending_required = any(
            self._readiness.status(name) in (ComponentStatus.PENDING, ComponentStatus.FAILED)
            for name in REQUIRED_COMPONENTS
        )
        retry_enabled = bool(
            state in {AppState.IDLE, AppState.ERROR}
            and self._active_token is None
            and (pending_required or self._readiness.status("sr") is ComponentStatus.FAILED)
        )
        self._set_button(self.retry_button, retry_enabled)
        self._set_retry_visible(retry_enabled)
        self._queue_window_fit()

    # ------------------------------------------------------------------
    # State and hotkey
    # ------------------------------------------------------------------
    def _set_state(self, target: AppState) -> None:
        previous = self._state.state
        if previous is target:
            return
        self._state.transition(target)
        logger.info("State: {} -> {}", previous.value, target.value)

    def _register_hotkey(self) -> None:
        try:
            backend = self._hotkey_backend or _KeyboardHotkeyBackend()
            self._hotkey_backend = backend
            self._hotkey_id = backend.add_hotkey(HOTKEY, self._hotkey_callback)
            logger.info("Hotkey {} registered", HOTKEY)
        except Exception as exc:  # noqa: BLE001 - shown in the UI
            self._hotkey_error = str(exc)
            logger.error("Hotkey {} registration failed: {}", HOTKEY, exc)

    def _unregister_hotkey(self) -> None:
        hotkey_id = self._hotkey_id
        self._hotkey_id = None
        backend = self._hotkey_backend
        if hotkey_id is None or backend is None:
            return
        try:
            backend.remove_hotkey(hotkey_id)
            logger.info("Hotkey {} unregistered", HOTKEY)
        except Exception as exc:  # noqa: BLE001 - cleanup best effort
            logger.warning("Hotkey {} unregister failed: {}", HOTKEY, exc)

    def _hotkey_callback(self) -> None:
        # Runs on the keyboard thread: no Tk calls here, only enqueue.
        self._ui_events.put("capture")

    def _on_tray_toggle(self) -> None:
        # Runs on pystray's thread: enqueue only.
        self._ui_events.put("tray_toggle")

    def _on_tray_quit(self) -> None:
        # Runs on pystray's thread: enqueue only.
        self._ui_events.put("tray_quit")

    def _drain_ui_events(self) -> None:
        while not self._closing:
            try:
                event = self._ui_events.get_nowait()
            except queue.Empty:
                break
            if event == "capture":
                self.request_capture("hotkey")
            elif event == "tray_toggle":
                self._toggle_window_from_tray()
            elif event == "tray_quit":
                self.close()
                break

    def _start_tray(self) -> None:
        tray = self._tray
        if tray is None:
            tray = TrayController(
                ICON_PATH,
                title=WINDOW_TITLE,
                on_toggle=self._on_tray_toggle,
                on_quit=self._on_tray_quit,
            )
            self._tray = tray
        try:
            started = bool(tray.start())
        except Exception as exc:  # noqa: BLE001 - optional desktop integration
            logger.warning("Tray icon start failed: {}", exc)
            started = False
        if started:
            self._tray_started = True
            logger.info("Tray icon ready")
        else:
            self._tray_started = False
            logger.warning(
                "Tray icon unavailable; minimizing keeps the window in the taskbar"
            )

    def _stop_tray(self) -> None:
        self._tray_started = False
        tray = self._tray
        if tray is None:
            return
        try:
            tray.stop()
        except Exception as exc:  # noqa: BLE001 - cleanup best effort
            logger.warning("Cannot stop tray icon: {}", exc)

    def _on_root_map(self, _event: Any = None) -> None:
        if self._closing or not self._hidden_in_tray:
            return
        try:
            state = str(self.root.state())
        except tk.TclError:
            return
        if state not in {"withdrawn", "iconic"}:
            self._hidden_in_tray = False
            logger.info("Window shown from tray")

    def _on_root_unmap(self, _event: Any = None) -> None:
        if self._closing or self._hidden_in_tray or not self._tray_started:
            return
        try:
            state = str(self.root.state())
        except tk.TclError:
            return
        if state != "iconic":
            return
        self._hide_window_to_tray()

    def _hide_window_to_tray(self) -> None:
        if self._closing:
            return
        try:
            self.root.withdraw()
        except tk.TclError as exc:
            logger.warning("Cannot hide window to tray: {}", exc)
            return
        self._hidden_in_tray = True
        logger.info("Window minimized to tray")

    def _show_window(self) -> None:
        if self._closing:
            return
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        except tk.TclError as exc:
            logger.warning("Cannot show window from tray: {}", exc)
            return
        self._hidden_in_tray = False
        logger.info("Window shown from tray")

    def _toggle_window_from_tray(self) -> None:
        if self._closing:
            return
        if self._state.state is AppState.SELECTING:
            logger.info("Tray window toggle ignored during selection")
            return
        try:
            state = str(self.root.state())
        except tk.TclError:
            return
        if self._hidden_in_tray or state in {"withdrawn", "iconic"}:
            self._show_window()
        else:
            self._hide_window_to_tray()

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------
    def _start_initial_loading(self) -> None:
        if self._closing:
            return
        self._show_status("Загрузка моделей…")
        self._refresh_ui()
        self._start_required_load(tuple(REQUIRED_COMPONENTS))

    def _start_required_load(self, components: Sequence[str]) -> None:
        components = tuple(components)
        self._loading_components = components
        logger.info("Starting load for: {}", ", ".join(components))

        def job(ctx: JobContext) -> Dict[str, Optional[BaseException]]:
            return self._run_load_job(components, ctx)

        try:
            self._submit_job("load", job)
        except Exception as exc:  # noqa: BLE001 - UI must not stay busy
            logger.exception("Cannot submit load job: {}", exc)
            self._active_token = None
            self._active_kind = None
            self._active_context = None
            self._mark_pending_components_failed(str(exc))
            try:
                self._set_state(AppState.ERROR)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot switch to ERROR after load submit failure")
            self._show_status("Не удалось запустить загрузку. Нажмите «Повторить загрузку».", "error")
            self._refresh_ui()

    def _mark_pending_components_failed(self, message: str) -> None:
        for name in REQUIRED_COMPONENTS:
            if self._readiness.status(name) is ComponentStatus.PENDING:
                self._readiness.set_status(name, ComponentStatus.FAILED, message)

    def _run_load_job(
        self, components: Sequence[str], ctx: JobContext,
    ) -> Dict[str, Optional[BaseException]]:
        # Worker thread: no Tk calls, no recognized text in logs.
        results: Dict[str, Optional[BaseException]] = {}
        ctx.report_progress("loading", "Очистка старых файлов…", 0.0)
        try:
            self.storage.cleanup()
            self.storage.cleanup_temp()
        except Exception as exc:  # noqa: BLE001 - log and continue; models still needed
            logger.exception("Storage cleanup failed: {}", exc)
        total = max(1, len(components))
        for index, name in enumerate(components):
            ctx.raise_if_cancelled()
            label = COMPONENT_LABELS.get(name, name)
            ctx.report_progress("loading", f"Загрузка: {label}…", index / total)
            try:
                loader = self._loaders.get(name)
                if loader is None:
                    raise RuntimeError(f"Нет загрузчика для компонента {name}")
                result = loader()
                if result is None:
                    raise RuntimeError("загрузчик не вернул компонент")
            except JobCancelled:
                raise
            except Exception as exc:  # noqa: BLE001 - collected for the UI
                logger.opt(exception=exc).error("Component load failed: {} ({})", name, label)
                results[name] = exc
            else:
                setattr(self, COMPONENT_ATTRIBUTES[name], result)
                results[name] = None
                logger.info("Component loaded: {} ({})", name, label)
            ctx.report_progress("loading", f"Готово: {label}", (index + 1) / total)
        return results

    def retry_loading(self) -> None:
        if self._closing or self._active_token is not None:
            return
        state = self._state.state
        pending_required = [
            name for name in REQUIRED_COMPONENTS
            if self._readiness.status(name) in (ComponentStatus.PENDING, ComponentStatus.FAILED)
        ]
        if pending_required:
            if state not in (AppState.ERROR, AppState.IDLE):
                return
            for name in pending_required:
                self._readiness.set_status(name, ComponentStatus.PENDING)
            try:
                self._set_state(AppState.LOADING)
            except InvalidTransitionError:
                logger.exception("Cannot switch to LOADING for retry")
                return
            self._show_status("Загрузка моделей…")
            self._update_detail_label()
            self._refresh_ui()
            self._start_required_load(pending_required)
            return
        if self._readiness.status("sr") is ComponentStatus.FAILED:
            if state not in (AppState.IDLE, AppState.ERROR):
                return
            self._readiness.set_status("sr", ComponentStatus.PENDING)
            self._show_status("Повторная загрузка апскейла…")
            self._update_detail_label()
            self._refresh_ui()
            self._start_sr_loading_if_needed()

    def _start_sr_loading_if_needed(self) -> None:
        if self._closing:
            return
        if not self._readiness.is_ready():
            return
        if self._readiness.status("sr") is not ComponentStatus.PENDING:
            return
        if self._sr_loading:
            return
        self._sr_loading = True
        self._sr_thread = threading.Thread(
            target=self._sr_worker, name="ScreenSpeecher-sr-load", daemon=True,
        )
        self._sr_thread.start()
        logger.info("RealESRGAN background loading started")
        self._update_detail_label()
        self._refresh_ui()

    def _sr_worker(self) -> None:
        try:
            self._sr_loader()
        except Exception as exc:  # noqa: BLE001 - delivered to the UI
            self._sr_results.put(("error", exc))
        else:
            self._sr_results.put(("ready", None))

    def _drain_sr_results(self) -> None:
        changed = False
        while True:
            try:
                status, error = self._sr_results.get_nowait()
            except queue.Empty:
                break
            changed = True
            self._sr_loading = False
            self._sr_thread = None
            if status == "ready":
                self._readiness.set_status("sr", ComponentStatus.READY)
                logger.info("RealESRGAN ready")
            else:
                message = str(error) if error is not None else "неизвестная ошибка"
                self._readiness.set_status("sr", ComponentStatus.FAILED, message)
                logger.error("RealESRGAN unavailable: {}", message)
            self._update_detail_label()
        if changed:
            self._refresh_ui()

    def _on_load_success(self, results: Mapping[str, Optional[BaseException]]) -> None:
        if self._state.state is not AppState.LOADING:
            logger.warning("Load success in unexpected state {}", self._state.state.value)
        for name, error in results.items():
            if name not in COMPONENT_LABELS:
                continue
            if isinstance(error, BaseException):
                self._readiness.set_status(name, ComponentStatus.FAILED, str(error))
            elif error is None:
                self._readiness.set_status(name, ComponentStatus.READY)
        self._apply_tts_rate()
        self._apply_tts_speaker()
        self._update_detail_label()
        if self._readiness.is_ready():
            try:
                self._set_state(AppState.IDLE)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot switch to IDLE after loading")
            self._show_status("Готово. Нажмите «Вырезать область» или Ctrl+Alt+X.")
            logger.info(
                "Программа готова. Модели загружены; апскейл: {}; журнал: {}",
                self.settings.upscale_mode, self.log_path,
            )
            self._start_sr_loading_if_needed()
        else:
            try:
                self._set_state(AppState.ERROR)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot switch to ERROR after loading")
            message = self._build_load_error_message()
            self._show_status(_shorten(message, 350), "error")
            self._notify("error", "Ошибка загрузки", message + self._log_hint())
        self._refresh_ui()

    def _on_load_error(self, exc: BaseException) -> None:
        self._mark_pending_components_failed(str(exc) or type(exc).__name__)
        try:
            self._set_state(AppState.ERROR)
        except (InvalidTransitionError, RuntimeError):
            logger.exception("Cannot switch to ERROR after load failure")
        message = "Ошибка загрузки: " + (str(exc) or type(exc).__name__)
        self._show_status(_shorten(message, 350), "error")
        self._notify("error", "Ошибка загрузки", message + self._log_hint())
        self._refresh_ui()

    def _build_load_error_message(self) -> str:
        lines = ["Не удалось загрузить обязательные компоненты:"]
        for name in REQUIRED_COMPONENTS:
            if self._readiness.status(name) is ComponentStatus.FAILED:
                reason = self._readiness.errors.get(name, "неизвестная ошибка")
                lines.append(f"{COMPONENT_LABELS[name]} — {_shorten(reason, 240)}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Job plumbing
    # ------------------------------------------------------------------
    def _submit_job(self, kind: str, job: Callable[[JobContext], Any]) -> int:
        token = self._next_token + 1
        self._next_token = token
        self._active_token = token
        self._active_kind = kind
        self._active_context = None

        def callback(handler: Callable[[Any], None], payload: Any) -> None:
            if token != self._active_token:
                return
            try:
                handler(payload)
            except Exception:  # noqa: BLE001 - never let a UI callback kill the poll loop
                logger.exception("UI callback failed while handling {} job", kind)

        context = self.runner.submit(
            job,
            name=kind,
            on_progress=lambda progress: callback(self._handle_progress, progress),
            on_success=lambda value: callback(self._handle_success, value),
            on_error=lambda error: callback(self._handle_error, error),
            on_cancel=lambda: callback(self._handle_cancel, None),
        )
        self._active_context = context
        return token

    def _clear_active_job(self) -> None:
        self._active_token = None
        self._active_kind = None
        self._active_context = None
        self._loading_components = ()

    def _cancel_active_job(self, *, invalidate: bool) -> None:
        context = self._active_context
        self._active_context = None
        if invalidate:
            self._active_token = None
            self._active_kind = None
            self._loading_components = ()
        if context is not None:
            context.cancel()

    def _handle_progress(self, progress: JobProgress) -> None:
        if self._active_kind == "load":
            self._show_status(progress.message or PROGRESS_MESSAGES["loading"])
            return
        if self._active_kind != "capture":
            return
        if progress.stage == "speaking" and self._state.state is AppState.PROCESSING:
            try:
                self._set_state(AppState.SPEAKING)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot switch to SPEAKING on TTS progress")
        text = progress.message or PROGRESS_MESSAGES.get(progress.stage, "Обработка…")
        self._show_status(text)
        self._refresh_ui()

    def _handle_success(self, value: Any) -> None:
        kind = self._active_kind
        self._clear_active_job()
        if kind == "load":
            if isinstance(value, Mapping):
                self._on_load_success(value)
            else:
                self._on_load_error(RuntimeError("загрузчик вернул неожиданный результат"))
        elif kind == "capture":
            if isinstance(value, Mapping):
                self._on_capture_success(value)
            else:
                self._on_capture_error(RuntimeError("обработка вернула неожиданный результат"))

    def _handle_error(self, exc: BaseException) -> None:
        kind = self._active_kind
        self._clear_active_job()
        if kind == "load":
            self._on_load_error(exc)
        elif kind == "capture":
            self._on_capture_error(exc)

    def _handle_cancel(self, _payload: Any = None) -> None:
        kind = self._active_kind
        self._clear_active_job()
        self.audio.stop()
        if kind == "load":
            if self._closing:
                return
            try:
                self._set_state(AppState.ERROR)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot switch to ERROR after load cancel")
            self._show_status("Загрузка отменена.", "warning")
        elif kind == "capture":
            if self._state.state in {AppState.PROCESSING, AppState.SPEAKING}:
                try:
                    self._set_state(AppState.IDLE)
                except (InvalidTransitionError, RuntimeError):
                    logger.exception("Cannot switch to IDLE after capture cancel")
            self._show_status("Остановлено.")
            logger.info("Capture job cancelled")
        self._refresh_ui()

    # ------------------------------------------------------------------
    # Capture processing (worker)
    # ------------------------------------------------------------------
    def _run_capture_job(
        self, crop_image: Image.Image, full_image: Optional[Image.Image],
        ctx: JobContext,
    ) -> Dict[str, Any]:
        # Worker thread: no Tk calls.  Only character counts and timings are logged.
        started = time.perf_counter()
        task = None
        task_id = "?"
        stage = "подготовка"
        try:
            ctx.raise_if_cancelled()
            if self.text_processor is None or self.reader is None or self.tts_model is None:
                raise CaptureError(stage, "модели не готовы к обработке")
            stage = "сохранение"
            ctx.report_progress("saving", "Сохранение фрагмента…", 0.05)
            task = self.storage.create_task()
            task_id = task.id
            task.save_crop(crop_image)
            if self.settings.keep_debug_images and full_image is not None:
                task.save_full_screenshot(full_image)
            ctx.raise_if_cancelled()

            stage = "увеличение"
            ctx.report_progress("upscale", "Увеличение изображения…", 0.12)
            outcome = self.upscaler.process(
                crop_image, mode=self.settings.upscale_mode
            )
            if outcome.fallback_reason:
                logger.warning("Task {}: upscale fallback: {}", task_id,
                               outcome.fallback_reason)
            if self.settings.keep_debug_images:
                task.save_upscaled(outcome.image)
            ctx.raise_if_cancelled()

            stage = "распознавание"
            ctx.report_progress("ocr", "Распознавание текста…", 0.25)
            import numpy as np

            rgb = np.asarray(outcome.image.convert("RGB"), dtype=np.uint8)
            bgr = rgb[:, :, ::-1].copy()
            ocr_result = recognize(self.reader, bgr)
            recognized = ocr_result.text
            logger.info("Task {}: OCR chars={} lines={}", task_id,
                        len(recognized), len(ocr_result.lines))
            task.save_recognized(recognized)
            if not recognized.strip():
                logger.warning("Task {}: no text recognized", task_id)
                elapsed = time.perf_counter() - started
                logger.info("Task {} finished without text in {:.2f}s", task_id, elapsed)
                return {
                    "task_id": task.id,
                    "text_empty": True,
                    "recognized_chars": 0,
                    "audio_path": None,
                    "fallback_reason": outcome.fallback_reason,
                    "used_sr": outcome.used_sr,
                    "tts_chunks": 0,
                    "elapsed_s": elapsed,
                }
            ctx.raise_if_cancelled()

            stage = "коррекция"
            ctx.report_progress("text", "Подготовка текста…", 0.45)
            cleaned = self.text_processor.normalize_recognized_text(recognized)
            corrected = self.text_processor.correct_text(cleaned)
            task.save_corrected(corrected)
            processed = self.text_processor.process_text(corrected)
            task.save_processed(processed)
            ctx.raise_if_cancelled()

            stage = "озвучивание"
            ctx.report_progress("tts", "Синтез речи…", 0.55)
            pipeline = TtsPipeline(
                self.tts_model, self.audio,
                chunk_chars=self.settings.tts_chunk_chars,
                max_chars=self.settings.max_tts_chars,
                sample_rate=self.settings.tts_sample_rate,
            )
            try:
                tts_result = pipeline.run(
                    processed, task.temp_directory, task.audio_path, ctx=ctx,
                )
            except TtsCancelled:
                raise JobCancelled("озвучивание отменено") from None
            elapsed = time.perf_counter() - started
            logger.info(
                "Task {} finished: chars={} chunks={} first_audio={} total={:.2f}s fallback={}",
                task_id, len(recognized), len(tts_result.chunk_texts),
                "n/a" if tts_result.first_audio_s is None
                else f"{tts_result.first_audio_s:.2f}s",
                elapsed, outcome.fallback_reason,
            )
            return {
                "task_id": task.id,
                "text_empty": False,
                "recognized_chars": len(recognized),
                "audio_path": str(tts_result.final_audio),
                "fallback_reason": outcome.fallback_reason,
                "used_sr": outcome.used_sr,
                "tts_chunks": len(tts_result.chunk_texts),
                "first_audio_s": tts_result.first_audio_s,
                "elapsed_s": elapsed,
            }
        except JobCancelled:
            raise
        except CaptureError:
            raise
        except Exception as exc:  # noqa: BLE001 - converted into a clear stage error
            raise CaptureError(stage, str(exc) or type(exc).__name__, task_id) from exc
        finally:
            try:
                if task is not None:
                    self.storage.cleanup(active=[task.directory])
                else:
                    self.storage.cleanup()
                self.storage.cleanup_temp()
            except Exception as exc:  # noqa: BLE001 - cleanup must not hide results
                logger.exception("Task {}: storage cleanup failed: {}", task_id, exc)

    def _on_capture_success(self, result: Mapping[str, Any]) -> None:
        if self._state.state in {AppState.PROCESSING, AppState.SPEAKING}:
            try:
                self._set_state(AppState.IDLE)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot switch to IDLE after capture success")
        if result.get("text_empty"):
            self._show_status("Текст не распознан.", "warning")
            self._notify("info", "Результат", "Текст не распознан.")
            self._refresh_ui()
            return
        audio_path = result.get("audio_path")
        if audio_path:
            self._last_audio_path = str(audio_path)
        chars = int(result.get("recognized_chars", 0))
        chunks = int(result.get("tts_chunks", 0))
        final = f"Готово: {chars} символов"
        if chunks:
            final += f", озвучено частей: {chunks}"
        if result.get("fallback_reason"):
            final += " (без апскейла)"
        self._show_status(final)
        logger.info("Capture result: chars={} chunks={} fallback={}",
                    chars, chunks, result.get("fallback_reason"))
        self._refresh_ui()

    def _on_capture_error(self, exc: BaseException) -> None:
        if self._state.state in {AppState.PROCESSING, AppState.SPEAKING}:
            try:
                self._set_state(AppState.IDLE)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot switch to IDLE after capture error")
        if isinstance(exc, CaptureError):
            message = f"Ошибка на этапе «{exc.stage}»: {exc}"
        else:
            message = "Ошибка обработки: " + (str(exc) or type(exc).__name__)
        logger.opt(exception=exc).error("Capture failed: {}", message)
        self._show_status(_shorten(message, 350), "error")
        self._notify("error", "Ошибка обработки", message + self._log_hint())
        self._refresh_ui()

    # ------------------------------------------------------------------
    # User actions
    # ------------------------------------------------------------------
    def request_capture(self, source: str = "button") -> None:
        if self._closing:
            return
        if not self._readiness.is_ready():
            if source == "button":
                self._show_status("Модели ещё загружаются или не готовы.", "warning")
            logger.info("Capture ignored ({}) - components are not ready", source)
            return
        state = self._state.state
        if not can_start_capture(state):
            logger.info("Capture ignored ({}) - state {}", source, state.value)
            return
        if state is AppState.SPEAKING:
            # A TTS pipeline job or a replay is active.  Invalidate its UI
            # callbacks, cancel the job and stop sound before selecting anew.
            self._cancel_active_job(invalidate=True)
            self.audio.stop()
        self._pending_capture_source = source
        self._start_selection()

    def _remember_capture_window_context(self, source: str) -> None:
        """Remember which window should be restored after the overlay closes."""
        try:
            state = str(self.root.state())
        except tk.TclError:
            state = "withdrawn"
        visible = not self._hidden_in_tray and state not in {"withdrawn", "iconic"}
        foreground = get_foreground_window()
        main_handle = get_window_handle(self.root)
        app_active = bool(main_handle and foreground == main_handle)
        restore_window = bool(
            visible and (source == "button" or app_active or not self._tray_started)
        )
        # A minimized window without a tray icon already stays off-screen; do
        # not withdraw it or it would lose its taskbar button with no way back.
        hide_main = not (not self._tray_started and state == "iconic")
        self._previous_foreground_hwnd = foreground
        self._restore_window_after_selection = restore_window
        self._selection_hide_main_window = hide_main
        self._selection_window_context = True
        logger.info(
            "Capture window context: source={} visible={} active={} tray={} restore={} hide={}",
            source, visible, app_active, self._tray_started, restore_window, hide_main,
        )

    def _start_selection(self) -> None:
        source = self._pending_capture_source
        self._pending_capture_source = "button"
        try:
            self._set_state(AppState.SELECTING)
        except (InvalidTransitionError, RuntimeError):
            logger.exception("Cannot enter SELECTING state")
            return
        self._remember_capture_window_context(source)
        self._show_status("Выделите область на экране. Esc — отмена.")
        self._refresh_ui()
        logger.info("Selection started (source={})", source)
        if self._capture_after_id is not None:
            try:
                self.root.after_cancel(self._capture_after_id)
            except tk.TclError:
                pass
            self._capture_after_id = None
        try:
            if self._selection_hide_main_window:
                self.root.withdraw()
            self.root.update_idletasks()
        except tk.TclError as exc:
            logger.exception("Cannot hide main window: {}", exc)
            self._abort_selection("Не удалось скрыть окно программы.", error=True)
            return
        self._capture_after_id = self.root.after(
            CAPTURE_DELAY_MS, self._capture_screen_for_selection,
        )

    def _capture_screen_for_selection(self) -> None:
        self._capture_after_id = None
        if self._closing or self._state.state is not AppState.SELECTING:
            return
        try:
            screenshot = take_screenshot()
        except Exception as exc:  # noqa: BLE001 - shown to the user
            logger.opt(exception=exc).error("Full-screen capture failed")
            self._abort_selection(
                "Не удалось снять экран: " + (str(exc) or type(exc).__name__),
                error=True,
            )
            return
        self._full_screenshot = screenshot
        try:
            self._show_selection_overlay(screenshot)
        except Exception as exc:  # noqa: BLE001 - restore the window
            logger.exception("Cannot open selection overlay: {}", exc)
            self._abort_selection(
                "Не удалось открыть окно выбора области: " + (
                    str(exc) or type(exc).__name__
                ),
                error=True,
            )

    def _show_selection_overlay(self, image: Image.Image) -> None:
        overlay = tk.Toplevel(self.root)
        self._overlay = overlay
        overlay.overrideredirect(True)
        overlay.geometry(f"{image.width}x{image.height}+0+0")
        overlay.attributes("-topmost", True)
        overlay.configure(cursor="crosshair")
        overlay.protocol("WM_DELETE_WINDOW", self._cancel_selection)
        overlay.bind("<Escape>", lambda _event: self._cancel_selection())

        canvas = tk.Canvas(
            overlay, width=image.width, height=image.height,
            highlightthickness=0, bd=0,
        )
        canvas.pack(fill=tk.BOTH, expand=True)
        self._overlay_canvas = canvas
        photo = ImageTk.PhotoImage(image)
        self._overlay_photo = photo
        self._overlay_image = image
        canvas.create_image(0, 0, anchor=tk.NW, image=photo)
        canvas.create_rectangle(0, 0, min(image.width, 455), 34, fill="#111111", outline="")
        canvas.create_text(
            12, 17, anchor="w", fill="#ffffff",
            text="Выделите область мышью. Esc — отмена",
        )
        canvas.bind("<ButtonPress-1>", self._on_selection_press)
        canvas.bind("<B1-Motion>", self._on_selection_drag)
        canvas.bind("<ButtonRelease-1>", self._on_selection_release)
        overlay.deiconify()
        overlay.lift()
        overlay.focus_force()
        try:
            overlay.grab_set()
        except tk.TclError as exc:
            logger.warning("Cannot set mouse grab: {}", exc)
        logger.info("Selection overlay shown: {}x{}", image.width, image.height)

    def _on_selection_press(self, event: tk.Event) -> None:
        if self._overlay_canvas is None:
            return
        self._selection_start = (int(event.x), int(event.y))
        if self._selection_rect is not None:
            try:
                self._overlay_canvas.delete(self._selection_rect)
            except tk.TclError:
                pass
        self._selection_rect = self._overlay_canvas.create_rectangle(
            event.x, event.y, event.x, event.y, outline="#ff2020", width=2,
        )

    def _on_selection_drag(self, event: tk.Event) -> None:
        if (
            self._overlay_canvas is None or self._selection_rect is None
            or self._selection_start is None
        ):
            return
        start_x, start_y = self._selection_start
        try:
            self._overlay_canvas.coords(
                self._selection_rect, start_x, start_y, event.x, event.y,
            )
        except tk.TclError:
            pass

    def _on_selection_release(self, event: tk.Event) -> None:
        self._finish_selection(int(event.x), int(event.y))

    def _finish_selection(self, end_x: int, end_y: int) -> None:
        if self._closing or self._state.state is not AppState.SELECTING:
            return
        start = self._selection_start
        image = self._full_screenshot
        crop: Optional[Image.Image] = None
        full_image: Optional[Image.Image] = None
        error: Optional[str] = None
        try:
            if start is None or image is None:
                error = "Начальная точка выделения не найдена."
            else:
                normalized = normalize_selection(
                    start[0], start[1], end_x, end_y,
                    image.width, image.height,
                )
                if normalized is None:
                    error = "Слишком маленькая область выделения. Выделите область ещё раз."
                else:
                    left, top, width, height = normalized
                    crop = image.crop((left, top, left + width, top + height))
                    if self.settings.keep_debug_images:
                        full_image = image
                    logger.info(
                        "Selection region: x={} y={} w={} h={}",
                        left, top, width, height,
                    )
        except Exception as exc:  # noqa: BLE001 - restore the window through finally
            logger.opt(exception=exc).error("Selection crop failed")
            error = "Не удалось обработать выделение: " + (
                str(exc) or type(exc).__name__
            )
        finally:
            self._close_overlay()
            self._full_screenshot = None
        if error is not None or crop is None:
            try:
                self._set_state(AppState.IDLE)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot return to IDLE after invalid selection")
            self._show_status(error or "Область не выделена.", "warning")
            self._notify("warning", "Выделение области", error or "Область не выделена.")
            self._refresh_ui()
            return
        self._start_capture_job(crop, full_image)

    def _start_capture_job(
        self, crop: Image.Image, full_image: Optional[Image.Image],
    ) -> None:
        if self._closing:
            return
        try:
            self._set_state(AppState.PROCESSING)
        except (InvalidTransitionError, RuntimeError):
            logger.exception("Cannot enter PROCESSING state")
            self._show_status("Не удалось запустить обработку.", "error")
            self._refresh_ui()
            return
        self._show_status("Обработка изображения…")
        self._refresh_ui()

        def job(ctx: JobContext) -> Dict[str, Any]:
            return self._run_capture_job(crop, full_image, ctx)

        try:
            self._submit_job("capture", job)
        except Exception as exc:  # noqa: BLE001 - never leave the UI busy
            logger.exception("Cannot submit capture job: {}", exc)
            self._active_token = None
            self._active_kind = None
            self._active_context = None
            try:
                self._set_state(AppState.IDLE)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot switch to IDLE after capture submit failure")
            message = "Не удалось запустить обработку: " + (str(exc) or type(exc).__name__)
            self._show_status(message, "error")
            self._notify("error", "Ошибка обработки", message + self._log_hint())
            self._refresh_ui()

    def _abort_selection(self, message: str, *, error: bool = False) -> None:
        if self._capture_after_id is not None:
            try:
                self.root.after_cancel(self._capture_after_id)
            except tk.TclError:
                pass
            self._capture_after_id = None
        self._full_screenshot = None
        self._close_overlay()
        if self._state.state is AppState.SELECTING:
            try:
                self._set_state(AppState.IDLE)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot return to IDLE after selection failure")
        self._show_status(message, "error" if error else "warning")
        if error:
            self._notify("error", "Выделение области", message + self._log_hint())
        self._refresh_ui()

    def _cancel_selection(self) -> None:
        if self._closing or self._state.state is not AppState.SELECTING:
            return
        logger.info("Selection cancelled")
        self._full_screenshot = None
        self._close_overlay()
        try:
            self._set_state(AppState.IDLE)
        except (InvalidTransitionError, RuntimeError):
            logger.exception("Cannot return to IDLE after selection cancel")
        self._show_status("Выделение отменено.")
        self._refresh_ui()

    def _close_overlay(self) -> None:
        overlay = self._overlay
        self._overlay = None
        self._overlay_canvas = None
        self._overlay_photo = None
        self._overlay_image = None
        self._selection_start = None
        self._selection_rect = None
        if overlay is not None:
            try:
                overlay.grab_release()
            except tk.TclError:
                pass
            try:
                overlay.destroy()
            except tk.TclError:
                pass
        context_valid = self._selection_window_context
        self._selection_window_context = False
        restore_window = (
            self._restore_window_after_selection if context_valid else True
        )
        previous_foreground = self._previous_foreground_hwnd
        self._restore_window_after_selection = False
        self._selection_hide_main_window = False
        self._previous_foreground_hwnd = 0
        if self._closing:
            return
        try:
            self.root.config(cursor="")
        except tk.TclError:
            pass
        if restore_window:
            try:
                self.root.deiconify()
                self.root.lift()
                self.root.focus_force()
            except tk.TclError:
                pass
            else:
                self._hidden_in_tray = False
            return
        if self._tray_started:
            self._hidden_in_tray = True
        if context_valid and previous_foreground:
            if not restore_foreground_window(previous_foreground):
                logger.debug(
                    "Cannot restore foreground window after selection; hwnd={}",
                    previous_foreground,
                )

    def stop_current(self) -> None:
        if self._closing:
            return
        state = self._state.state
        if state is AppState.SELECTING:
            self._cancel_selection()
            return
        if state not in {AppState.PROCESSING, AppState.SPEAKING}:
            return
        if self._active_context is not None and self._active_token is not None:
            logger.info("Stop requested for {} job", self._active_kind)
            self._active_context.cancel()
            self.audio.stop()
            self._show_status("Остановка…")
            self._refresh_ui()
            return
        self.audio.stop()
        if state is AppState.SPEAKING:
            try:
                self._set_state(AppState.IDLE)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot return to IDLE after stopping replay")
            self._show_status("Остановлено.")
            self._refresh_ui()

    def toggle_pause(self) -> None:
        if self._closing or self._state.state is not AppState.SPEAKING:
            return
        if self.audio.is_paused:
            if self.audio.resume():
                logger.info("Playback resumed")
                self._show_status("Озвучивание…")
            else:
                logger.warning("Playback resume requested but no active output")
        elif self.audio.is_playing:
            if self.audio.pause():
                logger.info("Playback paused")
                self._show_status("Пауза.")
            else:
                logger.warning("Playback pause requested but no active output")
        self._refresh_ui()

    def replay_audio(self) -> None:
        if self._closing or self._active_token is not None:
            return
        state = self._state.state
        if state not in {AppState.IDLE, AppState.SPEAKING}:
            return
        path = self._last_audio_path
        if not path or not Path(path).is_file():
            self._last_audio_path = None
            self._show_status("Нет сохранённого звука для повтора.", "warning")
            self._refresh_ui()
            return
        try:
            self.audio.play(path)
        except Exception as exc:  # noqa: BLE001 - reported to the user
            logger.error("Replay failed to start: {}", exc)
            self._show_status(
                "Не удалось воспроизвести звук: " + (str(exc) or type(exc).__name__),
                "error",
            )
            self._refresh_ui()
            return
        if state is AppState.IDLE:
            try:
                self._set_state(AppState.SPEAKING)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot switch to SPEAKING for replay")
        self._show_status("Повторное воспроизведение…")
        self._refresh_ui()

    # ------------------------------------------------------------------
    # Periodic UI processing
    # ------------------------------------------------------------------
    def _poll(self) -> None:
        self._poll_after_id = None
        if self._closing:
            return
        try:
            self.runner.process_events()
            self._drain_ui_events()
            if self._closing:
                return
            self._drain_sr_results()
            self._check_audio_state()
            self._refresh_ui()
        except Exception:  # noqa: BLE001 - keep the periodic loop alive
            logger.exception("UI poll failed")
        finally:
            if not self._closing:
                try:
                    self._poll_after_id = self.root.after(POLL_INTERVAL_MS, self._poll)
                except tk.TclError:
                    logger.exception("Cannot reschedule UI poll")

    def _check_audio_state(self) -> None:
        if self._active_kind == "capture":
            return
        error = self.audio.consume_error()
        if error is not None:
            logger.error("Audio playback failed: {}", error)
            self._show_status(
                "Ошибка воспроизведения звука. Подробности в журнале.", "error",
            )
            self._notify("error", "Ошибка звука",
                         "Не удалось воспроизвести звук: " + str(error) + self._log_hint())
            if self._state.state is AppState.SPEAKING:
                try:
                    self._set_state(AppState.IDLE)
                except (InvalidTransitionError, RuntimeError):
                    logger.exception("Cannot return to IDLE after audio error")
            return
        if self._state.state is AppState.SPEAKING and not self.audio.is_playing:
            try:
                self._set_state(AppState.IDLE)
            except (InvalidTransitionError, RuntimeError):
                logger.exception("Cannot return to IDLE after replay finished")
            self._show_status("Готово.")

    def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        logger.info("Closing application")
        try:
            if self._state.state is not AppState.CLOSING:
                self._set_state(AppState.CLOSING)
        except (InvalidTransitionError, RuntimeError):
            logger.exception("Cannot switch to CLOSING")
        for attribute in ("_poll_after_id", "_capture_after_id"):
            after_id = getattr(self, attribute)
            if after_id is not None:
                try:
                    self.root.after_cancel(after_id)
                except tk.TclError:
                    pass
                setattr(self, attribute, None)
        self._full_screenshot = None
        self._close_overlay()
        if self._active_context is not None:
            try:
                self._active_context.cancel()
            except Exception as exc:  # noqa: BLE001 - cleanup best effort
                logger.warning("Cannot cancel active job: {}", exc)
        self._active_token = None
        self._active_kind = None
        self._active_context = None
        self._loading_components = ()
        try:
            self.audio.stop()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Cannot stop audio on close: {}", exc)
        self._unregister_hotkey()
        self._stop_tray()
        try:
            stopped = self.runner.shutdown(wait=True, timeout=5.0)
            if not stopped:
                logger.warning("Worker did not stop within 5 seconds; closing anyway")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Worker shutdown failed: {}", exc)
        try:
            stopped = self.audio.close(timeout=2.0)
            if not stopped:
                logger.warning("Audio thread did not stop within 2 seconds")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Audio shutdown failed: {}", exc)
        try:
            self.root.destroy()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Cannot destroy main window: {}", exc)
        # Tk objects must be finalized on the UI thread; collecting here also
        # catches command/widget cycles while the interpreter still exists.
        gc.collect()
        logger.info("Application closed")


def _show_already_running() -> None:
    try:
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(
            WINDOW_TITLE,
            "ScreenSpeecher уже запущен. Его значок находится в трее.",
        )
        root.destroy()
    except Exception as exc:  # noqa: BLE001 - fall back to the console if present
        if sys.stderr is not None:
            print("ScreenSpeecher is already running: %s" % exc, file=sys.stderr)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Application entry point (also usable from tests)."""
    del argv
    enable_dpi_awareness()
    lock = SingleInstanceLock()
    if not lock.acquire():
        _show_already_running()
        return 1
    exit_code = 0
    app: Optional[ScreenSpeecherApp] = None
    try:
        settings = load_settings()
        try:
            settings.ensure_directories()
        except OSError as exc:
            if sys.stderr is not None:
                print("Cannot create application directories: %s" % exc, file=sys.stderr)
            exit_code = 2
            return exit_code
        log_path = setup_logging(settings.logs_dir)
        install_exception_hooks()
        logger.info(
            "ScreenSpeecher {} starting; python={}; log={}",
            __version__, sys.executable, log_path,
        )
        root = tk.Tk()
        app = ScreenSpeecherApp(
            root, settings, log_path=log_path, enable_tray=True,
        )
        root.mainloop()
        return 0
    except Exception:
        logger.exception("Fatal application error")
        exit_code = 1
        return exit_code
    finally:
        if app is not None:
            try:
                app.close()
            except Exception as exc:  # noqa: BLE001
                logger.exception("Application close failed: {}", exc)
        lock.release()
        logger.info("ScreenSpeecher stopped with code {}", exit_code)


__all__ = ["CaptureError", "ScreenSpeecherApp", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
