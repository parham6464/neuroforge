"""Deep Discovery & Research Intelligence."""

from .engine import DeepResearchEngine
from .models import (
    POLICIES,
    EvidenceClass,
    ExperimentRecord,
    ResearchBudget,
    ResearchPolicy,
    ResearchProfile,
    ResearchReport,
    ResearchTask,
    SourceRecord,
)
from .providers import (
    ArxivProvider,
    GitHubRepositoryProvider,
    OfficialDocsProvider,
    ResearchProvider,
    build_default_research_providers,
)

__all__ = [
    "ArxivProvider",
    "DeepResearchEngine",
    "EvidenceClass",
    "ExperimentRecord",
    "GitHubRepositoryProvider",
    "OfficialDocsProvider",
    "POLICIES",
    "ResearchBudget",
    "ResearchPolicy",
    "ResearchProfile",
    "ResearchProvider",
    "ResearchReport",
    "ResearchTask",
    "SourceRecord",
    "build_default_research_providers",
]
