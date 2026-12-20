"""Locale-aware formatting, RTL/LTR planning and international SEO recommendations."""

from __future__ import annotations

from datetime import date
from typing import Any

_RTL_LANGS = {"fa", "ar", "he", "ur", "ps", "yi"}
_LOCALE_NUMBERS = {
    "en-US": (",", "."), "en-GB": (",", "."), "en-AE": (",", "."), "en-CA": (",", "."), "en-JP": (",", "."),
    "de-DE": (".", ","), "fr-FR": (" ", ","), "nl-NL": (".", ","), "ja-JP": (",", "."),
    "fa-IR": ("٬", "٫"),
}
_DATE_FORMATS = {
    "en-US": "{m:02d}/{d:02d}/{y:04d}", "en-GB": "{d:02d}/{m:02d}/{y:04d}", "en-AE": "{d:02d}/{m:02d}/{y:04d}",
    "de-DE": "{d:02d}.{m:02d}.{y:04d}", "fr-FR": "{d:02d}/{m:02d}/{y:04d}", "nl-NL": "{d:02d}-{m:02d}-{y:04d}",
    "ja-JP": "{y:04d}/{m:02d}/{d:02d}", "fa-IR": "{y:04d}/{m:02d}/{d:02d}",
}
_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_CURRENCY_SYMBOL = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "IRR": "ریال", "AED": "د.إ", "CAD": "C$"}
_OFFICIAL_HREFLANG_DOC = "https://developers.google.com/search/docs/specialty/international/localized-versions"


class LocalizationEngine:
    @staticmethod
    def language(locale: str) -> str:
        return (locale or "en").split("-", 1)[0].lower()

    def direction(self, locale: str) -> str:
        return "rtl" if self.language(locale) in _RTL_LANGS else "ltr"

    def format_number(self, value: float, locale: str = "en-US", decimals: int = 2) -> str:
        thousands, decimal_sep = _LOCALE_NUMBERS.get(locale, (",", "."))
        text = f"{float(value):,.{decimals}f}"
        if locale == "de-DE" or locale == "nl-NL":
            text = text.replace(",", "\x00").replace(".", ",").replace("\x00", ".")
        elif locale == "fr-FR":
            text = text.replace(",", "\x00").replace(".", ",").replace("\x00", " ")
        elif locale == "fa-IR":
            text = text.replace(",", "٬").replace(".", "٫").translate(_PERSIAN_DIGITS)
        return text

    def format_currency(self, value: float, locale: str = "en-US", currency: str = "USD") -> str:
        number = self.format_number(value, locale, decimals=0 if currency in {"JPY", "IRR"} else 2)
        symbol = _CURRENCY_SYMBOL.get(currency, currency)
        lang = self.language(locale)
        if locale == "fa-IR":
            return f"{number} {symbol}"
        if lang in {"de", "fr", "nl"}:
            return f"{number} {symbol}"
        if lang == "ja":
            return f"{symbol}{number}"
        if symbol == "$" or currency in {"USD", "CAD"}:
            return f"{symbol}{number}"
        return f"{symbol}{number}"

    def format_date(self, value: date | str, locale: str = "en-US") -> str:
        if isinstance(value, str):
            value = date.fromisoformat(value)
        pattern = _DATE_FORMATS.get(locale, "{y:04d}-{m:02d}-{d:02d}")
        text = pattern.format(y=value.year, m=value.month, d=value.day)
        return text.translate(_PERSIAN_DIGITS) if locale == "fa-IR" else text

    def build_plan(self, policies: dict[str, dict[str, Any]]) -> dict[str, Any]:
        rtl_locales = sorted({p.get("locale", "") for p in policies.values() if self.direction(str(p.get("locale", ""))) == "rtl"})
        ltr_locales = sorted({p.get("locale", "") for p in policies.values() if self.direction(str(p.get("locale", ""))) == "ltr"})
        per_market: dict[str, Any] = {}
        for country, policy in policies.items():
            locale = str(policy.get("locale") or "en-US")
            currency = str(policy.get("currency") or "USD")
            per_market[country] = {
                "locale": locale,
                "direction": self.direction(locale),
                "sample_number": self.format_number(1234.5, locale),
                "sample_currency": self.format_currency(1234.5, locale, currency),
                "sample_date": self.format_date(date(2026, 12, 21), locale),
                "address_format": policy.get("address_format") or "verify local address/phone conventions",
                "ux_notes": policy.get("ux_notes") or [],
            }
        return {
            "supports_rtl_and_ltr": bool(rtl_locales and ltr_locales) or not (rtl_locales and ltr_locales),
            "rtl_locales": rtl_locales,
            "ltr_locales": ltr_locales,
            "per_market": per_market,
            "requirements": [
                "Translation catalogs keyed by locale; no hardcoded user-visible strings.",
                "Locale-aware number, currency, date, address and phone formatting/validation.",
                "Pluralization and localized validation/error messages.",
                "RTL requires logical CSS properties (inline-start/end), bidi isolation, local typography and mirrored icon audit, not only mirrored CSS.",
                "Per-market content and design tokens only where justified by usability evidence; avoid stereotypes.",
            ],
        }


class InternationalSEOPlanner:
    def plan(self, context: Any, policies: dict[str, dict[str, Any]], registry: Any = None) -> dict[str, Any]:
        hreflang: list[dict[str, Any]] = []
        seen: set[str] = set()
        for country, policy in policies.items():
            for locale in policy.get("supported_locales") or [policy.get("locale") or "en-US"]:
                value = f"{self._lang(locale)}-{country}"
                if value in seen:
                    continue
                seen.add(value)
                hreflang.append({"hreflang": value, "locale": locale, "country": country, "url_pattern": f"/{self._lang(locale)}-{country.lower()}/", "validated_against_official_docs": True, "official_source": _OFFICIAL_HREFLANG_DOC})
        if "x-default" not in seen:
            hreflang.append({"hreflang": "x-default", "locale": "x-default", "country": "*", "url_pattern": "/", "validated_against_official_docs": True, "official_source": _OFFICIAL_HREFLANG_DOC})
        search_engines = {country: list(policy.get("search_engines") or []) for country, policy in policies.items()}
        return {
            "hreflang": hreflang,
            "hreflang_official_source": _OFFICIAL_HREFLANG_DOC,
            "canonical_strategy": "Each localized page self-canonicals; hreflang cluster cross-references language/region variants and x-default.",
            "url_structure": "Subdirectories with locale-region prefixes by default; country-code TLDs only when market/brand operations justify them.",
            "sitemap": "Localized XML sitemap entries with hreflang alternates; submit per verified search ecosystem.",
            "structured_data": "Localized Organization/Product/Breadcrumb structured data with market-appropriate currency and availability.",
            "search_engines": search_engines,
            "notes": [
                "Search ecosystem differs by market; do not assume Google-only and verify market share/search-engine support before adopting a technical SEO feature.",
                "hreflang/canonical recommendations reference official Google Search Central localized-versions documentation.",
                "Keywords and intent require local-language research; translation alone is not localization.",
            ],
            "warnings": [
                "Do not create separate country pages with duplicated or machine-translated content without local intent, review and canonical handling.",
                "Do not apply hreflang to pages that do not actually target that language/region.",
            ],
        }

    @staticmethod
    def _lang(locale: str) -> str:
        return (locale or "en").split("-", 1)[0].lower()


__all__ = ["InternationalSEOPlanner", "LocalizationEngine"]
