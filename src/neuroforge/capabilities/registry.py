"""Persistent, versioned capability registry with lifecycle and rollback support."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from ..core.models import utc_now
from .models import CapabilityRecord, CapabilityStatus

SCHEMA_VERSION = 1


class CapabilityRegistry:
    def __init__(self, state_dir: str | Path) -> None:
        self.state_dir = Path(state_dir).expanduser().resolve()
        self.capabilities_dir = self.state_dir / "capabilities"
        self.path = self.capabilities_dir / "registry.json"
        self._data: dict[str, Any] = {"schema_version": SCHEMA_VERSION, "updated_at": utc_now(), "capabilities": {}}
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION or not isinstance(data.get("capabilities"), dict):
            raise ValueError(f"unsupported or malformed capability registry: {self.path}")
        self._data = data

    def _save(self) -> None:
        self.capabilities_dir.mkdir(parents=True, exist_ok=True)
        self._data["updated_at"] = utc_now()
        payload = json.dumps(self._data, indent=2, ensure_ascii=False) + "\n"
        fd, temp_name = tempfile.mkstemp(prefix=".nf-registry-", dir=str(self.capabilities_dir))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def snapshot(self) -> dict[str, Any]:
        return copy.deepcopy(self._data)

    def restore(self, snapshot: dict[str, Any]) -> None:
        if snapshot.get("schema_version") != SCHEMA_VERSION or not isinstance(snapshot.get("capabilities"), dict):
            raise ValueError("invalid registry snapshot")
        self._data = copy.deepcopy(snapshot)
        self._save()

    def _versions(self, capability_id: str) -> dict[str, dict[str, Any]]:
        return self._data["capabilities"].setdefault(capability_id, {})

    def register(self, record: CapabilityRecord, *, replace: bool = False, activate: bool = False) -> CapabilityRecord:
        if activate and (record.status != CapabilityStatus.VERIFIED.value or not self._verified_evidence(record)):
            raise ValueError("cannot activate a capability before it is VERIFIED with passed conformance and approved security review")
        versions = self._versions(record.capability_id)
        if record.version in versions and not replace:
            raise ValueError(f"capability already registered: {record.capability_id}@{record.version}")
        if activate:
            record.status = CapabilityStatus.ACTIVE.value
            record.last_verification = utc_now()
        record.updated_at = utc_now()
        versions[record.version] = record.to_dict()
        self._save()
        return record

    @staticmethod
    def _verified_evidence(record: CapabilityRecord) -> bool:
        return bool(record.conformance.get("passed") is True and record.security_review.get("approved") is True)

    def get(self, capability_id: str, version: str) -> CapabilityRecord | None:
        data = self._data["capabilities"].get(capability_id, {}).get(version)
        return CapabilityRecord.from_dict(data) if isinstance(data, dict) else None

    def list_all(self, *, status: str | None = None) -> list[CapabilityRecord]:
        records: list[CapabilityRecord] = []
        for _capability_id, versions in sorted(self._data["capabilities"].items()):
            for version in sorted(versions):
                record = CapabilityRecord.from_dict(versions[version])
                if status is None or record.status == status:
                    records.append(record)
        return records

    def find_active(self, capability_id: str) -> CapabilityRecord | None:
        active = [r for r in self.list_all(status=CapabilityStatus.ACTIVE.value) if r.capability_id == capability_id]
        return sorted(active, key=lambda r: r.last_verification or "", reverse=True)[0] if active else None

    def _update(self, capability_id: str, version: str, **changes: Any) -> CapabilityRecord:
        record = self.get(capability_id, version)
        if record is None:
            raise KeyError(f"unknown capability: {capability_id}@{version}")
        for key, value in changes.items():
            if not hasattr(record, key):
                raise AttributeError(f"unknown capability field: {key}")
            setattr(record, key, value)
        record.updated_at = utc_now()
        self._data["capabilities"][capability_id][version] = record.to_dict()
        self._save()
        return record

    def mark_verified(
        self,
        capability_id: str,
        version: str,
        *,
        conformance: dict[str, Any],
        security_review: dict[str, Any],
        maturity_level: int,
        evidence_refs: list[str] | None = None,
        adapter_sha256: str | None = None,
        installed_files: list[str] | None = None,
        limitations: list[str] | None = None,
        maturity: dict[str, Any] | None = None,
    ) -> CapabilityRecord:
        if conformance.get("passed") is not True or security_review.get("approved") is not True:
            raise ValueError("capability verification requires passed conformance and approved security review")
        changes: dict[str, Any] = {
            "status": CapabilityStatus.VERIFIED.value,
            "conformance": conformance,
            "security_review": security_review,
            "maturity_level": int(maturity_level),
            "last_verification": utc_now(),
            "compatibility_status": "compatible",
        }
        if evidence_refs is not None:
            changes["evidence_refs"] = list(evidence_refs)
        if adapter_sha256 is not None:
            changes["adapter_sha256"] = adapter_sha256
        if installed_files is not None:
            changes["installed_files"] = list(installed_files)
        if limitations is not None:
            changes["known_limitations"] = list(limitations)
        if maturity is not None:
            changes["maturity"] = maturity
        return self._update(capability_id, version, **changes)

    def activate(self, capability_id: str, version: str) -> CapabilityRecord:
        record = self.get(capability_id, version)
        if record is None:
            raise KeyError(f"unknown capability: {capability_id}@{version}")
        if record.status != CapabilityStatus.VERIFIED.value:
            raise ValueError("capability must be VERIFIED before activation")
        if not self._verified_evidence(record):
            raise ValueError("cannot activate without passed conformance and approved security review")
        return self._update(capability_id, version, status=CapabilityStatus.ACTIVE.value, last_verification=utc_now(), compatibility_status="compatible")

    def disable(self, capability_id: str, version: str, *, reason: str = "disabled") -> CapabilityRecord:
        record = self.get(capability_id, version)
        if record is None:
            raise KeyError(f"unknown capability: {capability_id}@{version}")
        history = [*record.failure_history, {"at": utc_now(), "reason": reason, "action": "disable"}]
        return self._update(capability_id, version, status=CapabilityStatus.DISABLED.value, failure_history=history, compatibility_status="disabled")

    def degrade(self, capability_id: str, version: str, *, reason: str) -> CapabilityRecord:
        record = self.get(capability_id, version)
        if record is None:
            raise KeyError(f"unknown capability: {capability_id}@{version}")
        history = [*record.failure_history, {"at": utc_now(), "reason": reason, "action": "degrade"}]
        return self._update(capability_id, version, status=CapabilityStatus.DEGRADED.value, failure_history=history, compatibility_status="degraded")

    def deprecate(self, capability_id: str, version: str, *, reason: str = "deprecated") -> CapabilityRecord:
        record = self.get(capability_id, version)
        if record is None:
            raise KeyError(f"unknown capability: {capability_id}@{version}")
        history = [*record.failure_history, {"at": utc_now(), "reason": reason, "action": "deprecate"}]
        return self._update(capability_id, version, status=CapabilityStatus.DEPRECATED.value, failure_history=history, compatibility_status="deprecated")

    def enable(self, capability_id: str, version: str) -> CapabilityRecord:
        record = self.get(capability_id, version)
        if record is None:
            raise KeyError(f"unknown capability: {capability_id}@{version}")
        if not self._verified_evidence(record):
            raise ValueError("cannot enable without verified evidence")
        return self._update(capability_id, version, status=CapabilityStatus.ACTIVE.value, last_verification=utc_now(), compatibility_status="compatible")

    def remove(self, capability_id: str, version: str) -> bool:
        versions = self._data["capabilities"].get(capability_id)
        if not versions or version not in versions:
            return False
        versions.pop(version)
        if not versions:
            self._data["capabilities"].pop(capability_id, None)
        self._save()
        return True


__all__ = ["CapabilityRegistry", "SCHEMA_VERSION"]
