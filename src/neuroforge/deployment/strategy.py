"""Deployment strategy advisor: proportional complexity with explicit triggers."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class StrategyContext:
    product_type: str = "internal"
    expected_dau: int | None = None
    measured_rps: float | None = None
    peak_rps: float | None = None
    zero_downtime_required: bool = False
    compliance_or_data_residency: bool = False
    multi_region_required: bool = False
    team_size: int = 1
    managed_services_allowed: bool = True
    has_background_jobs: bool = False
    is_web_app: bool = True
    service_count: int = 1
    current_strategy: str = ""


@dataclass
class StrategyOption:
    id: str
    name: str
    complexity: int  # 1 (simplest) .. 5
    cost_tier: str
    components: list[str]
    best_for: str
    pros: list[str]
    cons: list[str]
    avoid_when: list[str]
    move_when: list[str]
    score: int = 0
    fit: str = ""
    reasons: list[str] = field(default_factory=list)
    cautions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StrategyAdvisor:
    """Ranks strategies from the simplest workable topology to full HA orchestration."""

    TIER_TIERS = {
        "single_vps": "minimum_viable",
        "docker_compose": "minimum_viable",
        "separated_app_db": "recommended_production",
        "managed_paas": "recommended_production",
        "multiple_app_load_balancer": "growth",
        "orchestration_ha": "high_availability",
    }

    def options(self) -> list[StrategyOption]:
        return [
            StrategyOption(
                id="single_vps",
                name="Single VPS with process supervision",
                complexity=1,
                cost_tier="minimum_viable",
                components=["1 VPS", "reverse proxy with HTTPS", "app process (systemd/gunicorn/uvicorn/pm2)", "database (on host or managed)", "scheduled backups"],
                best_for="Launch, prototypes, internal tools and low-traffic sites with a single operator.",
                pros=["Lowest cost and moving parts", "Easy to reason about and debug", "Fast to deploy"],
                cons=["Single point of failure", "Manual failover and patching", "Vertical scaling only"],
                avoid_when=["zero-downtime deploys are required", "multi-region or strict compliance/dedicated isolation is required"],
                move_when="Traffic grows, backups/restore risk is unacceptable, or the database competes with the app for CPU/IO.",
            ),
            StrategyOption(
                id="docker_compose",
                name="Single VM with Docker Compose and reverse proxy",
                complexity=2,
                cost_tier="minimum_viable",
                components=["1 VM", "Docker images pinned by digest/tag", "docker compose (app, optional worker/queue)", "Caddy/Nginx/Traefik HTTPS", "off-host encrypted backups"],
                best_for="Small teams wanting reproducible builds/rollbacks on one host without a platform team.",
                pros=["Reproducible images and local/production parity", "Simple rollback to a previous image tag", "Cheap"],
                cons=["Still a single host unless replicated", "You patch the host and manage volumes", "No native zero-downtime"],
                avoid_when=["zero-downtime or high availability is a hard requirement"],
                move_when="A single host cannot meet peak load, or database backup/restore risk needs managed separation.",
            ),
            StrategyOption(
                id="separated_app_db",
                name="Separated app host with managed PostgreSQL, object storage and CDN",
                complexity=2,
                cost_tier="recommended_production",
                components=["Stateless app host/container", "managed PostgreSQL with PITR backups", "Redis (optional)", "object storage + CDN for uploads/static", "off-host encrypted backups", "monitoring/health checks"],
                best_for="Typical production web apps and commerce sites with predictable moderate traffic.",
                pros=["Backups and patching handled by the managed DB", "Database no longer competes with app CPU/IO", "Media scales via object storage/CDN"],
                cons=["Recurring managed-service cost", "Two systems to configure and monitor", "App host may still be a single point of failure"],
                avoid_when=["no managed data service is permitted by policy or budget", "zero-downtime is required without a second app instance"],
                move_when="Zero-downtime is required, a single host saturates at peak with 30%+ headroom, or workers need isolation.",
            ),
            StrategyOption(
                id="managed_paas",
                name="Managed PaaS/containers with managed database",
                complexity=3,
                cost_tier="recommended_production",
                components=["Managed container/PaaS service (e.g. ECS, Cloud Run, App Runner, Azure Container Apps)", "managed PostgreSQL", "secret manager", "managed ingress/HTTPS", "object storage/CDN", "monitoring"],
                best_for="Small teams without an infrastructure specialist that want rolling deploys and managed HTTPS/scaling.",
                pros=["Less server maintenance", "Rolling releases and easier scaling", "Built-in logs/secrets integration"],
                cons=["Provider lock-in and variable cost", "Less control over networking/runtime", "Cold starts or limits for long-running work/WebSockets"],
                avoid_when=["providers are restricted", "long-lived WebSocket/queue workloads exceed platform limits"],
                move_when="Multi-service ownership or compliance/residency requires finer network and orchestration control.",
            ),
            StrategyOption(
                id="multiple_app_load_balancer",
                name="Multiple stateless app servers behind a load balancer",
                complexity=3,
                cost_tier="growth",
                components=["2+ stateless app instances across zones", "load balancer/health checks", "managed database + connection pooler", "Redis for shared cache/sessions/queues", "background workers", "object storage/CDN", "central logs and alerts"],
                best_for="Growing web apps that need zero-downtime rolling deploys and headroom under peak load.",
                pros=["Rolling deploys and surviving one instance failure", "Horizontal app scaling", "Workers isolate slow I/O from requests"],
                cons=["Requires shared state outside app memory", "More moving parts (LB, pooler, cache, workers)", "Sticky sessions and WebSockets need design"],
                avoid_when=["measured traffic and uptime needs are still satisfied by one host"],
                move_when="Reporting/read queries contend with writes, multi-region latency matters, or compliance demands isolation.",
            ),
            StrategyOption(
                id="orchestration_ha",
                name="Multi-zone orchestration (managed Kubernetes) with HA database and DR",
                complexity=5,
                cost_tier="high_availability",
                components=["Managed Kubernetes or equivalent orchestrator", "multi-zone app deployments with pod disruption budgets", "HA database with replicas/failover", "autoscaling", "service mesh/ingress as needed", "central observability/alerting", "tested disaster-recovery plan"],
                best_for="Organisations with several services, dedicated platform capacity, strict uptime SLAs or multi-region requirements.",
                pros=["Strong fault tolerance and rollout control", "Autoscaling and self-healing", "Standardised multi-service deployment"],
                cons=["Highest operational and cognitive cost", "Requires platform skills or a managed control plane", "Easy to overspend or misconfigure"],
                avoid_when=["a small team has one or two services and no uptime SLA that demands it", "no one can operate and upgrade the cluster long-term"],
                move_when="Not a default; adopt only with demonstrated scale, compliance or SLO need and staffing plan.",
            ),
        ]

    def recommend(self, context: StrategyContext | None = None) -> dict[str, Any]:
        ctx = context or StrategyContext()
        options = self.options()
        five_nines = ctx.zero_downtime_required or ctx.multi_region_required or ctx.compliance_or_data_residency
        for option in options:
            score = 2  # neutral baseline; simpler options get a small tie-break bonus
            reasons: list[str] = []
            cautions: list[str] = []
            if option.id == "single_vps":
                if not ctx.zero_downtime_required:
                    score += 2
                    reasons.append("lowest complexity fits launch/low-traffic needs")
                if not ctx.managed_services_allowed:
                    score += 1
                    reasons.append("no managed platform dependency")
                if ctx.zero_downtime_required:
                    cautions.append("cannot provide zero-downtime or host-level redundancy")
                if ctx.compliance_or_data_residency:
                    score -= 2
                    cautions.append("single-host isolation/DR rarely satisfies compliance or residency")
                if ctx.managed_services_allowed:
                    score -= 1
                    cautions.append("misses managed backups/patching; verify backup restore before launch")
            elif option.id == "docker_compose":
                score += 1
                if not ctx.managed_services_allowed:
                    score += 2
                    reasons.append("reproducible deployment without a managed platform")
                if ctx.team_size <= 2:
                    score += 1
                    reasons.append("low operational overhead for a small team")
                if ctx.zero_downtime_required:
                    score -= 2
                    cautions.append("single-host Docker Compose is not zero-downtime by itself")
            elif option.id == "separated_app_db":
                if ctx.managed_services_allowed and ctx.is_web_app:
                    score += 3
                    reasons.append("managed database backups + off-host storage match typical production needs")
                if not ctx.managed_services_allowed:
                    score -= 3
                    cautions.append("requires managed database/object storage; policy disallows it")
                if ctx.expected_dau is not None and ctx.expected_dau > 20_000:
                    score -= 1
                    cautions.append("high expected DAU suggests sizing with a load test and planning for multiple app instances")
                if ctx.zero_downtime_required:
                    score -= 1
                    cautions.append("single app host is a rolling-deploy single point of failure")
            elif option.id == "managed_paas":
                if ctx.managed_services_allowed:
                    score += 3 if ctx.team_size <= 3 else 1
                    reasons.append("less server maintenance and managed HTTPS/rolling deploys")
                else:
                    score -= 4
                    cautions.append("managed platform is not allowed by current constraints")
                if ctx.has_background_jobs:
                    score += 1
                    reasons.append("run background work as a separate managed service/worker")
                if ctx.zero_downtime_required:
                    score += 1
                    reasons.append("supports rolling deployments with health checks")
                cautions.append("check cold starts, timeout/WebSocket limits and egress pricing")
            elif option.id == "multiple_app_load_balancer":
                if ctx.zero_downtime_required:
                    score += 3
                    reasons.append("rolling deploys and instance failure tolerance")
                if (ctx.peak_rps or 0) >= 60 or (ctx.expected_dau or 0) >= 20_000 or (ctx.measured_rps or 0) >= 80:
                    score += 3
                    reasons.append("expected traffic/load suggests more than one app instance")
                if ctx.has_background_jobs:
                    score += 1
                    reasons.append("separate workers keep slow I/O out of request threads")
                if not ctx.zero_downtime_required and (ctx.expected_dau or 0) < 20_000 and (ctx.peak_rps or 0) < 60 and (ctx.measured_rps or 0) < 80:
                    score -= 2
                    cautions.append("no measured or explicit traffic/zero-downtime trigger yet")
                if ctx.managed_services_allowed:
                    score += 1
                    reasons.append("works with managed load balancer/database")
                if ctx.multi_region_required or ctx.compliance_or_data_residency:
                    score -= 2
                    cautions.append("multi-region/compliance requirements often need a managed HA/orchestrated topology with tested failover")
            elif option.id == "orchestration_ha":
                if ctx.multi_region_required or ctx.compliance_or_data_residency:
                    score += 5
                    reasons.append("multi-region/compliance needs justify HA orchestration")
                if ctx.service_count >= 4 and ctx.team_size >= 5:
                    score += 4
                    reasons.append("many services and a platform-capable team amortise orchestration cost")
                if ctx.zero_downtime_required and (ctx.multi_region_required or ctx.compliance_or_data_residency or ctx.service_count >= 4):
                    score += 1
                    reasons.append("zero-downtime rolling deploys with HA database")
                if not five_nines and ctx.service_count < 4:
                    score -= 4
                    cautions.append("complexity and cost are not justified without multi-region/SLA/many-service drivers")
                if ctx.team_size < 4:
                    score -= 2
                    cautions.append("small team may not be able to operate/upgrade a cluster safely")
                cautions.append("budget for control plane, observability, upgrades and DR exercises")
            option.score = score
            option.reasons = reasons
            option.cautions = cautions

        ranked = sorted(options, key=lambda o: (-o.score, o.complexity, o.id))
        best = ranked[0]
        best.fit = "recommended"
        for other in ranked[1:]:
            other.fit = "alternative" if other.score >= best.score - 2 else "overkill_for_now" if other.complexity > best.complexity else "simpler_option"
        # Deterministic tie-break prefers the simpler topology when justifiable.
        result = {
            "context": asdict(ctx),
            "recommended": best.id,
            "recommended_name": best.name,
            "recommended_cost_tier": best.cost_tier,
            "summary": f"Start with {best.name} (complexity {best.complexity}/5). Adopt more infrastructure only when the stated triggers or measurements justify it.",
            "guidance": "Strategy choice is a transparent heuristic over your stated constraints, not a benchmark. Validate with a load test, backup restore drill and current provider pricing.",
            "ranked": [option.to_dict() for option in ranked],
        }
        return result

    @staticmethod
    def to_markdown(result: dict[str, Any]) -> str:
        best = next((o for o in result["ranked"] if o["id"] == result["recommended"]), result["ranked"][0])
        lines = [
            "# Deployment Strategy Recommendation",
            "",
            f"**Recommended:** `{best['name']}` (complexity {best['complexity']}/5, cost tier `{best['cost_tier']}`)",
            "",
            f"> {result['guidance']}",
            "",
            f"- **Components:** {', '.join(best['components'])}",
            f"- **Why:** {'; '.join(best['reasons']) or 'default safe profile'}",
            f"- **Cautions:** {'; '.join(best['cautions']) or 'none recorded'}",
            f"- **Move on when:** {best['move_when']}",
            "",
            "## Ranked options",
            "| Fit | Strategy | Score | Complexity | Cost tier | Cautions |",
            "|---|---|---:|---:|---|---|",
        ]
        for option in result["ranked"]:
            lines.append(f"| {option['fit']} | {option['name']} | {option['score']} | {option['complexity']}/5 | {option['cost_tier']} | {'; '.join(option['cautions']) or '—'} |")
        lines += ["", "_A load test, restored backup drill and current provider quote turn this recommendation into an evidence-based decision._"]
        return "\n".join(lines) + "\n"
