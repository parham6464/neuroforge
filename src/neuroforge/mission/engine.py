"""Evidence-driven, persistent mission orchestrator.

It chooses the next action from the current mission state and repository evidence.
Deterministic intelligence is the baseline; optional LLM reasoning can propose
tasks/providers but never bypasses permissions, validation or the Quality Gate.
"""

from __future__ import annotations

import dataclasses
import hashlib
import os
import re
from pathlib import Path
from typing import Any

from ..assist import RESULT_CONSISTENCY_AND_COVERAGE_REVIEW, ResultConsistencyReviewer
from ..assist.sovereignty import ASSISTANCE_MODEL, COGNITIVE_SOVEREIGNTY, cognitive_sovereignty_contract
from ..core.config import NeuroForgeConfig, load_config
from ..core.models import ExecutionMode, new_id, utc_now
from ..core.permissions import PermissionManager
from ..identity.policy import EvidenceLedger
from ..identity.reporting import (
    ROLE_CONTRACTS,
    EngineeringReport,
    build_major_findings,
)
from ..intelligence.architecture import ArchitectureDetector
from ..intelligence.codebase import CodebaseIndex
from ..repair.engine import RepairEngine
from ..repair.models import RepairDiagnostic, RepairRequest
from ..testing.dependencies import DependencyScanner
from ..testing.providers import DynamicQualityGate, QualityPlan
from ..testing.security import SecurityScanner
from ..testing.test_intelligence import TestQualityAssessor
from ..testing.test_planning import TestPlanner
from ..universal.dependencies import inventory_dependencies
from ..universal.discovery import discover_inventory
from ..workspace import IGNORED_DIRS
from .models import Mission, TaskGraph, TaskNode, TaskStatus
from .states import TERMINAL_STATES, MissionState, MissionStateMachine
from .store import MissionStore
from .workflows import classify_workflow

_TEXT_EXT = {".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".json", ".yaml", ".yml", ".toml", ".md", ".txt", ".html", ".css", ".scss", ".xml", ".ini", ".sql", ".dart", ".php", ".rb", ".go", ".rs", ".java", ".kt", ".cs", ".c", ".h", ".cpp", ".hpp", ".swift", ".sh", ".ps1"}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def project_fingerprint(root: Path, *, max_files: int = 5000) -> str:
    """Cheap source/config fingerprint used to detect repository drift on resume."""
    digest = hashlib.sha256()
    count = 0
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and d not in {".git", ".hg", ".svn", ".tox", ".nox", "node_modules", "target", ".dart_tool", ".gradle"})
        for name in sorted(names):
            path = Path(current) / name
            if path.suffix.lower() not in _TEXT_EXT and name not in {"Dockerfile", "Makefile", "Gemfile", "CMakeLists.txt"}:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            rel = path.relative_to(root).as_posix()
            digest.update(rel.encode("utf-8", "replace"))
            digest.update(f":{stat.st_size}:{stat.st_mtime_ns}\n".encode())
            count += 1
            if count >= max_files:
                return digest.hexdigest()
    return digest.hexdigest()


def scan_bom_files(root: Path, *, max_files: int = 5000) -> list[str]:
    found: list[str] = []
    count = 0
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and d not in {".git", ".hg", ".svn", "node_modules", "target", ".dart_tool", ".gradle", "vendor"})
        for name in sorted(names):
            path = Path(current) / name
            if path.suffix.lower() not in _TEXT_EXT:
                continue
            count += 1
            if count >= max_files:
                return found
            try:
                with path.open("rb") as handle:
                    head = handle.read(3)
                if head == b"\xef\xbb\xbf":
                    found.append(path.relative_to(root).as_posix())
            except OSError:
                continue
    return found


