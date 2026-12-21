"""Transparent per-dimension project health assessment with traceable evidence (no aggregate score)."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import utc_now
from ..testing.security import SecurityScanner
from ..testing.test_intelligence import TestQualityAssessor
from ..universal.discovery import discover_inventory

_DIMENSIONS = (
    "functional_correctness", "test_quality", "architecture", "maintainability", "security", "performance", "accessibility", "ux",
    "dependency_health", "build_reliability", "deployment_readiness", "observability", "backup_recovery", "documentation",
)


@dataclass
class HealthDimension:
    dimension: str
    status: str  # measured | partial | not_run | blocked
    score: int | None
    confidence: str
    evidence: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    remediation: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)


@dataclass
class ProjectHealthReport:
    root: str
    generated_at: str = field(default_factory=utc_now)
    dimensions: list[HealthDimension] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"root": self.root, "generated_at": self.generated_at, "dimensions": [d.to_dict() for d in self.dimensions], "notes": self.notes, "scoring_policy": "Each dimension is independent and traceable; there is no single aggregate score."}

    def to_markdown(self) -> str:
        lines = [
            "# Project Health Assessment", "",
            "> This is not a single aggregate score. Each dimension is evaluated independently with evidence and confidence; NOT_RUN means no evidence, not failure.", "",
            "| Dimension | Status | Score (0-100) | Confidence | Evidence / gaps |", "|---|---|---|---|---|",
        ]
        for d in self.dimensions:
            detail = "; ".join(d.evidence[:2]) or "; ".join(d.gaps[:2]) or "no evidence"
            lines.append(f"| {d.dimension} | `{d.status}` | {d.score if d.score is not None else '—'} | {d.confidence} | {detail.replace('|', '/')[:200]} |")
        return "\n".join(lines) + "\n"


class ProjectHealthAssessor:
    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).expanduser().resolve()

    def assess(self, *, evidence: dict[str, Any] | None = None) -> ProjectHealthReport:
        supplied = dict(evidence or {})
        report = ProjectHealthReport(root=str(self.root))
        files: list[str] = []
        for current, dirs, names in os.walk(self.root):
            dirs[:] = [d for d in dirs if d not in {".git", ".neuroforge", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target"}]
            for name in names:
                files.append((Path(current) / name).relative_to(self.root).as_posix())
        code_files = [f for f in files if Path(f).suffix.lower() in {".py", ".js", ".ts", ".tsx", ".jsx", ".dart", ".php", ".rb", ".go", ".rs", ".java", ".kt", ".cs", ".c", ".cpp", ".swift", ".gd"}]
        test_files = [f for f in code_files if Path(f).name.lower().startswith("test_") or Path(f).name.lower().endswith("_test.py") or "/tests/" in f.lower()]
        docs = [f for f in files if Path(f).name.lower() in {"readme.md", "docs", "contributing.md"} or f.lower().startswith("docs/")]
        ci = [f for f in files if f.startswith(".github/workflows/")]
        docker = [f for f in files if Path(f).name in {"Dockerfile", "docker-compose.yml", "docker-compose.yaml"}]
        backup_refs: list[str] = []
        observability_refs: list[str] = []
        deploy_refs: list[str] = []
        for rel in code_files + [f for f in files if f.endswith((".md", ".yml", ".yaml", ".toml", ".json")) and not f.startswith(".neuroforge/")][:200]:
            try:
                text = (self.root / rel).read_text(encoding="utf-8", errors="replace")[:80_000].lower()
            except OSError:
                continue
            if any(k in text for k in ("backup", "pg_dump", "restore")):
                backup_refs.append(rel)
            if any(k in text for k in ("logging", "structlog", "opentelemetry", "prometheus", "healthz", "/health")):
                observability_refs.append(rel)
            if any(k in text for k in ("gunicorn", "uvicorn", "systemd", "nginx", "caddy", "deploy")):
                deploy_refs.append(rel)

        def add(dim: str, status: str, score: int | None, confidence: str, ev: list[str], gaps: list[str] | None = None, remediation: str = "") -> None:
            report.dimensions.append(HealthDimension(dim, status, score, confidence, ev[:8], list(gaps or [])[:8], remediation))

        # 1 functional correctness: only real supplied test/gate evidence can produce a score.
        gate = supplied.get("gate_report") or {}
        checks = gate.get("checks") or []
        passed = [c for c in checks if c.get("status") == "passed"]
        failed = [c for c in checks if c.get("status") in {"failed", "blocked", "needs_external_verification"}]
        if checks:
            score = int(100 * len(passed) / max(1, len(checks))) if not failed else int(85 * len(passed) / max(1, len(checks)))
            add("functional_correctness", "measured" if not failed else "partial", score, "high" if not failed else "medium", [f"{len(passed)}/{len(checks)} gate check(s) passed", f"verdict={gate.get('verdict')}"], [f"{len(failed)} unresolved/blocked check(s)"] if failed else [], "Run required failing/blocked checks and attach fresh evidence.")
        elif supplied.get("tests_passed") is not None:
            add("functional_correctness", "measured" if supplied.get("tests_passed") else "partial", 90 if supplied.get("tests_passed") else 20, "medium", [f"supplied tests_passed={supplied.get('tests_passed')}"], [] if supplied.get("tests_passed") else ["executed tests failed"])
        else:
            add("functional_correctness", "not_run", None, "unknown", [], ["No executed quality-gate or test evidence supplied to the health assessor."], "Run `neuroforge verify --auto-discover` and pass evidence.")
        # 2 test quality: static assessment real; score is heuristic and only when tests exist.
        if test_files:
            tq = TestQualityAssessor().analyze(self.root)
            high = sum(1 for f in tq.findings if f.severity == "high")
            if tq.tests_analyzed == 0:
                add(
                    "test_quality",
                    "partial",
                    None,
                    "low",
                    [f"{len(test_files)} test file(s), 0 test(s) analyzed", f"result_state={tq.result_state}"],
                    ["Test files exist but zero test methods were analyzed; test quality is unknown and must not be scored as perfect."],
                    "Check test discovery (including methods inside test classes) and rerun the assessment before assigning a quality score.",
                )
            else:
                add(
                    "test_quality",
                    "partial",
                    max(0, 100 - high * 12 - (len(tq.findings) - high) * 4),
                    "medium",
                    [f"{len(test_files)} test file(s), {tq.tests_analyzed} test(s) analyzed", f"{len(tq.findings)} quality finding(s) ({high} high)"],
                    [f"{high} high-severity weak-test signal(s)"] if high else [],
                    "Strengthen negative/boundary tests and run mutation testing.",
                )
        else:
            add("test_quality", "not_run", None, "unknown", [], ["No automated test files discovered."], "Add behavior-focused tests for critical workflows.")
        # 3 architecture: static inventory evidence.
        try:
            inv = discover_inventory(self.root)
            comps = len(inv.components)
            langs = len([lang for lang in inv.languages if lang.source_files])
            add("architecture", "partial", 65 if comps <= 4 else 55, "medium", [f"{len(code_files)} source file(s), {langs} language(s), {comps} component(s), polyglot={inv.is_polyglot}"], ["Architecture score is structural only; coupling/runtime boundaries need deeper review."], "Review component boundaries and dependency cycles.")
        except Exception as exc:
            add("architecture", "blocked", None, "low", [], [f"inventory failed: {type(exc).__name__}"], "Fix discovery error.")
        # 4 maintainability: file size/code count heuristics.
        large = []
        for rel in code_files[:500]:
            try:
                if (self.root / rel).stat().st_size > 100_000:
                    large.append(rel)
            except OSError:
                pass
        add("maintainability", "partial" if code_files else "not_run", max(20, 85 - len(large) * 5) if code_files else None, "low" if code_files else "unknown", [f"{len(code_files)} code file(s)", f"{len(large)} file(s) >100KB"], [f"large file(s): {', '.join(large[:3])}"] if large else [], "Split only files with measured maintenance pain; run lint/type checks.")
        # 5 security: real static scan.
        try:
            sec_findings = SecurityScanner().scan_files(self.root)
            high = [f for f in sec_findings if f.severity in {"high", "critical"}]
            add("security", "partial", max(0, 100 - len(high) * 25 - (len(sec_findings) - len(high)) * 8), "medium" if not high else "high", [f"static/secret scan: {len(sec_findings)} finding(s), {len(high)} high/critical"], ["Static scan is not a full security audit; dependency/runtime/authorization tests may be missing."], "Run `neuroforge security-audit`, dependency advisory lookup and authorization tests.")
        except Exception as exc:
            add("security", "blocked", None, "low", [], [f"scanner failed: {type(exc).__name__}"], "Fix scanner error.")
        # 6 performance: only measured/supplied evidence; otherwise not_run.
        if supplied.get("performance_measurements"):
            add("performance", "measured", int(supplied.get("performance_score", 70)), "medium", [f"{len(supplied['performance_measurements'])} measurement record(s) supplied"], [], "Repeat measurements on production-like workload.")
        else:
            add("performance", "not_run", None, "unknown", [], ["No runtime measurements supplied; static N+1 hints alone do not justify a health score."], "Run `neuroforge performance-audit` and compare before/after measurements.")
        # 7/8 accessibility & UX: browser/HPEI evidence only.
        ui = supplied.get("ui_audit") or {}
        if ui:
            issues = ui.get("issues") or []
            add("accessibility", "partial", max(0, 100 - sum(18 if i.get("rule") in {"overflow", "form-label", "accessible-name", "low-contrast"} else 6 for i in issues)), "medium", [f"real browser UI audit status={ui.get('status')}, issues={len(issues)}", *[str(i.get('rule')) for i in issues[:4]]], [], "Fix browser/accessibility issues and re-audit mobile/desktop.")
            add("ux", "partial", 70 if ui.get("status") == "passed" else 45, "low", [f"UI audit status={ui.get('status')}", "HPEI human-quality heuristics are separate from technical passing."], ["Human perceptual quality needs explicit HPEI evidence and user testing."], "Run `neuroforge ui-audit` + HPEI review.")
        else:
            add("accessibility", "not_run", None, "unknown", [], ["No real browser/accessibility audit supplied."], "Run `neuroforge ui-audit` on an isolated running app.")
            add("ux", "not_run", None, "unknown", [], ["No UX/HPEI evidence supplied."], "Evaluate hierarchy, trust, clarity and states with HPEI evidence.")
        # 9 dependency health: manifest presence; vulnerability lookup not run.
        manifests = [f for f in files if Path(f).name in {"requirements.txt", "pyproject.toml", "package.json", "pubspec.yaml", "go.mod", "Cargo.toml", "composer.json", "Gemfile", "pom.xml", "build.gradle", "build.gradle.kts"}]
        add("dependency_health", "partial" if manifests else "not_run", 50 if manifests else None, "low" if manifests else "unknown", [f"manifest(s): {', '.join(manifests[:5])}"] if manifests else [], ["Online vulnerability/advisory lookup was not executed by this health snapshot."] if manifests else ["No dependency manifest discovered."], "Run `neuroforge deps --online` with network permission.")
        # 10 build reliability.
        if ci or docker:
            add("build_reliability", "partial", 55, "low", [f"CI workflow(s): {len(ci)}", f"container file(s): {len(docker)}"], ["No build/CI execution evidence supplied to the health assessor."], "Run build and test commands and attach evidence.")
        else:
            add("build_reliability", "not_run", None, "unknown", [], ["No CI workflow or container build config found; build not executed."], "Add reproducible build/test command and CI.")
        # 11 deployment readiness.
        readiness_files = ci + docker + deploy_refs
        add("deployment_readiness", "partial" if readiness_files else "not_run", 55 if readiness_files else None, "low" if readiness_files else "unknown", [f"deployment-related evidence: {len(readiness_files)} file(s)"] if readiness_files else [], ["No production readiness review/deployment evidence supplied."], "Run `neuroforge deploy-review` and `infra-assess`.")
        # 12 observability.
        if observability_refs:
            add("observability", "partial", 60, "low", [f"logging/health references in: {', '.join(observability_refs[:4])}"], ["References do not prove production traces/metrics/alerts work."], "Verify structured logs, health endpoint and alerts in an isolated environment.")
        else:
            add("observability", "not_run", None, "unknown", [], ["No logging, tracing, metrics or health-check evidence discovered."], "Add structured logs, health endpoint and monitoring.")
        # 13 backup/recovery.
        if backup_refs:
            add("backup_recovery", "partial", 55, "low", [f"backup/restore references in: {', '.join(backup_refs[:4])}"], ["Backup restore was not executed by this assessment."], "Test restore on an isolated copy and record evidence.")
        else:
            add("backup_recovery", "not_run", None, "unknown", [], ["No backup/restore procedure evidence discovered."], "Document and test backup/restore.")
        # 14 documentation.
        if docs:
            add("documentation", "partial", 75 if any(d.lower() == "readme.md" for d in docs) else 55, "medium", [f"{len(docs)} documentation file(s): {', '.join(docs[:4])}"], ["Documentation accuracy/coverage was not semantically reviewed."], "Keep setup, architecture, runbook and limitations current.")
        else:
            add("documentation", "not_run", None, "unknown", [], ["No README/docs discovered."], "Add setup, architecture and operations documentation.")
        # Ensure stable dimension order.
        order = {d: i for i, d in enumerate(_DIMENSIONS)}
        report.dimensions.sort(key=lambda d: order.get(d.dimension, 99))
        report.notes.append("Scores are per-dimension heuristics from stated evidence only; NOT_RUN means insufficient evidence, not a failing score. No aggregate score is produced.")
        return report


__all__ = ["HealthDimension", "ProjectHealthAssessor", "ProjectHealthReport"]
