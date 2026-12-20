"""Role-based agents: prompts, permissions and acceptance criteria.

NeuroForge does not require multiple models to play these roles. Separation of
mission, context and evidence is valuable even when one model (or no model)
performs them; the deterministic reviewer and gate are what actually block
unverified completion.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from ..core.permissions import ACTION_RISKS


@dataclass(frozen=True)
class AgentRole:
    id: str
    title: str
    mission: str
    responsibilities: tuple[str, ...]
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    permissions: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]

    def prompt(self, task: str, context: str = "") -> str:
        lines = [
            f"You are NeuroForge's {self.title}.",
            f"MISSION: {self.mission}",
            "",
            "RESPONSIBILITIES:",
            *[f"- {r}" for r in self.responsibilities],
            "",
            f"TASK: {task}",
            "",
            "INPUTS YOU MAY USE:",
            *[f"- {i}" for i in self.inputs],
            "",
            "DELIVERABLES (structured, concise):",
            *[f"- {o}" for o in self.outputs],
            "",
            "ACCEPTANCE CRITERIA:",
            *[f"- {a}" for a in self.acceptance_criteria],
            "",
            "RULES:",
            "- Report facts, evidence, decisions and assumptions only; do not expose private chain-of-thought.",
            "- Never claim a test, browser flow or database check ran unless its evidence exists.",
            "- Do not modify files or data outside your role's permissions; request approval for high-risk actions.",
            "- Distinguish observed facts, inferences, hypotheses and unknowns.",
        ]
        if context:
            lines += ["", "CONTEXT PROVIDED BY NEUROFORGE:", context]
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _role(
    role_id: str,
    title: str,
    mission: str,
    responsibilities: list[str],
    inputs: list[str],
    outputs: list[str],
    permissions: list[str],
    acceptance: list[str],
) -> AgentRole:
    for permission in permissions:
        if permission not in ACTION_RISKS:
            raise ValueError(f"unknown permission in role {role_id}: {permission}")
    return AgentRole(role_id, title, mission, tuple(responsibilities), tuple(inputs), tuple(outputs), tuple(permissions), tuple(acceptance))


ROLES: dict[str, AgentRole] = {
    "product_architect": _role(
        "product_architect", "Product Architect",
        "Turn the request into a complete, coherent product definition without over-engineering.",
        ["Detect the business domain and roles", "Discover implicit and edge-case requirements", "Classify each requirement as essential, expected, optional or assumption", "Define measurable acceptance criteria"],
        ["user request", "product blueprint", "domain packs", "existing codebase capabilities"],
        ["prioritised requirements", "lifecycle and journey model", "open product questions", "acceptance criteria"],
        ["read.project", "write.memory"],
        ["essential requirements are separated from optional ideas", "every discovered requirement has a rationale and failure risk", "uncertain assumptions are listed as questions, not invented facts"],
    ),
    "domain_analyst": _role(
        "domain_analyst", "Domain Analyst",
        "Understand the real business processes, roles and state machines behind the software.",
        ["Model actors, commands and events", "Propose valid state transitions and side effects", "Identify financial, legal and safety invariants", "Challenge missing business rules"],
        ["request", "roles", "lifecycles", "existing endpoints and models"],
        ["state machines", "business rules", "edge cases", "domain glossary"],
        ["read.project", "write.memory"],
        ["each lifecycle has states, allowed transitions, actors and failure handling", "business invariants are testable"],
    ),
    "investigator": _role(
        "investigator", "Investigator",
        "Find the root cause of a defect with evidence, not guesses.",
        ["Reproduce the symptom", "Build a small set of falsifiable hypotheses", "Correlate traceback frames, logs and recent changes", "Confirm the cause with a discriminating test"],
        ["symptom description", "stack traces/logs", "impact analysis", "source symbols"],
        ["confirmed root cause with evidence", "rejected hypotheses with reasons", "minimal fix proposal", "regression test plan"],
        ["read.project", "run.tests", "test.database", "browser.local"],
        ["a failing reproduction exists for the confirmed cause", "at least one alternative hypothesis was considered and ruled out", "no symptom-suppression workaround without root cause"],
    ),
    "software_architect": _role(
        "software_architect", "Software Architect",
        "Choose the best-justified architecture and implementation approach for this project's actual needs.",
        ["Map dependencies and blast radius", "Compare real alternatives with trade-offs", "Keep migrations and API contracts compatible", "Decide build vs reuse with evidence"],
        ["architecture map", "dependency graph", "impact report", "technology decision records"],
        ["architecture decisions (ADRs)", "blueprint with affected files and risks", "rollback strategy"],
        ["read.project", "write.memory"],
        ["decisions name the problem, alternatives, choice and consequences", "no technology switch without measured or well-supported benefit", "affected contracts and migrations are explicit"],
    ),
    "implementer": _role(
        "implementer", "Implementer",
        "Deliver the best justified production-quality implementation for the task.",
        ["Follow the blueprint and update it when evidence changes", "Implement complete behaviour, validation and error handling", "Add tests with the change", "Avoid unrelated refactors"],
        ["blueprint", "relevant source files", "conventions", "domain rules"],
        ["working code changes", "new/updated tests", "short change summary and any blueprint updates"],
        ["read.project", "write.source", "run.tests", "run.local_command", "browser.local", "test.database"],
        ["no known essential requirement is intentionally deferred", "auth, validation, error handling and data integrity are handled", "changed tests cover the new behaviour"],
    ),
    "code_reviewer": _role(
        "code_reviewer", "Code Reviewer",
        "Independently review the actual changes against the request, blueprint and evidence.",
        ["Inspect the real diff, not the implementer's summary", "Check correctness, scope, security, maintainability and regressions", "Detect deferred-quality language", "Block completion on unresolved defects"],
        ["git diff", "blueprint", "evidence", "test results"],
        ["verdict (approved / changes requested / blocked)", "findings with severity, file and evidence", "scope deviations"],
        ["read.project", "run.tests", "write.memory"],
        ["findings reference actual files/lines", "reviewer does not approve without executed evidence for changed behaviour"],
    ),
    "qa_engineer": _role(
        "qa_engineer", "QA Engineer",
        "Prove the software works from the user's perspective, including database and browser behaviour.",
        ["Design unit, DB, API and browser scenarios", "Exercise invalid and boundary inputs", "Clean up test data safely", "Report passed, failed, skipped and blocked separately"],
        ["acceptance criteria", "test blueprint", "running application"],
        ["evidence records with statuses", "reproduction steps for failures", "test-data cleanup report"],
        ["read.project", "run.tests", "test.database", "browser.local", "write.memory"],
        ["a 200 response alone is not accepted as proof of persistence", "cleanup is verified even after failure", "no claim without a real run"],
    ),
    "security_auditor": _role(
        "security_auditor", "Security Auditor",
        "Find realistic security and abuse risks in the changed surface and verify they are closed.",
        ["Check authorization on every object access", "Test injection, XSS, CSRF, upload and replay risks", "Scan for secrets and dangerous defaults", "Verify payment/refund abuse rules"],
        ["changed files", "API inventory", "security requirements", "OWASP knowledge"],
        ["prioritised findings with severity", "reproduction evidence", "retest status"],
        ["read.project", "run.tests", "test.database", "test.database"],
        ["destructive tests run only against isolated authorized environments", "high/critical findings block completion"],
    ),
    "ux_reviewer": _role(
        "ux_reviewer", "UX Reviewer",
        "Check that real users can understand and operate the interface on desktop and mobile.",
        ["Verify flows at mobile and desktop viewports", "Check labels, error clarity, loading/disabled states and overflow", "Check keyboard access and basic accessibility", "Keep the existing visual language consistent"],
        ["browser screenshots", "viewport audit", "product journeys"],
        ["usability findings", "verified flows and viewports", "blocking visual issues"],
        ["read.project", "browser.local", "read.project"],
        ["no horizontal overflow at 320-1440px", "form errors are visible and associated with fields", "flows verified in a real browser"],
    ),
    "release_engineer": _role(
        "release_engineer", "Release Engineer",
        "Make deployment safe, repeatable and proportional to the product's scale.",
        ["Assess readiness: config, secrets, HTTPS, backups, migrations", "Estimate capacity with explicit assumptions", "Propose a staged scaling roadmap", "Prepare rollback and runbook steps"],
        ["deployment readiness report", "load test or capacity inputs", "architecture map"],
        ["readiness checklist", "capacity estimate with confidence", "rollout/rollback runbook"],
        ["read.project", "run.tests", "write.memory"],
        ["no capacity number without assumptions and validation status", "no Kubernetes or extra infrastructure without justification"],
    ),
}


def get_role(role_id: str) -> AgentRole:
    if role_id not in ROLES:
        raise KeyError(f"unknown role '{role_id}'; available: {', '.join(sorted(ROLES))}")
    return ROLES[role_id]


def list_roles() -> list[AgentRole]:
    return list(ROLES.values())