class MissionOrchestrator:
    def __init__(
        self,
        project_root: str | Path | None = None,
        *,
        config: NeuroForgeConfig | None = None,
        max_steps: int = 32,
        max_repairs: int = 4,
        gate: DynamicQualityGate | None = None,
        planner: TestPlanner | None = None,
        transport: Any = None,
    ) -> None:
        self.config = config or load_config(project_root)
        self.config.ensure_state_dirs()
        self.root = self.config.project_root
        self.store = MissionStore(self.config.state_dir)
        self.gate = gate or DynamicQualityGate()
        self.planner = planner or TestPlanner()
        self.transport = transport
        self.max_steps = max(1, min(int(max_steps), 60))
        self.max_repairs = max(0, min(int(max_repairs), 12))
        self._permissions: PermissionManager | None = None
        self._repair_engine: RepairEngine | None = None
        self._index: CodebaseIndex | None = None

    # ------------------------------------------------------------------ lifecycle
    def _bind_mode(self, mission: Mission) -> None:
        self._permissions = PermissionManager(
            allow_local_writes=self.config.allow_local_writes,
            allow_network=self.config.allow_network,
            read_only=mission.mode == ExecutionMode.REPORT.value,
        )
        self._repair_engine = None

    @property
    def permissions(self) -> PermissionManager:
        if self._permissions is None:
            self._permissions = PermissionManager(allow_local_writes=self.config.allow_local_writes, allow_network=self.config.allow_network)
        return self._permissions

    @property
    def repair_engine(self) -> RepairEngine:
        if self._repair_engine is None:
            if self.permissions.read_only:
                raise PermissionError("repair engine is unavailable in Report Mode")
            self._repair_engine = RepairEngine(self.root, permissions=self.permissions, state_dir=self.config.state_dir, protected_patterns=self.config.protected_paths)
        return self._repair_engine

    def _event(self, mission: Mission, kind: str, **fields: Any) -> None:
        self.store.append_event(mission.id, {"event": kind, "state": mission.state, **fields})

    def _save(self, mission: Mission) -> None:
        mission.revision += 1
        self.store.save(mission)

    def _transition(self, mission: Mission, target: MissionState, reason: str = "") -> None:
        machine = MissionStateMachine(mission.state, mission.state_history)
        machine.transition(target, reason)
        mission.state = machine.state.value
        mission.state_history = [record.to_dict() for record in machine.history]
        self._save(mission)
        self._event(mission, "state.transition", to=target.value, reason=reason)

    def _mark(self, graph: TaskGraph, task_id: str, status: TaskStatus | str, **changes: Any) -> TaskNode | None:
        if graph.get(task_id) is None:
            return None
        return graph.revise(task_id, status=TaskStatus(status).value, **changes)

    def start(self, request: str, *, mode: str | None = None, answers: dict[str, str] | None = None) -> Mission:
        from ..deo import DeepEngineeringOrchestrator
        from ..harness import InteractiveHarness

        plan = DeepEngineeringOrchestrator(self.root, config=self.config).plan(request, mode=mode, context={"answers": dict(answers or {})})
        mode_value = plan.mode
        workflow = classify_workflow(request, mode_value)
        workflow.mode = mode_value
        mission = Mission(request=request, mode=mode_value, workflow=workflow.to_dict(), max_steps=self.max_steps, max_repairs=self.max_repairs)
        mission.deo_plan = plan.to_dict()
        mission.task_graph = TaskGraph.from_dict(plan.task_graph.to_dict())
        mission.active_agents = [item["role"] for item in plan.agents]
        mission.decisions = list(plan.decisions)
        mission.capability_plan = dict(plan.capability_plan)
        mission.research_plan = dict(plan.research_plan)
        mission.context_answers = dict(answers or {})
        mission.repo_fingerprint = project_fingerprint(self.root)
        self._bind_mode(mission)
        harness = InteractiveHarness(self.root, state_dir=self.config.state_dir, transport=self.transport)
        harness.set_context(
            mission.id,
            objective=request,
            pending_tasks=[t.id for t in mission.task_graph.tasks.values() if t.status == TaskStatus.PENDING.value],
            evidence=["Deep Engineering plan created"],
        )
        ledger = harness.ledger(mission.id)
        for decision in plan.decisions:
            source = decision.get("source") if decision.get("source") in {"USER_EXPLICIT", "USER_CLARIFIED", "REPOSITORY_EVIDENCE", "TEST_EVIDENCE", "TOOL_EVIDENCE", "ENGINEERING_INFERENCE", "TEMPORARY_ASSUMPTION"} else "ENGINEERING_INFERENCE"
            if not any(d.get("statement") == decision.get("statement") for d in ledger.decisions()):
                ledger.record_decision(decision_type=decision.get("decision_type", "assumption"), statement=str(decision.get("statement") or ""), source=source, evidence=list(decision.get("evidence") or []))
        if plan.needs_human_input:
            for question in plan.questions:
                harness.create_question(mission.id, question)
                if getattr(self.transport, "can_ask", False):
                    harness.ask(mission.id, question)
            if harness.pending(mission.id):
                mission.interaction = harness.snapshot(mission.id)
                mission.decisions = ledger.decisions()
                mission.outcome = "waiting_for_user"
                mission.outcome_reason = f"Waiting for answers to {len(mission.interaction.get('pending_questions', []))} required question(s); no source changes were made."
                self._save(mission)
                self._event(mission, "mission.created", workflow=workflow.id, mode=mode_value, waiting_for_user=True)
                harness.bus(mission.id).emit("MISSION_SUSPENDED", {"reason": mission.outcome_reason, "pending_questions": [q["id"] for q in mission.interaction.get("pending_questions", [])]}, mission_id=mission.id)
                self._transition(mission, MissionState.BLOCKED, mission.outcome_reason)
                return mission
            still_waiting, _ = self._apply_harness_answers(mission, harness)
            if still_waiting:
                mission.outcome = "waiting_for_user"
                mission.outcome_reason = "Waiting for remaining required question(s); no source changes were made."
                self._save(mission)
                self._transition(mission, MissionState.BLOCKED, mission.outcome_reason)
                return mission
            mode_value = mission.mode
            workflow = classify_workflow(request, mode_value)
            workflow.mode = mode_value
            mission.workflow = workflow.to_dict()
            self._bind_mode(mission)
            self._save(mission)
        self._save(mission)
        self._event(mission, "mission.created", workflow=workflow.id, mode=mode_value, intent={**plan.intent.to_dict()})
        self._transition(mission, MissionState.DISCOVERING, f"workflow={workflow.id}; DEO plan {plan.plan_id}")
        return self._drive(mission)

    def _apply_harness_answers(self, mission: Mission, harness: Any) -> tuple[bool, dict[str, Any] | None]:
        """Return (still_waiting, new_plan_dict). Reads only persisted answers; never invents one."""
        from ..deo import DeepEngineeringOrchestrator

        pending = harness.pending(mission.id)
        if pending:
            mission.interaction = harness.snapshot(mission.id)
            return True, None
        answers = dict(mission.context_answers)
        for question in harness.ledger(mission.id).questions():
            if question.get("status") == "answered" and question.get("answer") is not None:
                answers[str(question["id"])] = str(question["answer"])
        mission.context_answers = answers
        plan = DeepEngineeringOrchestrator(self.root, config=self.config).plan(mission.request, mode=mission.mode, context={"answers": answers})
        if plan.needs_human_input:
            for question in plan.questions:
                harness.create_question(mission.id, question)
            mission.deo_plan = plan.to_dict()
            mission.interaction = harness.snapshot(mission.id)
            return bool(harness.pending(mission.id)), plan.to_dict()
        mission.deo_plan = plan.to_dict()
        mission.task_graph = TaskGraph.from_dict(plan.task_graph.to_dict())
        mission.active_agents = [item["role"] for item in plan.agents]
        mission.capability_plan = dict(plan.capability_plan)
        mission.research_plan = dict(plan.research_plan)
        mission.decisions = harness.ledger(mission.id).decisions()
        mission.interaction = harness.snapshot(mission.id)
        return False, plan.to_dict()

    def resume(self, mission_id: str | None = None) -> Mission:
        from ..harness import InteractiveHarness

        mission = self.store.load(mission_id) if mission_id else self.store.latest(resumable_only=True)
        if mission.is_terminal:
            return mission
        self._bind_mode(mission)
        harness = InteractiveHarness(self.root, state_dir=self.config.state_dir, transport=self.transport)
        if mission.outcome == "waiting_for_user":
            still_waiting, _ = self._apply_harness_answers(mission, harness)
            if still_waiting:
                return mission
            mission.outcome = ""
            mission.outcome_reason = ""
            harness.bus(mission.id).emit("MISSION_RESUMED", {"answers": mission.context_answers}, mission_id=mission.id)
            harness.set_context(mission.id, objective=mission.request, pending_tasks=[t.id for t in mission.task_graph.tasks.values() if t.status == TaskStatus.PENDING.value], evidence=["User answers applied; mission replanned from persisted state"])
        # A resume is a fresh bounded execution window; prior step history stays persisted.
        mission.max_steps = self.max_steps
        mission.max_repairs = max(mission.max_repairs, self.max_repairs)
        mission.steps_executed = 0
        previous_fp = mission.repo_fingerprint
        current_fp = project_fingerprint(self.root)
        mission.repo_changed_on_resume = bool(previous_fp and previous_fp != current_fp)
        # Resumed missions must inspect current repository, never blindly replay old actions.
        if mission.state == MissionState.BLOCKED.value:
            self._transition(mission, MissionState.DISCOVERING, "resume: re-inspect current repository")
        else:
            self._transition(mission, MissionState.DISCOVERING, "resume: refresh repository fingerprint and evidence")
        if mission.repo_changed_on_resume:
            for task in list(mission.task_graph.tasks.values()):
                if task.status == TaskStatus.PENDING.value and task.kind == "repair":
                    task.status = TaskStatus.SKIPPED.value
                    task.actual_outcome = "Invalidated by repository changes detected on resume; discovery will decide again."
                    task.evidence.append("resume fingerprint mismatch")
                elif task.id.startswith("check:") and task.status == TaskStatus.DONE.value:
                    task.status = TaskStatus.PENDING.value
                    task.verification_status = "not_run"
                    task.actual_outcome = "Stale after repository change on resume."
            for entry in mission.changes.values():
                path = self.root / entry["path"]
                entry["drifted"] = (not path.is_file()) or _sha256_file(path) != entry.get("after_sha256")
            mission.review_current = False
            mission.gate_valid = False
            mission.gate_report = None
            self._event(mission, "resume.drift", changed=True)
        else:
            self._event(mission, "resume.drift", changed=False)
        # Any partially running task returns to pending for a fresh evidence-based attempt.
        for task in mission.task_graph.tasks.values():
            if task.status == TaskStatus.IN_PROGRESS.value:
                task.status = TaskStatus.PENDING.value
        mission.outcome = ""
        mission.outcome_reason = ""
        mission.report = None
        mission.repo_fingerprint = current_fp
        self._save(mission)
        return self._drive(mission)

    # ------------------------------------------------------------------ AI-first assistance and traceability
    def _merge_consistency(self, mission: Mission, findings: list[Any]) -> None:
        existing = {(item.get("rule"), item.get("message")) for item in mission.consistency_findings}
        for finding in findings:
            data = finding.to_dict() if hasattr(finding, "to_dict") else dict(finding)
            key = (data.get("rule"), data.get("message"))
            if key not in existing:
                mission.consistency_findings.append(data)
                existing.add(key)

    def _refresh_consistency(self, mission: Mission, *, dependency_report: Any = None, test_quality: Any = None, architecture: Any = None, generated_paths: list[str] | None = None) -> None:
        reports: dict[str, Any] = {}
        if dependency_report is not None:
            reports["dependency_report"] = dependency_report
        if test_quality is not None:
            reports["test_quality"] = test_quality
        if architecture is not None:
            reports["architecture"] = architecture
        if generated_paths is not None:
            reports["generated_paths"] = generated_paths
        if not reports:
            return
        try:
            findings = ResultConsistencyReviewer().review_all(self.root, **reports)
            self._merge_consistency(mission, findings)
        except Exception as exc:  # optional assistance must never terminate the mission
            mission.actions.append({"phase": "assistance", "at": utc_now(), "summary": f"Optional consistency review unavailable: {type(exc).__name__}: {exc}", "status": "failed"})
            self._event(mission, "assistance.failed", tool=RESULT_CONSISTENCY_AND_COVERAGE_REVIEW, error=f"{type(exc).__name__}: {exc}"[:200])

    def add_ai_task(
        self,
        mission_id: str,
        *,
        title: str,
        task_id: str | None = None,
        description: str = "",
        depends_on: list[str] | None = None,
        priority: int = 2,
        kind: str = "ai_custom",
        expected_outcome: str = "",
    ) -> Mission:
        """Let the AI add its own investigation/implementation task outside the DEO task graph."""
        mission = self.store.load(mission_id)
        tid = task_id or f"ai:{new_id('task').split('-', 1)[-1]}"
        task = TaskNode(
            id=tid,
            title=title,
            kind=kind,
            description=description,
            priority=max(1, min(int(priority), 5)),
            depends_on=list(depends_on or []),
            expected_outcome=expected_outcome or title,
            objective=description or title,
            assigned_agent="AI",
            evidence_requirements=["Attach observed evidence or report NOT_RUN honestly; the AI may use any native or NeuroForge tool."],
            acceptance_criteria=[expected_outcome or title],
            metadata={"source": "AI", "decision_owner": "AI", "advisory": False},
        )
        mission.task_graph.add_task(task)
        mission.actions.append({"phase": "ai_task", "at": utc_now(), "summary": f"AI-created task: {title}", "task_id": tid, "status": "recorded"})
        self._event(mission, "ai.task_added", task_id=tid, title=title)
        if mission.report or mission.inventory:
            self._build_report(mission)
        self._save(mission)
        return mission

    def revise_ai_plan(
        self,
        mission_id: str,
        *,
        reason: str,
        changes: dict[str, Any] | None = None,
        add_tasks: list[dict[str, Any]] | None = None,
        skip_task_ids: list[str] | None = None,
        strategy: str | None = None,
    ) -> Mission:
        """Record an AI plan revision in the same mission without restarting it."""
        mission = self.store.load(mission_id)
        added_ids: list[str] = []
        for spec in add_tasks or []:
            if not isinstance(spec, dict) or not spec.get("title"):
                raise ValueError("each added task requires a title")
            tid = str(spec.get("id") or f"ai:{new_id('task').split('-', 1)[-1]}")
            if mission.task_graph.get(tid) is not None:
                added_ids.append(tid)
                continue
            title = str(spec["title"])
            mission.task_graph.add_task(
                TaskNode(
                    id=tid,
                    title=title,
                    kind=str(spec.get("kind") or "ai_custom"),
                    description=str(spec.get("description") or ""),
                    priority=max(1, min(int(spec.get("priority", 2)), 5)),
                    depends_on=list(spec.get("depends_on") or []),
                    expected_outcome=str(spec.get("expected_outcome") or title),
                    objective=str(spec.get("description") or title),
                    assigned_agent="AI",
                    metadata={"source": "AI", "decision_owner": "AI", "advisory": False},
                )
            )
            added_ids.append(tid)
        skipped: list[str] = []
        preserved_terminal: list[str] = []
        for tid in skip_task_ids or []:
            node = mission.task_graph.get(tid)
            if node is None:
                raise KeyError(f"unknown task: {tid}")
            if node.status in {TaskStatus.DONE.value, TaskStatus.FAILED.value}:
                # Never erase completed/failed outcomes: record that the AI chose not to extend them.
                preserved_terminal.append(tid)
                continue
            mission.task_graph.revise(tid, status=TaskStatus.SKIPPED.value, actual_outcome=f"Skipped by AI plan revision: {reason}")
            skipped.append(tid)
        revision = {
            "revision": len(mission.plan_revisions) + 1,
            "reason": reason,
            "strategy": strategy,
            "changes": dict(changes or {}),
            "added_task_ids": added_ids,
            "skipped_task_ids": skipped,
            "preserved_terminal_task_ids": preserved_terminal,
            "at": utc_now(),
            "decision_owner": "AI",
        }
        mission.plan_revisions.append(revision)
        override = dict((mission.deo_plan or {}).get("ai_plan_override") or {})
        override.update({"strategy": strategy, "reason": reason, "latest_revision": revision["revision"]})
        mission.deo_plan = dict(mission.deo_plan or {})
        mission.deo_plan["ai_plan_override"] = override
        mission.actions.append({"phase": "ai_plan", "at": utc_now(), "summary": f"AI revised plan: {reason[:180]}", "strategy": strategy, "status": "recorded"})
        self._event(mission, "ai.plan_revised", revision=revision["revision"], strategy=strategy, added=added_ids, skipped=skipped, preserved_terminal=preserved_terminal)
        if mission.report or mission.inventory:
            self._build_report(mission)
        self._save(mission)
        return mission

    def record_assistance_decision(
        self,
        mission_id: str,
        *,
        claim: str,
        decision: str,
        rationale: str,
        evidence: list[str] | None = None,
    ) -> Mission:
        """Record AI judgment (accept, reject, challenge or adapt) about optional assistance."""
        mission = self.store.load(mission_id)
        entry = {
            "id": new_id("asst"),
            "claim": claim,
            "decision": decision.strip().upper(),
            "rationale": rationale,
            "evidence": list(evidence or []),
            "source": "AI_JUDGMENT",
            "decision_owner": "AI",
            "recorded_at": utc_now(),
        }
        mission.assistance_decisions.append(entry)
        mission.actions.append({"phase": "assistance_decision", "at": utc_now(), "summary": f"AI {entry['decision']} assistance claim: {claim[:160]}", "status": "recorded"})
        self._event(mission, "assistance.decision_recorded", decision=entry["decision"], claim=claim[:200])
        if mission.report or mission.inventory:
            self._build_report(mission)
        self._save(mission)
        return mission

    @staticmethod
    def _provenance_for(origin: str) -> str:
        mapping = {
            "HOST_OBSERVED": "OBSERVED_VIA_HOST",
            "OBSERVED_VIA_HOST": "OBSERVED_VIA_HOST",
            "AI_REPORTED": "REPORTED_BY_AI_NOT_INDEPENDENTLY_OBSERVED",
            "AI_REPORTED_UNVERIFIED": "REPORTED_BY_AI_NOT_INDEPENDENTLY_OBSERVED",
            "NOT_PERFORMED": "NOT_PERFORMED",
            "NEUROFORGE_RECORDED": "RECORDED_IN_NEUROFORGE",
        }
        return mapping.get(origin, "REPORTED_BY_AI_NOT_INDEPENDENTLY_OBSERVED")

    def ingest_external_evidence(self, mission_id: str, *, actions: list[dict[str, Any]], source: str = "ai_host") -> Mission:
        """Optionally reconcile independent AI/host actions with mission evidence without mandatory routing."""
        mission = self.store.load(mission_id)
        for action in actions or []:
            if not isinstance(action, dict):
                raise ValueError("external actions must be objects")
            origin = str(action.get("origin") or "AI_REPORTED").strip().upper()
            mission.external_evidence.append(
                {
                    "id": new_id("ext"),
                    "title": str(action.get("title") or action.get("action") or "Independent action"),
                    "tool": str(action.get("tool") or ""),
                    "status": str(action.get("status") or "recorded"),
                    "summary": str(action.get("summary") or ""),
                    "evidence": [str(item) for item in (action.get("evidence") or [])],
                    "origin": origin,
                    "provenance": self._provenance_for(origin),
                    "source": source,
                    "recorded_at": utc_now(),
                    "observed_by_neuroforge": origin == "NEUROFORGE_RECORDED",
                }
            )
        mission.actions.append({"phase": "evidence_ingestion", "at": utc_now(), "summary": f"Reconciled {len(actions or [])} independent action(s) from {source}", "status": "recorded"})
        self._event(mission, "evidence.ingested", source=source, count=len(actions or []))
        if mission.report or mission.inventory:
            self._build_report(mission)
        self._save(mission)
        return mission

    def mission_status(self, mission_id: str | None = None) -> dict[str, Any]:
        mission = self.store.load(mission_id) if mission_id else self.store.latest()
        return {"mission": mission.to_dict(), "report": mission.report or {}, "events": self.store.events(mission.id)}

    def _drive(self, mission: Mission) -> Mission:
        while mission.steps_executed < mission.max_steps:
            if mission.state in {s.value for s in TERMINAL_STATES} | {MissionState.BLOCKED.value}:
                break
            state = MissionState(mission.state)
            mission.steps_executed += 1
            self._event(mission, "step.started", state=state.value, step=mission.steps_executed)
            if state == MissionState.DISCOVERING:
                self._discover(mission)
            elif state == MissionState.ANALYZING:
                self._analyze(mission)
            elif state == MissionState.INVESTIGATING:
                self._investigate(mission)
            elif state == MissionState.PLANNING:
                self._plan(mission)
            elif state == MissionState.IMPLEMENTING:
                self._implement(mission)
            elif state == MissionState.TESTING:
                self._test(mission)
            elif state == MissionState.REVIEWING:
                self._review(mission)
            elif state == MissionState.REPAIRING:
                self._repair(mission)
            elif state == MissionState.VERIFYING:
                if mission.state == MissionState.VERIFYING.value:
                    self._verify(mission)
            self._save(mission)
        if mission.state not in {s.value for s in TERMINAL_STATES} | {MissionState.BLOCKED.value}:
            mission.outcome = "blocked"
            mission.outcome_reason = f"Step budget exhausted after {mission.steps_executed} steps; unresolved work remains."
            if MissionStateMachine(mission.state).can_transition(MissionState.BLOCKED):
                self._build_report(mission)
                self._transition(mission, MissionState.BLOCKED, mission.outcome_reason)
        return mission

    # ------------------------------------------------------------------ actions
    def _discover(self, mission: Mission) -> None:
        previous_fp = mission.repo_fingerprint
        current_fp = project_fingerprint(self.root)
        if previous_fp and previous_fp != current_fp and mission.steps_executed > 1:
            mission.repo_changed_on_resume = True
            mission.gate_valid = False
            mission.review_current = False
            mission.gate_report = None
        mission.repo_fingerprint = current_fp
        inv = discover_inventory(self.root)
        index = CodebaseIndex(self.root, state_dir=self.config.state_dir, max_files=self.config.max_index_files, max_bytes=self.config.max_file_bytes, extra_ignore=self.config.extra_ignore)
        index.build(force=False)
        self._index = index
        architecture = ArchitectureDetector().detect(index)
        dep_report = inventory_dependencies(self.root)
        test_plan = self.planner.plan(index, request=mission.request)
        inv_dict = inv.to_dict()
        inv_dict["architecture"] = architecture.to_dict()
        inv_dict["dependency_report"] = dep_report.to_dict()
        mission.inventory = inv_dict
        mission.test_plan = test_plan.to_dict()

        # Optional assistance: consistency review of suspicious/incomplete tool results.
        self._refresh_consistency(mission, architecture=mission.inventory.get("architecture", {}))
        try:
            dep_scan = DependencyScanner().scan(self.root, online=False)
            mission.inventory["dependency_scan"] = dep_scan.to_dict()
            self._refresh_consistency(mission, dependency_report=dep_scan)
        except Exception as exc:  # optional tool failure must not terminate discovery
            mission.actions.append({"phase": "assistance", "at": utc_now(), "summary": f"Dependency scan unavailable: {type(exc).__name__}: {exc}", "status": "failed"})
            self._event(mission, "assistance.failed", tool="dependency_scan", error=f"{type(exc).__name__}: {exc}"[:200])
        try:
            test_quality = TestQualityAssessor().analyze(self.root)
            mission.inventory["test_quality"] = test_quality.to_dict()
            self._refresh_consistency(mission, test_quality=test_quality)
        except Exception as exc:
            mission.actions.append({"phase": "assistance", "at": utc_now(), "summary": f"Test-quality review unavailable: {type(exc).__name__}: {exc}", "status": "failed"})
            self._event(mission, "assistance.failed", tool="test_quality", error=f"{type(exc).__name__}: {exc}"[:200])
        if mission.consistency_findings:
            self._event(mission, "assistance.reminders", count=len(mission.consistency_findings), rules=[item.get("rule") for item in mission.consistency_findings[:8]])

        # Findings discovered from evidence, deduplicated.
        def add_finding(title: str, severity: str, category: str, message: str, *, file: str | None = None, evidence: list[str] | None = None, blocks: bool = False) -> None:
            key = (title, file, category)
            if any((f.get("title"), f.get("file"), f.get("category")) == key for f in mission.findings):
                return
            mission.findings.append({"title": title, "severity": severity, "category": category, "message": message, "file": file, "evidence": evidence or [], "blocks_completion": blocks})

        for conflict in dep_report.conflicts:
            add_finding(f"Dependency version conflict: {conflict.name}", "high", "dependency", conflict.reason, evidence=[str(v) for v in conflict.values[:4]], blocks=True)
        for invalid in dep_report.invalid_manifests:
            add_finding(f"Malformed manifest: {invalid['manifest']}", "medium", "dependency", invalid["error"], file=invalid["manifest"])
        for note in inv.notes:
            if "partial" in note.lower() or "limit reached" in note.lower():
                add_finding("Discovery coverage is partial", "medium", "coverage", note)

        # Explicit offline advisory evidence (same shape as structured OSV adapters supply).
        advisory_file = self.root / "advisory.json"
        if advisory_file.is_file():
            try:
                import json

                advisories = json.loads(advisory_file.read_text(encoding="utf-8"))
                if isinstance(advisories, dict):
                    advisories = advisories.get("advisories", [advisories])
                for advisory in advisories if isinstance(advisories, list) else []:
                    if not isinstance(advisory, dict):
                        continue
                    package = str(advisory.get("package") or "").strip()
                    fixed_version = str(advisory.get("fixed_version") or "").strip()
                    manifest = str(advisory.get("manifest") or "requirements.txt").replace("\\", "/")
                    if not package or not fixed_version:
                        continue
                    title = f"Known vulnerable dependency: {package}"
                    add_finding(title, "high", "dependency", f"Offline advisory {advisory.get('id', 'local')} reports {package} vulnerable; fixed version {fixed_version} is named.", file=manifest, evidence=[str(advisory.get("id") or "advisory.json"), f"fixed_version={fixed_version}"], blocks=True)
                    tid = f"dependency:pin:{package}"
                    mission.task_graph.add_or_get(TaskNode(id=tid, title=f"Update vulnerable dependency {package} to {fixed_version}", kind="repair", depends_on=["discover"], priority=1, risk="low", expected_outcome="Advisory-fixed version pin changes within the same major and regression tests pass", metadata={"category": "dependency", "package": package, "fixed_version": fixed_version, "target_files": [manifest], "source": "offline_advisory", "description": f"Update the pinned dependency {package} to the advisory-fixed version {fixed_version} in {manifest}, keeping compatibility covered by tests."}))
            except (OSError, ValueError) as exc:
                add_finding("Malformed local advisory evidence", "medium", "dependency", f"advisory.json could not be parsed: {type(exc).__name__}")

        bom_files = scan_bom_files(self.root)
        for rel in bom_files:
            add_finding(f"UTF-8 BOM detected: {rel}", "medium", "encoding", "A redundant UTF-8 BOM can break parsers and tooling that expect plain UTF-8.", file=rel, evidence=[f"first bytes of {rel}: EF BB BF"], blocks=False)
            self._mark(mission.task_graph, mission.task_graph.add_or_get(TaskNode(id=f"encoding:bom:{rel}", title=f"Remove UTF-8 BOM from {rel}", kind="repair", depends_on=["discover"], priority=1, risk="low", expected_outcome="Valid UTF-8 without BOM and unchanged behavior", metadata={"category": "encoding", "file": rel, "source": "discovery", "description": f"Fix UTF-8 BOM in {rel}"})).id, TaskStatus.PENDING)
        evidence_line = f"inventory: primary={inv.primary_language}; polyglot={inv.is_polyglot}; components={len(inv.components)}; languages={len(inv.languages)}; deps={dep_report.to_dict()['total']}"
        self._mark(mission.task_graph, "discover", TaskStatus.DONE, verification_status="passed" if not bom_files and not dep_report.conflicts else "findings", actual_outcome=evidence_line + f"; bom_files={len(bom_files)}; conflicts={len(dep_report.conflicts)}", evidence=[evidence_line, *detect_note_list(inv)])
        mission.actions.append({"phase": "discovery", "at": utc_now(), "summary": evidence_line, "fingerprint_changed": bool(previous_fp and previous_fp != current_fp)})
        mission.evidence.append({"kind": "discovery", "name": "universal technology inventory", "status": "passed", "actual": evidence_line, "details": {"primary_language": inv.primary_language, "is_polyglot": inv.is_polyglot, "frameworks": [f.name for f in inv.frameworks], "bom_files": bom_files}})
        self._event(mission, "discovery.completed", primary=inv.primary_language, polyglot=inv.is_polyglot, frameworks=[f.name for f in inv.frameworks], checks=len(inv.tools), bom_files=bom_files)
        self._transition(mission, MissionState.ANALYZING, "technology inventory and defects discovered")

    def _analyze(self, mission: Mission) -> None:
        inv = mission.inventory
        existing = {(f.get("title"), f.get("file"), f.get("category")) for f in mission.findings}
        findings = SecurityScanner().scan_files(self.root)
        for finding in findings:
            key = (finding.title, finding.file, finding.category)
            if key in existing:
                continue
            existing.add(key)
            mission.findings.append({**finding.to_dict(), "blocks_completion": bool(finding.blocks_completion or finding.severity in {"high", "critical"})})
        # Architecture context and impact hints from the real index.
        arch = inv.get("architecture", {})
        architecture_line = f"style={arch.get('architecture_style', 'unknown')}; frameworks={', '.join(arch.get('frameworks', [])) or 'none'}; languages={', '.join(item['language'] for item in inv.get('languages', [])[:5])}"
        self._mark(mission.task_graph, "analyze", TaskStatus.DONE, verification_status="passed" if not any(f.get("severity") in {"high", "critical"} for f in mission.findings) else "findings", actual_outcome=f"{architecture_line}; static findings={len(findings)}", evidence=[architecture_line])
        mission.actions.append({"phase": "analysis", "at": utc_now(), "summary": architecture_line, "finding_count": len(mission.findings)})
        self._transition(mission, MissionState.INVESTIGATING, "architecture analyzed and static findings recorded")

    def _build_plan(self, inv_dict: dict[str, Any] | None = None) -> QualityPlan:
        # Always discover from live files/tools; inventory only supplies context.
        plan = self.gate.discover(self.root, custom_checks=self.config.custom_checks)
        return plan

    def _investigate(self, mission: Mission) -> None:
        inv = discover_inventory(self.root)
        plan = self.gate.discover(self.root, inventory=inv, custom_checks=self.config.custom_checks)
        # Production-readiness makes external dependency audit required; it remains NEEDS_EXTERNAL_VERIFICATION if unavailable.
        workflow = mission.workflow or {}
        if workflow.get("production_checks"):
            plan.checks = [dataclasses.replace(c, required=True) if c.kind == "dependency_audit" else c for c in plan.checks]
        mission.quality_plan = plan.to_dict()
        if mission.mode != ExecutionMode.REPORT.value:
            for check in plan.checks:
                tid = f"check:{check.id}"
                if mission.task_graph.get(tid) is None:
                    mission.task_graph.add_or_get(TaskNode(id=tid, title=check.name, kind="verification", depends_on=["baseline"], priority=2 if check.required else 4, risk="low", expected_outcome=check.description or check.name, metadata={"check_id": check.id, "required": check.required, "ecosystem": check.ecosystem, "check_kind": check.kind}))
        test_needs = mission.test_plan.get("needs", [])
        summary = f"{len(plan.checks)} native check(s) discovered; {len(test_needs)} behavior-oriented test need(s) identified; inventory components={len(inv.components)}"
        # Optional capability acquisition: only in missions that may write local state; Report Mode must not
        # install generated adapters/configuration just to produce a read-only report.
        cap_plan = dict(mission.capability_plan or {})
        if cap_plan.get("gaps"):
            results = list(cap_plan.get("acquisition_results") or [])
            if mission.mode == ExecutionMode.REPORT.value:
                for gap_dict in cap_plan.get("gaps", []):
                    gap_id = str(gap_dict.get("gap_id") or "")
                    results.append({"gap_id": gap_id, "status": "not_attempted_report_mode", "summary": "Report Mode is read-only; capability acquisition is optional and was not executed. The AI may use native tools or alternative methods."})
                cap_plan["acquisition_results"] = results
                mission.capability_plan = cap_plan
            else:
                from ..capabilities import CapabilityAcquisitionEngine, CapabilityGap

                acquisition = CapabilityAcquisitionEngine(self.root, state_dir=self.config.state_dir)
                for gap_dict in cap_plan.get("gaps", []):
                    gap_id = str(gap_dict.get("gap_id") or "")
                    if gap_id not in {"parser.toml", "parser.yaml"}:
                        continue
                    try:
                        run = acquisition.acquire(CapabilityGap.from_dict(gap_dict), approve=True, activate=True)
                        results.append({"gap_id": gap_id, "acquisition_id": run.acquisition_id, "status": run.status, "summary": run.summary})
                        mission.evidence.append({"kind": "capability", "name": f"Capability acquisition: {gap_id}", "status": "passed" if run.status in {"active", "verified"} else "blocked", "actual": run.summary, "details": {"acquisition_id": run.acquisition_id, "status": run.status, "lifecycle": run.lifecycle}})
                        self._event(mission, "capability.acquisition", gap_id=gap_id, status=run.status, acquisition_id=run.acquisition_id)
                    except Exception as exc:
                        results.append({"gap_id": gap_id, "status": "failed", "summary": f"{type(exc).__name__}: {exc}"})
                cap_plan["acquisition_results"] = results
                mission.capability_plan = cap_plan
                generated_root = self.config.state_dir / "capabilities" / "installed"
                if generated_root.is_dir():
                    generated_paths: list[str] = []
                    for generated in generated_root.rglob("*.py"):
                        try:
                            generated_paths.append(generated.resolve().relative_to(self.root).as_posix())
                        except ValueError:
                            continue
                    if generated_paths:
                        self._refresh_consistency(mission, generated_paths=generated_paths)
        for task in mission.task_graph.tasks.values():
            if task.kind == "research" and task.status == TaskStatus.PENDING.value:
                research = mission.research_plan or {}
                note = "Research plan created but external providers/network were not executed in this mission; status NOT_RUN (use `neuroforge research deep --online` or a configured provider)."
                mission.task_graph.revise(task.id, status=TaskStatus.DONE.value, verification_status="not_run", actual_outcome=note, evidence=[f"research_profile={research.get('profile')}", "no external sources inspected inside mission run"])
                mission.findings.append({"title": "Deep external research not executed", "severity": "medium", "category": "research", "message": note, "file": None, "evidence": [f"profile={research.get('profile')}"], "blocks_completion": False})
            elif task.kind == "capability" and task.status == TaskStatus.PENDING.value:
                mission.task_graph.revise(task.id, status=TaskStatus.DONE.value, verification_status="passed", actual_outcome="Capability plan evaluated; see capability_plan.acquisition_results.", evidence=["DEO capability planning"])
        self._mark(mission.task_graph, "investigate", TaskStatus.DONE, actual_outcome=summary, evidence=[summary, *[f"check: {c.id} ({'required' if c.required else 'optional'})" for c in plan.checks[:8]]])
        mission.actions.append({"phase": "investigation", "at": utc_now(), "summary": summary, "checks": [c.id for c in plan.checks]})
        self._event(mission, "quality.plan", checks=[c.to_dict() for c in plan.checks], notes=plan.notes)
        self._transition(mission, MissionState.PLANNING, "applicable checks and test needs identified")

    def _plan(self, mission: Mission) -> None:
        self._mark(mission.task_graph, "plan", TaskStatus.DONE, actual_outcome="Next action selected from pending evidence-driven tasks.", evidence=[f"ready={','.join(t.id for t in mission.task_graph.ready_tasks()[:8])}"])
        if mission.mode == ExecutionMode.REPORT.value:
            self._transition(mission, MissionState.VERIFYING, "report mode: no check execution or modification")
            return
        if mission.task_graph.pending({"repair"}):
            self._transition(mission, MissionState.IMPLEMENTING, "concrete repair task(s) discovered; implement before validation")
        else:
            self._transition(mission, MissionState.TESTING, "no pending repair task; execute discovered checks")

    def _test(self, mission: Mission) -> None:
        inv = discover_inventory(self.root)
        plan = self.gate.discover(self.root, inventory=inv, custom_checks=self.config.custom_checks)
        workflow = mission.workflow or {}
        if workflow.get("production_checks"):
            plan.checks = [dataclasses.replace(c, required=True) if c.kind == "dependency_audit" else c for c in plan.checks]
        mission.quality_plan = plan.to_dict()
        report = self.gate.run(plan, self.root, permissions=self.permissions, allow_network=self.config.allow_network)
        mission.gate_report = report.to_dict()
        mission.gate_valid = True
        mission.evidence.extend(ev.to_dict() for ev in report.evidence)
        self._mark(mission.task_graph, "baseline", TaskStatus.DONE, verification_status={"PASS": "passed", "FAIL": "failed", "BLOCKED": "blocked", "INCOMPLETE": "not_run"}.get(report.verdict, "not_run"), actual_outcome=report.summary, evidence=[f"{c.name}: {c.status} — {c.actual}" for c in report.checks[:12]] + report.notes)
        # Record each executed check as a task with verification separate from execution status.
        for check in report.checks:
            tid = f"check:{check.id}"
            node = mission.task_graph.get(tid)
            if node is None:
                node = mission.task_graph.add_task(TaskNode(id=tid, title=check.name, kind="verification", depends_on=["baseline"], priority=2, metadata={"check_id": check.id, "required": check.required, "check_kind": check.kind}), allow_missing_dependencies=True) if tid not in mission.task_graph.tasks else mission.task_graph.get(tid)
            assert node is not None
            mission.task_graph.revise(tid, status=TaskStatus.DONE.value, verification_status=check.status, actual_outcome=check.actual, evidence=[check.classification, *([check.recommendation] if check.recommendation else [])], metadata={"check_id": check.id, "required": check.required, "check_kind": check.kind, "ecosystem": check.ecosystem})
            # Findings for failed/blocked required checks only.
            if check.required and check.status not in {"passed", "not_applicable"}:
                key = (f"Required check not satisfied: {check.name}", None, check.kind)
                if not any((f.get("title"), f.get("file"), f.get("category")) == key for f in mission.findings):
                    severity = "high" if check.status == "failed" else "medium"
                    mission.findings.append({"title": key[0], "severity": severity, "category": check.kind, "message": f"{check.actual}. {check.recommendation}".strip(), "file": None, "evidence": [check.id, check.actual], "blocks_completion": True})
            if check.required and check.status == "failed" and mission.repair_attempts < mission.max_repairs:
                pending = [t for t in mission.task_graph.tasks.values() if t.kind == "repair" and t.status == TaskStatus.PENDING.value and t.metadata.get("check_id") == check.id and t.metadata.get("source") != "discovery"]
                if not pending:
                    fid = f"fix:{check.id}:r{mission.task_graph.revision}"
                    mission.task_graph.add_or_get(TaskNode(id=fid, title=f"Repair failed check: {check.name}", kind="repair", depends_on=[tid], priority=1, risk="low", expected_outcome="Targeted repair passes its check and broader regression validation", metadata={"check_id": check.id, "category": "lint" if check.kind in {"lint", "format", "typecheck"} else "tests" if check.kind == "tests" else "generic", "source": "quality_gate"}))
            elif check.status == "passed":
                # Fresh passing evidence resolves the earlier failure finding for this check.
                resolved_title = f"Required check not satisfied: {check.name}"
                mission.findings = [f for f in mission.findings if not (f.get("title") == resolved_title and f.get("category") == check.kind)]
                for task in mission.task_graph.tasks.values():
                    if task.kind == "repair" and task.metadata.get("check_id") == check.id:
                        if task.status == TaskStatus.PENDING.value:
                            mission.task_graph.revise(task.id, status=TaskStatus.SKIPPED.value, actual_outcome="Check now passes on fresh execution; pending repair is obsolete.", evidence=["superseded by fresh evidence"])
                        elif task.status == TaskStatus.DONE.value:
                            mission.task_graph.revise(task.id, verification_status="passed", evidence=[*task.evidence[:3], "fresh check passed after repair"])
                for task in mission.task_graph.tasks.values():
                    if task.kind == "repair" and task.status == TaskStatus.DONE.value and task.metadata.get("category") == "encoding" and task.metadata.get("file"):
                        mission.task_graph.revise(task.id, verification_status="passed", evidence=[*task.evidence[:3], "regression run passed after BOM removal"])
                        bom_title = f"UTF-8 BOM detected: {task.metadata.get('file')}"
                        mission.findings = [f for f in mission.findings if f.get("title") != bom_title]
        self._event(mission, "quality.executed", verdict=report.verdict, checks=[{"id": c.id, "status": c.status, "classification": c.classification} for c in report.checks])
        pending_repairs = [t for t in mission.task_graph.pending({"repair"}) if mission.repair_attempts < mission.max_repairs]
        if pending_repairs:
            self._transition(mission, MissionState.REPAIRING, f"{len(pending_repairs)} evidence-backed repair task(s) pending")
        elif mission.changes and not mission.review_current:
            self._transition(mission, MissionState.REVIEWING, "changed files require independent review")
        else:
            self._transition(mission, MissionState.VERIFYING, f"quality gate verdict={report.verdict}")

    def _implement(self, mission: Mission) -> None:
        attempted = 0
        while mission.repair_attempts < mission.max_repairs and attempted < 2:
            pending = mission.task_graph.pending({"repair"})
            if not pending:
                break
            task = pending[0]
            self._mark(mission.task_graph, task.id, TaskStatus.IN_PROGRESS, actual_outcome="Repair attempt in progress")
            self._execute_repair_task(mission, task)
            attempted += 1
            if task.status != TaskStatus.DONE.value:
                break
        mission.gate_valid = False
        mission.review_current = False
        self._transition(mission, MissionState.TESTING, "discovered repair tasks handled; execute verification")

    def _repair(self, mission: Mission) -> None:
        pending = mission.task_graph.pending({"repair"})
        if not pending or mission.repair_attempts >= mission.max_repairs:
            for task in pending:
                mission.task_graph.revise(task.id, status=TaskStatus.BLOCKED.value, actual_outcome="Repair budget exhausted; defect remains unresolved.", evidence=["bounded repair budget"])
            if mission.changes and not mission.review_current:
                self._transition(mission, MissionState.REVIEWING, "repair budget exhausted; review existing changes")
            else:
                self._transition(mission, MissionState.VERIFYING, "no repairable pending task within budget")
            return
        task = pending[0]
        self._mark(mission.task_graph, task.id, TaskStatus.IN_PROGRESS, actual_outcome="Repair attempt in progress")
        repaired = self._execute_repair_task(mission, task)
        if repaired:
            mission.gate_valid = False
            mission.review_current = False
            self._transition(mission, MissionState.TESTING, "repair applied and validated; rerun checks for regressions")
        elif mission.changes and not mission.review_current:
            self._transition(mission, MissionState.REVIEWING, "repair candidate unavailable or failed; review existing changes")
        else:
            self._transition(mission, MissionState.VERIFYING, "repair candidate unavailable or failed validation")

    def _parse_diagnostics(self, check: dict[str, Any]) -> tuple[list[RepairDiagnostic], list[str]]:
        output = str(check.get("output_excerpt") or "")
        diagnostics: list[RepairDiagnostic] = []
        files: list[str] = []
        def normalize_file(raw_file: str) -> str:
            raw_file = raw_file.strip().replace("\\", "/")
            path = Path(raw_file)
            if path.is_absolute():
                try:
                    return path.resolve().relative_to(self.root).as_posix()
                except ValueError:
                    return raw_file
            candidate = (self.root / raw_file).resolve()
            try:
                return candidate.relative_to(self.root).as_posix()
            except ValueError:
                return raw_file.lstrip("./")

        seen_keys: set[tuple[str, int, str]] = set()
        # Ruff modern format: "F401 [*] message\n --> path.py:line:col"
        modern = re.compile(r"^([A-Z]+\d+)\s+(?:\[\*\]\s+)?(.+?)\r?\n\s*-->\s+(.+?):(\d+):(\d+)\s*$", re.MULTILINE)
        for match in modern.finditer(output):
            rel = normalize_file(match.group(3))
            code = match.group(1)
            line = int(match.group(4))
            key = (rel, line, code)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            diagnostics.append(RepairDiagnostic(source=str(check.get("ecosystem") or "check"), code=code, message=match.group(2).strip(), file=rel, line=line, column=int(match.group(5)), raw=match.group(0)))
            files.append(rel)
        # Classic format: "path.py:line:col: CODE message"
        classic = re.compile(r"^(.+?\.py):(\d+):(\d+):\s*([A-Z]+\d+)\s+(.+)$", re.MULTILINE)
        for match in classic.finditer(output):
            rel = normalize_file(match.group(1))
            code = match.group(4)
            line = int(match.group(2))
            key = (rel, line, code)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            diagnostics.append(RepairDiagnostic(source=str(check.get("ecosystem") or "check"), code=code, message=match.group(5).strip(), file=rel, line=line, column=int(match.group(3)), raw=match.group(0)))
            files.append(rel)
        return diagnostics, sorted(set(files))

    def _test_command(self, mission: Mission) -> list[str] | None:
        report = mission.gate_report or {}
        for check in report.get("checks", []):
            if check.get("kind") == "tests" and check.get("required") and check.get("command") and check.get("cwd") == ".":
                return list(check["command"])
        return None

    def _execute_repair_task(self, mission: Mission, task: TaskNode) -> bool:
        meta = task.metadata or {}
        category = str(meta.get("category") or "generic")
        diagnostics: list[RepairDiagnostic] = []
        target_files: list[str] = []
        description = str(meta.get("description") or "")
        targeted: list[list[str]] | None = None
        broader: list[list[str]] | None = None
        check: dict[str, Any] | None = None
        if category == "encoding" and meta.get("file"):
            target_files = [str(meta["file"])]
            description = description or f"Remove the UTF-8 BOM from {target_files[0]} without changing behavior."
        elif category == "dependency":
            target_files = list(meta.get("target_files") or [])
            description = description or "Update the pinned dependency to the advisory-fixed version within the same major."
            test_check = next((c for c in (mission.quality_plan or {}).get("checks", []) if c.get("kind") == "tests" and c.get("required") and c.get("cwd") == "." and c.get("command")), None)
            if test_check:
                broader = [list(test_check["command"])]
            description += " Compatibility must be demonstrated by project test evidence; do not assume it."
        elif meta.get("check_id"):
            report = mission.gate_report or {}
            check = next((c for c in report.get("checks", []) if c.get("id") == meta.get("check_id")), None)
            if check is None:
                mission.task_graph.revise(task.id, status=TaskStatus.BLOCKED.value, actual_outcome="Associated check result is missing; cannot construct a repair.", evidence=["missing check evidence"])
                mission.repair_attempts += 1
                return False
            check_kind = str(check.get("kind") or "")
            if check_kind == "tests":
                category = "broken_test"
            elif check_kind in {"lint", "format", "typecheck"}:
                category = "lint"
            else:
                category = category if category != "generic" else check_kind or "generic"
            diagnostics, target_files = self._parse_diagnostics(check)
            output = str(check.get("output_excerpt") or "")
            if category == "lint" and not diagnostics and re.search(r"\b(?:utf-?8[- ]sig|bom)\b", output, re.IGNORECASE):
                category = "encoding"
            description = f"Repair the root cause of failed check '{check.get('name')}' without disabling checks, weakening assertions or touching protected files."
            if target_files:
                spec = next((c for c in (mission.quality_plan or {}).get("checks", []) if c.get("id") == meta.get("check_id")), None)
                if spec and spec.get("cwd", ".") == "." and spec.get("command"):
                    targeted = [list(spec["command"])]
            description += " Observed diagnostics: " + "; ".join(f"{d.file}:{d.line} {d.code} {d.message}" for d in diagnostics[:5])
        else:
            description = description or f"Safely repair {task.title} without weakening checks."
        # Bounded self-correction: never repeat an identical unsuccessful action/signature.
        output_hash = hashlib.sha256(str((check or {}).get("output_excerpt") or "").encode("utf-8")).hexdigest()[:16]
        signature_source = f"{meta.get('check_id') or meta.get('file') or task.id}:{category}:{output_hash}"
        if signature_source in mission.failed_signatures:
            mission.task_graph.revise(task.id, status=TaskStatus.BLOCKED.value, verification_status="blocked", actual_outcome="Identical unsuccessful repair signature was already attempted; strategy refused to repeat it.", evidence=[f"deduplicated signature: {signature_source}"])
            self._event(mission, "repair.deduplicated", task=task.id, signature=signature_source)
            return False
        request = RepairRequest(
            category=category,
            description=description,
            defect_id=task.id,
            diagnostics=diagnostics,
            target_files=target_files,
            expected_behavior=task.expected_outcome,
            protected_files=self.config.never_touch,
            metadata=dict(meta),
        )
        result = self.repair_engine.repair(request, targeted_checks=targeted, broader_checks=broader, max_attempts=min(3, self.max_repairs))
        mission.repair_attempts += 1
        mission.actions.append({"phase": "repair", "at": utc_now(), "task_id": task.id, "result": result.to_dict()})
        if result.status == "repaired":
            for rel in result.changed_files:
                path = self.root / rel
                mission.changes[rel] = {
                    "path": rel,
                    "title": result.candidate.get("title") if result.candidate else task.title,
                    "status": "repaired",
                    "detail": result.summary,
                    "after_sha256": _sha256_file(path),
                    "review": result.review,
                    "task_id": task.id,
                    "updated_at": utc_now(),
                }
            mission.task_graph.revise(task.id, status=TaskStatus.DONE.value, verification_status="repaired_pending_regression", actual_outcome=result.summary, evidence=[result.summary, *[f"changed: {f}" for f in result.changed_files], "independent diff review approved"])
            mission.review_current = False
            mission.gate_valid = False
            if category == "dependency" and meta.get("package"):
                resolved_prefix = f"Known vulnerable dependency: {meta['package']}"
                mission.findings = [f for f in mission.findings if f.get("title") != resolved_prefix]
            mission.evidence.append({"kind": "repair", "name": result.candidate.get("title") if result.candidate else task.title, "status": "passed", "actual": result.summary, "details": {"changed_files": result.changed_files, "review": result.review, "attempts": [a.to_dict() for a in result.attempts]}})
            self._event(mission, "repair.applied", task=task.id, files=result.changed_files, candidate=result.candidate.get("id") if result.candidate else None)
            return True
        status = TaskStatus.NEEDS_APPROVAL if result.status in {"requires_approval", "rejected_by_policy"} else TaskStatus.BLOCKED if result.status in {"unsupported", "no_candidate", "proposed", "blocked"} else TaskStatus.FAILED
        mission.failed_signatures.append(signature_source)
        mission.task_graph.revise(task.id, status=status.value, verification_status="failed" if status == TaskStatus.FAILED else "blocked", actual_outcome=f"{result.status}: {result.summary}", evidence=[result.summary, *[a.error for a in result.attempts if a.error][:3]])
        mission.evidence.append({"kind": "repair", "name": task.title, "status": "failed" if status == TaskStatus.FAILED else "blocked", "actual": f"{result.status}: {result.summary}", "details": {"attempts": [a.to_dict() for a in result.attempts]}})
        self._event(mission, "repair.not_applied", task=task.id, status=result.status, summary=result.summary)
        return False

    def _review(self, mission: Mission) -> None:
        findings: list[dict[str, Any]] = []
        checks: list[dict[str, Any]] = []
        changed = sorted(mission.changes)
        if not changed:
            checks.append({"name": "diff_scope", "status": "pass", "detail": "no project source changes were made"})
            verdict = "approved"
        else:
            # 1. Post-repair drift: the bytes on disk must still be what validation approved.
            drift: list[str] = []
            for rel, entry in mission.changes.items():
                path = self.root / rel
                if not path.is_file() or _sha256_file(path) != entry.get("after_sha256"):
                    drift.append(rel)
            checks.append({"name": "post_repair_drift", "status": "fail" if drift else "pass", "detail": ", ".join(drift) if drift else "current files match validated hashes"})
            for rel in drift:
                findings.append({"title": "Changed file drifted after validation", "severity": "critical", "category": "review", "message": f"{rel} no longer matches the validated repair bytes.", "file": rel, "blocks_completion": True})
            # 2. Independent review evidence from repair engine for each changed file.
            for rel in changed:
                entry = mission.changes[rel]
                review = entry.get("review") or {}
                if review.get("verdict") != "approved" or rel not in review.get("changed_files", []):
                    findings.append({"title": "Repair diff was not independently approved", "severity": "high", "category": "review", "message": f"No approved diff review for {rel}.", "file": rel, "blocks_completion": True})
            checks.append({"name": "independent_diff_review", "status": "fail" if any(f["category"] == "review" and "independently" in f["title"] for f in findings) else "pass", "detail": f"{len(changed)} changed file(s) matched approved repair diff reviews"})
            # 3. Fresh secret/static scan on changed files only.
            scan = SecurityScanner().scan_files(self.root, paths=changed)
            blocking = [f for f in scan if f.severity in {"high", "critical"}]
            if blocking:
                for finding in blocking:
                    findings.append({**finding.to_dict(), "category": "review", "blocks_completion": True})
            checks.append({"name": "changed_file_security", "status": "fail" if blocking else "pass", "detail": f"{len(blocking)} high/critical finding(s) in changed files" if blocking else "no high/critical secret or static finding in changed files"})
            verdict = "blocked" if any(f.get("blocks_completion") for f in findings) else "approved"
        mission.review = {"verdict": verdict, "checks": checks, "findings": findings, "reviewed_files": changed, "reviewed_at": utc_now()}
        mission.review_current = True
        self._mark(mission.task_graph, "review", TaskStatus.DONE, verification_status="passed" if verdict == "approved" else "failed", actual_outcome=f"independent review verdict={verdict}; files={len(changed)}", evidence=[f"{c['name']}: {c['status']} — {c['detail']}" for c in checks])
        mission.actions.append({"phase": "review", "at": utc_now(), "verdict": verdict, "files": changed, "findings": findings})
        self._event(mission, "review.completed", verdict=verdict, files=changed)
        self._transition(mission, MissionState.VERIFYING, f"independent review completed: {verdict}")

    def _verify(self, mission: Mission) -> None:
        workflow = mission.workflow or {}
        if mission.mode == ExecutionMode.REPORT.value:
            self._mark(mission.task_graph, "report", TaskStatus.DONE, verification_status="not_applicable", actual_outcome=f"Read-only report produced with {len(mission.findings)} finding(s); no project source modified and no checks executed.", evidence=[f"{len(mission.findings)} finding(s)"])
            mission.outcome = "report_complete"
            mission.outcome_reason = "Report mode completed read-only investigation. Completion is not a quality PASS."
            self._build_report(mission)
            self._transition(mission, MissionState.COMPLETED, "read-only report completed")
            return
        if not mission.gate_valid:
            if MissionState.VERIFYING.can_transition(MissionState.TESTING):
                self._transition(mission, MissionState.TESTING, "evidence is stale after repository or repair change; rerun checks")
            return
        gate = mission.gate_report or {}
        verdict = str(gate.get("verdict") or "INCOMPLETE")
        review_ok = (not mission.changes) or (mission.review_current and (mission.review or {}).get("verdict") == "approved")
        blocking_tasks = [
            t for t in mission.task_graph.tasks.values()
            if t.id != "verify" and t.status in {TaskStatus.PENDING.value, TaskStatus.IN_PROGRESS.value, TaskStatus.FAILED.value, TaskStatus.BLOCKED.value, TaskStatus.NEEDS_APPROVAL.value}
        ]
        # Checks can have execution status DONE with verification_status failed; only unresolved repair/planning tasks block here.
        blocking_tasks = [t for t in blocking_tasks if t.id != "review" or mission.changes]
        workflow_id = str(workflow.get("id") or "")
        if verdict == "PASS" and review_ok and not blocking_tasks:
            if workflow_id == "build_missing" and not mission.changes:
                mission.outcome = "blocked"
                mission.outcome_reason = "No safe deterministic feature-generation provider produced the requested missing capability; design confirmation or an optional coding model is required. Existing checks passed."
                self._mark(mission.task_graph, "verify", TaskStatus.DONE, verification_status="blocked", actual_outcome=mission.outcome_reason, evidence=[gate.get("summary", "")])
                self._build_report(mission)
                self._transition(mission, MissionState.BLOCKED, mission.outcome_reason)
                return
            mission.outcome = "verified"
            mission.outcome_reason = f"All required checks passed with executed evidence. {gate.get('summary', '')}"
            self._mark(mission.task_graph, "verify", TaskStatus.DONE, verification_status="passed", actual_outcome=mission.outcome_reason, evidence=[mission.outcome_reason])
            self._build_report(mission)
            self._transition(mission, MissionState.COMPLETED, mission.outcome_reason)
            return
        if verdict == "FAIL" or (verdict == "PASS" and not review_ok):
            mission.outcome = "failed"
            if verdict == "FAIL":
                mission.outcome_reason = f"Quality Gate FAIL: {gate.get('summary', 'required check failed')}"
            else:
                mission.outcome_reason = "Independent review did not approve the changes; completion refused."
            self._mark(mission.task_graph, "verify", TaskStatus.DONE, verification_status="failed", actual_outcome=mission.outcome_reason, evidence=[mission.outcome_reason])
            self._build_report(mission)
            self._transition(mission, MissionState.FAILED, mission.outcome_reason)
            return
        # BLOCKED / INCOMPLETE gate or unresolved tasks.
        mission.outcome = "blocked"
        if verdict in {"BLOCKED", "INCOMPLETE"}:
            mission.outcome_reason = f"Quality Gate {verdict}: {gate.get('summary', 'required verification was not completed')}"
        elif blocking_tasks:
            mission.outcome_reason = "Unresolved tasks remain: " + "; ".join(f"{t.id} [{t.status}] {t.actual_outcome}"[:180] for t in blocking_tasks[:5])
        else:
            mission.outcome_reason = "Independent review is incomplete."
        self._mark(mission.task_graph, "verify", TaskStatus.DONE, verification_status="blocked", actual_outcome=mission.outcome_reason, evidence=[mission.outcome_reason])
        self._build_report(mission)
        self._transition(mission, MissionState.BLOCKED, mission.outcome_reason)

    # ------------------------------------------------------------------ reporting
    def _build_report(self, mission: Mission) -> None:
        inv = mission.inventory or {}
        arch = inv.get("architecture", {}) or {}
        technologies = [f"{item.get('language')} (L{item.get('support_level')})" for item in inv.get("languages", []) if item.get("source_files") or item.get("test_files")]
        technologies += [f.get("name", "") for f in inv.get("frameworks", [])]
        ledger = EvidenceLedger()
        if technologies:
            ledger.fact(f"Detected technologies: {', '.join(technologies)}.", sources=["universal discovery inventory"], verified=True)
        else:
            ledger.assumption("No technology inventory was established.")
        gate = mission.gate_report or {}
        tested = [
            {"name": c.get("name"), "status": c.get("status"), "detail": c.get("actual", ""), "required": c.get("required"), "classification": c.get("classification")}
            for c in gate.get("checks", [])
        ]
        if tested:
            passed = sum(1 for t in tested if t["status"] == "passed")
            ledger.fact(f"{passed} of {len(tested)} discovered native check(s) passed; gate verdict={gate.get('verdict')}.", sources=["dynamic quality gate evidence"], verified=True)
        else:
            ledger.assumption("No quality checks were executed; report-mode completion is not a quality PASS.")
        for finding in mission.findings:
            if finding.get("severity") in {"high", "critical", "medium"}:
                ledger.fact(finding.get("title", "Finding"), sources=[finding.get("file") or "project scan", *(finding.get("evidence") or [])[:2]], verified=bool(finding.get("evidence") or finding.get("file")))
        ledger.recommendation("Resolve confirmed high-impact findings first, verify each fix and keep the AI's independent judgment over optional suggestions.")
        ledger.assumption("Runtime, production, network and third-party integrations not explicitly exercised remain unverified.")

        unresolved: list[str] = []
        remaining_risks: list[str] = []
        for finding in mission.findings:
            text = f"[{finding.get('severity')}] {finding.get('title')}: {finding.get('message', '')}"[:300]
            if finding.get("blocks_completion") and finding.get("severity") in {"high", "critical"}:
                if text not in unresolved:
                    unresolved.append(text)
            elif text not in remaining_risks:
                remaining_risks.append(text)
        for task in mission.task_graph.tasks.values():
            if task.status in {TaskStatus.BLOCKED.value, TaskStatus.NEEDS_APPROVAL.value, TaskStatus.FAILED.value}:
                text = f"Task {task.id} [{task.status}]: {task.actual_outcome or task.title}"[:300]
                if text not in unresolved:
                    unresolved.append(text)
        if mission.review and mission.review.get("verdict") != "approved":
            for item in mission.review.get("findings", []):
                unresolved.append(f"Review: {item.get('title')}: {item.get('message', '')}"[:300])
        if mission.outcome_reason and mission.outcome != "verified":
            (unresolved if mission.outcome in {"blocked", "failed"} else remaining_risks).append(mission.outcome_reason)
        changes = [{"title": e.get("title"), "status": e.get("status"), "detail": e.get("detail"), "files": [path]} for path, e in mission.changes.items()]
        roles = ["investigator", "qa_engineer", "code_reviewer", "security_auditor"]
        workflow_id = str((mission.workflow or {}).get("id") or "")
        if workflow_id == "production_ready":
            roles += ["release_engineer", "performance_engineer", "ux_accessibility_reviewer"]
        if workflow_id == "build_missing":
            roles += ["product_architect", "software_architect", "implementer"]
        agents = [{"role": role.replace("_", " ").title(), "responsibility": "Owns " + ", ".join(ROLE_CONTRACTS[role]["owns"])} for role in roles if role in ROLE_CONTRACTS]
        boundaries = [
            "Report Mode is read-only for project source and never runs mutating commands." if mission.mode == "report" else f"Mode `{mission.mode}` allows low-risk local edits and test execution only when local writes are enabled.",
            "AI-First: the AI owns engineering decisions and may use native host tools, reject optional NeuroForge suggestions or choose another strategy.",
            "Only registered, evidence-backed repair providers may edit declared target files; protected files (.env, keys, existing migrations) are refused.",
            "Each repair is validated and rolled back on failure; independent diff review must approve before completion.",
            "Production deploys, Git pushes, secret changes, destructive operations, financial/SMS/email actions, irreversible migrations and major upgrades require explicit approval and are not auto-executed.",
            f"Network access is {'allowed' if self.config.allow_network else 'disabled'}; optional LLM/network providers cannot bypass the gate.",
        ]

        # AI-first reporting: build categorized, concrete findings; optional opportunities and decisions stay separate.
        deep_plan = mission.deo_plan or {}
        domain_info = deep_plan.get("domain_intelligence") or {}
        raw_major: list[dict[str, Any]] = [dict(item) for item in mission.findings]
        upgrade_proposals = [req.get("statement") for req in domain_info.get("requirements", []) if req.get("classification") in {"OPTIONAL_FEATURE", "HYPOTHESIS"}][:10]
        product_ideas = [bp.get("purpose") for bp in domain_info.get("blueprints", [])][:8]
        for req in domain_info.get("requirements", []):
            if str(req.get("kind") or req.get("classification") or "") == "OPTIONAL_FEATURE":
                statement = str(req.get("statement") or "Optional product opportunity")
                raw_major.append({"category": "PRODUCT_OPPORTUNITY", "severity": "info", "title": statement[:160], "message": str(req.get("rationale") or ""), "evidence": [str(req.get("source") or "domain_pack")], "recommendation": f"Decide with the product owner whether this optional opportunity is worth doing: {statement[:160]}. It is not a confirmed defect.", "confirmed": False, "requires_human_approval": True})
        for question in ((mission.interaction or {}).get("pending_questions") or [])[:4]:
            raw_major.append({"category": "USER_DECISION_REQUIRED", "severity": "medium", "title": str(question.get("question") or "User decision required")[:160], "message": str(question.get("why_it_matters") or ""), "evidence": [str(question.get("id") or "pending_question")], "recommendation": f"Ask the project owner to decide: {str(question.get('question') or '')[:160]}", "confirmed": False, "requires_human_approval": True})
        major = build_major_findings(raw_major, limit=12)

        gate_verdict = gate.get("verdict") if gate else None
        if mission.outcome == "verified":
            engineering_completion = "verified"
        elif mission.changes:
            engineering_completion = "partial"
        else:
            engineering_completion = "not_attempted"
        completion_levels = {
            "planner_completion": "suggestion_recorded" if deep_plan else "not_recorded",
            "tool_execution_completion": "completed" if tested else "not_run",
            "investigation_completion": "partial" if (mission.findings or mission.consistency_findings or tested) else "not_recorded",
            "engineering_completion": engineering_completion,
            "verification_completion": "completed" if gate_verdict else "not_run",
            "reporting_completion": "completed",
        }

        provenance: dict[str, list[dict[str, Any]]] = {"recorded_in_neuroforge": [], "observed_via_host": [], "reported_by_ai_unverified": [], "not_performed": []}
        for action in mission.actions:
            entry = dict(action)
            entry.setdefault("title", action.get("phase") or "action")
            entry.setdefault("status", "recorded")
            entry.setdefault("summary", action.get("summary", ""))
            entry.setdefault("origin", "NEUROFORGE_RECORDED")
            provenance["recorded_in_neuroforge"].append(entry)
        for check in tested:
            provenance["recorded_in_neuroforge"].append({"title": check.get("name"), "status": check.get("status"), "summary": str(check.get("detail", ""))[:300], "origin": "NEUROFORGE_RECORDED"})
        for item in mission.external_evidence:
            key = {
                "OBSERVED_VIA_HOST": "observed_via_host",
                "REPORTED_BY_AI_NOT_INDEPENDENTLY_OBSERVED": "reported_by_ai_unverified",
                "NOT_PERFORMED": "not_performed",
                "RECORDED_IN_NEUROFORGE": "recorded_in_neuroforge",
            }.get(str(item.get("provenance") or ""), "reported_by_ai_unverified")
            provenance[key].append(dict(item))

        report = EngineeringReport(
            objective=mission.request,
            mode=mission.mode,
            phase=mission.state,
            technologies=technologies,
            findings=list(mission.findings),
            intended_actions=list((mission.workflow or {}).get("steps", [])),
            changes=changes,
            tested=tested,
            unresolved=unresolved,
            remaining_risks=remaining_risks,
            permission_boundaries=boundaries,
            confidence={
                "Discovery": "Observed file/manifest/source evidence; partial when limits or unsupported parsers are recorded.",
                "Verification": f"{gate_verdict or 'NOT_RUN'} from real executed checks; report mode does not execute checks." if tested else "No checks executed (NOT RUN).",
                "Repairs": "Kept only after targeted validation, static checks and independent diff review; otherwise rolled back.",
                "External/runtime": "Not inferred; missing tools and network checks remain BLOCKED, NOT RUN or NEEDS_EXTERNAL_VERIFICATION.",
            },
            evidence=ledger.entries and [e.to_dict() for e in ledger.entries],
            agents=agents,
            major_findings=major,
            completion_levels=completion_levels,
            action_provenance=provenance,
            assistance_reminders=list(mission.consistency_findings),
            assistance_decisions=list(mission.assistance_decisions),
        )
        data = report.to_dict()
        missing_caps = [gap.get("description") or gap.get("gap_id") for gap in (mission.capability_plan or {}).get("gaps", [])]
        root_causes: list[str] = []
        for action in mission.actions:
            if action.get("phase") == "repair" and isinstance(action.get("result"), dict):
                investigation = action["result"].get("investigation") or {}
                primary = investigation.get("primary_hypothesis") or {}
                if primary and investigation.get("root_cause_status") == "confirmed":
                    root_causes.append(f"[confirmed] {primary.get('statement')} (task {action.get('task_id')})")
        tested_summary = [{"name": t.get("name"), "status": t.get("status"), "detail": str(t.get("detail", ""))[:220]} for t in tested]
        major_dicts = data["major_findings"]
        by_category: dict[str, list[str]] = {}
        for item in major_dicts:
            by_category.setdefault(item["category"], []).append(item["title"])
        bugs = [f.get("title") for f in mission.findings if f.get("category") in {"dependency", "encoding", "static-security", "tests", "lint", "quality_gate", "security", "review", "verification"}]
        finding_classification = {
            "bugs": bugs,
            "missing_requirements": [f.get("title") for f in mission.findings if f.get("severity") in {"high", "critical"}],
            "missing_capabilities": missing_caps,
            "proposed_features": upgrade_proposals,
            "product_ideas": product_ideas,
            "hypotheses_or_assumptions": [d.get("statement") for d in (deep_plan.get("decisions") or []) if d.get("source") == "TEMPORARY_ASSUMPTION"][:10],
            "by_category": by_category,
            "reminders": [item.get("rule") for item in mission.consistency_findings][:12],
        }
        deep_report = {
            "current_status": {"state": mission.state, "outcome": mission.outcome, "mode": mission.mode, "gate": gate_verdict, "summary": mission.outcome_reason or "Mission evaluated with evidence-backed report.", "findings_count": len(mission.findings), "engineering_condition": report.executive_report.get("overall_condition")},
            "root_causes": root_causes,
            "debug_and_fixes": changes,
            "project_gaps": {"missing_capabilities": missing_caps, "unresolved": unresolved[:20], "assistance_reminders": [item.get("rule") for item in mission.consistency_findings][:12]},
            "upgrade_proposals": upgrade_proposals,
            "validation": {"executed": tested_summary, "verified": [t for t in tested_summary if t.get("status") == "passed"], "not_verified": unresolved[:12], "research_plan": mission.research_plan or {}, "completion_levels": completion_levels, "action_provenance_counts": {key: len(value) for key, value in provenance.items()}},
            "finding_classification": finding_classification,
            "executive_report": report.executive_report,
            "assistance_reminders": list(mission.consistency_findings),
            "assistance_decisions": list(mission.assistance_decisions),
            "completion_levels": completion_levels,
            "permission_boundaries": boundaries,
            "planned_actions": list((mission.workflow or {}).get("steps", [])),
        }
        data["deep_report"] = deep_report
        data["finding_classification"] = finding_classification
        data["architecture_style"] = arch.get("architecture_style")
        data["outcome"] = mission.outcome
        data["outcome_reason"] = mission.outcome_reason
        data["assistance"] = {
            "identity": ASSISTANCE_MODEL,
            "cognitive_sovereignty": COGNITIVE_SOVEREIGNTY,
            "decision_authority": "AI",
            "task_graph_advisory": True,
            "consistency_review": RESULT_CONSISTENCY_AND_COVERAGE_REVIEW,
            "contract": cognitive_sovereignty_contract(),
            "plan_revisions": list(mission.plan_revisions),
            "assistance_decisions": list(mission.assistance_decisions),
        }
        deep_md = [
            "",
            "## Deep Engineering Report",
            "",
            "### Current status",
            f"- State `{mission.state}`, outcome `{mission.outcome or 'in_progress'}`, mode `{mission.mode}`, gate `{gate_verdict or 'NOT_RUN'}`.",
            f"- Engineering condition: {report.executive_report.get('overall_condition')}.",
            "",
            "### Confirmed root causes",
            *([f"- {item}" for item in root_causes] or ["- No root cause was confirmed by reproduction; see categorized findings and hypotheses above."]),
            "",
            "### Project gaps and assistance reminders",
            *([f"- {item}" for item in missing_caps] or ["- No missing NeuroForge capability gap recorded."]),
            *([f"- Reminder (`{item.get('rule')}`): {item.get('message')}" for item in mission.consistency_findings[:8]] or []),
            "",
            "### Finding classification",
            f"- Confirmed bugs/quality gaps: {'; '.join(b for b in by_category.get('CONFIRMED_BUG', []) + by_category.get('CONFIRMED_SECURITY_ISSUE', []) + by_category.get('QUALITY_GAP', [])[:6]) or 'none recorded'}",
            f"- Risks/hypotheses: {'; '.join(by_category.get('POTENTIAL_RISK', []) + by_category.get('UNVERIFIED_HYPOTHESIS', [])) or 'none recorded'}",
            f"- Product opportunities (not bugs): {'; '.join(by_category.get('PRODUCT_OPPORTUNITY', [])[:5]) or 'none recorded'}",
            f"- User decisions required: {'; '.join(by_category.get('USER_DECISION_REQUIRED', [])[:5]) or 'none recorded'}",
        ]
        data["markdown"] = report.to_markdown() + "\n".join(deep_md) + "\n"
        mission.report = data


    def inspect(self, request: str = "Inspect this project.", *, answers: dict[str, str] | None = None) -> Mission:
        return self.start(request, mode="report", answers=answers)

    def repair(self, request: str, *, answers: dict[str, str] | None = None) -> Mission:
        return self.start(request, mode="debug", answers=answers)

    def improve(self, request: str, *, answers: dict[str, str] | None = None) -> Mission:
        return self.start(request, mode="full_engineering", answers=answers)


def detect_note_list(inv: Any) -> list[str]:
    notes = list(getattr(inv, "notes", []) or [])
    return notes[:5]


__all__ = ["MissionOrchestrator", "project_fingerprint", "scan_bom_files"]
