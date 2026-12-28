"""Single-instance guard via a Windows named mutex."""
from __future__ import annotations

import ctypes
import logging
import sys
from typing import Any, Optional

logger = logging.getLogger(__name__)

ERROR_ALREADY_EXISTS = 183
DEFAULT_MUTEX_NAME = "Local\\ScreenSpeecher.SingleInstance"


class SingleInstanceLock:
    """Acquire a per-session Windows mutex; release it on exit."""

    def __init__(self, name: str = DEFAULT_MUTEX_NAME) -> None:
        self.name = name
        self._handle: Any = None
        self._kernel32: Any = None

    @property
    def acquired(self) -> bool:
        return self._handle is not None

    def acquire(self) -> bool:
        if self._handle is not None:
            return True
        if sys.platform != "win32":
            self._handle = object()
            return True
        try:
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [
                wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR,
            ]
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL
            handle = kernel32.CreateMutexW(None, False, self.name)
            last_error = ctypes.get_last_error()
            if not handle:
                logger.error(
                    "CreateMutexW failed for %s (winerror=%s); continuing without guard",
                    self.name, last_error,
                )
                return True
            if last_error == ERROR_ALREADY_EXISTS:
                kernel32.CloseHandle(handle)
                return False
            self._handle = handle
            self._kernel32 = kernel32
            return True
        except OSError as exc:
            logger.error("Cannot create single-instance mutex: %s; continuing without guard", exc)
            return True
        except Exception as exc:  # noqa: BLE001 - keep the app usable on unexpected ctypes errors
            logger.exception("Unexpected single-instance mutex error: %s", exc)
            return True

    def release(self) -> None:
        handle = self._handle
        kernel32 = self._kernel32
        self._handle = None
        self._kernel32 = None
        if handle is not None and kernel32 is not None:
            try:
                kernel32.CloseHandle(handle)
            except Exception as exc:  # noqa: BLE001 - best effort on shutdown
                logger.warning("CloseHandle failed for mutex %s: %s", self.name, exc)

    def __enter__(self) -> "SingleInstanceLock":
        self.acquire()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.release()


__all__ = ["DEFAULT_MUTEX_NAME", "SingleInstanceLock"]
