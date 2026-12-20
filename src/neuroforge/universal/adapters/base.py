"""Stable adapter contract for language, framework and toolchain ecosystems."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..models import AdapterCapabilities, AdapterMetadata, SupportLevel, ToolCandidate


class CapabilityNotSupported(NotImplementedError):
    """Raised when a caller asks an adapter for a capability it does not advertise."""


@dataclass
class ProjectContext:
    root: str
    files: list[str] = field(default_factory=list)
    manifests: dict[str, str] = field(default_factory=dict)
    languages: list[str] = field(default_factory=list)
    framework_evidence: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class NativeCommand:
    tool: str
    args: list[str]
    role: str
    cwd: str = "."
    required: bool = False


class LanguageAdapter:
    """Base class; subclasses override only operations they genuinely provide.

    Adapter methods never execute arbitrary project code. Native command objects
    are declarations consumed by the permission-aware check runner.
    """

    metadata: AdapterMetadata
    capabilities: AdapterCapabilities

    def __init__(self) -> None:
        if not getattr(self, "metadata", None) or not getattr(self, "capabilities", None):
            raise ValueError("adapter must define metadata and capabilities")

    # ---- optional lifecycle / discovery
    def detect_project(self, context: ProjectContext) -> float:
        return 1.0 if self.metadata.id in context.languages else 0.0

    def detect_version(self, root: str) -> str | None:
        return None

    def parse_source(self, text: str, path: str) -> Any:
        if not self.capabilities.parse:
            raise CapabilityNotSupported(f"{self.metadata.id}: parse_source")
        raise CapabilityNotSupported(f"{self.metadata.id}: parser not implemented")

    def index_symbols(self, text: str, path: str) -> list[Any]:
        if not self.capabilities.index:
            raise CapabilityNotSupported(f"{self.metadata.id}: index_symbols")
        parsed = self.parse_source(text, path)
        return list(getattr(parsed, "symbols", []))

    def discover_dependencies(self, root: str) -> list[Any]:
        if not self.capabilities.dependency_discovery:
            raise CapabilityNotSupported(f"{self.metadata.id}: discover_dependencies")
        return []

    def discover_build_system(self, context: ProjectContext) -> list[str]:
        return []

    def discover_tests(self, context: ProjectContext) -> list[str]:
        return []

    def discover_toolchains(self, context: ProjectContext) -> list[ToolCandidate]:
        return []

    def collect_diagnostics(self, output: str) -> list[dict[str, Any]]:
        return []

    def generate_regression_tests(self, defect: dict[str, Any]) -> list[str]:
        if not self.capabilities.test_generation:
            raise CapabilityNotSupported(f"{self.metadata.id}: generate_regression_tests")
        return []

    def support_level(self) -> SupportLevel:
        """Highest statically declared level; L4/L5 require conformance evidence separately."""
        caps = self.capabilities
        if caps.semantic and caps.index:
            return SupportLevel.L3_SEMANTIC_INTELLIGENCE
        if caps.parse:
            return SupportLevel.L2_PARSING
        return SupportLevel.L1_RECOGNITION

    def declared_capabilities(self) -> list[str]:
        caps = self.capabilities
        names: list[str] = []
        for key in ("parse", "index", "semantic", "dependency_discovery", "native_build", "native_tests", "runtime_inspection", "test_generation"):
            if getattr(caps, key):
                names.append(key)
        if caps.repair_categories:
            names.append("repair")
        return names
