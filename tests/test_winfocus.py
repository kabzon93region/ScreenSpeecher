"""Windows focus helpers: safe no-op branches and basic handle checks."""
from __future__ import annotations

import sys
import tkinter as tk

import pytest

from screenspeecher import winfocus


def test_restore_foreground_ignores_empty_handle():
    assert winfocus.restore_foreground_window(0) is False


def test_non_windows_helpers_are_noops(monkeypatch):
    monkeypatch.setattr(winfocus.sys, "platform", "linux")
    assert winfocus.get_foreground_window() == 0
    assert winfocus.get_window_handle(object()) == 0
    assert winfocus.restore_foreground_window(123) is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only handle test")
def test_get_window_handle_returns_positive_handle_for_tk_root():
    try:
        root = tk.Tk()
    except tk.TclError as exc:  # pragma: no cover - depends on the desktop session
        pytest.skip("Tk is unavailable: %s" % exc)
    root.withdraw()
    try:
        assert winfocus.get_window_handle(root) > 0
        assert isinstance(winfocus.get_foreground_window(), int)
    finally:
        root.destroy()
