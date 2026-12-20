"""Deterministic, behavior-oriented test-need discovery.

This planner proposes what should be tested from observed product artifacts.
It does not pretend that a generated test validates behavior unless it is executed.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from ..intelligence.codebase import CodebaseIndex
from ..workspace import read_text_safe

WEB_INPUT_CASES = (
    "empty input",
    "invalid input",
    "boundary values",
    "duplicate submission",
    "long input",
    "Unicode and Persian/multilingual content",
    "unexpected values",
    "malicious input",
    "authorization boundary",
)


@dataclass
class TestNeed:
    id: str
    title: str
    category: str  # unit | integration | api | database | browser | e2e | responsive | accessibility | security | performance | regression | build | deployment
    priority: str  # critical | high | medium | low
    rationale: str
    source: list[str] = field(default_factory=list)
    suggested_inputs: list[str] = field(default_factory=list)
    existing_coverage: bool = False
    kind: str = "planned"  # planned | existing_signal
    expected_behavior: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TestPlan:
    root: str
    needs: list[TestNeed] = field(default_factory=list)
    test_files: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def by_category(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for need in self.needs:
            counts[need.category] = counts.get(need.category, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {"root": self.root, "needs": [n.to_dict() for n in self.needs], "by_category": self.by_category(), "test_files": list(self.test_files), "notes": list(self.notes)}


class TestPlanner:
    def plan(self, index: CodebaseIndex, *, request: str = "") -> TestPlan:
        root = index.root
        analyses = index.load_analyses()
        test_files = index.test_files()
        plan = TestPlan(root=str(root), test_files=test_files)
        has_tests = bool(test_files)
        request_lower = request.lower()
        seen: set[str] = set()

        def add(id: str, title: str, category: str, priority: str, rationale: str, source: list[str], *, inputs: list[str] | None = None, behavior: str = "") -> None:
            if id in seen:
                return
            seen.add(id)
            plan.needs.append(TestNeed(id=id, title=title, category=category, priority=priority, rationale=rationale, source=source[:8], suggested_inputs=list(inputs or []), existing_coverage=has_tests, kind="planned", expected_behavior=behavior))

        # Models and invariants
        models = index.models()
        if models:
            names = [str(m.get("name") or m.get("class") or "model") for m in models[:8]]
            files = sorted({str(m.get("file") or m.get("path") or "") for m in models if m.get("file") or m.get("path")})
            add("model:invariants", f"Database constraints and lifecycle invariants for {', '.join(names[:3])}", "database", "high", "Persisted models need tests for valid/invalid states, defaults, uniqueness and transaction rollback.", files, inputs=["missing required fields", "duplicate unique keys", "boundary numeric values", "invalid state transition"], behavior="Invalid writes leave persisted state unchanged; valid writes survive reload.")
            add("model:boundaries", "Model boundary and Unicode validation", "unit", "medium", "Validation rules must hold for empty, long, malformed and multilingual values.", files, inputs=WEB_INPUT_CASES)
        # Routes / API contracts
        routes = index.routes()
        if routes:
            route_files = sorted({str(r.get("file") or r.get("path") or "") for r in routes if r.get("file") or r.get("path")})
            paths = [str(r.get("path") or "") for r in routes[:6] if r.get("path")]
            add("api:contracts", f"API behavior for {len(routes)} discovered route(s)", "api", "high", "Routes need success, validation failure, not-found and method-not-allowed checks rather than only status-code snapshots.", route_files, inputs=[*WEB_INPUT_CASES, *paths[:3]], behavior="Valid requests persist expected results; invalid input returns a documented 4xx and never a 500.")
            add("api:authz", "Authorization and object ownership on API routes", "security", "critical", "Every privileged or object-scoped endpoint needs negative tests for anonymous, other-user and insufficient-role access.", route_files, behavior="Unauthorized callers cannot read or mutate another subject's data.")
        # Forms / serializers / templates
        form_files = [rel for rel, a in analyses.items() if a.language == "python" and re.search(r"(?:^|/)(?:forms|serializers|schemas)\.py$", rel)]
        if form_files:
            add("forms:validation", "Form and serializer boundary validation", "integration", "high", "Server-side forms and serializers are trust boundaries.", form_files, inputs=WEB_INPUT_CASES, behavior="Invalid submissions are rejected with field errors; duplicate submissions are idempotent or safely rejected.")
        # Frontend, pages, browser journeys
        frontend_markers = [rel for rel, a in analyses.items() if a.language in {"javascript", "typescript", "dart", "vue", "svelte"} or rel.endswith((".html", ".tsx", ".jsx"))]
        template_files = [rel for rel in analyses if rel.endswith((".html", ".htm"))]
        if template_files or frontend_markers:
            sources = (template_files or frontend_markers)[:8]
            add("browser:journey", "Critical browser journey: load → interact → submit → confirmation", "browser", "high", "User-facing workflows need real-browser navigation and console/network assertions.", sources, behavior="No console errors, failed network requests or broken images during the critical journey.")
            add("browser:responsive", "Responsive layout at mobile and desktop widths", "responsive", "high", "Overflow and hidden controls must be checked with real layout metrics.", sources, inputs=["320px", "390px", "768px", "1440px"], behavior="No horizontal overflow, overlapping controls or unreadable primary content.")
            add("browser:a11y", "Accessible names, labels, focus order and contrast", "accessibility", "medium", "Interactive controls need programmatic names and keyboard access.", sources, behavior="Inputs have labels, icon buttons have names and keyboard focus reaches every action.")
            if re.search(r"(?:fetch|axios|http\.|dio\.|/api/)", "\n".join((read_text_safe(root / f) or "")[:12000] for f in frontend_markers[:20])):
                add("frontend:backend-contract", "Frontend/backend API payload and error-handling contract", "integration", "high", "Client calls must match server request/response and error shapes.", frontend_markers[:6], behavior="Loading, empty, error and success responses are handled without uncaught exceptions.")
        # Auth / permission / security sensitive code
        auth_files = [rel for rel, analysis in analyses.items() if analysis.language == "python" and re.search(r"\b(?:login_required|permission_required|IsAuthenticated|AllowAny|request\.user|authenticate|Authorization|Bearer)\b", (read_text_safe(root / rel) or "")[:150_000])]
        if auth_files:
            add("security:auth-boundaries", "Authentication and role boundaries", "security", "critical", "Permission helpers were observed; missing checks are only detectable with negative authorization tests.", auth_files, inputs=["anonymous", "wrong role", "other owner's object", "expired session"], behavior="Denied actions never leak data or mutate state.")
        # Static security and configuration
        add("security:input-and-secrets", "Malicious input, secret exposure and unsafe configuration checks", "security", "high", "Security is a permanent engineering responsibility even when not mentioned by the user.", [], inputs=["SQL/HTML/path injection payloads", "oversized upload", "debug error response"], behavior="Inputs are rejected or neutralized; secrets and stack traces are not exposed.")
        # Performance signals from source text
        orm_files: list[str] = []
        for rel, analysis in analyses.items():
            if analysis.language != "python":
                continue
            text = read_text_safe(root / rel) or ""
            if ("objects.get(" in text or ".filter(" in text or "session.query(" in text) and ("for " in text):
                orm_files.append(rel)
        if orm_files:
            add("performance:query-count", "Database query count / N+1 regression", "performance", "medium", "Loops around ORM lookups can create N+1 queries.", orm_files[:8], behavior="Query count stays bounded as related row count grows; measured latency does not scale linearly with row count.")
        # Business rules explicitly present in the request
        if re.search(r"(discount|tax|total|price|refund|payment|inventory|stock|booking|expire|limit|discount|تخفیف|مالیات|موجودی|سفارش)", request_lower):
            add("business:rules", "Business rule examples and counterexamples", "regression", "critical", "The request names a business-sensitive behavior that must be validated independently from implementation details.", [], inputs=["normal case", "boundary case", "zero/negative value", "rounding case", "concurrent or duplicate request"], behavior="Expected totals, limits and lifecycle transitions match domain rules, not merely the current implementation.")
        add("security:dependency-and-static", "Dependency vulnerability and static security evidence", "security", "medium", "Dependency and static scans must be executed or explicitly reported as blocked/needs external verification.", [], behavior="No unresolved high/critical finding; offline scans are never reported as a clean vulnerability result.")
        if any(rel.endswith(("Dockerfile", "docker-compose.yml", "render.yaml", "Procfile")) for rel in analyses):
            add("deployment:readiness", "Build, configuration and deployment-readiness smoke check", "deployment", "medium", "Deployable artifacts need build/startup/config checks.", [rel for rel in analyses if rel.endswith(("Dockerfile", "docker-compose.yml", "render.yaml", "Procfile"))][:5], behavior="Build succeeds and required runtime configuration fails fast when missing.")
        if not has_tests:
            plan.notes.append("No existing test files were found. The plan lists behavioral needs, not executed coverage.")
        plan.needs.sort(key=lambda need: {"critical": 0, "high": 1, "medium": 2, "low": 3}[need.priority])
        return plan

    @staticmethod
    def missing_categories(plan: TestPlan, executed_categories: set[str]) -> list[str]:
        return sorted({need.category for need in plan.needs if need.category not in executed_categories})


__all__ = ["TestNeed", "TestPlan", "TestPlanner", "WEB_INPUT_CASES"]
