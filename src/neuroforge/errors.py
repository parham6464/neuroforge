"""Typed error hierarchy for NeuroForge."""

from __future__ import annotations


class NeuroForgeError(Exception):
    """Base class for all NeuroForge errors."""


class ConfigError(NeuroForgeError):
    """Invalid or missing configuration."""


class ProjectNotFoundError(NeuroForgeError):
    """No usable project directory was found."""


class PathEscapeError(NeuroForgeError):
    """A path escaped the project root."""


class PermissionRequired(NeuroForgeError):
    """The requested action needs explicit human authorization."""

    def __init__(self, action: str, target: str, risk: str, reason: str = "") -> None:
        self.action = action
        self.target = target
        self.risk = risk
        super().__init__(f"approval required for {action} on {target} (risk={risk}){': ' + reason if reason else ''}")


class PermissionDenied(NeuroForgeError):
    """The action is not allowed in the current execution policy."""


class ProviderUnavailable(NeuroForgeError):
    """No configured language-model provider is available."""


class UnsafeTestDatabaseError(NeuroForgeError):
    """NeuroForge refused to run tests against a production-looking database."""


class IndexNotBuiltError(NeuroForgeError):
    """Codebase intelligence was requested before indexing."""


class BrowserUnavailableError(NeuroForgeError):
    """Playwright or its browser binaries are not available."""
