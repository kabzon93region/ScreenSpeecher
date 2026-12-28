"""Loguru file/console logging, exception hooks and stdlib bridge."""
from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from loguru import logger

LOG_FILENAME = "ScreenSpeecher.log"
LOG_FORMAT_FILE = "[{time:YYYY-MM-DD HH:mm:ss}] | {level: <8} | {message}"
LOG_FORMAT_CONSOLE = "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>"

_bridge_handlers: list[Tuple[logging.Logger, logging.Handler]] = []
_bridge_previous: Dict[str, Any] = {}


class _StdlibBridge(logging.Handler):
    """Forward standard-library logging records to loguru."""

    _methods = {
        "DEBUG": logger.debug,
        "INFO": logger.info,
        "WARNING": logger.warning,
        "ERROR": logger.error,
        "CRITICAL": logger.critical,
    }

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            text = f"{record.name}: {message}"
            if record.exc_info:
                level = record.levelname if record.levelname in self._methods else "ERROR"
                logger.opt(exception=record.exc_info).log(level, text)
            else:
                method = self._methods.get(record.levelname)
                if method is None:
                    logger.log(record.levelno, text)
                else:
                    method(text)
        except Exception:  # noqa: BLE001 - logging must never crash the app
            self.handleError(record)


def _remove_bridge() -> None:
    for logger_obj, handler in _bridge_handlers:
        logger_obj.removeHandler(handler)
        try:
            handler.close()
        except Exception:  # noqa: BLE001 - cleanup only
            pass
    _bridge_handlers.clear()
    if _bridge_previous:
        root = logging.getLogger()
        app_logger = logging.getLogger("screenspeecher")
        if "root_level" in _bridge_previous:
            root.setLevel(_bridge_previous["root_level"])
        if "app_level" in _bridge_previous:
            app_logger.setLevel(_bridge_previous["app_level"])
        if "app_propagate" in _bridge_previous:
            app_logger.propagate = _bridge_previous["app_propagate"]
        _bridge_previous.clear()


def setup_logging(
    logs_dir: Path,
    *,
    level: str = "INFO",
    console: bool = True,
    rotation: str = "10 MB",
    retention: int = 5,
) -> Path:
    """Configure loguru (stderr + rotating file) and the stdlib bridge.

    Returns the active log file path.  The log does not contain screen or
    recognized-text content; modules log sizes, timings and errors only.
    When launched with ``pythonw.exe`` there are no console streams, so the
    console sink is skipped and logging goes to the file only.
    """
    logs_dir = Path(logs_dir)
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / LOG_FILENAME
    logger.remove()
    if console and sys.stderr is not None:
        logger.add(
            sys.stderr, level=level, format=LOG_FORMAT_CONSOLE,
            colorize=bool(getattr(sys.stderr, "isatty", lambda: False)()),
            backtrace=False, diagnose=False,
        )
    logger.add(
        str(log_path), level=level, rotation=rotation, retention=retention,
        encoding="utf-8", format=LOG_FORMAT_FILE, backtrace=False,
        diagnose=False, enqueue=False,
    )

    _remove_bridge()
    root = logging.getLogger()
    app_logger = logging.getLogger("screenspeecher")
    _bridge_previous.update({
        "root_level": root.level,
        "app_level": app_logger.level,
        "app_propagate": app_logger.propagate,
    })
    root.setLevel(logging.WARNING)
    root_bridge = _StdlibBridge(level=logging.WARNING)
    root.addHandler(root_bridge)
    _bridge_handlers.append((root, root_bridge))

    app_logger.setLevel(logging.INFO)
    app_logger.propagate = False
    app_bridge = _StdlibBridge(level=logging.INFO)
    app_logger.addHandler(app_bridge)
    _bridge_handlers.append((app_logger, app_bridge))

    logger.info("Logging initialized: {}", log_path)
    return log_path


def reset_logging() -> None:
    """Remove handlers added by :func:`setup_logging` (mainly for tests)."""
    _remove_bridge()
    logger.remove()


def tk_exception_handler(exc_type: type[BaseException], exc_value: BaseException,
                         exc_traceback: Any) -> None:
    logger.opt(exception=(exc_type, exc_value, exc_traceback)).critical(
        "Uncaught exception in Tk callback"
    )


def install_exception_hooks() -> Tuple[Callable[..., Any], Callable[..., Any]]:
    """Install sys/threading excepthooks that write uncaught errors to the log.

    Returns the previous hooks so callers (tests) can restore them.
    """
    previous_sys = sys.excepthook
    previous_thread = threading.excepthook

    def sys_hook(exc_type: type[BaseException], exc_value: BaseException,
                 exc_traceback: Any) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        logger.opt(exception=(exc_type, exc_value, exc_traceback)).critical(
            "Uncaught exception"
        )

    def thread_hook(args: Any) -> None:
        if args.exc_type is SystemExit:
            return
        name = getattr(getattr(args, "thread", None), "name", "?")
        logger.opt(exception=(args.exc_type, args.exc_value, args.exc_traceback)).critical(
            "Uncaught exception in thread {}", name
        )

    sys.excepthook = sys_hook
    threading.excepthook = thread_hook
    return previous_sys, previous_thread


__all__ = [
    "LOG_FILENAME", "install_exception_hooks", "reset_logging", "setup_logging",
    "tk_exception_handler",
]
