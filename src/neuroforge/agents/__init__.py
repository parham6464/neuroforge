"""Role-based agents, independent review and self-correction."""

from .review import IndependentReviewer, ReviewResult
from .roles import ROLES, AgentRole, get_role, list_roles
from .self_correct import Attempt, CorrectionDecision, FailureCategory, SelfCorrectionEngine

__all__ = [
    "ROLES",
    "AgentRole",
    "Attempt",
    "CorrectionDecision",
    "FailureCategory",
    "IndependentReviewer",
    "ReviewResult",
    "SelfCorrectionEngine",
    "get_role",
    "list_roles",
]
