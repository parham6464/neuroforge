---
name: neuroforge
description: Use NeuroForge as the engineering intelligence layer for coding work: plan a request before editing, surface implicit product requirements, analyse impact, verify with real tests/browser and only claim completion when the Quality Gate passes.
---

# NeuroForge workflow

NeuroForge is an optional CLI and OpenCode tool namespace that helps you work like a senior engineering team. **AI-First, NeuroForge-Assisted:** you are the engineering lead; NeuroForge is assistance and oversight, not your controller.

## AI-First contract (v0.4.1)

- **You own the engineering decisions:** understand the user's intent, choose strategy and tools, inspect code and browser yourself, debug, implement and make the final judgment.
- **NeuroForge is optional and non-exclusive:** use its tools when they add value, ignore irrelevant suggestions, or continue with native host tools (file reading, shell, tests, browser) without calling NeuroForge. If a NeuroForge tool is missing or fails, keep working safely and try another method.
- **Tool output is evidence, not truth:** a zero dependency count, zero analyzed tests, a static warning or a `pass` status may be incomplete. Challenge contradictions, inspect referenced files and verify independently. `RESULT_CONSISTENCY_AND_COVERAGE_REVIEW` reminders are blind-spot hints, not mandatory tasks.
- **DEO plans and task graphs are advisory:** you may reorder, replace, skip or add tasks and revise the plan without restarting. `COGNITIVE_SOVEREIGNTY` means NeuroForge tracks work; it does not control your reasoning.
- **Native capability honesty:** do not claim browser/shell/image/filesystem access unless the host provides it. NeuroForge never replaces your native perception.
- **Human authority remains:** clarification never grants authorization; push, deploy, secrets, destructive/high-impact operations still need explicit approval.
- **Reports are two-level:** start with a plain-language executive summary (condition, top problems, business/user impact, what works, fix first, requires approval, unverified) and keep technical evidence, file/line, confirmed vs suspected and concrete next steps in the engineering section. Separate confirmed bugs, risks, hypotheses, optional opportunities and user decisions.

## When to use it

Use it **when helpful**, not as a compulsory gate:

- Any non-trivial feature request, bug report, refactor or product question where context, blind-spot reminders, structured verification or memory would help.
- Before editing multiple files, or whenever money, personal data, permissions, stock, schedules or state transitions are involved, if you want extra evidence and safety reminders.
- When the user asks "why is this broken?", "what does this affect?", "check the project" or "make this production quality".
- You may also work entirely with native host tools when NeuroForge adds no value; that is a valid AI-First workflow.

## Tools (OpenCode `neuroforge` namespace)

| Tool | What it does |
|---|---|
| `neuroforge_plan` | Optional planning assistance. Give it the user request and constraints if you want context; it returns a **suggested** mode (`report` / `debug` / `full_engineering`), discovered requirements, impact, an advisory blueprint, alternative strategies and cited knowledge. You choose the actual strategy and may use native tools instead. |
| `neuroforge_analyze` | Architecture map, stack, routes, models, tests and dependency graph. |
| `neuroforge_impact` | Blast radius before changing files or symbols: dependents, routes, models, tests, migration hint. |
| `neuroforge_verify` | Runs real tests/static scan/browser audit and returns the Quality Gate (`PASS` / `FAIL` / `INCOMPLETE`). Pass `auto_discover: true` (CLI `--auto-discover`) for technology-discovered native checks. |
| `neuroforge_inspect` | Read-only Report Mode mission (optional assistance): weighted polyglot inventory, recursive dependency scan, consistency reminders, static findings, two-level executive/engineering report. Never edits source and never installs generated adapters. |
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

These live in the `neuroforge` CLI (not as extra OpenCode tools): `assist` (AI-First contract, optional catalogue and honest host capabilities), `llm status|ask|models` (provider-independent reasoning with permission-checked tools; requires `allow_network` and an env-var key), `cost --prices <dated.yaml>` (never invent prices; missing prices are unknown), `deploy-strategy`, `runbook`, `deps [--online]`, `contract <openapi> [--url --authorized]`, `eval tasks|run`, `benchmark-ai-first`, `test-quality`, `performance-audit`, `deploy-review`, and `mcp` / `neuroforge-mcp` for MCP stdio clients. Docs: `docs/AI_FIRST_ARCHITECTURE.md`, `docs/LLM_AND_TOOL_ORCHESTRATION.md`, `docs/EVALUATION_HARNESS.md`, `docs/OPERATIONS_AND_COST.md`. Choose whichever tools help the task; native host tools always remain available.

## Suggested sequence for an implementation request (illustrative, not mandatory)

1. Read the request and inspect the real project with your native tools. Optionally use `python -m neuroforge assist` or `neuroforge_plan` for context, protocol reminders and alternative strategies; the plan is a suggestion.
2. If you plan changes, `neuroforge_impact([...])` can map blast radius; verify its results independently if anything looks incomplete.
3. Implement the smallest complete, best-first change and add tests alongside. Only registered safe repair providers may auto-edit through NeuroForge; you remain responsible for the actual diff and protected files.
4. Run real tests/browser checks (native or via `neuroforge_verify` / mission gate). Fix failures at the root cause; treat `BLOCKED`, `INCOMPLETE` and `NOT_RUN` as not done.
5. Review the actual diff independently and inspect the two-level report. Challenge any finding that contradicts your evidence and record your judgment when reconciliation matters.
6. Summarise what changed, tests actually run, and what remains untested, blocked or needs approval. You stay the engineering lead; never let a tool result replace your own judgment or convert missing evidence into PASS.
