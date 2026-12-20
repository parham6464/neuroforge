"""Models for Deep Discovery & Research Intelligence."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from ..core.models import utc_now


class ResearchProfile(str, Enum):
    FOCUSED = "focused"
    DEEP = "deep"
    COMPREHENSIVE = "comprehensive"


class EvidenceClass:
    VERIFIED_FACT = "VERIFIED_FACT"
    PRIMARY_SOURCE_CLAIM = "PRIMARY_SOURCE_CLAIM"
    SECONDARY_SOURCE_CLAIM = "SECONDARY_SOURCE_CLAIM"
    EXPERIMENTAL_RESULT = "EXPERIMENTAL_RESULT"
    INDEPENDENT_CONFIRMATION = "INDEPENDENT_CONFIRMATION"
    CONTRADICTORY_EVIDENCE = "CONTRADICTORY_EVIDENCE"
    INFERENCE = "INFERENCE"
    HYPOTHESIS = "HYPOTHESIS"
    UNVERIFIED = "UNVERIFIED"
    UNKNOWN = "UNKNOWN"
    ALL = (VERIFIED_FACT, PRIMARY_SOURCE_CLAIM, SECONDARY_SOURCE_CLAIM, EXPERIMENTAL_RESULT, INDEPENDENT_CONFIRMATION, CONTRADICTORY_EVIDENCE, INFERENCE, HYPOTHESIS, UNVERIFIED, UNKNOWN)


@dataclass(frozen=True)
class ResearchPolicy:
    profile: str
    query_families: int
    unique_references_target: int
    unique_references_stretch: int
    inspected_target: int
    primary_target: int
    candidates_target: int
    expansion_rounds: int
    counter_rounds: int
    source_categories_target: int
    saturation_rounds: int
    novelty_threshold: float = 0.05

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


POLICIES: dict[str, ResearchPolicy] = {
    ResearchProfile.FOCUSED.value: ResearchPolicy("focused", 3, 15, 15, 8, 3, 3, 2, 1, 1, 2),
    ResearchProfile.DEEP.value: ResearchPolicy("deep", 5, 100, 500, 30, 10, 10, 3, 3, 4, 3),
    ResearchProfile.COMPREHENSIVE.value: ResearchPolicy("comprehensive", 5, 500, 500, 100, 20, 20, 5, 5, 5, 5),
}


@dataclass
class ResearchBudget:
    max_seconds: float = 120.0
    max_queries: int = 200
    max_sources: int = 1000
    max_rounds: int = 20
    max_child_depth: int = 2
    max_content_chars: int = 12000

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SourceRecord:
    id: str
    url: str
    title: str
    provider: str
    category: str = "web"
    is_primary: bool = False
    published_at: str = ""
    version: str = ""
    content: str = ""
    snippet: str = ""
    claims: list[str] = field(default_factory=list)
    candidates: list[dict[str, Any]] = field(default_factory=list)
    stance: str = "confirming"  # confirming | contradictory | inconclusive
    metadata: dict[str, Any] = field(default_factory=dict)
    retrieved_at: str = field(default_factory=utc_now)
    canonical_url: str = ""
    content_hash: str = ""
    untrusted: bool = True
    injection_suspected: bool = False
    accessible: bool = True
    inspected: bool = False

    def __post_init__(self) -> None:
        if not self.canonical_url:
            self.canonical_url = canonicalize_url(self.url)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SourceRecord:
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


def canonicalize_url(url: str) -> str:
    value = (url or "").strip().lower()
    if value.startswith("http://"):
        value = "https://" + value[len("http://"):]
    while value.endswith("/"):
        value = value[:-1]
    return value


@dataclass
class ExperimentRecord:
    candidate_id: str
    executed: bool
    passed: bool | None
    metric: str = ""
    value: Any = None
    details: str = ""
    environment: dict[str, Any] = field(default_factory=dict)
    duration_ms: int = 0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ResearchTask:
    id: str
    title: str
    kind: str
    parent_id: str | None = None
    depth: int = 0
    status: str = "done"
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ResearchReport:
    run_id: str
    question: str
    interpreted_question: str
    profile: str
    policy: dict[str, Any]
    budget: dict[str, Any]
    status: str  # completed | completed_inconclusive | incomplete | budget_limited
    conclusion: str
    confidence: str
    stopping_reason: str
    counters: dict[str, int]
    criteria: dict[str, float]
    candidates: list[dict[str, Any]] = field(default_factory=list)
    best_options: dict[str, str | None] = field(default_factory=dict)
    options_explanation: dict[str, str] = field(default_factory=dict)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    contradictory_evidence: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    experiments: list[dict[str, Any]] = field(default_factory=list)
    tasks: list[dict[str, Any]] = field(default_factory=list)
    search_strategy: list[dict[str, Any]] = field(default_factory=list)
    source_categories: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    unresolved_questions: list[str] = field(default_factory=list)
    unmet_targets: list[str] = field(default_factory=list)
    limiting_factors: list[str] = field(default_factory=list)
    next_investigations: list[str] = field(default_factory=list)
    next_engineering_action: str = ""
    changed_conclusion: bool = False
    rounds: list[dict[str, Any]] = field(default_factory=list)
    security_flags: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            "# Deep Discovery & Research Report",
            "",
            f"- **Run:** `{self.run_id}`",
            f"- **Objective:** {self.question}",
            f"- **Profile:** `{self.profile}`  •  **Status:** `{self.status}`  •  **Confidence:** `{self.confidence}`",
            f"- **Conclusion:** {self.conclusion}",
            f"- **Stopping reason:** {self.stopping_reason}",
            "",
            "## Numerical research accounting",
            "| Counter | Value |",
            "|---|---|",
            *[f"| `{key}` | {value} |" for key, value in self.counters.items()],
            "",
            "## Best-supported options",
        ]
        for key, value in self.best_options.items():
            lines.append(f"- **{key}:** `{value or 'insufficient evidence'}` — {self.options_explanation.get(key, '')}")
        lines += ["", "## Candidates", "| Candidate | Weighted score | Validation | Hard failures | Risks / contradictions |", "|---|---|---|---|---|"]
        for c in self.candidates:
            risks = "; ".join([*c.get("risks", []), *c.get("contradictions", [])])[:160]
            lines.append(f"| {c.get('name')} (`{c.get('id')}`) | {c.get('weighted_score')} | `{c.get('validation_status')}` | {', '.join(c.get('hard_failures', [])) or '—'} | {risks or '—'} |")
        if not self.candidates:
            lines.append("| — | — | — | — | No candidates defensibly extracted. |")
        lines += ["", "## Contradictory evidence", *([f"- {e.get('statement')} ({e.get('url')})" for e in self.contradictory_evidence] or ["- None found by counter-research; absence is not proof."])]
        lines += ["", "## Experiments", *([f"- {e.get('candidate_id')}: executed={e.get('executed')}, passed={e.get('passed')}, {e.get('metric')}={e.get('value')}" for e in self.experiments] or ["- No experiment was executed; no experimental validation is claimed."])]
        if self.unmet_targets:
            lines += ["", "## Unmet numerical targets", *[f"- {item}" for item in self.unmet_targets]]
        if self.limiting_factors:
            lines += ["", "## Limiting factors", *[f"- {item}" for item in self.limiting_factors]]
        if self.limitations:
            lines += ["", "## Limitations and uncertainty", *[f"- {item}" for item in self.limitations]]
        if self.next_investigations:
            lines += ["", "## Highest-value next investigations", *[f"- {item}" for item in self.next_investigations]]
        if self.security_flags:
            lines += ["", "## Security flags", *[f"- {item}" for item in self.security_flags]]
        lines += ["", f"**Recommended next engineering action:** {self.next_engineering_action}"]
        return "\n".join(lines) + "\n"


__all__ = [
    "EvidenceClass",
    "ExperimentRecord",
    "POLICIES",
    "ResearchBudget",
    "ResearchPolicy",
    "ResearchProfile",
    "ResearchReport",
    "ResearchTask",
    "SourceRecord",
    "canonicalize_url",
]
