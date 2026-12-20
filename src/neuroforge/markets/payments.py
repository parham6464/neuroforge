"""Country-aware payment eligibility, routing, webhook verification and reconciliation.

Business logic depends on provider-independent adapters and eligibility evidence;
no live payment provider is activated and no live transaction is initiated.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass, field
from typing import Any

from .models import MarketContext, PaymentEligibility
from .packs import CountryPackRegistry

PROVIDER_CATALOG: dict[str, dict[str, Any]] = {
    "stripe": {"name": "Stripe", "docs": "https://stripe.com/docs", "methods": ["cards", "wallets"], "settlement_currencies": ["USD", "EUR", "GBP", "AED", "JPY", "CAD"], "notes": "Merchant country/entity eligibility must be verified in official Stripe documentation; customer card acceptance is not merchant onboarding."},
    "paypal": {"name": "PayPal", "docs": "https://developer.paypal.com/", "methods": ["wallet", "cards"], "settlement_currencies": ["USD", "EUR", "GBP", "JPY", "AED", "CAD"], "notes": "Business account country/entity eligibility and settlement currency require official verification."},
    "adyen": {"name": "Adyen", "docs": "https://docs.adyen.com/", "methods": ["cards", "local methods", "wallets"], "settlement_currencies": ["EUR", "USD", "GBP", "AED", "JPY"], "notes": "Merchant account approval and local payment method activation require verification."},
    "mollie": {"name": "Mollie", "docs": "https://docs.mollie.com/", "methods": ["cards", "SEPA", "wallets", "local methods"], "settlement_currencies": ["EUR", "GBP"], "notes": "Merchant entity country eligibility must be verified."},
    "klarna": {"name": "Klarna", "docs": "https://docs.klarna.com/", "methods": ["buy now pay later", "cards"], "settlement_currencies": ["EUR", "USD", "GBP"], "notes": "Merchant eligibility and consumer credit rules vary by market."},
    "sepa": {"name": "SEPA bank transfer/direct debit", "docs": "https://www.europeanpaymentscouncil.eu/", "methods": ["SEPA credit transfer", "SEPA direct debit"], "settlement_currencies": ["EUR"], "notes": "Bank/PSP onboarding and mandate rules require verification."},
    "zarinpal": {"name": "Zarinpal", "docs": "https://www.zarinpal.com/", "methods": ["Iranian domestic card gateway"], "settlement_currencies": ["IRR"], "notes": "Iranian merchant eligibility, required documents and settlement rules must be verified directly with the provider."},
    "zibal": {"name": "Zibal", "docs": "https://www.zibal.ir/", "methods": ["Iranian domestic card gateway"], "settlement_currencies": ["IRR"], "notes": "Merchant eligibility and settlement rules require direct verification."},
    "idpay": {"name": "IDPay", "docs": "https://www.idpay.ir/", "methods": ["Iranian domestic card gateway"], "settlement_currencies": ["IRR"], "notes": "Merchant eligibility and settlement rules require direct verification."},
    "local_banking_gateways": {"name": "Local banking/PSP gateways", "docs": "https://www.cbi.ir/", "methods": ["domestic bank transfer/PSP"], "settlement_currencies": ["IRR"], "notes": "Bank/PSP requirements must be verified with the institution."},
    "braintree": {"name": "Braintree", "docs": "https://developer.paypal.com/braintree/docs", "methods": ["cards", "wallets"], "settlement_currencies": ["USD", "EUR", "GBP"], "notes": "Merchant eligibility requires official verification."},
    "square": {"name": "Square", "docs": "https://developer.squareup.com/docs", "methods": ["cards", "wallets"], "settlement_currencies": ["USD", "CAD"], "notes": "Merchant country eligibility requires official verification."},
    "checkout_com": {"name": "Checkout.com", "docs": "https://www.checkout.com/docs", "methods": ["cards", "local methods"], "settlement_currencies": ["AED", "USD", "EUR", "GBP"], "notes": "Merchant onboarding requires official verification."},
    "telr": {"name": "Telr", "docs": "https://telr.com/developers/", "methods": ["cards", "local methods"], "settlement_currencies": ["AED"], "notes": "UAE merchant eligibility requires direct verification."},
    "network_international": {"name": "Network International", "docs": "https://www.network.ae/", "methods": ["cards"], "settlement_currencies": ["AED"], "notes": "Merchant acquiring eligibility requires direct verification."},
    "paypay": {"name": "PayPay", "docs": "https://paypay.ne.jp/", "methods": ["wallet"], "settlement_currencies": ["JPY"], "notes": "Japanese merchant eligibility requires official verification."},
}


@dataclass
class PaymentProviderAdapter:
    provider_id: str
    name: str
    docs_url: str
    settlement_currencies: list[str] = field(default_factory=list)
    methods: list[str] = field(default_factory=list)
    notes: str = ""
    operational: bool = True
    adapter_kind: str = "catalog"

    def capability_summary(self) -> dict[str, Any]:
        return {"provider_id": self.provider_id, "name": self.name, "docs_url": self.docs_url, "methods": list(self.methods), "settlement_currencies": list(self.settlement_currencies), "operational": self.operational, "adapter_kind": self.adapter_kind}


class PaymentAdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, PaymentProviderAdapter] = {}
        for pid, info in PROVIDER_CATALOG.items():
            self.register(PaymentProviderAdapter(pid, info["name"], info["docs"], list(info["settlement_currencies"]), list(info["methods"]), info["notes"]))

    def register(self, adapter: PaymentProviderAdapter, *, replace: bool = False) -> None:
        if adapter.provider_id in self._adapters and not replace:
            raise ValueError(f"payment adapter already registered: {adapter.provider_id}")
        self._adapters[adapter.provider_id] = adapter

    def get(self, provider_id: str) -> PaymentProviderAdapter | None:
        return self._adapters.get(provider_id)

    def all(self) -> list[PaymentProviderAdapter]:
        return list(self._adapters.values())


class PaymentEligibilityResolver:
    def resolve(
        self,
        provider_id: str,
        context: MarketContext,
        *,
        role: str = "merchant",
        country: str | None = None,
        verified_eligibility: dict[str, Any] | None = None,
        unavailable: bool = False,
        registry: CountryPackRegistry | None = None,
    ) -> PaymentEligibility:
        info = PROVIDER_CATALOG.get(provider_id)
        market_country = (country or (context.operating_country if role == "merchant" else (context.customer_countries[0] if context.customer_countries else context.primary_market)) or "").upper() or None
        if info is None:
            return PaymentEligibility(provider_id, role, market_country, "unknown", None, [f"provider '{provider_id}' is not in the discovery catalog"], [])
        pack = (registry or CountryPackRegistry()).get(market_country) if market_country else None
        evidence = [info["docs"], *(([pack.official_sources[0]] if pack and pack.official_sources else []))]
        if unavailable:
            return PaymentEligibility(provider_id, role, market_country, "unavailable", False, ["provider adapter marked unavailable for this market; unrelated markets remain independent"], evidence, market_country, None, True)
        verified = (verified_eligibility or {}).get(provider_id, {}).get(role)
        if isinstance(verified, dict) and verified.get("verified") is True and (not verified.get("country") or str(verified.get("country")).upper() == market_country):
            return PaymentEligibility(provider_id, role, market_country, "eligible_verified", True, [f"explicit eligibility evidence: {verified.get('evidence', 'provided')}"], [*evidence, str(verified.get("evidence") or "caller-provided evidence")], market_country, verified.get("settlement_currency"), True)
        if not market_country:
            return PaymentEligibility(provider_id, role, None, "unknown", None, ["market country is unresolved; eligibility cannot be assessed"], evidence, None, None, True)
        if role == "merchant":
            if pack is None or provider_id not in pack.payment_providers:
                return PaymentEligibility(provider_id, role, market_country, "not_supported_by_catalog", False, [f"catalog has no merchant-eligibility path for {provider_id} in {market_country}; this is not proof of universal unavailability and must be verified officially"], evidence, market_country, None, True)
            return PaymentEligibility(provider_id, role, market_country, "requires_verification", None, [f"{provider_id} is a catalog candidate for {market_country} merchants; merchant entity/onboarding/settlement eligibility is NOT verified", info["notes"]], evidence, market_country, None, True)
        # Customer-side availability is deliberately separate from merchant settlement eligibility.
        reasons = [f"customer-side payment method availability for {provider_id} in {market_country} requires checkout/currency verification", "customer payment availability does not establish merchant eligibility or settlement"]
        return PaymentEligibility(provider_id, role, market_country, "requires_verification", None, reasons, evidence, None, None, True)


class PaymentRoutingEngine:
    def __init__(self, registry: CountryPackRegistry | None = None, adapters: PaymentAdapterRegistry | None = None) -> None:
        self.registry = registry or CountryPackRegistry()
        self.adapters = adapters or PaymentAdapterRegistry()
        self.resolver = PaymentEligibilityResolver()

    def route_market(
        self,
        context: MarketContext,
        market_country: str | None,
        *,
        role: str = "merchant",
        verified_eligibility: dict[str, Any] | None = None,
        unavailable_providers: set[str] | None = None,
    ) -> dict[str, Any]:
        country = (market_country or "").upper() or None
        pack = self.registry.get(country) if country else None
        if pack is None:
            return {"market": country, "role": role, "status": "unknown_market", "selected_provider": None, "candidates": [], "degraded_providers": [], "live_activation_allowed": False, "approval_required": True, "notes": ["Register/confirm the market country before selecting payment providers."]}
        unavailable = set(unavailable_providers or set())
        candidates: list[dict[str, Any]] = []
        degraded: list[str] = []
        selected: str | None = None
        for pid in pack.payment_providers:
            adapter = self.adapters.get(pid)
            is_unavailable = pid in unavailable or (adapter is not None and not adapter.operational)
            if is_unavailable:
                degraded.append(pid)
            eligibility = self.resolver.resolve(pid, context, role=role, country=country, verified_eligibility=verified_eligibility, unavailable=is_unavailable, registry=self.registry)
            customer_elig = eligibility if role == "customer" else self.resolver.resolve(pid, context, role="customer", country=country, verified_eligibility=verified_eligibility, unavailable=is_unavailable, registry=self.registry)
            merchant_elig = eligibility if role == "merchant" else self.resolver.resolve(pid, context, role="merchant", country=country, verified_eligibility=verified_eligibility, unavailable=is_unavailable, registry=self.registry)
            candidates.append(
                {
                    "provider_id": pid,
                    "name": adapter.name if adapter else (PROVIDER_CATALOG.get(pid) or {}).get("name", pid),
                    "docs_url": adapter.docs_url if adapter else (PROVIDER_CATALOG.get(pid) or {}).get("docs", ""),
                    "merchant_eligibility": merchant_elig.to_dict(),
                    "customer_eligibility": customer_elig.to_dict(),
                    "settlement_currency": eligibility.settlement_currency or pack.currency,
                    "operational_in_market": not is_unavailable,
                }
            )
            if eligibility.status == "eligible_verified" and selected is None and not is_unavailable:
                selected = pid
        status = "eligible_verified" if selected else "requires_verification"
        return {
            "market": country,
            "role": role,
            "status": status,
            "selected_provider": selected,
            "candidates": candidates,
            "degraded_providers": degraded,
            "live_activation_allowed": False,
            "approval_required": True,
            "notes": [
                "Catalog candidates are NOT eligible until merchant/entity/settlement eligibility is verified from official provider sources or explicit evidence.",
                "Live gateway activation, account connection and real transactions require explicit approval and are never performed by routing.",
                "A provider outage degrades only the affected market route; unrelated markets remain independent.",
            ],
        }


class WebhookVerifier:
    """Constant-time HMAC verification helper; never logs secrets."""

    @staticmethod
    def verify(payload: bytes | str, signature: str, secret: bytes | str) -> bool:
        if not signature or not secret:
            return False
        body = payload.encode("utf-8") if isinstance(payload, str) else payload
        key = secret.encode("utf-8") if isinstance(secret, str) else secret
        expected = hmac.new(key, body, hashlib.sha256).hexdigest()
        provided = signature.strip()
        if provided.lower().startswith("sha256="):
            provided = provided.split("=", 1)[1]
        return hmac.compare_digest(expected.lower(), provided.lower())


class ReconciliationEngine:
    @staticmethod
    def reconcile(*, ledger_entries: list[dict[str, Any]], provider_events: list[dict[str, Any]]) -> dict[str, Any]:
        ledger = {str(e.get("id")): e for e in ledger_entries if e.get("id") is not None}
        events = {str(e.get("id")): e for e in provider_events if e.get("id") is not None}
        discrepancies: list[dict[str, Any]] = []
        for key, entry in ledger.items():
            event = events.get(key)
            if event is None:
                discrepancies.append({"id": key, "issue": "missing_provider_event", "ledger": entry})
                continue
            if entry.get("amount") != event.get("amount"):
                discrepancies.append({"id": key, "issue": "amount_mismatch", "ledger": entry.get("amount"), "provider": event.get("amount")})
            if str(entry.get("currency") or "").upper() != str(event.get("currency") or "").upper():
                discrepancies.append({"id": key, "issue": "currency_mismatch", "ledger": entry.get("currency"), "provider": event.get("currency")})
        for key, event in events.items():
            if key not in ledger:
                discrepancies.append({"id": key, "issue": "unexpected_provider_event", "provider": event})
        return {"balanced": not discrepancies, "checked_entries": len(ledger), "checked_events": len(events), "discrepancies": discrepancies, "note": "Reconciliation is a deterministic comparison of supplied records; it does not query or mutate live financial systems."}


__all__ = ["PaymentAdapterRegistry", "PaymentEligibilityResolver", "PaymentProviderAdapter", "PaymentRoutingEngine", "PROVIDER_CATALOG", "ReconciliationEngine", "WebhookVerifier"]
