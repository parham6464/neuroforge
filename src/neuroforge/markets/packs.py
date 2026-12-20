"""Versioned, evidence-referenced country knowledge packs.

Packs are discovery starting points, never static verified legal/tax facts.
Every high-impact item keeps official source links, verification status,
freshness and limitations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class CountryPack:
    id: str
    name: str
    version: str
    updated_at: str
    default_locale: str
    supported_locales: list[str]
    currency: str
    timezone: str
    direction: str
    phone_prefix: str
    payment_providers: list[str]
    tax_discovery_refs: list[str]
    regulatory_refs: list[str]
    search_engines: list[str]
    official_sources: list[str]
    confidence: str = "medium"
    limitations: list[str] = field(default_factory=lambda: ["Discovery references only; verify current eligibility, tax and legal rules with official primary sources and qualified local review."])
    payment_methods: list[str] = field(default_factory=list)
    maps_logistics: list[str] = field(default_factory=list)
    local_services: list[str] = field(default_factory=list)
    ux_notes: list[str] = field(default_factory=list)
    address_format: str = ""
    number_format: str = ""
    date_format: str = ""
    verification_status: str = "catalog_reference_requires_official_verification"
    freshness_days: int = 180

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _pack(**kwargs: Any) -> CountryPack:
    return CountryPack(**kwargs)


DEFAULT_PACKS: dict[str, CountryPack] = {
    "IR": _pack(
        id="IR", name="Iran", version="0.4.0", updated_at="2026-11-15", default_locale="fa-IR", supported_locales=["fa-IR"],
        currency="IRR", timezone="Asia/Tehran", direction="rtl", phone_prefix="+98",
        payment_providers=["zarinpal", "zibal", "idpay", "local_banking_gateways"],
        payment_methods=["domestic card gateways (verify merchant onboarding)", "local bank transfer (verify)"],
        tax_discovery_refs=["https://tax.gov.ir/"], regulatory_refs=["https://www.cbi.ir/", "https://irangov.ir/"],
        search_engines=["local Iranian search engines and directories require local-language research", "google.com (not sole ecosystem)"],
        maps_logistics=["local mapping/address conventions and courier networks require local research"],
        local_services=["local SMS providers", "local payment PSPs", "local hosting/CDN options require verification"],
        ux_notes=["RTL layout requires logical CSS properties, bidi handling, Persian typography and localized validation."],
        address_format="local address/province/postal-code conventions require verification", number_format="fa-IR digits with ٬/٫ separators", date_format="YYYY/MM/DD (Jalali calendar requires explicit policy)",
        official_sources=["https://www.zarinpal.com/", "https://www.zibal.ir/", "https://www.idpay.ir/", "https://www.cbi.ir/", "https://tax.gov.ir/"],
        confidence="medium", limitations=["International sanctions, banking, gateway eligibility and tax rules are high-impact and change over time; verify with official sources and qualified local counsel."],
    ),
    "DE": _pack(
        id="DE", name="Germany", version="0.4.0", updated_at="2026-11-20", default_locale="de-DE", supported_locales=["de-DE", "en-DE"],
        currency="EUR", timezone="Europe/Berlin", direction="ltr", phone_prefix="+49",
        payment_providers=["stripe", "paypal", "adyen", "mollie", "klarna", "sepa"],
        payment_methods=["cards", "SEPA direct debit", "bank transfer", "wallets", "buy-now-pay-later (eligibility varies)"],
        tax_discovery_refs=["https://www.bzst.de/EN/Home/home_node.html"], regulatory_refs=["https://eur-lex.europa.eu/eli/reg/2016/679/oj", "https://www.gesetze-im-internet.de/bdsg_2018/"],
        search_engines=["google.de", "bing.com", "other search engines may have material share; research market-specific"],
        maps_logistics=["local address/parcel/courier integrations require current provider verification"],
        local_services=["SEPA/card processors", "local accounting/e-invoicing providers require verification"],
        ux_notes=["German text expansion needs flexible layouts; formal/informal tone and checkout trust signals require usability evidence."],
        address_format="street, house number, postal code, city (verify edge cases)", number_format="1.234,50", date_format="DD.MM.YYYY",
        official_sources=["https://stripe.com/docs", "https://developer.paypal.com/", "https://docs.adyen.com/", "https://docs.mollie.com/", "https://docs.klarna.com/", "https://www.europeanpaymentscouncil.eu/", "https://www.bzst.de/EN/Home/home_node.html", "https://www.gesetze-im-internet.de/bdsg_2018/"],
        confidence="medium", limitations=["Merchant onboarding, VAT/e-invoicing and consumer-law applicability must be verified against current official sources and qualified local review."],
    ),
    "US": _pack(
        id="US", name="United States", version="0.4.0", updated_at="2026-11-20", default_locale="en-US", supported_locales=["en-US", "es-US"],
        currency="USD", timezone="America/New_York", direction="ltr", phone_prefix="+1",
        payment_providers=["stripe", "paypal", "adyen", "braintree", "square"],
        payment_methods=["cards", "ACH/bank transfer (verify)", "wallets"],
        tax_discovery_refs=["https://www.irs.gov/"], regulatory_refs=["https://www.ftc.gov/"],
        search_engines=["google.com", "bing.com"], official_sources=["https://www.irs.gov/", "https://www.ftc.gov/", "https://stripe.com/docs"],
        address_format="number street, city, state, ZIP", number_format="1,234.50", date_format="MM/DD/YYYY", confidence="medium",
        limitations=["State/local sales-tax nexus, privacy and consumer rules vary; verify with official sources and local professionals."],
    ),
    "AE": _pack(
        id="AE", name="United Arab Emirates", version="0.4.0", updated_at="2026-11-20", default_locale="en-AE", supported_locales=["en-AE", "ar-AE"],
        currency="AED", timezone="Asia/Dubai", direction="ltr", phone_prefix="+971",
        payment_providers=["stripe", "adyen", "checkout_com", "paypal", "telr", "network_international"],
        payment_methods=["cards", "local wallets/bank transfer (verify eligibility)"],
        tax_discovery_refs=["https://tax.gov.ae/"], regulatory_refs=["https://u.ae/en/information-and-services/justice-safety-and-the-law/data-protection"],
        search_engines=["google.ae", "bing.com"], official_sources=["https://tax.gov.ae/", "https://u.ae/en/information-and-services/justice-safety-and-the-law/data-protection", "https://docs.adyen.com/"],
        address_format="building/street, area, emirate (verify)", number_format="1,234.50", date_format="DD/MM/YYYY", confidence="medium",
        limitations=["Free-zone/mainland entity, payment eligibility and Arabic RTL support require verification."],
    ),
    "JP": _pack(
        id="JP", name="Japan", version="0.4.0", updated_at="2026-11-20", default_locale="ja-JP", supported_locales=["ja-JP", "en-JP"],
        currency="JPY", timezone="Asia/Tokyo", direction="ltr", phone_prefix="+81",
        payment_providers=["stripe", "paypal", "adyen", "paypay"],
        payment_methods=["cards", "local payment methods (verify)", "bank transfer (verify)"],
        tax_discovery_refs=["https://www.nta.go.jp/english/"], regulatory_refs=["https://www.ppc.go.jp/en/"],
        search_engines=["google.co.jp", "yahoo.co.jp"], official_sources=["https://www.nta.go.jp/english/", "https://www.ppc.go.jp/en/", "https://stripe.com/docs"],
        address_format="postal code, prefecture, city, street/building (verify)", number_format="1,234.50", date_format="YYYY/MM/DD", confidence="medium",
        limitations=["Japanese typography, local payment habits and tax/invoice rules need local research and verification."],
    ),
    "FR": _pack(
        id="FR", name="France", version="0.4.0", updated_at="2026-11-20", default_locale="fr-FR", supported_locales=["fr-FR", "en-FR"],
        currency="EUR", timezone="Europe/Paris", direction="ltr", phone_prefix="+33",
        payment_providers=["stripe", "adyen", "mollie", "paypal", "klarna", "sepa"],
        tax_discovery_refs=["https://www.impots.gouv.fr/"], regulatory_refs=["https://www.cnil.fr/en"],
        search_engines=["google.fr", "bing.com"], official_sources=["https://www.impots.gouv.fr/", "https://www.cnil.fr/en", "https://docs.adyen.com/"],
        address_format="number street, postal code, city", number_format="1 234,50", date_format="DD/MM/YYYY", confidence="medium",
        limitations=["French-language requirements, VAT and consumer rules require verification."],
    ),
    "NL": _pack(
        id="NL", name="Netherlands", version="0.4.0", updated_at="2026-11-20", default_locale="nl-NL", supported_locales=["nl-NL", "en-NL"],
        currency="EUR", timezone="Europe/Amsterdam", direction="ltr", phone_prefix="+31",
        payment_providers=["stripe", "adyen", "mollie", "paypal", "sepa", "klarna"],
        tax_discovery_refs=["https://www.belastingdienst.nl/"], regulatory_refs=["https://www.autoriteitpersoonsgegevens.nl/en"],
        search_engines=["google.nl", "bing.com"], official_sources=["https://www.belastingdienst.nl/", "https://www.autoriteitpersoonsgegevens.nl/en", "https://docs.mollie.com/"],
        address_format="street, house number, postal code, city", number_format="1.234,50", date_format="DD-MM-YYYY", confidence="medium",
        limitations=["Local payment preferences (e.g., iDEAL via providers), VAT and privacy rules require current verification."],
    ),
    "GB": _pack(
        id="GB", name="United Kingdom", version="0.4.0", updated_at="2026-11-20", default_locale="en-GB", supported_locales=["en-GB"],
        currency="GBP", timezone="Europe/London", direction="ltr", phone_prefix="+44",
        payment_providers=["stripe", "paypal", "adyen", "mollie", "klarna", "sepa"],
        tax_discovery_refs=["https://www.gov.uk/government/organisations/hm-revenue-customs"], regulatory_refs=["https://ico.org.uk/"],
        search_engines=["google.co.uk", "bing.com"], official_sources=["https://www.gov.uk/government/organisations/hm-revenue-customs", "https://ico.org.uk/", "https://stripe.com/docs"],
        address_format="house number/street, city, postcode", number_format="1,234.50", date_format="DD/MM/YYYY", confidence="medium",
        limitations=["VAT, consumer and data-protection rules require current verification."],
    ),
}


class CountryPackRegistry:
    def __init__(self, packs: dict[str, CountryPack] | None = None) -> None:
        self._packs: dict[str, CountryPack] = dict(packs) if packs is not None else dict(DEFAULT_PACKS)

    def register(self, pack: CountryPack, *, replace: bool = False) -> None:
        if not pack.id or not pack.name or not pack.version or not pack.updated_at:
            raise ValueError("country pack requires id, name, version and updated_at")
        if not pack.official_sources:
            raise ValueError("country pack requires at least one official source")
        if pack.id in self._packs and not replace:
            raise ValueError(f"country pack already registered: {pack.id}")
        self._packs[pack.id] = pack

    def get(self, country: str) -> CountryPack | None:
        return self._packs.get((country or "").upper())

    def all(self) -> list[CountryPack]:
        return list(self._packs.values())

    def ids(self) -> list[str]:
        return sorted(self._packs)


__all__ = ["CountryPack", "CountryPackRegistry", "DEFAULT_PACKS"]
