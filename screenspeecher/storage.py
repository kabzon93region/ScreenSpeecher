"""Task storage under Worked/<task-id> and tmp/<task-id> with retention."""
from __future__ import annotations

import logging
import os
import re
import shutil
import stat
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple, Union

logger = logging.getLogger(__name__)

CROP_FILENAME = "crop.png"
RECOGNIZED_FILENAME = "recognized.txt"
CORRECTED_FILENAME = "corrected.txt"
PROCESSED_FILENAME = "processed.txt"
AUDIO_FILENAME = "audio.wav"
FULL_SCREENSHOT_FILENAME = "full_screenshot.png"
UPSCALED_FILENAME = "upscaled.png"

_SAFE_TASK_ID = re.compile(r"^[A-Za-z0-9._-]+$")


@dataclass
class CleanupResult:
    removed_entries: int
    removed_bytes: int
    remaining_entries: int
    remaining_bytes: int


@dataclass
class Task:
    """One capture task; files live in its own Worked and tmp directories."""

    id: str
    directory: Path
    temp_directory: Path
    keep_debug_images: bool = False

    @property
    def crop_path(self) -> Path:
        return self.directory / CROP_FILENAME

    @property
    def recognized_path(self) -> Path:
        return self.directory / RECOGNIZED_FILENAME

    @property
    def corrected_path(self) -> Path:
        return self.directory / CORRECTED_FILENAME

    @property
    def processed_path(self) -> Path:
        return self.directory / PROCESSED_FILENAME

    @property
    def audio_path(self) -> Path:
        return self.directory / AUDIO_FILENAME

    @property
    def full_screenshot_path(self) -> Path:
        return self.directory / FULL_SCREENSHOT_FILENAME

    @property
    def upscaled_path(self) -> Path:
        return self.directory / UPSCALED_FILENAME

    def save_crop(self, image: object) -> Path:
        """Save the original selected fragment (always kept)."""
        image.save(self.crop_path)  # type: ignore[attr-defined]
        return self.crop_path

    def save_recognized(self, text: str) -> Path:
        self.recognized_path.write_text(text, encoding="utf-8")
        return self.recognized_path

    def save_corrected(self, text: str) -> Path:
        self.corrected_path.write_text(text, encoding="utf-8")
        return self.corrected_path

    def save_processed(self, text: str) -> Path:
        self.processed_path.write_text(text, encoding="utf-8")
        return self.processed_path

    def save_full_screenshot(self, image: object) -> Optional[Path]:
        if not self.keep_debug_images:
            return None
        image.save(self.full_screenshot_path)  # type: ignore[attr-defined]
        return self.full_screenshot_path

    def save_upscaled(self, image: object) -> Optional[Path]:
        if not self.keep_debug_images:
            return None
        image.save(self.upscaled_path)  # type: ignore[attr-defined]
        return self.upscaled_path


def _norm(path: Union[str, Path]) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _active_paths(active: Iterable[Union[str, Path]]) -> List[str]:
    return [_norm(item) for item in active]


def _is_protected(entry: Path, active: List[str]) -> bool:
    entry_norm = _norm(entry)
    for active_norm in active:
        if entry_norm == active_norm:
            return True
        if entry_norm.startswith(active_norm + os.sep):
            return True
        if active_norm.startswith(entry_norm + os.sep):
            return True
    return False


def _entry_stats(entry: Path) -> Tuple[int, float]:
    """Return (total bytes, newest mtime) without following symlinks."""
    try:
        if entry.is_symlink() or not entry.is_dir():
            info = entry.lstat()
            return info.st_size, info.st_mtime
    except OSError:
        return 0, 0.0
    total = 0
    newest = entry.stat().st_mtime
    try:
        for root, dirs, files in os.walk(entry, followlinks=False):
            root_path = Path(root)
            for dirname in list(dirs):
                dir_path = root_path / dirname
                if dir_path.is_symlink():
                    dirs.remove(dirname)
                    try:
                        info = dir_path.lstat()
                        total += info.st_size
                        newest = max(newest, info.st_mtime)
                    except OSError:
                        pass
            for filename in files:
                try:
                    info = (root_path / filename).lstat()
                except OSError:
                    continue
                total += info.st_size
                newest = max(newest, info.st_mtime)
    except OSError as exc:
        logger.warning("Cannot inspect storage entry %s: %s", entry, exc)
    return total, newest


def _on_rm_error(func: Callable[[str], None], path: str, exc_info: object) -> None:
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        raise


def _delete_entry(entry: Path) -> None:
    if entry.is_symlink() or entry.is_file():
        entry.unlink()
    elif entry.is_dir():
        shutil.rmtree(entry, onerror=_on_rm_error)
    else:
        entry.unlink()


