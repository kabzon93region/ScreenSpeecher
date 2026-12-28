"""System tray icon backed by ``pystray``.

The tray callbacks run on pystray's own thread.  This module never touches
Tk: the application passes callbacks that enqueue events, and all window
operations happen on the UI thread.  ``pystray`` is imported lazily inside
:meth:`TrayController.start` so importing the package stays lightweight and
the application can still start (without a tray icon) if the dependency is
missing.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Callable, Optional

from screenspeecher.config import PROJECT_ROOT

logger = logging.getLogger(__name__)

ICON_PATH = PROJECT_ROOT / "assets" / "ScreenSpeecher.ico"
TRAY_TITLE = "ScreenSpeecher"
TRAY_TOOLTIP = "ScreenSpeecher — Ctrl+Alt+X: выделить и озвучить"

_MAX_TITLE_CHARS = 63
_MAX_MESSAGE_CHARS = 255


def _clean_notification_text(text: str, limit: int) -> str:
    """Flatten whitespace and trim a notification field to its Win32 limit."""
    clean = " ".join(str(text).split())
    if len(clean) <= limit:
        return clean
    return clean[: max(0, limit - 1)] + "…"


class TrayController:
    """Owns one pystray icon and its menu."""

    def __init__(
        self,
        icon_path: Path,
        *,
        on_toggle: Callable[[], None],
        on_quit: Callable[[], None],
        title: str = TRAY_TITLE,
        tooltip: str = TRAY_TOOLTIP,
    ) -> None:
        self.icon_path = Path(icon_path)
        self.title = title
        self.tooltip = tooltip
        self._on_toggle = on_toggle
        self._on_quit = on_quit
        self._icon: Any = None
        self._started = False

    @property
    def started(self) -> bool:
        return self._started

    def start(self) -> bool:
        """Start the tray icon in pystray's background thread.

        Returns False (and logs the reason) when the icon file cannot be
        loaded or the backend cannot start; the caller keeps running without
        a tray icon in that case.
        """
        if self._started:
            return True
        if not self.icon_path.is_file():
            logger.warning("Tray icon file not found: %s", self.icon_path)
            return False
        try:
            import pystray
            from PIL import Image

            with Image.open(self.icon_path) as source:
                image = source.convert("RGBA")
        except Exception as exc:  # noqa: BLE001 - optional desktop integration
            logger.warning("Cannot load tray icon %s: %s", self.icon_path, exc)
            return False
        try:
            menu = pystray.Menu(
                pystray.MenuItem(
                    "Открыть / свернуть окно", self._toggle_click, default=True,
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Выход", self._quit_click),
            )
            icon = pystray.Icon(self.title, image, self.tooltip, menu)
            icon.run_detached()
        except Exception as exc:  # noqa: BLE001 - optional desktop integration
            logger.warning("Cannot start tray icon: %s", exc)
            return False
        self._icon = icon
        self._started = True
        logger.info("Tray icon started: %s", self.icon_path)
        return True

    def stop(self) -> None:
        icon = self._icon
        self._icon = None
        was_started = self._started
        self._started = False
        if icon is None:
            return
        try:
            # pystray's Windows run_detached() spawns non-daemon threads and
            # stop() is a no-op until the icon's loop marks itself ready.
            # Wait briefly so closing immediately after start cannot leave
            # those threads running forever.
            deadline = time.monotonic() + 2.0
            while (
                not getattr(icon, "_running", True)
                and time.monotonic() < deadline
            ):
                time.sleep(0.01)
            icon.stop()
        except Exception as exc:  # noqa: BLE001 - cleanup must not raise
            logger.warning("Cannot stop tray icon: %s", exc)
        else:
            if was_started:
                logger.info("Tray icon stopped")

    def notify(self, message: str, title: Optional[str] = None) -> None:
        """Show a tray balloon/notification without opening a Tk window."""
        icon = self._icon
        if icon is None:
            raise RuntimeError("Tray icon is not running")
        body = _clean_notification_text(message, _MAX_MESSAGE_CHARS) or " "
        heading = _clean_notification_text(title or self.title, _MAX_TITLE_CHARS)
        icon.notify(body, heading)

    def _toggle_click(self, _icon: Any = None, _item: Any = None) -> None:
        try:
            self._on_toggle()
        except Exception:  # noqa: BLE001 - callback must not kill the tray loop
            logger.exception("Tray toggle callback failed")

    def _quit_click(self, _icon: Any = None, _item: Any = None) -> None:
        try:
            self._on_quit()
        except Exception:  # noqa: BLE001 - callback must not kill the tray loop
            logger.exception("Tray quit callback failed")


__all__ = ["ICON_PATH", "TRAY_TITLE", "TRAY_TOOLTIP", "TrayController"]
