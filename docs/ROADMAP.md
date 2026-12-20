# Roadmap

Status legend: **Done** = implemented and covered by tests/evidence in v0.1.0; **Partial** = working with documented limits; **Planned** = not implemented yet.

## v0.1.0 — Foundation & working engineering layer (Done)

| Phase | Scope | Status |
|---|---|---|
| 0 | Repo, config, models, tracing, permissions, modes, policy | Done |
| 1 | Codebase intelligence: incremental index, Python AST, JS/TS/Dart/generic analyzers, graph, architecture, impact, root-cause helper | Done (JS/TS/Dart heuristic) |
| 2 | Product intelligence: 10 packs, implicit requirements, lifecycles, journeys, coverage review | Done |
| 3 | Project memory: ADRs, supersession, failures, sessions, handover, staleness, contradictions | Done |
| 4 | Knowledge: BM25 corpus, source registry, technology selector/TDR/radar, research radar + archive + techniques | Done (live feed run 10/10) |
| 5 | Real-world testing: test data manager, command runner, API variation probes, Playwright audits/flows, security scanners, load tester, quality gate | Done (SQLite + Chromium/WebKit/Firefox) |
| 6 | Agents: 10 role contracts, independent reviewer, self-correction | Done (deterministic) |
| 7 | Blueprint planner, context budget, orchestrator, CLI, Markdown reporting/handover | Done |
| 8 | Deployment/capacity/readiness/roadmap, deterministic benchmarks, live verification script | Done |
| 9 | OpenCode V2 plugin (8 tools), skill, installer, Node tests | Done (wrapper not yet loaded in live host) |

## v0.2.0 — Deeper verification & closer agent loop (Planned / Partial)

- **PostgreSQL & MySQL test-database adapters / Testcontainers**; Django `manage.py test` database handling with real migrations and rollback; optional pytest plugin marker for tagged test rows.
- **Schema-driven API fuzzing** (OpenAPI/Schemathesis-style, but not necessarily that exact library) and **Hypothesis** property tests for pure logic. Current variation generator is deterministic and hand-specified.
- **Tree-sitter analyzers** for JS/TS and Dart (replace regex heuristics) plus richer framework detection (NestJS, Nuxt, SvelteKit, Astro, Flutter state management).
- **MCP server** exposing the same JSON tools to any MCP-capable agent; **OpenCode V1** wrapper if still needed; verify plugin `src/index.js` against a live OpenCode V2 host and publish to npm.
- **Optional LLM-assisted review narrative and architecture explanation** using the existing provider adapter, with explicit provenance and no hidden chain-of-thought. Deterministic gate stays authoritative.
- **Cost estimator** with dated, sourced provider price tables supplied by users; runbook generation from actual deployment topology.
- **Better memory search** (weighted by category; session summarisation; memory compaction) while keeping Markdown/JSON files human-readable.
- **Research improvements**: per-feed scheduling via OpenCode routines/external cron, HTTP caching/ETag, retry/backoff, better HTML article summaries, automatic technique extraction with human review.

## v0.3.0 — Evaluation & ecosystem (Planned)

- Execute the **LLM A/B benchmark protocol** in `docs/BENCHMARKS.md` on real repositories with recorded transcripts and costs; publish honest results including negative ones.
- Additional domain packs (accounting/tax, education administration, real estate, insurance, HR/recruiting); localisation beyond Persian/English.
- Analyzer plugins for more stacks (PHP/Laravel, Ruby/Rails, Go, Rust, .NET, SwiftUI).
- Visual regression & automated accessibility checks in browser audits (axe-core style) with viewport diffing.
- First-class Git integration: diff-aware planning, commit/PR evidence summaries (opt-in, push still approval-gated).
- Packaging: PyPI release, signed releases, dependency audit CI, issue/PR templates.

## v1.0.0 — Maturity bar (Planned)

- Stable public API/CLI contract with deprecation policy.
- Documented accuracy on a public benchmark suite built by contributors, including failure cases.
- Security review of permission enforcement and plugin boundaries.
- At least two independent agent integrations verified end-to-end (OpenCode + one MCP/other host).

## Known non-goals

Becoming an autonomous deployment/payment agent, claiming parity with a particular proprietary model, replacing human product/legal decisions, or building every parser from scratch.
