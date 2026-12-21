"""Human-readable Markdown reports and session handovers."""

from __future__ import annotations

from .core.models import Evidence, ExecutionMode, RunResult, TestStatus

_MODE_LABELS = {
    ExecutionMode.REPORT: "Report (read-only)",
    ExecutionMode.DEBUG: "Debug (root-cause fix)",
    ExecutionMode.FULL_ENGINEERING: "Full Engineering",
}


def evidence_table(evidence: list[Evidence]) -> list[str]:
    lines = ["| Check | Kind | Status | Actual |", "|---|---|---|---|"]
    for ev in evidence:
        lines.append(f"| {ev.name} | {ev.kind} | `{ev.status.value}` | {ev.actual.replace('|', '/')[:180]} |")
    return lines


def render_plan_markdown(result: RunResult) -> str:
    sections = result.sections
    overview = sections.get("overview", {})
    architecture = sections.get("architecture", {})
    product = sections.get("product", {})
    coverage = sections.get("coverage", {})
    impact = sections.get("impact", {})
    context = sections.get("context", {})
    mode_label = _MODE_LABELS.get(result.mode, result.mode.value)
    lines = [
        f"# NeuroForge — {result.blueprint.goal if result.blueprint else result.request[:80]}",
        "",
        f"**Mode:** {mode_label} (`{result.mode.value}`)  •  **Run:** `{result.run_id}`  •  **Project:** `{result.project}`",
    ]
    if result.intent is not None:
        lines.append(f"**Intent detection:** confidence {result.intent.confidence:.2f}; signals: {', '.join(result.intent.signals) or 'none'}; {result.intent.reason}")
    lines += [
        "",
        "> AI-First, NeuroForge-Assisted: this plan is optional assistance, not a mandatory workflow. The AI owns the strategy and final decisions, may use native host tools outside NeuroForge, and may reorder, replace or skip suggested steps. Implementation is done by the AI/agent and verified with fresh evidence.",
        "",
        f"- **Decision authority:** {getattr(result.blueprint, 'decision_authority', 'AI')}  •  **Blueprint advisory only:** {'yes' if getattr(result.blueprint, 'advisory_only', True) else 'no'}",
        "",
        "## What NeuroForge found",
        f"- **Codebase:** {overview.get('file_count', 0)} files, {overview.get('symbol_count', 0)} symbols, {overview.get('route_count', 0)} routes, {overview.get('model_count', 0)} models, {overview.get('test_file_count', 0)} test files",
    ]
    stack = architecture.get("stack") or []
    if stack:
        lines.append(f"- **Stack:** {', '.join(stack[:10])}")
    if architecture.get("architecture_style"):
        lines.append(f"- **Style:** {architecture['architecture_style']}")
    domains = product.get("domains") or []
    if domains:
        lines.append("- **Detected domains:** " + "; ".join(f"{d['title']} ({d['confidence']}, score {d['score']})" for d in domains))
    else:
        lines.append("- **Detected domains:** none confidently detected — product questions are listed in the blueprint")
    if coverage:
        lines.append(
            f"- **Coverage signals (heuristic):** {coverage.get('coverage_percent', 0)}% of essential+expected requirements have matching code identifiers; "
            f"{len(coverage.get('missing_essential', []))} essential and {len(coverage.get('missing_expected', []))} expected gaps. Verify behaviour with tests, not names."
        )
    if impact:
        lines.append(f"- **Impact:** risk `{impact.get('risk')}`, {len(impact.get('direct_dependents', []))} direct dependents, {len(impact.get('transitive_dependents', []))} transitive, {len(impact.get('affected_routes', []))} routes in blast radius")

    reqs = product.get("requirements") or []
    discovered = [r for r in reqs if r.get("discovered") and r.get("category") in {"essential", "expected"}]
    if discovered:
        lines += [
            "",
            "## Requirements you did not spell out (but the product needs)",
            "| Category | Requirement | Why it matters | Request mentioned? | Coverage signal |",
            "|---|---|---|---|---|",
        ]
        for req in discovered[:12]:
            lines.append(f"| `{req['category']}` | {req['title']} | {req.get('risk_if_missing', '')} | no | {req.get('coverage', 'unknown')} |")
        lines += ["", "_Coverage is signal-based (identifier matching) and needs behavioural verification._"]

    if result.blueprint is not None:
        lines += ["", "---", "", result.blueprint.to_markdown().rstrip()]

    if result.evidence:
        lines += ["", "## Verification evidence (executed in this run)", "", *evidence_table(result.evidence)]
    else:
        lines += ["", "## Verification evidence", "", "No test or verification command was executed by this plan run."]
    if result.gate is not None:
        lines += ["", "## Quality Gate", "", f"**{result.gate.status}** — {result.gate.summary}", "", "| Check | Required | Result | Detail |", "|---|---|---|---|"]
        for check in result.gate.checks:
            lines.append(f"| {check.name} | {'yes' if check.required else 'no'} | `{check.status.value}` | {check.reason.replace('|', '/')} |")
    elif result.mode == ExecutionMode.REPORT:
        lines += ["", "## Quality Gate", "", "Not applicable: Report Mode is read-only and makes no implementation claim."]

    knowledge = sections.get("knowledge") or []
    if knowledge:
        lines += ["", "## Knowledge applied", ""]
        seen_urls: set[str] = set()
        for hit in knowledge:
            key = hit.get("url") or hit.get("title")
            if key in seen_urls:
                continue
            seen_urls.add(key)
            lines.append(f"- [{hit.get('title')}]({hit.get('url')}) — {hit.get('publisher')} ({hit.get('heading')})")
    memory_hits = sections.get("memory_hits") or []
    if memory_hits:
        lines += ["", "## Relevant project memory", ""]
        for memory in memory_hits[:5]:
            lines.append(f"- `{memory.get('category')}/{memory.get('id')}` {memory.get('title')} — {memory.get('excerpt', '')[:140]}")
    if context:
        lines += [
            "",
            "## Context budget",
            f"{context.get('total_chars', 0)} / {context.get('max_chars', 0)} chars (≈{context.get('estimated_tokens', 0)} tokens); "
            f"sections: {', '.join(s['name'] for s in context.get('sections', [])) or 'none'}; dropped: {', '.join(context.get('dropped', [])) or 'none'}",
        ]
    lines += ["", "## Honest limits", "", "- Deterministic analysis (AST/regex heuristics) can miss dynamic behaviour, aliasing and custom frameworks.", "- Untested areas must not be described as working; attach verification evidence before claiming implementation is done."]
    return "\n".join(lines) + "\n"


