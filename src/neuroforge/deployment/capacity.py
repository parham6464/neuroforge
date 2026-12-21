"""Deployment readiness, capacity estimation and scaling roadmap."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

# Common starting heuristics from operational practice. They are estimates to be
# validated by a load test, never guarantees about a specific server.


@dataclass
class CapacityInputs:
    registered_users: int | None = None
    daily_active_users: int | None = None
    monthly_active_users: int | None = None
    requests_per_session: float = 20.0
    peak_window_hours: float = 8.0
    peak_factor: float = 3.0
    avg_response_seconds: float = 0.25
    app_workers: int = 4
    threads_per_worker: int = 1
    cpu_cores: int = 4
    ram_gb: float = 8.0
    db_max_connections: int = 100
    db_connections_per_worker: int = 2
    safety_margin: float = 0.7
    measured_rps: float | None = None
    measured_p95_ms: float | None = None
    concurrency_limit: int | None = None
    # Extended workload dimensions (all optional; outputs only appear when supplied)
    background_jobs_per_day: int = 0
    avg_job_seconds: float = 2.0
    job_workers: int | None = None
    job_peak_multiplier: float = 3.0
    job_worker_efficiency: float = 0.8
    queue_max_depth: int | None = None
    websocket_concurrent: int = 0
    websocket_memory_kb_each: float = 20.0
    memory_per_worker_mb: float | None = None
    avg_response_kb: float = 0.0
    bandwidth_mbps: float | None = None
    db_queries_per_request: float = 1.0
    db_query_p95_ms: float | None = None


@dataclass
class CapacityEstimate:
    assumptions: dict[str, Any]
    inputs: dict[str, Any]
    estimates: dict[str, Any]
    confidence: str  # estimates_only | calculations_only | measured
    bottlenecks: list[str] = field(default_factory=list)
    validation_status: str = ""
    notes: list[str] = field(default_factory=list)
    saturation: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            "# Deployment & Capacity Estimate",
            "",
            f"**Confidence:** `{self.confidence}` — {self.validation_status}",
            "",
            "## Inputs",
            "| Input | Value |",
            "|---|---|",
            *[f"| {k} | {v} |" for k, v in self.inputs.items()],
            "",
            "## Estimates (not measured unless stated)",
            "| Metric | Estimate | Basis |",
            "|---|---|---|",
            *[f"| {k} | {v['value']} | {v['basis']} |" for k, v in self.estimates.items()],
            "",
        ]
        if self.bottlenecks:
            lines += ["## Likely bottlenecks", *[f"- {b}" for b in self.bottlenecks]]
        if self.saturation.get("resources"):
            lines += [
                "",
                "## Saturation view (planned load, before multiplication)",
                "| Resource | Utilisation | Basis |",
                "|---|---:|---|",
                *[f"| {r['resource']} | {r['utilisation_pct']}% | {r['basis']} |" for r in self.saturation["resources"]],
            ]
            if self.saturation.get("first_saturated"):
                lines.append(f"\n**First expected saturation point at planned load:** {self.saturation['first_saturated']}")
        if self.notes:
            lines += ["", "## Notes and assumptions", *[f"- {note}" for note in self.notes]]
        return "\n".join(lines) + "\n"


class CapacityPlanner:
    """Transparent queueing-style arithmetic with explicit assumptions.

    Key identities:
    * concurrent requests L = throughput (req/s) x average response time (s)
    * theoretical worker capacity ≈ workers x threads_per_worker / avg_response_seconds
    * planned RPS = theoretical RPS x safety_margin
    * demand RPS = DAU x requests_per_session / (peak_window_hours x 3600) x peak_factor
    * supported DAU = planned RPS / (requests_per_session / (peak_window * 3600) * peak_factor)
    """

    def estimate(self, inputs: CapacityInputs) -> CapacityEstimate:
        i = inputs
        if i.daily_active_users is not None:
            dau = i.daily_active_users
            dau_basis = "provided directly"
        elif i.monthly_active_users is not None:
            dau = i.monthly_active_users * 0.2  # common 15-25% DAU/MAU planning assumption
            dau_basis = "MAU x 0.20 assumed DAU/MAU ratio (assumption)"
        elif i.registered_users is not None:
            dau = i.registered_users * 0.1  # early-stage planning assumption: 10% of registrations active daily
            dau_basis = "registered users x 0.10 assumed daily activity (assumption)"
        else:
            dau = None
            dau_basis = "not provided"
        window_seconds = max(i.peak_window_hours, 0.1) * 3600
        per_user_rps = (i.requests_per_session / window_seconds) * max(i.peak_factor, 1.0)
        demand_rps = (dau * per_user_rps) if dau is not None else None

        concurrency_per_worker = max(1, i.threads_per_worker)
        theoretical_rps = i.app_workers * concurrency_per_worker / max(i.avg_response_seconds, 0.01)
        planned_rps = theoretical_rps * i.safety_margin
        # With synchronous workers each worker holds at most one DB connection per request thread.
        needed_connections = math.ceil(i.app_workers * i.db_connections_per_worker * i.threads_per_worker)
        supported_dau_worker_based = planned_rps / per_user_rps if per_user_rps > 0 else None

        estimates: dict[str, dict[str, str]] = {}
        confidence = "calculations_only"
        if i.measured_rps is not None:
            plan = i.measured_rps * i.safety_margin
            confidence = "measured"
            validation_status = (
                f"throughput measured by a controlled load test ({i.measured_rps} req/s"
                + (f"; p95 {i.measured_p95_ms} ms" if i.measured_p95_ms is not None else "")
                + f"); planning at {int(i.safety_margin * 100)}% safety margin"
            )
            estimates["sustainable_rps"] = {"value": round(plan, 2), "basis": "measured RPS x safety margin (do not treat as a permanent ceiling)"}
            if dau is not None:
                estimates["supported_dau_estimate"] = {"value": int(plan / per_user_rps), "basis": "sustainable RPS / assumed per-user peak RPS"}
            if i.measured_rps > 0:
                estimates["headroom_vs_expected_peak"] = {"value": f"{demand_rps / plan * 100:.1f}% of capacity used" if demand_rps is not None else "unknown", "basis": "expected peak RPS / sustainable RPS"}
        else:
            validation_status = "calculated from configuration and assumptions only; no load test was executed"
            estimates["sustainable_rps"] = {"value": round(planned_rps, 2), "basis": "workers x concurrency / avg response time x safety margin (Little's law estimate)"}
            if supported_dau_worker_based is not None:
                estimates["supported_dau_estimate"] = {"value": int(supported_dau_worker_based), "basis": "planned RPS / assumed per-user peak RPS (unvalidated)"}
            if demand_rps is not None:
                estimates["expected_peak_rps"] = {"value": round(demand_rps, 2), "basis": f"DAU {dau:.0f} ({dau_basis}) x {i.requests_per_session} req/session / peak window x peak factor"}
                estimates["headroom_vs_expected_peak"] = {"value": f"{demand_rps / planned_rps * 100:.1f}% of planned capacity used" if planned_rps > 0 else "n/a", "basis": "expected peak RPS / planned RPS"}
        estimates["theoretical_worker_rps"] = {"value": round(theoretical_rps, 2), "basis": "workers x concurrency / avg response time, before safety margin"}
        estimates["max_concurrent_requests_at_planning_rps"] = {"value": round(planned_rps * i.avg_response_seconds, 1), "basis": "Little's Law: throughput x average latency"}
        estimates["db_connections_required"] = {"value": needed_connections, "basis": "workers x threads x connections per worker"}
        estimates["db_connection_headroom"] = {"value": i.db_max_connections - needed_connections, "basis": f"max_connections ({i.db_max_connections}) minus required connections"}
        if i.concurrency_limit is not None:
            estimates["concurrent_users_at_limit"] = {"value": i.concurrency_limit, "basis": "application-enforced active concurrency cap"}

        bottlenecks: list[str] = []
        notes: list[str] = [
            "Registered users are not concurrent users; keep DAU, concurrent online users and concurrent requests separate.",
            "Response time usually grows non-linearly near saturation; keep a safety margin and monitor p95/p99 latency and error rate.",
            "Database connections, external API rate limits, slow queries and static file serving are common first bottlenecks.",
        ]
        if needed_connections > i.db_max_connections * 0.8:
            bottlenecks.append(f"Database connections: {needed_connections} required vs max_connections {i.db_max_connections}; use a pooler or fewer workers")
        if i.ram_gb / max(i.app_workers, 1) < 0.5:
            bottlenecks.append("Memory per worker may be tight (less than 0.5 GB per worker); measure RSS under load")
        if demand_rps is not None:
            capacity_ref = i.measured_rps * i.safety_margin if i.measured_rps is not None else planned_rps
            if demand_rps > capacity_ref:
                bottlenecks.append(f"Expected peak {demand_rps:.2f} req/s exceeds planned capacity {capacity_ref:.2f} req/s")
        if i.avg_response_seconds > 1.0:
            bottlenecks.append("Average response time above 1s makes synchronous workers very expensive; find slow I/O or slow queries first")

        # ---- extended workload dimensions (only emitted when the relevant inputs are supplied)
        saturation_rows: list[dict[str, Any]] = []
        planned_capacity_rps = i.measured_rps * i.safety_margin if i.measured_rps is not None else planned_rps
        if demand_rps is not None and planned_capacity_rps > 0:
            saturation_rows.append(
                {
                    "resource": "app worker time (RPS)",
                    "utilisation": demand_rps / planned_capacity_rps,
                    "basis": f"expected peak {demand_rps:.2f} req/s / planned sustainable {planned_capacity_rps:.2f} req/s",
                }
            )
        if needed_connections > 0:
            active_db = min(demand_rps * max(i.avg_response_seconds, 0.01), needed_connections) if demand_rps is not None else float(needed_connections)
            saturation_rows.append(
                {
                    "resource": "database connections",
                    "utilisation": needed_connections / max(i.db_max_connections, 1),
                    "basis": f"{needed_connections} reserved of {i.db_max_connections} max (active at peak ≈ {active_db:.1f})",
                }
            )

        if demand_rps is not None:
            estimates["expected_peak_concurrent_requests"] = {
                "value": round(demand_rps * i.avg_response_seconds, 2),
                "basis": "Little's Law: expected peak RPS x average response seconds (in-flight requests, not unique users)",
            }
            estimates["expected_peak_requests_per_minute"] = {"value": round(demand_rps * 60, 1), "basis": "expected peak RPS x 60"}
            estimates["db_queries_per_second_at_peak"] = {
                "value": round(demand_rps * max(i.db_queries_per_request, 0.0), 2),
                "basis": f"expected peak RPS x {i.db_queries_per_request:g} queries/request (assumption; measure with query logs/APM)",
            }
        else:
            estimates["db_queries_per_second_at_peak"] = {
                "value": round(planned_rps * max(i.db_queries_per_request, 0.0), 2),
                "basis": f"planned RPS x {i.db_queries_per_request:g} queries/request (DAU not supplied; planning estimate)",
            }

        ws_memory_gb = 0.0
        if i.websocket_concurrent > 0:
            ws_memory_gb = i.websocket_concurrent * i.websocket_memory_kb_each / 1024 / 1024
            estimates["websocket_connections_planned"] = {"value": i.websocket_concurrent, "basis": "supplied expected concurrent persistent connections"}
            estimates["websocket_memory_required_gb"] = {
                "value": round(ws_memory_gb, 3),
                "basis": f"{i.websocket_concurrent} connections x {i.websocket_memory_kb_each:g} KB assumed per connection",
            }
            notes.append("WebSocket memory per connection is an assumption (default 20 KB); measure real RSS with your framework and payload sizes.")
            if ws_memory_gb > i.ram_gb * 0.8:
                bottlenecks.append(f"WebSocket memory estimate {ws_memory_gb:.2f} GB exceeds 80% of {i.ram_gb:g} GB RAM")

        if i.memory_per_worker_mb is not None:
            worker_memory_gb = i.app_workers * i.threads_per_worker * i.memory_per_worker_mb / 1024
            os_overhead_gb = 1.0
            ram_needed = worker_memory_gb + ws_memory_gb + os_overhead_gb
            estimates["estimated_ram_required_gb"] = {
                "value": round(ram_needed, 2),
                "basis": f"workers x threads x {i.memory_per_worker_mb:g} MB + websocket memory + 1 GB OS/worker overhead (assumption)",
            }
            if ram_needed > i.ram_gb:
                bottlenecks.append(f"Estimated RAM need {ram_needed:.2f} GB exceeds configured {i.ram_gb:g} GB; reduce workers/threads or add memory")
            saturation_rows.append(
                {
                    "resource": "RAM",
                    "utilisation": ram_needed / max(i.ram_gb, 0.1),
                    "basis": f"estimated {ram_needed:.2f} GB of {i.ram_gb:g} GB configured",
                }
            )

        if i.avg_response_kb > 0 and demand_rps is not None:
            mbps = demand_rps * i.avg_response_kb * 8 / 1024
            estimates["network_mbps_required_at_peak"] = {
                "value": round(mbps, 2),
                "basis": f"expected peak RPS x {i.avg_response_kb:g} KB average response x 8 / 1024 (payload assumption)",
            }
            if i.bandwidth_mbps is not None:
                if mbps > i.bandwidth_mbps * 0.8:
                    bottlenecks.append(f"Peak network throughput estimate {mbps:.2f} Mbps approaches/exceeds 80% of {i.bandwidth_mbps:g} Mbps link")
                saturation_rows.append(
                    {
                        "resource": "network bandwidth",
                        "utilisation": mbps / max(i.bandwidth_mbps, 0.1),
                        "basis": f"estimated {mbps:.2f} Mbps of {i.bandwidth_mbps:g} Mbps",
                    }
                )

        if i.background_jobs_per_day > 0:
            window = max(i.peak_window_hours, 0.1) * 3600
            peak_jobs = i.background_jobs_per_day * max(i.job_peak_multiplier, 1.0)
            arrival_jobs_per_sec = peak_jobs / window
            avg_job_seconds = max(i.avg_job_seconds, 0.01)
            efficiency = min(max(i.job_worker_efficiency, 0.05), 1.0)
            workers_required = max(1, math.ceil(arrival_jobs_per_sec * avg_job_seconds / efficiency))
            estimates["background_job_arrival_per_second_peak"] = {
                "value": round(arrival_jobs_per_sec, 4),
                "basis": f"{i.background_jobs_per_day} jobs/day x peak multiplier {i.job_peak_multiplier:g} / ({i.peak_window_hours:g}h x 3600)",
            }
            estimates["background_job_workers_required"] = {
                "value": workers_required,
                "basis": f"ceil(arrival rate x {avg_job_seconds:g}s avg job / {efficiency:.2f} worker efficiency)",
            }
            estimates["background_job_in_service_at_peak"] = {
                "value": round(arrival_jobs_per_sec * avg_job_seconds, 2),
                "basis": "Little's Law in-service job concurrency at expected peak",
            }
            if i.job_workers is not None:
                service_capacity = i.job_workers * efficiency / avg_job_seconds
                estimates["background_job_throughput_per_second"] = {
                    "value": round(service_capacity, 4),
                    "basis": f"{i.job_workers} workers x {efficiency:.2f} efficiency / {avg_job_seconds:g}s avg job",
                }
                if service_capacity < arrival_jobs_per_sec:
                    backlog_per_hour = (arrival_jobs_per_sec - service_capacity) * 3600
                    estimates["background_queue_backlog_growth_per_hour"] = {
                        "value": round(backlog_per_hour, 1),
                        "basis": "(peak arrival rate - worker service throughput) x 3600; queue grows without bound at peak",
                    }
                    bottlenecks.append(f"Background queue: {i.job_workers} worker(s) sustain {service_capacity:.3f} jobs/s but peak arrival is {arrival_jobs_per_sec:.3f} jobs/s")
                    if i.queue_max_depth is not None and backlog_per_hour > i.queue_max_depth:
                        bottlenecks.append(f"Queue depth may exceed {i.queue_max_depth} within the peak window at current backlog growth")
                saturation_rows.append(
                    {
                        "resource": "background job workers",
                        "utilisation": arrival_jobs_per_sec / max(service_capacity, 1e-9),
                        "basis": f"peak arrival {arrival_jobs_per_sec:.4f}/s vs service capacity {service_capacity:.4f}/s",
                    }
                )
                notes.append(f"Background jobs: {i.job_workers} worker(s) configured; estimates need {workers_required} based on stated job duration/efficiency.")
            else:
                notes.append(f"Background jobs need approximately {workers_required} worker(s) at peak under stated duration/efficiency assumptions; measure job duration before provisioning.")
            if i.queue_max_depth is not None:
                notes.append("Queue depth bounds depend on the broker and producer/autoscaling policy; measure backlog under a realistic peak test.")

        if i.db_query_p95_ms is not None:
            budget_ms = i.avg_response_seconds * 1000
            share = i.db_query_p95_ms / max(budget_ms, 0.01)
            estimates["db_query_p95_share_of_avg_response"] = {
                "value": f"{share * 100:.1f}%",
                "basis": f"DB query p95 {i.db_query_p95_ms:g} ms vs avg response budget {budget_ms:g} ms",
            }
            if i.db_query_p95_ms > budget_ms:
                bottlenecks.append(f"Slow query p95 {i.db_query_p95_ms:g} ms exceeds the {budget_ms:g} ms average response budget; index/optimise or cache first")

        resources = []
        for row in saturation_rows:
            if row["utilisation"] <= 0:
                continue
            resources.append(
                {
                    "resource": row["resource"],
                    "utilisation": round(row["utilisation"], 4),
                    "utilisation_pct": round(row["utilisation"] * 100, 1),
                    "basis": row["basis"],
                }
            )
        first_saturated = None
        if resources:
            worst = max(resources, key=lambda item: item["utilisation"])
            first_saturated = worst["resource"] if worst["utilisation"] >= 1.0 else f"{worst['resource']} is the tightest resource (not saturated at planned load)"
        saturation = {"at": "expected/planned peak demand against configured capacity before safety margin where applicable", "resources": resources, "first_saturated": first_saturated}
        extra_assumptions = {
                "background_jobs_per_day": i.background_jobs_per_day,
                "avg_job_seconds": i.avg_job_seconds,
                "job_peak_multiplier": i.job_peak_multiplier,
                "job_worker_efficiency_assumed": i.job_worker_efficiency if i.background_jobs_per_day else None,
                "websocket_concurrent": i.websocket_concurrent,
                "websocket_memory_kb_each_assumed": i.websocket_memory_kb_each if i.websocket_concurrent else None,
                "memory_per_worker_mb": i.memory_per_worker_mb,
                "os_overhead_gb_assumed": 1.0 if i.memory_per_worker_mb is not None else None,
                "avg_response_kb": i.avg_response_kb,
                "db_queries_per_request": i.db_queries_per_request,
                "db_query_p95_ms": i.db_query_p95_ms,
            }
        inputs = {
            "registered_users": i.registered_users,
            "daily_active_users": i.daily_active_users,
            "monthly_active_users": i.monthly_active_users,
            "requests_per_session": i.requests_per_session,
            "peak_window_hours": i.peak_window_hours,
            "peak_factor": i.peak_factor,
            "avg_response_seconds": i.avg_response_seconds,
            "app_workers": i.app_workers,
            "threads_per_worker": i.threads_per_worker,
            "cpu_cores": i.cpu_cores,
            "ram_gb": i.ram_gb,
            "db_max_connections": i.db_max_connections,
            "measured_rps": i.measured_rps,
            "measured_p95_ms": i.measured_p95_ms,
            "safety_margin": i.safety_margin,
            "background_jobs_per_day": i.background_jobs_per_day,
            "job_workers": i.job_workers,
            "websocket_concurrent": i.websocket_concurrent,
            "bandwidth_mbps": i.bandwidth_mbps,
        }
        if i.measured_rps is None:
            notes.append("No measured throughput was supplied: numbers are estimates. Run a controlled load test against an isolated environment to raise confidence.")
        assumptions = {
            "dau": dau,
            "dau_basis": dau_basis,
            "per_user_rps": round(per_user_rps, 5),
            "requests_per_session": i.requests_per_session,
            "peak_window_hours": i.peak_window_hours,
            "peak_factor": i.peak_factor,
            "avg_response_seconds": i.avg_response_seconds,
            "safety_margin": i.safety_margin,
            "dau_to_mau_ratio_assumed": 0.2 if i.monthly_active_users is not None and i.daily_active_users is None else None,
            "registered_to_dau_ratio_assumed": 0.1 if i.registered_users is not None and i.daily_active_users is None and i.monthly_active_users is None else None,
            **extra_assumptions,
        }
        return CapacityEstimate(
            assumptions=assumptions,
            inputs=inputs,
            estimates=estimates,
            confidence=confidence,
            bottlenecks=bottlenecks,
            validation_status=validation_status,
            notes=notes,
            saturation=saturation,
        )


@dataclass
class ReadinessItem:
    id: str
    title: str
    status: str  # pass | fail | unknown
    evidence: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _assignments(settings_text: str, name: str) -> list[tuple[bool, str]]:
    """Return (indented, rhs) for simple assignments of a Django setting."""
    import re as _re

    found: list[tuple[bool, str]] = []
    for line in settings_text.splitlines():
        match = _re.match(rf"^(\s*){name}\s*=\s*(.+?)\s*(?:#.*)?$", line)
        if match:
            found.append((bool(match.group(1)), match.group(2).strip()))
    return found


def _settings_ast(settings_text: str) -> tuple[dict[str, str] | None, set[str]]:
    """Last top-level assignment expressions per name plus names assigned under an ``if``."""
    import ast

    try:
        tree = ast.parse(settings_text)
    except SyntaxError:
        return None, set()
    top: dict[str, str] = {}
    conditional: set[str] = set()

    def target_and_value(node: ast.AST) -> tuple[list[str], ast.AST | None]:
        if isinstance(node, ast.Assign):
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
            return names, node.value
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            return [node.target.id], node.value
        return [], None

    for node in tree.body:
        names, value = target_and_value(node)
        if names and value is not None:
            expression = ast.unparse(value)
            for name in names:
                top[name] = expression
        if isinstance(node, ast.If):
            for child in ast.walk(node):
                if child is node:
                    continue
                child_names, _child_value = target_and_value(child)
                conditional.update(child_names)
    return top, conditional


def _wildcard_hosts(settings_text: str) -> bool:
    top, _ = _settings_ast(settings_text)
    if top is not None and "ALLOWED_HOSTS" in top:
        import ast

        expr = top["ALLOWED_HOSTS"]
        if "environ" in expr or "getenv" in expr:
            return False
        try:
            value = ast.literal_eval(expr)
        except (ValueError, SyntaxError):
            value = None
        if isinstance(value, (list, tuple, set)):
            return any(str(item).strip() == "*" for item in value)
        if isinstance(value, str):
            return value.strip() == "*"
    import re as _re

    return bool(_re.search(r"ALLOWED_HOSTS\s*=\s*[\(\[]\s*['\"]\*['\"]", settings_text))


def _debug_enabled(settings_text: str) -> bool:
    top, _ = _settings_ast(settings_text)
    if top is not None and "DEBUG" in top:
        return top["DEBUG"].strip() in {"True", "true", "1"}
    return ("DEBUG" + " = True") in settings_text or ("debug" + " = true") in settings_text.lower()


def _debug_readiness(settings_text: str, effective: dict[str, Any]) -> tuple[bool | None, str]:
    if "debug" in effective and isinstance(effective["debug"], bool):
        return (effective["debug"] is False, f"effective production configuration supplied: DEBUG={effective['debug']}")
    top, conditional = _settings_ast(settings_text)
    if top is not None:
        if "DEBUG" in conditional:
            return None, "DEBUG is conditionally overridden in settings; effective production value not verified (supply effective_config or production env evidence)"
        if "DEBUG" in top:
            expr = top["DEBUG"].strip()
            if "environ" in expr or "getenv" in expr:
                enabled_default = any(token in expr.lower() for token in ("'1'", '"1"', "'true'", '"true"', "'yes'", '"yes"')) or " or " in expr
                if enabled_default:
                    return None, "DEBUG is environment-driven with an enabled default; effective production value not verified (supply effective_config or production env evidence)"
                return None, "DEBUG is environment-driven; effective production value not verified"
            lowered = expr.lower()
            if lowered in {"false", "0"}:
                return True, "explicit DEBUG=False in settings"
            if lowered in {"true", "1"}:
                return False, "explicit DEBUG=True in settings"
            return None, "DEBUG uses a non-literal expression; effective production value not verified"
    return None, "no explicit DEBUG setting found; effective configuration is unknown"


def _allowed_hosts_readiness(settings_text: str, effective: dict[str, Any]) -> tuple[bool | None, str]:
    if "allowed_hosts" in effective and effective["allowed_hosts"] is not None:
        hosts = effective["allowed_hosts"]
        values = [str(item).strip() for item in hosts] if isinstance(hosts, (list, tuple, set)) else [part.strip() for part in str(hosts).split(",") if part.strip()]
        if "*" in values or not values:
            return False, "effective production configuration supplied: ALLOWED_HOSTS contains wildcard or is empty"
        return True, "effective production configuration supplied: ALLOWED_HOSTS explicit and not wildcard"
    top, conditional = _settings_ast(settings_text)
    if top is not None:
        if "ALLOWED_HOSTS" in conditional:
            return None, "ALLOWED_HOSTS is conditionally overridden in settings; effective production host list not verified"
        if "ALLOWED_HOSTS" not in top:
            return None, "no explicit ALLOWED_HOSTS assignment found; effective production host list not verified"
        expr = top["ALLOWED_HOSTS"].strip()
        if "environ" in expr or "getenv" in expr or "os." in expr:
            return None, "ALLOWED_HOSTS is environment-driven; effective production host list not verified"
        import ast

        try:
            value = ast.literal_eval(expr)
        except (ValueError, SyntaxError):
            return None, "ALLOWED_HOSTS uses a non-literal expression; effective production host list not verified"
        if isinstance(value, (list, tuple, set)):
            values = [str(item).strip() for item in value]
        elif isinstance(value, str):
            values = [value.strip()] if value.strip() else []
        else:
            values = []
        if not values:
            return False, "ALLOWED_HOSTS is empty in settings"
        if any(item == "*" for item in values):
            return False, "wildcard ALLOWED_HOSTS configured in settings"
        return True, "explicit non-wildcard ALLOWED_HOSTS in settings"
    if _wildcard_hosts(settings_text):
        return False, "wildcard ALLOWED_HOSTS configured in settings"
    explicit = [(indent, rhs) for indent, rhs in _assignments(settings_text, "ALLOWED_HOSTS") if not indent]
    if not explicit:
        return None, "ALLOWED_HOSTS not found or environment-driven; effective production host list not verified"
    rhs = explicit[-1][1]
    if "environ" in rhs or "getenv" in rhs or "os." in rhs:
        return None, "ALLOWED_HOSTS is environment-driven; effective production host list not verified"
    if rhs in {"[]", "()"}:
        return False, "ALLOWED_HOSTS is empty in settings"
    return True, "explicit non-wildcard ALLOWED_HOSTS in settings"


def _secure_cookie_readiness(settings_text: str, effective: dict[str, Any]) -> tuple[bool | None, str]:
    if "secure_cookies" in effective and isinstance(effective["secure_cookies"], bool):
        return (effective["secure_cookies"] is True, f"effective production configuration supplied: secure_cookies={effective['secure_cookies']}")
    top, conditional = _settings_ast(settings_text)
    names = ("SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE")
    if top is not None:
        if any(name in conditional for name in names):
            return None, "secure cookie flags are conditional/environment-dependent; effective production value not verified (supply effective_config or runtime cookie evidence)"
        missing = [name for name in names if name not in top]
        if missing:
            return False, f"no explicit secure cookie setting found for {', '.join(missing)}"
        exprs = [top[name].strip() for name in names]
        if any("environ" in expr or "getenv" in expr or "os." in expr for expr in exprs):
            return None, "secure cookie flags are expression-based/environment-dependent; effective production value not verified"
        lowered = [expr.lower() for expr in exprs]
        if any(expr in {"false", "0"} for expr in lowered):
            return False, "SESSION_COOKIE_SECURE or CSRF_COOKIE_SECURE is explicitly disabled"
        if all(expr in {"true", "1"} for expr in lowered):
            return True, "explicit unconditional SESSION_COOKIE_SECURE and CSRF_COOKIE_SECURE in settings"
        return None, "secure cookie settings are expression-based; effective production value not verified"
    first_party = [rhs for indent, rhs in _assignments(settings_text, "SESSION_COOKIE_SECURE") + _assignments(settings_text, "CSRF_COOKIE_SECURE")]
    if not first_party:
        return False, "no explicit secure cookie settings found"
    conditional_hook = "DJANGO_SECURE_COOKIES" in settings_text or any(
        "environ" in line or "getenv" in line for line in settings_text.splitlines() if "SECURE_COOKIE" in line
    ) or any(indent for indent, _rhs in _assignments(settings_text, "SESSION_COOKIE_SECURE") + _assignments(settings_text, "CSRF_COOKIE_SECURE"))
    if conditional_hook:
        return None, "secure cookie flags are conditional/environment-dependent; effective production value not verified (supply effective_config or runtime cookie evidence)"
    if any(rhs in {"False", "false", "0"} for rhs in first_party):
        return False, "SESSION_COOKIE_SECURE or CSRF_COOKIE_SECURE is explicitly disabled"
    return False, "both SESSION_COOKIE_SECURE and CSRF_COOKIE_SECURE must be explicitly enabled"


@dataclass
class ReadinessReport:
    items: list[ReadinessItem] = field(default_factory=list)
    stack: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"items": [i.to_dict() for i in self.items], "stack": self.stack}

    def to_markdown(self) -> str:
        lines = ["# Deployment Readiness", "", "| Check | Status | Evidence |", "|---|---|---|"]
        for item in self.items:
            lines.append(f"| {item.title} | `{item.status}` | {item.evidence.replace('|', '/')} |")
        lines += ["", f"**Passed:** {sum(1 for i in self.items if i.status == 'pass')} / {len(self.items)}  •  **Unknown/fail:** {sum(1 for i in self.items if i.status != 'pass')}"]
        return "\n".join(lines) + "\n"


class DeploymentReadiness:
    """Checks production hygiene using files present in the project as evidence."""

    def assess(self, root: Any, architecture: Any, *, index: Any = None, effective_config: dict[str, Any] | None = None) -> ReadinessReport:
        from pathlib import Path

        from ..workspace import read_text_safe

        root = Path(root)
        analyses = index.load_analyses() if index is not None else {}
        files = {p.replace("\\", "/") for p in analyses} if analyses else set()
        if not files:
            for path in root.rglob("*"):
                if path.is_file() and path.stat().st_size < 800_000:
                    rel = path.relative_to(root).as_posix()
                    if not rel.startswith((".neuroforge/", ".venv/", "node_modules/", ".git/")):
                        files.add(rel)
        settings_text = "\n".join(
            (read_text_safe(root / rel) or "") for rel in files if rel.rsplit("/", 1)[-1] in {"settings.py", "settings_prod.py", "production.py"} or rel.endswith("settings/base.py")
        )
        env_examples = [f for f in files if f.rsplit("/", 1)[-1] in {".env.example", ".env.sample", "env.example"}]
        workflow = [f for f in files if f.startswith(".github/workflows/")]
        docker = [f for f in files if f.rsplit("/", 1)[-1] in {"Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml"}]
        proxy = [f for f in files if f.rsplit("/", 1)[-1] in {"nginx.conf", "Caddyfile", "traefik.yml"} or "nginx" in f]
        gitignore = (root / ".gitignore").read_text(encoding="utf-8", errors="replace") if (root / ".gitignore").exists() else ""
        all_code = "\n".join((read_text_safe(root / rel) or "") for rel in files if rel.endswith((".py", ".js", ".ts", ".tsx", ".dart")) )
        items: list[ReadinessItem] = []

        def add(item_id: str, title: str, ok: bool | None, evidence: str) -> None:
            items.append(ReadinessItem(item_id, title, "pass" if ok else "fail" if ok is False else "unknown", evidence))

        secret_hits = 0
        for rel in files:
            if rel.startswith((".env", ".example")):
                continue
            if rel.endswith((".py", ".js", ".ts", ".tsx", ".yml", ".yaml")):
                text = read_text_safe(root / rel) or ""
                if any(k in text for k in ("os.environ", "os.getenv", "process.env", "System.getenv", "String.fromEnvironment")):
                    secret_hits += 1
        add("env_secrets", "Configuration/secrets read from environment", secret_hits > 0 if files else None, f"{secret_hits} file(s) read environment variables" if secret_hits else "no environment-variable usage found in scanned source")
        if env_examples:
            add("env_docs", "Environment variables documented (.env.example)", True, f"example file present: {env_examples[0]}")
        else:
            add("env_docs", "Environment variables documented (.env.example)", None, "no .env.example / .env.sample found")
        add("gitignore_env", ".env files ignored by git", bool(gitignore) and any(line.strip() in {".env", ".env*", ".env.*", "*.env"} for line in gitignore.splitlines()), ".gitignore covers .env" if ".env" in gitignore else ".gitignore does not list .env patterns")
        effective = dict(effective_config or {})
        if settings_text:
            debug_ok, debug_evidence = _debug_readiness(settings_text, effective)
            hosts_ok, hosts_evidence = _allowed_hosts_readiness(settings_text, effective)
            cookie_ok, cookie_evidence = _secure_cookie_readiness(settings_text, effective)
            add("debug_off", "Framework debug mode disabled in production settings", debug_ok, debug_evidence)
            add("allowed_hosts", "Allowed hosts configured (not wildcard)", hosts_ok, hosts_evidence)
            add("secure_cookie", "Secure cookie/session settings", cookie_ok, cookie_evidence)
        else:
            add("debug_off", "Framework debug mode disabled in production settings", None, "no Django-style settings file detected")
            add("allowed_hosts", "Allowed hosts configured (not wildcard)", None, "no Django-style settings file detected")
            add("secure_cookie", "Secure cookie/session settings", None, "no Django-style settings file detected")
        add("docker", "Container build/deployment definition", bool(docker), ", ".join(docker[:3]) if docker else "no Dockerfile/compose found")
        add("ci", "CI workflow present", bool(workflow), ", ".join(workflow[:2]) if workflow else "no .github/workflows file found")
        add("reverse_proxy", "Reverse proxy / TLS termination config in repo", True if proxy else None, ", ".join(proxy[:3]) if proxy else "no nginx/Caddy/Traefik config found in repo; may be managed by host or PaaS")
        health = any(k in all_code for k in ("/health", "healthz", "readiness", "/healthz", "health_check"))
        add("health_endpoint", "Health/readiness endpoint", health, "health endpoint reference found" if health else "no health endpoint reference found")
        logging = any(k in all_code for k in ("LOGGING", "logging.", "structlog", "winston", "pino", "print("))
        structured = any(k in all_code for k in ("LOGGING", "structlog", "winston", "pino", "json.dumps"))
        add("logging", "Logging configured", logging, "structured logging hints found" if structured else ("print/logging usage found" if logging else "no logging usage found"))
        backups = any(k in all_code.lower() for k in ("backup", "pg_dump", "sqlite3 .backup", "restore"))
        add("backups", "Backup/restore procedure referenced", backups, "backup/restore reference found in code/docs" if backups else "no backup procedure found in the repository; configure and test it operationally")
        add("tests", "Automated tests exist", any(("test" in rel.lower()) and rel.endswith((".py", ".js", ".ts", ".dart")) for rel in files), f"{sum(1 for rel in files if 'test' in rel.lower() and rel.endswith(('.py', '.js', '.ts', '.dart')))} test file(s) found")
        return ReadinessReport(items=items, stack=architecture.to_dict() if hasattr(architecture, "to_dict") else dict(architecture or {}))


class ScalingRoadmap:
    """Stage-based growth path; each stage has explicit trigger conditions."""

    STAGES = [
        {"stage": 1, "name": "Single VPS with Docker Compose", "infrastructure": "1 app server (4 vCPU, 8 GB RAM start), managed PostgreSQL or same-host PostgreSQL, Caddy/Nginx for HTTPS", "move_when": "launch; predictable moderate traffic; backups verified"},
        {"stage": 2, "name": "Separate database and static/media storage", "infrastructure": "Managed PostgreSQL, object storage + CDN for uploads/static, off-server encrypted backups", "move_when": "database competes for CPU/IO with the app, or single-server backup/restore risk is unacceptable"},
        {"stage": 3, "name": "Cache and background workers", "infrastructure": "Redis for cache/sessions/queues; Celery/RQ or equivalent workers for email, reports, payment reconciliation", "move_when": "requests wait on slow I/O, scheduled jobs slow the site, or p95 latency rises under load"},
        {"stage": 4, "name": "Multiple app servers behind a load balancer", "infrastructure": "2+ stateless app instances, shared session/cache store, load balancer, connection pooler", "move_when": "measured single-server CPU or memory saturates at peak with a 30%+ safety margin, or zero-downtime deploys are required"},
        {"stage": 5, "name": "Read replicas and search/specialised stores", "infrastructure": "PostgreSQL read replica for reporting, dedicated search, table partitioning for large audit tables", "move_when": "read queries on the primary slow writes, or reporting locks transactional tables"},
        {"stage": 6, "name": "High availability and managed orchestration", "infrastructure": "Multi-zone failover, Kubernetes/managed containers only if team size and service count justify it, autoscaling, DR drills", "move_when": "downtime cost or compliance requirements exceed the operational cost of orchestration"},
    ]

    def roadmap(self, *, current_stage: int = 1, measured_rps: float | None = None) -> dict[str, Any]:
        return {
            "current_stage": current_stage,
            "measured_rps": measured_rps,
            "principle": "Adopt infrastructure only when a measured or explicit requirement justifies its operational cost.",
            "stages": self.STAGES,
        }

    def to_markdown(self, roadmap: dict[str, Any]) -> str:
        lines = ["# Scaling Roadmap", "", f"Current stage: **{roadmap['current_stage']}**  •  Measured RPS: {roadmap.get('measured_rps') or 'not measured'}", "", f"_{roadmap['principle']}_", ""]
        for stage in roadmap["stages"]:
            lines += [
                f"## Stage {stage['stage']} — {stage['name']}",
                f"- **Infrastructure:** {stage['infrastructure']}",
                f"- **Move to next stage when:** {stage['move_when']}",
                "",
            ]
        return "\n".join(lines) + "\n"


class DeploymentAnalyzer:
    """Runtime hints from code/config (workers, server, database, queue, storage)."""

    def analyze(self, root: Any, architecture: Any) -> dict[str, Any]:
        from pathlib import Path

        root = Path(root)
        hints: dict[str, list[str]] = {
            "worker_config": [], "database": list(getattr(architecture, "databases", []) or []), "cache_queue": [],
            "static_media": [], "external_services": [], "server_hints": [],
        }
        patterns = {
            "worker_config": (r"\b(gunicorn|uvicorn|celery|workers\s*=|\bWEB_CONCURRENCY\b|pm2)", "process/worker configuration"),
            "cache_queue": (r"\b(redis|celery|rabbitmq|kombu|rq\b|sidekiq|bullmq)", "cache/queue usage"),
            "static_media": (r"\b(whitenoise|collectstatic|django\.contrib\.staticfiles|s3|boto3|cloudinary|cdn)\b", "static/media serving"),
            "external_services": (r"\b(requests\.|httpx\.|urllib\.request|stripe|zarinpal|digipay|snapppay|mailgun|sendgrid|twilio)\b", "external API calls (rate limits apply)"),
        }
        import re as _re

        count = 0
        for path in root.rglob("*"):
            if count > 400 or not path.is_file() or path.stat().st_size > 300_000:
                continue
            rel = path.relative_to(root).as_posix()
            if rel.startswith((".neuroforge/", ".venv/", "node_modules/", ".git/", "tests/")):
                continue
            if path.suffix not in {".py", ".js", ".ts", ".tsx", ".dart", ".json", ".toml", ".txt", ".yml", ".yaml", ".procfile"}:
                continue
            count += 1
            text = path.read_text(encoding="utf-8", errors="replace")
            for key, (pattern, _desc) in patterns.items():
                if len(hints[key]) < 6 and _re.search(pattern, text, flags=_re.IGNORECASE):
                    hints[key].append(rel)
        has_templates = any((root / d).exists() for d in ("templates", "static", "media"))
        if has_templates:
            hints["static_media"].append("templates/static/media directories present")
        return hints
