"""Benchmark harness tests: honest baseline comparisons on the sample Django fixture."""

from __future__ import annotations

import json
from pathlib import Path

from neuroforge.benchmark.harness import BenchmarkCase, BenchmarkHarness
from neuroforge.benchmark.tasks import builtin_cases
from neuroforge.memory.store import ProjectMemory


def test_builtin_benchmarks_measure_naive_vs_neuroforge(repo_root: Path, tmp_path: Path) -> None:
    cases = builtin_cases()
    assert [c.id for c in cases] == ["impact_analysis", "implicit_requirements", "architecture_detection"]
    memory = ProjectMemory(tmp_path / "memory", tmp_path)
    report = BenchmarkHarness(cases, repo_root=repo_root, memory=memory).run()
    results = {(r.case_id, r.config): r for r in report.results}
    assert len(results) == 6 and all(r.error is None for r in report.results)

    impact_nf = results[("impact_analysis", "neuroforge")].metrics
    impact_naive = results[("impact_analysis", "naive")].metrics
    assert impact_nf["recall"] == 1.0 and impact_nf["precision"] == 1.0 and impact_nf["f1"] == 1.0
    assert impact_nf["true_positives"] == 7.0 and impact_nf["false_positives"] == 0.0
    assert impact_naive["recall"] == 0.0 and impact_naive["f1"] == 0.0

    product_nf = results[("implicit_requirements", "neuroforge")].metrics
    product_naive = results[("implicit_requirements", "naive")].metrics
    assert product_nf["critical_requirement_recall"] == 1.0 and product_nf["recall"] == 1.0
    assert 0 < product_nf["precision"] < 1, "extra valid requirements outside the narrow expected set count as false positives"
    assert product_naive["recall"] == 0.0 and product_naive["f1"] == 0.0
    assert product_nf["true_positives"] == 8.0

    arch_nf = results[("architecture_detection", "neuroforge")].metrics
    arch_naive = results[("architecture_detection", "naive")].metrics
    assert arch_nf["f1"] == 1.0 and arch_nf["true_positives"] == 3.0
    assert arch_naive["f1"] == 0.0

    assert set(report.summary) == {"naive", "neuroforge"}
    assert report.summary["neuroforge"]["f1"] > report.summary["naive"]["f1"]
    assert report.summary["naive"]["f1"] == 0.0
    assert "do NOT measure" in report.methodology and "DeepSeek" in report.methodology
    markdown = report.to_markdown()
    assert "# NeuroForge Benchmark Report" in markdown and "| impact_analysis | neuroforge |" in markdown
    assert "do NOT measure DeepSeek vs Claude" in markdown

    payload = report.to_dict()
    assert json.dumps(payload)
    assert payload["created_at"] and len(payload["results"]) == 6
    assert memory.stats()["benchmarks"] == 1
    saved = list((memory.base / "benchmarks").glob("*.json"))
    assert saved and json.loads(saved[0].read_text(encoding="utf-8"))["methodology"] == report.methodology
    for result in report.results:
        assert result.duration_ms >= 0


def test_harness_reports_broken_evaluators_and_handles_custom_configs(repo_root: Path, tmp_path: Path) -> None:
    def good(config: str, root: Path) -> dict[str, float]:
        return {"score": 1.0 if config == "a" else 0.5}

    def broken(config: str, root: Path) -> dict[str, float]:
        raise RuntimeError("fixture missing")

    cases = [
        BenchmarkCase("good_case", "Good", "desc", good, configs=("a", "b")),
        BenchmarkCase("broken_case", "Broken", "desc", broken, configs=("a",)),
    ]
    report = BenchmarkHarness(cases, repo_root=repo_root).run()
    by_key = {(r.case_id, r.config): r for r in report.results}
    assert by_key[("good_case", "a")].metrics == {"score": 1.0}
    assert by_key[("broken_case", "a")].metrics == {} and "RuntimeError: fixture missing" in by_key[("broken_case", "a")].error
    assert report.summary["a"]["score"] == 1.0
    assert "broken_case" in report.to_markdown()
    # an evaluator rejecting an unsupported config is reported as an error, not silently scored
    def strict(config: str, root: Path) -> dict[str, float]:
        if config != "neuroforge":
            raise ValueError(f"unknown config: {config}")
        return {"x": 1.0}

    only_c = BenchmarkHarness([BenchmarkCase("c", "C", "desc", strict, configs=("neuroforge",))], repo_root=repo_root).run(configs=["naive"])
    assert only_c.results[0].error is not None and "unknown config: naive" in only_c.results[0].error
