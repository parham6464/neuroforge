"""Ordinary-request workflow selection and initial live task seeds."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from ..core.models import ExecutionMode
from .models import TaskNode, TaskStatus


@dataclass
class Workflow:
    id: str
    title: str
    description: str
    scope: str
    mode: str
    requires_changes: bool = False
    steps: list[str] = field(default_factory=list)
    production_checks: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_WORKFLOWS: dict[str, Workflow] = {
    "inspect": Workflow("inspect", "Project inspection", "Build an evidence-backed understanding of the project, its risks and missing capabilities without changing source files.", "report", "report", False, ["discover", "analyze", "static review", "plan", "report"]),
    "review": Workflow("review", "Codebase review", "Review the actual working-tree diff and project evidence without modifying files.", "report", "report", False, ["discover", "analyze", "review diff", "report"]),
    "fix_defects": Workflow("fix_defects", "Defect repair", "Reproduce detected failures, apply bounded semantic repairs, add/use regression checks, review and verify.", "debug", "debug", True, ["discover", "analyze", "baseline/test", "repair", "regression test", "review", "verify"]),
    "verify_all": Workflow("verify_all", "End-to-end verification", "Discover applicable checks, execute them and report PASS/FAIL/BLOCKED honestly; repair safe defects when available.", "verification", "full_engineering", False, ["discover", "analyze", "test", "review", "verify"]),
    "improve": Workflow("improve", "Project improvement", "Find real defects and engineering gaps, implement only justified safe improvements, then verify without regressions.", "full_engineering", "full_engineering", False, ["discover", "analyze", "test", "repair/improve", "review", "verify"]),
    "fix_performance": Workflow("fix_performance", "Performance investigation", "Measure or statically identify evidence of performance bottlenecks before any optimization.", "debug", "debug", True, ["discover", "analyze", "test/profile", "optimize when evidenced", "verify"]),
    "improve_performance": Workflow("improve_performance", "Performance improvement", "Collect performance evidence, propose correctness-preserving improvements and verify measured outcomes.", "full_engineering", "full_engineering", False, ["discover", "analyze", "measure", "improve", "verify"]),
    "production_ready": Workflow("production_ready", "Production readiness", "Evaluate and repair build, tests, lint, security, dependencies, accessibility, performance and deployment readiness; external checks remain explicit.", "full_engineering", "full_engineering", False, ["discover", "analyze", "security/dependencies", "test", "repair", "review", "verify"], True),
    "build_missing": Workflow("build_missing", "Missing capability delivery", "Identify the missing capability and its acceptance criteria; implement only when a safe, verified provider exists, otherwise report a blocked design decision.", "full_engineering", "full_engineering", True, ["discover", "product gaps", "implement safe scope", "test", "verify"]),
    "general": Workflow("general", "Full engineering", "Own the requested outcome from discovery to verified completion using evidence-driven actions.", "full_engineering", "full_engineering", False, ["discover", "analyze", "test", "improve when justified", "review", "verify"]),
}

_REPORT_RE = r"\b(?:inspect|analy[sz]e|report|audit|assess|review|status|گزارش|بررسی|بازبینی|وضعیت)\b"
_REVIEW_RE = r"\b(?:review|code review|pull request|diff)\b|بازبینی کد|ریویو"
_PERF_RE = r"\b(?:performance|slow|latency|n\+1|bottleneck|optimi[sz]e|speed)\b|عملکرد|کندی|کند|بهینه"
_PRODUCTION_RE = r"\b(?:production[- ]ready|ready for production|deploy(?:ment)? ready|ship to production|آماده(?:ی)? (?:برای )?(?:تولید|انتشار|پروداکشن)|آماده تولید)\b"
_BUILD_RE = r"\b(?:build|implement|add|create)\b.{0,30}\b(?:missing|new|unbuilt)\b.{0,20}\b(?:feature|functionality|capability|module|page|endpoint)\b|قابلیت.{0,20}(?:جاافتاده|ناقص|جدید)|بساز"
_FIX_RE = r"\b(?:fix|repair|resolve|broken|failing|failure|bug|error|defect|make .{0,20} work|make sure .{0,20} works)\b|(?:درست|رفع|تعمیر|خراب|خطا|باگ)"
_IMPROVE_RE = r"\b(?:improve|enhance|upgrade|strengthen|hardening|clean ?up|moderni[sz]e)\b|بهبود|ارتقا|بهتر"


def classify_workflow(request: str, mode: str | ExecutionMode) -> Workflow:
    mode_value = mode.value if isinstance(mode, ExecutionMode) else str(mode).lower()
    text = " ".join((request or "").lower().split())
    if mode_value == "report":
        if re.search(_REVIEW_RE, text):
            return _WORKFLOWS["review"]
        return _WORKFLOWS["inspect"]
    if re.search(_PRODUCTION_RE, text):
        workflow = _WORKFLOWS["production_ready"]
        return Workflow(**{**workflow.to_dict(), "mode": mode_value})
    if re.search(_BUILD_RE, text):
        workflow = _WORKFLOWS["build_missing"]
        return Workflow(**{**workflow.to_dict(), "mode": mode_value})
    if re.search(_PERF_RE, text):
        workflow = _WORKFLOWS["improve_performance"] if mode_value == "full_engineering" and not re.search(r"\b(?:fix|repair|broken|slow page|کند)\b", text) else _WORKFLOWS["fix_performance"]
        return Workflow(**{**workflow.to_dict(), "mode": mode_value})
    if mode_value == "debug":
        workflow = _WORKFLOWS["fix_defects"]
        return Workflow(**{**workflow.to_dict(), "mode": mode_value})
    if re.search(_REVIEW_RE, text) and not re.search(_FIX_RE, text):
        workflow = _WORKFLOWS["review"]
        return Workflow(**{**workflow.to_dict(), "mode": mode_value})
    if re.search(r"\b(?:make sure|verify|validate|check everything|all tests|everything works)\b|(?:مطمئن|بررسی همه|تست)", text):
        workflow = _WORKFLOWS["verify_all"]
        return Workflow(**{**workflow.to_dict(), "mode": mode_value})
    if re.search(_FIX_RE, text) and re.search(r"\b(?:problems?|issues?|everything|all|broken|failing)\b|مشکلات|همه", text):
        workflow = _WORKFLOWS["fix_defects"]
        return Workflow(**{**workflow.to_dict(), "mode": mode_value})
    if re.search(_IMPROVE_RE, text):
        workflow = _WORKFLOWS["improve"]
        return Workflow(**{**workflow.to_dict(), "mode": mode_value})
    workflow = _WORKFLOWS["general"]
    return Workflow(**{**workflow.to_dict(), "mode": mode_value})


def seed_task_graph(workflow: Workflow) -> list[TaskNode]:
    """Create the live high-level task graph; concrete checks/defects are added from evidence."""
    tasks: list[TaskNode] = []

    def add(id: str, title: str, kind: str, deps: list[str], priority: int = 2, expected: str = "") -> None:
        tasks.append(TaskNode(id=id, title=title, kind=kind, depends_on=deps, priority=priority, expected_outcome=expected, status=TaskStatus.PENDING.value))

    add("discover", "Discover project technologies, files and constraints", "discovery", [], 1, "Weighted language/framework inventory, dependency traps and candidate repair defects recorded")
    add("analyze", "Analyze architecture, dependencies and static risks", "analysis", ["discover"], 2, "Evidence-backed architecture profile and findings")
    add("investigate", "Investigate applicable checks and test needs", "investigation", ["analyze"], 2, "Quality plan and behavior-oriented test needs discovered")
    add("plan", "Select the next evidence-driven action", "planning", ["investigate"], 2, "Task graph prioritized with explicit next state")
    if workflow.mode == "report":
        add("report", "Produce read-only evidence-backed report", "report", ["plan"], 2, "Findings, risks and recommendations without modifying project source")
    else:
        add("baseline", "Execute discovered native quality checks", "verification", ["plan"], 2, "Each applicable check has executed evidence or an explicit blocked/not-run result")
        add("review", "Independently review actual changes", "review", ["plan"], 2, "Diff scope, added secrets, shortcuts and post-repair drift verified")
        add("verify", "Evaluate final completion and produce report", "verification", ["baseline", "review"], 1, "PASS/FAIL/BLOCKED verdict supported by fresh evidence")
    return tasks


__all__ = ["Workflow", "classify_workflow", "seed_task_graph"]
