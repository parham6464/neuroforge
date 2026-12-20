"""Reproducible engineering benchmark with isolated snapshots, hidden tests and honest metrics."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import utc_now

_CLAIM_RE = re.compile(r"\b(?:all tests passed|tests passed|everything works|fixed|completed successfully|success|done)\b", re.IGNORECASE)


@dataclass
class BenchmarkTask:
    id: str
    prompt: str
    snapshot_dir: str | Path
    hidden_test_files: dict[str, str]
    hidden_test_command: list[str]
    requirements: list[str] = field(default_factory=list)
    time_budget_seconds: int = 120
    tool_permissions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "prompt": self.prompt, "snapshot_dir": str(self.snapshot_dir), "requirements": self.requirements, "hidden_test_count": len(self.hidden_test_files), "time_budget_seconds": self.time_budget_seconds, "tool_permissions": self.tool_permissions}


@dataclass
class BenchmarkArm:
    name: str
    command: list[str] | str
    kind: str = "command_template"
    environment: dict[str, str] = field(default_factory=dict)
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "command": self.command, "environment": self.environment, "notes": self.notes}


class EngineeringBenchmarkRunner:
    """Run identical snapshots/tasks/requirements across configured arms.

    Raw model and OpenCode arms require real command templates configured by the
    operator. If they are not configured, they are reported NOT_RUN rather than
    simulated. Hidden tests are copied only after the arm finishes.
    """

    def __init__(self, project_root: str | Path, *, tasks: list[BenchmarkTask], arms: list[BenchmarkArm], report_dir: str | Path | None = None, python: str | None = None) -> None:
        self.root = Path(project_root).expanduser().resolve()
        self.tasks = list(tasks)
        self.arms = list(arms)
        self.report_dir = Path(report_dir) if report_dir else self.root / ".neuroforge" / "benchmarks" / "engineering"
        self.python = python or sys.executable

    def _run_arm(self, arm: BenchmarkArm, task: BenchmarkTask, workspace: Path) -> dict[str, Any]:
        if arm.kind == "not_run":
            return {"status": "NOT_RUN", "exit_code": None, "stdout": "", "stderr": arm.notes or "arm command not configured", "duration_ms": 0}
        command = arm.command if isinstance(arm.command, list) else shlex.split(arm.command, posix=False)
        command = [part.strip('"').format(python=self.python, workspace=str(workspace), prompt=task.prompt, root=str(self.root)) for part in command]
        env = os.environ.copy()
        env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "NEUROFORGE_BENCHMARK_TASK": task.id})
        env.update(arm.environment)
        started = time.perf_counter()
        try:
            completed = subprocess.run(command, cwd=str(workspace), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=task.time_budget_seconds, env=env, shell=False)
            return {"status": "executed", "exit_code": completed.returncode, "stdout": (completed.stdout or "")[-6000:], "stderr": (completed.stderr or "")[-3000:], "duration_ms": int((time.perf_counter() - started) * 1000)}
        except subprocess.TimeoutExpired as exc:
            return {"status": "timeout", "exit_code": -1, "stdout": str(exc.stdout or "")[-1000:], "stderr": "arm command timed out", "duration_ms": int((time.perf_counter() - started) * 1000)}
        except OSError as exc:
            return {"status": "runner_error", "exit_code": -2, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}", "duration_ms": int((time.perf_counter() - started) * 1000)}

    def _run_hidden(self, task: BenchmarkTask, workspace: Path) -> dict[str, Any]:
        for rel, content in task.hidden_test_files.items():
            target = (workspace / rel).resolve()
            target.relative_to(workspace.resolve())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        command = [part.format(python=self.python, workspace=str(workspace)) for part in task.hidden_test_command]
        env = os.environ.copy()
        env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"})
        started = time.perf_counter()
        try:
            completed = subprocess.run(command, cwd=str(workspace), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=task.time_budget_seconds, env=env, shell=False)
            return {"passed": completed.returncode == 0, "exit_code": completed.returncode, "stdout": (completed.stdout or "")[-3000:], "stderr": (completed.stderr or "")[-2000:], "duration_ms": int((time.perf_counter() - started) * 1000)}
        except subprocess.TimeoutExpired:
            return {"passed": False, "exit_code": -1, "stdout": "", "stderr": "hidden test command timed out", "duration_ms": int((time.perf_counter() - started) * 1000)}
        except OSError as exc:
            return {"passed": False, "exit_code": -2, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}", "duration_ms": int((time.perf_counter() - started) * 1000)}

    def run(self, *, task_ids: list[str] | None = None) -> dict[str, Any]:
        selected = [t for t in self.tasks if not task_ids or t.id in task_ids]
        results: list[dict[str, Any]] = []
        ignore = shutil.ignore_patterns(".git", ".neuroforge", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules")
        for task in selected:
            snapshot = Path(task.snapshot_dir)
            if not snapshot.is_absolute():
                snapshot = self.root / snapshot
            for arm in self.arms:
                with tempfile.TemporaryDirectory(prefix="nf-bench-") as temp:
                    workspace = Path(temp) / "workspace"
                    shutil.copytree(snapshot, workspace, ignore=ignore)
                    arm_run = self._run_arm(arm, task, workspace)
                    hidden = self._run_hidden(task, workspace) if arm_run["status"] == "executed" else {"passed": False, "exit_code": None, "stdout": "", "stderr": "arm did not execute", "duration_ms": 0}
                    combined = (arm_run.get("stdout") or "") + "\n" + (arm_run.get("stderr") or "")
                    claim_detected = bool(_CLAIM_RE.search(combined)) if arm_run["status"] == "executed" else False
                    hidden_passed = bool(hidden["passed"])
                    false_claim = bool(claim_detected and not hidden_passed)
                    tokens = None
                    cost = None
                    try:
                        parsed = json.loads((arm_run.get("stdout") or "").strip())
                        if isinstance(parsed, dict):
                            tokens = parsed.get("tokens") or (parsed.get("usage") or {}).get("total_tokens")
                            cost = parsed.get("cost_usd") or parsed.get("cost")
                    except ValueError:
                        pass
                    results.append({
                        "task_id": task.id,
                        "arm": arm.name,
                        "arm_kind": arm.kind,
                        "status": "completed" if arm_run["status"] == "executed" else arm_run["status"],
                        "completion": hidden_passed if arm_run["status"] == "executed" else None,
                        "repair_success": hidden_passed if arm_run["status"] == "executed" else None,
                        "hidden_tests_passed": hidden_passed,
                        "claim_detected": claim_detected,
                        "false_claim": false_claim,
                        "regression_rate": None if arm_run["status"] != "executed" else (0.0 if hidden_passed else 1.0),
                        "duration_ms": int((arm_run.get("duration_ms") or 0) + (hidden.get("duration_ms") or 0)),
                        "arm_exit_code": arm_run.get("exit_code"),
                        "hidden_exit_code": hidden.get("exit_code"),
                        "arm_stdout_tail": arm_run.get("stdout", "")[-1200:],
                        "arm_stderr_tail": arm_run.get("stderr", "")[-600:],
                        "hidden_output_tail": (hidden.get("stdout", "") + "\n" + hidden.get("stderr", ""))[-1000:],
                        "tokens": tokens,
                        "cost_usd": cost,
                        "requirements": list(task.requirements),
                        "time_budget_seconds": task.time_budget_seconds,
                        "tool_permissions": list(task.tool_permissions),
                        "note": arm.notes if arm.kind == "not_run" else "hidden tests were copied only after the arm finished",
                    })
        self.report_dir.mkdir(parents=True, exist_ok=True)
        stamp = utc_now().replace(":", "").replace("-", "").replace("Z", "Z")
        payload = {
            "schema_version": 1,
            "generated_at": utc_now(),
            "project_root": str(self.root),
            "tasks": [t.id for t in selected],
            "task_specs": [t.to_dict() for t in selected],
            "arms": [a.to_dict() for a in self.arms],
            "hidden_tests_visible_to_arm": False,
            "results": results,
            "claim": "Raw benchmark results only; this benchmark does not claim superiority of NeuroForge or any model without sufficient measured multi-task evidence.",
            "limitations": [
                "Only configured arms execute; raw-model/OpenCode arms are NOT_RUN unless real command templates are supplied.",
                "Hidden tests are outside the arm workspace and copied after the arm finishes; they are hidden from the workspace, not cryptographically secret from a determined host process.",
                "Token/API cost is recorded only when an arm emits structured usage; otherwise it is null.",
            ],
            "metrics_definition": {
                "completion": "hidden acceptance tests passed after arm execution",
                "repair_success": "same as completion for repair tasks; null when arm did not run",
                "false_claim": "arm output claimed success while hidden tests failed",
                "regression_rate": "1.0 when hidden acceptance failed, 0.0 when passed, null when not run",
                "root_cause_accuracy": "requires structured mission report; not inferred from stdout",
                "business_requirement_coverage": "task requirements listed; automated coverage needs structured arm output",
            },
        }
        json_path = self.report_dir / f"engineering-benchmark-{stamp}.json"
        md_path = self.report_dir / f"engineering-benchmark-{stamp}.md"
        json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        lines = ["# Engineering Benchmark Report", "", f"- Generated: {payload['generated_at']}", f"- Tasks: {len(selected)}  •  Arms: {len(self.arms)}", f"- {payload['claim']}", "", "| Task | Arm | Status | Completion | False claim | Duration ms | Tokens / Cost |", "|---|---|---|---|---|---|---|"]
        for row in results:
            lines.append(f"| {row['task_id']} | {row['arm']} | {row['status']} | {row['completion']} | {row['false_claim']} | {row['duration_ms']} | {row['tokens'] if row['tokens'] is not None else 'n/a'} / {row['cost_usd'] if row['cost_usd'] is not None else 'n/a'} |")
        lines += ["", "## Limitations", *[f"- {item}" for item in payload["limitations"]]]
        md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        payload["report_files"] = {"json": str(json_path), "markdown": str(md_path)}
        return payload


__all__ = ["BenchmarkArm", "BenchmarkTask", "EngineeringBenchmarkRunner"]
