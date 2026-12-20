"""Strict mission state machine with inspectable transition history."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from ..core.models import utc_now


class InvalidMissionTransition(ValueError):
    """Raised when a caller attempts a transition outside the explicit table."""


class MissionState(str, Enum):
    CREATED = "CREATED"
    DISCOVERING = "DISCOVERING"
    ANALYZING = "ANALYZING"
    INVESTIGATING = "INVESTIGATING"
    PLANNING = "PLANNING"
    IMPLEMENTING = "IMPLEMENTING"
    TESTING = "TESTING"
    REVIEWING = "REVIEWING"
    REPAIRING = "REPAIRING"
    VERIFYING = "VERIFYING"
    BLOCKED = "BLOCKED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


TERMINAL_STATES = {MissionState.COMPLETED, MissionState.FAILED}

ALLOWED_TRANSITIONS: dict[MissionState, set[MissionState]] = {
    MissionState.CREATED: {MissionState.DISCOVERING, MissionState.BLOCKED, MissionState.FAILED},
    MissionState.DISCOVERING: {MissionState.ANALYZING, MissionState.BLOCKED, MissionState.FAILED},
    MissionState.ANALYZING: {MissionState.INVESTIGATING, MissionState.PLANNING, MissionState.BLOCKED, MissionState.FAILED},
    MissionState.INVESTIGATING: {MissionState.PLANNING, MissionState.BLOCKED, MissionState.FAILED},
    # PLANNING may route directly to TESTING when there is no concrete repair yet, or IMPLEMENTING for discovered safe repairs.
    MissionState.PLANNING: {MissionState.IMPLEMENTING, MissionState.TESTING, MissionState.VERIFYING, MissionState.BLOCKED, MissionState.FAILED},
    MissionState.IMPLEMENTING: {MissionState.TESTING, MissionState.REVIEWING, MissionState.BLOCKED, MissionState.FAILED},
    MissionState.TESTING: {MissionState.REVIEWING, MissionState.REPAIRING, MissionState.VERIFYING, MissionState.BLOCKED, MissionState.FAILED},
    MissionState.REVIEWING: {MissionState.VERIFYING, MissionState.TESTING, MissionState.BLOCKED, MissionState.FAILED},
    MissionState.REPAIRING: {MissionState.TESTING, MissionState.REVIEWING, MissionState.VERIFYING, MissionState.BLOCKED, MissionState.FAILED},
    MissionState.VERIFYING: {MissionState.COMPLETED, MissionState.TESTING, MissionState.REPAIRING, MissionState.REVIEWING, MissionState.BLOCKED, MissionState.FAILED},
    MissionState.BLOCKED: {MissionState.DISCOVERING, MissionState.FAILED},
    MissionState.FAILED: {MissionState.DISCOVERING},
    MissionState.COMPLETED: {MissionState.DISCOVERING},
}


@dataclass
class TransitionRecord:
    from_state: str
    to_state: str
    reason: str = ""
    at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class MissionStateMachine:
    def __init__(self, state: MissionState | str = MissionState.CREATED, history: list[dict[str, Any]] | None = None) -> None:
        self.state = MissionState(state)
        self.history: list[TransitionRecord] = [TransitionRecord(**item) for item in (history or [])]

    def can_transition(self, target: MissionState | str) -> bool:
        try:
            return MissionState(target) in ALLOWED_TRANSITIONS[self.state]
        except ValueError:
            return False

    def transition(self, target: MissionState | str, reason: str = "") -> MissionState:
        try:
            target_state = MissionState(target)
        except ValueError as exc:
            raise InvalidMissionTransition(f"unknown mission state: {target!r}") from exc
        if target_state == self.state:
            # Explicit no-op is not a transition and is never recorded as progress.
            raise InvalidMissionTransition(f"self-transition is not a progress transition: {self.state.value}")
        if not self.can_transition(target_state):
            raise InvalidMissionTransition(f"invalid mission transition: {self.state.value} -> {target_state.value}")
        record = TransitionRecord(self.state.value, target_state.value, reason)
        self.history.append(record)
        self.state = target_state
        return self.state

    def to_dict(self) -> dict[str, Any]:
        return {"state": self.state.value, "history": [item.to_dict() for item in self.history]}


__all__ = ["ALLOWED_TRANSITIONS", "InvalidMissionTransition", "MissionState", "MissionStateMachine", "TERMINAL_STATES", "TransitionRecord"]
