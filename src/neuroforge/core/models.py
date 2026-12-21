"""Shared, strongly-typed-ish data models.

Plain dataclasses keep the runtime dependency footprint small and make every
report JSON-serialisable, which is what agent integrations consume.
"""

from __future__ import annotations

import dataclasses
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any


def utc_now() -> str:
    """Current UTC time as an ISO-8601 string with a trailing Z."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    """Short unique identifier such as ``run-1a2b3c4d5e6f``."""
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def to_primitive(value: Any) -> Any:
    """Recursively convert dataclasses, enums, paths and sets to JSON-safe values."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {k: to_primitive(v) for k, v in dataclasses.asdict(value).items()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, dict):
        return {str(k): to_primitive(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_primitive(v) for v in value]
    return value


class ExecutionMode(str, Enum):
    """The three NeuroForge missions. There is intentionally no 'normal' mode."""

    REPORT = "report"
    DEBUG = "debug"
    FULL_ENGINEERING = "full_engineering"


class RequirementCategory(str, Enum):
    ESSENTIAL = "essential"
    EXPECTED = "expected"
    OPTIONAL = "optional"
    ASSUMPTION = "assumption"


class RiskLevel(str, Enum):
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TestStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    BLOCKED = "blocked"
    NOT_RUN = "not_run"
    NEEDS_EXTERNAL_VERIFICATION = "needs_external_verification"
    NOT_APPLICABLE = "not_applicable"


TestStatus.__test__ = False  # tells pytest this enum is not a test class


@dataclass
class Evidence:
    """A single piece of verification evidence. Never upgrade status without a run."""

    kind: str
    name: str
    status: TestStatus
    actual: str = ""
    expected: str = ""
    input_data: dict[str, Any] | None = None
    details: dict[str, Any] = field(default_factory=dict)
    artifacts: list[str] = field(default_factory=list)
    source_files: list[str] = field(default_factory=list)
    started_at: str = field(default_factory=utc_now)
    duration_ms: int = 0
    id: str = field(default_factory=lambda: new_id("ev"))

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass
class Finding:
    """An actionable review, security, or engineering finding."""

    title: str
    severity: str = "medium"  # critical | high | medium | low | info
    category: str = "general"
    message: str = ""
    evidence: list[str] = field(default_factory=list)
    file: str | None = None
    line: int | None = None
    blocks_completion: bool = False
    id: str = field(default_factory=lambda: new_id("fnd"))

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass
class IntentDecision:
    mode: ExecutionMode
    confidence: float
    reason: str
    signals: list[str] = field(default_factory=list)
    explicit: bool = False

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass
class Hypothesis:
    statement: str
    test: str
    status: str = "open"  # open | supported | rejected
    evidence_for: list[str] = field(default_factory=list)
    evidence_against: list[str] = field(default_factory=list)
    id: str = field(default_factory=lambda: new_id("hyp"))

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass
class PlanStep:
    order: int
    title: str
    description: str
    files: list[str] = field(default_factory=list)
    tests: list[str] = field(default_factory=list)
    done_when: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass
class Blueprint:
    """A living implementation plan; updated when new evidence appears."""

    request: str
    goal: str
    mode: ExecutionMode
    current_state: str = ""
    steps: list[PlanStep] = field(default_factory=list)
    affected_files: list[str] = field(default_factory=list)
    must_not_touch: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    business_rules: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    alternatives: list[str] = field(default_factory=list)
    test_requirements: list[str] = field(default_factory=list)
    acceptance_criteria: list[str] = field(default_factory=list)
    rollback: str = ""
    discovered_scope: list[str] = field(default_factory=list)
    out_of_scope_ideas: list[str] = field(default_factory=list)
    unknown_questions: list[str] = field(default_factory=list)
    # AI-First contract: the blueprint is a suggestion; the AI owns the strategy.
    decision_authority: str = "AI"
    advisory_only: bool = True
    strategy_is_suggestion: bool = True
    alternative_strategies: list[str] = field(default_factory=list)
    task_id: str = field(default_factory=lambda: new_id("task"))
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    revision: int = 1

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    def revise(self, **changes: Any) -> Blueprint:
        """Update the blueprint with new evidence; never silently keep it stale."""
        for key, value in changes.items():
            if not hasattr(self, key):
                raise AttributeError(f"unknown blueprint field: {key}")
            setattr(self, key, value)
        self.revision += 1
        self.updated_at = utc_now()
        return self

    def to_markdown(self) -> str:
        lines = [
            f"# Engineering Blueprint — {self.goal}",
            "",
            f"- **Task:** `{self.task_id}`  •  **Mode:** `{self.mode.value}`  •  **Revision:** {self.revision}",
            f"- **Created:** {self.created_at}  •  **Updated:** {self.updated_at}",
            f"- **Decision authority:** {self.decision_authority}  •  **Advisory only:** {'yes' if self.advisory_only else 'no'}",
            "",
            f"**Request:** {self.request}",
            "",
            "> This blueprint is a suggested strategy, not a mandatory workflow. The AI may reorder, replace, skip or add steps and may use native host tools outside NeuroForge.",
            "",
            "## Current state",
            self.current_state or "_Not yet assessed._",
            "",
            "## Suggested steps (AI may choose another strategy)",
        ]
        for step in self.steps:
            lines.append(f"{step.order}. **{step.title}** — {step.description}")
            if step.files:
                lines.append(f"   - Files: {', '.join(f'`{f}`' for f in step.files)}")
            if step.tests:
                lines.append(f"   - Tests: {', '.join(step.tests)}")
            if step.done_when:
                lines.append(f"   - Done when: {step.done_when}")
        if self.affected_files:
            lines += ["", "## Affected files", *[f"- `{f}`" for f in self.affected_files]]
        if self.must_not_touch:
            lines += ["", "## Must not touch", *[f"- `{f}`" for f in self.must_not_touch]]
        if self.dependencies:
            lines += ["", "## Dependencies", *[f"- {d}" for d in self.dependencies]]
        if self.business_rules:
            lines += ["", "## Business rules to protect", *[f"- {r}" for r in self.business_rules]]
        if self.discovered_scope:
            lines += ["", "## Proactively discovered scope", *[f"- {s}" for s in self.discovered_scope]]
        if self.out_of_scope_ideas:
            lines += ["", "## Recorded ideas (not auto-built)", *[f"- {s}" for s in self.out_of_scope_ideas]]
        if self.risks:
            lines += ["", "## Risks", *[f"- {r}" for r in self.risks]]
        if self.alternatives:
            lines += ["", "## Alternatives considered", *[f"- {a}" for a in self.alternatives]]
        if self.alternative_strategies:
            lines += ["", "## Alternative strategies available to the AI", *[f"- {strategy}" for strategy in self.alternative_strategies]]
        if self.test_requirements:
            lines += ["", "## Test requirements", *[f"- {t}" for t in self.test_requirements]]
        if self.acceptance_criteria:
            lines += ["", "## Acceptance criteria", *[f"- {a}" for a in self.acceptance_criteria]]
        if self.unknown_questions:
            lines += ["", "## Open questions for the human", *[f"- {q}" for q in self.unknown_questions]]
        if self.rollback:
            lines += ["", "## Rollback", self.rollback]
        return "\n".join(lines) + "\n"


@dataclass
class GateCheck:
    name: str
    status: TestStatus
    reason: str = ""
    required: bool = True

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass
class GateResult:
    status: str  # PASS | FAIL | INCOMPLETE
    checks: list[GateCheck] = field(default_factory=list)
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass
class RunResult:
    request: str
    project: str
    mode: ExecutionMode
    run_id: str = field(default_factory=lambda: new_id("run"))
    started_at: str = field(default_factory=utc_now)
    duration_ms: int = 0
    intent: IntentDecision | None = None
    sections: dict[str, Any] = field(default_factory=dict)
    blueprint: Blueprint | None = None
    evidence: list[Evidence] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    gate: GateResult | None = None
    memory_updates: list[str] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)
