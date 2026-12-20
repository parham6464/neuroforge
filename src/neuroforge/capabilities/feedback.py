"""Capability feedback loop: turn failed missions into controlled learning without blind retries."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..core.models import new_id, utc_now
from ..workspace import safe_slug
from .acquisition import CapabilityAcquisitionEngine
from .models import CapabilityGap, CapabilityGapCategory


class CapabilityFeedbackLoop:
    def __init__(self, project_root: str | Path, *, state_dir: str | Path | None = None, engine: CapabilityAcquisitionEngine | None = None) -> None:
        self.root = Path(project_root).expanduser().resolve()
        self.state_dir = Path(state_dir) if state_dir else self.root / ".neuroforge"
        self.path = self.state_dir / "capabilities" / "feedback.json"
        self.engine = engine or CapabilityAcquisitionEngine(self.root, state_dir=self.state_dir)
        self._data: dict[str, Any] = {"schema_version": 1, "failures": [], "attempts": []}
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("schema_version") == 1:
            self._data = {"schema_version": 1, "failures": list(data.get("failures", [])), "attempts": list(data.get("attempts", []))}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    @staticmethod
    def _infer_gap(gap_id: str | None, request: str, failure_reason: str, evidence: list[str]) -> CapabilityGap:
        text = f"{gap_id or ''} {request} {failure_reason} {' '.join(evidence)}".lower()
        if gap_id and gap_id.startswith("parser."):
            target = gap_id.split(".", 1)[1]
            return CapabilityGap(gap_id=gap_id, category=CapabilityGapCategory.MISSING_PARSER, description=failure_reason, capability_kind="parser", target=target, evidence=evidence, source="mission_feedback")
        if "toml" in text:
            return CapabilityGap(gap_id="parser.toml", category=CapabilityGapCategory.MISSING_PARSER, description=failure_reason, capability_kind="parser", target="toml", evidence=evidence, source="mission_feedback")
        if "yaml" in text or "yml" in text:
            return CapabilityGap(gap_id="parser.yaml", category=CapabilityGapCategory.MISSING_PARSER, description=failure_reason, capability_kind="parser", target="yaml", evidence=evidence, source="mission_feedback")
        if any(token in text for token in ("cargo", "rust toolchain", "compiler not found", "runtime not available", "tool not found", "executable not found")):
            target = "runtime"
            for token in ("cargo", "rust", "go", "dotnet", "java", "swift", "dart", "flutter"):
                if token in text:
                    target = token
                    break
            return CapabilityGap(gap_id=f"runtime.{target}", category=CapabilityGapCategory.MISSING_RUNTIME, description=failure_reason, capability_kind="runtime", target=target, evidence=evidence, source="mission_feedback", required_approval=True)
        slug = safe_slug(gap_id or "missing-capability", 40)
        return CapabilityGap(gap_id=f"gap.{slug}" if not slug.startswith("gap.") else slug, category=CapabilityGapCategory.MISSING_REPAIR_STRATEGY, description=failure_reason, capability_kind="repair_strategy", target="", evidence=evidence, source="mission_feedback")

    def record_failure(
        self,
        *,
        mission_id: str,
        request: str,
        failure_reason: str,
        evidence: list[str] | None = None,
        gap_id: str | None = None,
    ) -> CapabilityGap:
        gap = self._infer_gap(gap_id, request, failure_reason, list(evidence or []))
        self._data["failures"].append(
            {
                "id": new_id("gap"),
                "mission_id": mission_id,
                "request": request[:500],
                "failure_reason": failure_reason[:800],
                "evidence": list(evidence or [])[:10],
                "gap": gap.to_dict(),
                "at": utc_now(),
            }
        )
        self._save()
        return gap

    def attempts_for(self, gap_id: str) -> int:
        return sum(1 for item in self._data["attempts"] if item.get("gap_id") == gap_id)

    def recover(self, gap: CapabilityGap, *, approve: bool = False) -> dict[str, Any]:
        previous = [item for item in self._data["attempts"] if item.get("gap_id") == gap.gap_id]
        if previous:
            last = previous[-1]
            reason = "Capability acquisition was already attempted for this unchanged gap; refusing blind retry."
            if last.get("acquired"):
                reason = f"Capability {last.get('capability_id')} was already acquired for this gap; retrying unchanged failure is not justified."
            record = {"gap_id": gap.gap_id, "acquired": False, "retry_allowed": False, "capability_id": None, "reason": reason, "at": utc_now()}
            self._data["attempts"].append(record)
            self._save()
            return record
        run = self.engine.acquire(gap, approve=approve, activate=True)
        acquired = run.status in {"active", "verified"} and run.registry_record is not None
        retry_allowed = bool(acquired)
        reason = (
            f"New capability {gap.gap_id} passed conformance and was registered; one retry is justified."
            if acquired
            else f"Acquisition ended with status '{run.status}'; no materially new capability is available, so the mission is not retried unchanged."
        )
        record = {
            "gap_id": gap.gap_id,
            "acquisition_id": run.acquisition_id,
            "acquired": acquired,
            "retry_allowed": retry_allowed,
            "capability_id": gap.gap_id if acquired else None,
            "status": run.status,
            "reason": reason,
            "at": utc_now(),
        }
        self._data["attempts"].append(record)
        self._save()
        return record

    def status(self) -> dict[str, Any]:
        return {
            "failures": len(self._data["failures"]),
            "attempts": len(self._data["attempts"]),
            "acquired": [item for item in self._data["attempts"] if item.get("acquired")],
            "path": str(self.path),
        }


__all__ = ["CapabilityFeedbackLoop"]
