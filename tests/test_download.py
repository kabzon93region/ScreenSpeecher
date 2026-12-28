from __future__ import annotations

import hashlib
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

import pytest

from screenspeecher.download import DownloadError, download_file

PAYLOAD = (b"ScreenSpeecher test payload " * 3000) + b"END"
WRONG_PAYLOAD = b"wrong" * 5000


class _LocalServer:
    """Small threaded HTTP server for download tests."""

    def __init__(self, handler: Callable[[BaseHTTPRequestHandler, "_LocalServer"], None]):
        self._handler = handler
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - stdlib API
                owner.handle(self)

            def log_message(self, fmt: str, *args: object) -> None:
                return

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.counts: dict[str, int] = {}
        self.lock = threading.Lock()

    def count(self, path: str) -> int:
        with self.lock:
            value = self.counts.get(path, 0) + 1
            self.counts[path] = value
        return value

    def handle(self, handler: BaseHTTPRequestHandler) -> None:
        self._handler(handler, self)

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def __enter__(self) -> "_LocalServer":
        self.thread.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)


def send_bytes(handler: BaseHTTPRequestHandler, data: bytes, status: int = 200,
               content_length: int | None = None) -> None:
    length = len(data) if content_length is None else content_length
    handler.send_response(status)
    handler.send_header("Content-Type", "application/octet-stream")
    handler.send_header("Content-Length", str(length))
    handler.end_headers()
    try:
        handler.wfile.write(data)
        handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, OSError):
        return


def test_success_replaces_atomically_and_reports_progress(tmp_path: Path) -> None:
    destination = tmp_path / "nested" / "model.bin"
    destination.parent.mkdir()
    destination.write_bytes(b"old data")
    progress: list[tuple[int, int | None]] = []

    with _LocalServer(lambda handler, server: send_bytes(handler, PAYLOAD)) as server:
        download_file(server.url("/file"), destination, timeout=2, retries=1,
                      progress=lambda done, total: progress.append((done, total)),
                      retry_delay=0)

    assert destination.read_bytes() == PAYLOAD
    assert not (tmp_path / "nested" / "model.bin.part").exists()
    assert list(tmp_path.rglob("*.part")) == []
    assert progress[0] == (0, len(PAYLOAD))
    assert progress[-1] == (len(PAYLOAD), len(PAYLOAD))


def test_truncated_response_is_retried(tmp_path: Path) -> None:
    def handler(h, server) -> None:
        attempt = server.count("/flaky")
        if attempt == 1:
            h.send_response(200)
            h.send_header("Content-Length", str(len(PAYLOAD)))
            h.end_headers()
            try:
                h.wfile.write(PAYLOAD[:1000])
                h.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            h.close_connection = True
        else:
            send_bytes(h, PAYLOAD)

    destination = tmp_path / "flaky.bin"
    with _LocalServer(handler) as server:
        download_file(server.url("/flaky"), destination, timeout=2, retries=2,
                      retry_delay=0)
    assert destination.read_bytes() == PAYLOAD
    assert server.counts.get("/flaky") == 2
    assert not destination.with_name(destination.name + ".part").exists()


def test_404_is_permanent_and_preserves_existing_destination(tmp_path: Path) -> None:
    def handler(h, server) -> None:
        server.count("/missing")
        send_bytes(h, b"", status=404)

    destination = tmp_path / "model.bin"
    destination.write_bytes(b"old valid file")
    with _LocalServer(handler) as server:
        with pytest.raises(DownloadError) as info:
            download_file(server.url("/missing"), destination, timeout=2, retries=3,
                          retry_delay=0)
    assert info.value.attempts == 1
    assert "404" in info.value.reason
    assert server.counts.get("/missing") == 1
    assert destination.read_bytes() == b"old valid file"
    assert list(tmp_path.glob("*.part")) == []


def test_transient_http_errors_exhaust_retries(tmp_path: Path) -> None:
    def handler(h, server) -> None:
        server.count("/unavailable")
        send_bytes(h, b"", status=503)

    destination = tmp_path / "model.bin"
    with _LocalServer(handler) as server:
        with pytest.raises(DownloadError) as info:
            download_file(server.url("/unavailable"), destination, timeout=2, retries=3,
                          retry_delay=0)
    assert info.value.attempts == 3
    assert "503" in info.value.reason
    assert server.counts.get("/unavailable") == 3
    assert not destination.exists()
    assert list(tmp_path.glob("*.part")) == []


def test_timeout_is_reported_and_no_partial_file_remains(tmp_path: Path) -> None:
    def handler(h, server) -> None:
        time.sleep(0.6)
        try:
            send_bytes(h, PAYLOAD)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    destination = tmp_path / "slow.bin"
    with _LocalServer(handler) as server:
        with pytest.raises(DownloadError) as info:
            download_file(server.url("/slow"), destination, timeout=0.2, retries=1,
                          retry_delay=0)
    assert info.value.attempts == 1
    assert "timed out" in info.value.reason.lower() or "timeout" in info.value.reason.lower()
    assert not destination.exists()
    assert list(tmp_path.glob("*.part")) == []


def test_sha256_success_and_mismatch(tmp_path: Path) -> None:
    digest = hashlib.sha256(PAYLOAD).hexdigest()
    with _LocalServer(lambda handler, server: send_bytes(handler, PAYLOAD)) as server:
        ok = tmp_path / "ok.bin"
        download_file(server.url("/ok"), ok, timeout=2, retries=1,
                      expected_sha256=digest, retry_delay=0)
        assert ok.read_bytes() == PAYLOAD
        bad = tmp_path / "bad.bin"
        with pytest.raises(DownloadError) as info:
            download_file(server.url("/ok"), bad, timeout=2, retries=2,
                          expected_sha256="0" * 64, retry_delay=0)
        assert info.value.attempts == 2
        assert "sha256" in info.value.reason.lower()
        assert not bad.exists()
        assert list(tmp_path.glob("*.part")) == []


def test_invalid_arguments_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        download_file("http://127.0.0.1:1/x", tmp_path / "x", timeout=0)
    with pytest.raises(ValueError):
        download_file("http://127.0.0.1:1/x", tmp_path / "x", retries=0)
    with pytest.raises(ValueError):
        download_file("http://127.0.0.1:1/x", tmp_path / "x", retry_delay=-1)
