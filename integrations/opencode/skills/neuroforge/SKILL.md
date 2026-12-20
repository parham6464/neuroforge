---
name: neuroforge
description: Use NeuroForge as the engineering intelligence layer for coding work: plan a request before editing, surface implicit product requirements, analyse impact, verify with real tests/browser and only claim completion when the Quality Gate passes.
---

# NeuroForge workflow

NeuroForge is a CLI and OpenCode tool namespace that makes you work like a senior engineering team: understand first, implement best-first, verify with evidence, and never call unverified work "done".

## When to use it

- Any non-trivial feature request, bug report, refactor or product question in a project.
- Before editing multiple files, or whenever money, personal data, permissions, stock, schedules or state transitions are involved.
- When the user asks "why is this broken?", "what does this affect?", "check the project" or "make this production quality".

## Tools (OpenCode `neuroforge` namespace)

| Tool | What it does |
|---|---|
| `neuroforge_plan` | Primary entry. Give it the full user request and constraints. Returns detected mode (`report` / `debug` / `full_engineering`), discovered essential/expected requirements, impact, blueprint, acceptance criteria, relevant cited knowledge and gate state. |
| `neuroforge_analyze` | Architecture map, stack, routes, models, tests and dependency graph. |
| `neuroforge_impact` | Blast radius before changing files or symbols: dependents, routes, models, tests, migration hint. |
| `neuroforge_verify` | Runs real tests/static scan/browser audit and returns the Quality Gate (`PASS` / `FAIL` / `INCOMPLETE`). Pass `auto_discover: true` (CLI `--auto-discover`) for technology-discovered native checks. |
| `neuroforge_inspect` | Read-only autonomous Report Mode mission: weighted polyglot technology inventory, dependencies, static findings, test needs and an evidence-classified engineering report. Never edits source. |
| `neuroforge_repair` | Bounded Debug Mode mission: discover/reproduce defects, apply only semantic, declared-file repairs, validate, roll back on failure, independently review and verify. |
| `neuroforge_improve` | Full Engineering mission (default) for ordinary short requests such as "Fix the problems", "Improve this application" or "Make this project production-ready". |
| `neuroforge_resume` | Resume an interrupted mission after re-inspecting the current repository; detects drift and invalidates stale actions. If pending questions exist, ask the developer via the host `question` tool (never invent answers), then pass `answers: {question_id: answer}`; authorization questions accept only `approve`/`deny`. |
| `neuroforge_mission_status` | Read persisted mission state, live task graph, findings, evidence and recent events. For v0.4 it also returns `interaction.pending_questions`, active agents, research/capability summaries. |
| `neuroforge_maturity` | Official evidence-based L1-L5 support maturity per adapter/capability. L4/L5 require executed isolated probes, never declarations. |
| `neuroforge_memory_search` | Search recorded ADRs, failure lessons and past sessions. |
| `neuroforge_record_decision` | Record a significant architecture/technology decision (ADR). |
| `neuroforge_tech_recommend` | Weighted, product-aware technology comparison + decision record. |
| `neuroforge_research_latest` | Read global AI/engineering research archive items. |

CLI equivalent: `python -m neuroforge <command> --json` (or the `neuroforge` command installed in the same environment).

## Rules that change your behaviour

