"""Infrastructure assessment from repo evidence and supplied server facts; never executes changes."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


class InfrastructureAssessor:
    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).resolve()

    def assess(self, *, facts: dict[str, Any] | None = None) -> dict[str, Any]:
        facts = dict(facts or {})
        discovered = {"container_files": [], "reverse_proxy": [], "ci_files": [], "process_refs": [], "queue_cache_refs": [], "backup_refs": [], "monitoring_refs": [], "database_refs": []}
        patterns = {
            "process_refs": ("gunicorn", "uvicorn", "pm2", "systemd", "workers"),
            "queue_cache_refs": ("celery", "redis", "rabbitmq", "rq", "bullmq", "sidekiq"),
            "backup_refs": ("backup", "pg_dump", "restore"),
            "monitoring_refs": ("prometheus", "opentelemetry", "sentry", "grafana", "healthz", "/health"),
            "database_refs": ("postgres", "mysql", "mariadb", "sqlite", "mongodb"),
        }
        for current, dirs, names in os.walk(self.root):
            dirs[:] = [d for d in dirs if d not in {".git", ".neuroforge", "node_modules", ".venv", "venv", "dist", "build", "target", "__pycache__"}]
            for name in sorted(names):
                path = Path(current) / name
                rel = path.relative_to(self.root).as_posix()
                low = rel.lower()
                if name in {"Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml"}:
                    discovered["container_files"].append(rel)
                if name in {"nginx.conf", "Caddyfile", "traefik.yml", "haproxy.cfg"} or "nginx" in low:
                    discovered["reverse_proxy"].append(rel)
                if rel.startswith(".github/workflows/"):
                    discovered["ci_files"].append(rel)
                if path.suffix.lower() in {".py", ".txt", ".toml", ".yml", ".yaml", ".json", ".md", ".conf"} and path.stat().st_size < 300_000:
                    try:
                        text = path.read_text(encoding="utf-8", errors="replace").lower()
                    except OSError:
                        continue
                    for key, tokens in patterns.items():
                        if any(token in text for token in tokens) and rel not in discovered[key] and len(discovered[key]) < 8:
                            discovered[key].append(rel)
        cpu = facts.get("cpu")
        ram = facts.get("ram_gb")
        storage = facts.get("storage_gb")
        network = facts.get("network_mbps")
        dau = facts.get("expected_dau")
        budget = facts.get("monthly_budget")
        options = [
            {"id": "single_vps", "title": "Single VPS", "fit": "Small/internal workloads with a single app + database and acceptable downtime risk.", "cost_consideration": "Lowest fixed cost; includes one server plus backups.", "complexity": "low", "migration": "Direct deploy; snapshot before changes.", "backup": "Scheduled DB/files backup to separate storage with tested restore.", "rollback": "Redeploy previous artifact and restore snapshot if schema changed.", "operational_risks": ["single point of failure", "noisy-neighbor CPU/RAM contention", "manual failover"]},
            {"id": "vertical_scaling", "title": "Vertical Scaling", "fit": "Growing monolith where code is not ready for horizontal distribution.", "cost_consideration": "Higher server tier cost; simplest ops.", "complexity": "low-medium", "migration": "Resize instance and restart with maintenance window.", "backup": "Snapshot before resize; verify DB storage.", "rollback": "Resize back to previous tier and restore snapshot if needed.", "operational_risks": ["hardware ceiling", "restart downtime", "cost spikes"]},
            {"id": "multiple_app_instances", "title": "Multiple Application Instances", "fit": "Stateless web workers behind a load balancer; sessions/media moved to shared stores.", "cost_consideration": "Multiple app instances + shared DB/cache/storage.", "complexity": "medium", "migration": "Externalize sessions/uploads, add health checks, deploy two instances.", "backup": "Back up shared DB/object storage and instance images.", "rollback": "Route traffic back to previous pool/image; keep DB migrations backward-compatible.", "operational_risks": ["sticky-session/state bugs", "cache stampede", "deployment version skew"]},
            {"id": "database_separation", "title": "Database Separation", "fit": "App CPU/IO competes with DB or backups/restores affect app latency.", "cost_consideration": "Separate managed DB or dedicated server; network egress/latency.", "complexity": "medium", "migration": "Dump/restore or replication with read-only validation before cutover.", "backup": "Automated DB snapshots/PITR with restore drills.", "rollback": "Keep old DB read-only snapshot; switch connection string back within tested window.", "operational_risks": ["network latency", "connection pool sizing", "backup/restore drift"]},
            {"id": "horizontal_scaling", "title": "Horizontal Scaling", "fit": "Measured CPU/request bottleneck with stateless services and shared state.", "cost_consideration": "Autoscaling instances, load balancer, shared cache/storage, observability.", "complexity": "medium-high", "migration": "Make app stateless, add load balancer, externalize sessions/media, rollout gradually.", "backup": "Shared DB/object-store backups; infrastructure-as-code snapshots.", "rollback": "Scale old version pool back up; feature-flag new paths; avoid destructive migrations.", "operational_risks": ["distributed state bugs", "thundering herd", "cost overruns"]},
            {"id": "load_balancing", "title": "Load Balancing", "fit": "Multiple app instances, TLS termination, health checks and zero-downtime rolling deploys.", "cost_consideration": "Managed LB or HA proxy pair plus TLS certs/monitoring.", "complexity": "medium", "migration": "Place LB in front, verify health checks and timeouts, shift traffic gradually.", "backup": "Back up LB/proxy config and certificates inventory (not private keys in repo).", "rollback": "Keep direct/previous route ready; revert LB config atomically.", "operational_risks": ["misconfigured timeouts", "sticky sessions", "TLS/cert expiry"]},
            {"id": "high_availability", "title": "High Availability", "fit": "Business-critical systems with zero/low downtime requirements and measured failure cost.", "cost_consideration": "Multi-zone app/DB replicas, managed LB, monitoring, on-call; highest cost.", "complexity": "high", "migration": "Staged multi-zone rollout, replication/failover drills, runbooks.", "backup": "Cross-region backups, PITR and regular failover/restore drills.", "rollback": "Traffic shift to stable zone/version; replicated data failback plan with reconciliation.", "operational_risks": ["split-brain", "replication lag", "complex incident response", "significant cost"]},
        ]
        recommended = "single_vps"
        reason = "Start simple; no evidence justifies distributed complexity yet."
        if cpu is not None or ram is not None:
            if (isinstance(cpu, (int, float)) and cpu <= 2) or (isinstance(ram, (int, float)) and ram <= 4):
                recommended, reason = "single_vps", "Small server facts fit a single VPS for low/unknown traffic; measure before scaling."
            elif isinstance(cpu, (int, float)) and cpu >= 8 and isinstance(ram, (int, float)) and ram >= 16:
                recommended, reason = "multiple_app_instances", "Larger server and likely concurrency justify preparing stateless app instances, but only after measurement."
        if isinstance(dau, (int, float)) and dau >= 100_000:
            recommended, reason = "load_balancing", "Large expected audience suggests load balancing and horizontal scaling after load tests and statelessness."
        if not discovered["backup_refs"]:
            reason += " Backup/restore procedure was not evidenced and must be designed before production."
        return {
            "root": str(self.root),
            "facts": facts,
            "discovered": discovered,
            "recommended": {"topology": recommended, "reason": reason, "provisional": True, "requires_load_test": True, "budget": budget},
            "topology_options": options,
            "capacity_inputs": {"cpu": cpu, "ram_gb": ram, "storage_gb": storage, "network_mbps": network, "expected_dau": dau},
            "actions_executed": [],
            "approval_required_for_changes": True,
            "boundaries": ["No deployment, DNS, firewall, production infrastructure or database change was executed.", "Do not deploy or alter production infrastructure without explicit authorization.", "Recommendations are proportional to supplied facts; run load/capacity tests before scaling decisions."],
        }


__all__ = ["InfrastructureAssessor"]