def cleanup_directory(
    root: Path,
    *,
    active: Iterable[Union[str, Path]] = (),
    now: Optional[float] = None,
    retention_days: Optional[float] = None,
    max_bytes: Optional[int] = None,
    remove_all: bool = False,
) -> CleanupResult:
    """Clean one storage root.

    * ``remove_all`` deletes every entry (used for tmp on startup).
    * ``retention_days`` deletes entries whose newest file is older than that.
    * ``max_bytes`` deletes oldest remaining entries until the total fits.

    Active entries (and anything containing an active path) are never deleted.
    Failures are logged and do not raise, so cleanup cannot block startup.
    """
    root = Path(root)
    if not root.exists():
        return CleanupResult(0, 0, 0, 0)
    now = time.time() if now is None else now
    active_norm = _active_paths(active)
    protected = {entry for entry in root.iterdir() if _is_protected(entry, active_norm)}
    stats: Dict[Path, Tuple[int, float]] = {}
    for entry in root.iterdir():
        stats[entry] = _entry_stats(entry)
    initial_bytes = sum(size for size, _mtime in stats.values())
    removed_entries = 0
    failed_entries: set[Path] = set()

    def remove(entry: Path) -> bool:
        nonlocal removed_entries
        try:
            _delete_entry(entry)
        except OSError as exc:
            failed_entries.add(entry)
            logger.warning("Cannot delete storage entry %s: %s", entry, exc)
            return False
        stats.pop(entry, None)
        removed_entries += 1
        return True

    candidates = [entry for entry in stats if entry not in protected]
    candidates.sort(key=lambda item: (stats[item][1], item.name))

    if remove_all:
        for entry in candidates:
            remove(entry)

    if retention_days is not None and retention_days > 0:
        cutoff = now - float(retention_days) * 86400.0
        for entry in list(candidates):
            if entry in failed_entries or entry not in stats:
                continue
            if stats[entry][1] < cutoff:
                remove(entry)

    if max_bytes is not None:
        while sum(size for size, _mtime in stats.values()) > max_bytes:
            removable = [
                entry for entry in stats
                if entry not in protected and entry not in failed_entries
            ]
            if not removable:
                break
            oldest = min(removable, key=lambda item: (stats[item][1], item.name))
            if not remove(oldest):
                continue

    remaining = list(root.iterdir())
    remaining_bytes = sum(_entry_stats(entry)[0] for entry in remaining)
    return CleanupResult(
        removed_entries=removed_entries,
        removed_bytes=max(0, initial_bytes - remaining_bytes),
        remaining_entries=len(remaining),
        remaining_bytes=remaining_bytes,
    )


class TaskStorage:
    """Creates per-task directories and enforces retention/size limits."""

    def __init__(
        self,
        worked_dir: Union[str, Path],
        temp_dir: Union[str, Path],
        *,
        retention_days: float = 7,
        max_storage_mb: float = 500,
        keep_debug_images: bool = False,
        now: Optional[Callable[[], float]] = None,
    ) -> None:
        self.worked_dir = Path(worked_dir)
        self.temp_dir = Path(temp_dir)
        self.retention_days = retention_days
        self.max_storage_mb = max_storage_mb
        self.keep_debug_images = keep_debug_images
        self._now = now or time.time
        self.worked_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def create_task(self, task_id: Optional[str] = None) -> Task:
        if task_id is None:
            task_id = self._new_task_id()
        else:
            if not _SAFE_TASK_ID.match(task_id) or task_id in {".", ".."}:
                raise ValueError("Invalid task id: %r" % (task_id,))
        directory = self.worked_dir / task_id
        temp_directory = self.temp_dir / task_id
        directory.mkdir(parents=True, exist_ok=False)
        try:
            temp_directory.mkdir(parents=True, exist_ok=False)
        except OSError:
            try:
                directory.rmdir()
            except OSError as exc:
                logger.warning("Cannot remove task dir after temp failure: %s", exc)
            raise
        return Task(
            id=task_id,
            directory=directory,
            temp_directory=temp_directory,
            keep_debug_images=self.keep_debug_images,
        )

    def _new_task_id(self) -> str:
        while True:
            stamp = datetime.fromtimestamp(self._now()).strftime("%Y-%m-%d-%H-%M-%S")
            candidate = "%s-%s" % (stamp, uuid.uuid4().hex[:8])
            if not (self.worked_dir / candidate).exists() and not (
                self.temp_dir / candidate
            ).exists():
                return candidate

    def cleanup(self, active: Iterable[Union[str, Path]] = ()) -> CleanupResult:
        result = cleanup_directory(
            self.worked_dir,
            active=active,
            now=self._now(),
            retention_days=self.retention_days,
            max_bytes=int(self.max_storage_mb * 1024 * 1024),
        )
        logger.info(
            "Storage cleanup: removed %d entries, %.1f MB; remaining %.1f MB in %d entries",
            result.removed_entries,
            result.removed_bytes / (1024.0 * 1024.0),
            result.remaining_bytes / (1024.0 * 1024.0),
            result.remaining_entries,
        )
        return result

    def cleanup_temp(self, active: Iterable[Union[str, Path]] = ()) -> CleanupResult:
        result = cleanup_directory(
            self.temp_dir, active=active, now=self._now(), remove_all=True,
        )
        if result.remaining_entries == 0:
            logger.info("Temp cleanup: removed %d entries", result.removed_entries)
        else:
            logger.info(
                "Temp cleanup: removed %d entries, %d active entries kept",
                result.removed_entries, result.remaining_entries,
            )
        return result


__all__ = [
    "AUDIO_FILENAME", "CORRECTED_FILENAME", "CROP_FILENAME", "CleanupResult",
    "FULL_SCREENSHOT_FILENAME", "PROCESSED_FILENAME", "RECOGNIZED_FILENAME",
    "Task", "TaskStorage", "UPSCALED_FILENAME", "cleanup_directory",
]
