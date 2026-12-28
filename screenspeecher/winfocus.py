"""Best-effort Windows foreground-window helpers for background capture.

When the user triggers a capture from another application, the selection
overlay temporarily takes focus.  After the selection closes we return focus
to the window that was active before the overlay appeared.  All functions
are safe to call on non-Windows platforms (they return zero/False).
"""
from __future__ import annotations

import ctypes
import logging
import sys
from typing import Any

logger = logging.getLogger(__name__)


def get_foreground_window() -> int:
    """Return the HWND of the current foreground window, or 0."""
    if sys.platform != "win32":
        return 0
    try:
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        return int(user32.GetForegroundWindow() or 0)
    except Exception as exc:  # noqa: BLE001 - optional Windows integration
        logger.warning("Cannot read foreground window: %s", exc)
        return 0


def get_window_handle(widget: Any) -> int:
    """Return the top-level Win32 HWND for a Tk widget (usually the root)."""
    if sys.platform != "win32":
        return 0
    try:
        widget.update_idletasks()
        user32 = ctypes.windll.user32
        user32.GetParent.argtypes = [ctypes.c_void_p]
        user32.GetParent.restype = ctypes.c_void_p
        inner = int(widget.winfo_id())
        if inner <= 0:
            return 0
        parent = user32.GetParent(ctypes.c_void_p(inner))
        return int(parent or inner)
    except Exception as exc:  # noqa: BLE001 - optional Windows integration
        logger.warning("Cannot read window handle: %s", exc)
        return 0


def restore_foreground_window(window_handle: int) -> bool:
    """Try to make *window_handle* the foreground window again.

    The direct call normally succeeds because our overlay was the foreground
    window immediately before it was destroyed.  If Windows rejects it, retry
    once while attached to the current foreground thread's input queue.
    """
    if sys.platform != "win32" or not window_handle:
        return False
    handle = int(window_handle)
    try:
        user32 = ctypes.windll.user32
        user32.IsWindow.argtypes = [ctypes.c_void_p]
        user32.IsWindow.restype = ctypes.c_bool
        if not user32.IsWindow(ctypes.c_void_p(handle)):
            logger.debug("Cannot restore focus: window %s no longer exists", handle)
            return False
        user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        user32.SetForegroundWindow.restype = ctypes.c_bool
        if user32.SetForegroundWindow(ctypes.c_void_p(handle)):
            return True
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        foreground = int(user32.GetForegroundWindow() or 0)
        if not foreground:
            return False
        user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
        target_thread = int(user32.GetWindowThreadProcessId(ctypes.c_void_p(handle), None))
        foreground_thread = int(user32.GetWindowThreadProcessId(ctypes.c_void_p(foreground), None))
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentThreadId.restype = ctypes.c_ulong
        current_thread = int(kernel32.GetCurrentThreadId())
        attached = False
        if foreground_thread and foreground_thread != current_thread:
            user32.AttachThreadInput.argtypes = [ctypes.c_ulong, ctypes.c_ulong, ctypes.c_bool]
            user32.AttachThreadInput.restype = ctypes.c_bool
            attached = bool(user32.AttachThreadInput(current_thread, foreground_thread, True))
        try:
            user32.BringWindowToTop.argtypes = [ctypes.c_void_p]
            user32.BringWindowToTop.restype = ctypes.c_bool
            user32.BringWindowToTop(ctypes.c_void_p(handle))
            if user32.SetForegroundWindow(ctypes.c_void_p(handle)):
                return True
        finally:
            if attached:
                user32.AttachThreadInput(current_thread, foreground_thread, False)
    except Exception as exc:  # noqa: BLE001 - focus restore is best effort
        logger.warning("Cannot restore foreground window %s: %s", handle, exc)
        return False
    logger.debug(
        "SetForegroundWindow rejected for hwnd=%s target_thread=%s foreground_thread=%s",
        handle, target_thread, foreground_thread,
    )
    return False


__all__ = ["get_foreground_window", "get_window_handle", "restore_foreground_window"]
