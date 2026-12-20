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


class ProviderError(ProviderUnavailable):
    """Normalized provider failure. Never carries API keys or raw headers."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "",
        category: str = "provider_error",
        status: int | None = None,
        retryable: bool = False,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.category = category
        self.status = status
        self.retryable = retryable
        self.retry_after = retry_after

    def to_dict(self) -> dict:
        return {
            "provider": self.provider,
            "category": self.category,
            "status": self.status,
            "retryable": self.retryable,
            "message": str(self),
        }


class ProviderAuthError(ProviderError):
    def __init__(self, message: str, **kwargs) -> None:
        kwargs.setdefault("category", "auth")
        super().__init__(message, **kwargs)


class ProviderRateLimitError(ProviderError):
    def __init__(self, message: str, **kwargs) -> None:
        kwargs.setdefault("category", "rate_limit")
        kwargs.setdefault("retryable", True)
        super().__init__(message, **kwargs)


class ProviderTimeoutError(ProviderError):
    def __init__(self, message: str, **kwargs) -> None:
        kwargs.setdefault("category", "timeout")
        kwargs.setdefault("retryable", True)
        super().__init__(message, **kwargs)


class ProviderRequestError(ProviderError):
    def __init__(self, message: str, **kwargs) -> None:
        kwargs.setdefault("category", "invalid_request")
        kwargs.setdefault("retryable", False)
        super().__init__(message, **kwargs)


class ProviderServerError(ProviderError):
    def __init__(self, message: str, **kwargs) -> None:
        kwargs.setdefault("category", "server_error")
        kwargs.setdefault("retryable", True)
        super().__init__(message, **kwargs)


class ProviderResponseError(ProviderError):
    def __init__(self, message: str, **kwargs) -> None:
        kwargs.setdefault("category", "invalid_response")
        kwargs.setdefault("retryable", False)
        super().__init__(message, **kwargs)


class UnsafeTestDatabaseError(NeuroForgeError):
    """NeuroForge refused to run tests against a production-looking database."""


class IndexNotBuiltError(NeuroForgeError):
    """Codebase intelligence was requested before indexing."""


class BrowserUnavailableError(NeuroForgeError):
    """Playwright or its browser binaries are not available."""


class DatabaseAdapterUnavailable(NeuroForgeError):
    """Optional PostgreSQL driver or container runtime is not available."""
