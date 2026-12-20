"""Persistent evidence-driven mission state machine, task graph, recovery and CLI tests."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from neuroforge.cli import app
from neuroforge.mission import (
    ALLOWED_TRANSITIONS,
    InvalidMissionTransition,
    Mission,
    MissionOrchestrator,
    MissionState,
    MissionStateMachine,
    MissionStore,
    TaskGraph,
    TaskNode,
    TaskStatus,
    classify_workflow,
    project_fingerprint,
    seed_task_graph,
)


def _copy_fixture(repo_root: Path, tmp_path: Path, name: str) -> Path:
    target = tmp_path / name
    shutil.copytree(repo_root / "examples" / "autonomous_fixtures" / name, target)
    return target


def _snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file() and ".neuroforge" not in p.parts and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts}


def test_exactly_thirteen_states_and_invalid_transitions_are_rejected() -> None:
    states = list(MissionState)
    assert len(states) == 13
    assert {state.value for state in states} == {
        "CREATED", "DISCOVERING", "ANALYZING", "INVESTIGATING", "PLANNING", "IMPLEMENTING", "TESTING", "REVIEWING", "REPAIRING", "VERIFYING", "BLOCKED", "COMPLETED", "FAILED",
    }
    assert "NORMAL" not in {state.value for state in states}
    assert MissionState.COMPLETED not in ALLOWED_TRANSITIONS[MissionState.CREATED]
    machine = MissionStateMachine()
    assert not machine.can_transition(MissionState.COMPLETED)
    with pytest.raises(InvalidMissionTransition):
        machine.transition(MissionState.COMPLETED)
    with pytest.raises(InvalidMissionTransition):
        machine.transition("NOT_A_STATE")  # type: ignore[arg-type]
    # A valid chain advances and records every state change.
    for next_state in (MissionState.DISCOVERING, MissionState.ANALYZING, MissionState.INVESTIGATING, MissionState.PLANNING, MissionState.TESTING, MissionState.REPAIRING, MissionState.TESTING, MissionState.REVIEWING, MissionState.VERIFYING, MissionState.COMPLETED):
        machine.transition(next_state, "test path")
    assert machine.state == MissionState.COMPLETED
    assert len(machine.history) == 10
    assert machine.history[0].from_state == "CREATED" and machine.history[-1].to_state == "COMPLETED"
    with pytest.raises(InvalidMissionTransition):
        MissionStateMachine().transition(MissionState.CREATED)
    # Terminal states can only be explicitly reopened for resume/re-discovery.
    assert MissionStateMachine(MissionState.COMPLETED).can_transition(MissionState.DISCOVERING)
    assert not MissionStateMachine(MissionState.COMPLETED).can_transition(MissionState.TESTING)


def test_live_task_graph_dependencies_revisions_priorities_removal_and_roundtrip() -> None:
    graph = TaskGraph()
    graph.add_task(TaskNode(id="discover", title="Discover", priority=2))
    low = graph.add_task(TaskNode(id="nice", title="Optional", depends_on=["discover"], priority=5))
    graph.add_task(TaskNode(id="fix", title="Repair critical defect", depends_on=["discover"], priority=1, expected_outcome="checks pass"))
    assert [t.id for t in graph.ready_tasks()] == ["discover"]
    with pytest.raises(ValueError, match="unknown task"):
        graph.add_task(TaskNode(id="bad", title="Bad", depends_on=["ghost"]))
    with pytest.raises(ValueError, match="already exists"):
        graph.add_task(TaskNode(id="discover", title="Duplicate"))
    graph.revise("discover", status=TaskStatus.DONE.value)
    assert [t.id for t in graph.ready_tasks()] == ["fix", "nice"]
    # New evidence adds dependent task and revises expected outcome.
    graph.add_task(TaskNode(id="verify", title="Verify", depends_on=["fix"], priority=1))
    graph.revise("fix", expected_outcome="targeted + broader checks pass", evidence=["F401 at app.py:1"])
    assert graph.ready_tasks()[0].id == "fix"
    assert "fix" in graph.topological_order() and graph.topological_order().index("discover") < graph.topological_order().index("verify")
    with pytest.raises(ValueError, match="cycle"):
        graph.revise("discover", depends_on=["verify"])
    with pytest.raises(ValueError, match="required by"):
        graph.remove_task("discover")
    # Disproven assumption: task and dependents can be removed deliberately.
    removed = graph.remove_task("fix", cascade=True)
    assert {"fix", "verify"} <= set(removed) and graph.get("verify") is None
    assert graph.get("nice") is low, "unrelated tasks stay in the graph"
    assert graph.get("discover").depends_on == [], "failed cycle revision was rolled back"
    restored = TaskGraph.from_dict(graph.to_dict())
    assert restored.get("discover").status == "done"
    assert restored.get("nice").depends_on == ["discover"]
    assert restored.revision == graph.revision
    with pytest.raises(ValueError):
        graph.revise("discover", depends_on=["discover"])
    counts = graph.counts()
    assert counts["done"] == 1 and counts["pending"] == 1


def test_ordinary_short_requests_select_right_workflow_and_three_modes_only() -> None:
    cases = [
        ("Inspect this project.", "report", "inspect", False),
        ("Review this codebase.", "report", "review", False),
        ("Fix the problems.", "debug", "fix_defects", True),
        ("Make sure everything works.", "full_engineering", "verify_all", False),
        ("Improve this application.", "full_engineering", "improve", False),
        ("Make this project production-ready.", "full_engineering", "production_ready", False),
        ("Build the missing functionality.", "full_engineering", "build_missing", True),
        ("Find and fix performance issues.", "debug", "fix_performance", True),
        ("Fix the slow checkout page.", "debug", "fix_performance", True),
        ("Something broke in this project, fix it.", "debug", "fix_defects", True),
        ("Make the checkout flow better.", "full_engineering", "general", False),
    ]
    for request, mode, workflow_id, requires_changes in cases:
        workflow = classify_workflow(request, mode)
        assert workflow.id == workflow_id, (request, workflow.id)
        assert workflow.mode == mode
        assert workflow.requires_changes is requires_changes
    prod = classify_workflow("Make this project production-ready.", "full_engineering")
    assert prod.production_checks is True
    assert len(seed_task_graph(prod)) >= 7
    assert mission_modes() == {"report", "debug", "full_engineering"}


def mission_modes() -> set[str]:
    from neuroforge.core.models import ExecutionMode

    return {mode.value for mode in ExecutionMode}


def test_report_mode_is_read_only_records_findings_and_never_claims_quality_pass(repo_root: Path, tmp_path: Path) -> None:
    root = _copy_fixture(repo_root, tmp_path, "utf8_bom")
    before = _snapshot(root)
    orchestrator = MissionOrchestrator(root)
    mission = orchestrator.inspect("Inspect this project.")
    assert mission.state == "COMPLETED"
    assert mission.mode == "report"
    assert mission.outcome == "report_complete"
    assert mission.workflow["id"] == "inspect"
    assert _snapshot(root) == before, "Report Mode must not change project source"
    assert mission.gate_report is None and mission.gate_valid is False
    assert mission.changes == {}
    assert not [a for a in mission.actions if a.get("phase") == "repair"]
    assert any(f["category"] == "encoding" and "BOM" in f["title"] for f in mission.findings)
    assert mission.report and "Engineering Report" in mission.report["markdown"]
    assert any("Report Mode is read-only" in boundary for boundary in mission.report["permission_boundaries"])
    assert "NOT RUN" not in mission.report["tested"] and mission.report["tested"] == []
    states = [h["to_state"] for h in mission.state_history]
    assert "DISCOVERING" in states and "ANALYZING" in states and "TESTING" not in states and "IMPLEMENTING" not in states
    store = MissionStore(root / ".neuroforge")
    loaded = store.load(mission.id)
    assert loaded.state == "COMPLETED"
    events = store.events(mission.id)
    assert any(e["event"] == "state.transition" for e in events)
    assert any(e["event"] == "mission.created" for e in events)


def test_full_engineering_lint_mission_repairs_validates_reviews_and_completes(repo_root: Path, tmp_path: Path) -> None:
    root = _copy_fixture(repo_root, tmp_path, "python_lint")
    original = (root / "app.py").read_text(encoding="utf-8")
    assert "import os" in original
    orchestrator = MissionOrchestrator(root)
    mission = orchestrator.improve("Fix the problems in this project.")  # default Full Engineering mode
    assert mission.mode == "full_engineering"
    assert mission.workflow["id"] == "fix_defects"
    assert mission.state == "COMPLETED", mission.outcome_reason
    assert mission.outcome == "verified"
    assert "import os" not in (root / "app.py").read_text(encoding="utf-8")
    assert list(mission.changes) == ["app.py"]
    assert mission.gate_report["verdict"] == "PASS"
    assert {c["id"]: c["status"] for c in mission.gate_report["checks"]}["python:pytest"] == "passed"
    assert {c["id"]: c["status"] for c in mission.gate_report["checks"]}["python:ruff"] == "passed"
    external = next(c for c in mission.gate_report["checks"] if c["id"] == "python:dependency-audit")
    assert external["required"] is False and external["status"] == "needs_external_verification"
    assert mission.review["verdict"] == "approved" and mission.review_current is True
    assert mission.task_graph.get("review").status == "done" and mission.task_graph.get("verify").status == "done"
    fix_tasks = [t for t in mission.task_graph.tasks.values() if t.kind == "repair"]
    assert fix_tasks and all(t.status == "done" and t.verification_status == "passed" for t in fix_tasks)
    assert not mission.findings, "the old failed-lint finding must be resolved by fresh passing evidence"
    states = [h["to_state"] for h in mission.state_history]
    assert states[:5] == ["DISCOVERING", "ANALYZING", "INVESTIGATING", "PLANNING", "TESTING"]
    assert "REPAIRING" in states and "REVIEWING" in states and states[-1] == "COMPLETED"
    assert states.count("TESTING") >= 2, "checks must rerun after repair"
    assert [a for a in mission.actions if a["phase"] == "repair"][0]["result"]["status"] == "repaired"
    assert mission.report["outcome"] == "verified"
    assert any("pytest" in c["name"].lower() or "Django" in c["name"] for c in mission.report["tested"])
    assert any("production" in b.lower() and "approval" in b.lower() for b in mission.report["permission_boundaries"])
    json.dumps(mission.to_dict())


def test_bom_and_dependency_vulnerability_missions_apply_safe_repairs(repo_root: Path, tmp_path: Path) -> None:
    bom = _copy_fixture(repo_root, tmp_path, "utf8_bom")
    assert (bom / "legacy.py").read_bytes().startswith(b"\xef\xbb\xbf")
    mission = MissionOrchestrator(bom).start("Fix the problems in this project.", mode="debug")
    assert mission.state == "COMPLETED", mission.outcome_reason
    assert not (bom / "legacy.py").read_bytes().startswith(b"\xef\xbb\xbf")
    assert mission.review["verdict"] == "approved"
    bom_task = next(t for t in mission.task_graph.tasks.values() if t.id == "encoding:bom:legacy.py")
    assert bom_task.status == "done" and bom_task.verification_status == "passed"
    assert not [f for f in mission.findings if "BOM" in f["title"]]

    dep = _copy_fixture(repo_root, tmp_path, "dependency_vulnerability")
    dep_mission = MissionOrchestrator(dep).start("Fix the problems in this project.", mode="debug")
    assert dep_mission.state == "COMPLETED", dep_mission.outcome_reason
    assert "demo-lib==1.2.4" in (dep / "requirements.txt").read_text(encoding="utf-8")
    assert "demo-lib==1.2.3" not in (dep / "requirements.txt").read_text(encoding="utf-8")
    assert not [f for f in dep_mission.findings if "vulnerable dependency" in f["title"].lower()]
    assert any(a["phase"] == "repair" and a["result"]["status"] == "repaired" for a in dep_mission.actions)


def test_django_fixture_repairs_lint_when_django_present_and_blocks_honestly_when_missing(repo_root: Path, tmp_path: Path) -> None:
    import importlib.util

    root = _copy_fixture(repo_root, tmp_path, "django_lint")
    mission = MissionOrchestrator(root).start("Fix the problems in this project.", mode="debug")
    assert "import os" not in (root / "app" / "pricing.py").read_text(encoding="utf-8"), "safe lint repair should still be applied"
    checks = {c["id"]: c["status"] for c in mission.gate_report["checks"]}
    if importlib.util.find_spec("django") is None:
        assert mission.state == "BLOCKED"
        assert checks["python:django-check:root"] == "blocked"
        assert "not installed" in mission.outcome_reason or "Quality Gate BLOCKED" in mission.outcome_reason
    else:
        assert mission.state == "COMPLETED", mission.outcome_reason
        assert checks["python:django-check:root"] == "passed"


def test_unrepairable_test_and_business_rule_defects_fail_with_evidence_and_no_changes(repo_root: Path, tmp_path: Path) -> None:
    for name in ("broken_test", "business_rule_defect"):
        root = _copy_fixture(repo_root, tmp_path, name)
        before = _snapshot(root)
        mission = MissionOrchestrator(root).start("Fix the problems in this project.", mode="debug")
        assert mission.state == "FAILED", (name, mission.outcome_reason)
        assert mission.outcome == "failed"
        assert mission.gate_report["verdict"] == "FAIL"
        assert _snapshot(root) == before, f"{name}: no unsafe blind change is permitted"
        assert mission.changes == {}
        unresolved = " ".join(mission.report["unresolved"])
        assert "Python test suite" in unresolved or "pytest" in unresolved
        repair_actions = [a for a in mission.actions if a["phase"] == "repair"]
        assert repair_actions and repair_actions[0]["result"]["status"] == "unsupported"
        assert any(t.kind == "repair" and t.status == "blocked" for t in mission.task_graph.tasks.values())


def test_production_ready_and_build_missing_do_not_fake_completion(repo_root: Path, tmp_path: Path) -> None:
    root = _copy_fixture(repo_root, tmp_path, "python_lint")
    # Clean the lint defect first so the only blocker for production readiness is external audit evidence.
    (root / "app.py").write_text("def add(left: int, right: int) -> int:\n    return left + right\n", encoding="utf-8")
    mission = MissionOrchestrator(root).improve("Make this project production-ready.")
    assert mission.workflow["id"] == "production_ready"
    audit = next(c for c in mission.gate_report["checks"] if c["id"] == "python:dependency-audit")
    assert audit["required"] is True and audit["status"] == "needs_external_verification"
    assert mission.gate_report["verdict"] == "BLOCKED"
    assert mission.state == "BLOCKED"
    assert "NEEDS_EXTERNAL_VERIFICATION" in mission.report["markdown"] or "needs_external_verification" in mission.report["markdown"]

    design = MissionOrchestrator(root).improve("Build the missing functionality for team billing.")
    assert design.workflow["id"] == "build_missing"
    assert design.state == "BLOCKED"
    assert design.changes == {}
    assert "feature-generation" in design.outcome_reason or "missing capability" in design.outcome_reason
    assert design.gate_report["verdict"] == "PASS", "baseline checks pass, yet the requested feature cannot be faked"


def test_resume_reinspects_repository_and_completes_without_replaying_blindly(repo_root: Path, tmp_path: Path) -> None:
    root = _copy_fixture(repo_root, tmp_path, "python_lint")
    first = MissionOrchestrator(root, max_steps=3).start("Fix the problems in this project.", mode="debug")
    assert first.state == "BLOCKED" and first.steps_executed == 3
    assert "Step budget exhausted" in first.outcome_reason
    mission_id = first.id
    # External drift occurs while the mission is interrupted.
    with (root / "app.py").open("a", encoding="utf-8") as handle:
        handle.write("\n# user edit while mission was interrupted\n")
    before_fp = project_fingerprint(root)
    assert before_fp != first.repo_fingerprint
    second = MissionOrchestrator(root, max_steps=14, max_repairs=3).resume(mission_id)
    assert second.id == mission_id
    assert second.state == "COMPLETED", second.outcome_reason
    assert second.repo_changed_on_resume is True
    transitions = [(h["from_state"], h["to_state"]) for h in second.state_history]
    assert ("BLOCKED", "DISCOVERING") in transitions
    assert any("resume" in h["reason"].lower() for h in second.state_history)
    assert "import os" not in (root / "app.py").read_text(encoding="utf-8")
    assert "# user edit while mission was interrupted" in (root / "app.py").read_text(encoding="utf-8"), "uncommitted user edit must be preserved"
    store = MissionStore(root / ".neuroforge")
    assert any(e.get("event") == "resume.drift" and e.get("changed") is True for e in store.events(mission_id))
    assert second.steps_executed <= 14


def test_resume_returns_completed_mission_unchanged_and_missing_id_errors(tmp_path: Path) -> None:
    store = MissionStore(tmp_path / ".neuroforge")
    with pytest.raises(FileNotFoundError):
        store.latest()
    mission = Mission(request="x", mode="report", state="COMPLETED", outcome="report_complete")
    store.save(mission)
    loaded = MissionOrchestrator(tmp_path).resume(mission.id)
    assert loaded.state == "COMPLETED" and loaded.steps_executed == 0
    with pytest.raises(FileNotFoundError):
        store.load("missing")
    with pytest.raises(ValueError):
        store.load("../escape")


def test_cli_inspect_repair_mission_status_and_auto_discover_verify(repo_root: Path, tmp_path: Path) -> None:
    runner = CliRunner()
    bom = _copy_fixture(repo_root, tmp_path, "utf8_bom")
    inspected = runner.invoke(app, ["inspect", "--project", str(bom), "--json"])
    assert inspected.exit_code == 0, inspected.output[:1000]
    data = json.loads(inspected.output)
    assert data["mission"]["state"] == "COMPLETED" and data["mission"]["outcome"] == "report_complete"
    assert (bom / "legacy.py").read_bytes().startswith(b"\xef\xbb\xbf")

    lint = _copy_fixture(repo_root, tmp_path, "python_lint")
    # verify --auto-discover must fail before repair and pass after repair.
    failed_verify = runner.invoke(app, ["verify", "--project", str(lint), "--auto-discover", "--json"])
    assert failed_verify.exit_code == 1
    fail_data = json.loads(failed_verify.output)
    assert fail_data["status"] == "FAIL" and "python:ruff" in {c["id"] for c in fail_data["gate"]["checks"]}
    repaired = runner.invoke(app, ["repair", "--project", str(lint), "--json", "Fix the problems in this project."])
    assert repaired.exit_code == 0, repaired.output[-2000:]
    mission_data = json.loads(repaired.output)
    assert mission_data["mission"]["state"] == "COMPLETED"
    mission_id = mission_data["mission"]["id"]
    status = runner.invoke(app, ["mission-status", mission_id, "--project", str(lint), "--json"])
    assert status.exit_code == 0
    status_data = json.loads(status.output)
    assert status_data["mission"]["id"] == mission_id and len(status_data["events"]) >= 1
    passed_verify = runner.invoke(app, ["verify", "--project", str(lint), "--auto-discover", "--json"])
    assert passed_verify.exit_code == 0, passed_verify.output[-1500:]
    pass_data = json.loads(passed_verify.output)
    assert pass_data["status"] == "PASS" and pass_data["gate"]["verdict"] == "PASS"
    assert all(c["status"] in {"passed", "needs_external_verification", "not_run"} for c in pass_data["gate"]["checks"])

    maturity = runner.invoke(app, ["maturity", "--project", str(lint), "--json"])
    assert maturity.exit_code == 0
    mat_data = json.loads(maturity.output)
    assert mat_data["adapters"] and mat_data["detected_languages"]
    assert any(item["language"] == "python" for item in mat_data["detected_languages"])
    assert "identity_contract" in mat_data and any(row["adapter_id"] == "python" for row in mat_data["adapters"])
