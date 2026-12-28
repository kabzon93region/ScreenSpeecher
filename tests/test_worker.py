from __future__ import annotations

import threading
import time
from typing import Callable

import pytest

from screenspeecher.worker import JobProgress, JobRunner

MAIN_THREAD = threading.current_thread()


def wait_until(runner: JobRunner, predicate: Callable[[], bool], timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        runner.process_events()
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


@pytest.fixture
def runner():
    job_runner = JobRunner()
    try:
        yield job_runner
    finally:
        job_runner.shutdown(wait=True, timeout=3)


def test_success_callback_runs_only_in_calling_thread(runner: JobRunner) -> None:
    callback_threads: list[threading.Thread] = []
    worker_threads: list[threading.Thread] = []
    results: list[int] = []

    def job(context) -> int:
        worker_threads.append(threading.current_thread())
        return 42

    runner.submit(job, name="success",
                  on_success=lambda value: (callback_threads.append(threading.current_thread()),
                                            results.append(value)))
    assert wait_until(runner, lambda: bool(results))
    assert results == [42]
    assert callback_threads == [MAIN_THREAD]
    assert len(worker_threads) == 1
    assert worker_threads[0] is not MAIN_THREAD


def test_progress_callbacks_precede_success_in_queue_order(runner: JobRunner) -> None:
    events: list[tuple] = []

    def job(context) -> str:
        context.report_progress("stage-one", "working", 0.25)
        context.report_progress("stage-two", "almost done", 0.75)
        return "done"

    runner.submit(
        job,
        name="progress",
        on_progress=lambda item: events.append(("progress", item.stage, item.message,
                                                 item.fraction, item.job_id)),
        on_success=lambda value: events.append(("success", value)),
    )
    assert wait_until(runner, lambda: any(item[0] == "success" for item in events))
    progress = [item for item in events if item[0] == "progress"]
    assert [(item[1], item[2], item[3]) for item in progress] == [
        ("stage-one", "working", 0.25),
        ("stage-two", "almost done", 0.75),
    ]
    assert len({item[4] for item in progress}) == 1
    assert events[-1] == ("success", "done")


def test_exception_is_delivered_and_worker_keeps_running(runner: JobRunner) -> None:
    errors: list[BaseException] = []
    boom = ValueError("boom")

    def failing_job(context) -> None:
        raise boom

    runner.submit(failing_job, name="failing", on_error=errors.append)
    assert wait_until(runner, lambda: bool(errors))
    assert errors == [boom]

    results: list[str] = []
    runner.submit(lambda context: "next", name="next", on_success=results.append)
    assert wait_until(runner, lambda: bool(results))
    assert results == ["next"]


def test_cancelled_job_result_is_ignored(runner: JobRunner) -> None:
    started = threading.Event()
    release = threading.Event()
    successes: list[str] = []
    cancels: list[bool] = []

    def job(context) -> str:
        started.set()
        release.wait(3)
        return "stale-value"

    handle = runner.submit(job, name="cancel-me",
                           on_success=successes.append,
                           on_cancel=lambda: cancels.append(True))
    assert started.wait(2)
    handle.cancel()
    assert handle.is_cancelled()
    release.set()
    assert wait_until(runner, lambda: bool(cancels))
    assert successes == []

    results: list[int] = []
    runner.submit(lambda context: 7, on_success=results.append)
    assert wait_until(runner, lambda: bool(results))
    assert results == [7]


def test_queued_cancelled_job_never_runs(runner: JobRunner) -> None:
    started = threading.Event()
    release = threading.Event()
    second_ran: list[bool] = []
    cancels: list[bool] = []

    def blocker(context) -> None:
        started.set()
        release.wait(3)

    def second(context) -> None:
        second_ran.append(True)

    runner.submit(blocker, name="blocker")
    assert started.wait(2)
    handle = runner.submit(second, name="queued", on_cancel=lambda: cancels.append(True))
    handle.cancel()
    release.set()
    assert wait_until(runner, lambda: bool(cancels))
    assert second_ran == []


def test_single_worker_runs_jobs_sequentially(runner: JobRunner) -> None:
    active = 0
    peak_active = 0
    lock = threading.Lock()
    completed: list[str] = []

    def job(context) -> str:
        nonlocal active, peak_active
        with lock:
            active += 1
            peak_active = max(peak_active, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return "ok"

    runner.submit(job, on_success=lambda value: completed.append(value))
    runner.submit(job, on_success=lambda value: completed.append(value))
    assert wait_until(runner, lambda: len(completed) == 2)
    assert peak_active == 1


def test_shutdown_is_idempotent_and_rejects_new_work() -> None:
    job_runner = JobRunner()
    assert job_runner.shutdown(wait=True, timeout=2)
    assert job_runner.shutdown(wait=True, timeout=2)
    with pytest.raises(RuntimeError):
        job_runner.submit(lambda context: None)


def test_progress_object_fields() -> None:
    progress = JobProgress(job_id=1, name="job", stage="ocr", message="read", fraction=0.5)
    assert progress.stage == "ocr"
    assert progress.fraction == 0.5
