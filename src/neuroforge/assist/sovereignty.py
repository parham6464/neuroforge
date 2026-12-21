"""Sovereignty principles, host capability awareness and optional assistance catalogue."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

COGNITIVE_SOVEREIGNTY = "COGNITIVE_SOVEREIGNTY"
ASSISTANCE_MODEL = "AI-First, NeuroForge-Assisted"
HUMAN_AUTHORITY = "Human authority over protected operations remains mandatory."
AI_LEAD_STATEMENT = (
    "The AI is the engineering lead and owns intent understanding, reasoning, strategy, tool selection, "
    "investigation, debugging, implementation decisions and final engineering judgment. "
    "NeuroForge is an optional, model-independent assistance and oversight layer."
)
ASSISTANCE_PRINCIPLES: tuple[str, ...] = (
    "Cognitive Sovereignty: the AI owns engineering thinking and decisions.",
    "Non-Exclusive Assistance: NeuroForge is optional; native host tools and external methods remain valid.",
    "Proactive Blind-Spot Awareness: NeuroForge surfaces possible omissions as reminders, not commands.",
    "Evidence-Based Oversight: tool results are evidence to evaluate, not unquestionable truth.",
    "Human Authority: safety, authorization and approval boundaries remain in force.",
)
AUTHORITY_MAP: dict[str, str] = {
    "understand_user_intent": "AI",
    "choose_engineering_strategy": "AI",
    "research_and_source_selection": "AI",
    "tool_selection_and_execution": "AI",
    "architecture_and_technology_selection": "AI",
    "debugging_and_root_cause_analysis": "AI",
    "implementation_decisions": "AI",
    "verification_strategy": "AI",
    "final_engineering_judgment": "AI",
    "protocol_reminders": "NeuroForge (optional assistance)",
    "blind_spot_detection": "NeuroForge (optional assistance)",
    "evidence_and_quality_checks": "NeuroForge (optional assistance)",
    "security_and_approval_reminders": "NeuroForge (optional assistance)",
    "protected_operation_authorization": "User",
}
ANTI_PATTERNS: tuple[str, ...] = (
    "NeuroForge-only execution",
    "Mandatory internal tool routing",
    "Planner-controlled reasoning",
    "Treating tool output as unquestionable truth",
    "Empty result interpreted as absence",
    "Fixed workflows treated as universal",
    "Internal workflow completion presented as engineering completion",
    "NeuroForge becoming a prerequisite for basic AI engineering",
)
SAFETY_BOUNDARIES: tuple[str, ...] = (
    "Git push and release publication require explicit user authorization.",
    "Deployment, destructive operations, production database changes and irreversible operations require explicit approval.",
    "Secrets, real financial transactions, real SMS/email actions and privileged installations require explicit approval.",
    "High-risk dependency upgrades require approval; read-only inspection, local analysis and reversible local work are not blocked.",
    "AI autonomy never overrides genuine security policies or user restrictions.",
)
PROTOCOL_CHECKLISTS: dict[str, tuple[str, ...]] = {
    "debugging": ("Reproduce the symptom from evidence before changing code.", "List competing hypotheses and test them independently.", "Verify the original symptom after the change."),
    "root_cause_analysis": ("Separate symptom, trigger and underlying cause.", "Trace data and control flow to the origin; do not stop at the first plausible line.", "State confidence and what would falsify the hypothesis."),
    "software_architecture": ("Check module boundaries, dependency direction and existing patterns.", "Prefer the smallest coherent change that preserves working architecture.", "Record material trade-offs and rollback options."),
    "security": ("Check authorization on every sensitive action, not only hidden UI.", "Keep secrets out of code, logs reports and shared tables.", "Verify dependency, configuration and callback assumptions with evidence."),
    "performance": ("Measure a baseline before optimizing.", "Distinguish runtime hot paths from migrations, fixtures and temporary scripts.", "Compare before/after on the same workload."),
    "testing": ("Write a failing regression test before fixing a defect where practical.", "Exercise boundaries, invalid input and negative paths.", "Never treat zero analyzed tests as perfect quality."),
    "browser_engineering": ("Verify rendered behavior in a real browser, not only HTML strings.", "Check console, failed requests, overflow, broken images and key journeys.", "Cover mobile and desktop viewports when layout is affected."),
    "accessibility": ("Ensure every input has a programmatic label and controls have accessible names.", "Check contrast, focus order, keyboard use and text size.", "Confirm fixes in the rendered page."),
    "deployment": ("Verify effective production configuration, not only presence of env hooks.", "Confirm health checks, backups, TLS and secure cookie behavior.", "Keep deployment and release behind explicit approval."),
    "database_migrations": ("Check migration state and reversibility before altering schemas.", "Test against realistic data and back up before destructive changes.", "Never silently rewrite existing migrations."),
    "dependency_management": ("Follow nested requirement and lock references recursively.", "Compare declared and installed versions; verify advisories with OSV.", "Run tests after upgrades and treat unpinned ranges as unknown."),
    "business_logic": ("Trace the actual workflow, roles and ownership rules.", "Separate explicit requirements from assumptions and optional ideas.", "Add regression tests for each business rule touched."),
    "game_engineering": ("Balance visual realism with measurable runtime budget.", "Verify asset licenses and platform limits.", "Test real input, timing and frame behavior on target hardware when available."),
    "ai_computer_vision": ("Evaluate with representative data and explicit error metrics.", "Record dataset, model and environment provenance.", "Check latency, privacy and failure modes before claiming improvement."),
    "country_specific_requirements": ("Separate interface language from operating jurisdiction.", "Verify payment, tax and privacy requirements against official local sources.", "Treat country packs as references requiring current confirmation."),
    "human_perception_product_quality": ("Technical passing is not proof of clarity, trust or polish.", "Ask what a first-time user notices, understands and feels unsure about.", "Never present simulated heuristics as real human validation."),
}
_CHECKLISTS = PROTOCOL_CHECKLISTS  # backward-friendly alias for callers that import either name.

_HOST_CAPABILITY_NAMES = ("filesystem", "shell", "browser", "image_view", "network", "database", "tests", "package_metadata")


def detect_host_capabilities(provided: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Report host capabilities honestly from caller-supplied host facts.

    Default is ``unknown``: NeuroForge must not claim that the AI has browser, shell,
    image or filesystem access unless the actual host environment provides it.
    """
    provided = dict(provided or {})
    result: dict[str, dict[str, Any]] = {}
    for name in _HOST_CAPABILITY_NAMES:
        value = provided.get(name)
        if value is True or value == "available":
            status = "available"
        elif value is False or value == "unavailable":
            status = "unavailable"
        else:
            status = "unknown"
        result[name] = {
            "status": status,
            "reported_by_host": name in provided,
            "native_tools_permitted": True,
            "note": "Native host capabilities remain independent of NeuroForge; NeuroForge does not replace or gate them."
            if status != "unknown"
            else "Unknown is not claimed as available; the AI may still use native host tools where they exist.",
        }
    return result


