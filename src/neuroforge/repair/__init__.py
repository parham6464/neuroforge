"""Bounded, semantic, transactional repair engine."""

from .engine import RepairAttempt, RepairEngine, RepairResult, review_repair_diff
from .models import FileChange, RepairCandidate, RepairContext, RepairDiagnostic, RepairRequest
from .providers import (
    DependencyPinRepairProvider,
    EncodingRepairProvider,
    JsonFormattingRepairProvider,
    PythonUnusedImportProvider,
    RepairProvider,
    default_repair_providers,
)

__all__ = [
    "DependencyPinRepairProvider",
    "EncodingRepairProvider",
    "FileChange",
    "JsonFormattingRepairProvider",
    "PythonUnusedImportProvider",
    "RepairAttempt",
    "RepairCandidate",
    "RepairContext",
    "RepairDiagnostic",
    "RepairEngine",
    "RepairProvider",
    "RepairRequest",
    "RepairResult",
    "default_repair_providers",
    "review_repair_diff",
]
