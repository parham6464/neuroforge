"""Adaptive project-level delivery lifecycle planning."""

from __future__ import annotations

from typing import Any

_PHASES = ("DISCOVER", "UNDERSTAND", "MODEL", "PLAN", "INVESTIGATE", "IMPLEMENT", "TEST", "REVIEW", "REPAIR", "VERIFY", "DOCUMENT", "RELEASE")


class DeliveryLifecyclePlanner:
    def plan(self, request: str, *, mode: str = "full_engineering", workflow_id: str = "general") -> dict[str, Any]:
        lower = (request or "").lower()
        report_only = mode == "report"
        debug = mode == "debug"
        research = any(w in lower for w in ("research", "find the best", "compare alternatives", "تحقیق", "بهترین"))
        production = any(w in lower for w in ("production-ready", "deploy", "release", "آماده تولید", "انتشار"))
        phases: list[dict[str, str]] = []

        def add(phase: str, status: str, reason: str) -> None:
            phases.append({"phase": phase, "status": status, "reason": reason})

        add("DISCOVER", "execute", "Validate repository, technologies, constraints and current state.")
        add("UNDERSTAND", "execute", "Resolve intent, scope, product requirements and ambiguity.")
        add("MODEL", "execute" if not debug else "conditional", "Build domain/workflow/architecture model; in debug scope keep it focused on affected behavior.")
        add("PLAN", "execute", "Create dependency-aware task graph with acceptance criteria and permissions.")
        add("INVESTIGATE", "execute", "Gather evidence, reproduce defects and research alternatives where uncertainty is material.")
        add("IMPLEMENT", "skip" if report_only else ("conditional" if debug else "execute"), "Report Mode is read-only." if report_only else "Debug Mode implements only root-cause fixes; Full Engineering implements justified complete scope." if debug else "Implement verified changes transactionally.")
        add("TEST", "skip" if report_only else "execute", "Report Mode runs no mutating checks; other modes execute focused and broader checks.")
        add("REVIEW", "conditional" if report_only else "execute", "Independent review of findings/changes; mandatory diff review for any edit.")
        add("REPAIR", "skip" if report_only else "conditional", "Only when fresh validation fails and a bounded safe strategy exists; never repeat identical failed actions.")
        add("VERIFY", "execute", "Quality Gate and evidence-based completion; missing required checks cannot PASS.")
        add("DOCUMENT", "conditional", "Update docs/report when changes or decisions affect usage, architecture, operations or limitations.")
        add("RELEASE", "requires_approval", "Release/deployment is never automatic; requires explicit authorization and separate runbook/rollback evidence." if production else "No release requested; even so, any deployment/DNS/production change is out of scope and requires explicit approval.")
        return {
            "request": request,
            "mode": mode,
            "workflow": workflow_id,
            "phases": phases,
            "research_required": research,
            "release_policy": {"requires_explicit_approval": True, "auto_deploy": False, "note": "Deployment, Git push, DNS, production infrastructure and destructive migrations always require explicit approval."},
            "principle": "Adaptive phases: execute only relevant work, but never skip essential verification silently.",
        }


__all__ = ["DeliveryLifecyclePlanner"]
