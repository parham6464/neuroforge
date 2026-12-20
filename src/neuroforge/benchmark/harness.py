"""Benchmark harness: same task, same fixture, explicit measured metrics."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

METHODOLOGY_NOTE = (
    "These built-in benchmarks compare deterministic NeuroForge engines with a deliberately naive baseline on identical "
    "fixtures. They do NOT measure DeepSeek vs Claude or any LLM. LLM A/B evaluation (raw model vs skills vs NeuroForge) "
    "requires external runs using docs/BENCHMARKS.md; no such result is claimed here."
)


@dataclass
class BenchmarkCase:
    id: str
    title: str
    description: str
    evaluator: Callable[[str, Path], dict[str, float]]
    configs: tuple[str, ...] = ("naive", "neuroforge")


@dataclass
class BenchmarkResult:
    case_id: str
    config: str
    metrics: dict[str, float] = field(default_factory=dict)
    duration_ms: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BenchmarkReport:
    results: list[BenchmarkResult]
    summary: dict[str, dict[str, float]]
    created_at: str
    methodology: str = METHODOLOGY_NOTE

    def to_dict(self) -> dict[str, Any]:
        return {
            "created_at": self.created_at,
            "methodology": self.methodology,
            "results": [r.to_dict() for r in self.results],
            "summary": self.summary,
        }

    def to_markdown(self) -> str:
        lines = [
            "# NeuroForge Benchmark Report",
            "",
            f"Run at {self.created_at}",
            "",
            f"> {self.methodology}",
            "",
            "## Results",
            "",
            "| Case | Config | Metrics | Duration (ms) | Error |",
            "|---|---|---|---|---|",
        ]
        for result in self.results:
            metrics = ", ".join(f"{k}={v:.3f}" for k, v in sorted(result.metrics.items())) or "—"
            lines.append(f"| {result.case_id} | {result.config} | {metrics} | {result.duration_ms} | {result.error or '—'} |")
        lines += ["", "## Mean metrics across cases (where present)", "", "| Config | Mean metrics |", "|---|---|"]
        for config, values in self.summary.items():
            lines.append(f"| {config} | {', '.join(f'{k}={v:.3f}' for k, v in sorted(values.items())) or '—'} |")
        return "\n".join(lines) + "\n"


class BenchmarkHarness:
    def __init__(
        self,
        cases: list[BenchmarkCase],
        *,
        repo_root: str | Path | None = None,
        memory: Any = None,
    ) -> None:
        self.cases = cases
        self.repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[3]
        self.memory = memory

    def run(self, configs: list[str] | tuple[str, ...] | None = None) -> BenchmarkReport:
        results: list[BenchmarkResult] = []
        for case in self.cases:
            for config in configs or case.configs:
                started = time.perf_counter()
                try:
                    metrics = case.evaluator(config, self.repo_root)
                    error = None
                except Exception as exc:  # a broken evaluator is reported, never hidden
                    metrics, error = {}, f"{type(exc).__name__}: {exc}"
                results.append(
                    BenchmarkResult(
                        case_id=case.id,
                        config=config,
                        metrics={k: float(v) for k, v in metrics.items()},
                        duration_ms=int((time.perf_counter() - started) * 1000),
                        error=error,
                    )
                )
        summary: dict[str, dict[str, float]] = {}
        keys = sorted({key for result in results if result.metrics for key in result.metrics})
        for config in sorted({r.config for r in results}):
            config_results = [r.metrics for r in results if r.config == config and r.metrics]
            if not config_results:
                continue
            summary[config] = {}
            for key in keys:
                values = [m[key] for m in config_results if key in m]
                if values:
                    summary[config][key] = round(sum(values) / len(values), 4)
        report = BenchmarkReport(
            results=results,
            summary=summary,
            created_at=datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        )
        if self.memory is not None:
            self.memory.save_benchmark("benchmark-report", report.to_dict())
        return report


def prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4), "true_positives": float(tp), "false_positives": float(fp), "false_negatives": float(fn)}
