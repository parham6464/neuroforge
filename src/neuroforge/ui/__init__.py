"""First-class browser and UI engineering subsystem."""

from .browser_engine import BrowserEngineeringEngine, JourneyResult, UIAuditResult, UIIssue
from .repair import UIRepairResult, UIRepairService

__all__ = [
    "BrowserEngineeringEngine",
    "JourneyResult",
    "UIAuditResult",
    "UIIssue",
    "UIRepairResult",
    "UIRepairService",
]
