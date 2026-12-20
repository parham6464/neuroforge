"""Models for bounded, transactional, evidence-backed repairs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ..core.models import RiskLevel


@dataclass
class RepairDiagnostic:
    source: str
    code: str
    message: str
    file: str | None = None
    line: int | None = None
    column: int | None = None
    severity: str = "error"
    raw: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FileChange:
    path: str
    new_content: str
    reason: str
    encoding: str = "utf-8"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RepairCandidate:
    id: str
    title: str
    category: str
    root_cause: str
    rationale: str
    operations: list[FileChange]
    confidence: float
    risk: str = RiskLevel.LOW.value
    expected_effect: str = ""
    alternatives: list[str] = field(default_factory=list)
    requires_approval: bool = False
    requires_verification_commands: bool = False
    provider: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RepairContext:
    root: str
    target_files: list[str] = field(default_factory=list)
    diagnostics: list[RepairDiagnostic] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RepairRequest:
    category: str
    description: str
    defect_id: str = ""
    diagnostics: list[RepairDiagnostic] = field(default_factory=list)
    target_files: list[str] = field(default_factory=list)
    expected_behavior: str = ""
    protected_files: list[str] = field(default_factory=list)
    output_excerpt: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "diagnostics": [d.to_dict() for d in self.diagnostics],
        }
