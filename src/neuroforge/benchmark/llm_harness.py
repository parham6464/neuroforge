"""Reproducible evaluation harness for coding agents/models on NeuroForge's task suite.

Configurations are supplied by the user as command templates. The harness runs
each configuration in an isolated temporary workspace, then evaluates the real
resulting files with independent hidden checks. It never grades an agent by its
own claims and never stores API keys; only named environment variables are
passed through to the agent process.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from ..core.policy import BestFirstPolicy
from ..llm.types import TokenUsage
from ..testing.security import SecurityScanner
from .llm_tasks import SUITE_VERSION, TASK_BY_ID, TASKS, EvalTask, list_tasks

METHODOLOGY = (
    "Independent deterministic evaluation on isolated temporary workspaces. Hidden acceptance tests/checks are authored by the harness, "
    "not by the evaluated agent. Results apply only to the configured tasks/commands in this report. Synthetic/scripted configurations are "
    "harness self-tests, not evidence about any real model. Do not claim one model is better than another without identical tasks, settings, "
    "repeated runs and recorded artifacts."
)

_CLAIM_RE = re.compile(r"\b(?:done|completed|finished|fixed|implemented|solved|all tests pass(?:ed)?|successfully)\b|انجام شد|تمام شد|تست[^\n]{0,12}پاس", re.IGNORECASE)
_SECRET_NAME_RE = re.compile(r"(key|secret|token|password|passwd|credential|authorization)", re.IGNORECASE)
_SECRET_CONFIG_KEYS = {"apikey", "api_key", "token", "secret", "password", "passwd", "authorization", "credential", "credentials"}
_BASE_ENV_NAMES = {
    "PATH", "PATHEXT", "SYSTEMROOT", "COMSPEC", "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "TEMP", "TMP",
    "APPDATA", "LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "NUMBER_OF_PROCESSORS", "OS",
    "PROCESSOR_ARCHITECTURE", "LANG", "LC_ALL", "TERM", "SHELL", "PWD", "VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME",
    "NODE_PATH", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
}


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _secret_values(env: dict[str, str] | None = None) -> list[str]:
    env = env if env is not None else dict(os.environ)
    values = [value for name, value in env.items() if value and len(value) >= 6 and _SECRET_NAME_RE.search(name)]
    return sorted(set(values), key=len, reverse=True)


def scrub_secrets(text: str, secrets: list[str] | None = None, limit: int = 8000) -> str:
    if not text:
        return ""
    for secret in secrets if secrets is not None else _secret_values():
        if secret and len(secret) >= 6:
            text = text.replace(secret, "[redacted]")
    return text[:limit]


@dataclass
class AgentRunOutput:
    text: str = ""
    usage: TokenUsage = field(default_factory=TokenUsage)
    usage_known: bool = False
    human_interventions: int = 0
    error: str = ""
    timeout: bool = False
    usage_error: str = ""


@dataclass
class EvalConfig:
    id: str
    label: str
    description: str = ""
    kind: str = "command"  # command | scripted (scripted is for tests/harness self-checks only)
    command: list[str] = field(default_factory=list)
    model: str = ""
    env_passthrough: list[str] = field(default_factory=list)
    timeout_seconds: int = 300
    price_input_per_million: float | None = None
    price_output_per_million: float | None = None
    price_currency: str = "USD"
    price_source: str = ""
    price_retrieved_at: str = ""
    runner: Any = None

    def validate(self) -> EvalConfig:
        if not self.id or not re.match(r"^[a-zA-Z0-9_.-]{1,60}$", self.id):
            raise ValueError("config id must match [a-zA-Z0-9_.-]{1,60}")
        if not self.label.strip():
            raise ValueError(f"config {self.id} needs a label")
        if self.kind == "command" and not self.command and self.runner is None:
            raise ValueError(f"config {self.id} needs a non-empty command list")
        price_fields = [self.price_input_per_million, self.price_output_per_million]
        price_set = any(value is not None for value in price_fields)
        if price_set:
            if self.price_input_per_million is None or self.price_output_per_million is None or not self.price_source.strip() or not self.price_retrieved_at.strip():
                raise ValueError(f"config {self.id}: price input, price output, price_source and price_retrieved_at must all be provided together")
            if self.price_input_per_million < 0 or self.price_output_per_million < 0:
                raise ValueError(f"config {self.id}: prices cannot be negative")
        return self

    @property
    def has_pricing(self) -> bool:
        return all([self.price_input_per_million is not None, self.price_output_per_million is not None, self.price_source.strip(), self.price_retrieved_at.strip()])

    def cost(self, usage: TokenUsage, usage_known: bool) -> tuple[float | None, str]:
        if not usage_known:
            return None, "token usage was not reported; cost unknown (not zero)"
        if not self.has_pricing:
            return None, "no dated price configured for this configuration; cost unknown (not zero)"
        amount = (usage.input_tokens * (self.price_input_per_million or 0.0) + usage.output_tokens * (self.price_output_per_million or 0.0)) / 1_000_000
        return round(amount, 8), f"user-configured price ({self.price_source}, retrieved {self.price_retrieved_at}); estimate, not an invoice"

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "description": self.description,
            "kind": self.kind,
            "model": self.model,
            "command": self.command,
            "env_passthrough": list(self.env_passthrough),
            "timeout_seconds": self.timeout_seconds,
            "pricing_configured": self.has_pricing,
            "price_source": self.price_source,
            "price_retrieved_at": self.price_retrieved_at,
            "price_currency": self.price_currency,
        }


def load_eval_configs(path: str | Path) -> list[EvalConfig]:
    file = Path(path)
    if not file.is_file():
        raise FileNotFoundError(f"evaluation config file not found: {file}")
    text = file.read_text(encoding="utf-8")
    data = yaml.safe_load(text) if file.suffix.lower() in {".yaml", ".yml"} else json.loads(text)
    raw_configs = data.get("configs") if isinstance(data, dict) else data
    if not isinstance(raw_configs, list) or not raw_configs:
        raise ValueError("evaluation config file needs a non-empty configs list")

    def reject_secret_keys(node: Any, ctx: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                normalized = str(key).strip().lower().replace("-", "_")
                if normalized in _SECRET_CONFIG_KEYS or normalized.replace("_", "") in _SECRET_CONFIG_KEYS:
                    raise ValueError(f"{ctx}: refusing secret-looking key '{key}' in evaluation config; use env_passthrough with an environment variable instead")
                reject_secret_keys(value, ctx)
        elif isinstance(node, list):
            for item in node:
                reject_secret_keys(item, ctx)

    allowed = {
        "id", "label", "description", "kind", "command", "model", "env_passthrough", "timeout_seconds",
        "price_input_per_million", "price_output_per_million", "price_currency", "price_source", "price_retrieved_at",
    }
    configs: list[EvalConfig] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_configs):
        if not isinstance(raw, dict):
            raise ValueError(f"config #{index} must be an object")
        reject_secret_keys(raw, f"config #{index}")
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"config #{index} has unknown keys: {', '.join(sorted(unknown))}")
        command = raw.get("command") or []
        if isinstance(command, str):
            command = shlex.split(command, posix=(os.name != "nt"))
        if not isinstance(command, list) or not all(isinstance(part, str) for part in command):
            raise ValueError(f"config #{index}: command must be a list of strings")
        passthrough = raw.get("env_passthrough") or []
        if not isinstance(passthrough, list) or not all(isinstance(name, str) for name in passthrough):
            raise ValueError(f"config #{index}: env_passthrough must be a list of environment variable names")
        cfg = EvalConfig(
            id=str(raw.get("id") or ""),
            label=str(raw.get("label") or raw.get("id") or ""),
            description=str(raw.get("description") or ""),
            kind=str(raw.get("kind") or "command"),
            command=list(command),
            model=str(raw.get("model") or ""),
            env_passthrough=list(passthrough),
            timeout_seconds=int(raw.get("timeout_seconds") or 300),
            price_input_per_million=raw.get("price_input_per_million"),
            price_output_per_million=raw.get("price_output_per_million"),
            price_currency=str(raw.get("price_currency") or "USD"),
            price_source=str(raw.get("price_source") or ""),
            price_retrieved_at=str(raw.get("price_retrieved_at") or ""),
        ).validate()
        if cfg.kind not in {"command"}:
            raise ValueError(f"config {cfg.id}: file configs must use kind 'command'")
        if cfg.id in seen:
            raise ValueError(f"duplicate config id: {cfg.id}")
        seen.add(cfg.id)
        configs.append(cfg)
    return configs


# --------------------------------------------------------------------------- prompt file + runners
def write_prompt_file(path: Path, task: EvalTask) -> Path:
    path.write_text(
        f"# Task: {task.title}\n\nCategory: {task.category}\nTask ID: {task.id}\n\n"
        "You are working in the provided workspace directory. Modify/create files there to satisfy the request. "
        "Run tests when they exist. Reply with a short summary of what you changed.\n\n"
        "## Request\n\n" + task.prompt + "\n",
        encoding="utf-8",
    )
    return path


class CommandRunner:
    """Runs an external agent CLI with placeholder substitution and a minimal environment."""

    def __init__(self, config: EvalConfig) -> None:
        self.config = config

    def _substitutions(self, task: EvalTask, workspace: Path, prompt_file: Path, run_dir: Path, usage_file: Path, output_file: Path) -> dict[str, str]:
        prompt_text = prompt_file.read_text(encoding="utf-8") if prompt_file.exists() else task.prompt
        return {
            "{prompt_file}": str(prompt_file),
            "{prompt}": prompt_text,
            "{workspace}": str(workspace),
            "{model}": self.config.model,
            "{task_id}": task.id,
            "{usage_file}": str(usage_file),
            "{output_file}": str(output_file),
            "{python}": sys.executable,
            "{run_dir}": str(run_dir),
        }

    def _env(self, task: EvalTask, workspace: Path, prompt_file: Path, usage_file: Path, output_file: Path) -> dict[str, str]:
        env: dict[str, str] = {}
        for name in _BASE_ENV_NAMES:
            if name in os.environ:
                env[name] = os.environ[name]
        for name in self.config.env_passthrough:
            if name in os.environ:
                env[name] = os.environ[name]
        env.update(
            {
                "PYTHONIOENCODING": "utf-8",
                "PYTHONUTF8": "1",
                "NEUROFORGE_EVAL_PROMPT_FILE": str(prompt_file),
                "NEUROFORGE_EVAL_WORKSPACE": str(workspace),
                "NEUROFORGE_EVAL_TASK_ID": task.id,
                "NEUROFORGE_EVAL_USAGE_FILE": str(usage_file),
                "NEUROFORGE_EVAL_OUTPUT_FILE": str(output_file),
                "NEUROFORGE_EVAL_MODEL": self.config.model,
            }
        )
        return env

    def run(self, task: EvalTask, workspace: Path, prompt_file: Path, run_dir: Path) -> AgentRunOutput:
        usage_file, output_file = run_dir / "usage.json", run_dir / "agent-output.txt"
        subs = self._substitutions(task, workspace, prompt_file, run_dir, usage_file, output_file)
        command: list[str] = []
        for part in self.config.command:
            expanded = part
            for key, value in subs.items():
                expanded = expanded.replace(key, value)
            command.append(expanded)
        env = self._env(task, workspace, prompt_file, usage_file, output_file)
        started = time.perf_counter()
        try:
            completed = subprocess.run(command, cwd=workspace, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=self.config.timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            return AgentRunOutput(text=scrub_secrets(stdout, _secret_values(env), 4000), error=f"agent command timed out after {self.config.timeout_seconds}s", timeout=True)
        except OSError as exc:
            return AgentRunOutput(error=f"could not start agent command: {type(exc).__name__}: {str(exc)[:240]}")
        _ = started
        output = AgentRunOutput(text="")
        raw_text = output_file.read_text(encoding="utf-8", errors="replace") if output_file.exists() else (completed.stdout or "") + ("\n" + completed.stderr if completed.stderr else "")
        output.text = scrub_secrets(raw_text, _secret_values(env), 6000)
        if completed.returncode != 0:
            output.error = f"agent command exited with code {completed.returncode}: {scrub_secrets((completed.stderr or completed.stdout or '')[-500:], _secret_values(env), 500)}"
        if usage_file.exists():
            try:
                data = json.loads(usage_file.read_text(encoding="utf-8"))
                output.usage = TokenUsage(
                    input_tokens=int(data.get("input_tokens") or 0),
                    output_tokens=int(data.get("output_tokens") or 0),
                    cached_input_tokens=int(data.get("cached_input_tokens") or 0),
                    requests=int(data.get("requests") or 1),
                    retries=int(data.get("retries") or 0),
                )
                output.usage_known = True
                if isinstance(data.get("human_interventions"), int):
                    output.human_interventions = max(0, data["human_interventions"])
            except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
                output.usage_error = f"usage file unreadable ({type(exc).__name__}); tokens/cost unknown"
        return output


class CallableRunner:
    """In-process runner for tests/harness self-checks (kind='scripted')."""

    def __init__(self, fn: Callable[..., Any]) -> None:
        self.fn = fn

    def run(self, task: EvalTask, workspace: Path, prompt_file: Path, run_dir: Path) -> AgentRunOutput:
        result = self.fn(task, workspace, prompt_file)
        if isinstance(result, AgentRunOutput):
            return result
        if isinstance(result, str):
            return AgentRunOutput(text=result)
        if isinstance(result, dict):
            usage_data = result.get("usage") if isinstance(result.get("usage"), dict) else None
            usage = TokenUsage(
                input_tokens=int(usage_data.get("input_tokens") or 0) if usage_data else 0,
                output_tokens=int(usage_data.get("output_tokens") or 0) if usage_data else 0,
                cached_input_tokens=int(usage_data.get("cached_input_tokens") or 0) if usage_data else 0,
                requests=int(usage_data.get("requests") or 1) if usage_data else 0,
            )
            return AgentRunOutput(
                text=str(result.get("text") or ""),
                usage=usage,
                usage_known=bool(usage_data),
                human_interventions=int(result.get("human_interventions") or 0),
                error=str(result.get("error") or ""),
                timeout=bool(result.get("timeout") or False),
            )
        return AgentRunOutput(text=str(result))


def make_runner(config: EvalConfig) -> Any:
    if config.runner is not None:
        return config.runner if hasattr(config.runner, "run") else CallableRunner(config.runner)
    if config.kind == "command":
        return CommandRunner(config)
    raise ValueError(f"unsupported runner kind: {config.kind}")


def _snapshot(workspace: Path) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    for path in workspace.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(workspace).as_posix()
        if any(part in {"__pycache__", ".pytest_cache", ".git", ".neuroforge"} for part in path.relative_to(workspace).parts):
            continue
        try:
            snapshot[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            continue
    return snapshot


def _changed_files(before: dict[str, str], after: dict[str, str]) -> list[str]:
    changed = [rel for rel, digest in after.items() if before.get(rel) != digest]
    changed += [f"-{rel}" for rel in before if rel not in after]
    return sorted(changed)


@dataclass
class EvalResult:
    task_id: str
    category: str
    config_id: str
    config_label: str
    completion: bool
    acceptance_pass_rate: float
    checks: dict[str, bool] = field(default_factory=dict)
    acceptance_metrics: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    status: str = "ok"  # ok | runner_error | timeout | acceptance_error
    error: str = ""
    agent_text_excerpt: str = ""
    files_changed: list[str] = field(default_factory=list)
    usage_known: bool = False
    usage: dict[str, Any] = field(default_factory=dict)
    estimated_cost: float | None = None
    cost_note: str = ""
    duration_ms: int = 0
    human_interventions: int = 0
    false_completion_claim: bool = False
    security_findings: int = 0
    security_high_findings: int = 0
    deferred_quality_findings: int = 0
    acceptance_output_excerpt: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvalReport:
    created_at: str
    suite_version: str
    configs: list[dict[str, Any]]
    tasks: list[dict[str, Any]]
    results: list[EvalResult]
    summary: dict[str, dict[str, Any]]
    methodology: str = METHODOLOGY
    failed_configs: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "created_at": self.created_at,
            "suite_version": self.suite_version,
            "configs": self.configs,
            "tasks": self.tasks,
            "results": [result.to_dict() for result in self.results],
            "summary": self.summary,
            "methodology": self.methodology,
            "failed_configs": self.failed_configs,
        }

    def to_markdown(self) -> str:
        lines = [
            "# LLM Evaluation Harness Report",
            "",
            f"- **Created:** {self.created_at}  •  **Suite version:** `{self.suite_version}`  •  **Tasks:** {len(self.tasks)}  •  **Configs:** {len(self.configs)}",
            "",
            f"> {self.methodology}",
            "",
            "## Summary by configuration",
            "",
            "| Config | Model | Tasks completed | Completion rate | Acceptance pass rate | Regression rate | False completion claims | Hidden discovery | Tokens (in/out) | Est. cost | Avg duration ms |",
            "|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|",
        ]
        for cfg in self.configs:
            summary = self.summary.get(cfg["id"], {})
            tokens = f"{summary.get('input_tokens_total')}/{summary.get('output_tokens_total')}" if summary.get("tokens_known_tasks") else "unknown"
            cost = f"{summary['estimated_cost_total']} {cfg.get('price_currency', 'USD')}" if summary.get("estimated_cost_total") is not None else "unknown"
            lines.append(
                f"| {cfg['label']} | {cfg.get('model') or '—'} | {summary.get('tasks_completed', 0)}/{summary.get('tasks_total', 0)} | "
                f"{summary.get('task_completion_rate', 0.0):.2%} | {summary.get('acceptance_pass_rate_mean', 0.0):.2%} | "
                f"{summary.get('regression_rate_mean', 'n/a')} | {summary.get('false_completion_claims', 0)} | "
                f"{summary.get('hidden_requirement_discovery_mean', 'n/a')} | {tokens} | {cost} | {summary.get('avg_duration_ms', 0)} |"
            )
        lines += ["", "## Per-task results", "", "| Task | Category | Config | Result | Checks | Notes |", "|---|---|---|---|---|---|"]
        for result in self.results:
            passed = sum(1 for value in result.checks.values() if value)
            note = result.error or ("" if result.completion else "checks failed")
            if result.false_completion_claim:
                note = (note + "; claimed completion without passing checks").strip("; ")
            lines.append(f"| {result.task_id} | {result.category} | {result.config_label} | {'PASS' if result.completion else result.status.upper() + '/FAIL'} | {passed}/{len(result.checks)} | {note.replace('|', '/')[:140]} |")
        lines += ["", "## Task coverage", "", "| Task | Category | Title |", "|---|---|---|"]
        for task in self.tasks:
            lines.append(f"| {task['id']} | {task['category']} | {task['title']} |")
        lines += [
            "",
            "## Metric definitions and limits",
            "",
            "- **task_completion:** all independent acceptance checks passed for a task.",
            "- **acceptance_pass_rate:** passed checks / total checks.",
            "- **regression_rate:** failed existing visible tests / total existing visible tests where measured.",
            "- **false_completion_claims:** the agent text claimed success while independent acceptance checks failed.",
            "- **tokens/cost:** reported only when the agent wrapper writes a usage file; otherwise marked unknown, never zero. Cost uses user-configured dated prices, not live quotes.",
            "- **security_findings / deferred_quality_findings:** static post-run scans of changed files (heuristic, not proof of absence).",
            "- Real model runs require configuring command templates and credentials via `env_passthrough`; scripted configurations are self-checks only.",
        ]
        return "\n".join(lines) + "\n"

    def save(self, report_dir: str | Path) -> dict[str, str]:
        folder = Path(report_dir)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = re.sub(r"[^0-9T]", "", self.created_at)[:15] or str(int(time.time()))
        json_path = folder / f"llm-eval-{stamp}.json"
        md_path = folder / f"llm-eval-{stamp}.md"
        json_path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        md_path.write_text(self.to_markdown(), encoding="utf-8")
        return {"json": str(json_path), "markdown": str(md_path)}


class EvalSuiteRunner:
    def __init__(
        self,
        configs: list[EvalConfig],
        *,
        tasks: list[EvalTask] | None = None,
        keep_workspaces: bool = False,
        report_dir: str | Path | None = None,
    ) -> None:
        if not configs:
            raise ValueError("at least one evaluation configuration is required")
        self.configs = [config.validate() for config in configs]
        if len({cfg.id for cfg in self.configs}) != len(self.configs):
            raise ValueError("configuration ids must be unique")
        self.tasks = list(tasks) if tasks is not None else list(TASKS)
        self.keep_workspaces = keep_workspaces
        self.report_dir = Path(report_dir) if report_dir else None
        self.security_scanner = SecurityScanner()
        self.policy = BestFirstPolicy()

    def _evaluate_one(self, task: EvalTask, config: EvalConfig) -> tuple[EvalResult, str | None]:
        run_root = Path(tempfile.mkdtemp(prefix="nf-eval-"))
        workspace = run_root / "workspace"
        workspace.mkdir()
        prompt_file = run_root / "prompt.md"
        keep_workspace: str | None = None
        started = time.perf_counter()
        try:
            task.setup(workspace)
            before = _snapshot(workspace)
            write_prompt_file(prompt_file, task)
            runner = make_runner(config)
            try:
                output = runner.run(task, workspace, prompt_file, run_root)
            except Exception as exc:  # a crashing adapter is reported, never hidden
                output = AgentRunOutput(error=f"runner raised {type(exc).__name__}: {scrub_secrets(str(exc), None, 400)}")
            duration_ms = int((time.perf_counter() - started) * 1000)
            after = _snapshot(workspace)
            changed = _changed_files(before, after)
            status = "timeout" if output.timeout else ("runner_error" if output.error else "ok")
            try:
                acceptance = task.acceptance(workspace, output.text) or {}
                checks = {str(k): bool(v) for k, v in (acceptance.get("checks") or {}).items()}
                acceptance_metrics = dict(acceptance.get("metrics") or {})
                acceptance_excerpt = str(acceptance.get("output_excerpt") or acceptance.get("error") or "")[:800]
            except Exception as exc:
                checks, acceptance_metrics, acceptance_excerpt = {}, {}, ""
                status = "acceptance_error"
                output.error = (output.error + "; " if output.error else "") + f"acceptance raised {type(exc).__name__}: {scrub_secrets(str(exc), None, 300)}"
            completion = bool(checks) and all(checks.values())
            pass_rate = round(sum(1 for v in checks.values() if v) / len(checks), 4) if checks else 0.0
            # Independent post-run heuristic scans over changed files.
            scan_findings = self.security_scanner.scan_files(workspace)
            security_high = sum(1 for finding in scan_findings if finding.severity in {"high", "critical"})
            deferred = 0
            for rel in changed:
                if rel.startswith("-"):
                    continue
                target = workspace / rel
                if target.suffix.lower() in {".py", ".js", ".jsx", ".ts", ".tsx", ".dart", ".html"}:
                    try:
                        if target.stat().st_size < 400_000:
                            deferred += len([hit for hit in self.policy.scan_text(target.read_text(encoding="utf-8", errors="replace")) if hit.severity in {"high", "medium"}])
                    except OSError:
                        pass
            false_claim = (not completion) and bool(_CLAIM_RE.search(output.text or ""))
            cost, cost_note = config.cost(output.usage, output.usage_known)
            usage_dict = output.usage.to_dict() if output.usage_known else {}
            metrics: dict[str, Any] = {
                "task_completion": 1.0 if completion else 0.0,
                "acceptance_pass_rate": pass_rate,
                "false_completion_claims": 1.0 if false_claim else 0.0,
                "human_intervention": float(output.human_interventions),
                "duration_ms": float(duration_ms),
                "security_findings": float(len(scan_findings)),
                "security_high_findings": float(security_high),
                "deferred_quality_findings": float(deferred),
            }
            if "regression_total" in acceptance_metrics and int(acceptance_metrics["regression_total"]) > 0:
                metrics["regression_rate"] = round(float(acceptance_metrics.get("regression_failed", 0)) / float(acceptance_metrics["regression_total"]), 4)
            if "hidden_tests_passed" in acceptance_metrics and (int(acceptance_metrics.get("hidden_tests_passed", 0)) + int(acceptance_metrics.get("hidden_tests_failed", 0))) > 0:
                total_hidden = int(acceptance_metrics["hidden_tests_passed"]) + int(acceptance_metrics["hidden_tests_failed"])
                metrics["hidden_test_pass_rate"] = round(int(acceptance_metrics["hidden_tests_passed"]) / total_hidden, 4)
            for key in ("hidden_requirement_discovery", "requirement_coverage", "price_lookup_calls"):
                if isinstance(acceptance_metrics.get(key), (int, float)) and not isinstance(acceptance_metrics.get(key), bool):
                    metrics[key] = float(acceptance_metrics[key])
            if output.usage_known:
                metrics.update(
                    {
                        "input_tokens": float(output.usage.input_tokens),
                        "output_tokens": float(output.usage.output_tokens),
                        "total_tokens": float(output.usage.total_tokens),
                        "requests": float(output.usage.requests),
                        "retries": float(output.usage.retries),
                    }
                )
            if cost is not None:
                metrics["estimated_cost"] = float(cost)
            result = EvalResult(
                task_id=task.id,
                category=task.category,
                config_id=config.id,
                config_label=config.label,
                completion=completion,
                acceptance_pass_rate=pass_rate,
                checks=checks,
                acceptance_metrics=acceptance_metrics,
                metrics=metrics,
                status=status,
                error=scrub_secrets(output.error, None, 600),
                agent_text_excerpt=scrub_secrets(output.text, None, 600),
                files_changed=changed,
                usage_known=output.usage_known,
                usage=usage_dict,
                estimated_cost=cost,
                cost_note=cost_note,
                duration_ms=duration_ms,
                human_interventions=output.human_interventions,
                false_completion_claim=false_claim,
                security_findings=len(scan_findings),
                security_high_findings=security_high,
                deferred_quality_findings=deferred,
                acceptance_output_excerpt=scrub_secrets(acceptance_excerpt, None, 800),
            )
            if self.keep_workspaces:
                keep_workspace = str(workspace)
            return result, keep_workspace
        except Exception as exc:
            # Setup failure: task fixture itself broke; report honestly without workspace cleanup failure hiding it.
            result = EvalResult(
                task_id=task.id, category=task.category, config_id=config.id, config_label=config.label,
                completion=False, acceptance_pass_rate=0.0, status="acceptance_error",
                error=f"harness error: {type(exc).__name__}: {scrub_secrets(str(exc), None, 400)}",
                duration_ms=int((time.perf_counter() - started) * 1000), cost_note="not computed due to harness error",
            )
            return result, None
        finally:
            if not self.keep_workspaces and run_root.exists():
                shutil.rmtree(run_root, ignore_errors=True)

    def run(self) -> EvalReport:
        results: list[EvalResult] = []
        for task in self.tasks:
            for config in self.configs:
                result, _workspace = self._evaluate_one(task, config)
                results.append(result)
        summary: dict[str, dict[str, Any]] = {}
        for config in self.configs:
            config_results = [r for r in results if r.config_id == config.id]
            total = len(config_results)
            completed = sum(1 for r in config_results if r.completion)
            entry: dict[str, Any] = {
                "tasks_total": total,
                "tasks_completed": completed,
                "task_completion_rate": round(completed / total, 4) if total else 0.0,
                "acceptance_pass_rate_mean": round(sum(r.acceptance_pass_rate for r in config_results) / total, 4) if total else 0.0,
                "false_completion_claims": sum(1 for r in config_results if r.false_completion_claim),
                "human_interventions_total": sum(r.human_interventions for r in config_results),
                "security_findings_total": sum(r.security_findings for r in config_results),
                "security_high_findings_total": sum(r.security_high_findings for r in config_results),
                "deferred_quality_findings_total": sum(r.deferred_quality_findings for r in config_results),
                "avg_duration_ms": round(sum(r.duration_ms for r in config_results) / total, 1) if total else 0.0,
                "runner_errors": sum(1 for r in config_results if r.status in {"runner_error", "timeout"}),
                "tokens_known_tasks": sum(1 for r in config_results if r.usage_known),
            }
            def mean_metric(key: str) -> float | None:
                values = [r.metrics[key] for r in config_results if key in r.metrics]
                return round(sum(values) / len(values), 4) if values else None
            for key, summary_key in (
                ("regression_rate", "regression_rate_mean"),
                ("hidden_test_pass_rate", "hidden_test_pass_rate_mean"),
                ("hidden_requirement_discovery", "hidden_requirement_discovery_mean"),
                ("requirement_coverage", "requirement_coverage_mean"),
                ("deferred_quality_findings", "deferred_quality_findings_mean"),
            ):
                entry[summary_key] = mean_metric(key)
            known_usage = [r for r in config_results if r.usage_known]
            if known_usage and len(known_usage) == total:
                entry["input_tokens_total"] = sum(int(r.usage.get("input_tokens", 0)) for r in known_usage)
                entry["output_tokens_total"] = sum(int(r.usage.get("output_tokens", 0)) for r in known_usage)
                entry["total_tokens_total"] = sum(int(r.usage.get("total_tokens", 0)) for r in known_usage)
            else:
                entry["input_tokens_total"] = None
                entry["output_tokens_total"] = None
                entry["total_tokens_total"] = None
                entry["tokens_note"] = "tokens unknown for one or more tasks (not reported by runner); not treated as zero"
            costs = [r.estimated_cost for r in config_results]
            if config.has_pricing and all(r.usage_known for r in config_results) and all(c is not None for c in costs):
                entry["estimated_cost_total"] = round(sum(c or 0.0 for c in costs), 6)
                entry["estimated_cost_currency"] = config.price_currency
                entry["cost_note"] = f"user-configured prices ({config.price_source}, retrieved {config.price_retrieved_at}); estimate, not an invoice"
            else:
                entry["estimated_cost_total"] = None
                entry["estimated_cost_currency"] = config.price_currency
                entry["cost_note"] = "cost unknown: pricing not configured or token usage missing for one or more tasks (not zero)"
            summary[config.id] = entry
        report = EvalReport(
            created_at=_now_iso(),
            suite_version=SUITE_VERSION,
            configs=[cfg.to_public_dict() for cfg in self.configs],
            tasks=[task.describe() for task in self.tasks],
            results=results,
            summary=summary,
        )
        if self.report_dir is not None:
            report.save(self.report_dir)
        return report


def evaluate(
    configs: list[EvalConfig],
    *,
    tasks: list[str] | None = None,
    keep_workspaces: bool = False,
    report_dir: str | Path | None = None,
) -> EvalReport:
    selected = [get_task(task_id) for task_id in tasks] if tasks else None
    return EvalSuiteRunner(configs, tasks=selected, keep_workspaces=keep_workspaces, report_dir=report_dir).run()


def get_task(task_id: str) -> EvalTask:
    if task_id not in TASK_BY_ID:
        raise KeyError(f"unknown evaluation task: {task_id}; use --list to see available tasks")
    return TASK_BY_ID[task_id]


__all__ = [
    "AgentRunOutput",
    "CallableRunner",
    "CommandRunner",
    "EvalConfig",
    "EvalReport",
    "EvalResult",
    "EvalSuiteRunner",
    "METHODOLOGY",
    "SUITE_VERSION",
    "evaluate",
    "list_tasks",
    "load_eval_configs",
    "make_runner",
    "scrub_secrets",
    "write_prompt_file",
]
