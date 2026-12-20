"""Deployment cost, strategy, runbook and extended capacity tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from neuroforge.deployment.capacity import CapacityInputs, CapacityPlanner
from neuroforge.deployment.cost import CostEstimator, PriceCatalog, Workload
from neuroforge.deployment.runbook import RunbookGenerator
from neuroforge.deployment.strategy import StrategyAdvisor, StrategyContext
from neuroforge.intelligence.architecture import ArchitectureDetector
from neuroforge.intelligence.codebase import CodebaseIndex
from neuroforge.orchestrator import NeuroForge

FIXTURE_PRICES = {
    "app_server_small": 10.0,
    "app_server_medium": 20.0,
    "app_server_large": 40.0,
    "load_balancer": 5.0,
    "managed_postgres_small": 15.0,
    "managed_postgres_medium": 30.0,
    "managed_postgres_ha": 60.0,
    "postgres_replica": 25.0,
    "redis_small": 8.0,
    "worker_small": 6.0,
    "monitoring": 4.0,
    "object_storage_gb": 0.02,
    "backup_storage_gb": 0.01,
    "log_storage_gb": 0.03,
    "cdn_egress_gb": 0.05,
    "ai_input_million_tokens": 2.0,
    "ai_output_million_tokens": 8.0,
}


def catalog(prices: dict[str, float] | None = None, *, currency: str = "USD", source: str = "unit-test fixture quote (not live pricing)", retrieved_at: str = "2026-12-20") -> PriceCatalog:
    data = {
        "currency": currency,
        "source": source,
        "retrieved_at": retrieved_at,
        "prices": {
            key: {"unit": "fixture_unit", "unit_price": value, "label": key.replace("_", " ").title()}
            for key, value in (prices if prices is not None else FIXTURE_PRICES).items()
        },
    }
    return PriceCatalog.from_dict(data)


def test_price_catalog_requires_real_dated_prices_and_template_loads_without_fabricated_values() -> None:
    with pytest.raises(ValueError):
        PriceCatalog.from_dict({"prices": {"app_server_small": {"unit_price": 10}}})
    with pytest.raises(ValueError):
        PriceCatalog.from_dict({"source": "s", "retrieved_at": "2026-01-01", "prices": {"x": {"unit_price": -1, "unit": "u"}}})
    with pytest.raises(ValueError):
        PriceCatalog.from_dict({"source": "s", "retrieved_at": "2026-01-01", "prices": {"x": {"unit_price": None, "unit": "u"}}})
    with pytest.raises(ValueError):
        PriceCatalog.from_dict({"source": "s", "retrieved_at": "2026-01-01", "prices": {"x": {"unit_price": 1, "unit": "u", "price_type": "made_up"}}})
    template = Path(__file__).resolve().parents[1] / "examples" / "pricing.template.yaml"
    empty = PriceCatalog.from_file(template)
    assert empty.prices == {}
    report = CostEstimator().estimate(empty, Workload(storage_gb=5, backup_copies=0, log_gb_per_month=0))
    assert all(not tier.complete and tier.monthly_total is None for tier in report.tiers)
    assert all("object_storage_gb" in tier.missing_resources for tier in report.tiers)
    assert all("Redis" not in line.label for tier in report.tiers for line in tier.lines if line.quantity == 0)
    assert "not live provider quotes" in report.to_markdown()


def test_cost_estimator_tiers_math_and_source_provenance() -> None:
    catalog_obj = catalog()
    workload = Workload(
        daily_active_users=1000,
        requests_per_session=20,
        peak_rps=100,
        storage_gb=100,
        egress_gb_per_month=200,
        log_gb_per_month=2,
        retention_months=3,
        backup_ratio=0.5,
        backup_copies=2,
        ai_input_tokens_per_month=2_000_000,
        ai_output_tokens_per_month=500_000,
        background_jobs_per_day=2880,
        avg_job_seconds=2.0,
    )
    report = CostEstimator().estimate(catalog_obj, workload)
    assert report.currency == "USD" and report.price_types_present == ["user_configured"]
    tiers = {tier.tier: tier for tier in report.tiers}
    assert list(tiers) == ["minimum_viable", "recommended_production", "growth", "high_availability"]
    assert all(tier.complete for tier in tiers.values())
    # common: storage 2.0 + backup 1.0 + logs 0.18 + cdn 10.0 + ai in 4.0 + ai out 4.0 = 21.18
    assert tiers["minimum_viable"].monthly_total == pytest.approx(4 * 10 + 15 + 21.18)
    assert tiers["recommended_production"].monthly_total == pytest.approx(2 * 20 + 5 + 30 + 8 + 6 + 21.18 + 4)
    assert tiers["growth"].monthly_total == pytest.approx(3 * 40 + 5 + 30 + 25 + 8 + 12 + 21.18 + 4)
    assert tiers["high_availability"].monthly_total == pytest.approx(4 * 20 + 5 + 60 + 25 + 8 + 12 + 21.18 + 4)
    assert tiers["growth"].annual_total == pytest.approx(tiers["growth"].monthly_total * 12)
    ai_line = next(line for line in tiers["minimum_viable"].lines if line.resource == "ai_input_million_tokens")
    assert ai_line.quantity == 2.0 and ai_line.monthly_cost == 4.0 and "fixture" in ai_line.source and ai_line.retrieved_at == "2026-12-20"
    assert report.prices_source.startswith("unit-test fixture") and report.prices_retrieved_at == "2026-12-20"
    assert report.assumptions["backup_gb"] == 100.0 and report.assumptions["log_storage_gb"] == 6.0
    md = report.to_markdown()
    assert "# Infrastructure Cost Estimate" in md and "not live provider quotes" in md and "Recommended production" in md and "fixture_unit" in md


def test_cost_estimator_missing_currency_mismatch_and_partial_totals_are_unknown_not_zero() -> None:
    reduced = {k: v for k, v in FIXTURE_PRICES.items() if k not in {"redis_small", "ai_output_million_tokens"}}
    workload = Workload(storage_gb=10, egress_gb_per_month=0, ai_output_tokens_per_month=500_000, background_jobs_per_day=100)
    report = CostEstimator().estimate(catalog(reduced), workload)
    tiers = {tier.tier: tier for tier in report.tiers}
    rec = tiers["recommended_production"]
    assert not rec.complete and "redis_small" in rec.missing_resources and "ai_output_million_tokens" in rec.missing_resources
    assert rec.monthly_total is not None and rec.monthly_total > 0  # partial priced lines only, explicitly incomplete
    missing_line = next(line for line in rec.lines if line.resource == "redis_small")
    assert missing_line.priced is False and missing_line.monthly_cost is None and "no price entry" in missing_line.missing_reason
    rendered = report.to_markdown()
    assert "(partial)" in rendered and "unknown (no price entry" in rendered
    assert "CDN / egress bandwidth" not in " ".join(line.label for line in rec.lines)

    eur = catalog(currency="EUR")
    mixed = CostEstimator().estimate(eur, Workload(storage_gb=5, backup_copies=0, log_gb_per_month=0), currency="USD")
    tier = mixed.tiers[0]
    assert not tier.complete and tier.monthly_total is None
    first_priced = next(line for line in tier.lines if line.resource == "app_server_small")
    assert "currency mismatch" in first_priced.missing_reason and "EUR" in first_priced.missing_reason and first_priced.priced is False
    assert "No currency conversion" in " ".join(mixed.caveats) or "No currency conversion" in " ".join(report.caveats)


def test_strategy_advisor_is_proportional_and_trigger_driven() -> None:
    advisor = StrategyAdvisor()
    simple = advisor.recommend(StrategyContext(team_size=1, managed_services_allowed=True))
    assert simple["recommended"] == "separated_app_db"
    assert "complexity" in simple["summary"]

    no_managed = advisor.recommend(StrategyContext(team_size=1, managed_services_allowed=False))
    assert no_managed["recommended"] == "docker_compose"
    assert "without a managed platform" in " ".join(no_managed["ranked"][0]["reasons"])

    single_only = advisor.recommend(StrategyContext(team_size=1, managed_services_allowed=False, is_web_app=False))
    assert single_only["recommended"] in {"docker_compose", "single_vps"}

    ha = advisor.recommend(
        StrategyContext(
            team_size=6, service_count=5, managed_services_allowed=True, zero_downtime_required=True,
            multi_region_required=True, compliance_or_data_residency=True, expected_dau=150_000, has_background_jobs=True,
        )
    )
    assert ha["recommended"] == "orchestration_ha"
    ranked = {item["id"]: item for item in ha["ranked"]}
    assert ranked["orchestration_ha"]["fit"] == "recommended" and ranked["orchestration_ha"]["score"] > ranked["single_vps"]["score"]
    growth = advisor.recommend(
        StrategyContext(team_size=3, managed_services_allowed=True, zero_downtime_required=True, expected_dau=30_000, peak_rps=90, has_background_jobs=True)
    )
    assert growth["recommended"] in {"multiple_app_load_balancer", "managed_paas"}
    assert "complexity" in StrategyAdvisor.to_markdown(growth) and "Ranked options" in StrategyAdvisor.to_markdown(growth)


def test_runbook_generation_is_grounded_unexecuted_and_lists_readiness_gaps(sample_django: Path, tmp_path: Path) -> None:
    index = CodebaseIndex(sample_django, state_dir=tmp_path / "idx")
    index.build()
    profile = ArchitectureDetector().detect(index)
    from neuroforge.deployment.capacity import DeploymentReadiness

    readiness = DeploymentReadiness().assess(sample_django, profile, index=index)
    runbook = RunbookGenerator().generate(strategy_id="auto", profile=profile, readiness=readiness, project_name="Sample Orders")
    assert runbook.executed is False and runbook.strategy_id in {"separated_app_db", "docker_compose", "managed_paas"}
    titles = [section.title for section in runbook.sections]
    assert any("Backup and restore" in title for title in titles) and any("Rollback" in title for title in titles)
    assert any("monitoring" in title.lower() for title in titles) and any("Open readiness gaps" in title for title in titles)
    assert runbook.readiness_failed and any("Health/readiness endpoint" in item for item in runbook.readiness_failed)
    assert "Django" in runbook.to_markdown()
    md = runbook.to_markdown()
    assert "No command in this runbook was executed" in md and "<placeholder>" in md and "<health-path>" in md
    assert "python manage.py migrate --noinput" in md and "flutter build apk --release" not in md
    data = runbook.to_dict()
    assert data["executed"] is False and data["strategy_id"] == runbook.strategy_id and len(data["sections"]) >= 10
    explicit = RunbookGenerator().generate(strategy_id="single_vps", profile=profile, readiness=readiness)
    assert explicit.strategy_id == "single_vps" and explicit.warnings
    with pytest.raises(ValueError):
        RunbookGenerator().generate(strategy_id="kubernetes-magic", profile=profile)
    index.close()


def test_extended_capacity_models_queue_websockets_memory_network_and_saturation() -> None:
    estimate = CapacityPlanner().estimate(
        CapacityInputs(
            daily_active_users=10_000, requests_per_session=20, peak_window_hours=8, peak_factor=3,
            avg_response_seconds=0.25, app_workers=4, threads_per_worker=2, ram_gb=8, db_max_connections=100,
            db_connections_per_worker=2, safety_margin=0.7,
            background_jobs_per_day=28_800, avg_job_seconds=5.0, job_workers=1, job_peak_multiplier=3.0, queue_max_depth=100,
            websocket_concurrent=1000, memory_per_worker_mb=300, avg_response_kb=100, bandwidth_mbps=10,
            db_queries_per_request=4, db_query_p95_ms=500,
        )
    )
    est = estimate.estimates
    assert est["expected_peak_rps"]["value"] == pytest.approx(20.83, abs=0.01)
    assert est["background_job_arrival_per_second_peak"]["value"] == pytest.approx(3.0)
    assert est["background_job_workers_required"]["value"] == 19
    assert est["background_job_throughput_per_second"]["value"] == pytest.approx(0.16)
    assert est["background_queue_backlog_growth_per_hour"]["value"] == pytest.approx((3.0 - 0.16) * 3600, rel=0.01)
    assert est["db_queries_per_second_at_peak"]["value"] == pytest.approx(83.33, abs=0.05)
    assert est["network_mbps_required_at_peak"]["value"] == pytest.approx(16.28, abs=0.05)
    assert est["estimated_ram_required_gb"]["value"] == pytest.approx(4 * 2 * 300 / 1024 + 1000 * 20 / 1024 / 1024 + 1.0, abs=0.02)
    assert est["websocket_memory_required_gb"]["value"] == pytest.approx(0.019, abs=0.002)
    assert est["db_query_p95_share_of_avg_response"]["value"] == "200.0%"
    assert any("Background queue" in b for b in estimate.bottlenecks)
    assert any("Queue depth may exceed 100" in b for b in estimate.bottlenecks)
    assert any("Peak network throughput estimate" in b for b in estimate.bottlenecks)
    assert any("Slow query p95" in b for b in estimate.bottlenecks)
    assert not any("Estimated RAM need" in b for b in estimate.bottlenecks)
    resources = {row["resource"]: row for row in estimate.saturation["resources"]}
    assert {"app worker time (RPS)", "database connections", "RAM", "network bandwidth", "background job workers"} <= set(resources)
    assert resources["background job workers"]["utilisation_pct"] == pytest.approx(1875.0)
    assert "background job workers" in estimate.saturation["first_saturated"]
    md = estimate.to_markdown()
    assert "Saturation view" in md and "background job workers" in md and "estimated_ram_required_gb" in estimate.to_dict()["estimates"]


def test_deployment_intelligence_integrates_with_orchestrator_and_cli(sample_django: Path, tmp_path: Path) -> None:
    project = tmp_path / "proj"
    import shutil

    shutil.copytree(sample_django, project, ignore=shutil.ignore_patterns(".neuroforge", "__pycache__", "*.pyc"))
    nf = NeuroForge(project)
    strategy = nf.deployment_strategy(StrategyContext(team_size=1, managed_services_allowed=True, zero_downtime_required=True))
    assert strategy["strategy"]["recommended"] in {"separated_app_db", "managed_paas", "multiple_app_load_balancer"}
    rb = nf.runbook(strategy="auto", project_name="Demo")
    assert rb["runbook"]["executed"] is False and "Django" in rb["markdown"]
    prices = tmp_path / "prices.yaml"
    prices.write_text(
        "currency: USD\nsource: unit test fixture\nretrieved_at: '2026-12-20'\nprices:\n  app_server_small:\n    unit: server_month\n    unit_price: 10\n",
        encoding="utf-8",
    )
    cost_data = nf.cost_estimate(prices, workload=Workload(storage_gb=1, backup_copies=0, log_gb_per_month=0))
    assert cost_data["report"]["currency"] == "USD" and cost_data["report"]["tiers"][0]["complete"] is False
    assert "unknown" in cost_data["markdown"]
    from typer.testing import CliRunner

    from neuroforge.cli import app

    runner = CliRunner()
    res = runner.invoke(app, ["cost", "--prices", str(prices), "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["currency"] == "USD"
    out_file = tmp_path / "RUNBOOK.md"
    res2 = runner.invoke(app, ["runbook", "--project", str(project), "--output", str(out_file), "--json"])
    assert res2.exit_code == 0, res2.output
    assert json.loads(res2.stdout)["executed"] is False and out_file.read_text(encoding="utf-8").startswith("# Deployment Runbook")
    res3 = runner.invoke(app, ["deploy-strategy", "--multi-region", "--compliance", "--team-size", "6", "--services", "5", "--json"])
    assert res3.exit_code == 0 and json.loads(res3.stdout)["recommended"] == "orchestration_ha"
