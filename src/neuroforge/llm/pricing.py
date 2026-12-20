"""Cost estimation from explicit, dated, user-configured price tables.

No live provider prices are invented or fetched here. A cost is returned only
when a matching price entry exists and names its source and retrieval date.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .types import CostEstimate, TokenUsage


@dataclass
class PriceEntry:
    model: str
    input_per_million: float
    output_per_million: float
    currency: str = "USD"
    cached_input_per_million: float | None = None
    provider: str = "*"
    source: str = ""
    retrieved_at: str = ""
    notes: str = ""
    configured: bool = True

    def validate(self) -> PriceEntry:
        if not self.model.strip():
            raise ValueError("price entry needs a model name or '*' wildcard")
        if self.input_per_million < 0 or self.output_per_million < 0:
            raise ValueError("token prices cannot be negative")
        if self.cached_input_per_million is not None and self.cached_input_per_million < 0:
            raise ValueError("cached input price cannot be negative")
        if not self.source.strip() or not self.retrieved_at.strip():
            raise ValueError("price entries must name a source and retrieval date; no invented prices")
        return self

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PriceBook:
    entries: list[PriceEntry] = field(default_factory=list)

    @classmethod
    def from_config(cls, raw: Any) -> PriceBook:
        if not raw:
            return cls()
        if isinstance(raw, dict):
            raw_items = [raw]
        elif isinstance(raw, list):
            raw_items = raw
        else:
            raise ValueError("pricing configuration must be an object or list of objects")
        entries: list[PriceEntry] = []
        for item in raw_items:
            if not isinstance(item, dict):
                raise ValueError("each pricing entry must be an object")
            known = set(PriceEntry.__dataclass_fields__)
            data = {k: v for k, v in item.items() if k in known and k != "configured"}
            entry = PriceEntry(**data)
            entry.configured = True
            entries.append(entry.validate())
        return cls(entries=entries)

    def find(self, provider: str, model: str) -> PriceEntry | None:
        provider_l, model_l = provider.lower(), model.lower()
        exact = [
            entry
            for entry in self.entries
            if entry.model.lower() == model_l and entry.provider.lower() in {provider_l, "*"}
        ]
        if exact:
            return sorted(exact, key=lambda e: e.provider.lower() == "*")[0]
        wildcard = [entry for entry in self.entries if entry.model == "*" and entry.provider.lower() in {provider_l, "*"}]
        if wildcard:
            return sorted(wildcard, key=lambda e: e.provider.lower() == "*")[0]
        return None

    def estimate(self, provider: str, model: str, usage: TokenUsage) -> tuple[CostEstimate | None, str]:
        entry = self.find(provider, model)
        if entry is None:
            return None, "no configured price entry for this provider/model; cost unknown (not zero)"
        cached = max(0, min(usage.cached_input_tokens, usage.input_tokens))
        billable_uncached = max(usage.input_tokens - cached, 0)
        cached_rate = entry.cached_input_per_million if entry.cached_input_per_million is not None else entry.input_per_million
        amount = (
            billable_uncached * entry.input_per_million
            + cached * cached_rate
            + usage.output_tokens * entry.output_per_million
        ) / 1_000_000
        return (
            CostEstimate(
                amount=round(amount, 8),
                currency=entry.currency,
                source=entry.source,
                retrieved_at=entry.retrieved_at,
                note="user-configured price estimate, not a live provider invoice",
            ),
            "",
        )
