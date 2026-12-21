"""Strategic planner: turns evidence into a living, actionable Blueprint."""

from __future__ import annotations

from typing import Any

from ..assist.sovereignty import strategy_options
from .models import Blueprint, ExecutionMode, IntentDecision, PlanStep, RequirementCategory
from .policy import WorkCategory, classify_work


class StrategicPlanner:
    def create_blueprint(
        self,
        *,
        request: str,
        mode: ExecutionMode,
        intent: IntentDecision,
        overview: dict[str, Any],
        architecture: Any = None,
        product: Any = None,
        coverage: Any = None,
        impact: Any = None,
        knowledge_hits: list[Any] | tuple[Any, ...] = (),
        protected_paths: list[str] | tuple[str, ...] = (),
        max_affected: int = 15,
    ) -> Blueprint:
        del intent, knowledge_hits  # already represented in sections/report; planner only needs decisions
        language_counts = list((overview.get("languages") or {}).items())[:3]
        langs = ", ".join(f"{name} ({count})" for name, count in language_counts)
        stack = architecture.stack_technologies() if architecture is not None else []
        state_parts = [
            f"{overview.get('file_count', 0)} indexed files" + (f" ({langs})" if langs else ""),
            f"{overview.get('symbol_count', 0)} symbols",
            f"{overview.get('route_count', 0)} routes",
            f"{overview.get('model_count', 0)} models",
            f"{overview.get('test_file_count', 0)} test files",
        ]
        if stack:
            state_parts.append("stack: " + ", ".join(stack[:7]))
        if architecture is not None and getattr(architecture, "architecture_style", ""):
            state_parts.append("style: " + architecture.architecture_style)
        current_state = "; ".join(state_parts) + "."

        # ---- affected files from real impact analysis
        affected: list[str] = []
        if impact is not None:
            for group in (impact.changed_files, impact.seed_files, impact.direct_dependents, impact.transitive_dependents):
                for item in group:
                    if item not in affected:
                        affected.append(item)
        affected = affected[:max_affected]

        # ---- proactively discovered scope (Categories A/B/C) and recorded ideas (D)
        discovered_scope: list[str] = []
        out_of_scope_ideas: list[str] = []
        open_questions: list[str] = []
        if product is not None:
            for req in product.requirements:
                if req.discovered and req.category in {RequirementCategory.ESSENTIAL, RequirementCategory.EXPECTED}:
                    decision = classify_work(req.title, req.rationale, aligned=True, essential=req.category == RequirementCategory.ESSENTIAL)
                    status = "present in code signals" if req.coverage == "covered" else "no implementation signal found"
                    discovered_scope.append(f"[{decision.category.value}] {req.title} — {status}. Risk if missing: {req.risk_if_missing}")
                elif req.category == RequirementCategory.ESSENTIAL and not req.discovered:
                    discovered_scope.append(f"[{WorkCategory.A_ESSENTIAL_COMPLETION.value}] Explicitly requested: {req.title}")
                elif req.category == RequirementCategory.OPTIONAL:
                    discovered_scope.append(f"[{WorkCategory.C_INDEPENDENT_CAPABILITY.value}] Optional aligned capability: {req.title} — implement if clearly valuable and feasible; otherwise record as an accepted product choice.")
                elif req.category == RequirementCategory.ASSUMPTION:
                    out_of_scope_ideas.append(f"Needs product confirmation (Category D): {req.title} — {req.rationale}")
            open_questions.extend(product.open_questions)
            if not product.domain_confident:
                open_questions.append("The business domain was not confidently detected. Confirm the product type and primary users before broad implementation.")
        else:
            open_questions.append("Product requirements were not analysed for this run.")

        # ---- business rules to protect
        business_rules: list[str] = []
        if product is not None:
            for lifecycle in product.lifecycles:
                rule = lifecycle.get("failure_handling")
                if rule and rule not in business_rules:
                    business_rules.append(f"{lifecycle.get('name')}: {rule}")
            for security_rule in product.security_requirements[:4]:
                if security_rule not in business_rules:
                    business_rules.append(security_rule)
        business_rules = business_rules[:8]

        # ---- risks and unknowns
        risks: list[str] = []
        if impact is not None:
            risks.extend(f"Blast radius: {reason}" for reason in impact.risk_reasons[:4])
            for unknown in impact.unknowns[:3]:
                risks.append(f"Impact unknown: {unknown}")
        if product is not None and not product.domain_confident:
            risks.append("Business domain is uncertain; missing-requirement detection may be incomplete.")
        if overview.get("test_file_count", 0) == 0:
            risks.append("No automated test files were found; behaviour currently lacks regression protection.")
        if overview.get("parse_errors"):
            risks.append(f"{len(overview['parse_errors'])} file(s) could not be parsed and are missing from the dependency graph.")
        if mode == ExecutionMode.REPORT:
            risks.append("Report Mode is read-only: findings are not fixes and no behaviour was changed.")
        if mode == ExecutionMode.DEBUG:
            risks.append("Fixing the symptom without confirming the root cause risks regression elsewhere.")

        if overview.get("test_file_count", 0) == 0:
            open_questions.append("Which command runs the test suite? Configure `test_command` in `.neuroforge/config.json` so verification is executable.")
        if coverage is not None and getattr(coverage, "missing_essential", None):
            names = ", ".join(gap["title"] for gap in coverage.missing_essential[:3])
            open_questions.append(f"Confirm scope for missing essentials: {names} (implement now by default; ask only if a product decision changes the plan).")

        # ---- steps and acceptance criteria per mode
        steps: list[PlanStep] = []
        test_requirements: list[str] = []
        acceptance: list[str] = []
        rollback = ""
        if mode == ExecutionMode.REPORT:
            steps = [
                PlanStep(1, "Inspect the actual project", "Read the dependency graph, routes, models, tests and memory. No source changes are permitted.", files=affected[:5], done_when="analysis is grounded in indexed code"),
                PlanStep(2, "Analyse product and risks", "Review discovered requirements, coverage gaps, knowledge and security/deployment posture.", done_when="findings are prioritised with evidence"),
                PlanStep(3, "Deliver the report", "Produce an evidence-based report with explicit unknowns. Do not implement suggested fixes in Report Mode.", done_when="report is delivered without modifying project files or external databases"),
            ]
            test_requirements = ["None executed in Report Mode (read-only)."]
            acceptance = [
                "Findings cite files, symbols or evidence rather than guesses",
                "Unknowns are labelled; no fabricated facts or unexecuted test claims",
                "No source file or external database is modified (only .neuroforge state/traces may be written)",
            ]
            rollback = "Not applicable: Report Mode does not change source or external data."
        elif mode == ExecutionMode.DEBUG:
            steps = [
                PlanStep(1, "Reproduce the symptom", "Capture the failing request/test/log and a deterministic reproduction; record it as evidence.", files=affected[:6], tests=["failing regression test or scripted reproduction"], done_when="the defect fails consistently before any fix"),
                PlanStep(2, "Confirm the root cause", "State falsifiable hypotheses, run discriminating tests, and record evidence for/against each. Reject guesses.", files=affected[:8], done_when="one cause is supported by direct evidence and alternatives are ruled out"),
                PlanStep(3, "Fix the root cause", "Apply the smallest correct change that addresses the cause and protects data integrity; update the blueprint if new evidence appears.", files=affected[:8], done_when="the reproduction now passes and the fix is not a symptom mask"),
                PlanStep(4, "Verify targeted and regression behaviour", "Execute the reproduction, affected tests and real DB/browser checks where relevant.", files=affected[:8], tests=["targeted reproduction test", "affected existing tests", "regression tests"], done_when="fresh evidence shows passed checks"),
                PlanStep(5, "Review and hand over", "Run independent review, quality gate, and record failure lessons/decisions in memory.", done_when="gate is PASS or remaining limits are explicit"),
            ]
            test_requirements = [
                "A failing reproduction test exists before the fix and passes after it",
                "Run all tests of directly and transitively affected modules",
                "Verify persisted database state for data changes (not only HTTP 200)",
                "Run a real browser flow for UI-visible fixes",
            ]
            acceptance = [
                "Root cause is confirmed with evidence and symptom is gone",
                "The reproducing test passes and affected regression tests remain green",
                "No unrelated refactor expands the diff",
                "Remaining risks and untested areas are reported honestly",
            ]
            rollback = "Revert the single fix commit and rerun the reproduction; if a migration was added, apply its reverse on a tested backup, then restore from backup if data changed unexpectedly."
        else:
            steps = [
                PlanStep(1, "Understand and confirm scope", "Inspect affected modules, dependency edges, routes and tests. Treat the request as the starting point, not the whole spec.", files=affected[:6], done_when="affected files and unknowns are mapped"),
                PlanStep(2, "Complete product discovery", "Separate essential/expected requirements from optional ideas and assumptions. Add discovered essentials to scope.", done_when="Product Requirements Blueprint is explicit"),
                PlanStep(3, "Design the best-first change", "Choose the best justified approach for this architecture; record significant technology/architecture decisions as ADRs. Keep API/migration compatibility.", files=affected[:8], done_when="design covers data model, API/UI contracts, error states, security and rollback"),
                PlanStep(4, "Implement completely", "Implement the requested work plus discovered essential requirements in one coherent change. No intentional quality deferral.", files=affected[:10], done_when="happy path, validation, authorization, errors and edge cases are implemented"),
                PlanStep(5, "Add tests with the change", "Write/update unit, database, API and browser tests for the new behaviour and its failure modes.", files=affected[:10], tests=test_requirements[:3], done_when="tests fail without the feature where practical and pass with it"),
                PlanStep(6, "Verify in the real world", "Run test commands, verify persisted DB state through real operations, and verify UI flows in a real browser at mobile and desktop sizes.", tests=["configured test command", "real DB check", "real browser flow"], done_when="fresh evidence exists for each executed check"),
                PlanStep(7, "Independent review and quality gate", "Review the actual diff against the blueprint, scan for secrets/security issues and deferral language, then evaluate the Quality Gate.", done_when="gate is PASS, or incomplete checks are reported and not called done"),
                PlanStep(8, "Hand over", "Record decisions, failures and next steps in project memory.", done_when="session handover and evidence are saved"),
            ]
            test_requirements = [
                f"Automated tests covering: {', '.join(affected[:5]) or 'the changed behaviour'}",
                "Real database verification for any created/updated records, with run-scoped cleanup even on failure",
                "Real HTTP/API checks including invalid, missing, boundary and duplicate inputs",
                "Real browser flow at mobile (390/320px) and desktop viewports for UI changes",
                "Security regression: authorization, object ownership and secret/static scan",
            ]
            if product is not None:
                test_requirements.extend(f"Product scenario: {scenario}" for scenario in product.testing_scenarios[:3])
            acceptance = [
                "All original requested behaviour works end to end",
                "Discovered essential requirements are implemented, or explicitly approved for deferral with a recorded reason",
                "Fresh test/verification evidence passes; failures have been addressed at the root cause",
                "Database state is verified, and UI/backend integration checked in a browser where UI is affected",
                "Independent review returns approved and Quality Gate returns PASS",
                "Docs/memory updated; remaining risks and untested areas stated",
            ]
            rollback = "Deploy changes in a reversible git change set. Back up the database before migrations; use expand-and-contract so old and new code overlap; roll back the app to the previous release and apply a reverse migration only if verified on a backup copy."

        if product is not None:
            for requirement in product.requirements:
                if (
                    requirement.category == RequirementCategory.ESSENTIAL
                    and requirement.coverage == "missing"
                    and requirement.id not in {r["id"] for r in getattr(coverage, "missing_essential", []) or []}
                ):
                    open_questions.append(f"Confirm scope for discovered essential requirement: {requirement.title}")

        blueprint = Blueprint(
            request=request,
            goal=(request.strip().splitlines()[0][:160] if request.strip() else "Engineering task"),
            mode=mode,
            current_state=current_state,
            steps=steps,
            affected_files=affected,
            must_not_touch=list(dict.fromkeys(list(protected_paths) + [".env", ".env.*", "**/*.pem", "**/*.key", "**/migrations/0*.py"])),
            dependencies=(
                [f"Internal import dependency: {dep}" for dep in (impact.dependencies if impact is not None else [])[:8]]
                + ([f"Stack compatibility: {', '.join(stack[:6])}"] if stack else [])
            ),
            business_rules=business_rules,
            risks=list(dict.fromkeys(risks)),
            alternatives=[
                "Minimal literal change touching only the obvious file (rejected when dependents, contracts or essential requirements are affected)",
                "Best-first complete change with tests, rollback and explicit unknowns (selected for this blueprint)",
            ]
            if mode != ExecutionMode.REPORT
            else ["Read-only analysis (selected): Report Mode must not modify source or external state", "Implementing fixes now (not allowed without a new user request changing the mode)"],
            test_requirements=test_requirements,
            acceptance_criteria=acceptance,
            rollback=rollback,
            discovered_scope=discovered_scope,
            out_of_scope_ideas=out_of_scope_ideas,
            unknown_questions=list(dict.fromkeys(open_questions)),
            decision_authority="AI",
            advisory_only=True,
            strategy_is_suggestion=True,
            alternative_strategies=strategy_options(mode.value),
        )
        return blueprint
