"""Country & market context resolution and market-aware engineering intelligence."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from ..core.models import utc_now
from ..workspace import read_text_safe
from .localization import InternationalSEOPlanner, LocalizationEngine
from .models import MarketContext
from .packs import CountryPack, CountryPackRegistry
from .payments import PaymentRoutingEngine

_COUNTRY_ALIASES: dict[str, list[str]] = {
    "IR": ["iran", "iranian", "ایران", "ایرانی", "ایرانی‌"],
    "DE": ["germany", "german", "deutschland", "deutsch", "deutsche", "deutschen", "آلمان", "آلمانی"],
    "US": ["united states", "usa", "u.s.", "america", "american", "آمریکا", "آمریکایی", "امریکا"],
    "AE": ["uae", "united arab emirates", "emirati", "emirates", "امارات", "اماراتی"],
    "JP": ["japan", "japanese", "ژاپن", "ژاپنی"],
    "FR": ["france", "french", "فرانسه", "فرانسوی"],
    "NL": ["netherlands", "dutch", "holland", "هلند", "هلندی"],
    "CA": ["canada", "canadian", "کانادا", "کانادایی"],
    "GB": ["united kingdom", "uk", "britain", "british", "england", "engلیس", "انگلیس", "انگلیسی"],
}
_ADJECTIVES = {
    "iranian": "IR", "german": "DE", "deutsch": "DE", "deutsche": "DE", "deutschen": "DE", "french": "FR", "japanese": "JP", "american": "US",
    "emirati": "AE", "dutch": "NL", "canadian": "CA", "british": "GB", "iranisch": "IR", "iranische": "IR", "iranischen": "IR",
    "deutsch": "DE", "französisch": "FR", "französische": "FR", "japanisch": "JP", "japanische": "JP", "amerikanisch": "US", "amerikanische": "US",
    "ایرانی": "IR", "آلمانی": "DE", "ژاپنی": "JP", "فرانسوی": "FR", "آمریکایی": "US", "اماراتی": "AE", "هلندی": "NL", "کانادایی": "CA", "انگلیسی": "GB",
}


def _norm(text: str) -> str:
    return (text or "").replace("ي", "ی").replace("ك", "ک").replace("‌", " ").lower()


def _adjective_country(word: str) -> str | None:
    if word in _ADJECTIVES:
        return _ADJECTIVES[word]
    for prefix, code in (("iranisch", "IR"), ("deutsch", "DE"), ("japanisch", "JP"), ("französisch", "FR"), ("amerikanisch", "US"), ("emiratisch", "AE"), ("niederländisch", "NL"), ("kanadisch", "CA"), ("britisch", "GB")):
        if word.startswith(prefix):
            return code
    return None


def _find_countries(segment: str) -> list[str]:
    text = _norm(segment)
    hits: list[tuple[int, str]] = []
    for code, aliases in _COUNTRY_ALIASES.items():
        for alias in aliases:
            key = _norm(alias)
            if not key:
                continue
            if any("\u0600" <= ch <= "\u06FF" for ch in key):
                idx = text.find(key)
            else:
                match = re.search(r"(?<![a-z])" + re.escape(key) + r"(?![a-z])", text)
                idx = match.start() if match else -1
            if idx >= 0:
                hits.append((idx, code))
                break
    result: list[str] = []
    for _, code in sorted(hits):
        if code not in result:
            result.append(code)
    return result


def _first_country(segment: str) -> str | None:
    countries = _find_countries(segment)
    return countries[0] if countries else None


@dataclass
class MarketIntelligenceReport:
    context: MarketContext
    policies: dict[str, dict[str, Any]] = field(default_factory=dict)
    payment_routing: dict[str, Any] = field(default_factory=dict)
    localization: dict[str, Any] = field(default_factory=dict)
    seo: dict[str, Any] = field(default_factory=dict)
    compliance_notes: list[str] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    questions: list[dict[str, Any]] = field(default_factory=list)
    research_requirements: dict[str, Any] = field(default_factory=dict)
    generated_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "context": self.context.to_dict(),
            "policies": self.policies,
            "payment_routing": self.payment_routing,
            "localization": self.localization,
            "seo": self.seo,
            "compliance_notes": self.compliance_notes,
            "evidence": self.evidence,
            "questions": self.questions,
            "research_requirements": self.research_requirements,
            "generated_at": self.generated_at,
        }

    def to_markdown(self) -> str:
        c = self.context
        lines = [
            "# Country, Market & Regional Business Intelligence",
            "",
            f"- **Conversation language:** `{c.conversation_language}` (a signal, not a country identifier)",
            f"- **Operating country:** `{c.operating_country or 'unknown'}`  •  **Legal entity:** `{c.legal_entity_jurisdiction or 'unknown'}`",
            f"- **Primary market:** `{c.primary_market or 'unknown'}`  •  **Customer countries:** `{', '.join(c.customer_countries) or 'unknown'}`",
            f"- **Currency:** `{c.currency or 'unknown'}`  •  **Needs clarification:** {'yes' if c.needs_clarification else 'no'}",
            "",
            "## Market policies",
        ]
        for country, policy in self.policies.items():
            lines.append(f"- **{country}:** locale `{policy.get('locale')}`, currency `{policy.get('currency')}`, direction `{policy.get('direction')}`, search engines: {', '.join(policy.get('search_engines', [])[:3])}")
        merchant = self.payment_routing.get("merchant") or {}
        lines += ["", "## Payment routing", f"- **Merchant market:** {merchant.get('market')} — status `{merchant.get('status')}`, selected: `{merchant.get('selected_provider') or 'none (eligibility not verified)'}`", f"- **Live activation allowed:** {merchant.get('live_activation_allowed')} (approval required: {merchant.get('approval_required')})"]
        for cand in merchant.get("candidates", []):
            me = cand.get("merchant_eligibility", {})
            ce = cand.get("customer_eligibility", {})
            lines.append(f"  - {cand.get('name')}: merchant `{me.get('status')}`, customer `{ce.get('status')}`")
        if self.questions:
            lines += ["", "## Clarification needed"]
            for q in self.questions:
                lines.append(f"- **{q['question']}** Why: {q.get('why_it_matters')}")
        if self.evidence:
            lines += ["", "## Evidence references (verify before high-impact decisions)", *[f"- [{item.get('country')}] {item.get('url')} — {item.get('verification_status')}" for item in self.evidence]]
        lines += ["", "## Compliance boundary", *[f"- {note}" for note in self.compliance_notes]]
        return "\n".join(lines) + "\n"


class RevalidationPolicy:
    def __init__(self, *, max_age_days: int = 180) -> None:
        self.max_age_days = max_age_days

    def check(self, pack: CountryPack, *, as_of: date | None = None) -> dict[str, Any]:
        today = as_of or date.today()
        try:
            updated = date.fromisoformat(pack.updated_at)
        except ValueError:
            return {"pack_id": pack.id, "fresh": False, "revalidation_required": True, "age_days": None, "max_age_days": self.max_age_days, "note": "invalid updated_at; revalidate pack"}
        age = (today - updated).days
        fresh = age <= self.max_age_days
        return {
            "pack_id": pack.id,
            "updated_at": pack.updated_at,
            "as_of": today.isoformat(),
            "age_days": age,
            "max_age_days": self.max_age_days,
            "fresh": fresh,
            "revalidation_required": not fresh,
            "note": "fresh enough for discovery starting points; still verify high-impact facts" if fresh else "outdated market information; official sources must be revalidated before use",
        }


class MarketContextResolver:
    def __init__(self, project_root: str | Path | None = None, *, registry: CountryPackRegistry | None = None) -> None:
        self.root = Path(project_root).expanduser().resolve() if project_root else None
        self.registry = registry or CountryPackRegistry()

    @staticmethod
    def detect_language(text: str) -> str:
        if re.search(r"[\u0600-\u06FF]", text):
            return "fa" if re.search(r"[پچژگ]", text) else "ar"
        if re.search(r"[\u3040-\u30ff]", text):
            return "ja"
        german = len(re.findall(r"\b(?:wir|sind|ein|eine|unternehmen|kunden|verkaufen|und|für|geschäft|in|mit|der|die|das)\b", text.lower()))
        if german >= 3:
            return "de"
        return "en"

    def _load_project_config(self) -> tuple[dict[str, Any], list[str]]:
        data: dict[str, Any] = {}
        evidence: list[str] = []
        if self.root is None:
            return data, evidence
        candidates = [self.root / "market.json", self.root / ".neuroforge" / "market.json", self.root / "config" / "market.json", self.root / "config" / "market.yaml", self.root / "config" / "market.yml"]
        for path in candidates:
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8")
                payload = json.loads(text) if path.suffix.lower() == ".json" else __import__("yaml").safe_load(text)
            except Exception:
                continue
            if isinstance(payload, dict):
                rel = path.relative_to(self.root).as_posix()
                for key in ("operating_country", "legal_entity_jurisdiction", "primary_market", "customer_countries", "secondary_markets", "currency", "settlement_currencies", "default_language", "interface_languages", "deployment_region", "settlement_country", "regulatory_jurisdictions"):
                    if key in payload and payload[key] not in (None, "", []):
                        data[key] = payload[key]
                        evidence.append(f"{rel}: {key}={payload[key]}")
                break
        return data, evidence

    def _resolve_countries(self, request: str, config: dict[str, Any]) -> dict[str, Any]:
        text = _norm(request).replace("-", " ")
        operating: str | None = None
        legal: str | None = None
        customers: list[str] = []
        target_primary: str | None = None
        evidence: list[str] = []
        explicit_operating = False

        # English adjective + company/business/store patterns.
        m = re.search(r"\b(german|iranian|french|japanese|american|emirati|dutch|canadian|british)\s+(?:domestic\s+)?(company|business|enterprise|firm|startup|store|shop|saas|ecommerce|e-commerce)\b", text)
        if m:
            code = _ADJECTIVES.get(m.group(1))
            if code:
                operating, legal, explicit_operating = code, code, True
                evidence.append(f"request names a {m.group(1)} {m.group(2)}")
        m = re.search(r"\b(?:company|business|enterprise|firm|legal entity|startup|store|shop)\s+(?:is\s+|are\s+)?(?:based|registered|operating|operates|located|established|in|from)\s+(?:in\s+)?([^.;,]+)", text)
        if m and not operating:
            code = _first_country(m.group(1))
            if code:
                operating, explicit_operating = code, True
                if "legal entity" in m.group(0) or "registered" in m.group(0):
                    legal = code
                evidence.append(f"request states business location: {m.group(0).strip()[:120]}")
        m = re.search(r"\b(?:legal entity|entity)\s+(?:is\s+)?(?:in|registered in|based in)\s+([^.;,]+)", text)
        if m:
            code = _first_country(m.group(1))
            if code:
                legal = code
                evidence.append(f"request states legal entity jurisdiction: {code}")
        m = re.search(r"\b(german|iranian|french|japanese|american|emirati|dutch|canadian|british)\s+legal entity\b", text)
        if m:
            code = _ADJECTIVES.get(m.group(1))
            if code:
                legal = code
                evidence.append(f"request names a {m.group(1)} legal entity")
        m = re.search(r"(iranisch\w*|deutsch\w*|japanisch\w*|französisch\w*|amerikanisch\w*)\s+(unternehmen|firma|geschäft)", text)
        if m:
            code = _ADJECTIVES.get(m.group(1)) or _adjective_country(m.group(1))
            if code:
                operating, legal, explicit_operating = code, code, True
                evidence.append(f"German request names a {m.group(1)} {m.group(2)}")
        # Persian operating/legal patterns.
        m = re.search(r"(شرکت|کسب\s*و\s*کار|بیزینس|کاسبی|فروشگاه)\s*(?:من\s*)?(?:در\s+)?([^؛.;،]{0,40})", text)
        if m and not operating:
            code = _first_country(m.group(2))
            if code and ("در" in m.group(0) or "آلمانی" in m.group(0) or "ایرانی" in m.group(0) or "ژاپنی" in m.group(0) or "فرانسوی" in m.group(0) or "ثبت" in m.group(0)):
                operating, explicit_operating = code, True
                if "شرکت" in m.group(1) or "ثبت" in m.group(0) or "کسب" in m.group(1):
                    legal = code
                evidence.append(f"Persian request states business/legal context: {code}")
        if not operating:
            m = re.search(r"در\s+([^؛.;،]{0,30}?)\s+(?:ثبت\s+شده|مستقر|فعال)", text)
            if m:
                code = _first_country(m.group(1))
                if code:
                    operating, legal, explicit_operating = code, code, True
                    evidence.append(f"Persian request states registration in {code}")

        # Customer / target market phrases.
        for pattern in (
            r"customers?\s+in\s+([^.;]+)",
            r"(?:selling|sell|serving|serve)\s+(?:to\s+)?(?:customers?\s+)?(?:in|to)\s+([^.;]+)",
            r"kunden\s+in\s+([^.;]+)",
            r"(?:target(?:ing|s)?\s+(?:the\s+)?)([^.;]{0,60}?)(?:\s+market|\s+application|[.;]|$)",
            r"([^.;]{0,40}?)\s+market\b",
            r"([^.;]{0,40}?)\s+(?:customers|market)\b",
        ):
            for match in re.finditer(pattern, text):
                segment = match.group(1)
                if re.search(r"international|worldwide|global|بین\s*الملل|جهانی", segment):
                    if "*" not in customers:
                        customers.append("*")
                for code in _find_countries(segment):
                    if code not in customers:
                        customers.append(code)
                if _find_countries(segment) and target_primary is None:
                    codes = _find_countries(segment)
                    if codes and codes[0] != "*":
                        target_primary = codes[0]
        for match in re.finditer(r"(?:مشتریان|مشتری\s*های|بازار(?:\s+هدف)?|فروش\s+به|هدف)\s*(?:هدف\s*)?(?:در\s+|برای\s+)?([^؛.;،]+)", text):
            segment = match.group(1)
            if re.search(r"بین\s*الملل|جهانی|خارجی", segment):
                if "*" not in customers:
                    customers.append("*")
            for code in _find_countries(segment):
                if code not in customers:
                    customers.append(code)
            if target_primary is None:
                codes = [c for c in _find_countries(segment) if c != "*"]
                if codes:
                    target_primary = codes[0]
        if re.search(r"\b(?:domestic|داخلی)\b", text) and not customers:
            domestic_source = operating or _first_country(text)
            if domestic_source:
                customers.append(domestic_source)
                evidence.append(f"domestic market stated; customers inferred as {domestic_source}")
        if re.search(r"\b(?:domestic|داخلی)\b", text) and operating is None:
            candidate = next((c for c in customers if c != "*"), None)
            if candidate:
                operating, explicit_operating = candidate, True
                evidence.append(f"domestic wording plus customer country {candidate} establishes operating market")
        if "international customers" in text and "*" not in customers:
            customers.append("*")

        # Project configuration fills gaps, explicit request statements win.
        if not operating and config.get("operating_country"):
            operating = str(config["operating_country"]).upper()
            evidence.append(f"project market config sets operating_country={operating}")
        if not legal and config.get("legal_entity_jurisdiction"):
            legal = str(config["legal_entity_jurisdiction"]).upper()
            evidence.append(f"project market config sets legal_entity_jurisdiction={legal}")
        configured_customers = [str(c).upper() for c in (config.get("customer_countries") or [])]
        if configured_customers and not customers:
            customers = configured_customers
            evidence.append(f"project market config sets customer_countries={','.join(configured_customers)}")
        elif configured_customers:
            for c in configured_customers:
                if c not in customers:
                    customers.append(c)
        primary = target_primary
        if config.get("primary_market"):
            primary = str(config["primary_market"]).upper()
            evidence.append(f"project market config sets primary_market={primary}")
        if primary is None:
            concrete = [c for c in customers if c != "*"]
            primary = concrete[0] if concrete else None
        secondary = list(dict.fromkeys([*(str(c).upper() for c in (config.get("secondary_markets") or [])), *[c for c in customers if c != "*" and c != primary]]))
        return {"operating_country": operating, "legal_entity_jurisdiction": legal, "customer_countries": customers, "primary_market": primary, "secondary_markets": secondary, "explicit_operating": explicit_operating, "evidence": evidence}

    def resolve(self, request: str, *, explicit: dict[str, Any] | None = None) -> MarketContext:
        config, config_evidence = self._load_project_config()
        parsed = self._resolve_countries(request, config)
        lang = self.detect_language(request)
        evidence = list(parsed["evidence"])
        if config_evidence:
            evidence = [item for item in config_evidence if "customer_countries" not in item or "customer_countries" in item] + evidence
        operating = parsed["operating_country"]
        legal = parsed["legal_entity_jurisdiction"]
        customers = parsed["customer_countries"]
        primary = parsed["primary_market"]
        secondary = parsed["secondary_markets"]
        currency = config.get("currency")
        if explicit:
            for key, value in explicit.items():
                if value not in (None, "", []):
                    evidence.append(f"explicit override: {key}={value}")
            operating = str(explicit.get("operating_country", operating)).upper() if explicit.get("operating_country") else operating
            legal = str(explicit.get("legal_entity_jurisdiction", legal)).upper() if explicit.get("legal_entity_jurisdiction") else legal
            primary = str(explicit.get("primary_market", primary)).upper() if explicit.get("primary_market") else primary
            if explicit.get("customer_countries"):
                customers = [str(c).upper() for c in explicit["customer_countries"]]
            currency = explicit.get("currency") or currency
        country_for_currency = primary or (operating if operating else None) or next((c for c in customers if c != "*"), None)
        pack = self.registry.get(country_for_currency) if country_for_currency else None
        if not currency and pack:
            currency = pack.currency
        questions: list[dict[str, Any]] = []
        if not operating:
            questions.append({"id": "market.operating_country", "type": "business_decision", "question": "Which country will the business legally operate from (where is the entity registered)?", "why_it_matters": "Merchant eligibility, settlement, tax, invoicing and regulatory applicability depend on the operating/legal country, not on conversation language.", "options": [{"label": c, "consequences": f"Use {c} merchant/legal policy and verify providers for {c}."} for c in self.registry.ids()[:5]], "recommended_option": None, "reason": "No explicit operating country or project market config was found; conversation language is not sufficient evidence.", "required": True, "safe_default": ""})
        if not customers and not primary:
            questions.append({"id": "market.customer_countries", "type": "business_decision", "question": "Which countries are the primary customers/target markets in?", "why_it_matters": "Customer country affects currency, payment methods, shipping, localization and international SEO, separately from merchant settlement eligibility.", "options": [{"label": c, "consequences": f"Localize and route customer experience for {c}."} for c in self.registry.ids()[:5]], "recommended_option": None, "reason": "No target/customer market was stated in the request or project config.", "required": True, "safe_default": ""})
        if not legal and operating and not any(q["id"] == "market.legal_entity" for q in questions):
            questions.append({"id": "market.legal_entity", "type": "business_decision", "question": f"Is the legal entity registered in {operating}, or in another jurisdiction?", "why_it_matters": "Legal entity jurisdiction can differ from target market and affects payment onboarding, tax and compliance.", "options": [{"label": f"Yes, registered in {operating}", "consequences": "Use operating country as legal jurisdiction reference."}, {"label": "Registered in another country", "consequences": "Separate legal-entity policy from customer market policy."}], "recommended_option": f"Verify entity registration in {operating}", "reason": "Operating market was stated, but legal entity registration was not explicitly established.", "required": False, "safe_default": operating})
        assumptions = []
        if lang in {"fa", "ar"} and operating not in {"IR", "AE"} and operating is not None:
            assumptions.append(f"Conversation language '{lang}' is not treated as the business jurisdiction; explicit operating country {operating} wins.")
        if legal is None and operating is not None:
            assumptions.append("Legal entity jurisdiction is not confirmed; do not treat operating country as proven legal registration.")
        confidence = {
            "operating_country": "high" if operating and (parsed["explicit_operating"] or config.get("operating_country") or explicit) else ("medium" if operating else "unknown"),
            "legal_entity_jurisdiction": "high" if legal and (config.get("legal_entity_jurisdiction") or explicit) else ("medium" if legal else "unknown"),
            "primary_market": "high" if primary and (config.get("primary_market") or explicit) else ("medium" if primary else "unknown"),
            "customer_countries": "high" if customers and (config.get("customer_countries") or explicit) else ("medium" if customers else "unknown"),
            "conversation_language": "high",
        }
        return MarketContext(
            conversation_language=lang,
            interface_languages=list(config.get("interface_languages") or ([config["default_language"]] if config.get("default_language") else [])),
            operating_country=operating,
            legal_entity_jurisdiction=legal,
            primary_market=primary,
            secondary_markets=secondary,
            customer_countries=customers,
            settlement_country=str(config.get("settlement_country") or "").upper() or None,
            deployment_region=str(config.get("deployment_region") or "") or None,
            regulatory_jurisdictions=list(dict.fromkeys([c for c in [operating, legal, primary] if c])),
            currency=currency,
            settlement_currencies=list(config.get("settlement_currencies") or ([currency] if currency else [])),
            time_zone=pack.timezone if pack else None,
            default_language=pack.default_locale if pack else config.get("default_language"),
            evidence=list(dict.fromkeys(evidence)),
            confidence=confidence,
            assumptions=assumptions,
            unresolved=[q["question"] for q in questions],
            questions=questions,
            needs_clarification=bool(questions),
        )


class CountryMarketIntelligence:
    def __init__(self, project_root: str | Path | None = None, *, registry: CountryPackRegistry | None = None) -> None:
        self.root = Path(project_root).expanduser().resolve() if project_root else None
        self.registry = registry or CountryPackRegistry()
        self.resolver = MarketContextResolver(self.root, registry=self.registry)
        self.localization = LocalizationEngine()
        self.seo_planner = InternationalSEOPlanner()
        self.revalidation = RevalidationPolicy()

    def analyze(self, request: str, *, explicit: dict[str, Any] | None = None, verified_eligibility: dict[str, Any] | None = None, unavailable_providers: set[str] | None = None, as_of: date | None = None) -> MarketIntelligenceReport:
        context = self.resolver.resolve(request, explicit=explicit)
        report = MarketIntelligenceReport(context=context)
        countries: list[str] = []
        for code in [context.operating_country, context.legal_entity_jurisdiction, context.primary_market, *context.customer_countries]:
            if code and code != "*" and code not in countries:
                countries.append(code)
        evidence: list[dict[str, Any]] = []
        for country in countries:
            pack = self.registry.get(country)
            if pack is None:
                report.policies[country] = {"country": country, "status": "unknown_market_pack", "currency": None, "locale": None, "direction": "unknown", "limitations": ["No country pack registered; add a versioned pack or research official sources."]}
                continue
            freshness = self.revalidation.check(pack, as_of=as_of)
            policy = {
                "country": country,
                "name": pack.name,
                "locale": pack.default_locale,
                "supported_locales": list(pack.supported_locales),
                "currency": pack.currency,
                "timezone": pack.timezone,
                "direction": pack.direction,
                "phone_prefix": pack.phone_prefix,
                "payment_candidates": list(pack.payment_providers),
                "payment_methods": list(pack.payment_methods),
                "tax_discovery_refs": list(pack.tax_discovery_refs),
                "regulatory_refs": list(pack.regulatory_refs),
                "search_engines": list(pack.search_engines),
                "maps_logistics": list(pack.maps_logistics),
                "local_services": list(pack.local_services),
                "ux_notes": list(pack.ux_notes),
                "address_format": pack.address_format,
                "version": pack.version,
                "updated_at": pack.updated_at,
                "verification_status": pack.verification_status,
                "freshness": freshness,
                "limitations": list(pack.limitations),
                "official_sources": list(pack.official_sources),
            }
            report.policies[country] = policy
            for url in pack.official_sources:
                evidence.append({"country": country, "url": url, "source": "country_pack", "pack_version": pack.version, "updated_at": pack.updated_at, "freshness": freshness, "verification_status": pack.verification_status, "note": "Discovery reference; high-impact eligibility/tax/legal claims require official verification and qualified local review."})
        report.evidence = evidence

        routing = PaymentRoutingEngine(self.registry)
        merchant_market = context.operating_country or context.legal_entity_jurisdiction or context.primary_market
        merchant_route = routing.route_market(context, merchant_market, role="merchant", verified_eligibility=verified_eligibility, unavailable_providers=unavailable_providers)
        customer_routes: dict[str, Any] = {}
        for cc in context.customer_countries:
            if cc == "*":
                customer_routes["international"] = {"status": "requires_market_resolution", "role": "customer", "selected_provider": None, "candidates": [], "notes": ["Resolve customer countries before selecting customer-side payment methods; do not assume a single global checkout."]}
            else:
                customer_routes[cc] = routing.route_market(context, cc, role="customer", verified_eligibility=verified_eligibility, unavailable_providers=unavailable_providers)
        report.payment_routing = {"merchant": merchant_route, "customers": customer_routes, "settlement": {"currencies": list(dict.fromkeys([p.get("currency") for p in report.policies.values() if p.get("currency")])), "policy": "Each market may require a separate settlement currency/entity; verify provider settlement eligibility. No live payment activation or transaction is performed."}}
        report.localization = self.localization.build_plan(report.policies)
        report.seo = self.seo_planner.plan(context, report.policies, self.registry)
        report.questions = list(context.questions)
        report.compliance_notes = [
            "Country packs and official source links are discovery starting points, not legal, tax or financial advice.",
            "High-impact tax, privacy, consumer-protection and payment eligibility requirements are UNVERIFIED for the specific business until confirmed from current official sources and qualified local review.",
            "No payment provider is recommended as eligible until merchant/entity/settlement eligibility is explicitly verified; customer availability is not merchant eligibility.",
            "No live payment account, gateway activation, financial transaction or production data-residency change occurs without explicit approval.",
        ]
        report.research_requirements = {
            "trigger": "market-dependent decisions (payments, tax, localization, SEO, compliance, logistics)",
            "baseline": {"query_families": 5, "substantively_inspected": 30, "primary_sources": 10, "source_categories": 3, "counter_research_rounds": 3, "provider_alternatives": 3},
            "queries": [
                f"{merchant_market or 'target market'} business merchant eligibility official payment providers",
                f"{context.primary_market or 'target market'} VAT tax e-invoicing official authority",
                f"{context.primary_market or 'target market'} data protection consumer protection official regulator",
                f"{context.primary_market or 'target market'} international SEO hreflang official search documentation",
                f"{context.primary_market or 'target market'} local payment methods fees settlement alternatives limitations",
            ],
            "note": "Use DeepResearchEngine with official/local-language sources; catalog packs alone do not satisfy these numerical floors.",
        }
        return report

    def invalidate_for_change(self, old: MarketContext, new: MarketContext) -> dict[str, Any]:
        fields = ["operating_country", "legal_entity_jurisdiction", "primary_market", "customer_countries", "secondary_markets", "currency", "settlement_currencies", "interface_languages", "regulatory_jurisdictions", "deployment_region"]
        changed = [f for f in fields if getattr(old, f) != getattr(new, f)]
        invalidated: list[str] = []
        if any(f in changed for f in ("customer_countries", "primary_market", "currency", "settlement_currencies")):
            invalidated += ["payment_routing", "tax", "seo", "localization", "settlement"]
        if any(f in changed for f in ("operating_country", "legal_entity_jurisdiction", "regulatory_jurisdictions", "deployment_region")):
            invalidated += ["architecture", "payment_routing", "tax", "compliance", "settlement", "localization", "seo"]
        if any(f in changed for f in ("interface_languages",)):
            invalidated += ["localization", "seo"]
        return {
            "changed_fields": changed,
            "invalidated": sorted(set(invalidated)),
            "preserved": ["unrelated market policies", "code quality/security baseline", "completed evidence unaffected by market change"],
            "requires_replanning": bool(changed),
            "note": "Only decisions affected by changed market dimensions are invalidated; unrelated valid findings are preserved.",
        }


__all__ = ["CountryMarketIntelligence", "MarketContextResolver", "MarketIntelligenceReport", "RevalidationPolicy"]
