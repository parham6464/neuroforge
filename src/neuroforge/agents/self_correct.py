"""Structured failure analysis and self-correction with retry budgets."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from ..core.models import utc_now
from ..memory.store import ProjectMemory


class FailureCategory(str, Enum):
    TEST_FAILURE = "test_failure"
    WRONG_HYPOTHESIS = "wrong_hypothesis"
    ENVIRONMENT = "environment"
    MISSING_DEPENDENCY = "missing_dependency"
    PERMISSION_BLOCKED = "permission_blocked"
    SPEC_MISMATCH = "spec_mismatch"
    FLAKY_TEST = "flaky_test"
    UNKNOWN = "unknown"

    @classmethod
    def classify(cls, text: str) -> FailureCategory:
        lowered = text.lower()
        if re.search(r"permission|approval required|403 forbidden|not authori[sz]ed|access denied", lowered):
            return cls.PERMISSION_BLOCKED
        if re.search(r"modulenotfounderror|no module named|cannot find package|command not found|could not resolve", lowered):
            return cls.MISSING_DEPENDENCY
        if re.search(r"connection refused|timed out|timeout|port .* in use|network is unreachable|no such host|disk full", lowered):
            return cls.ENVIRONMENT
        if re.search(r"flaky|intermittent|passed on rerun|non-deterministic", lowered):
            return cls.FLAKY_TEST
        if re.search(r"assert(?:ion)?error|assertion failed|expected .* (?:but )?got|test failed|\bfailed\b", lowered):
            return cls.TEST_FAILURE
        if re.search(r"spec|requirement mismatch|not what (?:was|the user) asked", lowered):
            return cls.SPEC_MISMATCH
        return cls.UNKNOWN


@dataclass
class Attempt:
    number: int
    hypothesis: str
    action: str
    outcome: str
    category: str
    evidence: str
    strategy_reassessed: bool
    at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CorrectionDecision:
    status: str  # retry | reassess | escalate | done
    allowed: bool
    attempt_count: int
    max_attempts: int
    reason: str
    strategy_changed: bool = False
    failure_memory_id: str | None = None
    category: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


class SelfCorrectionEngine:
    """Stops blind retry loops.

    * identical hypothesis+action is rejected as a duplicate strategy -> ``reassess``
    * permission blocks go straight to the human -> ``escalate``
    * budget exhaustion -> ``escalate`` with failure memory
    * a genuinely different approach within budget -> ``retry``
    """

    def __init__(self, task: str, *, max_attempts: int = 3, memory: ProjectMemory | None = None) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.task = task
        self.max_attempts = max_attempts
        self.memory = memory
        self.attempts: list[Attempt] = []

    def record_attempt(
        self,
        *,
        hypothesis: str,
        action: str,
        outcome: str,
        succeeded: bool = False,
        category: FailureCategory | str | None = None,
        evidence: str = "",
        strategy_reassessed: bool = False,
    ) -> CorrectionDecision:
        if not hypothesis.strip() or not action.strip():
            raise ValueError("an attempt needs a hypothesis and an action")
        failure_category = (
            category if isinstance(category, FailureCategory) else FailureCategory(category) if category else FailureCategory.classify(outcome)
        )
        number = len(self.attempts) + 1
        if succeeded:
            self.attempts.append(Attempt(number, hypothesis, action, outcome, "success", evidence, strategy_reassessed))
            return CorrectionDecision("done", False, len([a for a in self.attempts if a.category != "success"]), self.max_attempts, "attempt succeeded; no retry needed", category="success")

        duplicate = next(
            (a for a in self.attempts if a.category != "success" and _norm(a.hypothesis) == _norm(hypothesis) and _norm(a.action) == _norm(action)),
            None,
        )
        previous_failures = [a for a in self.attempts if a.category != "success"]
        budget_exhausted = len(previous_failures) >= self.max_attempts
        permission_block = failure_category == FailureCategory.PERMISSION_BLOCKED

        if duplicate is not None:
            status, allowed = "reassess", False
            reason = (
                f"identical hypothesis and action already failed as attempt #{duplicate.number}; "
                "repeating it is not allowed. Change the hypothesis or the discriminating test."
            )
        elif permission_block:
            status, allowed = "escalate", False
            reason = "blocked by permissions/approval; a human must grant approval or change the environment"
        elif budget_exhausted:
            status, allowed = "escalate", False
            reason = f"retry budget exhausted ({len(previous_failures)}/{self.max_attempts} failed attempts); escalate with failure memory"
        else:
            status, allowed = "retry", True
            changed = not previous_failures or _norm(previous_failures[-1].hypothesis) != _norm(hypothesis) or _norm(previous_failures[-1].action) != _norm(action)
            reason = "new strategy differs from previous failed attempts and is within the retry budget"
            if not changed:
                allowed, status, reason = False, "reassess", "no strategy change detected; revise the hypothesis first"

        self.attempts.append(Attempt(number, hypothesis, action, outcome, failure_category.value, evidence, strategy_reassessed))
        memory_id: str | None = None
        if self.memory is not None:
            record = self.memory.record_failure(
                task=self.task,
                category=failure_category.value,
                hypothesis=hypothesis,
                attempt=action,
                outcome=outcome,
                lesson=reason,
                strategy_reassessed=(status == "retry" and bool(previous_failures)) or strategy_reassessed,
            )
            memory_id = record["id"]
        return CorrectionDecision(
            status=status,
            allowed=allowed,
            attempt_count=len(previous_failures) + 1,
            max_attempts=self.max_attempts,
            reason=reason,
            strategy_changed=bool(previous_failures) and status == "retry",
            failure_memory_id=memory_id,
            category=failure_category.value,
        )

    def summary(self) -> dict[str, Any]:
        return {
            "task": self.task,
            "attempts": [a.to_dict() for a in self.attempts],
            "failed_attempts": len([a for a in self.attempts if a.category != "success"]),
            "max_attempts": self.max_attempts,
            "resolved": any(a.category == "success" for a in self.attempts),
        }