def _capability(
    name: str,
    purpose: str,
    *,
    inputs: list[str],
    outputs: list[str],
    limitations: list[str],
    side_effects: str,
    native_alternative: str,
) -> dict[str, Any]:
    return {
        "name": name,
        "purpose": purpose,
        "inputs": inputs,
        "outputs": outputs,
        "limitations": limitations,
        "side_effects": side_effects,
        "optional": True,
        "native_alternative": native_alternative,
    }


def assistance_catalog() -> list[dict[str, Any]]:
    """Describe optional NeuroForge assistance so the AI can choose whether and how to use it."""
    return [
        _capability("repository_inspection", "Index project structure, symbols, routes and dependency graphs as optional context.", inputs=["project root"], outputs=["architecture summary", "indexed evidence"], limitations=["Heuristics can miss dynamic behavior or unsupported syntax."], side_effects="Reads project files; may write index state under .neuroforge.", native_alternative="Read files, ripgrep and inspect the repository directly with native host tools."),
        _capability("dependency_scan", "Resolve nested Python requirements references and optionally query OSV for pinned packages.", inputs=["project root", "online opt-in"], outputs=["dependency inventory", "advisory findings"], limitations=["Unpinned ranges remain unknown; non-Python ecosystems are partial."], side_effects="Read-only; network only when online is explicitly enabled.", native_alternative="Inspect requirements files, package metadata and installed environments directly."),
        _capability("test_quality_review", "Statically review test methods including unittest class methods for weak patterns.", inputs=["test paths"], outputs=["per-test quality findings and coverage state"], limitations=["Static heuristics do not measure runtime flakiness or semantic adequacy."], side_effects="Read-only.", native_alternative="Run tests, read assertions and perform mutation or manual test review."),
        _capability("result_consistency_review", "Flag suspicious zero or incomplete tool results and suggest independent verification.", inputs=["tool output", "project evidence"], outputs=["blind-spot reminders with evidence and recommended checks"], limitations=["Reminders are advisory; they do not prove a defect or dictate work."], side_effects="Read-only.", native_alternative="Challenge results yourself by reading the referenced files and running experiments."),
        _capability("deployment_readiness", "Review production configuration hygiene from repository evidence.", inputs=["project root", "optional effective production config evidence"], outputs=["readiness items with pass/fail/unknown statuses"], limitations=["Repository inspection cannot prove live environment values without evidence."], side_effects="Read-only.", native_alternative="Inspect environment, server config, headers and runtime settings directly."),
        _capability("performance_analysis", "Find static performance leads and run isolated query-plan measurements.", inputs=["project root", "optional SQLite database and workload columns"], outputs=["candidate findings and measurement gaps"], limitations=["Static leads are not proof of a bottleneck; migrations and temp files are excluded."], side_effects="Read-only; measurement helpers do not change production data.", native_alternative="Profile the application with native tools, query counters, traces and load measurements."),
        _capability("browser_audit", "Run optional real-browser audits for overflow, accessibility, console and network issues.", inputs=["isolated or authorized URL", "viewports"], outputs=["issues and screenshots"], limitations=["Requires Playwright and explicit authorization for non-local targets."], side_effects="Opens pages in a headless browser; read-only unless a separate repair is authorized.", native_alternative="Use native browser or Playwright tools directly and inspect the page yourself."),
        _capability("security_review", "Combine static secret/configuration checks with optional authorized HTTP header observations.", inputs=["project root", "optional authorized URL"], outputs=["confirmed observations and potential findings"], limitations=["Not a penetration test; reachability and business impact need confirmation."], side_effects="Read-only; network only for authorized URL checks.", native_alternative="Read auth code, inspect configuration, test callbacks and review advisories directly."),
        _capability("protocol_reminders", "Offer concise context-relevant checklists for common engineering disciplines.", inputs=["task context", "optional topic"], outputs=["checklist reminders"], limitations=["Guidance only; never a mandatory execution template."], side_effects="None.", native_alternative="Apply your own engineering checklist and judgment."),
        _capability("evidence_and_decision_ledger", "Separate observed facts, verified results, inferences, hypotheses and recommendations.", inputs=["claims", "evidence sources"], outputs=["traceable ledger entries"], limitations=["Recording a hypothesis never converts it into a confirmed fact."], side_effects="Writes optional state under .neuroforge.", native_alternative="Keep your own evidence notes and cite observed command output."),
        _capability("capability_acquisition", "Design, test in isolation and register optional adapters when a genuine capability gap exists.", inputs=["capability gap", "approval for privileged installs"], outputs=["verified optional adapter or honest plan"], limitations=["Privileged installs require approval; missing capability is not a dead end."], side_effects="May write installed adapters under .neuroforge/capabilities after conformance and security review.", native_alternative="Implement a small local script or experiment yourself without installing anything."),
        _capability("global_knowledge", "Offer governed prior experience as a non-primary research source.", inputs=["query", "optional project context"], outputs=["candidate knowledge with provenance and validation level"], limitations=["Prior experience is not a substitute for current project evidence; always verify."], side_effects="Reads local knowledge store.", native_alternative="Research primary sources or test the idea directly in the current project."),
        _capability("hpei", "Ask human-experience and product-quality questions when technical checks pass.", inputs=["UI/UX evidence", "page metrics"], outputs=["experience gaps and reminder questions"], limitations=["Simulated heuristics are not human validation."], side_effects="Read-only.", native_alternative="Review the rendered product with users and your own product judgment."),
    ]


