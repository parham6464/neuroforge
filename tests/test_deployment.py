"""Deployment readiness, capacity arithmetic and scaling roadmap tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from neuroforge.deployment.capacity import (
    CapacityInputs,
    CapacityPlanner,
    DeploymentAnalyzer,
    DeploymentReadiness,
    ScalingRoadmap,
)
from neuroforge.intelligence.architecture import ArchitectureDetector
from neuroforge.intelligence.codebase import CodebaseIndex


def test_capacity_estimate_is_transparent_when_only_calculated() -> None:
    estimate = CapacityPlanner().estimate(
        CapacityInputs(
            daily_active_users=5000, requests_per_session=20, peak_window_hours=8, peak_factor=3,
            avg_response_seconds=0.25, app_workers=4, threads_per_worker=1, safety_margin=0.7,
            db_max_connections=100, db_connections_per_worker=2, ram_gb=8,
        )
    )
    assert estimate.confidence == "calculations_only"
    assert "no load test was executed" in estimate.validation_status
    est = estimate.estimates
    assert est["theoretical_worker_rps"]["value"] == pytest.approx(16.0)
    assert est["sustainable_rps"]["value"] == pytest.approx(11.2)
    assert est["expected_peak_rps"]["value"] == pytest.approx(10.42, abs=0.01)
    assert est["supported_dau_estimate"]["value"] == 5376
    assert est["db_connections_required"]["value"] == 8 and est["db_connection_headroom"]["value"] == 92
    assert est["max_concurrent_requests_at_planning_rps"]["value"] == pytest.approx(2.8)
    assert estimate.bottlenecks == []
    assert estimate.assumptions["dau"] == 5000 and estimate.assumptions["per_user_rps"] == pytest.approx(0.00208, abs=1e-6)
    md = estimate.to_markdown()
    assert "# Deployment & Capacity Estimate" in md and "calculations_only" in md and "not measured" in md
    assert "Little" in md


def test_capacity_measured_throughput_increases_confidence_and_flags_db_bottleneck() -> None:
    estimate = CapacityPlanner().estimate(
        CapacityInputs(
            daily_active_users=5000, measured_rps=20.0, measured_p95_ms=180.0, safety_margin=0.7,
            app_workers=2, db_max_connections=3, db_connections_per_worker=2, ram_gb=4,
        )
    )
    assert estimate.confidence == "measured"
    assert "measured by a controlled load test" in estimate.validation_status and "p95 180.0 ms" in estimate.validation_status
    est = estimate.estimates
    assert est["sustainable_rps"]["value"] == pytest.approx(14.0)
    assert est["supported_dau_estimate"]["value"] == 6720
    assert est["db_connections_required"]["value"] == 4 and est["db_connection_headroom"]["value"] == -1
    assert est["headroom_vs_expected_peak"]["value"].startswith("74.4%")
    assert any("Database connections" in b for b in estimate.bottlenecks)


def test_capacity_fallbacks_and_demand_exceeding_supply() -> None:
    from_mau = CapacityPlanner().estimate(CapacityInputs(monthly_active_users=10_000, app_workers=4))
    assert from_mau.assumptions["dau"] == pytest.approx(2000) and "MAU x 0.20" in from_mau.assumptions["dau_basis"]
    from_registered = CapacityPlanner().estimate(CapacityInputs(registered_users=50_000, app_workers=4))
    assert from_registered.assumptions["dau"] == pytest.approx(5000) and "registered users x 0.10" in from_registered.assumptions["dau_basis"]
    overloaded = CapacityPlanner().estimate(
        CapacityInputs(daily_active_users=50_000, avg_response_seconds=1.5, app_workers=1, threads_per_worker=1, ram_gb=4)
    )
    assert any("exceeds planned capacity" in b for b in overloaded.bottlenecks)
    assert any("Average response time above 1s" in b for b in overloaded.bottlenecks)
    no_inputs = CapacityPlanner().estimate(CapacityInputs(app_workers=4))
    assert "expected_peak_rps" not in no_inputs.estimates and no_inputs.assumptions["dau"] is None
    assert no_inputs.estimates["sustainable_rps"]["value"] == pytest.approx(4 * 1 / 0.25 * 0.7)
    assert "No measured throughput" in " ".join(no_inputs.notes)


def test_deployment_readiness_on_sample_django(sample_django: Path, tmp_path: Path) -> None:
    index = CodebaseIndex(sample_django, state_dir=tmp_path / "idx")
    index.build()
    profile = ArchitectureDetector().detect(index)
    report = DeploymentReadiness().assess(sample_django, profile, index=index)
    statuses = {item.id: item.status for item in report.items}
    assert statuses["env_secrets"] == "pass"
    assert statuses["debug_off"] == "pass" and statuses["allowed_hosts"] == "pass"
    assert statuses["secure_cookie"] == "pass"
    assert statuses["tests"] == "pass"
    assert statuses["docker"] == "fail" and statuses["ci"] == "fail"
    assert statuses["health_endpoint"] == "fail" and statuses["backups"] == "fail"
    assert statuses["reverse_proxy"] == "unknown"
    markdown = report.to_markdown()
    assert "# Deployment Readiness" in markdown and "**Passed:**" in markdown and "Health/readiness endpoint" in markdown
    hints = DeploymentAnalyzer().analyze(sample_django, profile)
    assert set(hints) == {"worker_config", "database", "cache_queue", "static_media", "external_services", "server_hints"}
    assert "PostgreSQL" in hints["database"]
    index.close()


def test_deployment_readiness_flags_insecure_settings(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    (project / "config").mkdir(parents=True)
    settings = "DEBUG" + " = True\n" + "ALLOWED_HOSTS = " + "['*']\n"
    (project / "config" / "settings.py").write_text(settings, encoding="utf-8")
    (project / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    index = CodebaseIndex(project, state_dir=tmp_path / "idx")
    index.build()
    profile = ArchitectureDetector().detect(index)
    report = DeploymentReadiness().assess(project, profile, index=index)
    statuses = {item.id: item.status for item in report.items}
    assert statuses["debug_off"] == "fail" and statuses["allowed_hosts"] == "fail"
    assert statuses["env_secrets"] == "fail" and statuses["gitignore_env"] == "fail"
    assert statuses["secure_cookie"] == "fail"
    index.close()


def test_scaling_roadmap_has_stages_triggers_and_no_premature_kubernetes() -> None:
    roadmap_helper = ScalingRoadmap()
    roadmap = roadmap_helper.roadmap(current_stage=2, measured_rps=12.5)
    assert roadmap["current_stage"] == 2 and roadmap["measured_rps"] == 12.5
    assert len(roadmap["stages"]) == 6
    assert "measured or explicit requirement" in roadmap["principle"]
    for stage in roadmap["stages"]:
        assert {"stage", "name", "infrastructure", "move_when"} <= set(stage)
        assert stage["move_when"] and stage["infrastructure"]
    assert roadmap["stages"][0]["stage"] == 1 and "Single VPS" in roadmap["stages"][0]["name"]
    assert "Kubernetes" in roadmap["stages"][-1]["infrastructure"]
    markdown = roadmap_helper.to_markdown(roadmap)
    assert "# Scaling Roadmap" in markdown and "Current stage: **2**" in markdown and "## Stage 6" in markdown
    assert "Move to next stage when" in markdown
