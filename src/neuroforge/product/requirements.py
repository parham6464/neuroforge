"""Product & business intelligence: implicit requirements, journeys, lifecycles.

The user's request is the starting point, not the complete specification.
Requirements are classified (essential / expected / optional / assumption) so
the agent can be proactive without blindly over-engineering.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from ..core.models import RequirementCategory, utc_now
from ..core.modes import normalize_text
from .domain import DomainDetection, DomainDetector, load_packs

_UNIVERSAL_REQUIREMENTS: list[dict[str, Any]] = [
    {
        "id": "universal.access_control",
        "title": "Server-side authorization on privileged and object-scoped actions",
        "title_fa": "کنترل دسترسی سمت سرور روی عملیات حساس و رکوردهای کاربران",
        "category": "essential",
        "rationale": "Hidden buttons are not security; every sensitive action needs a server-side ownership/role check.",
        "risk_if_missing": "Users can read or change other people's records by changing an id.",
        "signals": ["permission", "role", "login_required", "authorize", "owner", "staff"],
    },
    {
        "id": "universal.input_validation",
        "title": "Validate untrusted input at every trust boundary",
        "title_fa": "اعتبارسنجی ورودی نامعتبر در تمام مرزهای اعتماد",
        "category": "essential",
        "rationale": "Client-side validation is only a convenience; the server must reject malformed and hostile input.",
        "risk_if_missing": "Corrupt data, crashes and injection vulnerabilities.",
        "signals": ["validate", "validation", "serializer", "form", "schema"],
    },
    {
        "id": "universal.error_handling",
        "title": "Consistent error responses without leaking stack traces or internals",
        "title_fa": "پاسخ‌های خطای یکدست بدون افشای جزئیات داخلی",
        "category": "expected",
        "rationale": "Users need understandable failures; attackers must not learn internals.",
        "risk_if_missing": "Confusing UI and information disclosure.",
        "signals": ["error_handler", "exception_handler", "errors", "handle_error"],
    },
    {
        "id": "universal.observability",
        "title": "Structured logs/traces for important actions and failures",
        "title_fa": "لاگ و ردگیری ساختاریافته برای اقدامات مهم و خطاها",
        "category": "expected",
        "rationale": "Production issues cannot be diagnosed without evidence.",
        "risk_if_missing": "Slow incident response and invisible abuse.",
        "signals": ["logging", "logger", "trace", "monitor", "audit"],
    },
    {
        "id": "universal.backup_restore",
        "title": "Backups with a tested restore procedure for persistent data",
        "title_fa": "پشتیبان‌گیری با فرآیند بازیابی آزموده‌شده",
        "category": "expected",
        "rationale": "A backup that has never been restored is only a hope.",
        "risk_if_missing": "Permanent data loss after a bad deploy or failure.",
        "signals": ["backup", "restore", "dumpdata", "pg_dump"],
    },
]


_DOMAIN_QUESTIONS: dict[str, list[str]] = {
    "ecommerce": [
        "Which payment methods and currencies must be supported, and who is allowed to approve refunds?",
        "Which shipping methods, zones and return windows apply to the store?",
    ],
    "cafe_restaurant": [
        "Is ordering dine-in, takeaway or both, and who prepares and closes kitchen tickets?",
        "Should recipes deduct ingredient stock automatically, or is stock counted manually per shift?",
    ],
    "payments_fintech": [
        "Which gateway(s), currencies and settlement rules are used, and who approves refunds above each limit?",
        "Is identity verification (KYC) legally required in the target jurisdiction?",
    ],
    "saas_subscription": [
        "What are the plan limits, trial length and grace period after a failed renewal payment?",
        "Are plans billed monthly, annually or by metered usage, and what happens to data after cancellation?",
    ],
    "booking_reservation": [
        "What are the working hours, slot lengths, and the cancellation or no-show fee policy?",
        "Are bookings for one staff member or a shared resource (room, chair, table, equipment)?",
    ],
    "crm": [
        "Which roles can see which contacts, and what stage transitions count as a qualified lead?",
        "Is email or call integration in scope for the first release, or are notes logged manually?",
    ],
    "lms_education": [
        "Are courses paid or free, time-limited, and do they require graded assessments or certificates?",
        "Are external instructors involved, and if so how is their revenue share calculated?",
    ],
    "logistics_delivery": [
        "Which delivery types, zones and cash-on-delivery rules apply, and is the fleet internal or outsourced?",
        "Must drivers work offline in low-coverage areas, and which status updates are mandatory?",
    ],
    "healthcare_clinic": [
        "Which privacy, retention and audit rules apply in your jurisdiction, and which roles may read clinical notes?",
        "Does the clinic need insurance billing or only patient payments?",
    ],
    "social_community": [
        "Which content types and moderation rules apply, and is direct messaging part of the first release?",
        "Are profiles public by default, and what should happen to content when an account is deleted?",
    ],
}


def _signal_tokens(signal: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", signal.lower()) if len(t) >= 3]


def _signal_in_text(signal: str, normalized_text: str) -> bool:
    sig = normalize_text(signal)
    if not sig:
        return False
    if re.search(r"[\u0600-\u06FF]", sig):
        return sig in normalized_text
    # Match the full signal or all of its significant parts in the request.
    if re.search(rf"(?<![a-z0-9]){re.escape(sig)}(?![a-z0-9])", normalized_text):
        return True
    parts = sig.replace("_", " ").replace("-", " ").split()
    return bool(parts) and all(re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", normalized_text) for p in parts if len(p) >= 2)


@dataclass
class Requirement:
    id: str
    title: str
    title_fa: str
    category: RequirementCategory
    domain: str
    rationale: str = ""
    risk_if_missing: str = ""
    signals: list[str] = field(default_factory=list)
    mentioned_in_request: bool = False
    requires_confirmation: bool = False
    coverage: str = "unknown"  # covered | missing | unknown
    signal_matches: list[str] = field(default_factory=list)

    @property
    def discovered(self) -> bool:
        return not self.mentioned_in_request

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["category"] = self.category.value
        data["discovered"] = self.discovered
        return data


@dataclass
class ProductBlueprint:
    request: str
    generated_at: str = field(default_factory=utc_now)
    domains: list[DomainDetection] = field(default_factory=list)
    domain_confident: bool = False
    roles: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    requirements: list[Requirement] = field(default_factory=list)
    lifecycles: list[dict[str, Any]] = field(default_factory=list)
    journeys: list[dict[str, Any]] = field(default_factory=list)
    edge_cases: list[str] = field(default_factory=list)
    security_requirements: list[str] = field(default_factory=list)
    testing_scenarios: list[str] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)
    references: list[dict[str, str]] = field(default_factory=list)

    def by_category(self, category: RequirementCategory) -> list[Requirement]:
        return [r for r in self.requirements if r.category == category]

    @property
    def essential(self) -> list[Requirement]:
        return self.by_category(RequirementCategory.ESSENTIAL)

    @property
    def expected(self) -> list[Requirement]:
        return self.by_category(RequirementCategory.EXPECTED)

    @property
    def optional(self) -> list[Requirement]:
        return self.by_category(RequirementCategory.OPTIONAL)

    @property
    def assumptions(self) -> list[Requirement]:
        return self.by_category(RequirementCategory.ASSUMPTION)

    @property
    def discovered_requirements(self) -> list[Requirement]:
        return [r for r in self.requirements if r.discovered]

    def to_dict(self) -> dict[str, Any]:
        return {
            "request": self.request,
            "generated_at": self.generated_at,
            "domains": [d.to_dict() for d in self.domains],
            "domain_confident": self.domain_confident,
            "roles": self.roles,
            "entities": self.entities,
            "requirements": [r.to_dict() for r in self.requirements],
            "lifecycles": self.lifecycles,
            "journeys": self.journeys,
            "edge_cases": self.edge_cases,
            "security_requirements": self.security_requirements,
            "testing_scenarios": self.testing_scenarios,
            "open_questions": self.open_questions,
            "references": self.references,
        }

    def to_markdown(self) -> str:
        lines = [
            "# Product Requirements Blueprint",
            "",
            f"**Request:** {self.request}",
            "",
        ]
        if self.domains:
            lines += [
                "## Detected domains",
                "| Domain | Score | Confidence | Request signals |",
                "|---|---|---|---|",
            ]
            for d in self.domains:
                lines.append(f"| {d.title} ({d.title_fa}) | {d.score} | {d.confidence} | {', '.join(d.request_hits[:4]) or '—'} |")
            lines.append("")
            if not self.domain_confident:
                lines.append("> Domain confidence is low. Treat the discovered requirements as starting questions, not facts.")
                lines.append("")
        else:
            lines += [
                "## Detected domains",
                "No domain was confidently detected from the request or codebase. Ask the product owner what the software is for; generic quality requirements are still listed below.",
                "",
            ]
        if self.roles:
            lines.append(f"**Roles:** {', '.join(self.roles)}")
        if self.entities:
            lines.append(f"**Key entities:** {', '.join(self.entities)}")
        if self.roles or self.entities:
            lines.append("")
        lines += [
            "## Requirements",
            "",
            "| # | Category | Requirement | Mentioned? | Coverage (signal-based) |",
            "|---|---|---|---|---|",
        ]
        for i, req in enumerate(self.requirements, start=1):
            mentioned = "yes" if req.mentioned_in_request else "**discovered**"
            lines.append(f"| {i} | `{req.category.value}` | {req.title} | {mentioned} | {req.coverage} |")
        lines.append("")
        lines.append("_Coverage is inferred from identifiers/symbols and needs human verification; it is not a proof of behaviour._")
        lines.append("")
        for req in self.requirements:
            if req.discovered and req.category in {RequirementCategory.ESSENTIAL, RequirementCategory.EXPECTED}:
                lines.append(f"- **Why {req.title}?** {req.rationale} Risk if missing: {req.risk_if_missing}")
        if self.assumptions:
            lines += ["", "## Assumptions needing confirmation"]
            for req in self.assumptions:
                lines.append(f"- {req.title} — {req.rationale}")
        if self.lifecycles:
            lines += ["", "## Lifecycles"]
            for life in self.lifecycles:
                lines.append(f"### {life.get('name', 'lifecycle')} ({life.get('domain', '')})")
                states = " → ".join(life.get("states", []))
                lines.append(f"- States: `{states}`")
                for transition in life.get("transitions", []):
                    actors = ", ".join(transition.get("actors", []))
                    lines.append(f"- `{transition.get('from')}` → `{transition.get('to')}` by {actors} when {transition.get('condition', '—')}")
                if life.get("failure_handling"):
                    lines.append(f"- Failure handling: {life['failure_handling']}")
        if self.journeys:
            lines += ["", "## User journeys"]
            for journey in self.journeys:
                steps = " → ".join(journey.get("steps", []))
                lines.append(f"- **{journey.get('actor')} / {journey.get('name')}:** {steps}")
        if self.edge_cases:
            lines += ["", "## Edge cases to design and test", *[f"- {case}" for case in self.edge_cases]]
        if self.security_requirements:
            lines += ["", "## Security requirements", *[f"- {item}" for item in self.security_requirements]]
        if self.testing_scenarios:
            lines += ["", "## Testing scenarios", *[f"- {item}" for item in self.testing_scenarios]]
        if self.open_questions:
            lines += ["", "## Open questions for the product owner", *[f"- {q}" for q in self.open_questions]]
        if self.references:
            lines += ["", "## Reference sources", *[f"- [{r['title']}]({r['url']})" for r in self.references]]
        return "\n".join(lines) + "\n"


class ProductIntelligence:
    def __init__(self, packs: tuple | None = None) -> None:
        self.packs = packs or load_packs()
        self.detector = DomainDetector(self.packs)

    def analyze(
        self,
        request: str,
        codebase_terms: set[str] | None = None,
        *,
        max_domains: int = 2,
    ) -> ProductBlueprint:
        all_matches = self.detector.detect(request, codebase_terms, top=None)
        request_matched = [d for d in all_matches if d.request_hits]
        code_matched = [d for d in all_matches if d.codebase_hits]
        if request_matched:
            top_score = request_matched[0].score
            selected = [d for d in request_matched if d.score >= max(2.5, top_score * 0.5)][:max_domains]
        elif code_matched:
            top_score = code_matched[0].score
            selected = [d for d in code_matched if d.score >= max(3.0, top_score * 0.6)][:max_domains]
        else:
            selected = []
        confident = bool(selected) and selected[0].confidence != "low" and (
            bool(selected[0].request_hits) or selected[0].score >= 3.0
        )
        blueprint = ProductBlueprint(request=request, domains=selected, domain_confident=confident)
        normalized_request = normalize_text(request)
        terms = {t.lower() for t in (codebase_terms or set())}
        seen_ids: set[str] = set()
        pack_by_id = {p.id: p for p in self.packs}

        def add_requirement(raw: dict[str, Any], domain: str) -> None:
            rid = raw["id"]
            if rid in seen_ids:
                return
            seen_ids.add(rid)
            signals = list(raw.get("signals", []))
            mentioned = any(_signal_in_text(sig, normalized_request) for sig in signals)
            category = RequirementCategory(raw.get("category", "expected"))
            req = Requirement(
                id=rid,
                title=raw["title"],
                title_fa=raw.get("title_fa", ""),
                category=category,
                domain=domain,
                rationale=raw.get("rationale", ""),
                risk_if_missing=raw.get("risk_if_missing", ""),
                signals=signals,
                mentioned_in_request=mentioned,
                requires_confirmation=(category == RequirementCategory.ASSUMPTION),
            )
            if category in {RequirementCategory.ESSENTIAL, RequirementCategory.EXPECTED}:
                matches = set()
                for sig in signals:
                    for token in _signal_tokens(sig):
                        if token in terms:
                            matches.add(token)
                req.signal_matches = sorted(matches)
                req.coverage = "covered" if matches else "missing"
            else:
                req.coverage = "unknown"
            blueprint.requirements.append(req)

        for detection in selected:
            pack = pack_by_id[detection.domain]
            for role in pack.roles:
                if role not in blueprint.roles:
                    blueprint.roles.append(role)
            for entity in pack.entities:
                if entity not in blueprint.entities:
                    blueprint.entities.append(entity)
            for raw in pack.requirements:
                add_requirement(raw, pack.id)
            for lifecycle in pack.lifecycles:
                blueprint.lifecycles.append({**lifecycle, "domain": pack.id})
            for journey in pack.journeys:
                blueprint.journeys.append({**journey, "domain": pack.id})
            blueprint.edge_cases.extend(pack.edge_cases)
            blueprint.security_requirements.extend(pack.security)
            blueprint.testing_scenarios.extend(pack.testing)

        for raw in _UNIVERSAL_REQUIREMENTS:
            add_requirement(raw, "universal")

        # Stable ordering: essential, expected, optional, assumption; discovered first inside a category.
        order = {
            RequirementCategory.ESSENTIAL: 0,
            RequirementCategory.EXPECTED: 1,
            RequirementCategory.OPTIONAL: 2,
            RequirementCategory.ASSUMPTION: 3,
        }
        blueprint.requirements.sort(key=lambda r: (order[r.category], r.mentioned_in_request, r.id))

        if not selected:
            blueprint.open_questions.append("What kind of product is this (who are its users and what must it let them do end-to-end)?")
            blueprint.open_questions.append("Which operations move money, personal data or irreversible state?")
        for detection in selected:
            for question in _DOMAIN_QUESTIONS.get(detection.domain, []):
                if question not in blueprint.open_questions:
                    blueprint.open_questions.append(question)
        for req in blueprint.assumptions:
            blueprint.open_questions.append(f"Confirm whether '{req.title}' applies to this product: {req.rationale}")
        blueprint.references = [
            {"title": "OWASP Application Security Verification Standard", "url": "https://owasp.org/www-project-application-security-verification-standard/"},
            {"title": "OWASP Web Security Testing Guide", "url": "https://owasp.org/www-project-web-security-testing-guide/"},
            {"title": "EventStorming (domain discovery)", "url": "https://www.eventstorming.com/"},
            {"title": "W3C WCAG 2.2 Quick Reference", "url": "https://www.w3.org/WAI/WCAG22/quickref/"},
        ]
        return blueprint


@dataclass
class CoverageReview:
    total_assessed: int = 0
    covered: int = 0
    missing_essential: list[dict[str, str]] = field(default_factory=list)
    missing_expected: list[dict[str, str]] = field(default_factory=list)
    coverage_percent: float = 0.0
    note: str = "Signal-based review from code identifiers, routes and models; verify behaviour with tests."

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            "# Product Completeness Review",
            "",
            f"**Coverage (essential + expected):** {self.coverage_percent:.1f}% ({self.covered}/{self.total_assessed})",
            f"_{self.note}_",
            "",
        ]
        if self.missing_essential:
            lines += ["## Missing essential requirements", "| Requirement | Why it matters |", "|---|---|"]
            lines += [f"| {g['title']} | {g['risk_if_missing']} |" for g in self.missing_essential]
            lines.append("")
        if self.missing_expected:
            lines += ["## Missing expected requirements", "| Requirement | Why it matters |", "|---|---|"]
            lines += [f"| {g['title']} | {g['risk_if_missing']} |" for g in self.missing_expected]
            lines.append("")
        if not self.missing_essential and not self.missing_expected:
            lines.append("No missing essential/expected requirement signals were found. This is not proof of correctness.")
        return "\n".join(lines) + "\n"


class CompletenessReview:
    def review(self, blueprint: ProductBlueprint, codebase_terms: set[str] | None = None) -> CoverageReview:
        terms = {t.lower() for t in (codebase_terms or set())}
        review = CoverageReview()
        for req in blueprint.requirements:
            if req.category not in {RequirementCategory.ESSENTIAL, RequirementCategory.EXPECTED}:
                continue
            review.total_assessed += 1
            matches = {token for sig in req.signals for token in _signal_tokens(sig) if token in terms}
            req.signal_matches = sorted(matches)
            if matches:
                req.coverage = "covered"
                review.covered += 1
                continue
            req.coverage = "missing"
            gap = {"id": req.id, "title": req.title, "domain": req.domain, "risk_if_missing": req.risk_if_missing}
            if req.category == RequirementCategory.ESSENTIAL:
                review.missing_essential.append(gap)
            else:
                review.missing_expected.append(gap)
        review.coverage_percent = round(100.0 * review.covered / review.total_assessed, 1) if review.total_assessed else 100.0
        return review
