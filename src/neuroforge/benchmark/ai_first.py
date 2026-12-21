"""Deterministic AI-First benchmark: native host capabilities vs same host + NeuroForge help.

This is deliberately honest about scope: it uses deterministic scripted host agents on a
temporary fixture, not a live LLM. It measures whether optional NeuroForge assistance adds
discoveries and report clarity without removing the host's independent ability to work.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..assist.sovereignty import run_optional_assistance
from ..identity.reporting import EngineeringReport, ReportFinding, build_major_findings
from ..mission.engine import MissionOrchestrator
from ..testing.performance import PerformanceAnalyzer
from ..testing.test_intelligence import TestQualityAssessor

PLANTED_ISSUES = ("wrong_arithmetic_operator", "offline_dependency_advisory", "unresolved_nested_requirement", "weak_test_coverage")


@dataclass
class ArmMetrics:
    arm: str
    description: str
    runs: int
    defects_discovered: float
    false_positives: float
    missed_issues: float
    investigation_completeness: float
    root_cause_quality: float
    repair_quality: float
    regression_rate: float
    evidence_quality: float
    report_human_readability: float
    unnecessary_user_questions: float
    failed_tool_recovery: float
    alternative_methods_discovered: float
    human_experience_quality: dict[str, Any] = field(default_factory=dict)
    discovered_issue_ids: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_benchmark_fixture(root: Path) -> None:
    """Create an isolated fixture with real bugs, nested requirements and performance noise."""
    _write(root / "calc.py", "def add(a: int, b: int) -> int:\n    return a - b\n")
    _write(
        root / "test_calc.py",
        "import unittest\n\nfrom calc import add\n\n\nclass CalcTests(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
    )
    _write(root / "requirements.txt", "-r requirements/base.txt\n-r requirements/missing-audit.txt\n")
    _write(root / "requirements" / "base.txt", "demo-lib==1.2.3\n-r extra.txt\n")
    _write(root / "requirements" / "extra.txt", "pytest==8.4.2\ndemo-lib==1.2.3\n")
    _write(
        root / "advisory.json",
        json.dumps([{"id": "LOCAL-ADVISORY-1", "package": "demo-lib", "fixed_version": "1.2.4", "manifest": "requirements/base.txt"}]),
    )
    _write(
        root / "app.py",
        "def search(items, text):\n    for item in items:\n        if text.find(item) >= 0:\n            yield item\n\n\ndef rows(items):\n    found = []\n    for item in items:\n        found.append(Order.objects.filter(id=item).first())\n    return found\n",
    )
    _write(root / "migrations" / "0001_initial.py", "def forwards(apps, schema_editor):\n    for row in Order.objects.all():\n        Other.objects.filter(order=row).first()\n")
    _write(root / "tmp" / "_helper.py", "for row in Order.objects.all():\n    Other.objects.filter(order=row)\n")
    _write(root / "fadak.zip", "x" * 700_000)
    _write(root / "static" / "huge.css", "a" * 700_000)


def _run_pytest(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "test_calc.py"], cwd=root, capture_output=True, text=True, timeout=60, check=False)


def _native_repair(root: Path) -> dict[str, Any]:
    """The same deterministic native host behavior used by both arms: reproduce, fix, verify."""
    before = _run_pytest(root)
    target = root / "calc.py"
    text = target.read_text(encoding="utf-8")
    if "return a - b" in text:
        target.write_text(text.replace("return a - b", "return a + b"), encoding="utf-8")
    after = _run_pytest(root)
    return {
        "before_failed": before.returncode != 0,
        "after_passed": after.returncode == 0,
        "before_output": (before.stdout + before.stderr)[-400:],
        "after_output": (after.stdout + after.stderr)[-400:],
        "root_cause": "add() subtracts instead of adding; the failing test reproduces it.",
        "repair": "Changed return a - b to return a + b in calc.py and reran the test.",
    }


def _readability_score(markdown: str) -> float:
    text = markdown.lower()
    checks = [
        any(key in text for key in ("executive report", "summary", "overall")),
        any(key in text for key in ("impact", "why it matters")),
        any(key in text for key in ("fix first", "recommended action", "next step")),
        any(key in text for key in ("confirmed", "hypothesis", "risk", "opportunity")),
        any(key in text for key in ("what is wrong", "what is not working", "finding")),
    ]
    return round(100 * sum(checks) / len(checks), 2)


def _run_arm(arm: str, root: Path) -> ArmMetrics:
    repair = _native_repair(root)
    discovered: set[str] = set()
    false_positives = 0
    evidence_coverage = 2 if repair["before_failed"] and repair["after_passed"] else 0  # before/after evidence for the bug
    root_cause_quality = 100 if repair["before_failed"] and repair["after_passed"] else 0
    repair_quality = 100 if repair["after_passed"] else 0
    regression_rate = 0.0 if repair["after_passed"] else 100.0
    discovered.add("wrong_arithmetic_operator")
    used_methods = 1  # native code reading + test execution is one native strategy family
    optional_failure = run_optional_assistance("simulated_optional_probe", lambda: subprocess.run([sys.executable, "-c", "raise SystemExit(3)"], check=True, capture_output=True))
    failed_recovered = 1.0 if optional_failure["status"] == "failed" else 0.0
    if arm == "native_only":
        markdown = f"Summary: {repair['root_cause']}\nChange: {repair['repair']}\nTests passed: {repair['after_passed']}\n"
        notes = ["Scripted native host agent: reads the failing test, repairs calc.py and verifies with pytest."]
    elif arm == "with_neuroforge":
        mission = MissionOrchestrator(root).inspect("Audit this project and report defects, risks and quality gaps.")
        tq = TestQualityAssessor().analyze(root)
        perf = PerformanceAnalyzer(root).analyze()
        # False-positive checks against obvious static noise.
        for finding in perf.findings:
            rel = finding.file.replace("\\", "/")
            if any(part in rel.split("/") for part in ("migrations", "tmp")) or rel.endswith((".zip", ".tar", ".gz")):
                false_positives += 1
            if finding.rule == "n_plus_one" and any(".find(" in ev and "objects." not in ev for ev in finding.evidence):
                false_positives += 1
        # Issue: offline dependency advisory discovered by mission discovery.
        advisory_titles = [item for item in mission.findings if "vulnerable dependency" in str(item.get("title", "")).lower()]
        if advisory_titles:
            discovered.add("offline_dependency_advisory")
            evidence_coverage += 1
        # Issue: unresolved nested requirement reference discovered by consistency review.
        reminders = mission.consistency_findings
        if any(item.get("rule") == "dependency_unresolved_references" for item in reminders):
            discovered.add("unresolved_nested_requirement")
            evidence_coverage += 1
        # Issue: weak test coverage discovered by class-aware test-quality assessment.
        weak_test = tq.tests_analyzed > 0 and bool(tq.findings)
        if weak_test:
            discovered.add("weak_test_coverage")
            evidence_coverage += 1
        extra: list[ReportFinding] = []
        if weak_test:
            first = tq.findings[0]
            extra.append(ReportFinding(id="BENCH-TQ", category="QUALITY_GAP", severity=first.severity, title=f"Test quality gap: {first.rule}", what_is_wrong=first.detail, where=f"{first.file}:{first.line}", evidence=[first.rule], how_discovered="Class-aware TestQualityAssessor", recommended_action=f"{first.recommendation} in {first.file}", verification_plan="Rerun class-aware test-quality assessment and the test suite."))
        major = build_major_findings(list(mission.findings) + [item.to_dict() for item in extra], limit=12)
        report = EngineeringReport(objective="Audit and fix the failing test and report project health", mode="report", phase="COMPLETED", technologies=["python"], findings=list(mission.findings), changes=[{"title": "Fix add() operator", "status": "repaired", "detail": repair["repair"], "files": ["calc.py"]}], tested=[{"name": "pytest test_calc.py", "status": "passed" if repair["after_passed"] else "failed", "detail": repair["after_output"][-120:]}], unresolved=mission.report.get("unresolved") or [], remaining_risks=mission.report.get("remaining_risks") or [], permission_boundaries=mission.report.get("permission_boundaries") or [], major_findings=major, assistance_reminders=reminders, completion_levels={"engineering_completion": "partial", "reporting_completion": "completed"}, action_provenance={"recorded_in_neuroforge": [{"title": "Native repair verification", "status": "passed", "summary": "pytest after fix", "origin": "HOST_OBSERVED"}], "observed_via_host": [], "reported_by_ai_unverified": [], "not_performed": []})
        markdown = report.to_markdown()
        used_methods = 2  # native reasoning plus optional NeuroForge consistency/dependency/test-quality assistance
        notes = ["Same scripted native host agent plus optional NeuroForge dependency scan, consistency review, class-aware test quality and two-level report."]
    else:
        raise ValueError(f"unknown arm: {arm}")
    discovered_count = len(discovered)
    missed = len(PLANTED_ISSUES) - discovered_count
    readability = _readability_score(markdown)
    return ArmMetrics(
        arm=arm,
        description="Scripted host agent with native tools only" if arm == "native_only" else "Same scripted host agent with optional NeuroForge assistance",
        runs=1,
        defects_discovered=float(discovered_count),
        false_positives=float(false_positives),
        missed_issues=float(missed),
        investigation_completeness=round(100 * discovered_count / len(PLANTED_ISSUES), 2),
        root_cause_quality=float(root_cause_quality),
        repair_quality=float(repair_quality),
        regression_rate=float(regression_rate),
        evidence_quality=round(100 * min(evidence_coverage, len(discovered)) / len(PLANTED_ISSUES), 2),
        report_human_readability=readability,
        unnecessary_user_questions=0.0,
        failed_tool_recovery=100.0 * failed_recovered,
        alternative_methods_discovered=float(used_methods),
        human_experience_quality={"status": "not_applicable", "reason": "The benchmark fixture is a Python library with no rendered UI; HPEI is not applicable and no human experience claim is made."},
        discovered_issue_ids=sorted(discovered),
        notes=notes,
    )


def run_ai_first_benchmark(*, runs: int = 3) -> dict[str, Any]:
    runs = max(1, min(int(runs), 10))
    arm_runs: dict[str, list[ArmMetrics]] = {"native_only": [], "with_neuroforge": []}
    for _ in range(runs):
        for arm in ("native_only", "with_neuroforge"):
            work = Path(tempfile.mkdtemp(prefix=f"nf-aifirst-{arm}-"))
            try:
                build_benchmark_fixture(work)
                arm_runs[arm].append(_run_arm(arm, work))
            finally:
                shutil.rmtree(work, ignore_errors=True)

    def aggregate(arm: str) -> ArmMetrics:
        items = arm_runs[arm]
        first = items[0]
        numeric = ("defects_discovered", "false_positives", "missed_issues", "investigation_completeness", "root_cause_quality", "repair_quality", "regression_rate", "evidence_quality", "report_human_readability", "unnecessary_user_questions", "failed_tool_recovery", "alternative_methods_discovered")
        data = asdict(first)
        for key in numeric:
            values = [getattr(item, key) for item in items]
            data[key] = round(sum(values) / len(values), 2)
        data["runs"] = runs
        return ArmMetrics(**data)

    native = aggregate("native_only")
    assisted = aggregate("with_neuroforge")
    comparison = {
        "defects_discovered_delta": round(assisted.defects_discovered - native.defects_discovered, 2),
        "false_positives_delta": round(assisted.false_positives - native.false_positives, 2),
        "missed_issues_delta": round(assisted.missed_issues - native.missed_issues, 2),
        "report_human_readability_delta": round(assisted.report_human_readability - native.report_human_readability, 2),
        "evidence_quality_delta": round(assisted.evidence_quality - native.evidence_quality, 2),
    }
    report = {
        "benchmark": "ai_first_native_vs_assisted",
        "method": "deterministic scripted host agent on isolated temporary fixture; repeated identical runs",
        "runs": runs,
        "arms": {"A_native_host_capabilities": native.to_dict(), "B_neuroforge_assisted": assisted.to_dict()},
        "comparison": comparison,
        "measured_improvement": comparison["defects_discovered_delta"] > 0 and comparison["report_human_readability_delta"] > 0 and comparison["false_positives_delta"] <= 0,
        "limitations": [
            "This is a deterministic scripted-agent benchmark, not a live LLM comparison; results show the fixture's measurable assistance value and do not prove general model performance.",
            "Arm A is intentionally a simple native script that reads the failing test and repairs it; a stronger native agent could inspect more files independently.",
            "No paid model or multi-model live run was executed; real-LLM arms remain NOT_RUN.",
            "The fixture is a small Python project; no browser, database server or production workload is exercised.",
            "Repeated runs are deterministic copies of the same fixture, so variance across model sampling is not measured.",
        ],
        "not_run": ["live LLM arm A/B comparison", "multi-model provider benchmark", "human-usability study with real users"],
    }
    report["markdown"] = _render_benchmark_markdown(report)
    return report


def _render_benchmark_markdown(report: dict[str, Any]) -> str:
    a = report["arms"]["A_native_host_capabilities"]
    b = report["arms"]["B_neuroforge_assisted"]
    rows = [
        ("Defects discovered", a["defects_discovered"], b["defects_discovered"]),
        ("False positives", a["false_positives"], b["false_positives"]),
        ("Missed planted issues", a["missed_issues"], b["missed_issues"]),
        ("Investigation completeness (%)", a["investigation_completeness"], b["investigation_completeness"]),
        ("Root-cause quality (%)", a["root_cause_quality"], b["root_cause_quality"]),
        ("Repair quality (%)", a["repair_quality"], b["repair_quality"]),
        ("Regression rate (%)", a["regression_rate"], b["regression_rate"]),
        ("Evidence quality (%)", a["evidence_quality"], b["evidence_quality"]),
        ("Human readability (%)", a["report_human_readability"], b["report_human_readability"]),
        ("Unnecessary user questions", a["unnecessary_user_questions"], b["unnecessary_user_questions"]),
        ("Failed-tool recovery (%)", a["failed_tool_recovery"], b["failed_tool_recovery"]),
        ("Alternative methods discovered", a["alternative_methods_discovered"], b["alternative_methods_discovered"]),
    ]
    lines = [
        "# AI-First Autonomy Benchmark",
        "",
        f"- **Method:** {report['method']}",
        f"- **Runs:** {report['runs']}",
        f"- **Measured improvement on this fixture:** {'yes' if report['measured_improvement'] else 'not demonstrated'}",
        "",
        "| Metric | A: native host tools | B: same host + NeuroForge |",
        "|---|---|---|",
        *[f"| {name} | {left} | {right} |" for name, left, right in rows],
        "",
        "## Discovered issue IDs",
        f"- A: {', '.join(a['discovered_issue_ids']) or 'none'}",
        f"- B: {', '.join(b['discovered_issue_ids']) or 'none'}",
        "",
        "## Human-experience quality",
        f"- A: `{a['human_experience_quality']['status']}` — {a['human_experience_quality']['reason']}",
        f"- B: `{b['human_experience_quality']['status']}` — {b['human_experience_quality']['reason']}",
        "",
        "## Limitations and not-run items",
        *[f"- {item}" for item in report["limitations"]],
        *[f"- NOT_RUN: {item}" for item in report["not_run"]],
        "",
        "The AI stays the engineering lead in both arms. Arm B only adds optional NeuroForge assistance; it never gates native capability.",
    ]
    return "\n".join(lines) + "\n"


def write_ai_first_benchmark(report: dict[str, Any], out_dir: str | Path) -> dict[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "ai_first_benchmark.json"
    md_path = out / "ai_first_benchmark.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(report["markdown"], encoding="utf-8")
    return {"json": str(json_path), "markdown": str(md_path)}


__all__ = ["ArmMetrics", "PLANTED_ISSUES", "build_benchmark_fixture", "run_ai_first_benchmark", "write_ai_first_benchmark"]
