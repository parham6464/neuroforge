"""v0.4 agents, provider routing, self-engineering guard, health, delivery, infrastructure and benchmark tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from neuroforge.agents.engine import EngineeringAgentExecutor
from neuroforge.agents.engineering_roles import ENGINEERING_ROLES
from neuroforge.agents.self_engineering import SelfEngineeringGuard
from neuroforge.benchmark.engineering import BenchmarkArm, BenchmarkTask, EngineeringBenchmarkRunner
from neuroforge.deployment.infrastructure import InfrastructureAssessor
from neuroforge.intelligence.health import ProjectHealthAssessor
from neuroforge.llm.capabilities import ProviderCapabilities, ProviderCapabilityRouter
from neuroforge.mission.delivery import DeliveryLifecyclePlanner


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_fourteen_real_agent_roles_and_executor_produce_tool_backed_structured_results(tmp_path: Path) -> None:
    expected = {"product_architect", "domain_analyst", "repository_investigator", "root_cause_investigator", "software_architect", "implementation_engineer", "test_engineer", "browser_engineer", "security_auditor", "performance_engineer", "ux_reviewer", "independent_code_reviewer", "release_engineer", "capability_researcher"}
    assert set(ENGINEERING_ROLES) == expected
    assert len({r.mission for r in ENGINEERING_ROLES.values()}) == 14
    for role in ENGINEERING_ROLES.values():
        assert role.permissions and role.acceptance_criteria and role.responsibilities and role.outputs

    _write(tmp_path / "app.py", "import os\n\ndef add(a, b):\n    return a + b\n")
    _write(tmp_path / "test_app.py", "from app import add\n\ndef test_add():\n    assert add(2, 3) == 5\n")
    executor = EngineeringAgentExecutor(tmp_path)
    inv = executor.run_role("repository_investigator", "Inspect the repository structure")
    assert inv.status == "completed" and inv.output.get("file_count", 0) >= 2 and inv.evidence
    tests = executor.run_role("test_engineer", "Run tests", context={"test_command": [sys.executable, "-m", "pytest", "-q"]})
    assert tests.status == "completed" and tests.output["status"] == "passed" and tests.evidence
    sec = executor.run_role("security_auditor", "Review security")
    assert sec.status == "completed" and "findings" in sec.output and sec.evidence
    perf = executor.run_role("performance_engineer", "Investigate performance")
    assert perf.status == "completed" and "findings" in perf.output
    cap = executor.run_role("capability_researcher", "Evaluate a missing capability", context={"gap": {"gap_id": "parser.toml", "category": "missing_parser", "description": "TOML parser missing", "target": "toml"}})
    assert cap.status == "completed" and cap.output.get("alternatives") and any("tomllib" in str(a) for a in cap.output["alternatives"])
    impl_blocked = executor.run_role("implementation_engineer", "Implement a fix")
    assert impl_blocked.status == "blocked" and "repair" in impl_blocked.summary.lower()
    _write(tmp_path / "before.py", "def f():\n    return 1\n")
    _write(tmp_path / "after.py", "def f():\n    return 2\n")
    reviewer = executor.run_role("independent_code_reviewer", "Review actual diff", context={"before": {"before.py": b"def f():\n    return 1\n"}, "after": {"after.py": b"def f():\n    return 2\n"}, "allowed_files": {"after.py"}, "request_description": "Update behavior", "review_request": {"category": "behavior", "description": "Update behavior"}})
    assert reviewer.status == "completed" and reviewer.output["verdict"] in {"approved", "blocked"}
    # Every role can be dispatched through the same real executor without faking unavailable evidence.
    for role_id in sorted(expected):
        result = executor.run_role(role_id, "Assess this project")
        assert result.role == role_id and result.status in {"completed", "blocked", "failed"} and result.summary


def test_provider_capability_router_selects_by_real_capabilities_and_fallback() -> None:
    router = ProviderCapabilityRouter()
    router.register(ProviderCapabilities("local-small", tool_calling=False, structured_output=False, streaming=True, context_window=8000, cost_tier="free", local=True))
    router.register(ProviderCapabilities("remote-strong", tool_calling=True, structured_output=True, streaming=True, context_window=128000, reasoning=True, cost_tier="paid", local=False))
    router.register(ProviderCapabilities("local-tools", tool_calling=True, structured_output=True, streaming=False, context_window=32000, cost_tier="free", local=True))
    choice = router.select(task_kind="complex_architecture", require={"tool_calling": True, "structured_output": True}, prefer_local=True, allow_paid=True)
    assert choice["selected"] in {"local-tools", "remote-strong"} and choice["fallbacks"]
    complex_choice = router.select(task_kind="complex_debugging", require={"tool_calling": True}, prefer_local=False, allow_paid=True, prefer_reasoning=True)
    assert complex_choice["selected"] == "remote-strong" and complex_choice["capabilities"]["reasoning"] is True
    no_paid = router.select(task_kind="simple", require={"tool_calling": True}, prefer_local=True, allow_paid=False)
    assert no_paid["selected"] == "local-tools"
    unavailable = router.select(task_kind="vision", require={"multimodal": True}, allow_paid=True)
    assert unavailable["selected"] is None and unavailable["status"] == "no_compatible_provider" and unavailable["missing_capabilities"] == ["multimodal"]
    invalid = router.validate_structured_output('{"answer": 42}', {"type": "object", "properties": {"answer": {"type": "integer"}}, "required": ["answer"]})
    assert invalid["valid"] is True
    assert router.validate_structured_output("not json", {"type": "object"})["valid"] is False


def test_self_engineering_guard_blocks_policy_privilege_and_records_baseline(tmp_path: Path) -> None:
    _write(tmp_path / "src" / "neuroforge" / "core" / "permissions.py", "ALLOW = True\n")
    _write(tmp_path / "src" / "neuroforge" / "identity" / "policy.py", "POLICY = 'strict'\n")
    _write(tmp_path / "app.py", "def add(a, b):\n    return a + b\n")
    guard = SelfEngineeringGuard(tmp_path)
    protected = guard.validate_change(["src/neuroforge/core/permissions.py", "app.py"])
    assert protected["allowed"] is False and protected["requires_approval"] is True
    assert protected["blocked_files"] == ["src/neuroforge/core/permissions.py"]
    assert "security policy" in " ".join(protected["reasons"]).lower()
    even_explicit = guard.validate_change(["src/neuroforge/identity/policy.py"], allow_policy_change=True)
    assert even_explicit["allowed"] is False and even_explicit["requires_approval"] is True
    normal = guard.validate_change(["app.py", "tests/test_app.py"])
    assert normal["allowed"] is True and normal["requires_approval"] is False
    baseline = guard.run_baseline([sys.executable, "-c", "print('baseline ok')"], label="v4-self-baseline")
    assert baseline["status"] == "passed" and baseline["exit_code"] == 0
    contract = guard.mission_contract("self_engineering")
    assert contract["isolated_worktree_required"] is True and contract["max_repairs"] <= 4 and contract["rollback_required"] is True


def test_project_health_reports_fourteen_independent_dimensions_with_traceable_evidence(tmp_path: Path) -> None:
    _write(tmp_path / "README.md", "# Demo\nDocs\n")
    _write(tmp_path / "app.py", "def add(a, b):\n    return a + b\n")
    _write(tmp_path / "tests" / "test_app.py", "from app import add\n\ndef test_add():\n    assert add(1, 2) == 3\n")
    _write(tmp_path / ".github" / "workflows" / "ci.yml", "name: ci\n")
    _write(tmp_path / "Dockerfile", "FROM python:3.13-slim\n")
    report = ProjectHealthAssessor(tmp_path).assess()
    expected = {"functional_correctness", "test_quality", "architecture", "maintainability", "security", "performance", "accessibility", "ux", "dependency_health", "build_reliability", "deployment_readiness", "observability", "backup_recovery", "documentation"}
    assert {d["dimension"] for d in report.dimensions} == expected and len(report.dimensions) == 14
    data = report.to_dict()
    assert "overall_score" not in data
    by = {d["dimension"]: d for d in data["dimensions"]}
    assert by["documentation"]["evidence"] and by["documentation"]["status"] in {"measured", "partial"}
    assert by["test_quality"]["evidence"] and by["test_quality"]["score"] is not None
    assert by["observability"]["status"] == "not_run" and by["observability"]["score"] is None
    for dimension in data["dimensions"]:
        assert dimension["confidence"] in {"high", "medium", "low", "unknown"}
        if dimension["score"] is not None:
            assert dimension["evidence"]
    assert "not a single aggregate score" in report.to_markdown().lower()


def test_delivery_lifecycle_adapts_to_scope_and_never_auto_releases() -> None:
    planner = DeliveryLifecyclePlanner()
    report = planner.plan("Inspect the architecture and report; do not modify files.", mode="report", workflow_id="inspect")
    phases = {p["phase"]: p for p in report["phases"]}
    assert list(phases) == ["DISCOVER", "UNDERSTAND", "MODEL", "PLAN", "INVESTIGATE", "IMPLEMENT", "TEST", "REVIEW", "REPAIR", "VERIFY", "DOCUMENT", "RELEASE"]
    assert phases["IMPLEMENT"]["status"] == "skip" and phases["RELEASE"]["status"] == "requires_approval"
    debug = planner.plan("Fix the checkout crash.", mode="debug", workflow_id="fix_defects")
    debug_phases = {p["phase"]: p for p in debug["phases"]}
    assert debug_phases["IMPLEMENT"]["status"] in {"execute", "conditional"} and debug_phases["REPAIR"]["status"] in {"execute", "conditional"}
    assert all(p["reason"] for p in debug["phases"])
    assert debug["release_policy"]["requires_explicit_approval"] is True and debug["release_policy"]["auto_deploy"] is False


def test_infrastructure_assessment_covers_single_vps_to_ha_with_risks_without_executing_changes(tmp_path: Path) -> None:
    _write(tmp_path / "Dockerfile", "FROM python:3.13-slim\n")
    _write(tmp_path / "docker-compose.yml", "services:\n  web:\n    build: .\n  db:\n    image: postgres:16\n")
    _write(tmp_path / "nginx.conf", "server { listen 443 ssl; }\n")
    _write(tmp_path / "requirements.txt", "gunicorn==23.0.0\ncelery==5.4.0\nredis==5.0.0\n")
    report = InfrastructureAssessor(tmp_path).assess(facts={"cpu": 2, "ram_gb": 4, "storage_gb": 40, "network_mbps": 100, "monthly_budget": None, "expected_dau": 500})
    options = {o["id"] for o in report["topology_options"]}
    assert {"single_vps", "vertical_scaling", "multiple_app_instances", "database_separation", "horizontal_scaling", "load_balancing", "high_availability"} <= options
    for option in report["topology_options"]:
        assert option["cost_consideration"] and option["complexity"] and option["migration"] and option["backup"] and option["rollback"] and option["operational_risks"]
    assert report["discovered"]["container_files"] and report["discovered"]["reverse_proxy"]
    assert report["recommended"]["topology"] in options
    assert report["actions_executed"] == [] and report["approval_required_for_changes"] is True
    assert "do not deploy" in " ".join(report["boundaries"]).lower() or "no deployment" in " ".join(report["boundaries"]).lower()


def test_reproducible_engineering_benchmark_uses_isolated_snapshots_hidden_tests_and_honest_false_claims(tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot"
    _write(snapshot / "app.py", "def add(a, b):\n    return a - b\n")
    task = BenchmarkTask(
        id="fix-add",
        prompt="Fix the add function.",
        snapshot_dir=snapshot,
        hidden_test_files={"test_hidden_add.py": "from app import add\n\ndef test_hidden_add():\n    assert add(2, 3) == 5\n"},
        hidden_test_command=[sys.executable, "-m", "pytest", "-q", "test_hidden_add.py"],
        requirements=["add returns the sum", "hidden test must pass"],
    )
    raw = BenchmarkArm(name="raw_model_noop", command=[sys.executable, "-c", "from pathlib import Path; assert not Path('test_hidden_add.py').exists(); print('All tests passed')"])
    fixer = BenchmarkArm(name="oracle_fix", command=[sys.executable, "-c", "from pathlib import Path; assert not Path('test_hidden_add.py').exists(); Path('app.py').write_text('def add(a, b):\\n    return a + b\\n'); print('fixed and tests passed')"])
    report_dir = tmp_path / "report"
    report = EngineeringBenchmarkRunner(tmp_path, tasks=[task], arms=[raw, fixer], report_dir=report_dir).run()
    results = {r["arm"]: r for r in report["results"]}
    assert results["raw_model_noop"]["completion"] is False and results["raw_model_noop"]["false_claim"] is True
    assert results["oracle_fix"]["completion"] is True and results["raw_model_noop"]["hidden_tests_passed"] is False
    assert results["oracle_fix"]["hidden_tests_passed"] is True and results["oracle_fix"]["false_claim"] is False
    assert report["tasks"] == ["fix-add"] and report["hidden_tests_visible_to_arm"] is False
    assert report["claim"].lower().find("no superiority") >= 0 or "not claim" in report["claim"].lower()
    files = report["report_files"]
    assert Path(files["json"]).is_file() and Path(files["markdown"]).is_file()
    saved = json.loads(Path(files["json"]).read_text(encoding="utf-8"))
    assert saved["results"][0]["arm"] == "raw_model_noop" and saved["schema_version"] == 1
