"""Single background worker and UI-thread event delivery.

Jobs run one at a time on a dedicated worker thread.  They never call Tk:
progress, success, error and cancellation callbacks are queued as events and
are executed only when :meth:`JobRunner.process_events` is called from the UI
thread (for example by ``root.after``).
"""
from __future__ import annotations

import itertools
import queue
import threading
from dataclasses import dataclass
from typing import Any, Callable, List, Optional


class JobCancelled(Exception):
    """Raised by a job that cooperatively stops after cancellation."""


@dataclass(frozen=True)
class JobProgress:
    job_id: int
    name: str
    stage: str
    message: str = ""
    fraction: Optional[float] = None


JobFunction = Callable[["JobContext"], Any]
ProgressCallback = Callable[[JobProgress], None]
SuccessCallback = Callable[[Any], None]
ErrorCallback = Callable[[BaseException], None]
CancelCallback = Callable[[], None]


class JobContext:
    """Handle passed to a running job and returned by :meth:`JobRunner.submit`."""

    def __init__(
        self,
        job_id: int,
        name: str,
        runner: "JobRunner",
        *,
        on_progress: Optional[ProgressCallback] = None,
        on_success: Optional[SuccessCallback] = None,
        on_error: Optional[ErrorCallback] = None,
        on_cancel: Optional[CancelCallback] = None,
    ) -> None:
        self.job_id = job_id
        self.name = name
        self._runner = runner
        self._cancel_event = threading.Event()
        self.on_progress = on_progress
        self.on_success = on_success
        self.on_error = on_error
        self.on_cancel = on_cancel
        # These flags are touched by process_events() on the UI thread.
        self._callback_finished = False
        self._cancel_notified = False

    @property
    def is_cancelled_flag(self) -> bool:
        return self._cancel_event.is_set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def cancel(self) -> None:
        self._cancel_event.set()

    def raise_if_cancelled(self) -> None:
        if self.is_cancelled():
            raise JobCancelled(self.name)

    def report_progress(self, stage: str, message: str = "",
                        fraction: Optional[float] = None) -> None:
        if self.on_progress is None:
            return
        self._runner._post_progress(self, JobProgress(
            job_id=self.job_id, name=self.name, stage=stage,
            message=message, fraction=fraction,
        ))


class JobRunner:
    """A FIFO job queue with exactly one background worker thread."""

    def __init__(self, thread_name: str = "ScreenSpeecher-worker") -> None:
        self._ids = itertools.count(1)
        self._jobs: "queue.Queue[Optional[tuple[JobContext, JobFunction]]]" = queue.Queue()
        self._events: "queue.Queue[tuple[str, JobContext, Any]]" = queue.Queue()
        self._state_lock = threading.Lock()
        self._current: Optional[JobContext] = None
        self._shutdown = threading.Event()
        self._closed = False
        self._thread = threading.Thread(target=self._run, name=thread_name, daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------
    # Public API used by the UI thread
    # ------------------------------------------------------------------
    def submit(
        self,
        job: JobFunction,
        *,
        name: str = "job",
        on_progress: Optional[ProgressCallback] = None,
        on_success: Optional[SuccessCallback] = None,
        on_error: Optional[ErrorCallback] = None,
        on_cancel: Optional[CancelCallback] = None,
    ) -> JobContext:
        with self._state_lock:
            if self._closed:
                raise RuntimeError("JobRunner is shut down")
            job_id = next(self._ids)
            context = JobContext(
                job_id, name, self,
                on_progress=on_progress, on_success=on_success,
                on_error=on_error, on_cancel=on_cancel,
            )
            self._jobs.put((context, job))
        return context

    def cancel_current(self) -> bool:
        with self._state_lock:
            current = self._current
        if current is None:
            return False
        current.cancel()
        return True

    def current_job(self) -> Optional[JobContext]:
        with self._state_lock:
            return self._current

    def process_events(self) -> int:
        """Execute queued callbacks in the calling thread (normally the UI)."""
        processed = 0
        while True:
            try:
                kind, context, payload = self._events.get_nowait()
            except queue.Empty:
                break
            processed += 1
            if kind == "progress":
                if context._callback_finished or context.is_cancelled():
                    continue
                callback = context.on_progress
                if callback is not None:
                    callback(payload)
                continue
            if kind in ("success", "error"):
                if context.is_cancelled():
                    self._dispatch_cancel(context)
                    continue
                if context._callback_finished:
                    continue
                context._callback_finished = True
                callback = context.on_success if kind == "success" else context.on_error
                if callback is not None:
                    callback(payload)
                continue
            if kind == "cancel":
                self._dispatch_cancel(context)
        return processed

    def shutdown(self, wait: bool = True, timeout: Optional[float] = None) -> bool:
        """Cancel current/queued jobs, stop the worker and optionally wait.

        Returns True when the worker thread is no longer alive.
        """
        with self._state_lock:
            if self._closed:
                # Still wait if a previous non-blocking shutdown is in progress.
                alive = self._thread.is_alive()
            else:
                self._closed = True
                self._shutdown.set()
                current = self._current
                if current is not None:
                    current.cancel()
                # Cancel jobs that have not started yet and remove them from the queue.
                while True:
                    try:
                        item = self._jobs.get_nowait()
                    except queue.Empty:
                        break
                    if item is None:
                        continue
                    context, _ = item
                    context.cancel()
                self._jobs.put(None)
                alive = self._thread.is_alive()
        if wait and alive:
            self._thread.join(timeout=timeout)
            return not self._thread.is_alive()
        return not self._thread.is_alive()

    # ------------------------------------------------------------------
    # Worker thread internals
    # ------------------------------------------------------------------
    def _post_progress(self, context: JobContext, progress: JobProgress) -> None:
        with self._state_lock:
            if self._closed:
                return
        self._events.put(("progress", context, progress))

    def _run(self) -> None:
        while True:
            item = self._jobs.get()
            if item is None:
                break
            context, job = item
            if context.is_cancelled() or self._shutdown.is_set():
                if not self._shutdown.is_set():
                    self._events.put(("cancel", context, None))
                continue
            with self._state_lock:
                self._current = context
            try:
                value = job(context)
            except JobCancelled:
                self._events.put(("cancel", context, None))
            except BaseException as exc:  # noqa: BLE001 - delivery is the point
                if context.is_cancelled():
                    self._events.put(("cancel", context, None))
                else:
                    self._events.put(("error", context, exc))
            else:
                if context.is_cancelled():
                    self._events.put(("cancel", context, None))
                else:
                    self._events.put(("success", context, value))
            finally:
                with self._state_lock:
                    self._current = None

    def _dispatch_cancel(self, context: JobContext) -> None:
        if context._callback_finished:
            return
        context._callback_finished = True
        if context._cancel_notified:
            return
        context._cancel_notified = True
        callback = context.on_cancel
        if callback is not None:
            callback()
