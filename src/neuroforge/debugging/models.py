"""Evidence-driven root-cause investigation models."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ..core.models import utc_now


@dataclass
class Hypothesis:
    id: str
    category: str
    statement: str
    likelihood: float
    status: str = "supported"  # supported | suspected | confirmed | rejected
    evidence: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    discriminating_test: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RootCauseReport:
    defect_id: str
    description: str
    affected_files: list[str] = field(default_factory=list)
    affected_symbols: list[str] = field(default_factory=list)
    execution_path: list[str] = field(default_factory=list)
    hypotheses: list[Hypothesis] = field(default_factory=list)
    primary_hypothesis: Hypothesis | None = None
    root_cause_status: str = "unknown"  # unknown | suspected | confirmed
    reproduced: bool = False
    reproduction: dict[str, Any] | None = None
    evidence: list[str] = field(default_factory=list)
    confirmation_notes: list[str] = field(default_factory=list)
    generated_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "defect_id": self.defect_id,
            "description": self.description,
            "affected_files": self.affected_files,
            "affected_symbols": self.affected_symbols,
            "execution_path": self.execution_path,
            "hypotheses": [h.to_dict() for h in self.hypotheses],
            "primary_hypothesis": self.primary_hypothesis.to_dict() if self.primary_hypothesis else None,
            "root_cause_status": self.root_cause_status,
            "reproduced": self.reproduced,
            "reproduction": self.reproduction,
            "evidence": self.evidence,
            "confirmation_notes": self.confirmation_notes,
            "generated_at": self.generated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RootCauseReport:
        hypotheses = [Hypothesis(**item) for item in data.get("hypotheses", [])]
        primary = Hypothesis(**data["primary_hypothesis"]) if data.get("primary_hypothesis") else None
        known = {f for f in cls.__dataclass_fields__ if f not in {"hypotheses", "primary_hypothesis"}}
        report = cls(**{k: v for k, v in data.items() if k in known})
        report.hypotheses = hypotheses
        report.primary_hypothesis = primary
        return report

    def to_markdown(self) -> str:
        lines = [
            "# Root Cause Investigation",
            "",
            f"- **Defect:** `{self.defect_id}` — {self.description}",
            f"- **Status:** `{self.root_cause_status}` (reproduced: {'yes' if self.reproduced else 'no'})",
            f"- **Affected files:** {', '.join(self.affected_files) or 'not established'}",
            f"- **Affected symbols:** {', '.join(self.affected_symbols) or 'not established'}",
            "",
            "## Ranked hypotheses",
        ]
        if not self.hypotheses:
            lines.append("- No evidence-backed hypothesis could be formed; more runtime or source evidence is required.")
        for index, hypothesis in enumerate(self.hypotheses, start=1):
            lines.append(f"{index}. **[{hypothesis.status}] {hypothesis.category}** (likelihood {hypothesis.likelihood:.2f}) — {hypothesis.statement}")
            for evidence in hypothesis.evidence[:4]:
                lines.append(f"   - Evidence: {evidence}")
        if self.execution_path:
            lines += ["", "## Execution path", " → ".join(self.execution_path)]
        if self.reproduction:
            lines += ["", "## Reproduction", f"- Exit code: {self.reproduction.get('exit_code')}", f"- Observed: {self.reproduction.get('actual', '')}"]
        if self.confirmation_notes:
            lines += ["", "## Confirmation notes", *[f"- {note}" for note in self.confirmation_notes]]
        return "\n".join(lines) + "\n"


__all__ = ["Hypothesis", "RootCauseReport"]
