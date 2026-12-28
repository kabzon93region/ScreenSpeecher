"""Application states, transition rules and component readiness."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Mapping, Set


class AppState(str, Enum):
    LOADING = "loading"
    IDLE = "idle"
    SELECTING = "selecting"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    ERROR = "error"
    CLOSING = "closing"


ALLOWED_TRANSITIONS: Mapping[AppState, Set[AppState]] = {
    AppState.LOADING: {AppState.IDLE, AppState.ERROR, AppState.CLOSING},
    AppState.IDLE: {
        AppState.SELECTING, AppState.SPEAKING, AppState.LOADING,
        AppState.ERROR, AppState.CLOSING,
    },
    AppState.SELECTING: {
        AppState.IDLE, AppState.PROCESSING, AppState.ERROR, AppState.CLOSING,
    },
    AppState.PROCESSING: {
        AppState.IDLE, AppState.SPEAKING, AppState.ERROR, AppState.CLOSING,
    },
    AppState.SPEAKING: {
        AppState.IDLE, AppState.SELECTING, AppState.ERROR, AppState.CLOSING,
    },
    AppState.ERROR: {
        AppState.IDLE, AppState.LOADING, AppState.CLOSING,
    },
    AppState.CLOSING: set(),
}

BUSY_STATES = frozenset({
    AppState.LOADING,
    AppState.SELECTING,
    AppState.PROCESSING,
})


def is_busy(state: AppState) -> bool:
    """True while a new capture must not be started."""
    return state in BUSY_STATES


def can_start_capture(state: AppState) -> bool:
    """Capture is allowed from idle or while audio is playing."""
    return state in {AppState.IDLE, AppState.SPEAKING}


class InvalidTransitionError(ValueError):
    """Raised when a state transition is not permitted by the state machine."""


class StateMachine:
    """Thread-safe only by construction: transitions must happen on the UI thread."""

    def __init__(self, initial: AppState = AppState.LOADING) -> None:
        self._state = initial

    @property
    def state(self) -> AppState:
        return self._state

    def can_transition(self, target: AppState) -> bool:
        if target is self._state:
            return True
        return target in ALLOWED_TRANSITIONS[self._state]

    def transition(self, target: AppState) -> AppState:
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("AppState may only be changed from the main (Tk) thread")
        if target is self._state:
            return self._state
        if not self.can_transition(target):
            raise InvalidTransitionError(
                f"transition {self._state.value} -> {target.value} is not allowed"
            )
        self._state = target
        return self._state


class ComponentStatus(str, Enum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"
    DISABLED = "disabled"


REQUIRED_COMPONENTS = ("textproc", "ocr", "tts")
OPTIONAL_COMPONENTS = ("sr",)
ALL_COMPONENTS = REQUIRED_COMPONENTS + OPTIONAL_COMPONENTS


@dataclass
class Readiness:
    """Tracks required (text, OCR, TTS) and optional (super-resolution) parts.

    The application is ready for capture once all required components are
    READY, regardless of the optional SR component.  SR can therefore finish
    later or fail without blocking recognition and speech.
    """

    statuses: Dict[str, ComponentStatus] = field(
        default_factory=lambda: {name: ComponentStatus.PENDING for name in ALL_COMPONENTS}
    )
    errors: Dict[str, str] = field(default_factory=dict)

    def status(self, component: str) -> ComponentStatus:
        return self.statuses.get(component, ComponentStatus.PENDING)

    def set_status(self, component: str, status: ComponentStatus,
                   error: str | None = None) -> None:
        if component not in self.statuses:
            raise KeyError(f"unknown component: {component}")
        self.statuses[component] = status
        if error:
            self.errors[component] = error
        elif status is not ComponentStatus.FAILED:
            self.errors.pop(component, None)

    def reset_component(self, component: str) -> None:
        self.set_status(component, ComponentStatus.PENDING)

    def is_ready(self) -> bool:
        return all(
            self.statuses[name] is ComponentStatus.READY for name in REQUIRED_COMPONENTS
        )

    def required_failures(self) -> List[str]:
        return [
            name for name in REQUIRED_COMPONENTS
            if self.statuses[name] is ComponentStatus.FAILED
        ]

    def optional_failures(self) -> List[str]:
        return [
            name for name in OPTIONAL_COMPONENTS
            if self.statuses[name] is ComponentStatus.FAILED
        ]

    def all_failures(self) -> List[str]:
        return [
            name for name, status in self.statuses.items()
            if status is ComponentStatus.FAILED
        ]

    def snapshot(self) -> Mapping[str, str]:
        return {name: status.value for name, status in self.statuses.items()}
