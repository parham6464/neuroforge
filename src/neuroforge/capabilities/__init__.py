"""Adaptive capability acquisition, registry and feedback loop."""

from .acquisition import CapabilityAcquisitionEngine, CapabilityUnavailable
from .catalog import CapabilityCatalog
from .feedback import CapabilityFeedbackLoop
from .models import (
    ACQUISITION_STAGES,
    AcquisitionRun,
    CapabilityAlternative,
    CapabilityGap,
    CapabilityGapCategory,
    CapabilityLifecycle,
    CapabilityPoc,
    CapabilityRecord,
    CapabilityStatus,
)
from .registry import CapabilityRegistry

__all__ = [
    "ACQUISITION_STAGES",
    "AcquisitionRun",
    "CapabilityAcquisitionEngine",
    "CapabilityAlternative",
    "CapabilityCatalog",
    "CapabilityFeedbackLoop",
    "CapabilityGap",
    "CapabilityGapCategory",
    "CapabilityLifecycle",
    "CapabilityPoc",
    "CapabilityRecord",
    "CapabilityRegistry",
    "CapabilityStatus",
    "CapabilityUnavailable",
]
