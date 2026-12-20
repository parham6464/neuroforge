"""Models for adaptive capability acquisition and the persistent capability registry."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from ..core.models import new_id, utc_now

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,79}$")
_VERSION_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?(?:[-+][A-Za-z0-9.-]+)?$")


class CapabilityLifecycle(str, Enum):
    CAPABILITY_GAP_DETECTED = "CAPABILITY_GAP_DETECTED"
    GAP_CLASSIFIED = "GAP_CLASSIFIED"
    ALTERNATIVES_DISCOVERED = "ALTERNATIVES_DISCOVERED"
    SOURCES_VALIDATED = "SOURCES_VALIDATED"
    IMPLEMENTATION_DESIGNED = "IMPLEMENTATION_DESIGNED"
    ISOLATED_POC_CREATED = "ISOLATED_POC_CREATED"
    CONFORMANCE_TESTS_EXECUTED = "CONFORMANCE_TESTS_EXECUTED"
    SECURITY_REVIEWED = "SECURITY_REVIEWED"
    CAPABILITY_APPROVED = "CAPABILITY_APPROVED"
    CAPABILITY_REGISTERED = "CAPABILITY_REGISTERED"
    MATURITY_REASSESSED = "MATURITY_REASSESSED"
    CAPABILITY_MONITORED = "CAPABILITY_MONITORED"


ACQUISITION_STAGES: tuple[str, ...] = tuple(stage.value for stage in CapabilityLifecycle)


class CapabilityStatus(str, Enum):
    PROPOSED = "PROPOSED"
    EXPERIMENTAL = "EXPERIMENTAL"
    VERIFIED = "VERIFIED"
    ACTIVE = "ACTIVE"
    DEGRADED = "DEGRADED"
    DEPRECATED = "DEPRECATED"
    DISABLED = "DISABLED"


class CapabilityGapCategory:
    MISSING_PARSER = "missing_parser"
    MISSING_SEMANTIC_ANALYZER = "missing_semantic_analyzer"
    MISSING_COMPILER = "missing_compiler"
    MISSING_RUNTIME = "missing_runtime"
    MISSING_TEST_RUNNER = "missing_test_runner"
    MISSING_BROWSER_AUTOMATION = "missing_browser_automation"
    MISSING_UI_INSPECTION = "missing_ui_inspection"
    MISSING_DATABASE_ADAPTER = "missing_database_adapter"
    MISSING_FRAMEWORK_INTEGRATION = "missing_framework_integration"
    MISSING_SECURITY_SCANNER = "missing_security_scanner"
    MISSING_DEPENDENCY_ANALYZER = "missing_dependency_analyzer"
    MISSING_REPAIR_STRATEGY = "missing_repair_strategy"
    MISSING_PRODUCT_DOMAIN = "missing_product_domain"
    MISSING_EXTERNAL_SERVICE = "missing_external_service"
    MISSING_OS_TOOL = "missing_os_tool"
    MISSING_PLATFORM_TESTING = "missing_platform_testing"
    ALL = (
        MISSING_PARSER, MISSING_SEMANTIC_ANALYZER, MISSING_COMPILER, MISSING_RUNTIME, MISSING_TEST_RUNNER,
        MISSING_BROWSER_AUTOMATION, MISSING_UI_INSPECTION, MISSING_DATABASE_ADAPTER, MISSING_FRAMEWORK_INTEGRATION,
        MISSING_SECURITY_SCANNER, MISSING_DEPENDENCY_ANALYZER, MISSING_REPAIR_STRATEGY, MISSING_PRODUCT_DOMAIN,
        MISSING_EXTERNAL_SERVICE, MISSING_OS_TOOL, MISSING_PLATFORM_TESTING,
    )


@dataclass
class CapabilityGap:
    gap_id: str
    category: str
    description: str
    capability_kind: str = ""
    target: str = ""
    evidence: list[str] = field(default_factory=list)
    source: str = "detected"
    required_approval: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.gap_id or not _ID_RE.match(self.gap_id):
            raise ValueError("capability gap id must contain only letters, digits, '.', '_' or '-'")
        if self.category not in CapabilityGapCategory.ALL:
            raise ValueError(f"unknown capability gap category: {self.category}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CapabilityGap:
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class CapabilityAlternative:
    name: str
    strategy: str  # reuse_native_tool | integrate_library | build_internal_adapter | compose_adapters | alternative_verification | llm_assisted
    source: str
    license: str
    maintenance: str
    compatibility: str
    security_notes: str
    trusted: bool = True
    selected: bool = False
    rationale: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CapabilityPoc:
    adapter_source: str
    conformance_source: str
    fixture_files: dict[str, str] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CapabilityRecord:
    capability_id: str
    version: str
    title: str
    description: str
    category: str
    languages: list[str]
    frameworks: list[str] = field(default_factory=list)
    supported_versions: dict[str, str] = field(default_factory=dict)
    adapter_implementation: str = ""
    dependencies: list[str] = field(default_factory=list)
    installation_requirements: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    security_classification: str = "low"
    known_limitations: list[str] = field(default_factory=list)
    conformance: dict[str, Any] = field(default_factory=dict)
    security_review: dict[str, Any] = field(default_factory=dict)
    evidence_refs: list[str] = field(default_factory=list)
    maturity_level: int = 0
    maturity: dict[str, Any] = field(default_factory=dict)
    status: str = CapabilityStatus.PROPOSED.value
    last_verification: str | None = None
    compatibility_status: str = "unverified"
    failure_history: list[dict[str, Any]] = field(default_factory=list)
    installed_files: list[str] = field(default_factory=list)
    adapter_sha256: str = ""
    acquisition_id: str = ""
    source: str = "builtin"
    alternatives: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if not _ID_RE.match(self.capability_id):
            raise ValueError(f"unsafe capability id: {self.capability_id!r}")
        if not _VERSION_RE.match(self.version):
            raise ValueError(f"invalid capability version: {self.version!r}")
        if not self.title.strip():
            raise ValueError("capability title is required")
        if self.status not in {item.value for item in CapabilityStatus}:
            raise ValueError(f"unknown capability status: {self.status}")
        if not 0 <= int(self.maturity_level) <= 5:
            raise ValueError("maturity_level must be between 0 and 5")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CapabilityRecord:
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class AcquisitionRun:
    gap: CapabilityGap
    acquisition_id: str = field(default_factory=lambda: new_id("acq"))
    version: str = "1.0.0"
    status: str = "created"
    lifecycle: list[dict[str, Any]] = field(default_factory=list)
    alternatives: list[dict[str, Any]] = field(default_factory=list)
    implementation_design: dict[str, Any] = field(default_factory=dict)
    conformance: dict[str, Any] | None = None
    security_review: dict[str, Any] | None = None
    installation_plan: dict[str, Any] | None = None
    registry_record: dict[str, Any] | None = None
    installed_files: list[str] = field(default_factory=list)
    backup_file: str = ""
    summary: str = ""
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def add_stage(self, stage: CapabilityLifecycle | str, status: str, *, evidence: list[str] | None = None, details: dict[str, Any] | None = None) -> None:
        value = stage.value if isinstance(stage, CapabilityLifecycle) else str(stage)
        self.lifecycle.append({"stage": value, "status": status, "at": utc_now(), "evidence": list(evidence or []), "details": dict(details or {})})
        self.updated_at = utc_now()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AcquisitionRun:
        known = {f for f in cls.__dataclass_fields__ if f != "gap"}
        return cls(gap=CapabilityGap.from_dict(data["gap"]), **{k: v for k, v in data.items() if k in known})


__all__ = [
    "ACQUISITION_STAGES",
    "AcquisitionRun",
    "CapabilityAlternative",
    "CapabilityGap",
    "CapabilityGapCategory",
    "CapabilityLifecycle",
    "CapabilityPoc",
    "CapabilityRecord",
    "CapabilityStatus",
]
