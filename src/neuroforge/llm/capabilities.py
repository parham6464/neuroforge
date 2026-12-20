"""Provider capability registry, task routing, fallback and structured output validation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .tools import SchemaValidationError, validate_json


@dataclass
class ProviderCapabilities:
    provider_id: str
    tool_calling: bool = False
    structured_output: bool = False
    streaming: bool = False
    multimodal: bool = False
    parallel_calls: bool = False
    reasoning: bool = False
    context_window: int = 8000
    cost_tier: str = "unknown"  # free | paid | unknown
    local: bool = False
    available: bool = True
    notes: list[str] = field(default_factory=list)

    def supports(self, capability: str) -> bool:
        return bool(getattr(self, capability, False))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ProviderCapabilityRouter:
    def __init__(self) -> None:
        self._providers: dict[str, ProviderCapabilities] = {}

    def register(self, capabilities: ProviderCapabilities, *, replace: bool = False) -> None:
        if capabilities.provider_id in self._providers and not replace:
            raise ValueError(f"provider already registered: {capabilities.provider_id}")
        self._providers[capabilities.provider_id] = capabilities

    def all(self) -> list[ProviderCapabilities]:
        return list(self._providers.values())

    def select(
        self,
        *,
        task_kind: str,
        require: dict[str, Any] | None = None,
        prefer_local: bool = True,
        allow_paid: bool = True,
        prefer_reasoning: bool = False,
        min_context: int = 0,
    ) -> dict[str, Any]:
        requirements = dict(require or {})
        needed_bool = [k for k, v in requirements.items() if isinstance(v, bool) and v]
        needed_context = max(int(requirements.get("context_window") or 0), int(min_context or 0))
        compatible: list[ProviderCapabilities] = []
        missing_by_provider: dict[str, list[str]] = {}
        for provider in self._providers.values():
            if not provider.available:
                continue
            missing = [cap for cap in needed_bool if not provider.supports(cap)]
            if provider.context_window < needed_context:
                missing.append(f"context_window>={needed_context}")
            if provider.cost_tier == "paid" and not allow_paid:
                missing.append("paid_not_allowed")
            if missing:
                missing_by_provider[provider.provider_id] = missing
                continue
            compatible.append(provider)
        if not compatible:
            all_needed = [*needed_bool]
            if needed_context:
                all_needed.append(f"context_window>={needed_context}")
            return {
                "task_kind": task_kind,
                "status": "no_compatible_provider",
                "selected": None,
                "fallbacks": [],
                "capabilities": {},
                "missing_capabilities": sorted(set(all_needed)) if all_needed else [],
                "requirements": requirements,
                "notes": ["No provider advertises all required capabilities; do not silently downgrade the task."],
                "candidate_errors": missing_by_provider,
            }

        def rank(provider: ProviderCapabilities) -> tuple[Any, ...]:
            return (
                0 if (prefer_local and provider.local) else 1,
                0 if (prefer_reasoning and provider.reasoning) else 1,
                0 if provider.cost_tier == "free" else 1 if provider.cost_tier == "unknown" else 2,
                -provider.context_window,
                provider.provider_id,
            )

        compatible.sort(key=rank)
        selected = compatible[0]
        fallbacks = [p.provider_id for p in compatible[1:]]
        return {
            "task_kind": task_kind,
            "status": "selected",
            "selected": selected.provider_id,
            "fallbacks": fallbacks,
            "capabilities": selected.to_dict(),
            "requirements": requirements,
            "notes": ["Routing uses declared, discoverable capabilities; model confidence is never proof of correctness.", "Fallback providers must still satisfy the same structured-output/tool requirements."],
            "candidate_errors": missing_by_provider,
        }

    @staticmethod
    def validate_structured_output(text: str, schema: dict[str, Any]) -> dict[str, Any]:
        import json

        try:
            data = json.loads(text)
        except ValueError as exc:
            return {"valid": False, "error": f"invalid JSON: {exc}", "data": None}
        try:
            validate_json(data, schema)
        except SchemaValidationError as exc:
            return {"valid": False, "error": str(exc), "data": data}
        return {"valid": True, "error": "", "data": data}


__all__ = ["ProviderCapabilities", "ProviderCapabilityRouter"]
