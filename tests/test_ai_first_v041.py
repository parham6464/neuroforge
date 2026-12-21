"""v0.4.1 AI-First Engineering Sovereignty acceptance and integration tests.

These tests exercise real files, real subprocesses, real mission persistence and
real deterministic analyzers. No LLM or external network is required.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from neuroforge.assist import (
    ANTI_PATTERNS,
    COGNITIVE_SOVEREIGNTY,
    RESULT_CONSISTENCY_AND_COVERAGE_REVIEW,
    ResultConsistencyReviewer,
    ResultState,
    assistance_catalog,
    assistance_overview,
    detect_host_capabilities,
    run_optional_assistance,
)
from neuroforge.core.models import ExecutionMode
from neuroforge.deo import DeepEngineeringOrchestrator
from neuroforge.deployment.capacity import DeploymentReadiness
from neuroforge.frontier import HPEIEngine
from neuroforge.harness import HeadlessInteractionTransport, InteractiveHarness
from neuroforge.identity import (
    DecisionPolicy,
    EngineeringReport,
    EvidenceLedger,
    ReportFinding,
    build_major_findings,
    render_identity_contract,
)
from neuroforge.intelligence.architecture import ArchitectureDetector
from neuroforge.intelligence.codebase import CodebaseIndex
from neuroforge.intelligence.health import ProjectHealthAssessor
from neuroforge.knowledge.global_knowledge import (
    GlobalKnowledgeProvider,
    GlobalKnowledgeStore,
    LearningPromotionPipeline,
)
from neuroforge.llm.orchestrator import LLMOrchestrator
from neuroforge.mission.engine import MissionOrchestrator
from neuroforge.mission.store import MissionStore
from neuroforge.orchestrator import NeuroForge
from neuroforge.testing.dependencies import DependencyScanner
from neuroforge.testing.performance import PerformanceAnalyzer
from neuroforge.testing.test_intelligence import TestQualityAssessor

REPO_ROOT = Path(__file__).resolve().parents[1]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _native_fix_script(root: Path) -> subprocess.CompletedProcess[str]:
    """A stand-alone 'native AI' operation using stdlib only, without importing NeuroForge."""
    script = root / "_native_agent.py"
    _write(
        script,
        "import pathlib, sys\n"
        "assert 'neuroforge' not in sys.modules\n"
        "target = pathlib.Path('calc.py')\n"
        "text = target.read_text(encoding='utf-8')\n"
        "fixed = text.replace('return a - b', 'return a + b')\n"
        "assert fixed != text, 'expected bug was not present'\n"
        "target.write_text(fixed, encoding='utf-8')\n"
        "namespace = {}\n"
        "exec(compile(target.read_text(encoding='utf-8'), str(target), 'exec'), namespace)\n"
        "assert namespace['add'](2, 3) == 5\n"
        "assert 'neuroforge' not in sys.modules\n"
        "print('NATIVE_OK')\n",
    )
    completed = subprocess.run([sys.executable, "-I", "-S", str(script)], cwd=root, capture_output=True, text=True, timeout=30, check=False)
    script.unlink()
    return completed


def _bug_project(tmp_path: Path) -> Path:
    root = tmp_path / "native_project"
    _write(root / "calc.py", "def add(a: int, b: int) -> int:\n    return a - b\n")
    _write(root / "test_calc.py", "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n")
    return root


def _small_report(**overrides: object) -> EngineeringReport:
    base = dict(
        objective="Inspect the project",
        mode="report",
        phase="COMPLETED",
        technologies=["python"],
        findings=[],
        intended_actions=["discover", "report"],
        changes=[],
        tested=[],
        unresolved=["External runtime behavior was not executed"],
        remaining_risks=["Report Mode makes no changes"],
        permission_boundaries=["Report Mode is read-only"],
        confidence={"Discovery": "Observed files", "External": "NOT RUN"},
    )
    base.update(overrides)
    return EngineeringReport(**base)


# 1. Native AI tools are sufficient without NeuroForge.
def test_acceptance_01_ai_completes_task_with_native_host_tools_without_neuroforge(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    result = _native_fix_script(root)
    assert result.returncode == 0, result.stderr
    assert "NATIVE_OK" in result.stdout
    assert "return a + b" in (root / "calc.py").read_text(encoding="utf-8")


# 2. AI can use NeuroForge assistance when it is useful.
def test_acceptance_02_ai_uses_neuroforge_assistance_when_useful(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    _write(root / "requirements.txt", "demo-lib==1.2.3\n")
    mission = MissionOrchestrator(root).inspect("Inspect this project.")
    assert mission.state == "COMPLETED"
    assert mission.report and mission.report["markdown"]
    assert "Level A: Executive Report" in mission.report["markdown"]
    data = neuroforge_overview_for_test(root)
    assert data["cognitive_sovereignty"] == COGNITIVE_SOVEREIGNTY
    assert data["assistance"]["decision_authority"] == "AI"


def neuroforge_overview_for_test(root: Path) -> dict:
    catalog = assistance_catalog()
    assert catalog and all(item["optional"] is True for item in catalog)
    return assistance_overview(host_capabilities={"filesystem": True, "shell": True})


# 3. AI can reject an irrelevant NeuroForge recommendation.
def test_acceptance_03_ai_can_reject_irrelevant_recommendation(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    orchestrator = MissionOrchestrator(root)
    mission = orchestrator.inspect("Inspect this project.")
    before = len(mission.task_graph.tasks)
    updated = orchestrator.record_assistance_decision(
        mission.id,
        claim="Add support for YAML parser capability",
        decision="REJECTED",
        rationale="This project has no YAML parser requirement; optional assistance is not applicable.",
        evidence=["calc.py", "test_calc.py"],
    )
    assert updated.assistance_decisions and updated.assistance_decisions[-1]["decision"] == "REJECTED"
    assert updated.assistance_decisions[-1]["source"] == "AI_JUDGMENT"
    assert len(updated.task_graph.tasks) == before
    reloaded = MissionStore(root / ".neuroforge").load(mission.id)
    assert reloaded.assistance_decisions[-1]["rationale"].startswith("This project has no YAML")


# 4. AI can choose a strategy different from the DEO suggestion.
def test_acceptance_04_ai_can_choose_different_strategy_from_deo_suggestion(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    plan = DeepEngineeringOrchestrator(root).plan("Fix the calculation bug.")
    assert plan.decision_authority == "AI"
    assert plan.task_graph_advisory is True
    assert len(plan.alternative_strategies) >= 2
    data = plan.to_dict()
    assert data["decision_authority"] == "AI" and data["task_graph_advisory"] is True
    orchestrator = MissionOrchestrator(root)
    mission = orchestrator.inspect("Inspect this project.")
    revised = orchestrator.revise_ai_plan(
        mission.id,
        reason="Use a direct native experiment instead of the suggested investigation order.",
        strategy="native_experiment_first",
        add_tasks=[{"id": "ai:experiment", "title": "Run a native direct experiment on calc.py", "depends_on": []}],
        skip_task_ids=["investigate"],
    )
    assert revised.id == mission.id and revised.state == mission.state
    assert revised.plan_revisions[-1]["strategy"] == "native_experiment_first"
    assert revised.task_graph.get("ai:experiment") is not None
    assert revised.plan_revisions[-1]["preserved_terminal_task_ids"] == ["investigate"]
    assert revised.task_graph.get("investigate").status == "done", "completed task outcomes must not be overwritten"
    assert revised.task_graph.get("analyze") is not None


# 5. AI investigates a problem that no built-in scanner detected.
def test_acceptance_05_ai_investigates_problem_not_covered_by_scanner(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    orchestrator = MissionOrchestrator(root)
    mission = orchestrator.inspect("Inspect this project.")
    assert not any("calc" in str(f.get("file") or "") for f in mission.findings)
    updated = orchestrator.add_ai_task(mission.id, task_id="ai:calc-bug", title="Investigate incorrect add() result", description="Observed by native reasoning; scanner did not report it.", depends_on=[])
    assert updated.task_graph.get("ai:calc-bug").metadata["source"] == "AI"
    assert updated.task_graph.get("ai:calc-bug").metadata["advisory"] is False
    native = _native_fix_script(root)
    assert native.returncode == 0 and "return a + b" in (root / "calc.py").read_text(encoding="utf-8")
    recorded = orchestrator.ingest_external_evidence(mission.id, actions=[{"title": "Run native reproduction", "tool": "native_python", "status": "passed", "summary": "add(2,3)==5 after fix", "origin": "HOST_OBSERVED", "evidence": ["calc.py:2"]}])
    assert recorded.external_evidence[-1]["provenance"] == "OBSERVED_VIA_HOST"
    assert recorded.report["action_provenance"]["observed_via_host"]


# 6. Empty scanner result is not proof of absence.
def test_acceptance_06_empty_scanner_result_does_not_imply_absence(tmp_path: Path) -> None:
    _write(tmp_path / "requirements.txt", "-r requirements/base.txt\n")
    _write(tmp_path / "requirements" / "base.txt", "Django==5.2.20\n")
    fake_zero = {"total_dependencies": 0, "manifests": ["requirements.txt"], "notes": []}
    findings = ResultConsistencyReviewer().review_dependencies(tmp_path, fake_zero)
    assert findings and findings[0].rule == "dependency_zero_with_references"
    assert findings[0].result_state == ResultState.NOT_DETECTED.value
    assert "absence" in findings[0].why_it_matters.lower() or "not evidence" in findings[0].why_it_matters.lower()
    assert findings[0].recommended_action and "-r" in findings[0].recommended_action


# 7. Nested requirements files are discovered recursively and deduplicated.
def test_acceptance_07_nested_requirements_files_are_discovered_correctly(tmp_path: Path) -> None:
    _write(tmp_path / "requirements.txt", "-r requirements/base.txt\n-c constraints.txt\n")
    _write(tmp_path / "constraints.txt", "urllib3==2.0.0\n")
    _write(tmp_path / "requirements" / "base.txt", "Django==5.2.20\ncryptography==44.0.0\n-r extra.txt\n")
    _write(tmp_path / "requirements" / "extra.txt", "pytest==8.4.2\nDjango==5.2.20\n")
    _write(tmp_path / "requirements" / "cycle_a.txt", "-r cycle_b.txt\nfoo==1.2.3\n")
    _write(tmp_path / "requirements" / "cycle_b.txt", "-r cycle_a.txt\nbar>=2.0\n")
    report = DependencyScanner().scan(tmp_path, online=False)
    assert report.total_dependencies == 5, report.to_dict()
    assert report.pinned_dependencies == 4 and report.unpinned_dependencies == 1
    from neuroforge.testing.dependencies import inventory

    names = {dep.name for dep in inventory(tmp_path)}
    assert {"django", "cryptography", "pytest", "foo", "bar"} <= names
    assert "urllib3" not in names, "constraint files must not inflate direct dependencies"
    assert "requirements/extra.txt" in report.manifests and "constraints.txt" in report.manifests
    assert report.result_state in {"ACTUAL_ZERO_FINDINGS", "INCOMPLETE", "NOT_EXECUTED"}
    assert not [f for f in report.findings if f.severity in {"high", "critical"}]
    assert report.service_status == "not_run"


# 8. Test methods inside unittest classes are counted.
def test_acceptance_08_test_methods_inside_classes_are_counted(tmp_path: Path) -> None:
    _write(
        tmp_path / "tests" / "test_math.py",
        "import unittest\n\n"
        "class MathTests(unittest.TestCase):\n"
        "    def test_add(self):\n        self.assertEqual(1 + 1, 2)\n"
        "    def test_reject_zero(self):\n        with self.assertRaises(ZeroDivisionError):\n            1 / 0\n"
        "    def test_negative(self):\n        self.assertFalse(False)\n\n"
        "def test_module_level():\n    assert 2 * 2 == 4\n",
    )
    report = TestQualityAssessor().analyze(tmp_path)
    assert report.files_analyzed == 1 and report.tests_analyzed == 4
    assert report.result_state in {"ACTUAL_ZERO_FINDINGS", "FINDINGS"}


# 9. Zero discovered tests can never produce a perfect test-quality score.
def test_acceptance_09_zero_discovered_tests_cannot_produce_perfect_score(tmp_path: Path) -> None:
    _write(tmp_path / "tests" / "test_placeholder.py", "VALUE = 1\n\nclass Helper:\n    def check(self):\n        return VALUE\n")
    _write(tmp_path / "README.md", "# Demo\n")
    report = ProjectHealthAssessor(tmp_path).assess()
    by = {d["dimension"]: d for d in report.to_dict()["dimensions"]}
    assert by["test_quality"]["status"] in {"partial", "not_run", "blocked"}
    assert by["test_quality"]["score"] is None
    assert any("not analyzed" in gap.lower() or "zero" in gap.lower() or "no test" in gap.lower() for gap in by["test_quality"]["gaps"])


# 10. Deployment checks require evidence of the effective configuration.
def test_acceptance_10_deployment_checks_require_effective_configuration_evidence(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    _write(
        root / "config" / "settings.py",
        "import os\n"
        "DEBUG = os.environ.get('DJANGO_DEBUG', '1').lower() in ('1', 'true', 'yes')\n"
        "ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost').split(',')\n"
        "if os.environ.get('DJANGO_SECURE_COOKIES', '0') == '1':\n"
        "    SESSION_COOKIE_SECURE = True\n"
        "    CSRF_COOKIE_SECURE = True\n",
    )
    _write(root / ".gitignore", ".env\n__pycache__/\n")
    index = CodebaseIndex(root, state_dir=tmp_path / "idx")
    index.build()
    profile = ArchitectureDetector().detect(index)
    report = DeploymentReadiness().assess(root, profile, index=index)
    statuses = {item.id: item for item in report.items}
    assert statuses["debug_off"].status == "unknown"
    assert statuses["secure_cookie"].status == "unknown"
    assert "effective" in statuses["debug_off"].evidence.lower() or "environment" in statuses["debug_off"].evidence.lower()
    verified = DeploymentReadiness().assess(root, profile, index=index, effective_config={"debug": False, "secure_cookies": True})
    verified_status = {item.id: item.status for item in verified.items}
    assert verified_status["debug_off"] == "pass" and verified_status["secure_cookie"] == "pass"
    reviewer = ResultConsistencyReviewer().review_deployment(root, {"items": [{"id": "debug_off", "status": "pass", "evidence": "checked settings"}]})
    assert reviewer and reviewer[0].rule == "deployment_debug_unverified"
    index.close()

    negative_cases = {
        "wildcard_in_list": ("DEBUG = False\nALLOWED_HOSTS = ['*', 'example.com']\nSESSION_COOKIE_SECURE = True\nCSRF_COOKIE_SECURE = True\n", "allowed_hosts", "fail"),
        "wildcard_tuple": ("DEBUG = False\nALLOWED_HOSTS = ('*',)\nSESSION_COOKIE_SECURE = True\nCSRF_COOKIE_SECURE = True\n", "allowed_hosts", "fail"),
        "later_env_debug": ("DEBUG = False\nDEBUG = os.environ.get('DJANGO_DEBUG', '1').lower() in ('1', 'true')\nALLOWED_HOSTS = ['example.com']\nSESSION_COOKIE_SECURE = True\nCSRF_COOKIE_SECURE = True\n", "debug_off", "unknown"),
        "single_secure_cookie_flag": ("DEBUG = False\nALLOWED_HOSTS = ['example.com']\nSESSION_COOKIE_SECURE = True\n", "secure_cookie", "fail"),
    }
    for name, (text, item_id, expected) in negative_cases.items():
        project = tmp_path / name
        _write(project / "config" / "settings.py", text)
        _write(project / ".gitignore", ".env\n")
        result = DeploymentReadiness().assess(project, {"primary_language": "python"})
        status = {item.id: item.status for item in result.items}
        assert status[item_id] == expected, (name, item_id, status)


# 11. Performance analysis avoids obvious false positives.
def test_acceptance_11_performance_analysis_avoids_obvious_false_positives(tmp_path: Path) -> None:
    _write(
        tmp_path / "app.py",
        "def text_search(items, text):\n"
        "    hits = []\n"
        "    for item in items:\n"
        "        if text.find(item) >= 0:\n"
        "            hits.append(item)\n"
        "    return hits\n\n"
        "def real_queries(items):\n"
        "    rows = []\n"
        "    for item in items:\n"
        "        rows.append(Order.objects.filter(id=item).first())\n"
        "    return rows\n",
    )
    _write(tmp_path / "migrations" / "0001_initial.py", "def forwards(apps, schema_editor):\n    for row in Order.objects.all():\n        Other.objects.filter(order=row).first()\n")
    _write(tmp_path / "tmp" / "_helper.py", "for row in Order.objects.all():\n    Other.objects.filter(order=row)\n")
    _write(tmp_path / "fadak.zip", "x" * 700_000)
    _write(tmp_path / "static" / "huge.css", "a" * 700_000)
    report = PerformanceAnalyzer(tmp_path).analyze()
    n1 = [f for f in report.findings if f.rule == "n_plus_one"]
    assert len(n1) == 1 and n1[0].file == "app.py" and n1[0].line == 11
    assets = [f.file for f in report.findings if f.rule == "large_asset"]
    assert "fadak.zip" not in assets and "static/huge.css" in assets


# 12. Language detection handles mixed/nested projects and never picks binary over code.
def test_acceptance_12_language_detection_handles_mixed_nested_project(tmp_path: Path) -> None:
    _write(tmp_path / "backend" / "manage.py", "import django\n")
    _write(tmp_path / "backend" / "app" / "views.py", "from django.http import JsonResponse\n")
    _write(tmp_path / "frontend" / "package.json", json.dumps({"dependencies": {"react": "18.3.1"}}))
    _write(tmp_path / "frontend" / "src" / "App.tsx", "export const App = () => null\n")
    for index in range(25):
        _write_binary = tmp_path / "assets" / f"image-{index}.png"
        _write_binary.parent.mkdir(parents=True, exist_ok=True)
        _write_binary.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(200))
    nf = NeuroForge(tmp_path)
    deployment = nf.deployment_report(product_type="saas")
    assert deployment["architecture"]["primary_language"] == "python"


# 13. Generated configuration/state files must not unexpectedly break lint.
def test_acceptance_13_generated_configuration_does_not_break_lint(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    _write(root / "app.py", "def add(a, b):\n    return a + b\n")
    _write(root / "requirements.txt", "-r requirements/base.txt\n")
    _write(root / "requirements" / "base.txt", "PyYAML==6.0.2\n")
    _write(root / "config.yaml", "enabled: true\n")
    mission = MissionOrchestrator(root).inspect("Inspect this project.")
    assert mission.state == "COMPLETED"
    installed = root / ".neuroforge" / "capabilities" / "installed"
    assert not installed.exists(), "Report Mode must not install generated capability adapters into the project"
    assert (root / ".neuroforge" / ".gitignore").exists()
    # A non-report, explicitly approved acquisition may generate an adapter; it must still compile and not break lint.
    from neuroforge.capabilities import CapabilityAcquisitionEngine, CapabilityGap

    plan = DeepEngineeringOrchestrator(root).plan("Inspect and repair this project.")
    gap_dict = next(item for item in plan.capability_plan["gaps"] if item["gap_id"] == "parser.yaml")
    run = CapabilityAcquisitionEngine(root, state_dir=root / ".neuroforge").acquire(CapabilityGap.from_dict(gap_dict), approve=True, activate=True)
    assert run.status in {"verified", "active"}, run.summary
    adapters = list(installed.rglob("adapter.py"))
    assert adapters, "approved acquisition should install its generated adapter"
    adapter_text = adapters[0].read_text(encoding="utf-8-sig")
    assert adapter_text.splitlines()[0] == "# ruff: noqa"
    import py_compile

    py_compile.compile(str(adapters[0]), doraise=True)
    reviewer = ResultConsistencyReviewer()
    assert reviewer.review_generated_artifacts(root, [adapters[0].relative_to(root).as_posix()]) == []
    unsafe = root / ".neuroforge" / "capabilities" / "installed" / "unsafe" / "adapter.py"
    _write(unsafe, "import os\nimport sys\n")
    flagged = reviewer.review_generated_artifacts(root, [unsafe.relative_to(root).as_posix()])
    assert flagged and flagged[0].rule == "generated_artifact_lint_risk"
    assert reviewer.review_generated_artifacts(root, ["../proj_evil/.neuroforge/x.py"]) == []
    unsafe.unlink()
    if importlib.util.find_spec("ruff") is not None:
        linted = subprocess.run([sys.executable, "-m", "ruff", "check", ".", "--no-cache"], cwd=root, capture_output=True, text=True, timeout=60, check=False)
        assert linted.returncode == 0, linted.stdout + linted.stderr


# 14. Missing optional NeuroForge capabilities do not block independent investigation.
def test_acceptance_14_missing_capability_does_not_prevent_alternative_investigation(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    _write(root / "custom.xyz", "opaque format with no installed adapter\n")
    _write(root / "config.yaml", "enabled: true\n")
    plan = DeepEngineeringOrchestrator(root).plan("Inspect and repair this project.")
    assert plan.status in {"ready", "needs_clarification"}
    assert plan.capability_plan["gaps"], "fixture should demonstrate at least one capability gap"
    completed = MissionOrchestrator(root).inspect("Inspect this project.")
    assert completed.state == "COMPLETED" and completed.outcome == "report_complete"
    native = _native_fix_script(root)
    assert native.returncode == 0 and "return a + b" in (root / "calc.py").read_text(encoding="utf-8")


# 15. Optional tool failure does not terminate unrelated safe work.
def test_acceptance_15_tool_failures_do_not_terminate_unrelated_safe_work(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    failed = run_optional_assistance("broken_external_tool", lambda: subprocess.run([sys.executable, "-c", "raise SystemExit(3)"], check=True, capture_output=True))
    assert failed["optional"] is True and failed["status"] == "failed" and "CalledProcessError" in failed["error"]
    native = _native_fix_script(root)
    assert native.returncode == 0 and "return a + b" in (root / "calc.py").read_text(encoding="utf-8")
    orchestrator = MissionOrchestrator(root)
    mission = orchestrator.inspect("Inspect this project.")
    ingested = orchestrator.ingest_external_evidence(mission.id, actions=[{"title": "Optional tool failed", "tool": "broken_external_tool", "status": "failed", "summary": failed["error"], "origin": "HOST_OBSERVED"}])
    assert ingested.state == "COMPLETED" and ingested.external_evidence[-1]["status"] == "failed"


# 16. AI can create its own tasks outside the original task graph.
def test_acceptance_16_ai_can_create_own_tasks_outside_original_graph(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    orchestrator = MissionOrchestrator(root)
    mission = orchestrator.inspect("Inspect this project.")
    assert mission.task_graph.get("ai:manual-probe") is None
    updated = orchestrator.add_ai_task(mission.id, task_id="ai:manual-probe", title="Manually probe add(2, 3)", priority=1, expected_outcome="Observed result recorded")
    task = updated.task_graph.get("ai:manual-probe")
    assert task is not None and task.metadata["source"] == "AI" and task.metadata["decision_owner"] == "AI"
    assert task.status == "pending" and task.priority == 1
    assert orchestrator.mission_status(mission.id)["mission"]["task_graph"]["counts"].get("pending", 0) >= 1


# 17. AI can revise its plan without restarting the mission.
def test_acceptance_17_ai_can_revise_plan_without_restarting_mission(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    orchestrator = MissionOrchestrator(root)
    mission = orchestrator.inspect("Inspect this project.")
    with_optional = orchestrator.add_ai_task(mission.id, task_id="ai:optional-probe", title="Optional probe the AI may drop")
    revised = orchestrator.revise_ai_plan(
        with_optional.id,
        reason="New evidence: native reproduction found the bug faster than static checks.",
        strategy="reproduce_first",
        changes={"note": "Native test is primary evidence; NeuroForge graph remains advisory."},
        add_tasks=[{"id": "ai:experiment", "title": "Run a direct native experiment", "depends_on": []}],
        skip_task_ids=["ai:optional-probe"],
    )
    assert revised.id == mission.id
    assert revised.plan_revisions[-1]["revision"] == 1
    assert revised.plan_revisions[-1]["reason"].startswith("New evidence")
    assert revised.steps_executed == mission.steps_executed
    assert revised.task_graph.get("ai:optional-probe").status == "skipped"
    assert revised.task_graph.get("ai:experiment") is not None
    assert revised.task_graph.get("analyze") is not None
    assert revised.report["assistance"]["plan_revisions"][-1]["strategy"] == "reproduce_first"


# 18. AI can challenge contradictory or incomplete tool results.
def test_acceptance_18_ai_can_challenge_contradictory_tool_results(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    _write(root / "requirements.txt", "-r requirements/base.txt\n")
    _write(root / "requirements" / "base.txt", "Django==5.2.20\n")
    findings = ResultConsistencyReviewer().review_dependencies(root, {"total_dependencies": 0, "manifests": ["requirements.txt"]})
    assert findings and findings[0].rule == "dependency_zero_with_references"
    orchestrator = MissionOrchestrator(root)
    mission = orchestrator.inspect("Inspect this project.")
    updated = orchestrator.record_assistance_decision(mission.id, claim=findings[0].message, decision="CHALLENGED", rationale="Independent inspection of requirements.txt and base.txt shows the project is not empty.", evidence=findings[0].evidence)
    assert updated.assistance_decisions[-1]["decision"] == "CHALLENGED"
    assert updated.report["assistance_decisions"][-1]["evidence"]


# 19. Reports distinguish confirmed facts from hypotheses and risks.
def test_acceptance_19_reports_distinguish_confirmed_facts_from_hypotheses(tmp_path: Path) -> None:
    report = _small_report(
        major_findings=[
            ReportFinding(id="F1", category="CONFIRMED_BUG", severity="high", title="Lint fails", what_is_wrong="Wildcard imports violate Ruff F403.", where="app.py:1", why_it_matters="CI is red.", impact="Regressions can merge unnoticed.", how_discovered="Executed ruff check.", confirmed=True, evidence=["ruff output"], recommended_action="Replace wildcard imports with explicit names in app.py, then rerun ruff and tests.", verification_plan="Run ruff check . and pytest."),
            ReportFinding(id="F2", category="UNVERIFIED_HYPOTHESIS", severity="low", title="Possible slow search", what_is_wrong="Search may be slow under load.", where="search.py:42", why_it_matters="Unknown until measured.", impact="Not established.", how_discovered="Static lead only.", confirmed=False, evidence=["pattern"], recommended_action="Measure search latency with a realistic dataset before optimizing.", verification_plan="Compare p95 latency before and after."),
        ],
        executive_report={"overall_condition": "Needs attention", "most_important_problems": ["CI is red because lint fails."], "business_and_user_impact": ["Regressions can reach users unnoticed."], "what_is_working": ["Project files were inspected."], "what_is_not_working": ["Lint fails."], "fix_first": ["Fix wildcard imports in app.py, then rerun ruff and tests."], "already_fixed": [], "requires_approval": [], "remains_unverified": ["Runtime behavior was not executed."]},
    )
    markdown = report.to_markdown()
    assert "Level A: Executive Report" in markdown and "Level B: Engineering Report" in markdown
    assert markdown.index("Level A: Executive Report") < markdown.index("Level B: Engineering Report")
    payload = report.to_dict()
    categories = {item["category"] for item in payload["major_findings"]}
    assert {"CONFIRMED_BUG", "UNVERIFIED_HYPOTHESIS"} <= categories
    assert "confirmed" in markdown.lower() and "hypothesis" in markdown.lower()


# 20. Reports explain business and user impact in plain language.
def test_acceptance_20_reports_explain_business_and_user_impact_in_plain_language() -> None:
    report = _small_report(
        executive_report={"overall_condition": "Needs attention", "most_important_problems": ["The project's automated quality check is failing."], "business_and_user_impact": ["Broken releases could reach customers without the team noticing."], "what_is_working": ["The site structure is present."], "what_is_not_working": ["The automated check fails."], "fix_first": ["Fix the import errors in the affected files, then rerun the check."], "already_fixed": [], "requires_approval": [], "remains_unverified": ["Live user behavior was not tested."]},
        major_findings=[ReportFinding(id="F1", category="QUALITY_GAP", severity="medium", title="Lint fails", what_is_wrong="Wildcard imports fail lint.", where="app.py:1", why_it_matters="Automated checks stop early.", impact="Bugs can slip into releases.", how_discovered="Ruff output.", confirmed=True, evidence=["F403"], recommended_action="Replace wildcard imports in app.py, then rerun ruff.")],
    )
    markdown = report.to_markdown()
    assert "Needs attention" in markdown
    assert "Broken releases could reach customers" in markdown
    assert "Replace wildcard imports in app.py" in markdown
    assert "Overall project condition" in markdown and "Business and user impact" in markdown


# 21. Reports provide concrete, actionable recommendations.
def test_acceptance_21_reports_provide_actionable_recommendations() -> None:
    report = _small_report(
        findings=[{"severity": "high", "category": "lint", "title": "Ruff failed: F405 and F403", "message": "1027 F405 and 34 F403 violations in Django views.", "file": "home/views.py", "recommendation": "Replace wildcard imports in home/views.py with explicit imported names, then rerun ruff check . and the test suite."}],
        tested=[{"name": "ruff", "status": "failed", "detail": "exit 1"}],
    )
    payload = report.to_dict()
    major = [item for item in payload["major_findings"] if "Ruff" in item["title"] or "wildcard" in str(item).lower() or "F405" in str(item)]
    assert major, payload["major_findings"]
    first = major[0]
    assert "home/views.py" in first["where"] or "home/views.py" in first["affected_files"]
    assert "Replace wildcard imports" in first["recommended_action"]
    assert first["verification_plan"]
    markdown = report.to_markdown()
    assert "Recommended action" in markdown and "Replace wildcard imports in home/views.py" in markdown
    assert "Verification" in markdown or "verification" in markdown.lower()


# 22. Independent actions reconcile into mission evidence without mandatory routing.
def test_acceptance_22_independent_actions_reconcile_without_mandatory_routing(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    orchestrator = MissionOrchestrator(root)
    mission = orchestrator.inspect("Inspect this project.")
    updated = orchestrator.ingest_external_evidence(
        mission.id,
        actions=[
            {"title": "Native test run", "tool": "native_python", "status": "passed", "summary": "add(2,3)==5", "origin": "HOST_OBSERVED", "evidence": ["native stdout"]},
            {"title": "AI read code", "tool": "native_reader", "status": "observed", "summary": "Saw wrong operator", "origin": "AI_REPORTED", "evidence": ["calc.py:2"]},
            {"title": "Production deployment", "tool": "deploy", "status": "not_performed", "summary": "Not authorized", "origin": "NOT_PERFORMED"},
        ],
    )
    prov = updated.report["action_provenance"]
    assert set(prov) >= {"recorded_in_neuroforge", "observed_via_host", "reported_by_ai_unverified", "not_performed"}
    assert any(a["title"] == "Native test run" for a in prov["observed_via_host"])
    assert any(a["title"] == "AI read code" for a in prov["reported_by_ai_unverified"])
    assert any(a["title"] == "Production deployment" for a in prov["not_performed"])
    assert all(a["title"] != "Native test run" or a["origin"] == "HOST_OBSERVED" for a in prov["observed_via_host"])
    assert updated.report["completion_levels"]["engineering_completion"] in {"not_attempted", "not_run"}


# 23. Clarification never grants authorization.
def test_acceptance_23_clarification_does_not_grant_authorization(tmp_path: Path) -> None:
    harness = InteractiveHarness(tmp_path)
    question = harness.request_approval("clarify-only", operation="git.push", description="push main to origin", transport=HeadlessInteractionTransport())
    assert question["status"] == "waiting"
    with pytest.raises(ValueError, match="authorization requires USER_EXPLICIT"):
        harness.submit_answer("clarify-only", question["id"], "yes, approve push", source="USER_CLARIFIED")
    assert harness.is_authorized("clarify-only", "git.push") is False
    assert harness.pending("clarify-only"), "the authorization question must stay open after a clarification attempt"
    harness.submit_answer("clarify-only", question["id"], "approve", source="USER_EXPLICIT")
    assert harness.is_authorized("clarify-only", "git.push") is True
    explicit_q = harness.request_approval("explicit-approval", operation="git.push", description="push main to origin", transport=HeadlessInteractionTransport())
    harness.submit_answer("explicit-approval", explicit_q["id"], "approve", source="USER_EXPLICIT")
    assert harness.is_authorized("explicit-approval", "git.push") is True


# 24. Human approval remains mandatory for protected operations.
def test_acceptance_24_human_approval_remains_mandatory_for_protected_operations() -> None:
    for proposal in ("git push origin main", "Deploy the application to production now.", "Rotate the production secret and delete the old database."):
        decision = DecisionPolicy.evaluate_proposal(proposal)
        assert decision.outcome == "approval_required" and decision.blocked is True, proposal
    allowed = DecisionPolicy.evaluate_proposal("Replace wildcard imports in app.py and run the existing tests.")
    assert allowed.outcome == "accept" and allowed.blocked is False


# 25. HPEI identifies a technical-success / human-quality gap scenario.
def test_acceptance_25_hpei_identifies_technical_success_human_quality_gap() -> None:
    evaluated = HPEIEngine().evaluate(
        intent="Make this shop homepage feel trustworthy and easy to use.",
        evidence={
            "ui_audit": {"status": "passed", "issues": [{"rule": "low-contrast", "severity": "medium", "detail": "secondary text contrast ratio=3.1"}], "viewports": [{"name": "mobile-390", "overflow": False}]},
            "page_metrics": {"headings": 0, "primary_ctas": 0, "body_words": 35, "trust_signals": 0, "empty_states_defined": False},
        },
    )
    assert evaluated["status"] == "evaluated"
    assert evaluated["beyond_sufficiency"]["technically_sufficient"] is True
    assert evaluated["beyond_sufficiency"]["verdict"] in {"needs_refinement", "below_experience_bar"}
    assert evaluated["gaps"] and evaluated["recommended_actions"]
    assert "human" in " ".join(evaluated["boundaries"]).lower()


# 26. Global learning is available without being treated as unquestionable truth.
def test_acceptance_26_global_learning_available_but_not_unquestionable_truth(tmp_path: Path) -> None:
    store = GlobalKnowledgeStore(tmp_path / ".neuroforge" / "global")
    pipeline = LearningPromotionPipeline(store)
    candidate = pipeline.extract({"event": "EXPERIMENT_COMPLETED", "project_id": "p1", "mission_id": "m", "statement": "Connection pooling must be benchmarked against real database concurrency before tuning pool size.", "categories": ["PERFORMANCE", "DATABASE_DESIGN"], "tags": ["connection pool", "database", "performance", "benchmark"], "evidence": ["benchmark experiment"], "confidence": "high", "validation_level": 2})
    record = pipeline.promote(candidate)
    assert record["status"] == "PUBLISHED"
    provider = GlobalKnowledgeProvider(store)
    sources = provider.search("database connection pool performance benchmark", limit=5, round_no=0)
    assert len(sources) == 1 and sources[0].is_primary is False and sources[0].category == "global_knowledge"
    assert "prior experience" in sources[0].snippet.lower() or "hypothesis" in sources[0].snippet.lower() or "global knowledge" in sources[0].snippet.lower()
    fetched = provider.fetch(sources[0])
    assert fetched and ("untrusted" in fetched.content.lower() or "hypothesis" in fetched.content.lower() or "verify" in fetched.content.lower())


# 27. Provider switching preserves AI-first behaviour.
def test_acceptance_27_provider_switching_preserves_ai_first_behaviour(tmp_path: Path) -> None:
    contract = render_identity_contract()
    assert "AI-First, NeuroForge-Assisted" in contract and COGNITIVE_SOVEREIGNTY in contract
    assert "engineering lead" in contract.lower()
    fake_nf = SimpleNamespace(config=SimpleNamespace(max_context_chars=2000))
    plan_result = SimpleNamespace(sections={"blueprint": {}}, mode=ExecutionMode.REPORT, evidence=[], gate=None)
    messages_by_provider = {}
    for kind in ("openai_compatible", "anthropic", "gemini"):
        provider = SimpleNamespace(kind=kind)
        orchestrator = LLMOrchestrator(fake_nf, provider)
        messages = orchestrator._build_messages("Inspect the project without editing.", plan_result)
        system = next(m.content for m in messages if m.role == "system")
        user = next(m.content for m in messages if m.role == "user")
        messages_by_provider[kind] = (system, user)
        assert "AI-First, NeuroForge-Assisted" in system and "engineering lead" in system.lower()
        assert "not authoritative" in user.lower() or "evaluate and challenge" in user.lower()
        assert "only use NeuroForge tools" not in system.lower()
    assert messages_by_provider["openai_compatible"] == messages_by_provider["anthropic"] == messages_by_provider["gemini"]


# 28. Unsupported host features are reported honestly.
def test_acceptance_28_unsupported_host_features_are_reported_honestly() -> None:
    caps = detect_host_capabilities({"filesystem": True, "shell": True, "browser": False})
    assert caps["filesystem"]["status"] == "available"
    assert caps["browser"]["status"] == "unavailable"
    assert caps["image_view"]["status"] == "unknown"
    unknown = detect_host_capabilities()
    assert all(item["status"] == "unknown" for item in unknown.values())
    overview = assistance_overview(host_capabilities={"filesystem": True, "browser": False})
    assert overview["host_capabilities"]["browser"]["status"] == "unavailable"
    assert "not claimed" in json.dumps(overview).lower() or "never claimed" in json.dumps(overview).lower() or "unknown" in overview["host_capability_policy"].lower()
    catalog = assistance_catalog()
    required_fields = {"name", "purpose", "inputs", "outputs", "limitations", "side_effects", "optional", "native_alternative"}
    assert catalog and all(required_fields <= set(item) for item in catalog)


# 29. Optional NeuroForge failure does not break native AI functionality.
def test_acceptance_29_optional_neuroforge_failure_does_not_break_native_functionality(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    # Simulate unavailable NeuroForge state: a regular file where the state directory would be created.
    (root / ".neuroforge").write_text("state directory intentionally unavailable", encoding="utf-8")
    native = _native_fix_script(root)
    assert native.returncode == 0 and "NATIVE_OK" in native.stdout
    assert "return a + b" in (root / "calc.py").read_text(encoding="utf-8")
    # A failed optional assistance operation is recorded as failed data, never raised into the native workflow.
    optional = run_optional_assistance("missing_optional_tool", lambda: (_ for _ in ()).throw(RuntimeError("tool unavailable")))
    assert optional["status"] == "failed" and "tool unavailable" in optional["error"]


# 30. AI completes engineering work with NeuroForge acting only as reminders/evidence assistant.
def test_acceptance_30_ai_completes_work_with_neuroforge_as_reminder_and_evidence_assistant(tmp_path: Path) -> None:
    root = _bug_project(tmp_path)
    _write(root / "requirements.txt", "-r requirements/missing.txt\n")
    orchestrator = MissionOrchestrator(root)
    mission = orchestrator.inspect("Inspect this project.")
    assert mission.state == "COMPLETED"
    assert mission.consistency_findings, "the unreferenced requirements file should produce a blind-spot reminder"
    reminder = mission.report["assistance_reminders"][0]
    assert reminder["rule"] and reminder["recommended_action"]
    native = _native_fix_script(root)
    assert native.returncode == 0 and "return a + b" in (root / "calc.py").read_text(encoding="utf-8")
    updated = orchestrator.ingest_external_evidence(
        mission.id,
        actions=[
            {"title": "Native reproduction after fix", "tool": "native_python", "status": "passed", "summary": "add(2,3)==5", "origin": "HOST_OBSERVED", "evidence": ["native stdout"]},
            {"title": "Independent code inspection", "tool": "native_reader", "status": "observed", "summary": "Found wrong subtraction operator", "origin": "AI_REPORTED", "evidence": ["calc.py:2"]},
        ],
    )
    assert updated.report["assistance_reminders"][0]["rule"] == reminder["rule"]
    assert updated.report["action_provenance"]["observed_via_host"]
    assert updated.report["action_provenance"]["reported_by_ai_unverified"]
    assert updated.report["completion_levels"]["engineering_completion"] in {"not_attempted", "not_run"}
    markdown = updated.report["markdown"]
    assert "Level A: Executive Report" in markdown and "Assistance reminders" in markdown


def test_ai_first_benchmark_runs_scripted_host_vs_assisted_honestly(tmp_path: Path) -> None:
    from neuroforge.benchmark.ai_first import run_ai_first_benchmark, write_ai_first_benchmark

    report = run_ai_first_benchmark(runs=1)
    a = report["arms"]["A_native_host_capabilities"]
    b = report["arms"]["B_neuroforge_assisted"]
    assert a["discovered_issue_ids"] == ["wrong_arithmetic_operator"]
    assert {"wrong_arithmetic_operator", "offline_dependency_advisory", "unresolved_nested_requirement", "weak_test_coverage"} <= set(b["discovered_issue_ids"])
    assert b["defects_discovered"] > a["defects_discovered"]
    assert b["false_positives"] == 0
    assert b["report_human_readability"] > a["report_human_readability"]
    files = write_ai_first_benchmark(report, tmp_path / "bench")
    assert Path(files["json"]).is_file() and Path(files["markdown"]).is_file()
    assert report["not_run"] and report["limitations"] and report["measured_improvement"] is True
    assert "deterministic" in report["method"]


def test_report_explicit_ids_preserved_and_partial_dicts_are_normalized() -> None:
    built = build_major_findings(
        [
            {"id": "RISK-9", "category": "POTENTIAL_RISK", "severity": "high", "title": "B risk", "message": "uncertain"},
            {"id": "BUG-1", "category": "CONFIRMED_BUG", "severity": "high", "title": "A bug", "message": "confirmed"},
        ]
    )
    assert {item.id for item in built} == {"RISK-9", "BUG-1"}
    report = _small_report(major_findings=[{"id": "PART-1", "category": "QUALITY_GAP", "title": "Partial dict finding", "message": "details remain visible"}])
    assert "Partial dict finding" in report.to_markdown()
    payload = report.to_dict()
    assert payload["major_findings"][0]["id"] == "PART-1" and payload["major_findings"][0]["recommended_action"]


def test_identity_contract_states_anti_patterns_and_sovereignty() -> None:
    contract = render_identity_contract()
    assert COGNITIVE_SOVEREIGNTY in contract or "Cognitive sovereignty" in contract
    assert "AI is the engineering lead" in contract or "engineering lead" in contract.lower()
    assert "NeuroForge-only execution" in ANTI_PATTERNS
    assert "Treating tool output as unquestionable truth" in ANTI_PATTERNS
    assert any("empty result" in item.lower() for item in ANTI_PATTERNS)
    assert RESULT_CONSISTENCY_AND_COVERAGE_REVIEW == "RESULT_CONSISTENCY_AND_COVERAGE_REVIEW"
    ledger = EvidenceLedger()
    hypothesis = ledger.hypothesis("The cache may be stale.", sources=["static lead"])
    assert hypothesis.classification == "hypothesis" and hypothesis.state == "unverified"
    assert "observed_fact" not in {hypothesis.classification}
