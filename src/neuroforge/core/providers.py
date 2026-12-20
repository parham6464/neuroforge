"""Language-model provider abstraction.

NeuroForge's deterministic engines never require an LLM. When a provider is
configured (OpenAI-compatible chat-completions endpoint), agents can use it for
narrative tasks such as architecture explanation or independent review prose.
API keys are read from environment variables and never persisted or logged.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..errors import ProviderUnavailable


@dataclass
class LLMMessage:
    role: str  # system | user | assistant
    content: str


@dataclass
class LLMResponse:
    text: str
    model: str = ""
    usage: dict[str, Any] = field(default_factory=dict)


class LLMProvider(Protocol):
    name: str

    @property
    def available(self) -> bool: ...

    def complete(self, messages: list[LLMMessage], *, temperature: float = 0.2, max_tokens: int = 1200) -> LLMResponse: ...


class NullProvider:
    """Used when no provider is configured; features needing an LLM stay explicit."""

    name = "none"

    @property
    def available(self) -> bool:
        return False

    def complete(self, messages: list[LLMMessage], *, temperature: float = 0.2, max_tokens: int = 1200) -> LLMResponse:
        raise ProviderUnavailable("no LLM provider configured; deterministic engines remain available")


class OpenAICompatibleProvider:
    """Minimal OpenAI-compatible ``/chat/completions`` client using urllib."""

    def __init__(self, *, base_url: str, model: str, api_key_env: str, timeout_seconds: int = 60) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key_env = api_key_env
        self.timeout_seconds = timeout_seconds

    @property
    def name(self) -> str:
        return f"openai-compatible:{self.model}"

    @property
    def available(self) -> bool:
        return bool(self.base_url and self.model and os.environ.get(self.api_key_env))

    def complete(self, messages: list[LLMMessage], *, temperature: float = 0.2, max_tokens: int = 1200) -> LLMResponse:
        if not self.available:
            raise ProviderUnavailable(
                f"provider not ready: set base_url, model and environment variable {self.api_key_env}"
            )
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {os.environ.get(self.api_key_env, '')}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError) as exc:
            raise ProviderUnavailable(f"provider request failed: {type(exc).__name__}") from exc
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderUnavailable("provider returned an unexpected response shape") from exc
        return LLMResponse(text=text, model=data.get("model", self.model), usage=data.get("usage", {}))


def build_provider(provider_config: Any) -> LLMProvider:
    """Build the configured provider or a NullProvider; never raises for missing keys."""
    if not getattr(provider_config, "enabled", False):
        return NullProvider()
    if provider_config.kind == "openai_compatible" and provider_config.base_url and provider_config.model:
        return OpenAICompatibleProvider(
            base_url=provider_config.base_url,
            model=provider_config.model,
            api_key_env=provider_config.api_key_env,
            timeout_seconds=provider_config.timeout_seconds,
        )
    return NullProvider()
