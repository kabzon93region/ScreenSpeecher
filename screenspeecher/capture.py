"""Screen capture helpers: selection normalisation, DPI awareness and capture.

Only the primary monitor is supported.  All functions here are safe to call
from the Tk main thread; normalization itself is pure and unit-testable.
"""
from __future__ import annotations

import ctypes
import logging
import sys
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

MIN_SELECTION_SIZE = 3


def normalize_selection(
    x1: float, y1: float, x2: float, y2: float,
    screen_width: int, screen_height: int,
    *, min_size: int = MIN_SELECTION_SIZE,
) -> Optional[Tuple[int, int, int, int]]:
    """Return ``(left, top, width, height)`` clamped to the primary screen.

    Reverse dragging (right-to-left / bottom-to-top) is normalised.  A result
    smaller than *min_size* on either axis, or a selection entirely outside
    the screen, returns ``None``.
    """
    if screen_width <= 0 or screen_height <= 0:
        return None
    left = int(round(min(x1, x2)))
    right = int(round(max(x1, x2)))
    top = int(round(min(y1, y2)))
    bottom = int(round(max(y1, y2)))

    left = max(0, min(left, int(screen_width)))
    right = max(0, min(right, int(screen_width)))
    top = max(0, min(top, int(screen_height)))
    bottom = max(0, min(bottom, int(screen_height)))

    width = right - left
    height = bottom - top
    if width < min_size or height < min_size:
        return None
    return left, top, width, height


def enable_dpi_awareness() -> bool:
    """Enable per-monitor DPI awareness before a Tk root is created.

    Returns True if an awareness API was successfully applied.  Failures are
    logged and are not fatal: the application still works with the default
    (possibly blurry/scaled) coordinates.
    """
    if sys.platform != "win32":
        return True
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE = 2 (Windows 8.1+).  On Windows 10/11
        # this is preferable to the older system-DPI-aware API.
        result = ctypes.windll.shcore.SetProcessDpiAwareness(2)
        if result == 0:
            return True
        logger.warning("SetProcessDpiAwareness failed with HRESULT 0x%08X", result & 0xFFFFFFFF)
    except (AttributeError, OSError) as exc:
        logger.warning("per-monitor DPI awareness unavailable: %s", exc)
    try:
        if ctypes.windll.user32.SetProcessDPIAware():
            return True
        logger.warning("SetProcessDPIAware returned false")
    except (AttributeError, OSError) as exc:
        logger.warning("cannot enable DPI awareness: %s", exc)
    return False


def get_screen_size() -> Tuple[int, int]:
    """Return the primary monitor size in physical pixels."""
    if sys.platform == "win32":
        user32 = ctypes.windll.user32
        return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
    from PIL import ImageGrab

    size = ImageGrab.grab().size
    return int(size[0]), int(size[1])


def take_screenshot(region: Optional[Tuple[int, int, int, int]] = None):
    """Capture the primary screen or a normalized ``(left, top, width, height)`` region."""
    from PIL import ImageGrab

    if region is None:
        return ImageGrab.grab(all_screens=False)
    left, top, width, height = region
    return ImageGrab.grab(
        bbox=(left, top, left + width, top + height),
        all_screens=False,
    )
