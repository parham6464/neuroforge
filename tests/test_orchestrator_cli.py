"""Orchestrator and real CLI tests: modes, read-only guarantees, evidence gates, JSON API."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from examples.demo_store.server import serve_in_thread
from neuroforge.core.models import ExecutionMode, TestStatus
from neuroforge.deployment.capacity import CapacityInputs
from neuroforge.errors import PermissionDenied
from neuroforge.orchestrator import NeuroForge
from neuroforge.reporting import render_plan_markdown


def _snapshot_outside_state(root: Path) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if rel.startswith(".neuroforge/") or "__pycache__" in rel or rel.endswith(".pyc"):
            continue
        snapshot[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return snapshot


def _env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if extra:
        env.update(extra)
    return env


def _cli(*args: str, cwd: Path, home: Path | None = None, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    extra = {"NEUROFORGE_HOME": str(home or Path(os.environ.get("TEMP", ".")) / "nf-home-test")}
    return subprocess.run([sys.executable, "-m", "neuroforge", *args], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=_env(extra))


# --------------------------------------------------------------------------- orchestrator
def test_report_mode_is_read_only_for_project_and_never_runs_commands(copy_sample_django: Path) -> None:
    before = _snapshot_outside_state(copy_sample_django)
    nf = NeuroForge(copy_sample_django)
    result = nf.plan("وضعیت پروژه رو بررسی کن و گزارش بده", run_tests=True, test_command="this-command-must-not-run")
    after = _snapshot_outside_state(copy_sample_django)
    assert before == after, "Report Mode must not create/modify/delete any project file outside .neuroforge"
    assert result.mode is ExecutionMode.REPORT and result.intent.explicit is True
    assert result.gate is None and result.evidence == []
    assert result.blueprint is not None and result.blueprint.mode is ExecutionMode.REPORT
    assert "Inspect the actual project" in [s.title for s in result.blueprint.steps]
    assert any("no source changes" in s.description.lower() or "read-only" in s.description.lower() for s in result.blueprint.steps)
    assert result.sections["architecture"]["stack"]
    assert result.sections["overview"]["route_count"] == 5
    trace_kinds = [event["kind"] for event in result.events]
    assert "commands.skipped" in trace_kinds and "run.finished" in trace_kinds
    assert nf.memory.stats()["sessions"] == 1
    assert nf.memory.load_state()["last_mode"] == "report"
    handover = (nf.config.memory_dir / "sessions" / "latest-handover.md").read_text(encoding="utf-8")
    assert "Session Handover" in handover and "not applicable" in handover
    assert (nf.config.memory_dir / "architecture" / "latest.json").exists()
    markdown = render_plan_markdown(result)
    assert "Report (read-only)" in markdown and "Not applicable: Report Mode" in markdown
    assert "No test or verification command was executed" in markdown


def test_full_plan_discovers_implicit_requirements_and_reports_incomplete_gate(copy_sample_django: Path) -> None:
    nf = NeuroForge(copy_sample_django)
    result = nf.plan("برای فروشگاه اینترنتی یک پنل مدیریت سفارش بساز")
    assert result.mode is ExecutionMode.FULL_ENGINEERING
    assert result.intent is not None and "fa:change" in result.intent.signals
    sections = result.sections
    assert sections["product"]["domains"][0]["domain"] == "ecommerce"
    discovered = [r for r in sections["product"]["requirements"] if r["discovered"] and r["category"] in {"essential", "expected"}]
    titles = " | ".join(r["title"] for r in discovered)
    assert "Prevent duplicate payment processing" in titles and "Keep stock consistent" in titles and "Return and refund" in titles
    assert result.blueprint is not None
    joined_scope = "\n".join(result.blueprint.discovered_scope)
    assert "A_essential_completion" in joined_scope and "Prevent duplicate payment processing" in joined_scope
    assert "Add tests with the change" in [s.title for s in result.blueprint.steps]
    assert "No intentional quality deferral" in " ".join(s.description for s in result.blueprint.steps)
    assert result.blueprint.business_rules and result.blueprint.acceptance_criteria and result.blueprint.test_requirements
    assert result.blueprint.unknown_questions
    assert ".env" in result.blueprint.must_not_touch
    assert result.gate is not None and result.gate.status == "INCOMPLETE"
    test_check = next(c for c in result.gate.checks if c.name == "tests executed and passed")
    assert test_check.status is TestStatus.NOT_RUN and test_check.required is True
    assert result.evidence == []
    context = sections["context"]
    assert context["total_chars"] <= nf.config.max_context_chars
    assert [s["name"] for s in context["sections"]][:2] == ["task", "blueprint"]
    assert (nf.config.state_dir / "plans" / f"{result.blueprint.task_id}.md").exists()
    assert nf.memory.stats()["sessions"] == 1 and nf.memory.stats()["has_architecture"] is True
    markdown = render_plan_markdown(result)
    assert "Requirements you did not spell out" in markdown and "**INCOMPLETE**" in markdown
    assert "Full Engineering" in markdown and "Blueprint" in markdown


def test_planner_records_product_assumptions_as_decisions_not_auto_scope(copy_sample_django: Path) -> None:
    nf = NeuroForge(copy_sample_django)
    result = nf.plan("نرم‌افزار مطب و پرونده پزشکی برای کلینیک بساز")
    assert result.mode is ExecutionMode.FULL_ENGINEERING
    assert result.sections["product"]["domains"][0]["domain"] == "healthcare_clinic"
    assert any("C_independent_capability" in item for item in result.blueprint.discovered_scope), "optional aligned capabilities are classified as Category C"
    assert any("Needs product confirmation" in item and "retention" in item.lower() for item in result.blueprint.out_of_scope_ideas)
    assert any("Confirm whether" in q for q in result.blueprint.unknown_questions)
    assert any("medical record" in r.lower() or "clinical" in r.lower() for r in result.blueprint.business_rules)


def test_debug_plan_runs_real_failing_tests_and_gate_fails(copy_sample_django: Path) -> None:
    (copy_sample_django / "tests").mkdir(exist_ok=True)
    (copy_sample_django / "tests" / "test_bad_smoke.py").write_text("def test_intentional_failure():\n    assert 1 == 2\n", encoding="utf-8")
    (copy_sample_django / "tests" / "test_ok_smoke.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    nf = NeuroForge(copy_sample_django)
    command = [sys.executable, "-m", "pytest", "-q", "tests/test_bad_smoke.py"]
    failing = nf.plan("چرا بعد از پرداخت خطای 500 می‌گیریم؟", run_tests=True, test_command=command)
    assert failing.mode is ExecutionMode.DEBUG and "fa:why" in failing.intent.signals
    assert "Reproduce the symptom" in [s.title for s in failing.blueprint.steps]
    assert "Confirm the root cause" in [s.title for s in failing.blueprint.steps]
    assert len(failing.evidence) == 1 and failing.evidence[0].status is TestStatus.FAILED
    assert failing.evidence[0].details["counts"]["failed"] == 1
    assert failing.gate.status == "FAIL"
    assert any(f.category == "verification" and f.blocks_completion for f in failing.findings)

    passing = nf.plan("رفع خطای تست سفارش", run_tests=True, test_command=[sys.executable, "-m", "pytest", "-q", "tests/test_ok_smoke.py"])
    assert passing.mode is ExecutionMode.DEBUG
    assert passing.evidence[0].status is TestStatus.PASSED
    assert passing.gate.status == "PASS"
    assert "tests executed and passed" in [c.name for c in passing.gate.checks if c.status is TestStatus.PASSED]
    assert "exit=0" in passing.evidence[0].actual


def test_mode_switching_preserves_context_and_permissions_block_when_disabled(copy_sample_django: Path) -> None:
    nf = NeuroForge(copy_sample_django)
    full = nf.plan("یه قابلیت جدید به API اضافه کن")
    report = nf.plan("حالا فقط گزارش بده")
    assert full.mode is ExecutionMode.FULL_ENGINEERING and report.mode is ExecutionMode.REPORT
    assert nf.memory.stats()["sessions"] == 2 and nf.memory.load_state()["last_mode"] == "report"
    runs = sorted((nf.config.memory_dir / "sessions").glob("*.json"))
    assert len(runs) == 2
    assert report.run_id != full.run_id

    config_path = nf.config.state_dir / "config.json"
    config_path.parent.mkdir(exist_ok=True)
    config_path.write_text(json.dumps({"allow_local_writes": False, "protected_paths": [".env", "secrets/*"]}), encoding="utf-8")
    nf2 = NeuroForge(copy_sample_django)
    with pytest.raises(PermissionDenied):
        nf2.plan("fix the test", run_tests=True, test_command=[sys.executable, "-m", "pytest", "-q"])
    assert "secrets/*" in nf2.plan("only report").blueprint.must_not_touch


def test_orchestrator_analysis_helpers_and_verify_persistence(tmp_path: Path, copy_sample_django: Path) -> None:
    nf = NeuroForge(copy_sample_django)
    analysis = nf.analyze()
    assert analysis["overview"]["model_count"] == 3 and analysis["architecture"]["architecture_style"]
    assert "flowchart LR" in analysis["mermaid"]
    impact = nf.impact(["payments/services.py"])
    assert set(impact["report"]["direct_dependents"]) == {"orders/services.py", "orders/tests/test_orders.py", "payments/views.py"}
    product = nf.product("Build an online store with payments")
    assert {d["domain"] for d in product["blueprint"]["domains"]} >= {"ecommerce", "payments_fintech"}
    rec = nf.tech_recommend("backend", "fintech")
    assert rec["recommendation"]["ranked"][0]["name"] == "Django" and "Technology Decision Record" in rec["tdr"]
    radar = nf.tech_radar("fintech", ["Django", "PostgreSQL"])
    assert "adopt" in radar["markdown"]
    offline = nf.research(online=False)
    assert offline.status == "skipped" and offline.offline is True
    cap = nf.capacity(CapacityInputs(daily_active_users=100, measured_rps=5))
    assert cap["estimate"]["confidence"] == "measured"

    (copy_sample_django / "smoke").mkdir()
    (copy_sample_django / "smoke" / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (copy_sample_django / "smoke" / "test_fail.py").write_text("def test_nope():\n    assert False\n", encoding="utf-8")
    ok = nf.verify(test_command=[sys.executable, "-m", "pytest", "-q", "smoke/test_ok.py"], static_scan=True, run_label="unit-ok")
    assert ok["status"] == "PASS" and ok["gate"]["status"] == "PASS"
    kinds = {e["kind"] for e in ok["evidence"]}
    assert {"command", "static"} <= kinds
    saved = json.loads(Path(ok["evidence_file"]).read_text(encoding="utf-8"))
    assert saved["gate"]["status"] == "PASS" and len(saved["evidence"]) == 2
    assert Path(ok["evidence_file"]).name.startswith("unit-ok-")

    bad = nf.verify(test_command=[sys.executable, "-m", "pytest", "-q", "smoke/test_fail.py"], static_scan=True, run_label="unit-fail")
    assert bad["status"] == "FAIL" and any(f["category"] == "verification" for f in bad["findings"])
    incomplete = nf.verify(static_scan=True, require_tests=True, run_label="units-incomplete")
    assert incomplete["status"] == "INCOMPLETE"


# --------------------------------------------------------------------------- real CLI
def test_cli_core_commands_emit_valid_json(copy_sample_django: Path, tmp_path: Path) -> None:
    home = tmp_path / "nf-home"
    project = str(copy_sample_django)

    from neuroforge import __version__

    version = _cli("version", cwd=tmp_path)
    assert version.returncode == 0 and version.stdout.strip() == __version__

    init = _cli("init", "--project", project, "--json", cwd=tmp_path, home=home)
    assert init.returncode == 0 and json.loads(init.stdout)["ok"] is True

    analyze = _cli("analyze", "--project", project, "--json", cwd=tmp_path, home=home)
    assert analyze.returncode == 0
    analysis = json.loads(analyze.stdout)
    assert analysis["overview"]["route_count"] == 5 and {"Django", "PostgreSQL"} <= set(analysis["architecture"]["stack"])
    assert "flowchart LR" in analysis["mermaid"]

    impact = _cli("impact", "payments/services.py", "--project", project, "--json", cwd=tmp_path, home=home)
    assert impact.returncode == 0
    assert set(json.loads(impact.stdout)["direct_dependents"]) == {"orders/services.py", "orders/tests/test_orders.py", "payments/views.py"}

    product = _cli("product", "Build an online store admin panel with payments", "--project", project, "--json", cwd=tmp_path, home=home)
    assert product.returncode == 0
    product_data = json.loads(product.stdout)
    assert product_data["blueprint"]["domains"][0]["domain"] == "ecommerce" and product_data["coverage"]["total_assessed"] > 5

    plan = _cli("plan", "برای فروشگاه اینترنتی یک پنل مدیریت سفارش بساز", "--project", project, "--json", cwd=tmp_path, home=home)
    assert plan.returncode == 0, plan.stderr
    plan_data = json.loads(plan.stdout)
    assert plan_data["mode"] == "full_engineering" and plan_data["gate"]["status"] == "INCOMPLETE"
    assert plan_data["sections"]["product"]["domains"][0]["domain"] == "ecommerce"

    report = _cli("report", "پروژه رو بررسی کن و گزارش بده", "--project", project, "--json", cwd=tmp_path, home=home)
    assert report.returncode == 0
    report_data = json.loads(report.stdout)
    assert report_data["mode"] == "report" and report_data["gate"] is None and report_data["evidence"] == []

    status = _cli("status", "--project", project, "--json", cwd=tmp_path, home=home)
    assert status.returncode == 0
    status_data = json.loads(status.stdout)
    assert status_data["architecture"]["stack"] and status_data["memory"]["sessions"] == 2


def test_cli_memory_tech_capacity_and_research_json(copy_sample_django: Path, tmp_path: Path) -> None:
    home = tmp_path / "nf-home"
    project = str(copy_sample_django)
    decision = _cli(
        "memory", "record-decision", "--title", "PostgreSQL for orders", "--decision", "Use PostgreSQL with row locks",
        "--context", "Concurrent stock updates need transactions", "--topic", "database", "--file", "orders/models.py",
        "--project", project, "--json", cwd=tmp_path, home=home,
    )
    assert decision.returncode == 0, decision.stderr
    assert json.loads(decision.stdout)["id"] == "adr-0001"
    search = _cli("memory", "search", "PostgreSQL", "--project", project, "--json", cwd=tmp_path, home=home)
    assert search.returncode == 0 and json.loads(search.stdout)[0]["id"] == "adr-0001"
    decisions = _cli("memory", "decisions", "--project", project, "--json", cwd=tmp_path, home=home)
    assert decisions.returncode == 0 and len(json.loads(decisions.stdout)) == 1
    failure = _cli(
        "memory", "record-failure", "--task", "fix stock", "--category", "wrong_hypothesis", "--hypothesis", "cache is stale",
        "--attempt", "clear cache", "--outcome", "test failed", "--lesson", "inspect SQL", "--project", project, "--json",
        cwd=tmp_path, home=home,
    )
    assert failure.returncode == 0 and json.loads(failure.stdout)["id"] == "fail-0001"

    tech = _cli("tech", "recommend", "--layer", "database", "--product", "fintech", "--json", cwd=tmp_path, home=home)
    assert tech.returncode == 0
    tech_data = json.loads(tech.stdout)
    assert tech_data["recommendation"]["ranked"][0]["name"] == "PostgreSQL" and "Technology Decision Record" in tech_data["tdr"]
    radar = _cli("tech", "radar", "--product", "fintech", "--current", "Django,PostgreSQL", "--json", cwd=tmp_path, home=home)
    assert radar.returncode == 0 and any(e["ring"] == "adopt" for e in json.loads(radar.stdout)["entries"])

    cap = _cli("capacity", "--dau", "5000", "--workers", "4", "--avg-response", "0.25", "--json", cwd=tmp_path, home=home)
    assert cap.returncode == 0
    cap_data = json.loads(cap.stdout)
    assert cap_data["confidence"] == "calculations_only" and cap_data["estimates"]["sustainable_rps"]["value"] == 11.2
    measured = _cli("capacity", "--dau", "5000", "--measured-rps", "20", "--measured-p95", "150", "--json", cwd=tmp_path, home=home)
    assert measured.returncode == 0 and json.loads(measured.stdout)["confidence"] == "measured"

    review = _cli("deploy-review", "--project", project, "--json", cwd=tmp_path, home=home)
    assert review.returncode == 0
    review_data = json.loads(review.stdout)
    roadmap = review_data["roadmap"]
    assert [stage["stage"] for stage in roadmap["stages"]] == [1, 2, 3, 4, 5, 6]
    assert "measured or explicit requirement" in roadmap["principle"]

    offline = _cli("research", "run", "--project", project, "--json", cwd=tmp_path, home=home)
    assert offline.returncode == 0
    offline_data = json.loads(offline.stdout)
    assert offline_data["status"] == "skipped" and offline_data["offline"] is True and offline_data["fetched"] == 0
    stats = _cli("research", "stats", "--project", project, "--json", cwd=tmp_path, home=home)
    assert stats.returncode == 0 and json.loads(stats.stdout)["items"] == 0


def test_cli_errors_exit_codes_and_review(copy_sample_django: Path, tmp_path: Path) -> None:
    home = tmp_path / "nf-home"
    project = str(copy_sample_django)
    bad_mode = _cli("plan", "do something", "--mode", "normal", "--project", project, "--json", cwd=tmp_path, home=home)
    assert bad_mode.returncode == 2
    error = json.loads(bad_mode.stdout)
    assert error["ok"] is False and error["error_type"] == "ValueError"

    missing_project = _cli("analyze", "--project", str(tmp_path / "does-not-exist"), "--json", cwd=tmp_path, home=home)
    assert missing_project.returncode == 2 and json.loads(missing_project.stdout)["ok"] is False

    passing = copy_sample_django / "smoke_ok.py"
    passing.write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    verify_ok = _cli("verify", "--project", project, "--test-cmd", f'"{sys.executable}" -m pytest -q smoke_ok.py', "--label", "cli-pass", "--json", cwd=tmp_path, home=home)
    assert verify_ok.returncode == 0, verify_ok.stdout + verify_ok.stderr
    verify_data = json.loads(verify_ok.stdout)
    assert verify_data["status"] == "PASS" and verify_data["gate"]["status"] == "PASS"
    assert {e["kind"] for e in verify_data["evidence"]} == {"command", "static"}
    assert Path(verify_data["evidence_file"]).exists()

    failing = copy_sample_django / "smoke_bad.py"
    failing.write_text("def test_bad():\n    assert False\n", encoding="utf-8")
    verify_fail = _cli("verify", "--project", project, "--test-cmd", f'"{sys.executable}" -m pytest -q smoke_bad.py', "--json", cwd=tmp_path, home=home)
    assert verify_fail.returncode == 1
    assert json.loads(verify_fail.stdout)["status"] == "FAIL"

    incomplete = _cli("verify", "--project", project, "--require-tests", "--json", cwd=tmp_path, home=home)
    assert incomplete.returncode == 1 and json.loads(incomplete.stdout)["status"] == "INCOMPLETE"

    # review on a project with no git changes: nothing to review, approved
    review = _cli("review", "--project", project, "--json", cwd=tmp_path, home=home)
    assert review.returncode == 0, review.stdout
    assert json.loads(review.stdout)["verdict"] == "approved"


def test_cli_verify_end_to_end_with_real_tests_real_browser_and_real_server(tmp_path: Path) -> None:
    demo_store = Path(__file__).resolve().parents[1] / "examples" / "demo_store"
    server, _thread, base_url = serve_in_thread(tmp_path / "cli-live.sqlite")
    home = tmp_path / "nf-home"
    screenshots = tmp_path / "shots"
    try:
        result = _cli(
            "verify", "--project", str(demo_store),
            "--test-cmd", f'"{sys.executable}" -m pytest -v tests',
            "--url", base_url, "--screenshots", str(screenshots), "--label", "e2e-cli", "--json",
            cwd=tmp_path, home=home, timeout=240,
        )
    finally:
        server.shutdown()
        server.server_close()
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-1500:]
    data = json.loads(result.stdout)
    assert data["status"] == "PASS" and data["gate"]["status"] == "PASS"
    kinds = {e["kind"] for e in data["evidence"]}
    assert kinds == {"command", "browser", "static"}
    command = next(e for e in data["evidence"] if e["kind"] == "command")
    assert command["status"] == "passed" and command["details"]["counts"]["passed"] >= 23
    browser = next(e for e in data["evidence"] if e["kind"] == "browser")
    assert browser["status"] == "passed" and len(browser["artifacts"]) == 5
    assert all(Path(path).exists() for path in browser["artifacts"])
    assert all(Path(path).suffix == ".png" for path in screenshots.glob("*.png"))
    static = next(e for e in data["evidence"] if e["kind"] == "static")
    assert static["status"] == "passed" and "0 high/critical" in static["actual"]
