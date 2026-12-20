"""Evidence-based report format for the autonomous engineering environment."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ..core.models import utc_now

IDENTITY_STATEMENT = "NeuroForge is an autonomous, independent, evidence-driven software engineering intelligence."
IDENTITY_PRINCIPLES = (
    "Independent thinking: challenge unsound assumptions with evidence and alternatives.",
    "Engineering ownership: follow the outcome through implementation, regression checks and review.",
    "Proactive intelligence: surface material risks and missing requirements, ranked by impact.",
    "Technical honesty: separate observed facts, inferences and recommendations; never fabricate evidence.",
    "Pragmatic excellence: choose the simplest reliable solution that fits the actual project.",
    "Continuous learning: store verified project decisions and failed approaches, never unverified guesses as facts.",
)

# Collaboration contract shared by deterministic agents and any optional LLM provider.
ROLE_CONTRACTS: dict[str, dict[str, Any]] = {
    "product_architect": {"owns": ["product scope", "implicit requirements", "acceptance criteria"], "must_not": ["invent obligations that change product direction without confirmation"], "evidence": ["requirement blueprint", "confidence and assumptions"]},
    "domain_analyst": {"owns": ["business rules", "lifecycle edge cases", "role permissions"], "must_not": ["treat guesses as confirmed rules"], "evidence": ["rule source", "affected journey"]},
    "investigator": {"owns": ["reproduction", "root cause", "competing hypotheses"], "must_not": ["declare a cause without reproduction or concrete code evidence"], "evidence": ["diagnostic output", "file references"]},
    "software_architect": {"owns": ["module boundaries", "trade-offs", "migration risk"], "must_not": ["rewrite working architecture for fashion"], "evidence": ["dependency/impact analysis", "alternatives considered"]},
    "implementer": {"owns": ["targeted reversible changes", "regression tests"], "must_not": ["judge its own work as complete", "weaken checks or touch protected files"], "evidence": ["diff", "targeted test output"]},
    "code_reviewer": {"owns": ["independent diff review", "scope, security and anti-shortcut checks"], "must_not": ["rubber-stamp without reading the actual diff"], "evidence": ["reviewed files", "verdict and blockers"]},
    "qa_engineer": {"owns": ["test selection", "reproduction and regression evidence"], "must_not": ["claim unexecuted checks passed"], "evidence": ["executed commands", "pass/fail counts"]},
    "security_auditor": {"owns": ["secret, dependency and static-risk review"], "must_not": ["expose secrets in findings"], "evidence": ["scanner output", "remediation guidance"]},
    "performance_engineer": {"owns": ["measured bottlenecks", "correctness-preserving optimization"], "must_not": ["add caching/indexing without evidence and trade-off review"], "evidence": ["measurement", "before/after result"]},
    "ux_accessibility_reviewer": {"owns": ["responsive, accessibility and interaction checks"], "must_not": ["claim visual correctness without rendering evidence"], "evidence": ["browser viewport results", "accessibility findings"]},
    "release_engineer": {"owns": ["build/package/deployment readiness"], "must_not": ["deploy or publish without approval"], "evidence": ["build output", "readiness gaps and runbook"]},
}


@dataclass
class EngineeringReport:
    objective: str
    mode: str
    phase: str = ""
    technologies: list[str] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    intended_actions: list[str] = field(default_factory=list)
    changes: list[dict[str, Any]] = field(default_factory=list)
    tested: list[dict[str, Any]] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    remaining_risks: list[str] = field(default_factory=list)
    permission_boundaries: list[str] = field(default_factory=list)
    confidence: dict[str, str] = field(default_factory=dict)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    agents: list[dict[str, Any]] = field(default_factory=list)
    generated_at: str = field(default_factory=utc_now)
    identity: str = IDENTITY_STATEMENT

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            "# NeuroForge Engineering Report",
            "",
            f"> {self.identity}",
            "",
            f"- **Objective:** {self.objective}",
            f"- **Mode:** `{self.mode}`",
            f"- **Active phase:** {self.phase or 'not recorded'}",
            f"- **Generated:** {self.generated_at}",
            f"- **Detected technologies:** {', '.join(self.technologies) if self.technologies else 'none detected'}",
            "",
            "## What was discovered and why it matters",
        ]
        if self.findings:
            for finding in self.findings:
                severity = finding.get("severity", "info")
                title = finding.get("title", "Finding")
                detail = finding.get("message", "")
                lines.append(f"- **[{severity}] {title}** — {detail}")
        else:
            lines.append("- No findings were recorded in this phase.")
        lines += ["", "## Planned actions"]
        lines += [f"- {item}" for item in self.intended_actions] or ["- None recorded."]
        lines += ["", "## Actual changes"]
        if self.changes:
            for change in self.changes:
                lines.append(f"- **{change.get('status', 'recorded')}** {change.get('title', 'change')}: {change.get('detail', '')}")
                for file in change.get("files", []):
                    lines.append(f"  - `{file}`")
        else:
            lines.append("- No project files were changed.")
        lines += ["", "## Executed verification"]
        if self.tested:
            lines += ["| Check | Status | Evidence |", "|---|---|---|"]
            for item in self.tested:
                lines.append(f"| {str(item.get('name', '')).replace('|', '/')} | `{item.get('status', 'unknown')}` | {str(item.get('detail', '')).replace('|', '/')[:220]} |")
        else:
            lines.append("- No checks were executed; this is NOT evidence of correctness.")
        lines += ["", "## Unresolved and remaining risks"]
        unresolved = self.unresolved + self.remaining_risks
        lines += [f"- {item}" for item in unresolved] or ["- None recorded by the deterministic checks; residual risk always remains."]
        lines += ["", "## Autonomy and permission boundaries"]
        lines += [f"- {item}" for item in self.permission_boundaries] or ["- Standard policy applies."]
        lines += ["", "## Confidence and evidence classification"]
        if self.confidence:
            for key, value in self.confidence.items():
                lines.append(f"- **{key}:** {value}")
        if self.evidence:
            lines.append("")
            lines.append("| Classification | State | Statement | Sources |")
            lines.append("|---|---|---|---|")
            for entry in self.evidence:
                sources = ", ".join(str(s) for s in entry.get("sources", [])) or "none"
                lines.append(f"| {entry.get('classification')} | {entry.get('state')} | {str(entry.get('statement', '')).replace('|', '/')[:180]} | {sources.replace('|', '/')[:120]} |")
        if self.agents:
            lines += ["", "## Agent responsibilities"]
            lines += [f"- **{a.get('role')}:** {a.get('responsibility')}" for a in self.agents]
        return "\n".join(lines) + "\n"


def render_identity_contract() -> str:
    """Provider-independent contract consumed by optional LLM prompts and agent context."""
    lines = [IDENTITY_STATEMENT, "", "Non-negotiable behaviour:", *[f"- {item}" for item in IDENTITY_PRINCIPLES], "", "Agent collaboration contract:"]
    for role, contract in ROLE_CONTRACTS.items():
        lines.append(f"- {role}: owns {', '.join(contract['owns'])}; must not {', '.join(contract['must_not'])}; evidence {', '.join(contract['evidence'])}.")
    return "\n".join(lines) + "\n"


__all__ = ["EngineeringReport", "IDENTITY_PRINCIPLES", "IDENTITY_STATEMENT", "ROLE_CONTRACTS", "render_identity_contract"]
