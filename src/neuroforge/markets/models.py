"""Models for Country, Market & Regional Business Intelligence."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ..core.models import utc_now


@dataclass
class MarketContext:
    conversation_language: str = "en"
    interface_languages: list[str] = field(default_factory=list)
    source_languages: list[str] = field(default_factory=list)
    operating_country: str | None = None
    legal_entity_jurisdiction: str | None = None
    primary_market: str | None = None
    secondary_markets: list[str] = field(default_factory=list)
    customer_countries: list[str] = field(default_factory=list)
    settlement_country: str | None = None
    deployment_region: str | None = None
    regulatory_jurisdictions: list[str] = field(default_factory=list)
    currency: str | None = None
    settlement_currencies: list[str] = field(default_factory=list)
    time_zone: str | None = None
    default_language: str | None = None
    evidence: list[str] = field(default_factory=list)
    confidence: dict[str, str] = field(default_factory=dict)
    assumptions: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    questions: list[dict[str, Any]] = field(default_factory=list)
    needs_clarification: bool = False
    generated_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MarketContext:
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class PaymentEligibility:
    provider_id: str
    role: str
    country: str | None
    status: str  # eligible_verified | requires_verification | not_supported_by_catalog | unavailable | unknown
    eligible: bool | None
    reasons: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    settlement_country: str | None = None
    settlement_currency: str | None = None
    approval_required: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


__all__ = ["MarketContext", "PaymentEligibility"]
