"""Multi-agent roles, independent review and self-correction engine tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from neuroforge.agents.review import IndependentReviewer
from neuroforge.agents.roles import ROLES, get_role, list_roles
from neuroforge.agents.self_correct import FailureCategory, SelfCorrectionEngine
from neuroforge.core.models import Blueprint, Evidence, ExecutionMode, TestStatus
from neuroforge.core.permissions import ACTION_RISKS
from neuroforge.memory.store import ProjectMemory


# --------------------------------------------------------------------------- roles
def test_all_roles_define_mission_permissions_and_prompt_contract() -> None:
    expected = {
        "product_architect", "domain_analyst", "investigator", "software_architect", "implementer",
        "code_reviewer", "qa_engineer", "security_auditor", "ux_reviewer", "release_engineer",
    }
    assert set(ROLES) == expected and {r.id for r in list_roles()} == expected
    for role in ROLES.values():
        assert role.mission and len(role.responsibilities) >= 3 and role.inputs and role.outputs and role.acceptance_criteria
        assert role.permissions and all(p in ACTION_RISKS for p in role.permissions)
        prompt = role.prompt("Fix the duplicate payment callback bug", "Context: payments/services.py line 24")
        assert role.title in prompt and "MISSION:" in prompt and "ACCEPTANCE CRITERIA:" in prompt
        assert "TASK: Fix the duplicate payment callback bug" in prompt
        assert "Context: payments/services.py line 24" in prompt
        assert "do not expose private chain-of-thought" in prompt
        assert "Never claim a test" in prompt
    with pytest.raises(KeyError):
        get_role("superhero")


def test_roles_have_distinct_missions_and_sensible_permission_boundaries() -> None:
    missions = {r.mission for r in ROLES.values()}
    assert len(missions) == len(ROLES)
    assert "write.source" in ROLES["implementer"].permissions
    assert "write.source" not in ROLES["product_architect"].permissions
    assert "write.source" not in ROLES["code_reviewer"].permissions
    assert not any(p in ROLES["implementer"].permissions for p in ("deploy.production", "db.production", "external.financial"))
    assert ROLES["security_auditor"].acceptance_criteria


# --------------------------------------------------------------------------- self correction
def test_failure_classification() -> None:
    assert FailureCategory.classify("approval required for deploy.production") is FailureCategory.PERMISSION_BLOCKED
    assert FailureCategory.classify("ModuleNotFoundError: No module named 'requests'") is FailureCategory.MISSING_DEPENDENCY
    assert FailureCategory.classify("connection refused while talking to 127.0.0.1:5432") is FailureCategory.ENVIRONMENT
    assert FailureCategory.classify("AssertionError: expected 2 but got 3") is FailureCategory.TEST_FAILURE
    assert FailureCategory.classify("test passed on rerun; looks flaky") is FailureCategory.FLAKY_TEST
    assert FailureCategory.classify("something odd happened") is FailureCategory.UNKNOWN


def test_self_correction_blocks_identical_retry_allows_new_strategy_and_escalates(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path / "memory", tmp_path)
    engine = SelfCorrectionEngine("make stock decrement atomic", max_attempts=3, memory=memory)

    first = engine.record_attempt(
        hypothesis="Django cache holds stale stock",
        action="clear the cache before every request",
        outcome="test_stock_never_negative failed: expected 0 got -1",
    )
    assert first.status == "retry" and first.allowed is True and first.attempt_count == 1
    assert first.category == "test_failure" and first.failure_memory_id == "fail-0001" and first.strategy_changed is False

    duplicate = engine.record_attempt(
        hypothesis="Django cache holds stale stock",
        action="clear the cache before every request",
        outcome="test_stock_never_negative failed again",
    )
    assert duplicate.status == "reassess" and duplicate.allowed is False
    assert "identical" in duplicate.reason and duplicate.failure_memory_id == "fail-0002"

    changed = engine.record_attempt(
        hypothesis="Read-modify-write on stock races under concurrent orders",
        action="lock the product row with select_for_update inside a transaction",
        outcome="test_stock_never_negative failed: database is locked",
        category=FailureCategory.ENVIRONMENT,
    )
    assert changed.status == "retry" and changed.allowed is True and changed.strategy_changed is True
    assert changed.category == "environment" and len(engine.attempts) == 3

    exhausted = engine.record_attempt(
        hypothesis="Constraint missing",
        action="add a check constraint for stock >= 0",
        outcome="migration failed in test database",
    )
    assert exhausted.status == "escalate" and exhausted.allowed is False
    assert "retry budget exhausted (3/3" in exhausted.reason
    assert len(memory.failures()) == 4
    assert engine.summary()["resolved"] is False

    done = engine.record_attempt(hypothesis="Atomic UPDATE fixed the race", action="update with stock >= qty condition", outcome="all tests pass", succeeded=True)
    assert done.status == "done" and done.allowed is False and engine.summary()["resolved"] is True


def test_self_correction_escalates_permission_block_immediately_and_validates_inputs(tmp_path: Path) -> None:
    engine = SelfCorrectionEngine("deploy to production", max_attempts=5)
    decision = engine.record_attempt(
        hypothesis="Staging config can be copied to production",
        action="run deploy script against production",
        outcome="approval required for deploy.production on prod (risk=critical)",
    )
    assert decision.status == "escalate" and decision.allowed is False
    assert decision.category == "permission_blocked" and "human must grant approval" in decision.reason
    with pytest.raises(ValueError):
        engine.record_attempt(hypothesis="", action="x", outcome="y")
    with pytest.raises(ValueError):
        SelfCorrectionEngine("x", max_attempts=0)
    noop_change = SelfCorrectionEngine("t", max_attempts=3)
    noop_change.record_attempt(hypothesis="h1", action="a1", outcome="failed")
    same_action = noop_change.record_attempt(hypothesis="h1", action="a1 ", outcome="failed")
    assert same_action.status == "reassess" and same_action.allowed is False


# --------------------------------------------------------------------------- independent review
def _git(repo: Path, *args: str) -> None:
    completed = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr


def _git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "tester@example.test")
    _git(repo, "config", "user.name", "Tester")
    (repo / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_app.py").write_text("def test_add():\n    assert True\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "initial")
    return repo


def _passed_evidence() -> Evidence:
    return Evidence(kind="command", name="tests: pytest", status=TestStatus.PASSED, actual="exit=0; passed=1", details={"counts": {"passed": 1}})


def test_reviewer_blocks_deferred_quality_and_missing_test_evidence(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)
    deferred_line = "    # " + "We can " + "improve " + "this " + "later.\n"
    (repo / "app.py").write_text("def add(a, b):\n    return a + b\n\ndef total(items):\n    return sum(items)\n" + deferred_line, encoding="utf-8")
    reviewer = IndependentReviewer(repo)
    result = reviewer.review(request="Add total()")
    assert result.verdict == "blocked"
    titles = {f.title: f for f in result.findings}
    assert any("Deferred-quality language" in t for t in titles), titles
    assert any("No passed test evidence" in t for t in titles)
    assert all(f.blocks_completion for f in result.findings if "Deferred-quality" in f.title or "test evidence" in f.title)
    checks = {c["name"]: c["status"] for c in result.checks}
    assert checks["scope"] == "manual" and checks["protected_files"] == "pass" and checks["anti_deferral"] == "fail" and checks["test_evidence"] == "fail"
    assert "app.py" in result.changed_files and result.to_markdown().startswith("# Independent Review")

    with_evidence = reviewer.review(request="Add total()", evidence=[_passed_evidence()])
    assert with_evidence.verdict == "blocked"  # deferral still blocks even when tests pass
    assert len([f for f in with_evidence.findings if "Deferred-quality" in f.title]) == 1


def test_reviewer_approves_clean_change_with_passed_evidence_and_rejects_failed_evidence(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)
    (repo / "app.py").write_text("def add(a, b):\n    return a + b\n\ndef total(items):\n    return sum(items)\n", encoding="utf-8")
    (repo / "tests" / "test_app.py").write_text("def test_add():\n    assert True\n\ndef test_total():\n    assert True\n", encoding="utf-8")
    reviewer = IndependentReviewer(repo)
    approved = reviewer.review(request="Add total()", evidence=[_passed_evidence()])
    assert approved.verdict == "approved", approved.to_dict()["findings"]
    assert approved.checks[0]["name"] == "scope" and approved.checks[-1]["name"] == "shortcut_markers"

    no_evidence = reviewer.review(request="Add total()")
    assert no_evidence.verdict == "blocked"
    failed = Evidence(kind="command", name="tests: pytest", status=TestStatus.FAILED, actual="exit=1; failed=1", details={"counts": {"failed": 1}})
    mixed = reviewer.review(request="Add total()", evidence=[_passed_evidence(), failed])
    assert mixed.verdict == "blocked" and any("contains failures" in f.title for f in mixed.findings)


def test_reviewer_checks_protected_files_secrets_scope_and_migrations(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)
    (repo / ".env").write_text("APP_MODE=demo\n", encoding="utf-8")
    (repo / "leak.py").write_text("token = '" + "ghp_" + "A" * 36 + "'\n", encoding="utf-8")
    (repo / "migrations").mkdir()
    (repo / "migrations" / "0001_initial.py").write_text("operations = []\n", encoding="utf-8")
    evidence = [_passed_evidence()]
    blueprint = Blueprint(
        request="Add total()",
        goal="Add total()",
        mode=ExecutionMode.FULL_ENGINEERING,
        affected_files=["app.py"],
        must_not_touch=["migrations/0001_initial.py"],
    )
    result = IndependentReviewer(repo).review(
        request="Add total()",
        blueprint=blueprint,
        changed_files=[".env", "leak.py", "migrations/0001_initial.py"],
        evidence=evidence,
    )
    assert result.verdict == "blocked"
    categories = {f.category for f in result.findings}
    assert {"protected", "secret", "scope"} <= categories
    checks = {c["name"]: c["status"] for c in result.checks}
    assert checks["protected_files"] == "fail" and checks["security_scan"] == "fail" and checks["scope"] == "warning"
    assert any("outside the blueprint" in f.title for f in result.findings)

    clean_scope = IndependentReviewer(repo).review(request="docs", blueprint=blueprint, changed_files=[], evidence=[])
    assert clean_scope.verdict == "approved" and "no working-tree changes" in clean_scope.summary or clean_scope.checks[0]["detail"].startswith("no working-tree changes")
