"""v0.4 Deep Engineering Orchestrator + Interactive Engineering Harness tests."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from neuroforge.deo import DeepEngineeringOrchestrator, IntentType
from neuroforge.harness import (
    CLIInteractionTransport,
    DecisionLedger,
    HarnessEventBus,
    HeadlessInteractionTransport,
    InteractionStateMachine,
    InteractiveDecisionEngine,
    InteractiveHarness,
    QuestionGenerationEngine,
    UncertaintyAssessment,
)
from neuroforge.mission.engine import MissionOrchestrator

REPO_ROOT = Path(__file__).resolve().parents[1]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_intent_understanding_is_context_aware_and_preserves_scope(tmp_path: Path) -> None:
    deo = DeepEngineeringOrchestrator(tmp_path)
    explain = deo.plan("What does the pricing function do?")
    assert explain.intent.primary_intent == IntentType.QUESTION_EXPLANATION
    assert explain.mode == "report" and explain.read_only is True and not explain.requires_changes

    report = deo.plan("Only inspect this project and report; do not modify any files.")
    assert report.mode == "report" and report.read_only is True
    assert report.intent.primary_intent in {IntentType.CODE_INVESTIGATION, IntentType.PROJECT_QUALITY_ASSESSMENT}
    assert all(task.kind not in {"repair"} for task in report.task_graph.tasks.values())

    fix = deo.plan("Fix the checkout crash when a discount is applied.")
    assert fix.mode in {"debug", "full_engineering"}
    assert fix.intent.primary_intent in {IntentType.BUG_DIAGNOSIS, IntentType.DEEP_DEBUGGING, IntentType.AUTONOMOUS_REPAIR}
    roles = {a["role"] for a in fix.agents}
    assert {"root_cause_investigator", "implementation_engineer", "test_engineer", "independent_code_reviewer"} <= roles
    assert "repository_investigator" in roles
    assert "release_engineer" not in roles  # minimum effective set, not every agent for every task

    research = deo.plan("Find the best Android embedded browser library and compare all alternatives.")
    assert research.research_plan["required"] is True
    assert research.research_plan["profile"] in {"deep", "comprehensive"}
    assert research.research_plan["policy"]["unique_references_target"] >= 100
    assert any("geckoview" in q.get("id", "").lower() or "geckoview" in q.get("question", "").lower() for q in research.questions)
    assert any(b["name"] == "GeckoView Android" for b in research.domain_intelligence["blueprints"])


def test_deo_plan_contains_dependency_aware_task_graph_capabilities_and_report_contract(tmp_path: Path) -> None:
    _write(tmp_path / "pyproject.toml", "[project]\nname='demo'\nversion='1.0.0'\n")
    plan = DeepEngineeringOrchestrator(tmp_path).plan("Make this project production-ready and fix security issues.")
    assert plan.deep_engineering is True
    assert plan.mode == "full_engineering"
    tasks = list(plan.task_graph.tasks.values())
    assert len(tasks) >= 5
    for task in tasks:
        assert task.objective and task.expected_outcome
        assert task.assigned_agent and task.required_capabilities is not None
        assert task.evidence_requirements and task.acceptance_criteria
        assert task.validation_procedure and task.retry_policy and task.rollback_procedure
        assert task.permission_requirements is not None
    assert any(task.depends_on for task in tasks)
    assert plan.capability_plan["required"] and "missing" in plan.capability_plan
    assert any(gap["gap_id"] == "parser.toml" for gap in plan.capability_plan["missing"])
    assert any("security_auditor" == a["role"] for a in plan.agents)
    assert {"current_status", "root_causes", "debug_and_fixes", "project_gaps", "upgrade_proposals", "validation"} <= set(plan.report_sections)
    data = plan.to_dict()
    assert data["deep_engineering"] is True and data["task_graph"]["tasks"] and "intent" in data


def test_deo_market_context_questions_pause_ambiguous_store_but_resolved_context_proceeds(tmp_path: Path) -> None:
    deo = DeepEngineeringOrchestrator(tmp_path)
    plan = deo.plan("Build an online store.")
    assert plan.needs_human_input is True and plan.status == "needs_clarification"
    assert any(q["id"] == "market.operating_country" for q in plan.questions)
    assert any(q["id"] == "market.customer_countries" for q in plan.questions)
    assert plan.market_intelligence["context"]["operating_country"] is None
    assert "ecommerce" in {d["id"] for d in plan.domain_intelligence["domains"]}

    _write(tmp_path / "market.json", json.dumps({"operating_country": "DE", "legal_entity_jurisdiction": "DE", "primary_market": "DE", "customer_countries": ["DE"]}))
    resolved = DeepEngineeringOrchestrator(tmp_path).plan("Build an online store.")
    assert resolved.needs_human_input is False and resolved.status == "ready"
    assert resolved.market_intelligence["context"]["operating_country"] == "DE"
    assert not any(q["id"].startswith("market.") for q in resolved.questions)


def test_interactive_decision_engine_investigates_low_risk_defaults_and_escalates_high_impact_only() -> None:
    engine = InteractiveDecisionEngine()
    low = engine.evaluate(UncertaintyAssessment(evidence_completeness=0.7, requirement_ambiguity=0.3, change_impact=0.15, reversibility=0.9, expected_cost_of_incorrect_decision=0.15), category="ui_ux", safe_default="keep existing visual style")
    assert low.action == "proceed_with_assumption" and low.requires_human is False and low.assumption

    high = engine.evaluate(UncertaintyAssessment(evidence_completeness=0.4, requirement_ambiguity=0.85, business_rule_confidence=0.2, change_impact=0.9, reversibility=0.15, expected_cost_of_incorrect_decision=0.9), category="business_rule")
    assert high.action == "ask_human" and high.requires_human is True and high.question_type == "business_decision"

    investigable = engine.evaluate(UncertaintyAssessment(evidence_completeness=0.3, requirement_ambiguity=0.4, change_impact=0.5, reversibility=0.6), category="debugging", can_investigate=True)
    assert investigable.action == "investigate" and investigable.requires_human is False

    auth = engine.evaluate(UncertaintyAssessment(security_risk=0.9, change_impact=0.9, reversibility=0.1, expected_cost_of_incorrect_decision=0.95), category="authorization")
    assert auth.action == "authorize" and auth.requires_human is True and auth.question_type == "authorization"


def test_question_generation_deduplicates_and_reconciles_conflicting_subagent_questions() -> None:
    qgen = QuestionGenerationEngine()
    first = qgen.make(mission_id="m1", task_id="domain", qtype="business_decision", question="Should refunds over 30 days require manager approval?", why="Affects authorization and refund policy.", options=[{"label": "Yes", "consequences": "Stricter control"}, {"label": "No", "consequences": "Simpler flow"}], recommended="Yes", evidence=["policy draft"], ambiguity="refund_approval")
    dup = qgen.make(mission_id="m1", task_id="backend", qtype="business_decision", question="Should refunds over 30 days require manager approval?", why="Same policy from backend.", options=[{"label": "Yes", "consequences": "Stricter control"}, {"label": "No", "consequences": "Simpler flow"}], recommended="Yes", evidence=["policy draft"], ambiguity="refund_approval")
    conflict = qgen.make(mission_id="m1", task_id="security", qtype="business_decision", question="Should refunds over 30 days require manager approval?", why="Security wants stronger control.", options=[{"label": "Yes", "consequences": "Stricter control"}, {"label": "Only above 50% or 60 days", "consequences": "Tiered review"}], recommended="Only above 50% or 60 days", evidence=["security review", "policy draft"], ambiguity="refund_approval")
    merged = qgen.consolidate([first, dup, conflict])
    assert len(merged) == 1
    q = merged[0]
    assert q["id"] == first["id"] and q["task_id"] in {"domain", "security"}
    assert {o["label"] for o in q["options"]} == {"Yes", "No", "Only above 50% or 60 days"}
    assert q["recommended_option"] == "Only above 50% or 60 days"
    assert any("conflict" in note.lower() for note in q["reconciliation_notes"])
    assert q["correlation_id"] and q["mission_id"] == "m1" and q["why_it_matters"] and q["evidence"]


def test_decision_ledger_persists_sources_and_clarification_never_authorizes(tmp_path: Path) -> None:
    ledger = DecisionLedger(tmp_path / ".neuroforge" / "harness", "mission-1")
    assumption = ledger.record_decision(decision_type="assumption", statement="Preserve existing visual style.", source="TEMPORARY_ASSUMPTION", evidence=["no redesign requested"])
    assert assumption["source"] == "TEMPORARY_ASSUMPTION" and assumption["status"] == "active"
    q = ledger.create_question(qtype="clarification", question="Should the header stay fixed on mobile?", why_it_matters="Affects layout and accessibility.", options=[{"label": "Keep fixed", "consequences": "Same behavior"}, {"label": "Make static", "consequences": "More content space"}], recommended_option="Make static", evidence=["accessibility audit"], required=True)
    # Clarification answer cannot be treated as authorization even if it contains approval words.
    answered = ledger.answer_question(q["id"], "yes, approve deploy to production", source="USER_CLARIFIED")
    assert answered["status"] == "answered" and answered["answer"] == "yes, approve deploy to production"
    assert ledger.is_authorized("deploy.production") is False
    auth_q = ledger.create_question(qtype="authorization", question="Authorize production deployment?", why_it_matters="Changes real users.", options=[{"label": "approve", "consequences": "Deployment allowed for this scope"}, {"label": "deny", "consequences": "No deployment"}], recommended_option="deny", evidence=["production change"], required=True)
    ledger.answer_question(auth_q["id"], "approve", source="USER_EXPLICIT")
    assert ledger.is_authorized("deploy.production") is True
    invalidated = ledger.invalidate_assumptions(reason="User changed header requirement", evidence=["answer to header question"])
    assert invalidated and all(item["status"] == "invalidated" for item in invalidated)
    reloaded = DecisionLedger(tmp_path / ".neuroforge" / "harness", "mission-1")
    assert reloaded.get_decision(assumption["id"])["status"] == "invalidated"
    assert len(reloaded.decisions()) >= 3 and reloaded.pending_questions() == []
    with pytest.raises(KeyError):
        reloaded.answer_question("q-does-not-exist", "x")


def test_interaction_state_machine_and_harness_answer_resume_invalidation_headless_and_cli(tmp_path: Path) -> None:
    machine = InteractionStateMachine("NEEDS_CLARIFICATION")
    machine.transition("WAITING_FOR_USER")
    machine.transition("ANSWER_RECEIVED")
    machine.transition("DECISION_RESOLVED")
    machine.transition("RESUMING_EXECUTION")
    assert machine.state == "RESUMING_EXECUTION"
    with pytest.raises(ValueError):
        InteractionStateMachine("NEEDS_CLARIFICATION").transition("DECISION_RESOLVED")

    harness = InteractiveHarness(tmp_path)
    headless = HeadlessInteractionTransport()
    pending = harness.ask(mission_id="m-headless", question={"id": "q1", "type": "business_decision", "question": "Perpetual or subscription licenses?", "why_it_matters": "Changes billing architecture.", "options": [{"label": "Perpetual", "consequences": "One-time"}, {"label": "Subscription", "consequences": "Renewals"}], "recommended_option": "Subscription", "required": True}, transport=headless)
    assert pending["status"] == "waiting" and pending["answer"] is None
    assert harness.pending("m-headless") and len(harness.pending("m-headless")) == 1
    # A new harness instance preserves unanswered questions and reconstructed context.
    reloaded = InteractiveHarness(tmp_path)
    ctx = reloaded.resume_context("m-headless")
    assert ctx["pending_questions"] and ctx["pending_questions"][0]["id"] == "q1"
    assert ctx["objective"] and ctx["safety_restrictions"]
    # Unanswered question remains pending until a real answer arrives.
    assert reloaded.submit_answer("m-headless", "q1", "Subscription")["status"] == "answered"
    assert reloaded.pending("m-headless") == []

    cli = CLIInteractionTransport(input_fn=lambda prompt: "Subscription", output_fn=lambda text: None)
    assert cli.can_ask is True
    cli_harness = InteractiveHarness(tmp_path, transport=cli)
    result = cli_harness.ask(mission_id="m-cli", question={"id": "q2", "type": "business_decision", "question": "Choose license model", "why_it_matters": "Billing architecture", "options": [{"label": "Perpetual", "consequences": "One-time"}, {"label": "Subscription", "consequences": "Renewals"}], "required": True})
    assert result["status"] == "answered" and result["answer"] == "Subscription"


def test_event_bus_hooks_enforce_tool_policy_deterministically_and_persist_events(tmp_path: Path) -> None:
    bus = HarnessEventBus(tmp_path / ".neuroforge" / "harness", "m-hooks")
    seen: list[str] = []
    bus.subscribe("pre_tool", lambda event: (seen.append(event["payload"].get("tool", "")), event["payload"].get("tool") != "deploy.production")[1])
    bus.subscribe("post_tool", lambda event: seen.append("post:" + str(event["payload"].get("tool"))))
    blocked = bus.run_tool("deploy.production", {"target": "prod"}, mission_id="m-hooks", correlation_id="corr-1")
    assert blocked["status"] == "blocked" and blocked["allowed"] is False
    assert seen[0] == "deploy.production"
    ok = bus.run_tool("read.project", {"path": "."}, mission_id="m-hooks", correlation_id="corr-2")
    assert ok["status"] == "completed" and ok["allowed"] is True
    assert "post:read.project" in seen
    events = bus.events()
    types = [e["event"] for e in events]
    assert "TOOL_CALL_REQUESTED" in types and "TOOL_CALL_FAILED" in types and "TOOL_CALL_STARTED" in types and "TOOL_CALL_COMPLETED" in types
    assert all(e["id"] and e["at"] and e["correlation_id"] for e in events)
    reloaded = HarnessEventBus(tmp_path / ".neuroforge" / "harness", "m-hooks")
    assert len(reloaded.events()) == len(events)


def test_mission_engine_uses_deo_and_pauses_for_required_questions_then_resumes_after_answers(tmp_path: Path) -> None:
    orchestrator = MissionOrchestrator(tmp_path)
    mission = orchestrator.start("Build an online store.")
    assert mission.state == "BLOCKED" and mission.outcome == "waiting_for_user"
    assert mission.deo_plan and mission.deo_plan["deep_engineering"] is True
    assert mission.interaction["state"] in {"NEEDS_CLARIFICATION", "NEEDS_HUMAN_DECISION", "WAITING_FOR_USER"}
    pending = mission.interaction["pending_questions"]
    assert {q["id"] for q in pending} >= {"market.operating_country", "market.customer_countries"}
    assert not any(p.name == "index.html" for p in tmp_path.rglob("*"))
    # Still waiting until every mandatory question is answered.
    unchanged = orchestrator.resume(mission.id)
    assert unchanged.state == "BLOCKED" and unchanged.outcome == "waiting_for_user"

    harness = InteractiveHarness(tmp_path)
    harness.submit_answer(mission.id, "market.operating_country", "Germany")
    harness.submit_answer(mission.id, "market.customer_countries", "Germany")
    resumed = orchestrator.resume(mission.id)
    assert resumed.id == mission.id
    assert resumed.outcome != "waiting_for_user"
    assert resumed.interaction.get("pending_questions", []) == []
    assert resumed.context_answers.get("market.operating_country") == "Germany"
    assert resumed.deo_plan and resumed.deo_plan["market_intelligence"]["context"]["operating_country"] == "DE"


def test_clear_utf8_bom_mission_flows_through_deo_and_completes_without_questions(tmp_path: Path) -> None:
    fixture = REPO_ROOT / "examples" / "autonomous_fixtures" / "utf8_bom"
    project = tmp_path / "bom_project"
    shutil.copytree(fixture, project)
    orchestrator = MissionOrchestrator(project)
    mission = orchestrator.start("Fix the problems in this project.")
    assert mission.deo_plan and mission.deo_plan["deep_engineering"] is True
    assert mission.outcome != "waiting_for_user"
    assert mission.state == "COMPLETED", (mission.outcome, mission.outcome_reason)
    assert not (project / "legacy.py").read_bytes().startswith(b"\xef\xbb\xbf")
    assert mission.report and "permission_boundaries" in mission.report
    assert all(any(t.get("id") == tid for t in mission.deo_plan["task_graph"]["tasks"]) for tid in ("discover", "plan", "verify"))
