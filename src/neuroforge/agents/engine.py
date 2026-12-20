"""Real tool-backed multi-agent executor with structured results and trace."""

from __future__ import annotations

import dataclasses
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import TestStatus, utc_now
from .engineering_roles import ENGINEERING_ROLES


@dataclass
class AgentResult:
    role: str
    task: str
    status: str  # completed | blocked | failed
    summary: str
    output: dict[str, Any] = field(default_factory=dict)
    evidence: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    started_at: str = field(default_factory=utc_now)
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class EngineeringAgentExecutor:
    def __init__(self, project_root: str | Path, *, state_dir: str | Path | None = None) -> None:
        self.root = Path(project_root).expanduser().resolve()
        self.state_dir = Path(state_dir) if state_dir else self.root / ".neuroforge"
        self.trace_path = self.state_dir / "agents" / "trace.jsonl"

    def _trace(self, result: AgentResult) -> None:
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        with self.trace_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(result.to_dict(), ensure_ascii=False, default=str) + "\n")

    def run_role(self, role_id: str, task: str, *, context: dict[str, Any] | None = None) -> AgentResult:
        if role_id not in ENGINEERING_ROLES:
            raise KeyError(f"unknown engineering role: {role_id}")
        role = ENGINEERING_ROLES[role_id]
        started = time.perf_counter()
        context = dict(context or {})
        result = AgentResult(role=role_id, task=task, status="completed", summary="")
        try:
            status, summary, output, evidence, artifacts = self._dispatch(role_id, task, context)
            result.status, result.summary, result.output, result.evidence, result.artifacts = status, summary, output, evidence, artifacts
        except Exception as exc:
            result.status = "failed"
            result.summary = f"{role.title} tool execution failed: {type(exc).__name__}: {exc}"
            result.evidence.append(result.summary)
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        self._trace(result)
        return result

    def _dispatch(self, role_id: str, task: str, context: dict[str, Any]) -> tuple[str, str, dict[str, Any], list[str], list[str]]:
        if role_id == "product_architect":
            from ..product.requirements import ProductIntelligence
            blueprint = ProductIntelligence().analyze(task)
            data = blueprint.to_dict()
            return "completed", f"Classified {len(blueprint.requirements)} requirements across {len(blueprint.domains)} domain(s); {len(blueprint.assumptions)} assumption(s) require confirmation.", {"domains": data["domains"], "requirement_count": len(blueprint.requirements), "essential": [r.title for r in blueprint.essential[:6]], "open_questions": blueprint.open_questions[:6]}, [f"product blueprint: {len(blueprint.requirements)} requirements"], []
        if role_id == "domain_analyst":
            from ..domains import DomainTechnologyIntelligence
            report = DomainTechnologyIntelligence().analyze(task, root=self.root)
            data = report.to_dict()
            return "completed", f"Detected {len(data['domains'])} domain(s), {len(data['blueprints'])} blueprint(s), {len(data['questions'])} decision question(s).", data, data["evidence"][:6] or ["domain analysis from request/repository"], []
        if role_id == "repository_investigator":
            from ..intelligence.codebase import CodebaseIndex
            from ..universal.discovery import discover_inventory
            inv = discover_inventory(self.root)
            index = CodebaseIndex(self.root, state_dir=self.state_dir)
            index.build(force=False)
            overview = index.overview()
            return "completed", f"Indexed {overview.get('file_count', 0)} file(s), {overview.get('symbol_count', 0)} symbol(s); primary language {inv.primary_language}.", {"file_count": overview.get("file_count", 0), "symbol_count": overview.get("symbol_count", 0), "primary_language": inv.primary_language, "inventory": inv.to_dict(), "overview": overview, "languages": [lang.to_dict() for lang in inv.languages]}, [f"index: {overview.get('file_count', 0)} files", f"primary_language={inv.primary_language}"], []
        if role_id == "root_cause_investigator":
            from ..debugging import RootCauseEngine
            report = RootCauseEngine(self.root, state_dir=self.state_dir).investigate(task[:48] or "defect", task, diagnostics=context.get("diagnostics"), target_files=context.get("target_files"), output_excerpt=str(context.get("output_excerpt") or ""), reproduction_command=context.get("reproduction_command"), metadata=context.get("metadata") or {})
            data = report.to_dict()
            primary = data.get("primary_hypothesis") or {}
            return "completed", f"Root cause status={report.root_cause_status}; reproduced={report.reproduced}; top hypothesis={primary.get('category', 'none')}.", data, data.get("evidence", [])[:6], []
        if role_id == "software_architect":
            from ..domains import DomainTechnologyIntelligence
            from ..intelligence.architecture import ArchitectureDetector
            from ..intelligence.codebase import CodebaseIndex
            index = CodebaseIndex(self.root, state_dir=self.state_dir)
            index.build(force=False)
            arch = ArchitectureDetector().detect(index)
            domain = DomainTechnologyIntelligence().analyze(task, root=self.root)
            output = {"architecture": arch.to_dict(), "domain_architecture": domain.architecture, "blueprints": [b["name"] for b in domain.blueprints]}
            return "completed", f"Architecture style={arch.architecture_style}; proposed {len(domain.architecture.get('options', []))} option(s).", output, [f"style={arch.architecture_style}", f"stack={', '.join(arch.stack[:6])}"], []
        if role_id == "implementation_engineer":
            if not any(key in context for key in ("category", "repair_request", "description")):
                return "blocked", "No concrete repair request/root-cause evidence supplied; implementation engineer refuses to invent edits.", {"requires": ["category", "description", "target_files"]}, ["no repair request context"], []
            from ..repair import RepairEngine, RepairRequest
            if isinstance(context.get("repair_request"), dict):
                payload = dict(context["repair_request"])
            else:
                payload = {k: context.get(k) for k in ("category", "description", "defect_id", "diagnostics", "target_files", "expected_behavior", "protected_files", "metadata") if k in context}
            payload.setdefault("category", "generic")
            payload.setdefault("description", task)
            result = RepairEngine(self.root, state_dir=self.state_dir).repair(RepairRequest(**payload), targeted_checks=context.get("targeted_checks"), broader_checks=context.get("broader_checks"))
            return "completed" if result.status == "repaired" else "blocked", result.summary, result.to_dict(), [result.summary, *[f"changed:{p}" for p in result.changed_files]], list(result.changed_files)
        if role_id == "test_engineer":
            if context.get("test_command"):
                from ..testing.runner import CommandTestRunner
                ev = CommandTestRunner(default_timeout=int(context.get("timeout", 300))).run(context["test_command"], cwd=self.root, name="agent test engineer")
                status = "completed" if ev.status == TestStatus.PASSED else "failed" if ev.status == TestStatus.FAILED else "blocked"
                return status, f"Executed test command: {ev.status.value} ({ev.actual}).", {"status": ev.status.value, "actual": ev.actual, "details": ev.details}, [ev.actual, f"command={ev.details.get('command')}"], []
            from ..testing.test_intelligence import TestQualityAssessor
            report = TestQualityAssessor().analyze(self.root)
            return "completed", f"Assessed {report.tests_analyzed} test(s) in {report.files_analyzed} file(s); {len(report.findings)} quality signal(s).", report.to_dict(), [f"tests_analyzed={report.tests_analyzed}", f"quality_findings={len(report.findings)}"], []
        if role_id == "browser_engineer":
            if not context.get("url"):
                return "blocked", "No authorized URL supplied; browser engineer does not simulate execution.", {"requires": ["url", "authorized"]}, ["no URL context"], []
            from ..ui import BrowserEngineeringEngine
            audit = BrowserEngineeringEngine().audit(str(context["url"]), authorized=bool(context.get("authorized", False)), screenshot_dir=context.get("screenshot_dir"))
            return "completed" if audit.status == "passed" else "failed" if audit.status == "failed" else "blocked", f"Browser audit status={audit.status}; issues={len(audit.issues)}.", audit.to_dict(), [f"browser status={audit.status}", f"issues={len(audit.issues)}"], audit.screenshots
        if role_id == "security_auditor":
            from ..testing.security_workflow import SecurityInvestigator
            report = SecurityInvestigator(self.root).investigate(url=context.get("url"), authorized=bool(context.get("authorized", False)))
            return "completed", f"Security investigation: {report.confirmed} confirmed observation(s), {report.potential} potential finding(s).", report.to_dict(), [f"confirmed={report.confirmed}", f"potential={report.potential}"], []
        if role_id == "performance_engineer":
            from ..testing.performance import PerformanceAnalyzer
            report = PerformanceAnalyzer(self.root).analyze(database=context.get("database"), where_columns=context.get("where_columns"))
            return "completed", f"Performance analysis found {len(report.findings)} signal(s); runtime optimization claims require measurement.", report.to_dict(), [f"performance_signals={len(report.findings)}", *report.not_run[:2]], []
        if role_id == "ux_reviewer":
            from ..frontier import HPEIEngine
            evidence = dict(context.get("perception_evidence") or {})
            if context.get("url"):
                from ..ui import BrowserEngineeringEngine
                audit = BrowserEngineeringEngine().audit(str(context["url"]), authorized=bool(context.get("authorized", False)))
                evidence["ui_audit"] = audit.to_dict()
            evidence.update(context.get("page_metrics") and {"page_metrics": context["page_metrics"]} or {})
            evaluation = HPEIEngine().evaluate(intent=task, evidence=evidence)
            return "completed" if evaluation["status"] == "evaluated" else "blocked", f"HPEI status={evaluation['status']}; beyond-sufficiency={evaluation['beyond_sufficiency']['verdict']}.", evaluation, [f"HPEI status={evaluation['status']}", f"gaps={len(evaluation['gaps'])}"], []
        if role_id == "independent_code_reviewer":
            from ..repair import RepairRequest, review_repair_diff
            if isinstance(context.get("before"), dict) and isinstance(context.get("after"), dict):
                req_data = context.get("review_request") or {"category": context.get("category", "review"), "description": context.get("request_description", task)}
                review = review_repair_diff(context["before"], context["after"], request=RepairRequest(**req_data), allowed_files=set(context.get("allowed_files") or context["after"].keys()))
                return "completed", f"Independent diff review verdict={review['verdict']}.", review, [f"review_verdict={review['verdict']}", *[c["name"] + ":" + c["status"] for c in review["checks"]]], []
            from ..agents.review import IndependentReviewer
            from ..core.models import Evidence
            evs: list[Evidence] = []
            for item in context.get("evidence") or []:
                if isinstance(item, dict):
                    try:
                        evs.append(Evidence(**item))
                    except TypeError:
                        pass
            review = IndependentReviewer(self.root).review(request=task, changed_files=context.get("changed_files"), evidence=evs, require_tests=bool(context.get("require_tests", False)))
            data = review.to_dict()
            return "completed", f"Independent review verdict={review.verdict}: {review.summary}", data, [f"review_verdict={review.verdict}", *[f"{c['name']}:{c['status']}" for c in review.checks[:6]]], []
        if role_id == "release_engineer":
            from ..deployment.capacity import DeploymentReadiness
            from ..deployment.infrastructure import InfrastructureAssessor
            readiness = DeploymentReadiness().assess(self.root, {"stack": []})
            items = [dataclasses.asdict(i) if dataclasses.is_dataclass(i) else vars(i) for i in getattr(readiness, "items", [])]
            infra = InfrastructureAssessor(self.root).assess(facts=context.get("facts"))
            failed = [i for i in items if i.get("status") == "fail"]
            return "completed", f"Release readiness: {len(failed)} failing item(s); infrastructure options evaluated, no deployment executed.", {"readiness": items, "infrastructure": infra}, [f"readiness_items={len(items)}", f"failed={len(failed)}"], []
        if role_id == "capability_researcher":
            gap = context.get("gap")
            if isinstance(gap, dict) and gap.get("gap_id"):
                from ..capabilities import CapabilityCatalog, CapabilityGap
                try:
                    parsed = CapabilityGap.from_dict(gap)
                    alternatives = CapabilityCatalog().alternatives_for(parsed)
                    return "completed", f"Discovered {len(alternatives)} trusted alternative(s) for {parsed.gap_id}; no installation performed.", {"gap": gap, "alternatives": [a.to_dict() for a in alternatives], "requires_approval": True}, [a.source for a in alternatives[:4]], []
                except Exception as exc:
                    return "failed", f"Invalid capability gap: {type(exc).__name__}: {exc}", {}, [str(exc)], []
            from ..domains import DomainTechnologyIntelligence
            domain = DomainTechnologyIntelligence().analyze(task, root=self.root)
            return "completed", f"Technology discovery identified {len(domain.technology_assessments)} candidate assessment(s); runtime support is not implied.", {"technology_assessments": domain.technology_assessments, "required_capabilities": domain.required_capabilities}, [f"technology_candidates={len(domain.technology_assessments)}"], []
        return "blocked", f"No deterministic handler is registered for {role_id}; role cannot fake execution.", {}, ["no handler"], []


__all__ = ["AgentResult", "EngineeringAgentExecutor"]
