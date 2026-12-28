"""Tests for task directories, retention and size cleanup."""
from __future__ import annotations

import os
import time

from PIL import Image

from screenspeecher.storage import (
    AUDIO_FILENAME,
    CORRECTED_FILENAME,
    CROP_FILENAME,
    FULL_SCREENSHOT_FILENAME,
    PROCESSED_FILENAME,
    RECOGNIZED_FILENAME,
    UPSCALED_FILENAME,
    TaskStorage,
)


def _set_mtime(path, timestamp):
    os.utime(path, (timestamp, timestamp))
    if path.is_dir():
        for child in path.rglob("*"):
            os.utime(child, (timestamp, timestamp))
        os.utime(path, (timestamp, timestamp))


def _image():
    return Image.new("RGB", (24, 16), "white")


def test_create_task_creates_unique_directories(tmp_path):
    storage = TaskStorage(
        tmp_path / "Worked", tmp_path / "tmp", now=lambda: 1_700_000_000.0,
    )
    first = storage.create_task()
    second = storage.create_task()
    assert first.id != second.id
    assert first.directory == tmp_path / "Worked" / first.id
    assert first.temp_directory == tmp_path / "tmp" / first.id
    assert first.directory.is_dir()
    assert second.directory.is_dir()
    assert first.temp_directory.is_dir()
    assert first.directory.parent == tmp_path / "Worked"
    assert first.temp_directory.parent == tmp_path / "tmp"


