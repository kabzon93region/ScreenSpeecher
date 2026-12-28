from __future__ import annotations

import threading

import pytest

from screenspeecher.state import (
    AppState, ComponentStatus, InvalidTransitionError, Readiness, StateMachine,
    can_start_capture, is_busy,
)


def test_default_state_is_loading() -> None:
    machine = StateMachine()
    assert machine.state is AppState.LOADING


def test_loading_to_idle_to_selecting() -> None:
    machine = StateMachine()
    machine.transition(AppState.IDLE)
    machine.transition(AppState.SELECTING)
    machine.transition(AppState.PROCESSING)
    machine.transition(AppState.SPEAKING)
    machine.transition(AppState.IDLE)
    assert machine.state is AppState.IDLE


@pytest.mark.parametrize(
    "start,target",
    [
        (AppState.LOADING, AppState.SELECTING),
        (AppState.LOADING, AppState.PROCESSING),
        (AppState.IDLE, AppState.PROCESSING),
        (AppState.SELECTING, AppState.SPEAKING),
        (AppState.PROCESSING, AppState.SELECTING),
        (AppState.ERROR, AppState.SELECTING),
    ],
)
def test_invalid_transitions_raise(start: AppState, target: AppState) -> None:
    machine = StateMachine(start)
    with pytest.raises(InvalidTransitionError):
        machine.transition(target)
    assert machine.state is start


def test_same_state_is_a_noop() -> None:
    machine = StateMachine(AppState.IDLE)
    assert machine.transition(AppState.IDLE) is AppState.IDLE
    assert machine.state is AppState.IDLE


def test_closing_is_terminal() -> None:
    machine = StateMachine(AppState.IDLE)
    machine.transition(AppState.CLOSING)
    with pytest.raises(InvalidTransitionError):
        machine.transition(AppState.IDLE)
    assert machine.state is AppState.CLOSING


def test_error_can_go_to_loading_for_retry() -> None:
    machine = StateMachine(AppState.LOADING)
    machine.transition(AppState.ERROR)
    machine.transition(AppState.LOADING)
    machine.transition(AppState.IDLE)
    machine.transition(AppState.ERROR)
    machine.transition(AppState.IDLE)
    assert machine.state is AppState.IDLE


def test_state_cannot_change_from_worker_thread() -> None:
    machine = StateMachine(AppState.IDLE)
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            machine.transition(AppState.SELECTING)
        except BaseException as exc:  # noqa: BLE001 - recording for assertion
            errors.append(exc)

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join(timeout=2)
    assert len(errors) == 1
    assert isinstance(errors[0], RuntimeError)
    assert machine.state is AppState.IDLE


def test_busy_and_capture_predicates() -> None:
    assert is_busy(AppState.LOADING)
    assert is_busy(AppState.SELECTING)
    assert is_busy(AppState.PROCESSING)
    assert not is_busy(AppState.IDLE)
    assert not is_busy(AppState.SPEAKING)
    assert can_start_capture(AppState.IDLE)
    assert can_start_capture(AppState.SPEAKING)
    assert not can_start_capture(AppState.PROCESSING)
    assert not can_start_capture(AppState.SELECTING)


def test_ready_requires_all_required_components() -> None:
    readiness = Readiness()
    assert not readiness.is_ready()
    readiness.set_status("textproc", ComponentStatus.READY)
    readiness.set_status("ocr", ComponentStatus.READY)
    assert not readiness.is_ready()
    readiness.set_status("tts", ComponentStatus.READY)
    assert readiness.is_ready()
    assert readiness.required_failures() == []


def test_optional_sr_failure_does_not_block_readiness() -> None:
    readiness = Readiness()
    for name in ("textproc", "ocr", "tts"):
        readiness.set_status(name, ComponentStatus.READY)
    readiness.set_status("sr", ComponentStatus.FAILED, "CUDA out of memory")
    assert readiness.is_ready()
    assert readiness.optional_failures() == ["sr"]
    assert readiness.errors["sr"] == "CUDA out of memory"


def test_required_failure_blocks_until_retry_succeeds() -> None:
    readiness = Readiness()
    readiness.set_status("textproc", ComponentStatus.READY)
    readiness.set_status("ocr", ComponentStatus.READY)
    readiness.set_status("tts", ComponentStatus.FAILED, "model.pt is missing")
    assert not readiness.is_ready()
    assert readiness.required_failures() == ["tts"]
    readiness.reset_component("tts")
    assert readiness.status("tts") is ComponentStatus.PENDING
    readiness.set_status("tts", ComponentStatus.READY)
    assert readiness.is_ready()
    assert readiness.errors == {}


def test_unknown_component_is_rejected() -> None:
    readiness = Readiness()
    with pytest.raises(KeyError):
        readiness.set_status("unknown", ComponentStatus.READY)


def test_ready_clears_previous_error() -> None:
    readiness = Readiness()
    readiness.set_status("ocr", ComponentStatus.FAILED, "download failed")
    assert "ocr" in readiness.errors
    readiness.set_status("ocr", ComponentStatus.READY)
    assert readiness.errors == {}
