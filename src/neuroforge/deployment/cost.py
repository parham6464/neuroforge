"""Transparent infrastructure cost estimation from user-supplied, dated price data.

No live provider prices are invented or fetched. Every priced line carries its
source and retrieval date; missing prices are reported as unknown, never zero.
No currency conversion is performed.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

PRICE_TYPES = {"user_configured", "live_snapshot", "estimate"}
TIER_ORDER = ("minimum_viable", "recommended_production", "growth", "high_availability")
TIER_TITLES = {
    "minimum_viable": "Minimum viable",
    "recommended_production": "Recommended production",
    "growth": "Growth",
    "high_availability": "High availability",
}


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class ResourcePrice:
    resource: str
    unit: str
    unit_price: float
    currency: str = "USD"
    source: str = ""
    retrieved_at: str = ""
    label: str = ""
    price_type: str = "user_configured"
    notes: str = ""

    def validate(self) -> ResourcePrice:
        if not self.resource.strip() or not self.unit.strip():
            raise ValueError("each price needs a resource key and unit")
        if self.unit_price < 0:
            raise ValueError(f"price for {self.resource} cannot be negative")
        if not self.source.strip() or not self.retrieved_at.strip():
            raise ValueError(f"price for {self.resource} must include source and retrieved_at")
        if self.price_type not in PRICE_TYPES:
            raise ValueError(f"price_type for {self.resource} must be one of {sorted(PRICE_TYPES)}")
        return self

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PriceCatalog:
    currency: str = "USD"
    source: str = ""
    retrieved_at: str = ""
    prices: dict[str, ResourcePrice] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PriceCatalog:
        if not isinstance(data, dict):
            raise ValueError("price catalog must be an object")
        currency = str(data.get("currency") or "USD").upper()
        default_source = str(data.get("source") or "")
        default_date = str(data.get("retrieved_at") or "")
        raw_prices = data.get("prices") or {}
        if not isinstance(raw_prices, dict):
            raise ValueError("price catalog needs a 'prices' mapping")
        prices: dict[str, ResourcePrice] = {}
        for key, raw in raw_prices.items():
            if not isinstance(raw, dict):
                raise ValueError(f"price for {key} must be an object")
            item = dict(raw)
            item.setdefault("source", default_source)
            item.setdefault("retrieved_at", default_date)
            entry = ResourcePrice(
                resource=str(key),
                unit=str(item.get("unit") or "unit"),
                unit_price=float(item.get("unit_price")) if item.get("unit_price") is not None else 0.0,
                currency=str(item.get("currency") or currency).upper(),
                source=str(item.get("source") or ""),
                retrieved_at=str(item.get("retrieved_at") or ""),
                label=str(item.get("label") or key),
                price_type=str(item.get("price_type") or "user_configured"),
                notes=str(item.get("notes") or ""),
            )
            if raw.get("unit_price") is None:
                raise ValueError(f"price for {key} is empty; fill it from your provider quote or remove the entry")
            prices[key] = entry.validate()
        return cls(currency=currency, source=default_source, retrieved_at=default_date, prices=prices)

    @classmethod
    def from_file(cls, path: str | Path) -> PriceCatalog:
        file = Path(path)
        if not file.is_file():
            raise FileNotFoundError(f"price catalog not found: {file}")
        text = file.read_text(encoding="utf-8")
        data = yaml.safe_load(text) if file.suffix.lower() in {".yaml", ".yml"} else json.loads(text)
        return cls.from_dict(data or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "currency": self.currency,
            "source": self.source,
            "retrieved_at": self.retrieved_at,
            "prices": {key: item.to_dict() for key, item in self.prices.items()},
        }


@dataclass
class Workload:
    product_type: str = "internal"
    daily_active_users: int | None = None
    monthly_active_users: int | None = None
    requests_per_session: float = 20.0
    requests_per_month_override: float | None = None
    peak_rps: float | None = None
    storage_gb: float = 10.0
    egress_gb_per_month: float = 0.0
    log_gb_per_month: float = 1.0
    retention_months: int = 3
    backup_ratio: float = 0.5
    backup_copies: int = 2
    ai_input_tokens_per_month: int = 0
    ai_output_tokens_per_month: int = 0
    background_jobs_per_day: int = 0
    avg_job_seconds: float = 2.0
    peak_window_hours: float = 8.0

    def normalized(self) -> Workload:
        if self.storage_gb < 0 or self.egress_gb_per_month < 0 or self.log_gb_per_month < 0 or self.retention_months < 0:
            raise ValueError("storage, egress, log volume and retention cannot be negative")
        if self.backup_ratio < 0 or self.backup_copies < 0 or self.requests_per_session < 0:
            raise ValueError("backup ratio/copies and requests per session cannot be negative")
        if self.avg_job_seconds < 0 or self.background_jobs_per_day < 0:
            raise ValueError("background job inputs cannot be negative")
        return self

    def requests_per_month(self) -> float | None:
        if self.requests_per_month_override is not None:
            return self.requests_per_month_override
        dau = self.daily_active_users
        if dau is None and self.monthly_active_users is not None:
            dau = self.monthly_active_users * 0.2
        if dau is None:
            return None
        return dau * 30 * self.requests_per_session

    def workers_required(self) -> int:
        if self.background_jobs_per_day <= 0:
            return 0
        peak_jobs = self.background_jobs_per_day * 3.0  # peak multiplier assumption
        window = max(self.peak_window_hours, 0.1) * 3600
        return max(1, math.ceil(peak_jobs * self.avg_job_seconds / window))

    def backup_gb(self) -> float:
        return self.storage_gb * self.backup_ratio * self.backup_copies

    def log_storage_gb(self) -> float:
        return self.log_gb_per_month * self.retention_months


@dataclass
class CostLine:
    resource: str
    label: str
    quantity: float
    unit: str
    unit_price: float | None = None
    monthly_cost: float | None = None
    currency: str = ""
    source: str = ""
    retrieved_at: str = ""
    price_type: str = "user_configured"
    priced: bool = False
    missing_reason: str = ""
    quantity_basis: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TierCost:
    tier: str
    title: str
    description: str
    lines: list[CostLine] = field(default_factory=list)
    monthly_total: float | None = None
    annual_total: float | None = None
    complete: bool = False
    missing_resources: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tier": self.tier,
            "title": self.title,
            "description": self.description,
            "lines": [line.to_dict() for line in self.lines],
            "monthly_total": self.monthly_total,
            "annual_total": self.annual_total,
            "complete": self.complete,
            "missing_resources": self.missing_resources,
        }


@dataclass
class CostReport:
    created_at: str
    currency: str
    prices_source: str
    prices_retrieved_at: str
    assumptions: dict[str, Any]
    tiers: list[TierCost] = field(default_factory=list)
    caveats: list[str] = field(default_factory=list)
    price_types_present: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "created_at": self.created_at,
            "currency": self.currency,
            "prices_source": self.prices_source,
            "prices_retrieved_at": self.prices_retrieved_at,
            "assumptions": self.assumptions,
            "tiers": [tier.to_dict() for tier in self.tiers],
            "caveats": self.caveats,
            "price_types_present": self.price_types_present,
        }

    def to_markdown(self) -> str:
        lines = [
            "# Infrastructure Cost Estimate",
            "",
            f"- **Created:** {self.created_at}",
            f"- **Currency:** `{self.currency}` (no FX conversion performed)",
            f"- **Price source:** {self.prices_source or 'see each line'} (retrieved {self.prices_retrieved_at or 'per line'})",
            f"- **Price types present:** {', '.join(self.price_types_present) or 'none'}",
            "",
            "> These are estimates from the supplied, dated price catalog, not live provider quotes or invoices. Missing prices are reported as unknown, never as zero.",
            "",
            "## Tier summary (monthly)",
            "| Tier | Monthly total | Annual total | Complete | Missing prices |",
            "|---|---:|---:|---|---|",
        ]
        for tier in self.tiers:
            total = f"{tier.monthly_total:.2f} {self.currency}" if tier.monthly_total is not None else "unknown"
            annual = f"{tier.annual_total:.2f} {self.currency}" if tier.annual_total is not None else "unknown"
            if tier.monthly_total is not None and not tier.complete:
                total += " (partial)"
                annual = f"{tier.annual_total:.2f} {self.currency} (partial)" if tier.annual_total is not None else "unknown"
            missing = ", ".join(tier.missing_resources) or "—"
            lines.append(f"| {tier.title} | {total} | {annual} | {'yes' if tier.complete else 'no'} | {missing} |")
        lines.append("")
        for tier in self.tiers:
            lines += [f"## {tier.title}", tier.description, "", "| Resource | Quantity | Basis | Unit price | Monthly | Source (retrieved) |", "|---|---:|---|---:|---:|---|"]
            for line in tier.lines:
                price = f"{line.unit_price:.4f} {line.currency}/{line.unit}" if line.unit_price is not None else "missing"
                monthly = f"{line.monthly_cost:.2f} {line.currency}" if line.monthly_cost is not None else f"unknown ({line.missing_reason})"
                source = f"{line.source} ({line.retrieved_at})" if line.source else "—"
                lines.append(f"| {line.label} | {line.quantity:g} | {line.quantity_basis} | {price} | {monthly} | {source} |")
            lines.append("")
        lines += ["## Assumptions", *[f"- **{key}:** {value}" for key, value in self.assumptions.items()], "", "## Caveats", *[f"- {caveat}" for caveat in self.caveats]]
        return "\n".join(lines) + "\n"


def _app_count(peak_rps: float | None, capacity_per_server: float, minimum: int) -> tuple[int, str]:
    if peak_rps is None:
        return minimum, f"minimum {minimum}; no peak_rps supplied, size from load test before launch"
    return max(minimum, math.ceil(peak_rps / capacity_per_server)), f"ceil(peak_rps={peak_rps:g} / ~{capacity_per_server:g} req/s per server), minimum {minimum}"


class CostEstimator:
    """Computes tiered monthly estimates using only priced catalog entries."""

    TIER_DESCRIPTIONS = {
        "minimum_viable": "Single small app server, one managed database, object storage and backups. Suitable for launch and low traffic; not highly available.",
        "recommended_production": "At least two app servers behind a load balancer, managed database, Redis cache, optional background worker, object storage/CDN, backups, log retention and monitoring.",
        "growth": "Larger app servers, a read replica, more workers and monitoring for higher traffic and reporting load.",
        "high_availability": "Multi-zone app servers, HA database plus replica, Redis, workers, load balancer, backups and monitoring. Adopt only when downtime cost or requirements justify the operational cost.",
    }

    def estimate(self, catalog: PriceCatalog, workload: Workload | None = None, *, currency: str | None = None) -> CostReport:
        w = (workload or Workload()).normalized()
        target_currency = (currency or catalog.currency).upper()
        req_month = w.requests_per_month()
        backup_gb = w.backup_gb()
        log_gb = w.log_storage_gb()
        workers = w.workers_required()
        ai_input_units = w.ai_input_tokens_per_month / 1_000_000
        ai_output_units = w.ai_output_tokens_per_month / 1_000_000
        storage_basis = f"storage_gb={w.storage_gb:g}"

        def line(
            resource: str,
            quantity: float,
            *,
            basis: str,
            unit: str | None = None,
            default_label: str = "",
        ) -> CostLine:
            entry = catalog.prices.get(resource)
            if quantity <= 0:
                return CostLine(resource=resource, label=default_label or resource, quantity=0.0, unit=entry.unit if entry else (unit or "unit"), quantity_basis=basis, missing_reason="quantity is zero")
            if entry is None:
                return CostLine(resource=resource, label=default_label or resource, quantity=round(quantity, 6), unit=unit or "unit", quantity_basis=basis, missing_reason="no price entry for this resource")
            if entry.currency != target_currency:
                return CostLine(resource=resource, label=entry.label or default_label or resource, quantity=round(quantity, 6), unit=entry.unit, currency=entry.currency, source=entry.source, retrieved_at=entry.retrieved_at, price_type=entry.price_type, quantity_basis=basis, missing_reason=f"currency mismatch ({entry.currency} != {target_currency}); no FX conversion")
            cost = round(quantity * entry.unit_price, 2)
            return CostLine(
                resource=resource,
                label=entry.label or default_label or resource,
                quantity=round(quantity, 6),
                unit=entry.unit,
                unit_price=entry.unit_price,
                monthly_cost=cost,
                currency=entry.currency,
                source=entry.source,
                retrieved_at=entry.retrieved_at,
                price_type=entry.price_type,
                priced=True,
                quantity_basis=basis,
            )

        def common_storage(prefix: str = "") -> list[CostLine]:
            del prefix
            out = [line("object_storage_gb", w.storage_gb, basis=storage_basis, default_label="Object storage")]
            if backup_gb > 0:
                out.append(line("backup_storage_gb", backup_gb, basis=f"storage_gb {w.storage_gb:g} x backup_ratio {w.backup_ratio:g} x copies {w.backup_copies}", default_label="Backup storage"))
            out.append(line("log_storage_gb", log_gb, basis=f"log_gb_per_month {w.log_gb_per_month:g} x retention_months {w.retention_months}", default_label="Log storage"))
            if w.egress_gb_per_month > 0:
                out.append(line("cdn_egress_gb", w.egress_gb_per_month, basis=f"egress_gb_per_month={w.egress_gb_per_month:g}", default_label="CDN / egress bandwidth"))
            if ai_input_units > 0:
                out.append(line("ai_input_million_tokens", ai_input_units, basis=f"ai_input_tokens_per_month={w.ai_input_tokens_per_month}", default_label="AI API input tokens"))
            if ai_output_units > 0:
                out.append(line("ai_output_million_tokens", ai_output_units, basis=f"ai_output_tokens_per_month={w.ai_output_tokens_per_month}", default_label="AI API output tokens"))
            return out

        def worker_line(minimum: int) -> list[CostLine]:
            if workers <= 0:
                return []
            return [line("worker_small", max(minimum, workers), basis=f"max({minimum}, workers_required={workers}) from {w.background_jobs_per_day} jobs/day x 3 peak x {w.avg_job_seconds:g}s / {w.peak_window_hours:g}h window", default_label="Background worker")]

        mv_app_count, mv_basis = _app_count(w.peak_rps, 25.0, 1)
        prod_app_count, prod_basis = _app_count(w.peak_rps, 80.0, 2)
        growth_app_count, growth_basis = _app_count(w.peak_rps, 200.0, 3)
        ha_app_count, ha_basis = _app_count(w.peak_rps, 80.0, 4)

        tier_lines: dict[str, list[CostLine]] = {
            "minimum_viable": [
                line("app_server_small", mv_app_count, basis=mv_basis, default_label="Application server (small)"),
                line("managed_postgres_small", 1, basis="1 managed database instance", default_label="Managed PostgreSQL (small)"),
                *common_storage(),
            ],
            "recommended_production": [
                line("app_server_medium", prod_app_count, basis=prod_basis, default_label="Application server (medium)"),
                line("load_balancer", 1, basis="1 managed load balancer for 2+ app servers", default_label="Load balancer"),
                line("managed_postgres_medium", 1, basis="1 managed database instance (production sizing)", default_label="Managed PostgreSQL (medium)"),
                line("redis_small", 1, basis="1 managed cache instance", default_label="Managed Redis cache"),
                *worker_line(1),
                *common_storage(),
                line("monitoring", 1, basis="1 monitoring/alerting stack", default_label="Monitoring and alerting"),
            ],
            "growth": [
                line("app_server_large", growth_app_count, basis=growth_basis, default_label="Application server (large)"),
                line("load_balancer", 1, basis="1 load balancer", default_label="Load balancer"),
                line("managed_postgres_medium", 1, basis="1 primary database", default_label="Managed PostgreSQL (medium, primary)"),
                line("postgres_replica", 1, basis="1 read replica for reporting/read scaling", default_label="PostgreSQL read replica"),
                line("redis_small", 1, basis="1 managed cache instance", default_label="Managed Redis cache"),
                *worker_line(2),
                *common_storage(),
                line("monitoring", 1, basis="1 monitoring/alerting stack", default_label="Monitoring and alerting"),
            ],
            "high_availability": [
                line("app_server_medium", ha_app_count, basis=ha_basis, default_label="Application server (medium, multi-zone)"),
                line("load_balancer", 1, basis="1 highly available load balancer", default_label="Load balancer (HA)"),
                line("managed_postgres_ha", 1, basis="1 multi-zone HA database cluster", default_label="Managed PostgreSQL (HA)"),
                line("postgres_replica", 1, basis="1 read replica", default_label="PostgreSQL read replica"),
                line("redis_small", 1, basis="1 managed cache instance (HA recommended; price the HA SKU if required)", default_label="Managed Redis cache"),
                *worker_line(2),
                *common_storage(),
                line("monitoring", 1, basis="1 monitoring/alerting stack", default_label="Monitoring and alerting"),
            ],
        }

        tiers: list[TierCost] = []
        for tier_name in TIER_ORDER:
            lines = tier_lines[tier_name]
            priced_lines = [ln for ln in lines if ln.priced]
            unpriced_needed = [ln for ln in lines if not ln.priced and ln.quantity > 0]
            total = round(sum(ln.monthly_cost or 0.0 for ln in priced_lines), 2) if priced_lines else None
            if total is not None and unpriced_needed:
                pass  # partial total; flagged by complete=False and missing list
            missing = [ln.resource for ln in unpriced_needed]
            complete = not unpriced_needed
            tiers.append(
                TierCost(
                    tier=tier_name,
                    title=TIER_TITLES[tier_name],
                    description=self.TIER_DESCRIPTIONS[tier_name],
                    lines=lines,
                    monthly_total=total,
                    annual_total=round(total * 12, 2) if total is not None else None,
                    complete=complete,
                    missing_resources=missing,
                )
            )

        assumptions = {
            "dau": w.daily_active_users if w.daily_active_users is not None else (w.monthly_active_users * 0.2 if w.monthly_active_users is not None else None),
            "requests_per_month": req_month,
            "peak_rps": w.peak_rps,
            "storage_gb": w.storage_gb,
            "backup_gb": backup_gb,
            "log_storage_gb": log_gb,
            "egress_gb_per_month": w.egress_gb_per_month,
            "ai_input_tokens_per_month": w.ai_input_tokens_per_month,
            "ai_output_tokens_per_month": w.ai_output_tokens_per_month,
            "background_jobs_per_day": w.background_jobs_per_day,
            "worker_peak_multiplier_assumed": 3.0,
            "avg_job_seconds": w.avg_job_seconds,
            "server_sizing_heuristics_rps": {"minimum_viable_small": 25, "recommended_medium": 80, "growth_large": 200},
            "dau_to_mau_ratio_assumed": 0.2 if w.daily_active_users is None and w.monthly_active_users is not None else None,
        }
        caveats = [
            "Estimates come from the supplied price catalog; they are not live provider quotes or invoices.",
            "No currency conversion is performed; mismatched currencies are reported as missing.",
            "Monthly totals include priced resources only. A partial total is not a full cost and missing resources remain unknown.",
            "Server counts use simple peak-RPS heuristics; validate sizing with a load test and current provider pricing before committing spend.",
            "Egress is excluded unless egress_gb_per_month is supplied. Taxes, support plans, snapshots beyond the backup ratio and one-off migration labour are excluded.",
            "AI token cost depends on measured usage and the chosen model; unused/unpriced AI token lines are reported when tokens are supplied without a price.",
        ]
        if w.egress_gb_per_month <= 0:
            caveats.append("egress_gb_per_month was not supplied (0); CDN/bandwidth cost is not included.")
        types_present = sorted({ln.price_type for tier in tiers for ln in tier.lines if ln.priced})
        return CostReport(
            created_at=_now(),
            currency=target_currency,
            prices_source=catalog.source or "per-line sources",
            prices_retrieved_at=catalog.retrieved_at or "per line",
            assumptions=assumptions,
            tiers=tiers,
            caveats=caveats,
            price_types_present=types_present,
        )
