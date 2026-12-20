"""Context-aware technology selection with transparent, curated scoring.

IMPORTANT: scores are explicit engineering judgments (0-10) for a product
profile, not benchmark results. Documentation and APIs say so, and significant
decisions recommend a proof of concept instead of blind migration.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

CRITERIA = [
    "performance", "accuracy", "seo", "ui_power", "usability", "scalability",
    "security", "ecosystem", "maintainability", "cost_efficiency", "compatibility",
]

PRODUCT_PROFILES: dict[str, dict[str, float]] = {
    "ecommerce": {"performance": .14, "accuracy": .06, "seo": .17, "ui_power": .07, "usability": .11, "scalability": .08, "security": .13, "ecosystem": .08, "maintainability": .08, "cost_efficiency": .05, "compatibility": .03},
    "fintech": {"performance": .08, "accuracy": .20, "seo": .01, "ui_power": .03, "usability": .07, "scalability": .09, "security": .20, "ecosystem": .07, "maintainability": .15, "cost_efficiency": .04, "compatibility": .06},
    "saas": {"performance": .10, "accuracy": .06, "seo": .06, "ui_power": .07, "usability": .10, "scalability": .14, "security": .14, "ecosystem": .10, "maintainability": .13, "cost_efficiency": .06, "compatibility": .04},
    "content": {"performance": .14, "accuracy": .02, "seo": .26, "ui_power": .06, "usability": .12, "scalability": .05, "security": .07, "ecosystem": .07, "maintainability": .10, "cost_efficiency": .07, "compatibility": .04},
    "mobile": {"performance": .13, "accuracy": .08, "seo": .02, "ui_power": .15, "usability": .16, "scalability": .06, "security": .12, "ecosystem": .10, "maintainability": .08, "cost_efficiency": .05, "compatibility": .05},
    "internal": {"performance": .07, "accuracy": .09, "seo": .01, "ui_power": .05, "usability": .12, "scalability": .05, "security": .12, "ecosystem": .08, "maintainability": .18, "cost_efficiency": .15, "compatibility": .08},
}

PROFILE_ALIASES = {
    "shop": "ecommerce", "store": "ecommerce", "retail": "ecommerce", "فروشگاه": "ecommerce",
    "payments": "fintech", "payment": "fintech", "banking": "fintech", "پرداخت": "fintech",
    "subscription": "saas", "b2b": "saas", "اشتراکی": "saas",
    "blog": "content", "media": "content", "seo": "content", "وبلاگ": "content",
    "app": "mobile", "flutter": "mobile", "موبایل": "mobile",
    "admin": "internal", "dashboard": "internal", "tool": "internal", "داشبورد": "internal",
}


def _scores(**overrides: int) -> dict[str, int]:
    base = {criterion: 5 for criterion in CRITERIA}
    unknown = set(overrides) - set(CRITERIA)
    if unknown:
        raise ValueError(f"unknown criteria: {sorted(unknown)}")
    base.update(overrides)
    return base


@dataclass
class TechOption:
    layer: str
    name: str
    summary: str
    risks: list[str]
    scores: dict[str, int]
    sources: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _option(layer: str, name: str, summary: str, risks: list[str], sources: list[str], **scores: int) -> TechOption:
    return TechOption(layer=layer, name=name, summary=summary, risks=risks, scores=_scores(**scores), sources=sources)


CATALOG: dict[str, list[TechOption]] = {
    "backend": [
        _option(
            "backend", "Django",
            "Batteries-included Python framework: ORM, migrations, auth, admin and mature security defaults. Strong for content, commerce and admin-heavy products; SSR templates or DRF APIs.",
            ["Monolithic conventions require discipline in large teams", "Request/response model is synchronous unless paired with async/queue tooling"],
            ["https://docs.djangoproject.com/en/stable/"],
            performance=6, accuracy=8, seo=7, ui_power=5, usability=6, scalability=6, security=9, ecosystem=9, maintainability=8, cost_efficiency=8, compatibility=7,
        ),
        _option(
            "backend", "FastAPI",
            "Async Python API framework with type-hint validation and OpenAPI docs. Fits JSON APIs and Flutter/SPA clients; ORM, admin and auth are assembled separately.",
            ["You own auth, admin, migrations and architecture choices", "Async code can hide blocking calls that stall the event loop"],
            ["https://fastapi.tiangolo.com/"],
            performance=8, accuracy=7, seo=4, ui_power=3, usability=4, scalability=8, security=7, ecosystem=7, maintainability=7, cost_efficiency=7, compatibility=6,
        ),
        _option(
            "backend", "Flask",
            "Minimal Python framework. Flexible and easy to learn, but auth, admin, ORM and API conventions come from add-ons you choose.",
            ["Easy to accumulate inconsistent ad-hoc extensions", "Fewer built-in security defaults than Django"],
            ["https://flask.palletsprojects.com/"],
            performance=6, accuracy=6, seo=5, ui_power=3, usability=5, scalability=6, security=6, ecosystem=7, maintainability=6, cost_efficiency=8, compatibility=6,
        ),
        _option(
            "backend", "Node.js (NestJS or Express)",
            "JavaScript/TypeScript backend. Allows one language across frontend/backend and strong real-time support; Express is minimal, NestJS is structured.",
            ["Express leaves structure and security wiring to you", "CPU-heavy work blocks the event loop; use workers"],
            ["https://nodejs.org/en/docs", "https://docs.nestjs.com/"],
            performance=8, accuracy=6, seo=6, ui_power=6, usability=5, scalability=8, security=6, ecosystem=9, maintainability=7, cost_efficiency=7, compatibility=7,
        ),
    ],
    "frontend": [
        _option(
            "frontend", "Next.js (React)",
            "Production React framework with SSR/SSG, routing and image handling. Strong SEO plus a rich component ecosystem for interactive products.",
            ["More build/deploy moving parts than server templates", "Server/client boundary mistakes can leak secrets or bloat bundles"],
            ["https://nextjs.org/docs"],
            performance=8, accuracy=5, seo=9, ui_power=9, usability=7, scalability=7, security=7, ecosystem=9, maintainability=7, cost_efficiency=6, compatibility=7,
        ),
        _option(
            "frontend", "React SPA (Vite)",
            "Client-rendered single-page app. Excellent for highly interactive dashboards and authenticated tools where search indexing is irrelevant.",
            ["Client rendering makes public-page SEO harder", "Auth and data loading live entirely in the browser layer"],
            ["https://react.dev/", "https://vite.dev/"],
            performance=6, accuracy=5, seo=3, ui_power=9, usability=7, scalability=6, security=6, ecosystem=9, maintainability=6, cost_efficiency=7, compatibility=6,
        ),
        _option(
            "frontend", "Django templates + HTMX",
            "Server-rendered HTML with progressive enhancement using HTMX or small JS. Excellent SEO, minimal moving parts and low operational cost.",
            ["Not ideal for offline or highly stateful desktop-like interactions", "Frontend logic is split across server templates"],
            ["https://docs.djangoproject.com/en/stable/ref/templates/", "https://htmx.org/docs/"],
            performance=7, accuracy=5, seo=9, ui_power=6, usability=7, scalability=6, security=8, ecosystem=6, maintainability=8, cost_efficiency=9, compatibility=7,
        ),
        _option(
            "frontend", "Vue / Nuxt",
            "Vue with Nuxt for SSR/SSG. Balanced developer experience and strong rendering/SEO with a large ecosystem.",
            ["Smaller ecosystem than React in some regions", "Two frameworks (Vue and Nuxt) add conceptual overhead"],
            ["https://nuxt.com/docs", "https://vuejs.org/guide/introduction.html"],
            performance=8, accuracy=5, seo=9, ui_power=8, usability=7, scalability=7, security=7, ecosystem=8, maintainability=7, cost_efficiency=6, compatibility=6,
        ),
    ],
    "mobile": [
        _option(
            "mobile", "Flutter",
            "Single Dart codebase for Android, iOS, web and desktop with a consistent custom-rendering UI. Strong for interactive consumer apps.",
            ["Larger app size and custom rendering can differ from native widgets", "Dart ecosystem/recruitment is smaller than JS or native"],
            ["https://docs.flutter.dev/"],
            performance=8, accuracy=7, seo=3, ui_power=9, usability=8, scalability=7, security=7, ecosystem=8, maintainability=7, cost_efficiency=6, compatibility=8,
        ),
        _option(
            "mobile", "React Native",
            "TypeScript mobile apps sharing logic with web teams, with native modules available for platform-specific capabilities.",
            ["Native module upgrades can lag platform releases", "Performance requires attention for animation-heavy screens"],
            ["https://reactnative.dev/docs/getting-started"],
            performance=7, accuracy=6, seo=2, ui_power=7, usability=7, scalability=7, security=6, ecosystem=8, maintainability=6, cost_efficiency=7, compatibility=7,
        ),
        _option(
            "mobile", "Native (Kotlin + Swift)",
            "Best platform integration and predictable performance, at the cost of two codebases and two skill sets.",
            ["Highest development and maintenance cost", "Feature parity takes longer to ship"],
            ["https://developer.android.com/", "https://developer.apple.com/documentation/"],
            performance=9, accuracy=8, seo=2, ui_power=9, usability=8, scalability=7, security=8, ecosystem=8, maintainability=5, cost_efficiency=3, compatibility=10,
        ),
    ],
    "database": [
        _option(
            "database", "PostgreSQL",
            "Mature relational database with strong constraints, transactions, indexing, JSONB and full-text search. The safe default for transactional applications.",
            ["Requires operational care (backups, connections, upgrades)", "Not a document store first; schema changes still need migrations"],
            ["https://www.postgresql.org/docs/current/"],
            performance=8, accuracy=10, seo=1, ui_power=1, usability=6, scalability=9, security=9, ecosystem=9, maintainability=7, cost_efficiency=8, compatibility=8,
        ),
        _option(
            "database", "MySQL / MariaDB",
            "Mature relational database, widely available on shared and managed hosting, with good read performance.",
            ["Feature and licensing differences between MySQL and MariaDB", "Some advanced SQL features are less expressive than PostgreSQL"],
            ["https://dev.mysql.com/doc/"],
            performance=8, accuracy=8, seo=1, ui_power=1, usability=6, scalability=8, security=8, ecosystem=8, maintainability=7, cost_efficiency=8, compatibility=8,
        ),
        _option(
            "database", "SQLite",
            "Zero-operations single-file database with excellent reliability. Great for tests, embedded and single-node apps with light concurrent writes.",
            ["Single writer limits high-concurrency production writes", "Not shared across multiple application servers without replication"],
            ["https://sqlite.org/docs.html"],
            performance=7, accuracy=7, seo=1, ui_power=1, usability=9, scalability=3, security=6, ecosystem=7, maintainability=9, cost_efficiency=10, compatibility=8,
        ),
        _option(
            "database", "MongoDB",
            "Document database with flexible schemas and horizontal sharding. Fits genuinely document-shaped data and evolving ingestion.",
            ["Relational reporting and multi-entity constraints are harder", "Schema discipline must be enforced by application code"],
            ["https://www.mongodb.com/docs/"],
            performance=7, accuracy=6, seo=1, ui_power=1, usability=6, scalability=8, security=6, ecosystem=7, maintainability=6, cost_efficiency=6, compatibility=6,
        ),
    ],
    "infrastructure": [
        _option(
            "infrastructure", "Single VPS + Docker Compose",
            "One or two servers with containers and a reverse proxy. Simplest way to reach production with backups, HTTPS and process supervision.",
            ["Manual failover; a single server is a single point of failure", "Vertical scaling limit and self-managed patching"],
            ["https://docs.docker.com/compose/"],
            performance=6, accuracy=5, seo=5, ui_power=5, usability=6, scalability=4, security=6, ecosystem=8, maintainability=8, cost_efficiency=9, compatibility=8,
        ),
        _option(
            "infrastructure", "Managed PaaS / managed containers",
            "Cloud provider runs HTTPS, scaling and patching while the team deploys containers or apps.",
            ["Recurring cost and provider lock-in", "Less control over networking and background workers"],
            ["https://docs.docker.com/"],
            performance=7, accuracy=5, seo=5, ui_power=5, usability=8, scalability=8, security=8, ecosystem=8, maintainability=9, cost_efficiency=6, compatibility=7,
        ),
        _option(
            "infrastructure", "Kubernetes",
            "Container orchestration for many services and teams needing autoscaling, rollout control and self-healing.",
            ["High operational complexity for small teams", "Cost and cognitive overhead often exceed value at small scale"],
            ["https://kubernetes.io/docs/home/"],
            performance=8, accuracy=5, seo=5, ui_power=5, usability=4, scalability=10, security=7, ecosystem=9, maintainability=5, cost_efficiency=3, compatibility=6,
        ),
        _option(
            "infrastructure", "Serverless functions",
            "Event-driven functions scaling to zero. Good for spiky workloads and background glue; less suited to long-lived WebSockets or heavy jobs.",
            ["Cold starts and execution time limits", "Harder local reproduction and vendor coupling"],
            ["https://docs.docker.com/"],
            performance=7, accuracy=5, seo=5, ui_power=5, usability=6, scalability=9, security=8, ecosystem=7, maintainability=7, cost_efficiency=6, compatibility=5,
        ),
    ],
}

DEFAULT_LAYERS = ["backend", "frontend", "mobile", "database", "infrastructure"]


def resolve_profile(product_type: str) -> str:
    key = product_type.strip().lower()
    key = PROFILE_ALIASES.get(key, key)
    if key not in PRODUCT_PROFILES:
        raise KeyError(f"unknown product profile '{product_type}'; choose from {sorted(PRODUCT_PROFILES)}")
    return key


@dataclass
class RankedOption:
    name: str
    score: float
    strongest: list[str]
    summary: str
    risks: list[str]
    sources: list[str]
    in_current_stack: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TechnologyRecommendation:
    layer: str
    product_type: str
    weights: dict[str, float]
    ranked: list[RankedOption]
    caveat: str = (
        "Scores are curated engineering judgements for this product profile, not measured benchmarks. "
        "Run a small proof of concept before a high-cost migration."
    )
    evaluated_at: str = field(default_factory=lambda: date.today().isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            f"## {self.layer.title()} — profile `{self.product_type}`",
            "",
            "| Rank | Option | Weighted score /100 | Strongest weighted criteria | In current stack |",
            "|---|---|---|---|---|",
        ]
        for i, option in enumerate(self.ranked, start=1):
            lines.append(
                f"| {i} | {option.name} | {option.score:.1f} | {', '.join(option.strongest) or '—'} | {'yes' if option.in_current_stack else 'no'} |"
            )
        if self.ranked:
            top = self.ranked[0]
            lines += ["", f"**Recommended:** {top.name} — {top.summary}", "", f"_Caveat: {self.caveat}_"]
        return "\n".join(lines) + "\n"

    def to_tdr(self, decision_id: str = "TDR-0001") -> str:
        lines = [
            f"# Technology Decision Record {decision_id}",
            "",
            f"- **Layer:** {self.layer}",
            f"- **Product profile:** {self.product_type}",
            f"- **Date of evaluation:** {self.evaluated_at}",
            "- **Confidence:** curated estimate — not benchmarked on this project",
            f"- **Selected (highest weighted score):** {self.ranked[0].name if self.ranked else 'none'}",
            "",
            "## Problem and requirements",
            f"Select the most suitable {self.layer} technology for this product profile, balancing all criteria below. Reassess only when requirements, security or measured limits justify migration.",
            "",
            "## Evaluation criteria and weights",
            "",
            "| Criterion | Weight |",
            "|---|---|",
            *[f"| {criterion} | {weight:.0%} |" for criterion, weight in self.weights.items()],
            "",
            "## Weighted comparison",
            "",
            "| Option | Score /100 | Summary | Main risks |",
            "|---|---|---|---|",
        ]
        for option in self.ranked:
            lines.append(f"| {option.name} | {option.score:.1f} | {option.summary} | {'; '.join(option.risks)} |")
        lines += ["", "## Rationale and rejected alternatives"]
        for option in self.ranked[1:]:
            delta = self.ranked[0].score - option.score
            lines.append(f"- **{option.name}** scored {delta:.1f} points lower for this profile. Trade-off to consider: {option.risks[0] if option.risks else 'no recorded risk'}.")
        lines += [
            "",
            "## Risks, limitations and migration considerations",
            *[f"- {risk}" for risk in (self.ranked[0].risks if self.ranked else [])],
            "- Do not migrate solely because a newer technology is popular; compare measured pain against migration cost.",
            "",
            "## Sources",
        ]
        sources = sorted({src for option in self.ranked[:2] for src in option.sources})
        lines += [f"- {src}" for src in sources]
        lines += ["", f"_{self.caveat}_"]
        return "\n".join(lines) + "\n"


class TechnologySelector:
    def __init__(self, catalog: dict[str, list[TechOption]] | None = None) -> None:
        self.catalog = catalog or CATALOG

    def layers(self) -> list[str]:
        return sorted(self.catalog)

    def weights_for(self, product_type: str) -> tuple[str, dict[str, float]]:
        profile = resolve_profile(product_type)
        weights = dict(PRODUCT_PROFILES[profile])
        total = sum(weights.values())
        return profile, {k: v / total for k, v in weights.items()}

    def recommend(
        self,
        layer: str,
        product_type: str,
        *,
        current_stack: list[str] | None = None,
        top_n: int = 4,
    ) -> TechnologyRecommendation:
        if layer not in self.catalog:
            raise KeyError(f"unknown layer '{layer}'; choose from {sorted(self.catalog)}")
        profile, weights = self.weights_for(product_type)
        current = {c.lower() for c in (current_stack or [])}
        ranked: list[RankedOption] = []
        for option in self.catalog[layer]:
            total = sum(weights[c] * option.scores[c] for c in CRITERIA)
            score = round(total / sum(weights.values()) * 10, 1)
            contributes = sorted(
                ((weights[c] * option.scores[c], c) for c in CRITERIA if option.scores[c] >= 7 and weights[c] >= 0.05),
                reverse=True,
            )
            ranked.append(
                RankedOption(
                    name=option.name,
                    score=score,
                    strongest=[c for _, c in contributes[:3]],
                    summary=option.summary,
                    risks=option.risks,
                    sources=option.sources,
                    in_current_stack=option.name.lower() in current,
                )
            )
        ranked.sort(key=lambda o: (-o.score, o.name))
        return TechnologyRecommendation(layer=layer, product_type=profile, weights=weights, ranked=ranked[:top_n])

    def evaluate_all(self, product_type: str, *, current_stack: list[str] | None = None) -> list[TechnologyRecommendation]:
        return [self.recommend(layer, product_type, current_stack=current_stack) for layer in DEFAULT_LAYERS if layer in self.catalog]


class TechnologyRadar:
    """A living map: adopt / trial / assess / hold, grounded in selector output."""

    RINGS = ("adopt", "trial", "assess", "hold")

    def build(
        self,
        *,
        product_type: str = "internal",
        current_stack: list[str] | None = None,
        selector: TechnologySelector | None = None,
    ) -> dict[str, Any]:
        selector = selector or TechnologySelector()
        try:
            profile = resolve_profile(product_type)
        except KeyError:
            profile = "internal"
        entries: list[dict[str, str]] = []
        seen: set[str] = set()
        for layer in DEFAULT_LAYERS:
            if layer not in selector.catalog:
                continue
            recommendation = selector.recommend(layer, profile, current_stack=current_stack)
            for rank, option in enumerate(recommendation.ranked[:3]):
                if option.name in seen:
                    continue
                seen.add(option.name)
                if option.in_current_stack:
                    ring, reason = "adopt", "already used in this project"
                elif rank == 0:
                    ring, reason = "trial", f"top weighted choice for {profile}; validate with a small proof of concept"
                elif option.score >= recommendation.ranked[0].score - 8:
                    ring, reason = "assess", "competitive alternative; watch until requirements justify evaluation"
                else:
                    ring, reason = "assess", "lower fit for the current profile"
                entries.append({"technology": option.name, "layer": layer, "ring": ring, "score": f"{option.score:.1f}", "reason": reason})
        hold = [
            {"technology": "End-of-life runtimes (e.g. Python 2.7, unsupported Node/PHP releases)", "layer": "all", "ring": "hold", "reason": "no security patches; upgrade before building on them"},
            {"technology": "Custom password hashing or hand-rolled cryptography", "layer": "security", "ring": "hold", "reason": "use the framework or a maintained library"},
            {"technology": "Unmaintained packages with open critical advisories", "layer": "all", "ring": "hold", "reason": "no upstream fixes; replace or isolate with evidence"},
        ]
        entries.extend(hold)
        return {"product_type": profile, "current_stack": sorted(current_stack or []), "rings": list(self.RINGS), "entries": entries}

    def to_markdown(self, radar: dict[str, Any]) -> str:
        lines = [
            "# Technology Radar",
            "",
            f"Profile: `{radar['product_type']}`  •  Current stack: {', '.join(radar['current_stack']) or '_not supplied_'}",
            "",
            "| Ring | Technology | Layer | Score | Reason |",
            "|---|---|---|---|---|",
        ]
        for ring in self.RINGS:
            for entry in [e for e in radar["entries"] if e["ring"] == ring]:
                lines.append(f"| {ring} | {entry['technology']} | {entry['layer']} | {entry.get('score', '—')} | {entry['reason']} |")
        return "\n".join(lines) + "\n"
