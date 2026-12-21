"""NeuroForge orchestrator: coordinates intelligence engines for a request."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .assist.sovereignty import assistance_overview
from .benchmark.harness import BenchmarkHarness
from .benchmark.tasks import builtin_cases
from .core.config import NeuroForgeConfig, load_config
from .core.context import ContextManager, ContextPack
from .core.events import TraceLogger
from .core.models import Blueprint, Evidence, ExecutionMode, Finding, RunResult, TestStatus, new_id
from .core.modes import classify_intent
from .core.permissions import PermissionManager
from .core.planner import StrategicPlanner
from .deployment.capacity import (
    CapacityInputs,
    CapacityPlanner,
    DeploymentAnalyzer,
    DeploymentReadiness,
    ScalingRoadmap,
)
from .intelligence.architecture import ArchitectureDetector
from .intelligence.codebase import CodebaseIndex, IndexStats
from .intelligence.graph import DependencyGraph
from .intelligence.impact import ImpactAnalyzer
from .intelligence.root_cause import RootCauseAnalyzer
from .knowledge.research import FeedSource, ResearchRadar, ResearchRun, load_feed_sources
from .knowledge.retrieval import KnowledgeEngine, RetrievalHit
from .knowledge.technology import TechnologyRadar, TechnologySelector
from .memory.store import ProjectMemory
from .product.requirements import CompletenessReview, CoverageReview, ProductBlueprint, ProductIntelligence
from .reporting import build_handover
from .testing.browser import DEFAULT_VIEWPORTS, BrowserAuditor
from .testing.quality_gate import QualityGate
from .testing.runner import CommandTestRunner
from .testing.security import SecurityScanner


def _now_compact() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


class NeuroForge:
    def __init__(self, project_root: str | Path | None = None, *, config: NeuroForgeConfig | None = None) -> None:
        self.config = config or load_config(project_root)
        self.config.ensure_state_dirs()
        self.root = self.config.project_root
        self.index = CodebaseIndex(
            self.root,
            state_dir=self.config.state_dir,
            max_files=self.config.max_index_files,
            max_bytes=self.config.max_file_bytes,
            extra_ignore=self.config.extra_ignore,
        )
        self.memory = ProjectMemory(self.config.memory_dir, self.root)
        self.architecture_detector = ArchitectureDetector()
        self.product_engine = ProductIntelligence()
        self.knowledge = KnowledgeEngine()
        self.planner = StrategicPlanner()
        self.review = CompletenessReview()
        self.quality_gate = QualityGate()
        self.test_runner = CommandTestRunner()

    # ------------------------------------------------------------------ AI-first assistance
    def assistance(self, host_capabilities: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return the optional assistance contract, capability catalogue and honest host capability status."""
        return assistance_overview(host_capabilities=host_capabilities)

    # ------------------------------------------------------------------ analysis
    def analyze(self, *, refresh: bool = True) -> dict[str, Any]:
        started = time.perf_counter()
        stats = self.index.build(force=False) if (refresh or not self.index.is_built()) else self.index_stats_cached()
        architecture = self.architecture_detector.detect(self.index)
        overview = self.index.overview()
        graph = DependencyGraph.from_index(self.index)
        self.memory.record_architecture(
            {
                "overview": overview,
                "architecture": architecture.to_dict(),
                "index": stats.to_dict(),
                "external_dependencies": graph.external_dependencies(),
            },
            source="analyze",
        )
        return {
            "stats": stats.to_dict(),
            "overview": overview,
            "architecture": architecture.to_dict(),
            "architecture_markdown": architecture.to_markdown(),
            "mermaid": graph.to_mermaid(),
            "routes": self.index.routes(),
            "models": self.index.models(),
            "test_files": self.index.test_files(),
            "duration_ms": int((time.perf_counter() - started) * 1000),
        }

    def index_stats_cached(self) -> IndexStats:
        languages: dict[str, int] = {}
        for analysis in self.index.load_analyses().values():
            languages[analysis.language] = languages.get(analysis.language, 0) + 1
        return IndexStats(
            total=sum(languages.values()),
            unchanged=sum(languages.values()),
            edges=len(self.index.edges()),
            built_at=self.index.meta("built_at") or "",
            languages=languages,
        )

    def impact(self, changed_files: list[str], changed_symbols: list[str] | tuple[str, ...] = (), *, depth: int = 3) -> dict[str, Any]:
        if not self.index.is_built():
            self.index.build()
        report = ImpactAnalyzer(self.index).analyze(changed_files, list(changed_symbols), depth=depth)
        return {"report": report.to_dict(), "markdown": report.to_markdown()}

    def product(self, request: str) -> dict[str, Any]:
        if not self.index.is_built():
            self.index.build()
        terms = self.index.codebase_terms()
        blueprint = self.product_engine.analyze(request, terms)
        coverage = self.review.review(blueprint, terms)
        return {
            "blueprint": blueprint.to_dict(),
            "markdown": blueprint.to_markdown(),
            "coverage": coverage.to_dict(),
            "coverage_markdown": coverage.to_markdown(),
        }

    def knowledge_search(self, query: str, k: int = 4) -> list[RetrievalHit]:
        return self.knowledge.search(query, k=k)

    def tech_recommend(self, layer: str, product_type: str, current_stack: list[str] | None = None, top_n: int = 4) -> dict[str, Any]:
        rec = TechnologySelector().recommend(layer, product_type, current_stack=current_stack, top_n=top_n)
        return {"recommendation": rec.to_dict(), "markdown": rec.to_markdown(), "tdr": rec.to_tdr()}

    def tech_radar(self, product_type: str = "internal", current_stack: list[str] | None = None) -> dict[str, Any]:
        radar_helper = TechnologyRadar()
        radar = radar_helper.build(product_type=product_type, current_stack=current_stack)
        return {"radar": radar, "markdown": radar_helper.to_markdown(radar)}

    def research(
        self,
        *,
        online: bool = False,
        stack_tags: list[str] | None = None,
        limit_per_source: int = 8,
        timeout: int = 12,
        sources: list[FeedSource] | None = None,
        feeds_file: str | None = None,
        max_age_minutes: float = 60.0,
        force: bool = False,
        filter_for_stack: bool = False,
        retries: int = 2,
        backoff_seconds: float = 0.25,
    ) -> ResearchRun:
        source_list = sources
        if source_list is None:
            path = feeds_file or self.config.research_feeds_file or None
            source_list = load_feed_sources(path)
        radar = ResearchRadar(self.config.research_dir)
        tags = list(stack_tags or [])
        if filter_for_stack:
            if not tags:
                if not self.index.is_built():
                    self.index.build(force=False)
                tags = self.architecture_detector.detect(self.index).stack_tags()
            source_list = radar.sources_for_stack(tags, source_list)
        offline = not online or not self.config.allow_network
        return radar.collect(
            source_list,
            tags,
            offline=offline,
            limit_per_source=limit_per_source,
            timeout=timeout,
            max_age_minutes=max_age_minutes,
            force=force,
            retries=retries,
            backoff_seconds=backoff_seconds,
        )

    def capacity(self, inputs: CapacityInputs) -> dict[str, Any]:
        estimate = CapacityPlanner().estimate(inputs)
        return {"estimate": estimate.to_dict(), "markdown": estimate.to_markdown()}

    def deployment_report(self, *, product_type: str = "internal", effective_config: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.index.is_built():
            self.index.build(force=True)
        profile = self.architecture_detector.detect(self.index)
        readiness = DeploymentReadiness().assess(self.root, profile, index=self.index, effective_config=effective_config)
        hints = DeploymentAnalyzer().analyze(self.root, profile)
        radar = self.tech_radar(product_type, profile.stack_technologies())
        return {
            "architecture": profile.to_dict(),
            "readiness": readiness.to_dict(),
            "readiness_markdown": readiness.to_markdown(),
            "runtime_hints": hints,
            "roadmap": ScalingRoadmap().roadmap(),
            "radar_markdown": radar["markdown"],
        }

    def cost_estimate(self, prices_path: str | Path, *, workload: Any = None, currency: str | None = None) -> dict[str, Any]:
        """Estimate tiered infrastructure cost from a user-supplied, dated price catalog."""
        from .deployment.cost import CostEstimator, PriceCatalog, Workload

        catalog = PriceCatalog.from_file(prices_path)
        report = CostEstimator().estimate(catalog, workload or Workload(), currency=currency)
        return {"report": report.to_dict(), "markdown": report.to_markdown()}

    def deployment_strategy(self, context: Any = None) -> dict[str, Any]:
        """Recommend a proportional deployment topology from explicit constraints/measurements."""
        from .deployment.strategy import StrategyAdvisor, StrategyContext

        if context is None:
            ctx = StrategyContext()
        elif isinstance(context, StrategyContext):
            ctx = context
        elif isinstance(context, dict):
            known = set(StrategyContext.__dataclass_fields__)
            ctx = StrategyContext(**{k: v for k, v in context.items() if k in known})
        else:
            raise ValueError("context must be StrategyContext, a dict or None")
        result = StrategyAdvisor().recommend(ctx)
        return {"strategy": result, "markdown": StrategyAdvisor.to_markdown(result)}

    def runbook(self, *, strategy: str = "auto", context: Any = None, project_name: str | None = None) -> dict[str, Any]:
        """Generate an unexecuted operational runbook grounded in the detected stack and readiness."""
        from .deployment.runbook import RunbookGenerator
        from .deployment.strategy import StrategyContext

        if not self.index.is_built():
            self.index.build()
        profile = self.architecture_detector.detect(self.index)
        readiness = DeploymentReadiness().assess(self.root, profile, index=self.index)
        if context is None:
            ctx = StrategyContext()
        elif isinstance(context, StrategyContext):
            ctx = context
        elif isinstance(context, dict):
            known = set(StrategyContext.__dataclass_fields__)
            ctx = StrategyContext(**{k: v for k, v in context.items() if k in known})
        else:
            raise ValueError("context must be StrategyContext, a dict or None")
        generated = RunbookGenerator().generate(
            strategy_id=strategy,
            profile=profile,
            readiness=readiness,
            context=ctx,
            project_name=project_name or self.root.name,
        )
        return {"runbook": generated.to_dict(), "markdown": generated.to_markdown()}

    def dependency_scan(self, *, online: bool = False, osv_url: str | None = None) -> dict[str, Any]:
        """Inventory project dependencies and optionally query OSV.dev for pinned versions."""
        from .testing.dependencies import OSV_BATCH_URL, DependencyScanner

        report = DependencyScanner(osv_url=osv_url or OSV_BATCH_URL).scan(self.root, online=online)
        lines = [
            f"# Dependency Scan — {report.service_status}",
            "",
            f"- **Root:** `{report.root}`",
            f"- **Dependencies:** {report.total_dependencies} total, {report.pinned_dependencies} pinned, {report.unpinned_dependencies} unpinned",
            f"- **Ecosystems:** {report.ecosystems}",
            f"- **Result state:** `{report.result_state}`",
            f"- **Manifests / referenced files:** {', '.join(report.manifests) or 'none'}",
            f"- **Online lookup:** {'yes' if report.online else 'no'}: {report.message}",
        ]
        if report.reference_edges:
            lines += ["", "## Nested requirement references", *[f"- `{edge}`" for edge in report.reference_edges[:30]]]
        if report.unresolved_references:
            lines += ["", "## Unresolved references", *[f"- `{item}`" for item in report.unresolved_references[:20]]]
        if report.findings:
            lines += ["", "## Findings", "| Severity | Dependency | Advisory | Blocking |", "|---|---|---|---|"]
            for finding in report.findings:
                lines.append(f"| {finding.severity} | {finding.title} | {finding.message[:160]} | {'yes' if finding.blocks_completion else 'no'} |")
        if report.notes:
            lines += ["", "## Notes", *[f"- {note}" for note in report.notes]]
        return {"report": report.to_dict(), "markdown": "\n".join(lines) + "\n", "high_or_critical": sum(1 for f in report.findings if f.severity in {"high", "critical"})}

    def contract_test(self, spec_path: str, base_url: str | None = None, *, auth_headers: dict[str, str] | None = None, operation_id: str | None = None) -> dict[str, Any]:
        """Lint an OpenAPI 3.x spec and optionally run deterministic contract checks against a base URL."""
        from .testing.contract import OpenApiContractTester

        tester = OpenApiContractTester.load(spec_path)
        issue_lines = "\n".join(f"- {issue}" for issue in tester.lint()) or "- none"
        if not base_url:
            return {
                "mode": "lint",
                "spec_source": tester.source,
                "operations": len(tester.operations),
                "lint_issues": tester.lint(),
                "markdown": f"# OpenAPI Contract Lint\n\n- **Spec:** `{tester.source}`  •  **Operations:** {len(tester.operations)}\n\n## Issues\n{issue_lines}\n",
            }
        result = tester.run(base_url, auth_headers=auth_headers, operation_id=operation_id)
        lines = [
            "# OpenAPI Contract Run",
            "",
            f"- **Spec:** `{tester.source}`  •  **Base URL:** {base_url}",
            f"- **Summary:** {result.summary.get('passed', 0)} passed, {result.summary.get('failed', 0)} failed, {result.summary.get('blocked', 0)} blocked of {result.summary.get('total', 0)} checks",
            "",
            "| Check | Result | Actual |",
            "|---|---|---|",
            *[f"| {ev.name} | {ev.status.value} | {ev.actual.replace('|', '/')[:180]} |" for ev in result.evidence],
        ]
        return {"mode": "run", "run": result.to_dict(), "markdown": "\n".join(lines) + "\n"}

    def benchmark(self) -> dict[str, Any]:
        harness = BenchmarkHarness(builtin_cases(), repo_root=Path(__file__).resolve().parents[2], memory=self.memory)
        report = harness.run()
        return {"report": report.to_dict(), "markdown": report.to_markdown()}

    # ------------------------------------------------------------------ planning
    def plan(
        self,
        request: str,
        *,
        mode: str | None = None,
        run_tests: bool = False,
        test_command: str | list[str] | None = None,
        lint_command: str | list[str] | None = None,
        write_memory: bool = True,
    ) -> RunResult:
        started = time.perf_counter()
        started_at = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        from .deo import DeepEngineeringOrchestrator
        from .mission.delivery import DeliveryLifecyclePlanner
        from .mission.workflows import classify_workflow

        deo_plan = DeepEngineeringOrchestrator(self.root, config=self.config).plan(request, mode=mode)
        baseline_intent = classify_intent(request, mode)
        intent = baseline_intent
        if mode is None and baseline_intent.mode.value == "full_engineering" and deo_plan.mode == "report" and deo_plan.intent.primary_intent in {"question_explanation", "research_discovery", "code_investigation", "project_quality_assessment"}:
            from .core.models import IntentDecision

            intent = IntentDecision(mode=ExecutionMode.REPORT, confidence=deo_plan.intent.confidence, reason="DEO: pure question/research/read-only scope does not silently become an edit", signals=[*baseline_intent.signals, "deep:read_only"], explicit=False)
        run_id = new_id("run")
        trace = TraceLogger(self.config.traces_dir / f"{run_id}.jsonl", run_id=run_id)
        trace.emit("run.started", mode=intent.mode.value, request_chars=len(request))
        trace.emit("intent.detected", mode=intent.mode.value, confidence=intent.confidence, signals=intent.signals, explicit=intent.explicit)

        auto_research_run: ResearchRun | None = None
        if self.config.auto_research and self.config.allow_network:
            try:
                auto_research_run = self.research(
                    online=True,
                    stack_tags=self.architecture_detector.detect(self.index).stack_tags() if self.index.is_built() else None,
                    filter_for_stack=True,
                    max_age_minutes=float(self.config.research_refresh_minutes),
                )
                trace.emit("research.completed", status=auto_research_run.status, new_items=auto_research_run.new_items, sources_ok=auto_research_run.sources_ok)
            except Exception as exc:  # automatic research must never sink planning
                trace.emit("research.failed", error=f"{type(exc).__name__}: {exc}"[:200])

        permissions = PermissionManager(
            allow_local_writes=self.config.allow_local_writes,
            allow_network=self.config.allow_network,
            read_only=(intent.mode == ExecutionMode.REPORT),
        )
        permissions.require("read.project", str(self.root))
        permissions.require("write.memory", str(self.config.state_dir))

        stats = self.index.build(force=False)
        trace.emit("codebase.indexed", total=stats.total, changed=stats.changed, unchanged=stats.unchanged, removed=stats.removed, parse_errors=stats.parse_errors)
        architecture = self.architecture_detector.detect(self.index)
        overview = self.index.overview()
        terms = self.index.codebase_terms()
        graph = DependencyGraph.from_index(self.index)

        product_bp: ProductBlueprint = self.product_engine.analyze(request, terms)
        coverage: CoverageReview = self.review.review(product_bp, terms)
        trace.emit("product.analysed", domains=[d.domain for d in product_bp.domains], requirements=len(product_bp.requirements), discovered=len(product_bp.discovered_requirements))

        relevant = self.index.relevant_files(request, limit=8)
        try:
            impact = ImpactAnalyzer(self.index).analyze(relevant, depth=3)
        except Exception as exc:  # impact failure must not sink the whole plan; record it
            impact = None
            trace.emit("impact.failed", error=f"{type(exc).__name__}: {exc}")
        if impact is not None:
            trace.emit("impact.analysed", seeds=relevant, risk=impact.risk, dependents=len(impact.direct_dependents) + len(impact.transitive_dependents))

        essential_titles = " ".join(r.title for r in product_bp.essential[:5])
        hits = self.knowledge.search(f"{request} {essential_titles}".strip(), k=4)
        memory_hits = self.memory.search(request, limit=5)
        trace.emit("knowledge.retrieved", hits=len(hits), memory_hits=len(memory_hits))

        blueprint: Blueprint = self.planner.create_blueprint(
            request=request,
            mode=intent.mode,
            intent=intent,
            overview=overview,
            architecture=architecture,
            product=product_bp,
            coverage=coverage,
            impact=impact,
            knowledge_hits=hits,
            protected_paths=self.config.protected_paths,
        )
        context_pack: ContextPack = ContextManager(self.config.max_context_chars).build(
            request=request,
            blueprint=blueprint,
            codebase=self.index,
            product=product_bp,
            knowledge_hits=hits,
            memory_hits=memory_hits,
            architecture=architecture,
        )
        trace.emit("blueprint.created", task_id=blueprint.task_id, affected=len(blueprint.affected_files), context_chars=context_pack.total_chars, dropped=context_pack.dropped)

        # ---- optional command execution (never in Report Mode)
        evidence: list[Evidence] = []
        findings: list[Finding] = []
        gate = None
        effective_test = test_command if test_command is not None else (self.config.test_command or None)
        effective_lint = lint_command if lint_command is not None else (self.config.lint_command or None)
        if run_tests and intent.mode != ExecutionMode.REPORT:
            permissions.require("run.tests", str(self.root))
            if effective_test:
                ev = self.test_runner.run(effective_test, cwd=self.root, name="tests: " + " ".join((effective_test if isinstance(effective_test, list) else [str(effective_test)])[:3]))
                evidence.append(ev)
            if effective_lint:
                ev = self.test_runner.run(effective_lint, cwd=self.root, name="lint: " + " ".join((effective_lint if isinstance(effective_lint, list) else [str(effective_lint)])[:3]))
                ev.details["role"] = "lint"
                evidence.append(ev)
        elif run_tests and intent.mode == ExecutionMode.REPORT:
            trace.emit("commands.skipped", reason="Report Mode is read-only; no commands executed")

        for ev in evidence:
            if ev.status == TestStatus.FAILED:
                findings.append(
                    Finding(
                        title=f"Verification command failed: {ev.name}",
                        severity="high",
                        category="verification",
                        message=ev.actual,
                        evidence=[ev.actual],
                        blocks_completion=True,
                    )
                )
        if intent.mode == ExecutionMode.REPORT:
            gate = None
        else:
            gate = self.quality_gate.evaluate(
                evidence, findings, require_tests=True, require_browser=False, require_database=False
            )

        duration_ms = int((time.perf_counter() - started) * 1000)
        sections: dict[str, Any] = {
            "overview": overview,
            "architecture": architecture.to_dict(),
            "architecture_markdown": architecture.to_markdown(),
            "mermaid": graph.to_mermaid(),
            "product": product_bp.to_dict(),
            "product_markdown": product_bp.to_markdown(),
            "coverage": coverage.to_dict(),
            "coverage_markdown": coverage.to_markdown(),
            "impact": impact.to_dict() if impact is not None else None,
            "impact_markdown": impact.to_markdown() if impact is not None else "",
            "relevant_files_from_request": relevant,
            "knowledge": [hit.to_dict() for hit in hits],
            "memory_hits": memory_hits,
            "context": context_pack.to_dict(),
            "stats": stats.to_dict(),
            "external_dependencies": graph.external_dependencies(),
            "research": auto_research_run.to_dict() if auto_research_run is not None else None,
            "deep_engineering": deo_plan.to_dict(),
            "assistance": self.assistance(),
            "delivery_lifecycle": DeliveryLifecyclePlanner().plan(request, mode=deo_plan.mode, workflow_id=classify_workflow(request, deo_plan.mode).id),
        }
        result = RunResult(
            request=request,
            project=str(self.root),
            mode=intent.mode,
            run_id=run_id,
            started_at=started_at,
            duration_ms=duration_ms,
            intent=intent,
            sections=sections,
            blueprint=blueprint,
            evidence=evidence,
            findings=findings,
            gate=gate,
            events=trace.events,
        )
        plan_path = self.config.state_dir / "plans" / f"{blueprint.task_id}.md"
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text(blueprint.to_markdown(), encoding="utf-8")
        sections["plan_file"] = str(plan_path)

        # Memory: architecture facts + session + handover. Report Mode only writes .neuroforge state.
        self.memory.record_architecture({"overview": overview, "architecture": architecture.to_dict()}, source=f"plan:{run_id}")
        if write_memory:
            session_files = self.memory.save_session(result.to_dict(), build_handover(result))
            result.memory_updates.append(f"session saved: {session_files['session_file']}")
            result.memory_updates.append(f"plan saved: {plan_path}")
            trace.emit("session.saved", session=session_files["session_file"], handover=session_files["handover_file"])
        trace.emit("run.finished", duration_ms=duration_ms, gate=gate.status if gate else "not_applicable", evidence=len(evidence))
        return result

    # ------------------------------------------------------------------ verification
    def verify(
        self,
        *,
        test_command: str | list[str] | None = None,
        lint_command: str | list[str] | None = None,
        browser_url: str | None = None,
        viewports: list[tuple[str, int, int]] | None = None,
        screenshot_dir: str | None = None,
        static_scan: bool = True,
        require_tests: bool | None = None,
        require_browser: bool | None = None,
        require_database: bool = False,
        findings: list[Finding] | None = None,
        run_label: str | None = None,
        auto_discover: bool = False,
    ) -> dict[str, Any]:
        """Execute verification checks and evaluate the Quality Gate. Saves evidence JSON."""
        if auto_discover:
            return self._verify_dynamic(
                browser_url=browser_url,
                viewports=viewports,
                screenshot_dir=screenshot_dir,
                static_scan=static_scan,
                findings=findings,
                run_label=run_label,
            )
        effective_test = test_command if test_command is not None else (self.config.test_command or None)
        effective_lint = lint_command if lint_command is not None else (self.config.lint_command or None)
        permissions = PermissionManager(allow_local_writes=self.config.allow_local_writes, allow_network=self.config.allow_network, read_only=False)
        permissions.require("run.tests" if (effective_test or effective_lint) else "read.project", str(self.root))
        evidence: list[Evidence] = []
        all_findings: list[Finding] = list(findings or [])
        if effective_test:
            ev = self.test_runner.run(effective_test, cwd=self.root, name="tests: " + " ".join((effective_test if isinstance(effective_test, list) else [str(effective_test)])[:3]))
            evidence.append(ev)
        if effective_lint:
            ev = self.test_runner.run(effective_lint, cwd=self.root, name="lint: " + " ".join((effective_lint if isinstance(effective_lint, list) else [str(effective_lint)])[:3]))
            ev.details["role"] = "lint"
            evidence.append(ev)
        if static_scan:
            permissions.require("read.project", str(self.root))
            scan_findings = self.scanner_scan()
            all_findings.extend(scan_findings)
            blocking = [f for f in scan_findings if f.severity in {"critical", "high"}]
            evidence.append(
                Evidence(
                    kind="static",
                    name="security static scan (secrets + dangerous patterns)",
                    status=TestStatus.FAILED if blocking else TestStatus.PASSED,
                    expected="no critical/high secret or static-security findings",
                    actual=f"{len(scan_findings)} finding(s): {len(blocking)} high/critical, {len(scan_findings) - len(blocking)} medium/low",
                    details={"findings": [f.to_dict() for f in scan_findings]},
                )
            )
        if browser_url:
            permissions.require("browser.local", browser_url)
            audit = BrowserAuditor().audit(
                browser_url,
                viewports=tuple(viewports) if viewports else DEFAULT_VIEWPORTS,
                screenshot_dir=screenshot_dir or (self.config.evidence_dir / "screenshots"),
                name=f"browser audit: {browser_url}",
            )
            evidence.append(audit.to_evidence())
            for vp in audit.viewports:
                for issue in vp.a11y_issues:
                    all_findings.append(
                        Finding(
                            title=f"Accessibility check: {issue.get('rule')}",
                            severity="low",
                            category="accessibility",
                            message=f"{vp.name}: {issue.get('detail')}",
                            file=browser_url,
                            blocks_completion=False,
                        )
                    )

        failed_checks: list[Finding] = []
        for ev in evidence:
            if ev.kind in {"command", "browser"} and ev.status == TestStatus.FAILED:
                failed_checks.append(
                    Finding(
                        title=f"Verification check failed: {ev.name}",
                        severity="high",
                        category="verification",
                        message=ev.actual[:300],
                        evidence=[ev.actual[:300]],
                        blocks_completion=True,
                    )
                )
        all_findings.extend(failed_checks)
        gate = self.quality_gate.evaluate(
            evidence,
            all_findings,
            require_tests=bool(effective_test) if require_tests is None else require_tests,
            require_browser=bool(browser_url) if require_browser is None else require_browser,
            require_database=require_database,
            require_static=static_scan,
        )
        payload = {
            "run_label": run_label or "",
            "evaluated_at": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "project": str(self.root),
            "evidence": [ev.to_dict() for ev in evidence],
            "findings": [f.to_dict() for f in all_findings],
            "gate": gate.to_dict(),
        }
        evidence_file = self.config.evidence_dir / f"{(run_label or _now_compact())}-{new_id('evd').split('-')[1]}.json"
        evidence_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        return {
            "status": gate.status,
            "gate": gate.to_dict(),
            "gate_markdown": QualityGate.render(gate),
            "evidence": payload["evidence"],
            "findings": payload["findings"],
            "evidence_file": str(evidence_file),
        }

    def _verify_dynamic(
        self,
        *,
        browser_url: str | None,
        viewports: list[tuple[str, int, int]] | None,
        screenshot_dir: str | None,
        static_scan: bool,
        findings: list[Finding] | None,
        run_label: str | None,
    ) -> dict[str, Any]:
        """Technology-discovered native checks with truthful PASS/FAIL/BLOCKED statuses."""
        from .testing.providers import DynamicQualityGate

        permissions = PermissionManager(allow_local_writes=self.config.allow_local_writes, allow_network=self.config.allow_network, read_only=False)
        gate_runner = DynamicQualityGate()
        plan = gate_runner.discover(self.root, custom_checks=self.config.custom_checks)
        report = gate_runner.run(plan, self.root, permissions=permissions, allow_network=self.config.allow_network)
        status = report.verdict
        typed_evidence: list[Evidence] = list(report.evidence)
        all_findings: list[Finding] = list(findings or [])
        from .core.models import TestStatus

        for check in report.checks:
            if check.required and check.status in {TestStatus.FAILED.value, TestStatus.BLOCKED.value, TestStatus.NEEDS_EXTERNAL_VERIFICATION.value}:
                all_findings.append(
                    Finding(
                        title=f"Required check not satisfied: {check.name}",
                        severity="high" if check.status == TestStatus.FAILED.value else "medium",
                        category=check.kind,
                        message=f"{check.actual}. {check.recommendation}".strip()[:500],
                        evidence=[check.id, check.actual[:300]],
                        blocks_completion=check.status == TestStatus.FAILED.value,
                    )
                )
        if static_scan:
            scan_findings = [f for f in self.scanner_scan() if isinstance(f, Finding)]
            all_findings.extend(scan_findings)
            blocking = [f for f in scan_findings if f.severity in {"critical", "high"}]
            static_ev = Evidence(
                kind="static",
                name="security static scan (secrets + dangerous patterns)",
                status=TestStatus.FAILED if blocking else TestStatus.PASSED,
                expected="no critical/high secret or static-security findings",
                actual=f"{len(scan_findings)} finding(s): {len(blocking)} high/critical",
                details={"findings": [f.to_dict() for f in scan_findings]},
            )
            typed_evidence.append(static_ev)
            if blocking and status == "PASS":
                status = "FAIL"
        if browser_url:
            permissions.require("browser.local", browser_url)
            audit = BrowserAuditor().audit(
                browser_url,
                viewports=tuple(viewports) if viewports else DEFAULT_VIEWPORTS,
                screenshot_dir=screenshot_dir or (self.config.evidence_dir / "screenshots"),
                name=f"browser audit: {browser_url}",
            )
            ev = audit.to_evidence()
            typed_evidence.append(ev)
            if ev.status == TestStatus.FAILED and status == "PASS":
                status = "FAIL"
        high_findings = [f for f in all_findings if f.severity in {"critical", "high"} or f.blocks_completion]
        if high_findings and status == "PASS":
            status = "FAIL"
        gate_payload = {
            "status": status,
            "verdict": status,
            "summary": report.summary if status == report.verdict else f"Dynamic checks verdict was {report.verdict}; additional required evidence changed final status to {status}.",
            "checks": [check.to_dict() for check in report.checks],
            "findings": [f.to_dict() for f in all_findings],
            "notes": report.notes,
        }
        payload = {
            "run_label": run_label or "",
            "evaluated_at": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "project": str(self.root),
            "auto_discovered": True,
            "evidence": [ev.to_dict() for ev in typed_evidence],
            "findings": [f.to_dict() for f in all_findings],
            "gate": gate_payload,
        }
        evidence_file = self.config.evidence_dir / f"{(run_label or _now_compact())}-{new_id('evd').split('-')[1]}.json"
        evidence_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        lines = ["## Dynamic Quality Gate — " + status, "", gate_payload["summary"], "", "| Check | Ecosystem | Required | Result | Classification |", "|---|---|---|---|---|"]
        for check in report.checks:
            lines.append(f"| {check.name.replace('|', '/')} | {check.ecosystem} | {'yes' if check.required else 'no'} | `{check.status}` | {check.classification} |")
        if report.notes:
            lines += ["", "Notes:", *[f"- {note}" for note in report.notes]]
        return {
            "status": status,
            "gate": gate_payload,
            "gate_markdown": "\n".join(lines) + "\n",
            "evidence": payload["evidence"],
            "findings": payload["findings"],
            "evidence_file": str(evidence_file),
        }

    def scanner_scan(self) -> list[Finding]:
        return SecurityScanner().scan_files(self.root)

    # ------------------------------------------------------------------ autonomous missions
    def inspect_project(self, request: str = "Inspect this project.", *, max_steps: int = 32, answers: dict[str, str] | None = None, transport: Any = None) -> dict[str, Any]:
        from .mission import MissionOrchestrator

        mission = MissionOrchestrator(self.root, config=self.config, max_steps=max_steps, transport=transport).inspect(request, answers=answers)
        return {"mission": mission.to_dict(), "report": mission.report or {}}

    def repair_project(self, request: str, *, max_repairs: int = 4, max_steps: int = 32, answers: dict[str, str] | None = None, transport: Any = None) -> dict[str, Any]:
        from .mission import MissionOrchestrator

        mission = MissionOrchestrator(self.root, config=self.config, max_steps=max_steps, max_repairs=max_repairs, transport=transport).repair(request, answers=answers)
        return {"mission": mission.to_dict(), "report": mission.report or {}}

    def improve_project(self, request: str = "Improve this application.", *, mode: str | None = None, max_repairs: int = 4, max_steps: int = 32, answers: dict[str, str] | None = None, transport: Any = None) -> dict[str, Any]:
        from .mission import MissionOrchestrator

        orchestrator = MissionOrchestrator(self.root, config=self.config, max_steps=max_steps, max_repairs=max_repairs, transport=transport)
        mission = orchestrator.start(request, mode=mode or "full_engineering", answers=answers)
        return {"mission": mission.to_dict(), "report": mission.report or {}}

    def resume_mission(self, mission_id: str | None = None, *, max_steps: int = 32, max_repairs: int = 4, transport: Any = None) -> dict[str, Any]:
        from .mission import MissionOrchestrator

        mission = MissionOrchestrator(self.root, config=self.config, max_steps=max_steps, max_repairs=max_repairs, transport=transport).resume(mission_id)
        return {"mission": mission.to_dict(), "report": mission.report or {}}

    def mission_list(self) -> list[dict[str, Any]]:
        from .mission import MissionStore

        return MissionStore(self.config.state_dir).list()

    def mission_status(self, mission_id: str | None = None) -> dict[str, Any]:
        from .mission import MissionStore

        store = MissionStore(self.config.state_dir)
        mission = store.load(mission_id) if mission_id else store.latest()
        return {"mission": mission.to_dict(), "report": mission.report or {}, "events": store.events(mission.id)[-80:]}

    def technology_inventory(self) -> dict[str, Any]:
        from .universal import discover_inventory, inventory_dependencies

        inventory = discover_inventory(self.root)
        deps = inventory_dependencies(self.root)
        return {"inventory": inventory.to_dict(), "dependencies": deps.to_dict()}

    def maturity_report(self, *, run_native: bool = False, run_repairs: bool = False) -> dict[str, Any]:
        from .identity.reporting import render_identity_contract
        from .universal import build_adapter_registry, discover_inventory
        from .universal.conformance import run_conformance

        inventory = discover_inventory(self.root)
        registry = build_adapter_registry()
        adapters = [run_conformance(adapter, run_native=run_native or run_repairs, run_repairs=run_repairs).to_dict() for adapter in registry.all()]
        detected_languages = []
        for usage in inventory.languages:
            if not usage.source_files and not usage.test_files:
                continue
            # Resolve adapter language coverage from registry metadata.
            matching = [row for row in adapters if usage.language in next((a.metadata.languages for a in registry.all() if a.metadata.id == row["adapter_id"]), [])]
            best = max(matching, key=lambda row: row["maturity"]["level"]) if matching else None
            detected_languages.append({"language": usage.language, "source_files": usage.source_files, "test_files": usage.test_files, "adapter": best["adapter_id"] if best else None, "maturity": best["maturity"] if best else None})
        return {"project": str(self.root), "inventory": inventory.to_dict(), "adapters": adapters, "detected_languages": detected_languages, "identity_contract": render_identity_contract(), "conformance_options": {"run_native": run_native, "run_repairs": run_repairs}}

    def review_changes(
        self,
        *,
        request: str = "",
        blueprint: Blueprint | None = None,
        changed_files: list[str] | None = None,
        evidence: list[Evidence] | None = None,
        findings: list[Finding] | None = None,
        require_tests: bool = True,
    ) -> dict[str, Any]:
        from .agents.review import IndependentReviewer

        reviewer = IndependentReviewer(self.root)
        result = reviewer.review(
            request=request,
            blueprint=blueprint,
            changed_files=changed_files,
            evidence=evidence,
            findings=findings,
            require_tests=require_tests,
        )
        return {"review": result.to_dict(), "markdown": result.to_markdown()}

    def llm_status(self) -> dict[str, Any]:
        """Describe configured providers without network calls or exposing secrets."""
        from .llm.providers import build_provider

        configs = [self.config.provider, *list(self.config.providers or [])]
        items: list[dict[str, Any]] = []
        for index, cfg in enumerate(configs):
            entry: dict[str, Any] = {
                "role": "default" if index == 0 else f"extra-{index}",
                "enabled": bool(cfg.enabled),
                "kind": cfg.kind,
                "model": cfg.model,
                "base_url": cfg.base_url,
                "api_key_env": cfg.api_key_env,
                "pricing_entries": len(cfg.pricing or []),
                "max_retries": cfg.max_retries,
            }
            try:
                provider = build_provider(cfg)
                entry["api_key_present"] = bool(getattr(provider, "api_key", ""))
                entry["available"] = bool(getattr(provider, "available", False))
            except Exception as exc:
                entry["available"] = False
                entry["error"] = f"{type(exc).__name__}: {exc}"
            items.append(entry)
        return {
            "providers": items,
            "network_allowed": self.config.allow_network,
            "note": "API keys are read only from the named environment variables and are never shown or stored.",
        }

    def llm_run(
        self,
        request: str,
        *,
        mode: str | None = None,
        max_steps: int = 6,
        allowed_tools: list[str] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        provider: Any = None,
    ):
        """Run the LLM-assisted engineering workflow with deterministic context and controlled tools."""
        from .llm.orchestrator import LLMOrchestrator

        return LLMOrchestrator(self, provider=provider).run(
            request,
            mode=mode,
            max_steps=max_steps,
            allowed_tools=allowed_tools,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    def new_root_cause_analyzer(self) -> RootCauseAnalyzer:
        return RootCauseAnalyzer()