1. **Mode is a mission, not a quality level.** There is no "normal quick" mode. A small feature still gets dependency awareness, product thinking and verification. Never edit files in Report Mode.
2. **The user's request is not the complete specification.** Read the discovered requirements. Implement essential ones now; do not defer security, validation, error handling, ownership checks or data integrity with "we can do that later". Optional ideas are recorded; assumptions become explicit questions only when they change the product. For high-impact ambiguity, inspect pending questions and ask the developer; never guess a business/market decision or treat a clarification answer as authorization.
3. **Inspect impact before editing.** Use `neuroforge_impact` on the files you plan to touch. Keep existing API contracts and never edit already-applied migrations.
4. **Verify in the real world, not just unit tests.** For data changes, check persisted rows through a fresh database connection and clean up run-scoped test data. For UI changes, drive the real browser flow at mobile and desktop and collect console/network errors and screenshots. Passing a 200 response alone is not proof.
5. **Report only evidence.** Before saying work is complete, run the tests and `neuroforge_verify`; if the gate is `INCOMPLETE` or `FAIL`, say so plainly and list what is untested. Never claim a test or browser ran if it did not.
6. **Independent review before completion.** Review the actual diff against the blueprint, deleting any deferral language and fixing blocking findings.
7. **Record durable decisions.** Use `neuroforge_record_decision` for architecture choices, and keep failure lessons in memory instead of retrying the same failed approach blindly.
8. **Technology choices are contextual.** Prefer the best justified option for this product; do not switch stacks for popularity. Validate uncertain choices with a small proof of concept.

## Autonomous engineering rules added in v0.3

- Ordinary short requests do not need a long prompt. Use `neuroforge_improve` (or `neuroforge inspect` for read-only understanding / `neuroforge repair` for a focused bug) and let the persisted state machine choose the next evidence-driven action.
- Current objective, active phase, live task graph, actual changes, executed checks, unresolved risks and autonomy boundaries belong in the report. Do not invent progress or claim agents ran when no execution exists.
- L1 Recognition, L2 Parsing, L3 Semantic Intelligence, L4 Native Engineering Execution and L5 Autonomous Engineering are separate verified levels. A name in the registry is never proof of support; missing tools are `BLOCKED`, not passed.
- Challenge technically unsound shortcuts (disabling lint/tests, weakening assertions, swallowing errors, hardcoding secrets) with evidence and a safer alternative. High-impact actions (production deploy, Git push, destructive operations, secrets, irreversible migrations, major upgrades) need explicit approval.
- Distinguish observed facts, inferences, recommendations and unverified assumptions. Optional LLM providers receive the same deterministic identity/role contract and may not bypass permissions, validation or the gate.
- New repair categories are plugins behind `RepairProvider`; new languages/toolchains are plugins behind `LanguageAdapter` (entry point group `neuroforge.adapters`, explicitly opt-in). Never auto-load adapters from the inspected project.

## Optional CLI tools added in v0.2

These live in the `neuroforge` CLI (not as extra OpenCode tools): `llm status|ask|models` (provider-independent reasoning with permission-checked tools; requires `allow_network` and an env-var key), `cost --prices <dated.yaml>` (never invent prices; missing prices are unknown), `deploy-strategy`, `runbook`, `deps [--online]`, `contract <openapi> [--url --authorized]`, `eval tasks|run`, and `mcp` / `neuroforge-mcp` for MCP stdio clients. Docs: `docs/LLM_AND_TOOL_ORCHESTRATION.md`, `docs/EVALUATION_HARNESS.md`, `docs/OPERATIONS_AND_COST.md`. Keep using `neuroforge_plan`, `neuroforge_impact` and `neuroforge_verify` as the core loop.

## Suggested sequence for an implementation request

1. For an ordinary short request, start with `neuroforge_improve` / `neuroforge_repair` / `neuroforge_inspect`, or `neuroforge_plan` when a formal changing blueprint is needed. Read mode, discovered requirements, risks and the live task graph.
2. `neuroforge_impact([...])` on the files you expect to change.
3. Implement the smallest complete, best-first change; add tests alongside. Only registered safe repair providers edit source; never let a repair touch protected files.
4. Run `neuroforge_verify(test_cmd, url?, label, auto_discover?)` or the mission's dynamic gate. Fix everything that makes it `FAIL`; treat `BLOCKED`, `INCOMPLETE` and `NOT_RUN` as not done.
5. Review the actual diff independently (scope, secrets, shortcuts, assertion integrity, post-repair drift) and read `mission_status` / the engineering report.
6. Summarise what changed, which discovered requirements were added, tests actually run, and what remains untested, blocked or needs approval. Never convert missing evidence into PASS.
