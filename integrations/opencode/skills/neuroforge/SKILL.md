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
| `neuroforge_verify` | Runs real tests/static scan/browser audit and returns the Quality Gate (`PASS` / `FAIL` / `INCOMPLETE`). |
| `neuroforge_memory_search` | Search recorded ADRs, failure lessons and past sessions. |
| `neuroforge_record_decision` | Record a significant architecture/technology decision (ADR). |
| `neuroforge_tech_recommend` | Weighted, product-aware technology comparison + decision record. |
| `neuroforge_research_latest` | Read global AI/engineering research archive items. |

CLI equivalent: `python -m neuroforge <command> --json` (or the `neuroforge` command installed in the same environment).

## Rules that change your behaviour

1. **Mode is a mission, not a quality level.** There is no "normal quick" mode. A small feature still gets dependency awareness, product thinking and verification. Never edit files in Report Mode.
2. **The user's request is not the complete specification.** Read the discovered requirements. Implement essential ones now; do not defer security, validation, error handling, ownership checks or data integrity with "we can do that later". Optional ideas are recorded; assumptions become explicit questions only when they change the product.
3. **Inspect impact before editing.** Use `neuroforge_impact` on the files you plan to touch. Keep existing API contracts and never edit already-applied migrations.
4. **Verify in the real world, not just unit tests.** For data changes, check persisted rows through a fresh database connection and clean up run-scoped test data. For UI changes, drive the real browser flow at mobile and desktop and collect console/network errors and screenshots. Passing a 200 response alone is not proof.
5. **Report only evidence.** Before saying work is complete, run the tests and `neuroforge_verify`; if the gate is `INCOMPLETE` or `FAIL`, say so plainly and list what is untested. Never claim a test or browser ran if it did not.
6. **Independent review before completion.** Review the actual diff against the blueprint, deleting any deferral language and fixing blocking findings.
7. **Record durable decisions.** Use `neuroforge_record_decision` for architecture choices, and keep failure lessons in memory instead of retrying the same failed approach blindly.
8. **Technology choices are contextual.** Prefer the best justified option for this product; do not switch stacks for popularity. Validate uncertain choices with a small proof of concept.

## Optional CLI tools added in v0.2

These live in the `neuroforge` CLI (not as extra OpenCode tools): `llm status|ask|models` (provider-independent reasoning with permission-checked tools; requires `allow_network` and an env-var key), `cost --prices <dated.yaml>` (never invent prices; missing prices are unknown), `deploy-strategy`, `runbook`, `deps [--online]`, `contract <openapi> [--url --authorized]`, `eval tasks|run`, and `mcp` / `neuroforge-mcp` for MCP stdio clients. Docs: `docs/LLM_AND_TOOL_ORCHESTRATION.md`, `docs/EVALUATION_HARNESS.md`, `docs/OPERATIONS_AND_COST.md`. Keep using `neuroforge_plan`, `neuroforge_impact` and `neuroforge_verify` as the core loop.

## Suggested sequence for an implementation request

1. `neuroforge_plan(request, ...)` → read mode, discovered requirements, blueprint and risks.
2. `neuroforge_impact([...])` on the files you expect to change.
3. Implement the smallest complete, best-first change; add tests alongside.
4. `neuroforge_verify(test_cmd, url?, label)` → fix everything that makes it `FAIL`; treat `INCOMPLETE` as not done.
5. Review the diff (scope, secrets, deferral language, contract/regression risk).
6. Summarise: what changed, which discovered requirements were added, tests actually run, what remains untested or needs a product decision.
