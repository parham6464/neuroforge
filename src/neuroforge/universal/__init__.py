"""Universal, evidence-based polyglot technology discovery and adapter layer."""

from .dependencies import inventory_dependencies
from .discovery import discover_inventory
from .models import AdapterCapabilities, AdapterMetadata, LanguageSpec, SupportLevel, TechnologyInventory, ToolCandidate
from .plugins import AdapterRegistry, build_adapter_registry
from .registry import BUILTIN_LANGUAGES, DEFAULT_LANGUAGE_REGISTRY, LanguageRegistry

__all__ = [
    "AdapterCapabilities",
    "AdapterMetadata",
    "AdapterRegistry",
    "BUILTIN_LANGUAGES",
    "DEFAULT_LANGUAGE_REGISTRY",
    "LanguageRegistry",
    "LanguageSpec",
    "SupportLevel",
    "TechnologyInventory",
    "ToolCandidate",
    "build_adapter_registry",
    "discover_inventory",
    "inventory_dependencies",
]
