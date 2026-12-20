"""Shared, explicit models for NeuroForge's universal technology layer."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import IntEnum
from typing import Any


class SupportLevel(IntEnum):
    """Official L1-L5 maturity scale.

    A static declaration is never proof of a level. Only the conformance suite
    may promote an adapter/capability to a verified L4 or L5 result.
    """

    L1_RECOGNITION = 1
    L2_PARSING = 2
    L3_SEMANTIC_INTELLIGENCE = 3
    L4_NATIVE_EXECUTION = 4
    L5_AUTONOMOUS_ENGINEERING = 5
    # Backwards-compatible aliases. They deliberately map onto the official scale.
    RECOGNIZED = 1
    PARSED = 2
    INDEXED = 3
    SEMANTICALLY_ANALYZED = 3
    BUILD_TESTED = 4
    RUNTIME_TESTED = 4
    REPAIR_CAPABLE = 5

    @property
    def label(self) -> str:
        return {
            1: "L1 Recognition",
            2: "L2 Parsing",
            3: "L3 Semantic Intelligence",
            4: "L4 Native Engineering Execution",
            5: "L5 Autonomous Engineering",
        }[int(self)]


class MaturityStatus:
    """Truthful status vocabulary for each capability (not an enum so JSON stays friendly)."""

    SUPPORTED = "SUPPORTED"
    PARTIAL = "PARTIAL"
    BLOCKED = "BLOCKED"
    NOT_SUPPORTED = "NOT_SUPPORTED"
    NOT_RUN = "NOT_RUN"
    ALL = (SUPPORTED, PARTIAL, BLOCKED, NOT_SUPPORTED, NOT_RUN)


@dataclass
class LanguageSpec:
    id: str
    display_name: str
    extensions: tuple[str, ...] = ()
    filenames: tuple[str, ...] = ()
    shebangs: tuple[str, ...] = ()
    category: str = "general"
    aliases: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AdapterMetadata:
    id: str
    version: str
    display_name: str
    languages: list[str] = field(default_factory=list)
    frameworks: list[str] = field(default_factory=list)
    requires: list[str] = field(default_factory=list)
    security_constraints: list[str] = field(default_factory=list)
    source: str = "builtin"


@dataclass
class AdapterCapabilities:
    """Only advertise operations that the adapter actually implements and was validated for."""

    parse: bool = False
    index: bool = False
    semantic: bool = False
    dependency_discovery: bool = False
    native_build: bool = False
    native_tests: bool = False
    runtime_inspection: bool = False
    test_generation: bool = False
    repair_categories: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def supports(self, operation: str) -> bool:
        return bool(getattr(self, operation, False))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LanguageUsage:
    language: str
    source_files: int = 0
    test_files: int = 0
    config_files: int = 0
    generated_files: int = 0
    vendor_files: int = 0
    doc_files: int = 0
    source_weight: float = 0.0
    support_level: int = int(SupportLevel.RECOGNIZED)
    parser: str = "none"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["support_label"] = SupportLevel(self.support_level).label
        return data


@dataclass
class FrameworkEvidence:
    name: str
    language: str
    confidence: str = "medium"
    source: list[str] = field(default_factory=list)
    version: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ToolCandidate:
    name: str
    kind: str
    command: list[str]
    available: bool
    source: str
    version: str | None = None
    required: bool = False
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProjectComponent:
    id: str
    path: str
    languages: list[str] = field(default_factory=list)
    manifests: list[str] = field(default_factory=list)
    frameworks: list[str] = field(default_factory=list)
    package_managers: list[str] = field(default_factory=list)
    build_systems: list[str] = field(default_factory=list)
    runtime: str | None = None
    confidence: str = "medium"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TechnologyInventory:
    root: str
    generated_at: str
    primary_language: str = "unknown"
    is_polyglot: bool = False
    languages: list[LanguageUsage] = field(default_factory=list)
    components: list[ProjectComponent] = field(default_factory=list)
    frameworks: list[FrameworkEvidence] = field(default_factory=list)
    tools: list[ToolCandidate] = field(default_factory=list)
    file_counts: dict[str, int] = field(default_factory=dict)
    generated_files: list[str] = field(default_factory=list)
    vendor_files: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    skipped_files: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "generated_at": self.generated_at,
            "primary_language": self.primary_language,
            "is_polyglot": self.is_polyglot,
            "languages": [item.to_dict() for item in self.languages],
            "components": [item.to_dict() for item in self.components],
            "frameworks": [item.to_dict() for item in self.frameworks],
            "tools": [item.to_dict() for item in self.tools],
            "file_counts": dict(self.file_counts),
            "generated_files": list(self.generated_files),
            "vendor_files": list(self.vendor_files),
            "notes": list(self.notes),
            "skipped_files": self.skipped_files,
        }

    def language(self, name: str) -> LanguageUsage | None:
        return next((item for item in self.languages if item.language == name), None)