def assistance_overview(host_capabilities: dict[str, Any] | None = None) -> dict[str, Any]:
    caps = detect_host_capabilities(host_capabilities)
    catalog = assistance_catalog()
    return {
        "identity": ASSISTANCE_MODEL,
        "cognitive_sovereignty": COGNITIVE_SOVEREIGNTY,
        "decision_authority": "AI",
        "assistance_role": "optional_advisory_and_oversight",
        "statement": AI_LEAD_STATEMENT,
        "principles": list(ASSISTANCE_PRINCIPLES),
        "anti_patterns": list(ANTI_PATTERNS),
        "authority_map": dict(AUTHORITY_MAP),
        "safety_boundaries": list(SAFETY_BOUNDARIES),
        "host_capabilities": caps,
        "host_capability_policy": "Host capabilities are reported only from actual host facts; unknown is not claimed as available. NeuroForge never replaces or gates native host tools.",
        "assistance": {"decision_authority": "AI", "non_exclusive": True, "optional_by_default": True, "catalog": [item["name"] for item in catalog]},
        "catalog": catalog,
        "protocols": {key: list(value) for key, value in PROTOCOL_CHECKLISTS.items()},
    }


def strategy_options(mode: str) -> list[str]:
    """Alternative strategies; the first is a DEO suggestion, not a mandatory workflow."""
    options = {
        "report": [
            "DEO suggestion: discover, analyze, investigate applicable checks and produce a read-only evidence report.",
            "Native-first deep inspection: read code, logs, tests and runtime behavior directly before consulting NeuroForge.",
            "Experiment-first: run isolated, read-only experiments or reproductions to verify hypotheses.",
            "Independent evidence review: challenge suspicious or zero tool results with a separate method.",
        ],
        "debug": [
            "DEO suggestion: reproduce the symptom, confirm the root cause, apply a targeted fix and verify regression behavior.",
            "Native-first: inspect the failing path, logs and source directly before using any NeuroForge suggestion.",
            "Experiment-first: write a small isolated reproduction or test to discriminate competing hypotheses.",
            "Parallel investigation: split independent hypotheses across native tools or subagents, then reconcile evidence.",
        ],
        "full_engineering": [
            "DEO suggestion: discover scope, design the best-first change, implement with tests, review and verify.",
            "Incremental native slices: deliver a small working change first, verify it, then extend.",
            "Risk-first: tackle the highest-uncertainty integration or data boundary with an experiment before broad edits.",
            "Parallel workstreams: split independent modules or verification tasks across native tools or subagents.",
        ],
    }
    return list(options.get(mode, options["full_engineering"]))


