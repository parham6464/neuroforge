"""Built-in language adapters and shared adapter contract."""

from .base import CapabilityNotSupported, LanguageAdapter, NativeCommand, ProjectContext
from .builtins import get_builtin_adapters

__all__ = ["CapabilityNotSupported", "LanguageAdapter", "NativeCommand", "ProjectContext", "get_builtin_adapters"]
