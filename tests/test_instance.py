"""Tests for the single-instance mutex guard."""
from __future__ import annotations

import sys
import uuid

import pytest

from screenspeecher.instance import SingleInstanceLock


@pytest.mark.skipif(sys.platform != "win32", reason="Windows named mutex")
def test_single_instance_lock_blocks_second_and_releases_after_first():
    name = "Local\\ScreenSpeecher.Test." + uuid.uuid4().hex
    first = SingleInstanceLock(name)
    second = SingleInstanceLock(name)
    third = SingleInstanceLock(name)
    try:
        assert first.acquire() is True
        assert first.acquired is True
        assert second.acquire() is False
        assert second.acquired is False
        assert third.acquire() is False
        first.release()
        assert first.acquired is False
        assert third.acquire() is True
    finally:
        first.release()
        second.release()
        third.release()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows named mutex")
def test_release_and_acquire_are_idempotent():
    name = "Local\\ScreenSpeecher.Test." + uuid.uuid4().hex
    lock = SingleInstanceLock(name)
    try:
        assert lock.acquire() is True
        assert lock.acquire() is True
        lock.release()
        lock.release()
        assert lock.acquire() is True
    finally:
        lock.release()


def test_non_windows_placeholder_acquires():
    if sys.platform == "win32":
        pytest.skip("Windows uses a real mutex")
    lock = SingleInstanceLock("unused")
    assert lock.acquire() is True
    lock.release()