def build_handover(result: RunResult) -> str:
    evidence = result.evidence
    passed = sum(1 for ev in evidence if ev.status == TestStatus.PASSED)
    failed = [ev for ev in evidence if ev.status == TestStatus.FAILED]
    lines = [
        f"# Session Handover — {result.blueprint.task_id if result.blueprint else result.run_id}",
        "",
        f"- **Request:** {result.request}",
        f"- **Mode:** `{result.mode.value}`",
        f"- **Run id:** `{result.run_id}`",
        f"- **Finished at:** {result.started_at} (duration {result.duration_ms} ms)",
        "",
        "## What was discovered",
    ]
    overview = result.sections.get("overview", {})
    lines.append(f"- {overview.get('file_count', 0)} files indexed; stack: {', '.join((result.sections.get('architecture') or {}).get('stack') or []) or 'unknown'}")
    product = result.sections.get("product") or {}
    discovered = [r for r in product.get("requirements", []) if r.get("discovered") and r.get("category") in {"essential", "expected"}]
    lines.append(f"- Discovered essential/expected requirements: {len(discovered)}")
    lines.append(f"- Blueprint affected files: {', '.join(result.blueprint.affected_files[:8]) if result.blueprint and result.blueprint.affected_files else 'none determined'}")
    lines += [
        "",
        "## Verification",
        f"- Evidence items: {len(evidence)} (passed {passed}, failed {len(failed)})",
    ]
    if result.gate is not None:
        lines.append(f"- Quality Gate: **{result.gate.status}** — {result.gate.summary}")
    else:
        lines.append("- Quality Gate: not applicable (Report Mode)")
    lines += ["", "## Next steps"]
    if result.gate is not None and result.gate.status == "PASS":
        lines.append("- Verification gate passed. Review the diff, confirm product fit, and ship.")
    elif result.gate is not None:
        lines.append("- Implement the blueprint (or fix failing checks), execute tests/browser/DB verification, then evaluate the gate again.")
    else:
        lines.append("- Review the report with the product owner. A new request in Debug or Full Engineering mode is required before changing code.")
    if result.blueprint is not None and result.blueprint.unknown_questions:
        lines += ["", "## Open questions", *[f"- {q}" for q in result.blueprint.unknown_questions[:6]]]
    lines += ["", "## Remaining risks", *([f"- {r}" for r in (result.blueprint.risks[:6] if result.blueprint else [])] or ["- None recorded."])]
    return "\n".join(lines) + "\n"
