"""Bounded, semantic, transactional repair engine and pluggable v0.4 strategies."""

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
from .strategies import (
    CrossLayerContractStrategy,
    LegacyProviderStrategy,
    PythonKeywordArgumentStrategy,
    PythonMissingImportStrategy,
    RepairStrategy,
    StrategyMetadata,
    StrategyRegistry,
    UIStyleOverflowStrategy,
    build_strategy_registry,
    default_repair_strategies,
)

__all__ = [
    "CrossLayerContractStrategy",
    "DependencyPinRepairProvider",
    "EncodingRepairProvider",
    "FileChange",
    "JsonFormattingRepairProvider",
    "LegacyProviderStrategy",
    "PythonKeywordArgumentStrategy",
    "PythonMissingImportStrategy",
    "PythonUnusedImportProvider",
    "RepairAttempt",
    "RepairCandidate",
    "RepairContext",
    "RepairDiagnostic",
    "RepairEngine",
    "RepairProvider",
    "RepairRequest",
    "RepairResult",
    "RepairStrategy",
    "StrategyMetadata",
    "StrategyRegistry",
    "UIStyleOverflowStrategy",
    "build_strategy_registry",
    "default_repair_providers",
    "default_repair_strategies",
    "review_repair_diff",
]
