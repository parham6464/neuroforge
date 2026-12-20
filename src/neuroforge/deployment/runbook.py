"""Operational runbook generation from detected stack, readiness and chosen strategy.

The runbook is a template grounded in detected facts. Commands are suggestions
with explicit placeholders for environment-specific values; nothing here is
executed, and no production readiness is claimed.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from .strategy import StrategyAdvisor, StrategyContext


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class RunbookSection:
    title: str
    steps: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Runbook:
    title: str
    generated_at: str
    strategy_id: str
    strategy_name: str
    stack: dict[str, Any]
    sections: list[RunbookSection] = field(default_factory=list)
    readiness_failed: list[str] = field(default_factory=list)
    readiness_unknown: list[str] = field(default_factory=list)
    executed: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "generated_at": self.generated_at,
            "strategy_id": self.strategy_id,
            "strategy_name": self.strategy_name,
            "stack": self.stack,
            "sections": [section.to_dict() for section in self.sections],
            "readiness_failed": self.readiness_failed,
            "readiness_unknown": self.readiness_unknown,
            "executed": self.executed,
            "warnings": self.warnings,
        }

    def to_markdown(self) -> str:
        lines = [
            f"# {self.title}",
            "",
            f"- **Generated:** {self.generated_at}",
            f"- **Strategy:** {self.strategy_name} (`{self.strategy_id}`)",
            f"- **Detected stack:** {', '.join(self.stack.get('stack', [])) or 'unknown'}",
            f"- **Architecture style:** {self.stack.get('architecture_style') or 'unknown'}",
            "",
            "> Generated from static analysis. No command in this runbook was executed by NeuroForge. Replace every `<placeholder>` with real values and run steps in staging first.",
            "",
        ]
        if self.warnings:
            lines += ["## Warnings", *[f"- {warning}" for warning in self.warnings], ""]
        for index, section in enumerate(self.sections, start=1):
            lines += [f"## {index}. {section.title}", ""]
            lines += [f"{step_no}. {step}" for step_no, step in enumerate(section.steps, start=1)]
            if section.notes:
                lines.append("")
                lines += [f"> {note}" for note in section.notes]
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"


class RunbookGenerator:
    def generate(
        self,
        *,
        strategy_id: str = "auto",
        profile: Any = None,
        readiness: Any = None,
        context: StrategyContext | None = None,
        project_name: str = "Project",
    ) -> Runbook:
        stack_list = list(profile.stack_technologies()) if profile is not None and hasattr(profile, "stack_technologies") else list(getattr(profile, "stack", []) or [])
        style = getattr(profile, "architecture_style", "") if profile is not None else ""
        backend = list(getattr(profile, "backend", []) or [])
        frontend = list(getattr(profile, "frontend", []) or [])
        mobile = list(getattr(profile, "mobile", []) or [])
        databases = list(getattr(profile, "databases", []) or [])
        days = _now()
        warnings: list[str] = []
        if strategy_id == "auto":
            recommendation = StrategyAdvisor().recommend(context or StrategyContext())
            strategy_id = recommendation["recommended"]
            strategy_name = recommendation["recommended_name"]
        else:
            match = next((option for option in StrategyAdvisor().options() if option.id == strategy_id), None)
            if match is None:
                raise ValueError(f"unknown deployment strategy: {strategy_id}")
            strategy_name = match.name
            warnings.append("Strategy supplied explicitly; confirm it matches real traffic/uptime requirements.")

        readiness_failed: list[str] = []
        readiness_unknown: list[str] = []
        items = getattr(readiness, "items", None)
        if items is None and isinstance(readiness, dict):
            raw_items = readiness.get("items", [])
            for item in raw_items:
                status = item.get("status")
                label = f"{item.get('title')} [{(item.get('evidence') or '')[:140]}]"
                if status == "fail":
                    readiness_failed.append(label)
                elif status == "unknown":
                    readiness_unknown.append(label)
        elif items is not None:
            for item in items:
                label = f"{item.title} [{(item.evidence or '')[:140]}]"
                if item.status == "fail":
                    readiness_failed.append(label)
                elif item.status == "unknown":
                    readiness_unknown.append(label)
        if not readiness_failed and not readiness_unknown and readiness is None:
            warnings.append("No deployment readiness assessment supplied; run `neuroforge deploy-review` first.")

        sections: list[RunbookSection] = []

        known = ", ".join(stack_list) or "not detected"
        sections.append(
            RunbookSection(
                title="Scope, evidence and assumptions",
                steps=[
                    f"Confirm this runbook applies to the intended release of `{project_name}` and environment `<target-environment>`.",
                    f"Detected stack: {known}. Primary language: `{getattr(profile, 'primary_language', 'unknown') if profile is not None else 'unknown'}`. Databases: {', '.join(databases) or 'none detected'}.",
                    "Review open assumptions and unknowns in the engineering blueprint before production changes.",
                    "Record the release commit SHA, artifact digest and operator in the evidence log at the end of this runbook.",
                ],
                notes=[
                    "Static analysis cannot prove that secrets are set, backups restore, migrations are reversible or health endpoints work.",
                    "Use an isolated staging environment with non-production data for rehearsal.",
                ],
            )
        )
        sections.append(
            RunbookSection(
                title="Prerequisites and secrets",
                steps=[
                    "Store production secrets in `<secret-manager-or-env>`; never commit `.env` files or keys. Confirm least-privilege credentials for the app, database, storage and monitoring.",
                    "Copy the documented variable names into the target environment and verify none are missing (`neuroforge deploy-review`).",
                    "Confirm DNS/TLS certificates, allowed hosts/origins, secure cookie flags and debug/development mode disabled in production settings.",
                    "Confirm capacity was checked with `neuroforge capacity` and, for launch scale, a controlled load test.",
                ],
            )
        )
        predeploy = [
            "Run the full test suite, linter and security scan in CI and require a green gate (`neuroforge verify`).",
            "Confirm the target artifact was built from the reviewed commit, not an unreviewed branch.",
            "Review pending database migrations and confirm they use expand/contract compatibility.",
            "Confirm a fresh backup exists before migrating, and that the previous artifact remains available for rollback.",
        ]
        artifacts: list[str] = []
        if any("Django" in stack for stack in backend + stack_list):
            artifacts.append("Django detected: run `python manage.py check --deploy`, `python manage.py migrate --noinput` and `python manage.py collectstatic --noinput` as separate release steps.")
        if "Django REST Framework" in backend + stack_list:
            artifacts.append("DRF API detected: run API smoke tests and verify authentication/permission headers on protected endpoints.")
        if any("Next.js" in stack for stack in frontend + stack_list) or "Vite" in frontend + stack_list:
            artifacts.append("Node frontend detected: run `npm ci && npm run build` in CI and deploy immutable static assets separately from the API when possible.")
        if "Prisma" in databases + stack_list:
            artifacts.append("Prisma detected: apply migrations with `npx prisma migrate deploy` from a single job.")
        if mobile:
            artifacts.append("Flutter/mobile detected: build signed artifacts in CI (`flutter build apk --release` / `flutter build ipa --release` with `<keystore/signing>`), and verify store metadata before rollout.")
        if any("PostgreSQL" in stack for stack in databases + stack_list):
            artifacts.append("PostgreSQL detected: verify connection pooling limits, slow-query logging and PITR/backup retention.")
        sections.append(RunbookSection(title="Pre-deploy verification", steps=predeploy, notes=artifacts))

        sections.append(
            RunbookSection(
                title="Backup and restore drill",
                steps=[
                    "Take a fresh encrypted backup and record its identifier `<backup-id>` and timestamp.",
                    "Restore that backup into an isolated environment (never over production) and verify row counts/checksums for critical tables: `<tables>`.",
                    "Record restore duration against `<RTO>` and tolerated data loss against `<RPO>`; if unknown, set them before launch.",
                    "Confirm backup access is least-privilege and deletion/retention matches policy.",
                ],
                notes=["A backup that has never been restored is an assumption, not evidence."],
            )
        )

        deploy_steps = [
            "Announce the deploy window and confirm the on-call/owner `<release-owner>`.",
            "Create the release artifact: `<build-and-package-command>` and record the digest.",
            "Apply release steps from the pre-deploy section; stop on any failed health check.",
            f"Deploy using the chosen strategy ({strategy_name}): `<deploy-command-for-{strategy_id}>`.",
            "Run the smoke checks below before sending production traffic; if any fails, execute the rollback section.",
        ]
        if strategy_id in {"docker_compose", "separated_app_db", "managed_paas"}:
            deploy_steps.insert(2, "Build/push an immutable image tagged with the commit SHA: `docker build -t <registry>/<image>:<sha> . && docker push <registry>/<image>:<sha>`. Keep the previous tag for rollback.")
        if strategy_id in {"multiple_app_load_balancer", "orchestration_ha"}:
            deploy_steps.append("Roll out incrementally (one instance or 25% of replicas at a time) and watch error rate/p95 latency between batches before continuing.")
        sections.append(RunbookSection(title="Deployment procedure", steps=deploy_steps))

        sections.append(
            RunbookSection(
                title="Database migration safety",
                steps=[
                    "Take a verified backup before migrating and confirm rollback approach for the migration.",
                    "Run migrations once from a single dedicated job/step, not from every app replica.",
                    "Prefer additive expand/contract migrations; never edit migrations that were already applied.",
                    "After migration, verify schema version and a read/write smoke query against the new release.",
                ],
                notes=[
                    "Django: `python manage.py migrate --noinput` after `python manage.py showmigrations`.",
                    "Alembic/SQLAlchemy: `alembic upgrade head`; Prisma: `npx prisma migrate deploy`.",
                    "These commands are stack templates; replace with your actual release command.",
                ],
            )
        )
        sections.append(
            RunbookSection(
                title="Health, smoke and real browser verification",
                steps=[
                    "Check health/readiness endpoint: `curl -fsS https://<domain>/<health-path>` returns 200 with expected dependency checks.",
                    "Exercise critical user journeys with test accounts: `<login>`, `<primary purchase/booking flow>`, `<cancellation/refund if applicable>`.",
                    "Verify persistence through a fresh connection/read-back, not just HTTP 200 responses.",
                    "Run `neuroforge verify --url https://<staging-or-production-smoke-url> --require-db` where authorized and attach the evidence file; verify mobile and desktop viewports.",
                    "Check application logs, error tracking, queue/worker health and latency for at least `<observation-window>` minutes after release.",
                ],
            )
        )
        sections.append(
            RunbookSection(
                title="Rollback and incident response",
                steps=[
                    "If smoke checks or error-rate/latency thresholds fail, stop the rollout immediately and notify `<on-call>`.",
                    "Roll back the application artifact to the previous immutable tag/digest: `<rollback-command>`.",
                    "Roll back a database migration only if it is backward-compatible; otherwise prefer a forward fix and restore from backup only as a last resort with explicit approval.",
                    "Re-run health/smoke checks on the rolled-back version and open an incident record with timeline and evidence.",
                ],
            )
        )
        sections.append(
            RunbookSection(
                title="Monitoring, alerting and CI/CD gates",
                steps=[
                    "Alert on smoke/uptime failure, 5xx error rate > `<error-threshold>`, p95 latency > `<latency-threshold>`, CPU/RAM > `<threshold>`, DB connection saturation, disk < 20%, and queue depth/age > `<threshold>`.",
                    "Send alerts to `<pager-or-chat-channel>` with runbook link and dashboard URL.",
                    "CI/CD pipeline gates: lint -> type/schema checks -> unit/integration tests -> security scan -> build immutable artifact -> deploy staging -> smoke tests -> manual approval for production.",
                    "Keep rollback and migration steps automated or scripted where possible; record deploy and rollback events with commit SHA.",
                ],
                notes=["Tune thresholds from measured baseline traffic; no thresholds were invented for this project."],
            )
        )
        gaps = [f"FAIL: {item}" for item in readiness_failed] + [f"UNKNOWN: {item}" for item in readiness_unknown]
        sections.append(
            RunbookSection(
                title="Open readiness gaps to close",
                steps=gaps or ["No readiness gaps were supplied; run `neuroforge deploy-review` and attach the report."],
                notes=["Do not treat this runbook as production approval while failed checks remain open."],
            )
        )
        sections.append(
            RunbookSection(
                title="Evidence log template",
                steps=[
                    "Release: `<commit-sha>` / artifact `<digest>` / owner `<name>` / date `<UTC timestamp>`.",
                    "Backup ID `<backup-id>`, restore drill result `<pass/fail>` and duration `<minutes>`.",
                    "Commands executed and exit codes: `<append actual output or evidence file path>`.",
                    "Smoke checks / browser audit Evidence IDs: `<attach neuroforge verify evidence JSON>`.",
                    "Rollback used? `<yes/no>`; incident link `<url>`.",
                ],
                notes=["This runbook is a template generated from static analysis; it was not executed. Complete and attach real evidence during the actual release."],
            )
        )
        return Runbook(
            title=f"Deployment Runbook — {project_name}",
            generated_at=days,
            strategy_id=strategy_id,
            strategy_name=strategy_name,
            stack={
                "stack": stack_list,
                "architecture_style": style,
                "primary_language": getattr(profile, "primary_language", "") if profile is not None else "",
                "backend": backend,
                "frontend": frontend,
                "mobile": mobile,
                "databases": databases,
            },
            sections=sections,
            readiness_failed=readiness_failed,
            readiness_unknown=readiness_unknown,
            executed=False,
            warnings=warnings,
        )
