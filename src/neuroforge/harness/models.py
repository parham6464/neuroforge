"""Models and interaction state machine for the Interactive Engineering Harness."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


class InteractionType:
    CLARIFICATION = "clarification"
    BUSINESS_DECISION = "business_decision"
    ARCHITECTURE_DECISION = "architecture_decision"
    PRODUCT_DECISION = "product_decision"
    DEBUGGING_DECISION = "debugging_decision"
    UI_UX_DECISION = "ui_ux_decision"
    REPAIR_DECISION = "repair_decision"
    AUTHORIZATION = "authorization"
    REVIEW_FEEDBACK = "review_feedback"
    ALL = (CLARIFICATION, BUSINESS_DECISION, ARCHITECTURE_DECISION, PRODUCT_DECISION, DEBUGGING_DECISION, UI_UX_DECISION, REPAIR_DECISION, AUTHORIZATION, REVIEW_FEEDBACK)


class InteractionState:
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    NEEDS_HUMAN_DECISION = "NEEDS_HUMAN_DECISION"
    NEEDS_APPROVAL = "NEEDS_APPROVAL"
    WAITING_FOR_USER = "WAITING_FOR_USER"
    ANSWER_RECEIVED = "ANSWER_RECEIVED"
    DECISION_RESOLVED = "DECISION_RESOLVED"
    RESUMING_EXECUTION = "RESUMING_EXECUTION"
    RUNNING = "RUNNING"
    ALL = (NEEDS_CLARIFICATION, NEEDS_HUMAN_DECISION, NEEDS_APPROVAL, WAITING_FOR_USER, ANSWER_RECEIVED, DECISION_RESOLVED, RESUMING_EXECUTION, RUNNING)


_ALLOWED: dict[str, set[str]] = {
    InteractionState.NEEDS_CLARIFICATION: {InteractionState.WAITING_FOR_USER, InteractionState.RUNNING},
    InteractionState.NEEDS_HUMAN_DECISION: {InteractionState.WAITING_FOR_USER, InteractionState.RUNNING},
    InteractionState.NEEDS_APPROVAL: {InteractionState.WAITING_FOR_USER, InteractionState.RUNNING},
    InteractionState.WAITING_FOR_USER: {InteractionState.ANSWER_RECEIVED, InteractionState.NEEDS_CLARIFICATION, InteractionState.NEEDS_HUMAN_DECISION, InteractionState.NEEDS_APPROVAL},
    InteractionState.ANSWER_RECEIVED: {InteractionState.DECISION_RESOLVED, InteractionState.WAITING_FOR_USER},
    InteractionState.DECISION_RESOLVED: {InteractionState.RESUMING_EXECUTION, InteractionState.RUNNING},
    InteractionState.RESUMING_EXECUTION: {InteractionState.RUNNING, InteractionState.NEEDS_CLARIFICATION, InteractionState.NEEDS_HUMAN_DECISION, InteractionState.NEEDS_APPROVAL, InteractionState.WAITING_FOR_USER},
    InteractionState.RUNNING: {InteractionState.NEEDS_CLARIFICATION, InteractionState.NEEDS_HUMAN_DECISION, InteractionState.NEEDS_APPROVAL, InteractionState.WAITING_FOR_USER},
}


class InteractionStateMachine:
    def __init__(self, state: str = InteractionState.RUNNING) -> None:
        if state not in InteractionState.ALL:
            raise ValueError(f"unknown interaction state: {state}")
        self.state = state
        self.history: list[dict[str, str]] = []

    def can_transition(self, target: str) -> bool:
        return target in _ALLOWED.get(self.state, set())

    def transition(self, target: str) -> str:
        if target not in InteractionState.ALL:
            raise ValueError(f"unknown interaction state: {target}")
        if target == self.state or not self.can_transition(target):
            raise ValueError(f"invalid interaction transition: {self.state} -> {target}")
        self.history.append({"from": self.state, "to": target})
        self.state = target
        return self.state


@dataclass
class UncertaintyAssessment:
    evidence_completeness: float = 0.5
    requirement_ambiguity: float = 0.5
    root_cause_confidence: float = 0.5
    business_rule_confidence: float = 0.5
    architectural_decision_confidence: float = 0.5
    security_risk: float = 0.2
    change_impact: float = 0.3
    reversibility: float = 0.7
    expected_cost_of_incorrect_decision: float = 0.3

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class UncertaintyDecision:
    action: str  # proceed | proceed_with_assumption | investigate | ask_human | authorize
    requires_human: bool
    question_type: str | None
    reason: str
    assumption: str = ""
    confidence: float = 0.5
    dimensions_used: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


__all__ = ["InteractionState", "InteractionStateMachine", "InteractionType", "UncertaintyAssessment", "UncertaintyDecision"]
