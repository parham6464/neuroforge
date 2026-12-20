"""v0.4 Country, Market & Regional Business Intelligence tests."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import date
from pathlib import Path

from neuroforge.markets import (
    CountryMarketIntelligence,
    CountryPack,
    CountryPackRegistry,
    LocalizationEngine,
    MarketContext,
    MarketContextResolver,
    PaymentEligibilityResolver,
    PaymentRoutingEngine,
    RevalidationPolicy,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_persian_conversation_does_not_imply_iranian_business_and_explicit_project_country_wins(tmp_path: Path) -> None:
    resolver = MarketContextResolver(tmp_path)
    fa = resolver.resolve("برای فروشگاه اینترنتی‌ام یک درگاه پرداخت انتخاب کن.")
    assert fa.conversation_language == "fa"
    assert fa.operating_country is None and fa.legal_entity_jurisdiction is None
    assert fa.customer_countries == [] or fa.primary_market is None
    assert fa.needs_clarification is True
    assert any(q["id"] == "market.operating_country" for q in fa.questions)
    en = resolver.resolve("Build an online store and choose payments.")
    assert en.conversation_language == "en" and en.operating_country is None

    # Project configuration explicitly overrides weak language assumptions.
    _write(tmp_path / "market.json", json.dumps({"operating_country": "DE", "legal_entity_jurisdiction": "DE", "primary_market": "DE", "customer_countries": ["DE", "FR"]}))
    resolved = resolver.resolve("برای کسب‌وکارم یک فروشگاه بساز؛ پرداخت و ارسال را هم طراحی کن.")
    assert resolved.conversation_language == "fa"
    assert resolved.operating_country == "DE" and resolved.legal_entity_jurisdiction == "DE" and resolved.primary_market == "DE"
    assert resolved.customer_countries == ["DE", "FR"]
    assert any("market.json" in item for item in resolved.evidence)


def test_operating_legal_customer_and_language_are_separate_and_conflicts_are_traceable(tmp_path: Path) -> None:
    resolver = MarketContextResolver(tmp_path)
    de = resolver.resolve("We are a German company selling to customers in Germany and France; our interface language is Persian.")
    assert de.conversation_language == "en"
    assert de.operating_country == "DE" and de.legal_entity_jurisdiction == "DE"
    assert set(de.customer_countries) == {"DE", "FR"}
    assert de.primary_market == "DE"
    ir_de = resolver.resolve("Wir sind ein iranisches Unternehmen und verkaufen an Kunden in Deutschland.")
    assert ir_de.operating_country == "IR"
    assert "DE" in ir_de.customer_countries and ir_de.primary_market == "DE"
    assert ir_de.operating_country != ir_de.primary_market
    conflict = resolver.resolve("فارسی صحبت می‌کنم اما فروشگاه من برای بازار آلمان است و شرکت در آلمان ثبت شده است.")
    assert conflict.conversation_language == "fa" and conflict.operating_country == "DE" and conflict.legal_entity_jurisdiction == "DE" and conflict.primary_market == "DE"
    assert conflict.needs_clarification is False
    assert conflict.evidence and conflict.confidence.get("operating_country") in {"high", "medium"}


def test_german_market_finds_european_payment_candidates_but_never_claims_verified_eligibility_without_evidence(tmp_path: Path) -> None:
    report = CountryMarketIntelligence(tmp_path).analyze("German business selling to German customers; choose payment providers.")
    ctx = report.context
    assert ctx.operating_country == "DE" and ctx.currency == "EUR"
    merchant = report.payment_routing["merchant"]
    candidates = {c["provider_id"] for c in merchant["candidates"]}
    assert {"stripe", "paypal", "adyen", "mollie", "klarna", "sepa"} <= candidates
    assert merchant["selected_provider"] is None
    assert merchant["status"] == "requires_verification"
    assert all(c["merchant_eligibility"]["status"] != "eligible_verified" for c in merchant["candidates"])
    assert merchant["live_activation_allowed"] is False and merchant["approval_required"] is True
    assert report.policies["DE"]["currency"] == "EUR" and report.policies["DE"]["direction"] == "ltr"
    assert report.policies["DE"]["tax_discovery_refs"] and report.policies["DE"]["regulatory_refs"]
    assert any("not a legal" in note.lower() or "qualified local review" in note.lower() for note in report.compliance_notes)
    assert report.evidence and all(item.get("url") for item in report.evidence)


def test_iranian_domestic_market_and_customer_vs_merchant_eligibility_are_distinct(tmp_path: Path) -> None:
    report = CountryMarketIntelligence(tmp_path).analyze("فروشگاه اینترنتی برای مشتریان ایران؛ درگاه پرداخت داخلی انتخاب کن.")
    ctx = report.context
    assert ctx.operating_country == "IR" and ctx.primary_market == "IR" and ctx.currency == "IRR"
    assert report.policies["IR"]["direction"] == "rtl" and report.policies["IR"]["locale"].startswith("fa")
    candidates = {c["provider_id"] for c in report.payment_routing["merchant"]["candidates"]}
    assert {"zarinpal", "zibal", "idpay"} <= candidates
    assert "stripe" not in candidates
    resolver = PaymentEligibilityResolver()
    zarinpal_merchant = resolver.resolve("zarinpal", ctx, role="merchant")
    zarinpal_customer = resolver.resolve("zarinpal", ctx, role="customer")
    stripe_merchant = resolver.resolve("stripe", ctx, role="merchant")
    assert zarinpal_merchant.status == "requires_verification" and zarinpal_merchant.eligible is None
    assert zarinpal_customer.role == "customer" and zarinpal_customer.status != "eligible_verified"
    assert stripe_merchant.status in {"not_supported_by_catalog", "requires_verification"} and stripe_merchant.eligible is not True
    # Verified evidence supplied explicitly can make a provider eligible without changing code.
    verified = CountryMarketIntelligence(tmp_path).analyze(
        "Iranian domestic store; choose payment provider.",
        verified_eligibility={"zarinpal": {"merchant": {"country": "IR", "verified": True, "evidence": "merchant onboarding approval #123", "settlement_currency": "IRR"}}},
    )
    assert verified.payment_routing["merchant"]["selected_provider"] == "zarinpal"
    assert verified.payment_routing["merchant"]["status"] == "eligible_verified"


def test_multi_country_policies_rtl_ltr_formatting_seo_and_provider_outage_isolation(tmp_path: Path) -> None:
    intel = CountryMarketIntelligence(tmp_path)
    report = intel.analyze("International SaaS with a German business serving customers in Germany, Iran and Japan; show pricing in local currencies and localize the interface.")
    assert report.context.operating_country == "DE"
    assert {"DE", "IR", "JP"} <= set(report.policies)
    assert report.policies["DE"]["currency"] == "EUR" and report.policies["IR"]["currency"] == "IRR" and report.policies["JP"]["currency"] == "JPY"
    assert report.policies["IR"]["direction"] == "rtl" and report.policies["DE"]["direction"] == "ltr" and report.policies["JP"]["direction"] == "ltr"
    assert report.localization["supports_rtl_and_ltr"] is True
    assert report.localization["rtl_locales"] and report.localization["ltr_locales"]
    seo = report.seo
    hreflangs = {entry["hreflang"] for entry in seo["hreflang"]}
    assert {"de-DE", "fa-IR", "ja-JP", "x-default"} <= hreflangs
    assert all(entry["validated_against_official_docs"] for entry in seo["hreflang"])
    assert seo["search_engines"]["JP"] and seo["search_engines"]["IR"] and seo["search_engines"]["DE"]
    assert any("not Google-only" in note or "not assume" in note.lower() for note in seo["notes"])
    assert any("duplicate" in item.lower() or "machine-translated" in item.lower() for item in seo["warnings"])

    engine = PaymentRoutingEngine(intel.registry)
    unavailable = engine.route_market(report.context, "IR", unavailable_providers={"zarinpal"})
    de_ok = engine.route_market(report.context, "DE")
    assert unavailable["status"] == "requires_verification" and unavailable["degraded_providers"] == ["zarinpal"]
    assert de_ok["status"] == "requires_verification" and de_ok["degraded_providers"] == []
    assert de_ok["candidates"]

    loc = LocalizationEngine()
    assert loc.format_number(1234.5, "en-US") == "1,234.50"
    assert loc.format_number(1234.5, "de-DE") == "1.234,50"
    assert loc.format_number(1234.5, "fa-IR") == "۱٬۲۳۴٫۵۰"
    assert loc.format_currency(1234.5, "de-DE", "EUR").endswith("€")
    assert loc.format_date(date(2026, 12, 21), "de-DE") == "21.12.2026"
    assert loc.format_date(date(2026, 12, 21), "en-US") == "12/21/2026"
    assert loc.direction("fa-IR") == "rtl" and loc.direction("de-DE") == "ltr"


def test_country_pack_freshness_provenance_custom_registry_change_invalidation_and_webhook_safety(tmp_path: Path) -> None:
    registry = CountryPackRegistry()
    de = registry.get("DE")
    assert de and de.version and de.updated_at and de.official_sources
    assert de.verification_status == "catalog_reference_requires_official_verification"
    stale = RevalidationPolicy(max_age_days=30).check(de, as_of=date(2027, 12, 31))
    assert stale["fresh"] is False and stale["revalidation_required"] is True and stale["age_days"] > 30
    fresh = RevalidationPolicy(max_age_days=3650).check(de, as_of=date(2026, 12, 21))
    assert fresh["fresh"] is True

    custom = CountryPack(
        id="CA", name="Canada", version="0.1.0", updated_at="2026-12-01", default_locale="en-CA", supported_locales=["en-CA", "fr-CA"],
        currency="CAD", timezone="America/Toronto", direction="ltr", phone_prefix="+1", payment_providers=["stripe", "paypal"],
        tax_discovery_refs=["https://www.canada.ca/en/revenue-agency.html"], regulatory_refs=["https://www.priv.gc.ca/en/privacy-topics/privacy-laws-in-canada/the-personal-information-protection-and-electronic-documents-act-pipeda/"],
        search_engines=["google.ca"], official_sources=["https://www.canada.ca/en.html"], confidence="medium", limitations=["Requires official verification."],
    )
    registry.register(custom)
    assert registry.get("CA").currency == "CAD"
    canada = CountryMarketIntelligence(tmp_path, registry=registry).analyze("Build a store for a business operating in Canada and selling to Canadian customers.")
    assert canada.context.operating_country == "CA" and canada.policies["CA"]["currency"] == "CAD"

    resolver = MarketContextResolver(tmp_path)
    old = resolver.resolve("German company selling to customers in Germany.")
    new = resolver.resolve("German company now selling to customers in Germany and Iran.")
    invalidation = CountryMarketIntelligence(tmp_path).invalidate_for_change(old, new)
    assert invalidation["changed_fields"] and "customer_countries" in invalidation["changed_fields"]
    assert {"payment_routing", "tax", "seo", "localization", "settlement"} <= set(invalidation["invalidated"])
    assert "operating_identity" not in invalidation["invalidated"] or "operating_country" in invalidation["changed_fields"]

    from neuroforge.markets.payments import WebhookVerifier, ReconciliationEngine

    secret = b"test-webhook-secret"
    payload = b'{"order_id": "A1", "amount": 500}'
    signature = hmac.new(secret, payload, hashlib.sha256).hexdigest()
    verifier = WebhookVerifier()
    assert verifier.verify(payload, signature, secret) is True
    assert verifier.verify(payload + b"tampered", signature, secret) is False
    assert verifier.verify(payload, "sha256=" + signature, secret) is True
    recon = ReconciliationEngine()
    result = recon.reconcile(ledger_entries=[{"id": "A1", "amount": 500, "currency": "EUR"}], provider_events=[{"id": "A1", "amount": 500, "currency": "EUR", "status": "settled"}])
    assert result["balanced"] is True and result["discrepancies"] == []
    mismatch = recon.reconcile(ledger_entries=[{"id": "A1", "amount": 500, "currency": "EUR"}], provider_events=[{"id": "A1", "amount": 450, "currency": "EUR"}])
    assert mismatch["balanced"] is False and mismatch["discrepancies"]
