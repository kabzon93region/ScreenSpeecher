"""Tests for logging setup, stdlib bridge and exception handlers."""
from __future__ import annotations

import logging
import sys
import threading
import types

from loguru import logger

from screenspeecher.logging_setup import (
    install_exception_hooks,
    reset_logging,
    setup_logging,
    tk_exception_handler,
)


def _read_logs(path):
    return path.read_text(encoding="utf-8")


def test_setup_logging_creates_file_and_filters_by_level(tmp_path):
    path = setup_logging(tmp_path, level="INFO", console=False)
    try:
        logger.debug("debug-message-must-not-appear")
        logger.info("info-message-must-appear")
        logger.complete()
    finally:
        reset_logging()
    text = _read_logs(path)
    assert "info-message-must-appear" in text
    assert "debug-message-must-not-appear" not in text
    assert "INFO" in text


def test_setup_logging_writes_message_fields(tmp_path):
    path = setup_logging(tmp_path, level="INFO", console=False)
    try:
        logger.warning("a warning with {}", "format")
        logger.complete()
    finally:
        reset_logging()
    text = _read_logs(path)
    assert "WARNING" in text
    assert "a warning with format" in text


def test_setup_logging_skips_console_when_stderr_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)
    path = setup_logging(tmp_path, level="INFO", console=True)
    try:
        logger.info("no-console-message")
        logger.complete()
    finally:
        reset_logging()
    assert "no-console-message" in _read_logs(path)


def test_setup_logging_rotates_and_keeps_retention(tmp_path):
    path = setup_logging(tmp_path, level="INFO", console=False,
                         rotation="250 B", retention=3)
    try:
        for index in range(25):
            logger.info("rotation-message-{:03d}-{}", index, "x" * 60)
        logger.complete()
    finally:
        reset_logging()
    files = list(tmp_path.glob("ScreenSpeecher*.log"))
    assert path.exists()
    assert len(files) >= 2
    assert len(files) <= 4


def test_stdlib_bridge_captures_app_and_third_party_warnings(tmp_path):
    path = setup_logging(tmp_path, level="INFO", console=False)
    try:
        logging.getLogger("screenspeecher.unit-test").info("bridge-info-message")
        logging.getLogger("thirdparty.unit-test").warning("bridge-warning-message")
        logging.getLogger("thirdparty.unit-test").info("thirdparty-info-filtered")
        logger.complete()
    finally:
        reset_logging()
    text = _read_logs(path)
    assert "screenspeecher.unit-test: bridge-info-message" in text
    assert "thirdparty.unit-test: bridge-warning-message" in text
    assert "thirdparty-info-filtered" not in text


def test_stdlib_bridge_logs_exception_traceback(tmp_path):
    path = setup_logging(tmp_path, level="INFO", console=False)
    try:
        try:
            raise RuntimeError("bridge-boom")
        except RuntimeError:
            logging.getLogger("screenspeecher.unit-test").exception("bridge failure")
        logger.complete()
    finally:
        reset_logging()
    text = _read_logs(path)
    assert "bridge failure" in text
    assert "RuntimeError: bridge-boom" in text


def test_tk_exception_handler_logs_traceback(tmp_path):
    path = setup_logging(tmp_path, level="INFO", console=False)
    try:
        try:
            raise ValueError("tk-boom")
        except ValueError as exc:
            tk_exception_handler(type(exc), exc, exc.__traceback__)
        logger.complete()
    finally:
        reset_logging()
    text = _read_logs(path)
    assert "Uncaught exception in Tk callback" in text
    assert "ValueError: tk-boom" in text


def test_sys_and_thread_exception_hooks_log_and_can_be_restored(tmp_path):
    path = setup_logging(tmp_path, level="INFO", console=False)
    previous_sys, previous_thread = install_exception_hooks()
    try:
        try:
            raise KeyError("sys-boom")
        except KeyError as exc:
            sys.excepthook(type(exc), exc, exc.__traceback__)

        try:
            raise IndexError("thread-boom")
        except IndexError as exc:
            args = types.SimpleNamespace(
                exc_type=type(exc), exc_value=exc, exc_traceback=exc.__traceback__,
                thread=threading.current_thread(),
            )
            threading.excepthook(args)
        logger.complete()
    finally:
        sys.excepthook = previous_sys
        threading.excepthook = previous_thread
        reset_logging()
    text = _read_logs(path)
    assert "Uncaught exception" in text
    assert "KeyError: 'sys-boom'" in text
    assert "thread-boom" in text


def test_reset_logging_restores_previous_logger_state(tmp_path):
    root = logging.getLogger()
    app_logger = logging.getLogger("screenspeecher")
    previous_root = root.level
    previous_app = app_logger.level
    previous_propagate = app_logger.propagate
    setup_logging(tmp_path, level="INFO", console=False)
    try:
        reset_logging()
    finally:
        # setup/reset must leave standard logging untouched for other subsystems.
        pass
    assert root.level == previous_root
    assert app_logger.level == previous_app
    assert app_logger.propagate == previous_propagate