def test_create_task_rejects_unsafe_explicit_id(tmp_path):
    storage = TaskStorage(tmp_path / "Worked", tmp_path / "tmp")
    for bad in ("../escape", "a/b", "", "..", "."):
        try:
            storage.create_task(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("unsafe id accepted: %r" % (bad,))
    safe = storage.create_task("task-1.ok")
    assert safe.id == "task-1.ok"


def test_task_paths_and_utf8_text_and_always_saved_crop(tmp_path):
    storage = TaskStorage(tmp_path / "Worked", tmp_path / "tmp",
                          keep_debug_images=False)
    task = storage.create_task()
    assert task.crop_path.name == CROP_FILENAME
    assert task.recognized_path.name == RECOGNIZED_FILENAME
    assert task.corrected_path.name == CORRECTED_FILENAME
    assert task.processed_path.name == PROCESSED_FILENAME
    assert task.audio_path.name == AUDIO_FILENAME
    assert task.full_screenshot_path.name == FULL_SCREENSHOT_FILENAME
    assert task.upscaled_path.name == UPSCALED_FILENAME

    assert task.save_crop(_image()) == task.crop_path
    assert task.crop_path.is_file()
    task.save_recognized("исходный текст")
    task.save_corrected("исправленный текст")
    task.save_processed("обработанный текст")
    assert task.recognized_path.read_text(encoding="utf-8") == "исходный текст"
    assert task.corrected_path.read_text(encoding="utf-8") == "исправленный текст"
    assert task.processed_path.read_text(encoding="utf-8") == "обработанный текст"

    assert task.save_full_screenshot(_image()) is None
    assert task.save_upscaled(_image()) is None
    assert not task.full_screenshot_path.exists()
    assert not task.upscaled_path.exists()


def test_debug_images_are_saved_only_when_enabled(tmp_path):
    storage = TaskStorage(tmp_path / "Worked", tmp_path / "tmp",
                          keep_debug_images=True)
    task = storage.create_task()
    assert task.save_full_screenshot(_image()) == task.full_screenshot_path
    assert task.save_upscaled(_image()) == task.upscaled_path
    assert task.full_screenshot_path.is_file()
    assert task.upscaled_path.is_file()


def test_cleanup_removes_expired_keeps_fresh_and_active(tmp_path):
    storage = TaskStorage(tmp_path / "Worked", tmp_path / "tmp", retention_days=7)
    now = time.time()
    old_task = storage.create_task()
    fresh_task = storage.create_task()
    active_task = storage.create_task()
    for task in (old_task, fresh_task, active_task):
        task.save_recognized("x" * 100)

    _set_mtime(old_task.directory, now - 8 * 86400)
    _set_mtime(fresh_task.directory, now - 1 * 86400)
    _set_mtime(active_task.directory, now - 30 * 86400)

    result = storage.cleanup(active=[active_task.directory])
    assert not old_task.directory.exists()
    assert fresh_task.directory.exists()
    assert active_task.directory.exists()
    assert result.removed_entries == 1
    assert result.removed_bytes >= 100


def test_cleanup_size_limit_removes_oldest_first(tmp_path):
    storage = TaskStorage(tmp_path / "Worked", tmp_path / "tmp",
                          retention_days=3650, max_storage_mb=0.005)
    now = time.time()
    oldest = storage.create_task()
    middle = storage.create_task()
    newest = storage.create_task()
    for offset, task in enumerate((oldest, middle, newest)):
        task.save_recognized("x" * 2000)
        _set_mtime(task.directory, now - (30 - offset) * 60)
    result = storage.cleanup()
    assert not oldest.directory.exists()
    assert middle.directory.exists()
    assert newest.directory.exists()
    assert result.remaining_bytes <= int(0.005 * 1024 * 1024)


def test_cleanup_never_deletes_active_entry_even_over_limit(tmp_path):
    storage = TaskStorage(tmp_path / "Worked", tmp_path / "tmp",
                          retention_days=3650, max_storage_mb=0.001)
    active = storage.create_task()
    other = storage.create_task()
    for task in (active, other):
        task.save_recognized("x" * 2000)
    # Active task is the newest and must survive even though it is over limit.
    result = storage.cleanup(active=[active.directory])
    assert active.directory.exists()
    assert not other.directory.exists()
    assert result.remaining_bytes > int(0.001 * 1024 * 1024)


def test_cleanup_handles_legacy_flat_files_and_active_file(tmp_path):
    storage = TaskStorage(tmp_path / "Worked", tmp_path / "tmp",
                          retention_days=7)
    now = time.time()
    old_flat = storage.worked_dir / "2020-01-01-00-00-00-crop.png"
    fresh_flat = storage.worked_dir / "2020-01-01-00-00-01-audio.wav"
    active_flat = storage.worked_dir / "2020-01-01-00-00-02-processed.txt"
    for path in (old_flat, fresh_flat, active_flat):
        path.write_text("legacy", encoding="utf-8")
    _set_mtime(old_flat, now - 8 * 86400)
    _set_mtime(fresh_flat, now - 60)
    _set_mtime(active_flat, now - 30 * 86400)

    storage.cleanup(active=[active_flat])
    assert not old_flat.exists()
    assert fresh_flat.exists()
    assert active_flat.exists()


def test_temp_cleanup_removes_stale_and_keeps_active(tmp_path):
    storage = TaskStorage(tmp_path / "Worked", tmp_path / "tmp")
    stale = storage.create_task()
    active = storage.create_task()
    (stale.temp_directory / "tts_000.wav").write_bytes(b"stale")
    (active.temp_directory / "tts_000.wav").write_bytes(b"active")

    storage.cleanup_temp(active=[active.temp_directory])
    assert stale.directory.exists()
    assert active.directory.exists()
    assert not stale.temp_directory.exists()
    assert active.temp_directory.exists()

    storage.cleanup_temp()
    assert not active.temp_directory.exists()
    assert active.directory.exists()


def test_cleanup_missing_root_is_noop(tmp_path):
    storage = TaskStorage(tmp_path / "Worked", tmp_path / "tmp")
    removed = storage.worked_dir
    removed.rmdir()
    result = storage.cleanup()
    assert result.removed_entries == 0
    assert result.remaining_bytes == 0


def test_storage_stays_within_limit_after_100_captures(tmp_path):
    limit_mb = 0.05
    storage = TaskStorage(
        tmp_path / "Worked", tmp_path / "tmp", retention_days=3650,
        max_storage_mb=limit_mb,
    )
    now = time.time()
    for index in range(100):
        task = storage.create_task()
        task.save_recognized("x" * 1000)
        _set_mtime(task.directory, now - (100 - index) * 10)
        storage.cleanup()
    result = storage.cleanup()
    limit_bytes = int(limit_mb * 1024 * 1024)
    assert result.remaining_bytes <= limit_bytes
    assert result.remaining_entries < 100
