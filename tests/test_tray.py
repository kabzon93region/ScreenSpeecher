"""Tray controller tests with a fake pystray backend (no real tray thread)."""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest
from PIL import Image

from screenspeecher.tray import (
    ICON_PATH,
    TRAY_TITLE,
    TrayController,
    _clean_notification_text,
)


class FakeMenuItem:
    def __init__(self, text, action, default=False):
        self.text = text
        self.action = action
        self.default = default


class FakeMenu:
    SEPARATOR = object()

    def __init__(self, *items):
        self.items = items


class FakeIcon:
    instances = []

    def __init__(self, name, image, title, menu):
        self.name = name
        self.image = image
        self.title = title
        self.menu = menu
        self.detached = False
        self.stopped = False
        self.notifications = []
        FakeIcon.instances.append(self)

    def run_detached(self):
        self.detached = True

    def stop(self):
        self.stopped = True

    def notify(self, message, title=None):
        self.notifications.append((title, message))


def _install_fake_pystray(monkeypatch):
    fake = types.SimpleNamespace(
        Menu=FakeMenu, MenuItem=FakeMenuItem, Icon=FakeIcon,
    )
    monkeypatch.setitem(sys.modules, "pystray", fake)
    FakeIcon.instances.clear()


def _png(path: Path) -> Path:
    Image.new("RGBA", (64, 64), (10, 20, 30, 255)).save(path)
    return path


def test_tray_controller_wires_menu_callbacks_and_notifications(tmp_path, monkeypatch):
    _install_fake_pystray(monkeypatch)
    toggles = []
    quits = []
    controller = TrayController(
        _png(tmp_path / "icon.png"),
        on_toggle=lambda: toggles.append(True),
        on_quit=lambda: quits.append(True),
    )
    assert controller.start() is True
    assert controller.started
    icon = FakeIcon.instances[0]
    assert icon.name == TRAY_TITLE
    assert icon.image.size == (64, 64)
    assert icon.detached
    items = [item for item in icon.menu.items if isinstance(item, FakeMenuItem)]
    assert [item.text for item in items] == ["Открыть / свернуть окно", "Выход"]
    toggle_item, quit_item = items
    assert toggle_item.default is True
    toggle_item.action(icon, toggle_item)
    quit_item.action(icon, quit_item)
    assert toggles == [True]
    assert quits == [True]

    controller.notify("Ошибка\n" + "очень длинный текст " * 40, "Заголовок " * 20)
    title, body = icon.notifications[-1]
    assert len(title) <= 63
    assert len(body) <= 255
    assert "\n" not in body
    assert "\n" not in title

    controller.stop()
    assert icon.stopped
    assert not controller.started
    controller.stop()  # idempotent


def test_tray_controller_handles_missing_icon_file(tmp_path, monkeypatch):
    _install_fake_pystray(monkeypatch)
    controller = TrayController(
        tmp_path / "missing.ico",
        on_toggle=lambda: None,
        on_quit=lambda: None,
    )
    assert controller.start() is False
    assert not controller.started
    assert FakeIcon.instances == []


def test_tray_controller_notify_requires_running_icon(tmp_path):
    controller = TrayController(
        tmp_path / "icon.ico",
        on_toggle=lambda: None,
        on_quit=lambda: None,
    )
    with pytest.raises(RuntimeError):
        controller.notify("Текст")


def test_notification_text_cleanup():
    assert _clean_notification_text("  один\n два  ", 255) == "один два"
    assert _clean_notification_text("абвгд", 4) == "абв…"


def test_icon_assets_exist():
    assert ICON_PATH.is_file()
    assert ICON_PATH.with_suffix(".png").is_file()
