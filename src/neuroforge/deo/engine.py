"""Deep Engineering Orchestrator (DEO): one always-deep planning path for all interfaces."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..assist.sovereignty import ASSISTANCE_MODEL, cognitive_sovereignty_contract, strategy_options
from ..capabilities import CapabilityAcquisitionEngine
from ..core.config import NeuroForgeConfig, load_config
from ..core.models import new_id, utc_now
from ..deepresearch import POLICIES, DeepResearchEngine
from ..domains import DomainTechnologyIntelligence
from ..harness import InteractiveDecisionEngine, QuestionGenerationEngine, UncertaintyAssessment
from ..markets import CountryMarketIntelligence
from ..markets.intelligence import _find_countries
from ..mission.models import TaskGraph, TaskNode
from ..mission.workflows import classify_workflow, seed_task_graph
from ..universal.discovery import discover_inventory
from .intent import IntentAnalysis, IntentAnalyzer, IntentType

_REPORT_SECTIONS = ["current_status", "root_causes", "debug_and_fixes", "project_gaps", "upgrade_proposals", "validation", "finding_classification"]
_MARKET_DOMAINS = {"ecommerce", "saas_subscription", "software_licensing", "trading_automation", "support_systems"}
_MARKET_WORDS = ("store", "shop", "ecommerce", "e-commerce", "checkout", "payment", "gateway", "seo", "localization", "localisation", "tax", "invoice", "subscription", "marketplace", "فروشگاه", "پرداخت", "درگاه", "سئو", "بومی سازی", "مالیات", "اشتراک", "بازار")


@dataclass
class DeepEngineeringPlan:
    plan_id: str
    request: str
    mode: str
    profile: str
    deep_engineering: bool
    read_only: bool
    requires_changes: bool
    intent: IntentAnalysis
    context_summary: dict[str, Any]
    domain_intelligence: dict[str, Any]
    market_intelligence: dict[str, Any]
    research_plan: dict[str, Any]
    capability_plan: dict[str, Any]
    agents: list[dict[str, str]]
    task_graph: TaskGraph
    questions: list[dict[str, Any]]
    assumptions: list[str]
    decisions: list[dict[str, Any]]
    risk: str
    permissions: list[str]
    evidence_requirements: list[str]
    acceptance_criteria: list[str]
    validation_procedure: str
    retry_policy: str
    rollback_procedure: str
    report_sections: list[str] = field(default_factory=lambda: list(_REPORT_SECTIONS))
    needs_human_input: bool = False
    status: str = "ready"
    created_at: str = field(default_factory=utc_now)
    decision_authority: str = "AI"
    assistance_model: str = ASSISTANCE_MODEL
    task_graph_advisory: bool = True
    strategy_is_suggestion: bool = True
    alternative_strategies: list[str] = field(default_factory=list)
    cognitive_sovereignty: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "request": self.request,
            "mode": self.mode,
            "profile": self.profile,
            "deep_engineering": self.deep_engineering,
            "read_only": self.read_only,
            "requires_changes": self.requires_changes,
            "intent": self.intent.to_dict(),
            "context_summary": self.context_summary,
            "domain_intelligence": self.domain_intelligence,
            "market_intelligence": self.market_intelligence,
            "research_plan": self.research_plan,
            "capability_plan": self.capability_plan,
            "agents": self.agents,
            "task_graph": self.task_graph.to_dict(),
            "questions": self.questions,
            "assumptions": self.assumptions,
            "decisions": self.decisions,
            "risk": self.risk,
            "permissions": self.permissions,
            "evidence_requirements": self.evidence_requirements,
            "acceptance_criteria": self.acceptance_criteria,
            "validation_procedure": self.validation_procedure,
            "retry_policy": self.retry_policy,
            "rollback_procedure": self.rollback_procedure,
            "report_sections": self.report_sections,
            "needs_human_input": self.needs_human_input,
            "status": self.status,
            "created_at": self.created_at,
            "decision_authority": self.decision_authority,
            "assistance_model": self.assistance_model,
            "task_graph_advisory": self.task_graph_advisory,
            "strategy_is_suggestion": self.strategy_is_suggestion,
            "alternative_strategies": self.alternative_strategies,
            "cognitive_sovereignty": self.cognitive_sovereignty,
        }


def _role(role_id: str, responsibility: str) -> dict[str, str]:
    return {"role": role_id, "responsibility": responsibility}


class DeepEngineeringOrchestrator:
    def __init__(self, project_root: str | Path, *, config: NeuroForgeConfig | None = None) -> None:
        self.root = Path(project_root).expanduser().resolve()
        self.config = config or load_config(self.root)
        self.intent_analyzer = IntentAnalyzer(self.root)
        self.decision_engine = InteractiveDecisionEngine()
        self.question_engine = QuestionGenerationEngine()

    @staticmethod
    def _country_codes(answer: str, valid_ids: list[str]) -> list[str]:
        codes = _find_countries(answer)
        if not codes:
            upper = (answer or "").strip().upper()
            if upper in valid_ids:
                codes = [upper]
        return codes

    def _select_agents(self, intent: IntentAnalysis, domain_ids: set[str], research_required: bool, text: str, workflow_id: str) -> list[dict[str, str]]:
        roles: list[dict[str, str]] = [_role("repository_investigator", "Owns repository discovery, structure and evidence collection.")]
        seen = {"repository_investigator"}

        def add(role_id: str, responsibility: str) -> None:
            if role_id not in seen:
                seen.add(role_id)
                roles.append(_role(role_id, responsibility))

        if domain_ids:
            add("domain_analyst", "Owns business rules, workflows, domain gaps and requirement classification.")
        primary = intent.primary_intent
        browser = bool(domain_ids & {"advanced_web", "wordpress_cms", "ecommerce"}) or any(w in text for w in ("browser", "ui", "frontend", "web", "responsive", "accessibility", "مرورگر", "رابط کاربری"))
        security = primary == IntentType.SECURITY_ASSESSMENT or any(w in text for w in ("security", "auth", "payment", "license", "trading", "امنیت", "پرداخت", "لایسنس"))
        performance = primary == IntentType.PERFORMANCE_ENGINEERING or any(w in text for w in ("performance", "slow", "latency", "n+1", "بهینه", "کندی"))
        production = "production" in text or "deploy" in text or "آماده تولید" in text or "پروداکشن" in text
        if research_required or primary == IntentType.RESEARCH_DISCOVERY:
            add("capability_researcher", "Owns source discovery, counter-research and capability/technology evaluation.")
        if primary in {IntentType.BUG_DIAGNOSIS, IntentType.DEEP_DEBUGGING, IntentType.AUTONOMOUS_REPAIR}:
            add("root_cause_investigator", "Owns reproduction, competing hypotheses and suspected-vs-confirmed root cause.")
            add("implementation_engineer", "Owns targeted transactional multi-file fixes and regression tests.")
            add("test_engineer", "Owns focused and broader regression verification evidence.")
            add("independent_code_reviewer", "Owns independent diff review and completion refusal on defects.")
        elif primary in {IntentType.FEATURE_IMPLEMENTATION, IntentType.FULL_PROJECT_ENGINEERING, IntentType.ARCHITECTURE_IMPROVEMENT, IntentType.REFACTORING, IntentType.CONTINUOUS_IMPROVEMENT}:
            add("product_architect", "Owns product scope, requirements and acceptance criteria.")
            add("software_architect", "Owns architecture options, module boundaries and trade-offs.")
            add("implementation_engineer", "Owns complete implementation and regression tests.")
            add("test_engineer", "Owns behavior-focused verification.")
            add("independent_code_reviewer", "Owns independent review and truthful completion.")
        elif primary == IntentType.PROJECT_QUALITY_ASSESSMENT:
            add("software_architect", "Owns architecture and maintainability assessment.")
            add("test_engineer", "Owns quality/test evidence review.")
            add("security_auditor", "Owns security findings with confirmed-vs-potential classification.")
            add("independent_code_reviewer", "Owns independent evidence review.")
            if browser:
                add("browser_engineer", "Owns real browser journeys and UI evidence.")
                add("ux_reviewer", "Owns accessibility/responsive/UX review.")
            if performance:
                add("performance_engineer", "Owns measured performance evidence.")
            if production:
                add("release_engineer", "Owns build/deployment readiness and rollback assessment.")
        elif primary == IntentType.SECURITY_ASSESSMENT:
            add("security_auditor", "Owns security investigation, confirmed-vs-potential findings and retest.")
            add("independent_code_reviewer", "Owns independent review of security conclusions.")
        elif primary == IntentType.PERFORMANCE_ENGINEERING:
            add("performance_engineer", "Owns measurements, query plans and before/after evidence.")
            add("test_engineer", "Owns regression validation.")
            add("independent_code_reviewer", "Owns independent review.")
        elif primary == IntentType.BROWSER_UI_INVESTIGATION:
            add("browser_engineer", "Owns real browser automation, journeys and UI evidence.")
            add("ux_reviewer", "Owns accessibility/responsive review.")
            add("independent_code_reviewer", "Owns independent review.")
        elif primary in {IntentType.CODE_INVESTIGATION, IntentType.QUESTION_EXPLANATION}:
            if domain_ids:
                add("software_architect", "Owns architecture explanation and evidence-backed recommendations.")
            add("independent_code_reviewer", "Owns review of findings and false-claim prevention.")
        else:
            add("independent_code_reviewer", "Owns independent review of findings and false-claim prevention.")
        if security and primary not in {IntentType.SECURITY_ASSESSMENT, IntentType.PROJECT_QUALITY_ASSESSMENT}:
            add("security_auditor", "Owns security review of changed/auth/payment/licensing surfaces.")
        if browser and primary not in {IntentType.PROJECT_QUALITY_ASSESSMENT, IntentType.BROWSER_UI_INVESTIGATION}:
            add("browser_engineer", "Owns real browser verification of user-facing behavior.")
            add("ux_reviewer", "Owns accessibility/responsive/UX checks.")
        if performance and primary not in {IntentType.PERFORMANCE_ENGINEERING, IntentType.PROJECT_QUALITY_ASSESSMENT}:
            add("performance_engineer", "Owns measured performance investigation before any optimization.")
        if production and primary not in {IntentType.PROJECT_QUALITY_ASSESSMENT}:
            add("release_engineer", "Owns release/rollback readiness; deployment still requires explicit approval.")
        return roles

    def _enrich_tasks(self, graph: TaskGraph, intent: IntentAnalysis, agents: list[dict[str, str]], capability_plan: dict[str, Any], research_required: bool) -> None:
        role_ids = [a["role"] for a in agents]

        def pick(preferred: str, fallback: str = "repository_investigator") -> str:
            return preferred if preferred in role_ids else (role_ids[0] if role_ids else fallback)

        agent_by_kind = {
            "discovery": pick("repository_investigator"), "analysis": pick("software_architect"), "investigation": pick("capability_researcher") if research_required else pick("repository_investigator"),
            "planning": pick("software_architect"), "repair": pick("implementation_engineer"), "verification": pick("test_engineer"), "review": pick("independent_code_reviewer"),
            "report": pick("domain_analyst"), "research": pick("capability_researcher"),
        }
        capabilities = list(capability_plan.get("required", []))
        for task in graph.tasks.values():
            task.metadata.setdefault("advisory", True)
            task.metadata.setdefault("decision_owner", "AI")
            task.objective = task.expected_outcome or task.title
            task.inputs = ["user request", "validated repository context", "universal technology inventory", "existing tests and evidence"]
            task.assigned_agent = agent_by_kind.get(task.kind, pick("repository_investigator"))
            task.required_capabilities = [cap for cap in capabilities if any(word in cap.lower() for word in ("index", "test", "browser", "security", "performance", "research"))][:6] or capabilities[:3]
            task.evidence_requirements = [
                "Observed facts must cite repository/tool evidence and timestamps where relevant.",
                "Executed checks must record command, status and output; unexecuted checks are NOT_RUN/BLOCKED.",
                "Independent review verdict for any project file change.",
            ]
            task.permission_requirements = list(intent.permissions if task.kind != "repair" or not intent.read_only else ["read.project"])
            task.acceptance_criteria = [task.expected_outcome or task.title, "No unverified completion claim; unresolved items reported honestly."]
            task.validation_procedure = "Execute applicable Dynamic Quality Gate checks and review actual diff/evidence." if task.kind not in {"planning", "report"} else "Cross-check findings/plan against repository evidence and explicit report sections."
            task.retry_policy = "Bounded retries (max 2 strategy-changing attempts); never repeat an identical failed hypothesis/action signature."
            task.rollback_procedure = "RepairEngine exact byte snapshot rollback on failed validation/review; Report Mode makes no changes." if task.kind in {"repair", "review"} else "State persistence is atomic; invalidated evidence triggers re-planning."
        if research_required and graph.get("research:discovery") is None:
            graph.add_task(
                TaskNode(
                    id="research:discovery", title="Deep discovery and research", kind="research", depends_on=["analyze"], priority=2,
                    expected_outcome="Provider-independent research plan with numerical profile, counter-research and honest stopping criteria",
                    objective="Discover alternatives, primary evidence, contradictions and stopping conditions before final recommendations.",
                    inputs=["user request", "domain/technology candidates", "official sources and provider capabilities"],
                    assigned_agent=pick("capability_researcher"), required_capabilities=["research.deep"],
                    evidence_requirements=["Counters distinguish discovered, accessed, inspected and verified sources; no fabricated completion."],
                    permission_requirements=["network.read (only when explicitly allowed)"] if not intent.read_only else ["read.project"],
                    acceptance_criteria=["Research plan/profile and unmet targets are explicit; network-disabled execution is reported NOT_RUN/BLOCKED."],
                    validation_procedure="Run DeepResearchEngine with approved providers or report why research remains NOT_RUN.", retry_policy="Resume from persisted state without re-inspecting completed sources.", rollback_procedure="Research state is persisted separately and never modifies project source.",
                    status="pending",
                )
            )
            if graph.get("plan") is not None:
                graph.revise("plan", depends_on=["investigate", "research:discovery"])

    def plan(self, request: str, *, mode: str | None = None, context: dict[str, Any] | None = None) -> DeepEngineeringPlan:
        if not request or not request.strip():
            raise ValueError("engineering request is required")
        context = dict(context or {})
        answers: dict[str, str] = {str(k): str(v) for k, v in (context.get("answers") or {}).items()}
        inv = discover_inventory(self.root)
        intent = self.intent_analyzer.analyze(request, mode=mode, context=context, inventory=inv)
        text = request.lower()

        domain_report = DomainTechnologyIntelligence().analyze(request, root=self.root, inventory=inv)
        domain_dict = domain_report.to_dict()
        domain_ids = {d["id"] for d in domain_dict["domains"]}
        market_words = any(w in text for w in _MARKET_WORDS)
        market_needed = bool(domain_ids & _MARKET_DOMAINS) or market_words or (self.root / "market.json").is_file() or (self.root / ".neuroforge" / "market.json").is_file()

        # Convert human answers into explicit market context overrides.
        explicit_market: dict[str, Any] = {}
        valid_country_ids = CountryMarketIntelligence(self.root).registry.ids()
        for qid, answer in answers.items():
            codes = self._country_codes(answer, valid_country_ids)
            if qid == "market.operating_country" and codes:
                explicit_market["operating_country"] = codes[0]
            elif qid == "market.customer_countries" and codes:
                explicit_market["customer_countries"] = codes
            elif qid == "market.legal_entity":
                if answer.strip().lower().startswith("yes") and explicit_market.get("operating_country"):
                    explicit_market["legal_entity_jurisdiction"] = explicit_market["operating_country"]
                elif codes:
                    explicit_market["legal_entity_jurisdiction"] = codes[0]
        market_report = CountryMarketIntelligence(self.root).analyze(request, explicit=explicit_market or None)
        market_dict = market_report.to_dict()

        decisions: list[dict[str, Any]] = []
        assumptions: list[str] = list(intent.assumptions)
        questions: list[dict[str, Any]] = []

        def add_assumption(statement: str, evidence: list[str], source: str = "TEMPORARY_ASSUMPTION") -> None:
            if statement and statement not in assumptions:
                assumptions.append(statement)
            decisions.append({"id": new_id("dec-plan"), "decision_type": "assumption", "statement": statement, "source": source, "evidence": list(evidence), "status": "active"})

        add_assumption("Deep Engineering is applied by default; phases/tools are selected by relevance with explicit reasons, not by a shallow mode.", ["DEO invariant"], "ENGINEERING_INFERENCE")

        # Research planning.
        research_keywords = any(w in text for w in ("research", "find the best", "best library", "best architecture", "compare alternatives", "compare all alternatives", "benchmark", "technology selection", "تحقیق", "بهترین کتابخانه", "بهترین معماری", "مقایسه"))
        research_required = intent.primary_intent == IntentType.RESEARCH_DISCOVERY or research_keywords
        research_plan: dict[str, Any] = {"required": research_required, "status": "not_required"}
        if research_required:
            profile = DeepResearchEngine.classify_profile(request)
            policy = POLICIES[profile.value]
            engine = DeepResearchEngine(self.root, providers=[])
            research_plan = {
                "required": True,
                "status": "planned_not_run",
                "profile": profile.value,
                "policy": policy.to_dict(),
                "queries": engine._initial_queries(request, policy),
                "source_categories": ["official_docs", "source_code", "scientific", "package_registries", "developer_communities"],
                "counter_research_rounds": policy.counter_rounds,
                "network_required": True,
                "note": "External deep research must run with approved providers/network; catalog-only evidence is not counted as inspected. If unavailable, report NOT_RUN/BLOCKED honestly.",
            }

        # Capability planning.
        required_caps: list[str] = ["codebase.index", "quality.gate", "dependency.intelligence", "universal.language-registry"]
        if intent.primary_intent in {IntentType.BUG_DIAGNOSIS, IntentType.DEEP_DEBUGGING, IntentType.AUTONOMOUS_REPAIR, IntentType.FULL_PROJECT_ENGINEERING, IntentType.FEATURE_IMPLEMENTATION}:
            required_caps += ["root_cause.investigation", "repair.transactional", "test.runner"]
        if research_required:
            required_caps.append("research.deep")
        if intent.primary_intent == IntentType.BROWSER_UI_INVESTIGATION or domain_ids & {"advanced_web", "wordpress_cms", "ecommerce"} or any(w in text for w in ("browser", "ui", "frontend", "web", "checkout", "responsive", "مرورگر", "فروشگاه")):
            required_caps.append("browser.playwright")
        if intent.primary_intent == IntentType.SECURITY_ASSESSMENT or any(w in text for w in ("security", "auth", "payment", "license", "trading", "امنیت", "پرداخت", "لایسنس")):
            required_caps.append("security.investigation")
        if intent.primary_intent == IntentType.PERFORMANCE_ENGINEERING or any(w in text for w in ("performance", "slow", "latency", "n+1", "بهینه", "کندی")):
            required_caps.append("performance.measurement")
        for cap in domain_dict.get("required_capabilities", []):
            if cap not in required_caps:
                required_caps.append(cap)
        acquisition = CapabilityAcquisitionEngine(self.root)
        gaps = acquisition.detect_gaps(request=request, inventory=inv)
        gap_dicts = [gap.to_dict() for gap in gaps]
        active = [record.capability_id for record in acquisition.registry.list_all(status="ACTIVE")]
        actions = []
        for gap in gaps:
            safe = gap.gap_id in {"parser.toml", "parser.yaml"}
            actions.append({"gap_id": gap.gap_id, "action": "acquire_safe_internal_adapter" if safe else "plan_or_request_approval", "automatic_allowed": safe, "requires_approval": not safe})
        capability_plan = {
            "required": required_caps,
            "active_acquired": active,
            "missing": gap_dicts,
            "gaps": gap_dicts,
            "actions": actions,
            "policy": "Reuse verified active capabilities; acquire low-risk internal adapters through isolated POC/conformance/security review; privileged installs only with explicit approval.",
        }

        # Questions from domain + market intelligence, evaluated by InteractiveDecisionEngine.
        pending_raw: list[dict[str, Any]] = []
        answered_ids = set(answers)
        for q in domain_dict.get("questions", []):
            qid = str(q.get("id"))
            if qid in answered_ids:
                decisions.append({"id": new_id("dec-plan"), "decision_type": str(q.get("type") or "business_decision"), "statement": f"{q.get('question')} -> {answers[qid]}", "source": "USER_CLARIFIED", "evidence": [f"answer:{qid}"], "status": "active"})
                continue
            required = bool(q.get("required", True))
            safe_default = str(q.get("safe_default") or "") or None
            assessment = UncertaintyAssessment(evidence_completeness=0.55, requirement_ambiguity=0.72 if required else 0.3, business_rule_confidence=0.25 if required else 0.65, change_impact=0.82 if required else 0.25, reversibility=0.35 if required else 0.85, expected_cost_of_incorrect_decision=0.78 if required else 0.12)
            decision = self.decision_engine.evaluate(assessment, category="business_rule", can_investigate=False, safe_default=None if required else safe_default)
            if decision.action in {"ask_human", "authorize"}:
                pending_raw.append({**q, "task_id": "domain"})
            elif decision.action == "proceed_with_assumption" and decision.assumption:
                add_assumption(decision.assumption, list(q.get("evidence") or []) + [f"domain_question:{qid}"], "TEMPORARY_ASSUMPTION")
            else:
                add_assumption(str(q.get("recommended_option") or q.get("safe_default") or "Use documented default"), list(q.get("evidence") or []) + [f"domain_question:{qid}"], "TEMPORARY_ASSUMPTION")

        workflow_preview = classify_workflow(request, intent.mode)
        market_questions_mandatory = intent.primary_intent in {IntentType.FEATURE_IMPLEMENTATION, IntentType.FULL_PROJECT_ENGINEERING, IntentType.ARCHITECTURE_IMPROVEMENT, IntentType.CONTINUOUS_IMPROVEMENT} and market_needed and workflow_preview.id != "build_missing"
        for q in market_dict.get("questions", []):
            qid = str(q.get("id"))
            if qid in answered_ids:
                decisions.append({"id": new_id("dec-plan"), "decision_type": str(q.get("type") or "business_decision"), "statement": f"{q.get('question')} -> {answers[qid]}", "source": "USER_CLARIFIED", "evidence": [f"answer:{qid}"], "status": "active"})
                continue
            if not market_questions_mandatory:
                continue
            required = bool(q.get("required", True))
            safe_default = str(q.get("safe_default") or "") or None
            assessment = UncertaintyAssessment(
                evidence_completeness=0.55,
                requirement_ambiguity=0.72 if required else 0.3,
                business_rule_confidence=0.25 if required else 0.65,
                change_impact=0.82 if required else 0.25,
                reversibility=0.35 if required else 0.85,
                expected_cost_of_incorrect_decision=0.78 if required else 0.12,
            )
            decision = self.decision_engine.evaluate(assessment, category="business_rule", can_investigate=False, safe_default=None if required else safe_default)
            if decision.action in {"ask_human", "authorize"}:
                pending_raw.append({**q, "task_id": "market"})
            elif decision.action == "proceed_with_assumption" and decision.assumption:
                add_assumption(decision.assumption, list(q.get("evidence") or []) + [f"market_question:{qid}"], "TEMPORARY_ASSUMPTION")
        for q in market_report.context.assumptions:
            add_assumption(q, list(market_report.context.evidence[:2]) or ["market context resolution"], "ENGINEERING_INFERENCE")
        # Consolidate questions (dedupe/conflict resolution) while preserving stable ids.
        if pending_raw:
            questions = self.question_engine.from_plan_questions("plan", pending_raw)
        else:
            questions = []

        agents = self._select_agents(intent, domain_ids, research_required, text, classify_workflow(request, intent.mode).id)
        workflow = classify_workflow(request, intent.mode)
        graph = TaskGraph(seed_task_graph(workflow))
        self._enrich_tasks(graph, intent, agents, capability_plan, research_required)
        needs_human = bool(questions)
        status = "needs_clarification" if needs_human else "ready"
        if needs_human and all(q.get("type") == "authorization" for q in questions):
            status = "needs_authorization"
        context_summary = {
            "primary_language": inv.primary_language,
            "is_polyglot": inv.is_polyglot,
            "frameworks": [f.name for f in inv.frameworks],
            "components": len(inv.components),
            "files": inv.file_counts,
            "mode": intent.mode,
            "read_only": intent.read_only,
        }
        return DeepEngineeringPlan(
            plan_id=new_id("deep"),
            request=request,
            mode=intent.mode,
            profile=intent.profile,
            deep_engineering=True,
            read_only=intent.read_only,
            requires_changes=intent.mode != "report",
            intent=intent,
            context_summary=context_summary,
            domain_intelligence=domain_dict,
            market_intelligence=market_dict,
            research_plan=research_plan,
            capability_plan=capability_plan,
            agents=agents,
            task_graph=graph,
            questions=questions,
            assumptions=assumptions,
            decisions=decisions,
            risk=intent.risk,
            permissions=intent.permissions,
            evidence_requirements=[
                "Every finding cites concrete repository/tool/test/browser evidence or is labelled inference/hypothesis/assumption.",
                "Missing capability, unavailable tool, disabled network or unexecuted check is reported BLOCKED/NOT_RUN/NEEDS_EXTERNAL_VERIFICATION, never PASS.",
                "Changes require targeted validation, broader regression checks and independent review.",
            ],
            acceptance_criteria=[
                "Requested outcome is addressed in the appropriate Report/Debug/Full Engineering scope.",
                "All executed required checks pass with fresh evidence; unresolved items are listed with reasons.",
                "Report separates current status, root causes, applied fixes, project gaps, upgrade proposals and validation.",
            ],
            validation_procedure="Dynamic Quality Gate discovered checks + specialized evidence (browser/research/security/performance) + independent diff review for changes.",
            retry_policy="Bounded attempts with changed hypothesis/strategy; identical failed signatures are not retried.",
            rollback_procedure="Transactional RepairEngine exact rollback; Report Mode read-only; no production/external side effects without approval.",
            report_sections=list(_REPORT_SECTIONS),
            needs_human_input=needs_human,
            status=status,
            decision_authority="AI",
            assistance_model=ASSISTANCE_MODEL,
            task_graph_advisory=True,
            strategy_is_suggestion=True,
            alternative_strategies=strategy_options(intent.mode),
            cognitive_sovereignty=cognitive_sovereignty_contract(),
        )


__all__ = ["DeepEngineeringOrchestrator", "DeepEngineeringPlan"]
