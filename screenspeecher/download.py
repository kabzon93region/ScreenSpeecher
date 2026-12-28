"""Robust file downloads with retries, checksums and atomic replacement."""
from __future__ import annotations

import hashlib
import http.client
import logging
import os
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Optional, Union

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, Optional[int]], None]

PERMANENT_HTTP_CODES = frozenset({400, 401, 403, 404, 405, 406, 410, 414, 415})
RETRYABLE_HTTP_CODES = frozenset({408, 425, 429, 500, 502, 503, 504})
CHUNK_SIZE = 64 * 1024


class DownloadError(RuntimeError):
    """Download failure with URL, attempt count and concrete reason."""

    def __init__(self, url: str, attempts: int, reason: str) -> None:
        self.url = url
        self.attempts = attempts
        self.reason = reason
        super().__init__(
            f"Не удалось скачать {url}: {reason} (попыток: {attempts})"
        )


class _RetryableDownloadError(Exception):
    pass


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download_once(
    url: str,
    part_path: Path,
    timeout: float,
    progress: Optional[ProgressCallback],
    expected_sha256: Optional[str],
) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "ScreenSpeecher/0.2"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        status = getattr(response, "status", None) or response.getcode()
        if status != 200:
            raise _RetryableDownloadError(f"unexpected HTTP status {status}")
        length_header = response.headers.get("Content-Length")
        total: Optional[int] = None
        if length_header:
            try:
                total = int(length_header)
            except ValueError:
                total = None
        downloaded = 0
        if progress is not None:
            progress(0, total)
        with part_path.open("wb") as output:
            while True:
                try:
                    chunk = response.read(CHUNK_SIZE)
                except (OSError, socket.timeout, http.client.HTTPException) as exc:
                    raise _RetryableDownloadError(
                        f"connection interrupted after {downloaded} bytes: {exc}"
                    ) from exc
                if not chunk:
                    break
                output.write(chunk)
                downloaded += len(chunk)
                if progress is not None:
                    progress(downloaded, total)
            output.flush()
            os.fsync(output.fileno())
        if total is not None and downloaded != total:
            raise _RetryableDownloadError(
                f"incomplete download: received {downloaded} of {total} bytes"
            )
    if expected_sha256 is not None:
        actual = _sha256_file(part_path)
        if actual.lower() != expected_sha256.lower():
            raise _RetryableDownloadError(
                f"sha256 mismatch: expected {expected_sha256}, got {actual}"
            )


def download_file(
    url: str,
    dest: Union[str, Path],
    timeout: float = 60,
    retries: int = 3,
    expected_sha256: Optional[str] = None,
    progress: Optional[ProgressCallback] = None,
    *,
    retry_delay: float = 1.0,
) -> None:
    """Download *url* into *dest* via ``<dest>.part`` and an atomic replace.

    ``progress(downloaded_bytes, total_bytes_or_None)`` is called while data
    arrives.  Each retry starts from scratch; the destination is replaced only
    after a complete transfer (and matching Content-Length/SHA-256 when
    available).  Partial files are removed on failure and never used as the
    destination.  Errors include the URL, attempt number and concrete reason.
    """
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    if retries < 1:
        raise ValueError("retries must be at least 1")
    if retry_delay < 0:
        raise ValueError("retry_delay must not be negative")

    destination = Path(dest)
    destination.parent.mkdir(parents=True, exist_ok=True)
    part_path = destination.with_name(destination.name + ".part")
    last_reason = "unknown error"
    for attempt in range(1, retries + 1):
        try:
            if part_path.exists():
                part_path.unlink()
            _download_once(url, part_path, timeout, progress, expected_sha256)
        except urllib.error.HTTPError as exc:
            code = int(exc.code)
            last_reason = f"HTTP {code} {exc.reason}"
            try:
                exc.close()
            except Exception:  # noqa: BLE001 - closing an error response is best effort
                pass
            if part_path.exists():
                part_path.unlink()
            if code in PERMANENT_HTTP_CODES:
                raise DownloadError(url, attempt, last_reason) from exc
            if attempt >= retries:
                raise DownloadError(url, attempt, last_reason) from exc
            logger.warning("download attempt %d/%d failed for %s: %s",
                           attempt, retries, url, last_reason)
        except (_RetryableDownloadError, urllib.error.URLError, TimeoutError,
                socket.timeout, OSError, http.client.HTTPException) as exc:
            if isinstance(exc, urllib.error.URLError):
                reason = getattr(exc, "reason", exc)
                if isinstance(reason, _RetryableDownloadError):
                    last_reason = str(reason)
                else:
                    last_reason = str(reason)
            else:
                last_reason = str(exc)
            if part_path.exists():
                part_path.unlink()
            if attempt >= retries:
                raise DownloadError(url, attempt, last_reason) from exc
            logger.warning("download attempt %d/%d failed for %s: %s",
                           attempt, retries, url, last_reason)
        else:
            os.replace(part_path, destination)
            try:
                size = destination.stat().st_size
            except OSError:
                size = 0
            logger.info("downloaded %s (%d bytes) to %s", url, size, destination)
            return
        if retry_delay:
            time.sleep(retry_delay)
    # The loop above always raises or returns; this is a defensive guard.
    raise DownloadError(url, retries, last_reason)  # pragma: no cover


__all__ = ["DownloadError", "download_file", "ProgressCallback"]
