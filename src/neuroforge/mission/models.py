"""Persistent mission and live task-graph models."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from ..core.models import new_id, utc_now


class TaskStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"
    NEEDS_APPROVAL = "needs_approval"


@dataclass
class TaskNode:
    id: str
    title: str
    kind: str = "general"
    description: str = ""
    priority: int = 3  # 1 highest .. 5 lowest
    risk: str = "low"
    depends_on: list[str] = field(default_factory=list)
    status: str = TaskStatus.PENDING.value
    evidence: list[str] = field(default_factory=list)
    expected_outcome: str = ""
    actual_outcome: str = ""
    verification_status: str = "not_run"
    metadata: dict[str, Any] = field(default_factory=dict)
    # Deep Engineering Orchestrator task contract (v0.4, backward-compatible defaults).
    objective: str = ""
    inputs: list[str] = field(default_factory=list)
    assigned_agent: str = ""
    required_capabilities: list[str] = field(default_factory=list)
    evidence_requirements: list[str] = field(default_factory=list)
    permission_requirements: list[str] = field(default_factory=list)
    acceptance_criteria: list[str] = field(default_factory=list)
    validation_procedure: str = ""
    retry_policy: str = ""
    rollback_procedure: str = ""
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskNode:
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


class TaskGraph:
    """Mutable dependency graph; tasks are added/revised as evidence arrives."""

    def __init__(self, tasks: list[TaskNode] | None = None) -> None:
        self.tasks: dict[str, TaskNode] = {}
        self.revision: int = 1
        for task in tasks or []:
            self.tasks[task.id] = task

    def add_task(self, task: TaskNode, *, allow_missing_dependencies: bool = False) -> TaskNode:
        if task.id in self.tasks:
            raise ValueError(f"task already exists: {task.id}")
        if not task.id or not task.title:
            raise ValueError("task requires id and title")
        missing = [dep for dep in task.depends_on if dep not in self.tasks]
        if missing and not allow_missing_dependencies:
            raise ValueError(f"task {task.id} depends on unknown task(s): {', '.join(missing)}")
        if task.id in task.depends_on:
            raise ValueError("task cannot depend on itself")
        self.tasks[task.id] = task
        self.tasks[task.id].updated_at = utc_now()
        try:
            self._assert_acyclic()
        except ValueError:
            self.tasks.pop(task.id, None)
            raise
        self.revision += 1
        return task

    def add_or_get(self, task: TaskNode, *, allow_missing_dependencies: bool = False) -> TaskNode:
        if task.id in self.tasks:
            return self.tasks[task.id]
        return self.add_task(task, allow_missing_dependencies=allow_missing_dependencies)

    def revise(self, task_id: str, **changes: Any) -> TaskNode:
        if task_id not in self.tasks:
            raise KeyError(f"unknown task: {task_id}")
        task = self.tasks[task_id]
        old_values = {key: (list(getattr(task, key)) if isinstance(getattr(task, key), list) else getattr(task, key)) for key in changes}
        for key, value in changes.items():
            if not hasattr(task, key):
                raise AttributeError(f"unknown task field: {key}")
            setattr(task, key, value)
        try:
            if "depends_on" in changes:
                missing = [dep for dep in task.depends_on if dep not in self.tasks]
                if missing:
                    raise ValueError(f"task {task.id} depends on unknown task(s): {', '.join(missing)}")
                if task.id in task.depends_on:
                    raise ValueError("task cannot depend on itself")
            self._assert_acyclic()
        except Exception:
            # Failed revisions are transactional: never leave an invalid dependency graph behind.
            for key, value in old_values.items():
                setattr(task, key, value)
            raise
        task.updated_at = utc_now()
        self.revision += 1
        return task

    def remove_task(self, task_id: str, *, cascade: bool = False) -> list[str]:
        if task_id not in self.tasks:
            raise KeyError(f"unknown task: {task_id}")
        dependents = [task.id for task in self.tasks.values() if task_id in task.depends_on]
        if dependents and not cascade:
            raise ValueError(f"cannot remove {task_id}; required by {', '.join(dependents)}")
        removed = [task_id]
        if dependents and cascade:
            stack = list(dependents)
            seen_removed = {task_id}
            while stack:
                current = stack.pop()
                if current in seen_removed or current not in self.tasks:
                    continue
                seen_removed.add(current)
                removed.append(current)
                stack.extend(other.id for other in self.tasks.values() if current in other.depends_on)
            for rid in seen_removed:
                self.tasks.pop(rid, None)
        else:
            self.tasks.pop(task_id, None)
            for task in self.tasks.values():
                if task_id in task.depends_on:
                    task.depends_on.remove(task_id)
        self.revision += 1
        return removed

    def _assert_acyclic(self) -> None:
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(node: str) -> None:
            if node in visiting:
                raise ValueError(f"cycle detected in task graph at {node}")
            if node in visited:
                return
            visiting.add(node)
            for dep in self.tasks[node].depends_on:
                if dep in self.tasks:
                    visit(dep)
            visiting.remove(node)
            visited.add(node)

        for task_id in self.tasks:
            visit(task_id)

    def get(self, task_id: str) -> TaskNode | None:
        return self.tasks.get(task_id)

    def ready_tasks(self) -> list[TaskNode]:
        """Pending tasks whose dependencies are all done/skipped, highest priority first."""
        ready: list[TaskNode] = []
        for task in self.tasks.values():
            if task.status != TaskStatus.PENDING.value:
                continue
            deps = [self.tasks.get(dep) for dep in task.depends_on]
            if all(dep is not None and dep.status in {TaskStatus.DONE.value, TaskStatus.SKIPPED.value} for dep in deps):
                ready.append(task)
        return sorted(ready, key=lambda t: (t.priority, t.id))

    def pending(self, kinds: set[str] | None = None) -> list[TaskNode]:
        return sorted(
            [t for t in self.tasks.values() if t.status == TaskStatus.PENDING.value and (kinds is None or t.kind in kinds)],
            key=lambda t: (t.priority, t.id),
        )

    def topological_order(self) -> list[str]:
        result: list[str] = []
        visited: set[str] = set()

        def visit(node: str) -> None:
            if node in visited:
                return
            visited.add(node)
            for dep in self.tasks[node].depends_on:
                if dep in self.tasks:
                    visit(dep)
            result.append(node)

        for task_id in sorted(self.tasks):
            visit(task_id)
        return result

    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for task in self.tasks.values():
            counts[task.status] = counts.get(task.status, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {"revision": self.revision, "counts": self.counts(), "tasks": [self.tasks[task_id].to_dict() for task_id in self.topological_order()]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskGraph:
        graph = cls([TaskNode.from_dict(item) for item in data.get("tasks", [])])
        graph.revision = int(data.get("revision", 1))
        return graph


@dataclass
class Mission:
    request: str
    mode: str
    workflow: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: new_id("mission"))
    state: str = "CREATED"
    state_history: list[dict[str, Any]] = field(default_factory=list)
    revision: int = 1
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    repo_fingerprint: str = ""
    repo_changed_on_resume: bool = False
    task_graph: TaskGraph = field(default_factory=TaskGraph)
    inventory: dict[str, Any] = field(default_factory=dict)
    quality_plan: dict[str, Any] = field(default_factory=dict)
    test_plan: dict[str, Any] = field(default_factory=dict)
    gate_report: dict[str, Any] | None = None
    gate_valid: bool = False
    changes: dict[str, dict[str, Any]] = field(default_factory=dict)
    actions: list[dict[str, Any]] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    review: dict[str, Any] | None = None
    review_current: bool = False
    repair_attempts: int = 0
    failed_signatures: list[str] = field(default_factory=list)
    steps_executed: int = 0
    max_steps: int = 32
    max_repairs: int = 4
    outcome: str = ""
    outcome_reason: str = ""
    report: dict[str, Any] | None = None
    # v0.4 DEO + interactive harness state (all optional for old mission files).
    deo_plan: dict[str, Any] = field(default_factory=dict)
    interaction: dict[str, Any] = field(default_factory=dict)
    context_answers: dict[str, str] = field(default_factory=dict)
    active_agents: list[str] = field(default_factory=list)
    decisions: list[dict[str, Any]] = field(default_factory=list)
    capability_plan: dict[str, Any] = field(default_factory=dict)
    research_plan: dict[str, Any] = field(default_factory=dict)
    # v0.4.1 AI-first traceability: reminders, AI decisions, independent actions and plan revisions.
    consistency_findings: list[dict[str, Any]] = field(default_factory=list)
    assistance_decisions: list[dict[str, Any]] = field(default_factory=list)
    external_evidence: list[dict[str, Any]] = field(default_factory=list)
    plan_revisions: list[dict[str, Any]] = field(default_factory=list)
    completion_levels: dict[str, str] = field(default_factory=dict)
    cancelled: bool = False
    cancel_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["task_graph"] = self.task_graph.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Mission:
        known = {f for f in cls.__dataclass_fields__}
        values = {k: v for k, v in data.items() if k in known}
        graph_data = values.pop("task_graph", {"tasks": []})
        mission = cls(**values)
        mission.task_graph = TaskGraph.from_dict(graph_data)
        return mission

    @property
    def is_terminal(self) -> bool:
        return self.state in {"COMPLETED", "FAILED"}


__all__ = ["Mission", "TaskGraph", "TaskNode", "TaskStatus"]
