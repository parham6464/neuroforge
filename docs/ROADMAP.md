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

## v0.2.0 — Engineering intelligence expansion (Done)

| Area | Scope | Status |
|---|---|---|
| LLM layer | OpenAI-compatible/local, Anthropic, Gemini adapters; streaming, tool calling, structured JSON, retries/rate limits, normalized errors, secret scrubbing, dated cost pricing, model discovery | Done; loopback protocol tests pass; real paid provider calls not executed |
| Tool orchestrator | `llm ask` deterministic pre-analysis + budgeted context + permission/schema-checked tools + structured summary + trace/memory record; `llm status/models` | Done; Report Mode read-only; mock server + CLI tests |
| Tree-sitter | JS/TS/TSX + Dart structural analyzers, fallback regex, Next App Router, NestJS/Express/Flutter routes, API calls, cross-language `api_contract` edges, TS ESM resolution | Done; live dependency extras not required (regex fallback) |
| Cost & operations | Dated price catalog, 4 cost tiers, missing=unknown/no FX; strategy advisor (6 topologies); grounded unexecuted runbook; extended capacity (queues/WebSockets/RAM/bandwidth/DB p95/saturation) | Done; user-supplied prices only; no live provider price fetch |
| Testing/security | PostgreSQL schema-per-run adapter + Testcontainers wrapper; OpenAPI 3 contract linter/runner; ZAP + Schemathesis adapters; OSV dependency scanner; CLI `deps`, `contract` | Partial: fake-driver/mocked/blocked tests pass; real PostgreSQL/Testcontainers/ZAP/Schemathesis not executed (Docker/binaries absent) |
| Research | HTTP cache/revalidation, freshness window, retries/backoff, host interval, DOCTYPE safety, stack source selection, actionable insights, security/deprecation/radar views, auto_research | Done; optional auto research opt-in |
| LLM evaluation | 16 independent tasks, command/scripted runners, metrics, JSON/MD reports, `eval run`; oracle + baseline verification | Harness Done; real-model A/B/C runs require user credentials/commands and are not claimed |
| OpenCode | Dependency-free V2 direct tools, compact/safe JSON outputs, installer backups/validation/uninstall, live v2.6.5 validation | Done (mock model, Windows); V1 wrapper/paid-model live run not done |
| MCP | Dependency-free stdio JSON-RPC server exposing 8 same tools | Done; tested via handler + subprocess pipe; not yet in third-party MCP UI |
| CI/CD | Python 3.11–3.13, lint, compile, tests, wheel clean-install smoke, npm pack, pip-audit schedule, release artifacts | Done in workflow files; GitHub-hosted runner execution pending push |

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
