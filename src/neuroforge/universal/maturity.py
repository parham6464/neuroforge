"""Official L1-L5 support maturity reporting, separated by capability and evidence."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .models import MaturityStatus, SupportLevel
from .plugins import AdapterRegistry


@dataclass
class CapabilityMaturity:
    capability: str
    level: int  # 0 means unsupported / no evidence
    level_name: str
    status: str
    evidence: list[str] = field(default_factory=list)
    toolchain_version: str | None = None
    tested_version: str | None = None
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AdapterMaturity:
    adapter_id: str
    display_name: str
    declared_version: str
    level: int
    level_name: str
    status: str
    capabilities: list[CapabilityMaturity] = field(default_factory=list)
    toolchain_versions: dict[str, str | None] = field(default_factory=dict)
    tested_versions: dict[str, str | None] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def capability(self, name: str) -> CapabilityMaturity | None:
        return next((item for item in self.capabilities if item.capability == name), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter_id": self.adapter_id,
            "display_name": self.display_name,
            "declared_version": self.declared_version,
            "level": self.level,
            "level_name": self.level_name,
            "status": self.status,
            "capabilities": [item.to_dict() for item in self.capabilities],
            "toolchain_versions": dict(self.toolchain_versions),
            "tested_versions": dict(self.tested_versions),
            "notes": list(self.notes),
        }


def _level_name(level: int) -> str:
    if level <= 0:
        return "Not supported"
    return SupportLevel(level).label


def build_maturity(adapter_id: str, checks: list[dict[str, Any]], *, declared_version: str, display_name: str, notes: list[str] | None = None) -> AdapterMaturity:
    """Turn conformance check records into official per-capability maturity."""
    by_cap: dict[str, list[dict[str, Any]]] = {}
    for check in checks:
        by_cap.setdefault(str(check["capability"]), []).append(check)
    capability_rows: list[CapabilityMaturity] = []
    definitions = (
        ("recognition", 1, "Recognition"),
        ("parsing", 2, "Parsing"),
        ("semantic", 3, "Semantic Intelligence"),
        ("native_execution", 4, "Native Engineering Execution"),
        ("autonomous_engineering", 5, "Autonomous Engineering"),
    )
    for capability, level, _label in definitions:
        items = by_cap.get(capability, [])
        if not items:
            capability_rows.append(CapabilityMaturity(capability, 0, "Not supported", MaturityStatus.NOT_SUPPORTED, notes="no declared capability or conformance check"))
            continue
        if all(item.get("status") == MaturityStatus.SUPPORTED for item in items):
            status = MaturityStatus.SUPPORTED
        elif any(item.get("status") in {MaturityStatus.SUPPORTED, MaturityStatus.PARTIAL} for item in items):
            status = MaturityStatus.PARTIAL
        elif any(item.get("status") == MaturityStatus.BLOCKED for item in items):
            status = MaturityStatus.BLOCKED
        elif any(item.get("status") == MaturityStatus.NOT_RUN for item in items):
            status = MaturityStatus.NOT_RUN
        else:
            status = MaturityStatus.NOT_SUPPORTED
        evidence = [str(ev) for item in items for ev in item.get("evidence", [])]
        declared = any(item.get("declared") for item in items)
        capability_rows.append(
            CapabilityMaturity(
                capability=capability,
                level=level if declared and status != MaturityStatus.NOT_SUPPORTED else 0,
                level_name=_level_name(level if declared and status != MaturityStatus.NOT_SUPPORTED else 0),
                status=status,
                evidence=evidence,
                toolchain_version=next((str(item["toolchain_version"]) for item in items if item.get("toolchain_version")), None),
                tested_version=next((str(item["tested_version"]) for item in items if item.get("tested_version")), None),
                notes="; ".join(sorted({str(item.get("note", "")) for item in items if item.get("note")})),
            )
        )
    highest = 0
    for row in capability_rows:
        if row.status == MaturityStatus.SUPPORTED:
            highest = max(highest, row.level)
    recognition = capability_rows[0].status if capability_rows else MaturityStatus.NOT_SUPPORTED
    if highest >= 1:
        overall = MaturityStatus.PARTIAL if any(row.level > highest and row.status not in {MaturityStatus.NOT_SUPPORTED} for row in capability_rows) else MaturityStatus.SUPPORTED
    elif recognition in {MaturityStatus.BLOCKED, MaturityStatus.NOT_RUN}:
        overall = recognition
    else:
        overall = MaturityStatus.NOT_SUPPORTED
    return AdapterMaturity(
        adapter_id=adapter_id,
        display_name=display_name,
        declared_version=declared_version,
        level=highest,
        level_name=_level_name(highest),
        status=overall,
        capabilities=capability_rows,
        toolchain_versions={row.capability: row.toolchain_version for row in capability_rows if row.toolchain_version},
        tested_versions={row.capability: row.tested_version for row in capability_rows if row.tested_version},
        notes=list(notes or []),
    )


def library_maturity(registry: AdapterRegistry) -> list[dict[str, Any]]:
    """Return declared (not conformance-promoted) levels; call conformance for verified L4/L5."""
    rows = []
    for row in registry.metadata():
        rows.append(
            {
                "adapter_id": row["id"],
                "display_name": row["display_name"],
                "declared_version": row["version"],
                "declared_level": row["support_level"],
                "declared_level_name": row["support_label"],
                "status": "DECLARED_NOT_CONFORMANCE_TESTED",
                "semantic": row["capabilities"]["semantic"],
                "native_declared": bool(row["capabilities"]["native_build"] or row["capabilities"]["native_tests"]),
                "repair_categories": row["capabilities"]["repair_categories"],
            }
        )
    return rows


__all__ = ["AdapterMaturity", "CapabilityMaturity", "MaturityStatus", "SupportLevel", "build_maturity", "library_maturity"]
