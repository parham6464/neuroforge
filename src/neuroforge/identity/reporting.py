"""AI-First, two-level engineering reporting and provider-independent role contract."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ..assist.sovereignty import (
    ANTI_PATTERNS,
    ASSISTANCE_MODEL,
    ASSISTANCE_PRINCIPLES,
    COGNITIVE_SOVEREIGNTY,
    HUMAN_AUTHORITY,
    render_assistance_contract,
)
from ..core.models import utc_now

IDENTITY_STATEMENT = (
    "AI-First, NeuroForge-Assisted: the AI is the engineering lead; NeuroForge is an optional, "
    "model-independent assistance and oversight layer."
)
IDENTITY_PRINCIPLES = (
    "Cognitive sovereignty: the AI owns intent, reasoning, strategy, tool choice, implementation judgment and final decisions.",
    "Non-exclusive assistance: NeuroForge tools, DEO suggestions and task graphs are optional; native host tools and other methods remain valid.",
    "Proactive blind-spot awareness: remind the AI about likely omissions without turning every reminder into a mandatory task.",
    "Evidence-based oversight: separate observed facts, verified results, inferences and hypotheses; tool output is evidence to evaluate, not unquestionable truth.",
    "Human authority: safety rules and approval boundaries for protected operations remain mandatory.",
    "Technical honesty: never fabricate execution, evidence, human validation or completion.",
)

REPORT_CATEGORIES = (
    "CONFIRMED_BUG",
    "CONFIRMED_SECURITY_ISSUE",
    "CONFIRMED_PERFORMANCE_ISSUE",
    "FUNCTIONAL_GAP",
    "QUALITY_GAP",
    "POTENTIAL_RISK",
    "UNVERIFIED_HYPOTHESIS",
    "PRODUCT_OPPORTUNITY",
    "USER_DECISION_REQUIRED",
)
_CONFIRMED_CATEGORIES = {"CONFIRMED_BUG", "CONFIRMED_SECURITY_ISSUE", "CONFIRMED_PERFORMANCE_ISSUE"}
_NON_ACTION_CATEGORIES = {"POTENTIAL_RISK", "UNVERIFIED_HYPOTHESIS", "PRODUCT_OPPORTUNITY", "USER_DECISION_REQUIRED"}
_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
_IMPACT_BY_CATEGORY = {
    "CONFIRMED_BUG": "Users or maintainers can hit incorrect behavior, and the failing check weakens confidence in releases.",
    "CONFIRMED_SECURITY_ISSUE": "The vulnerable component can expose users or data; patching and retesting reduces known risk.",
    "CONFIRMED_PERFORMANCE_ISSUE": "Users may wait longer or consume more resources on the affected path.",
    "FUNCTIONAL_GAP": "A required workflow or expected behavior is missing for users.",
    "QUALITY_GAP": "Maintenance and automated checks become less reliable, so regressions can slip through unnoticed.",
    "POTENTIAL_RISK": "If confirmed, it could affect reliability, security or user trust; it is not yet proven.",
    "UNVERIFIED_HYPOTHESIS": "No conclusion or fix should be based on this until it is tested against evidence.",
    "PRODUCT_OPPORTUNITY": "This could improve the product, but it is an option rather than a defect.",
    "USER_DECISION_REQUIRED": "Work cannot be chosen or completed safely until the accountable human decides.",
}

# Collaboration contract shared by deterministic agents and every optional LLM provider.
ROLE_CONTRACTS: dict[str, dict[str, Any]] = {
    "product_architect": {"owns": ["product scope", "implicit requirements", "acceptance criteria"], "must_not": ["invent obligations that change product direction without confirmation"], "evidence": ["requirement blueprint", "confidence and assumptions"]},
    "domain_analyst": {"owns": ["business rules", "lifecycle edge cases", "role permissions"], "must_not": ["treat guesses as confirmed rules"], "evidence": ["rule source", "affected journey"]},
    "investigator": {"owns": ["reproduction", "root cause", "competing hypotheses"], "must_not": ["declare a cause without reproduction or concrete code evidence"], "evidence": ["diagnostic output", "file references"]},
    "software_architect": {"owns": ["module boundaries", "trade-offs", "migration risk"], "must_not": ["rewrite working architecture for fashion"], "evidence": ["dependency/impact analysis", "alternatives considered"]},
    "implementer": {"owns": ["targeted reversible changes", "regression tests"], "must_not": ["judge its own work as complete", "weaken checks or touch protected files"], "evidence": ["diff", "targeted test output"]},
    "code_reviewer": {"owns": ["independent diff review", "scope, security and anti-shortcut checks"], "must_not": ["rubber-stamp without reading the actual diff"], "evidence": ["reviewed files", "verdict and blockers"]},
    "qa_engineer": {"owns": ["test selection", "reproduction and regression evidence"], "must_not": ["claim unexecuted checks passed"], "evidence": ["executed commands", "pass/fail counts"]},
    "security_auditor": {"owns": ["secret, dependency and static-risk review"], "must_not": ["expose secrets in findings"], "evidence": ["scanner output", "remediation guidance"]},
    "performance_engineer": {"owns": ["measured bottlenecks", "correctness-preserving optimization"], "must_not": ["add caching/indexing without evidence and trade-off review"], "evidence": ["measurement", "before/after result"]},
    "ux_accessibility_reviewer": {"owns": ["responsive, accessibility and interaction checks"], "must_not": ["claim visual correctness without rendering evidence"], "evidence": ["browser viewport results", "accessibility findings"]},
    "release_engineer": {"owns": ["build/package/deployment readiness"], "must_not": ["deploy or publish without approval"], "evidence": ["build output", "readiness gaps and runbook"]},
}


@dataclass
class ReportFinding:
    """A human-readable, evidence-linked finding with explicit category and action."""

    id: str
    category: str
    severity: str
    title: str
    what_is_wrong: str
    where: str = ""
    why_it_matters: str = ""
    impact: str = ""
    how_discovered: str = ""
    confirmed: bool = False
    evidence: list[str] = field(default_factory=list)
    recommended_action: str = ""
    can_ai_fix_independently: bool = False
    requires_human_approval: bool = False
    verification_plan: str = ""
    affected_files: list[str] = field(default_factory=list)
    auto_fixable: bool = False
    validation_status: str = "unverified"

    def __post_init__(self) -> None:
        if self.category not in REPORT_CATEGORIES:
            raise ValueError(f"unknown report category: {self.category}")
        if self.category in _NON_ACTION_CATEGORIES:
            self.confirmed = False
        elif self.category in _CONFIRMED_CATEGORIES:
            self.confirmed = True
        if not self.why_it_matters:
            self.why_it_matters = self.impact or _IMPACT_BY_CATEGORY[self.category]
        if not self.impact:
            self.impact = _IMPACT_BY_CATEGORY[self.category]
        if not self.verification_plan:
            self.verification_plan = "Re-run the check that produced this finding and the affected regression tests after the change."
        if not self.validation_status or self.validation_status == "unverified":
            self.validation_status = "confirmed_by_observation" if self.confirmed else "unverified"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def classify_finding(finding: dict[str, Any]) -> str:
    """Map a raw finding to the explicit report categories without mixing opportunities with bugs."""
    explicit = str(finding.get("category") or "")
    if explicit in REPORT_CATEGORIES:
        return explicit
    title = str(finding.get("title") or "")
    message = str(finding.get("message") or finding.get("detail") or "")
    text = f"{title} {message}".lower()
    severity = str(finding.get("severity") or "medium").lower()
    if explicit in {"static-security", "security"}:
        return "CONFIRMED_SECURITY_ISSUE" if finding.get("blocks_completion") and severity in {"high", "critical"} and finding.get("confirmed") else "POTENTIAL_RISK"
    if explicit == "dependency":
        if "vulnerab" in text or "advisory" in text or "osv" in text:
            return "CONFIRMED_SECURITY_ISSUE"
        if "conflict" in text or "malformed" in text:
            return "CONFIRMED_BUG"
        return "POTENTIAL_RISK"
    if explicit in {"lint", "tests", "quality_gate", "review", "verification"}:
        return "CONFIRMED_BUG"
    if explicit == "performance":
        return "CONFIRMED_PERFORMANCE_ISSUE" if finding.get("measured") or finding.get("confirmed") else "POTENTIAL_RISK"
    if explicit == "research":
        return "UNVERIFIED_HYPOTHESIS"
    if explicit == "encoding":
        return "QUALITY_GAP"
    if explicit in {"coverage", "maintenance", "documentation", "accessibility", "seo", "test_quality"}:
        return "QUALITY_GAP"
    if explicit in {"opportunity", "feature", "optional"}:
        return "PRODUCT_OPPORTUNITY"
    if explicit in {"decision", "question", "user_decision"}:
        return "USER_DECISION_REQUIRED"
    if severity in {"high", "critical"} and finding.get("blocks_completion"):
        return "CONFIRMED_BUG"
    return "POTENTIAL_RISK"


def concrete_recommendation(finding: dict[str, Any], category: str) -> str:
    explicit = str(finding.get("recommendation") or finding.get("recommended_action") or "").strip()
    if explicit:
        return explicit
    title = str(finding.get("title") or "")
    message = str(finding.get("message") or finding.get("detail") or "")
    text = f"{title} {message}".lower()
    file = str(finding.get("file") or "")
    where = file or "the named files"
    if "f405" in text or "f403" in text or "wildcard" in text or "import *" in text or "star import" in text:
        return f"Replace wildcard imports in {where} with explicit imported names (or add a narrowly scoped ignore only if justified), then rerun lint and the test suite."
    if category == "CONFIRMED_SECURITY_ISSUE" or "vulnerab" in text or "osv" in text:
        return f"Update the affected pinned package in {where} to a patched compatible version, rerun the vulnerability scan, and run the affected tests."
    if "test" in text and any(word in text for word in ("fail", "assert", "error", "test")):
        return f"Reproduce the failure reported in {where}, fix the root cause or the stale assertion, and rerun the failing test plus the surrounding suite."
    if "bom" in text or "encoding" in text:
        return f"Remove the redundant UTF-8 BOM from the listed file(s) in {where} and rerun the affected lint and tests."
    if "seo" in text or "canonical" in text or "meta description" in text:
        return f"Add the missing metadata in the shared template covering {where}, preserve page-specific values, and verify the rendered HTML."
    if "accessib" in text or "label" in text or "contrast" in text:
        return f"Fix the reported accessibility issue in {where} (labels, accessible names or contrast), then verify it in a real browser."
    if "innerhtml" in text or "csrf" in text:
        return f"Inspect the flagged code in {where}, confirm reachability and authorization, replace the risky pattern if confirmed, and add a negative test."
    if category == "USER_DECISION_REQUIRED":
        return f"Ask the project owner to decide the open question described in '{title}' and record the answer before changing behavior."
    if category in {"PRODUCT_OPPORTUNITY", "UNVERIFIED_HYPOTHESIS"}:
        return f"Validate the assumption or value of '{title}' with concrete evidence before committing to work in {where}."
    return f"Inspect {where} for '{title}', apply the smallest targeted fix, and rerun the affected check plus regression tests."


def build_major_findings(raw_findings: list[dict[str, Any]], *, limit: int = 12) -> list[ReportFinding]:
    """Build ranked, grouped, human-readable findings from raw scanner rows."""
    raw_findings = [dict(item) for item in raw_findings if isinstance(item, dict)]
    # Group repetitive encoding findings into one actionable quality finding; keep raw findings unchanged.
    bom_rows = [item for item in raw_findings if "bom" in str(item.get("title") or "").lower() or item.get("category") == "encoding"]
    other_rows = [item for item in raw_findings if item not in bom_rows]
    built: list[ReportFinding] = []
    used_ids: set[str] = set()

    def unique_id(preferred: Any, index: int) -> str:
        base = str(preferred) if preferred else f"F{index}"
        candidate = base
        suffix = 2
        while candidate in used_ids:
            candidate = f"{base}-{suffix}"
            suffix += 1
        used_ids.add(candidate)
        return candidate

    for index, raw in enumerate(other_rows, start=1):
        category = classify_finding(raw)
        title = str(raw.get("title") or "Finding").strip()
        message = str(raw.get("message") or raw.get("detail") or "").strip()
        file = str(raw.get("file") or "").strip()
        line = raw.get("line")
        where = str(raw.get("where") or (f"{file}:{line}" if file and line else file) or "project-wide observation")
        evidence = [str(item) for item in (raw.get("evidence") or [])][:8]
        confirmed = bool(raw["confirmed"]) if "confirmed" in raw else category in _CONFIRMED_CATEGORIES
        if category in _NON_ACTION_CATEGORIES:
            confirmed = False
        can_fix = bool(raw["can_ai_fix_independently"]) if "can_ai_fix_independently" in raw else category in {"CONFIRMED_BUG", "QUALITY_GAP", "CONFIRMED_PERFORMANCE_ISSUE"}
        needs_approval = bool(raw["requires_human_approval"]) if "requires_human_approval" in raw else category in {"USER_DECISION_REQUIRED", "PRODUCT_OPPORTUNITY"}
        finding = ReportFinding(
            id=unique_id(raw.get("id"), index),
            category=category,
            severity=str(raw.get("severity") or "medium").lower(),
            title=title,
            what_is_wrong=str(raw.get("what_is_wrong") or (f"{title}: {message}" if message and message.lower() not in title.lower() else title)),
            where=where,
            why_it_matters=str(raw.get("why_it_matters") or raw.get("impact") or _IMPACT_BY_CATEGORY[category]),
            impact=str(raw.get("impact") or _IMPACT_BY_CATEGORY[category]),
            how_discovered=str(raw.get("how_discovered") or ("Tool/check evidence: " + "; ".join(evidence[:2]) if evidence else f"Recorded as category {raw.get('category') or 'general'}")),
            confirmed=confirmed,
            evidence=evidence,
            recommended_action=concrete_recommendation(raw, category),
            can_ai_fix_independently=can_fix,
            requires_human_approval=needs_approval,
            verification_plan=str(raw.get("verification_plan") or "Re-run the originating check plus affected regression tests and compare the fresh evidence."),
            affected_files=[str(item) for item in (raw.get("affected_files") or ([file] if file else []))][:10],
            auto_fixable=bool(raw.get("auto_fixable", category == "QUALITY_GAP" and ("bom" in title.lower() or "encoding" in title.lower()))),
            validation_status=str(raw.get("validation_status") or ("confirmed_by_observation" if confirmed else "unverified")),
        )
        built.append(finding)
    if len(bom_rows) > 1:
        files = [str(item.get("file")) for item in bom_rows if item.get("file")][:20]
        built.append(
            ReportFinding(
                id=unique_id("F-ENCODING", len(built) + 1),
                category="QUALITY_GAP",
                severity="low",
                title=f"Redundant UTF-8 BOM exists in {len(bom_rows)} file(s)",
                what_is_wrong=f"{len(bom_rows)} text/source files start with a UTF-8 BOM, which can confuse parsers and some tooling.",
                where=", ".join(files[:5]) + (" ..." if len(files) > 5 else ""),
                why_it_matters="Most Python runtimes tolerate BOM, but some parsers and tools do not; it also adds noise that hides higher-impact findings.",
                impact=_IMPACT_BY_CATEGORY["QUALITY_GAP"],
                how_discovered="Encoding scan over project text files.",
                confirmed=True,
                evidence=files[:10] or ["UTF-8 BOM detected"],
                recommended_action=f"Remove the redundant BOM from the {len(bom_rows)} listed files and rerun the affected lint/tests; keep raw findings available in the technical list.",
                can_ai_fix_independently=True,
                requires_human_approval=False,
                verification_plan="Run the encoding check again and rerun affected lint/tests.",
                affected_files=files[:20],
                auto_fixable=True,
                validation_status="confirmed_by_observation",
            )
        )
    elif len(bom_rows) == 1:
        raw = bom_rows[0]
        category = "QUALITY_GAP"
        file = str(raw.get("file") or "")
        built.append(
            ReportFinding(
                id=unique_id("F-ENCODING", len(built) + 1),
                category=category,
                severity="low",
                title=str(raw.get("title") or "UTF-8 BOM detected"),
                what_is_wrong=str(raw.get("message") or "A file starts with a redundant UTF-8 BOM."),
                where=file or "file listed in evidence",
                evidence=[str(item) for item in (raw.get("evidence") or [])][:6],
                how_discovered="Encoding scan over project text files.",
                confirmed=True,
                recommended_action=concrete_recommendation(raw, category),
                can_ai_fix_independently=True,
                auto_fixable=True,
                affected_files=[file] if file else [],
                validation_status="confirmed_by_observation",
            )
        )
    category_rank = {"CONFIRMED_SECURITY_ISSUE": 0, "CONFIRMED_BUG": 1, "CONFIRMED_PERFORMANCE_ISSUE": 2, "FUNCTIONAL_GAP": 3, "QUALITY_GAP": 4, "POTENTIAL_RISK": 5, "UNVERIFIED_HYPOTHESIS": 6, "USER_DECISION_REQUIRED": 7, "PRODUCT_OPPORTUNITY": 8}
    built.sort(key=lambda item: (category_rank.get(item.category, 9), _SEVERITY_ORDER.get(item.severity, 9), item.title.lower()))
    return built[:limit]


def _coerce_report_finding(item: Any, index: int) -> ReportFinding:
    if isinstance(item, ReportFinding):
        return item
    raw = dict(item) if isinstance(item, dict) else {}
    category = str(raw.get("category") or "")
    if category not in REPORT_CATEGORIES:
        category = classify_finding(raw)
    title = str(raw.get("title") or "Finding")
    file = str(raw.get("file") or "")
    known = set(ReportFinding.__dataclass_fields__)
    data = {key: value for key, value in raw.items() if key in known}
    data.update(
        {
            "id": str(raw.get("id") or f"F{index}"),
            "category": category,
            "severity": str(raw.get("severity") or "medium").lower(),
            "title": title,
            "what_is_wrong": str(raw.get("what_is_wrong") or raw.get("message") or raw.get("detail") or title),
            "where": str(raw.get("where") or (f"{file}:{raw['line']}" if file and raw.get("line") else file) or "project-wide observation"),
        }
    )
    if not data.get("why_it_matters"):
        data.pop("why_it_matters", None)
    if not data.get("impact"):
        data.pop("impact", None)
    if not data.get("recommended_action"):
        data["recommended_action"] = concrete_recommendation(raw, category)
    if "confirmed" not in data:
        data["confirmed"] = category in _CONFIRMED_CATEGORIES
    if not data.get("affected_files") and file:
        data["affected_files"] = [file]
    if not data.get("evidence") and raw.get("evidence"):
        data["evidence"] = [str(value) for value in raw["evidence"]][:8]
    return ReportFinding(**data)


def _finding_dicts(report: EngineeringReport) -> list[ReportFinding]:
    items: list[ReportFinding] = []
    for index, item in enumerate(report.major_findings, start=1):
        if isinstance(item, ReportFinding):
            items.append(item)
        elif isinstance(item, dict):
            items.append(_coerce_report_finding(item, index))
    return items


def derive_executive_report(report: EngineeringReport, major: list[ReportFinding]) -> dict[str, Any]:
    blocking = [item for item in major if item.category in _CONFIRMED_CATEGORIES or (item.category == "QUALITY_GAP" and item.severity in {"high", "medium"})]
    failed_tests = [item for item in report.tested if str(item.get("status") or "").lower() in {"failed", "fail", "error"}]
    passed_tests = [item for item in report.tested if str(item.get("status") or "").lower() in {"passed", "pass", "ok"}]
    problems = [item for item in major if item.category not in {"PRODUCT_OPPORTUNITY", "USER_DECISION_REQUIRED"}][:3]
    if blocking or failed_tests:
        condition = "Needs attention"
    elif report.unresolved or report.remaining_risks or not passed_tests:
        condition = "Partially verified"
    else:
        condition = "Healthy within executed scope"
    working: list[str] = []
    if passed_tests:
        working.append(f"{len(passed_tests)} executed check(s) passed.")
    if report.changes:
        working.append(f"{len(report.changes)} change record(s) are available in the engineering report.")
    if not working:
        working.append("No executed check has confirmed behavior yet; treat conclusions as limited to observed evidence.")
    return {
        "overall_condition": condition,
        "most_important_problems": [f"{item.title}: {item.what_is_wrong}" for item in problems] or ["No confirmed defect was recorded; review unverified areas and optional opportunities."],
        "business_and_user_impact": list(dict.fromkeys(item.impact for item in problems if item.impact)) or ["No confirmed user or business impact has been established yet."],
        "what_is_working": working,
        "what_is_not_working": [item.title for item in blocking] or ([f"Failed check: {i.get('name')}" for i in failed_tests] or ["No failing executed check was recorded."]),
        "fix_first": [item.recommended_action for item in blocking][:3] or ["No confirmed defect action is pending; verify the unverified areas before claiming completeness."],
        "already_fixed": [f"{change.get('title', 'change')}: {change.get('detail', '')}".strip(": ") for change in report.changes] or ["No project files were changed in this report."],
        "requires_approval": [item.title for item in major if item.requires_human_approval] + [item for item in report.unresolved if "approval" in item.lower()],
        "remains_unverified": list(dict.fromkeys([*report.unresolved, *report.remaining_risks, *[f"{i.get('name')}: {i.get('status')}" for i in report.tested if str(i.get("status") or "").lower() not in {"passed", "pass", "ok"}]]))[:10],
    }


@dataclass
class EngineeringReport:
    objective: str
    mode: str
    phase: str = ""
    technologies: list[str] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    intended_actions: list[str] = field(default_factory=list)
    changes: list[dict[str, Any]] = field(default_factory=list)
    tested: list[dict[str, Any]] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    remaining_risks: list[str] = field(default_factory=list)
    permission_boundaries: list[str] = field(default_factory=list)
    confidence: dict[str, str] = field(default_factory=dict)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    agents: list[dict[str, Any]] = field(default_factory=list)
    generated_at: str = field(default_factory=utc_now)
    identity: str = IDENTITY_STATEMENT
    executive_report: dict[str, Any] = field(default_factory=dict)
    major_findings: list[Any] = field(default_factory=list)
    completion_levels: dict[str, str] = field(default_factory=dict)
    action_provenance: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    assistance_reminders: list[dict[str, Any]] = field(default_factory=list)
    assistance_decisions: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.major_findings:
            self.major_findings = [_coerce_report_finding(item, index) for index, item in enumerate(self.major_findings, start=1) if isinstance(item, (ReportFinding, dict))]
        elif self.findings:
            self.major_findings = build_major_findings(self.findings)
        if not self.executive_report:
            self.executive_report = derive_executive_report(self, _finding_dicts(self))
        if not self.completion_levels:
            passed = any(str(item.get("status") or "").lower() in {"passed", "pass", "ok"} for item in self.tested)
            failed = any(str(item.get("status") or "").lower() in {"failed", "fail", "error"} for item in self.tested)
            engineering = "verified" if passed and not failed and self.changes and not self.unresolved else ("partial" if self.changes else "not_attempted")
            self.completion_levels = {
                "planner_completion": "recorded_suggestion_only",
                "tool_execution_completion": "completed" if self.tested else "not_run",
                "investigation_completion": "recorded_findings" if self.findings else "not_recorded",
                "engineering_completion": engineering,
                "verification_completion": "executed" if self.tested else "not_run",
                "reporting_completion": "completed",
            }
        if not self.action_provenance:
            self.action_provenance = {"recorded_in_neuroforge": [], "observed_via_host": [], "reported_by_ai_unverified": [], "not_performed": []}

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["major_findings"] = [item.to_dict() if isinstance(item, ReportFinding) else dict(item) for item in self.major_findings]
        return data

    def to_markdown(self) -> str:
        major = _finding_dicts(self)
        executive = self.executive_report or derive_executive_report(self, major)
        lines = [
            "# NeuroForge Engineering Report",
            "",
            f"> {self.identity}",
            "",
            f"- **Objective:** {self.objective}",
            f"- **Mode:** `{self.mode}`",
            f"- **Active phase:** {self.phase or 'not recorded'}",
            f"- **Generated:** {self.generated_at}",
            f"- **Detected technologies:** {', '.join(self.technologies) if self.technologies else 'none detected'}",
            "",
            "## Level A: Executive Report",
            "",
            f"- **Overall project condition:** {executive.get('overall_condition', 'Partially verified')}",
            "",
            "### Most important problems",
        ]
        problems = executive.get("most_important_problems") or []
        lines += [f"- {item}" for item in problems] or ["- None recorded."]
        lines += ["", "### Business and user impact"]
        impacts = executive.get("business_and_user_impact") or []
        lines += [f"- {item}" for item in impacts] or ["- No confirmed impact has been established."]
        for key, title in (("what_is_working", "What is working"), ("what_is_not_working", "What is not working"), ("fix_first", "Fix first"), ("already_fixed", "Already fixed"), ("requires_approval", "Requires human approval"), ("remains_unverified", "Remains unverified")):
            lines += ["", f"### {title}"]
            values = executive.get(key) or []
            lines += [f"- {item}" for item in values] or ["- None recorded."]

        lines += [
            "",
            "## Level B: Engineering Report",
            "",
            "> Technical evidence, file locations, reproduction context and verification stay here so the executive summary can remain readable.",
            "",
            "### Major findings (confirmed vs risk vs hypothesis vs opportunity)",
        ]
        if major:
            for item in major:
                lines += [
                    "",
                    f"#### [{item.category}] {item.title} (`{item.severity}`)",
                    f"- **What is wrong:** {item.what_is_wrong}",
                    f"- **Where:** {item.where}",
                    f"- **Why it matters:** {item.why_it_matters}",
                    f"- **Actual impact:** {item.impact}",
                    f"- **How discovered:** {item.how_discovered}",
                    f"- **Confirmed or suspected:** {'confirmed' if item.confirmed else 'suspected / unverified'}",
                    f"- **Evidence:** {'; '.join(item.evidence) if item.evidence else 'see source evidence above'}",
                    f"- **Recommended action:** {item.recommended_action}",
                    f"- **Can the AI fix it independently:** {'yes' if item.can_ai_fix_independently else 'no'}",
                    f"- **Requires human input or approval:** {'yes' if item.requires_human_approval else 'no'}",
                    f"- **Verification plan:** {item.verification_plan}",
                    f"- **Affected files:** {', '.join(item.affected_files) if item.affected_files else 'not localized yet'}",
                    f"- **Auto-fixable by a registered repair provider:** {'yes' if item.auto_fixable else 'no'}",
                    f"- **Validation status:** {item.validation_status}",
                ]
        else:
            lines.append("- No findings were recorded in this phase.")
        lines += ["", "### What was discovered and why it matters"]
        if self.findings:
            for finding in self.findings:
                severity = finding.get("severity", "info")
                title = finding.get("title", "Finding")
                detail = finding.get("message", "")
                lines.append(f"- **[{severity}] {title}** — {detail}")
        elif not major:
            lines.append("- No findings were recorded in this phase.")
        else:
            lines.append("- Raw findings are grouped into the major findings above; see JSON `findings` for every raw row.")
        lines += ["", "### Planned actions"]
        lines += [f"- {item}" for item in self.intended_actions] or ["- None recorded."]
        lines += ["", "### Actual changes"]
        if self.changes:
            for change in self.changes:
                lines.append(f"- **{change.get('status', 'recorded')}** {change.get('title', 'change')}: {change.get('detail', '')}")
                for file in change.get("files", []):
                    lines.append(f"  - `{file}`")
        else:
            lines.append("- No project files were changed.")
        lines += ["", "### Executed verification"]
        if self.tested:
            lines += ["| Check | Status | Evidence |", "|---|---|---|"]
            for item in self.tested:
                lines.append(f"| {str(item.get('name', '')).replace('|', '/')} | `{item.get('status', 'unknown')}` | {str(item.get('detail', '')).replace('|', '/')[:220]} |")
        else:
            lines.append("- No checks were executed; this is NOT evidence of correctness.")
        lines += ["", "### Unresolved and remaining risks"]
        unresolved = self.unresolved + self.remaining_risks
        lines += [f"- {item}" for item in unresolved] or ["- None recorded by the deterministic checks; residual risk always remains."]
        lines += ["", "### Autonomy and permission boundaries"]
        lines += [f"- {item}" for item in self.permission_boundaries] or ["- Standard policy applies."]
        lines += ["", "### Confidence and evidence classification"]
        if self.confidence:
            for key, value in self.confidence.items():
                lines.append(f"- **{key}:** {value}")
        if self.evidence:
            lines.append("")
            lines.append("| Classification | State | Statement | Sources |")
            lines.append("|---|---|---|---|")
            for entry in self.evidence:
                sources = ", ".join(str(s) for s in entry.get("sources", [])) or "none"
                lines.append(f"| {entry.get('classification')} | {entry.get('state')} | {str(entry.get('statement', '')).replace('|', '/')[:180]} | {sources.replace('|', '/')[:120]} |")
        if self.agents:
            lines += ["", "### Agent responsibilities"]
            lines += [f"- **{a.get('role')}:** {a.get('responsibility')}" for a in self.agents]
        lines += ["", "### Completion levels and traceability"]
        lines += [f"- **{key}:** `{value}`" for key, value in (self.completion_levels or {}).items()]
        lines += ["", "Internal workflow completion is not engineering completion; engineering claims require verified outcomes."]
        prov = self.action_provenance or {}
        if any(prov.values()):
            lines += ["", "| Provenance | Action | Status | Summary |", "|---|---|---|---|"]
            for key in ("recorded_in_neuroforge", "observed_via_host", "reported_by_ai_unverified", "not_performed"):
                for action in prov.get(key, []):
                    lines.append(f"| {key} | {str(action.get('title') or action.get('phase') or '').replace('|', '/')[:80]} | `{action.get('status', 'recorded')}` | {str(action.get('summary', '')).replace('|', '/')[:180]} |")
        if self.assistance_reminders or self.assistance_decisions:
            lines += ["", "### Assistance reminders and decisions"]
            for reminder in self.assistance_reminders:
                lines.append(f"- **Reminder:** {reminder.get('message', reminder.get('rule', 'Blind spot'))}")
                if reminder.get("why_it_matters"):
                    lines.append(f"  - Why: {reminder['why_it_matters']}")
                if reminder.get("recommended_action"):
                    lines.append(f"  - Suggested independent check: {reminder['recommended_action']}")
            for decision in self.assistance_decisions:
                lines.append(f"- **AI judgment (`{decision.get('decision', 'RECORDED')}`):** {decision.get('claim', '')} — {decision.get('rationale', '')}")
        return "\n".join(lines) + "\n"


def render_identity_contract() -> str:
    """Provider-independent contract consumed by optional LLM prompts and agent context."""
    lines = [IDENTITY_STATEMENT, "", f"{ASSISTANCE_MODEL} — {COGNITIVE_SOVEREIGNTY}", "", "Non-negotiable behaviour:", *[f"- {item}" for item in IDENTITY_PRINCIPLES], "", "AI-first assistance contract:", render_assistance_contract().strip(), "", HUMAN_AUTHORITY, "", "Agent collaboration contract:"]
    for role, contract in ROLE_CONTRACTS.items():
        lines.append(f"- {role}: owns {', '.join(contract['owns'])}; must not {', '.join(contract['must_not'])}; evidence {', '.join(contract['evidence'])}.")
    return "\n".join(lines) + "\n"


__all__ = [
    "ASSISTANCE_PRINCIPLES",
    "ANTI_PATTERNS",
    "COGNITIVE_SOVEREIGNTY",
    "EngineeringReport",
    "IDENTITY_PRINCIPLES",
    "IDENTITY_STATEMENT",
    "REPORT_CATEGORIES",
    "ROLE_CONTRACTS",
    "ReportFinding",
    "build_major_findings",
    "classify_finding",
    "concrete_recommendation",
    "derive_executive_report",
    "render_identity_contract",
]