def cognitive_sovereignty_contract() -> dict[str, Any]:
    return {
        "principle": COGNITIVE_SOVEREIGNTY,
        "model": ASSISTANCE_MODEL,
        "statement": AI_LEAD_STATEMENT,
        "ai_owns": [key for key, value in AUTHORITY_MAP.items() if value == "AI"],
        "neuroforge_provides": [key for key, value in AUTHORITY_MAP.items() if value.startswith("NeuroForge")],
        "human_authority": HUMAN_AUTHORITY,
        "non_exclusive": [
            "The AI may use NeuroForge capabilities, ignore non-mandatory suggestions, or continue without them.",
            "The AI may choose its own strategy, tools, research methods and native host capabilities.",
            "NeuroForge tracks work; it does not control reasoning or force fixed workflows.",
            "Missing tools or zero scanner results never end independent investigation.",
        ],
        "safety_boundaries": list(SAFETY_BOUNDARIES),
        "anti_patterns": list(ANTI_PATTERNS),
    }


def render_assistance_contract() -> str:
    lines = [ASSISTANCE_MODEL, AI_LEAD_STATEMENT, "", f"{COGNITIVE_SOVEREIGNTY}:", *[f"- {item}" for item in ASSISTANCE_PRINCIPLES], "", "Ownership:"]
    lines += [f"- {topic.replace('_', ' ')}: {owner}" for topic, owner in AUTHORITY_MAP.items()]
    lines += ["", "Safety boundaries:", *[f"- {item}" for item in SAFETY_BOUNDARIES], "", "Anti-patterns that must not return:", *[f"- {item}" for item in ANTI_PATTERNS]]
    return "\n".join(lines) + "\n"


def run_optional_assistance(tool_name: str, operation: Callable[[], Any]) -> dict[str, Any]:
    """Execute an optional assistance operation; failures are data, never fatal to native work."""
    try:
        result = operation()
        return {"tool": tool_name, "status": "ok", "result": result, "error": None, "optional": True}
    except Exception as exc:  # optional assistance boundary: isolate tool failure from native workflow
        return {"tool": tool_name, "status": "failed", "result": None, "error": f"{type(exc).__name__}: {exc}", "optional": True}


__all__ = [
    "ANTI_PATTERNS",
    "ASSISTANCE_MODEL",
    "ASSISTANCE_PRINCIPLES",
    "AUTHORITY_MAP",
    "COGNITIVE_SOVEREIGNTY",
    "HUMAN_AUTHORITY",
    "PROTOCOL_CHECKLISTS",
    "SAFETY_BOUNDARIES",
    "assistance_catalog",
    "assistance_overview",
    "cognitive_sovereignty_contract",
    "detect_host_capabilities",
    "render_assistance_contract",
    "run_optional_assistance",
    "strategy_options",
]
