# Handover and progress (v0.2.0)

This file lets another agent or maintainer continue without rediscovering the whole repository. Last updated 2026-12-20.

## Current state

- Version `0.2.0`; package builds sdist + wheel (`artifacts/tmp/dist` local proof; CI package job).
- Branch `main`, remote `https://github.com/parham6464/neuroforge.git`.
- Test commands (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m ruff check src tests examples scripts
.\.venv\Scripts\python.exe -m pytest -o addopts="" -q tests
.\.venv\Scripts\python.exe -m pytest -o addopts="" -q examples\demo_store\tests
cd integrations\opencode\neuroforge-plugin; node --test test\tools.test.mjs test\plugin.test.mjs
.\.venv\Scripts\python.exe scripts\live_opencode_plugin_check.py
```

## Implemented in this mission (grouped by commit milestone)

1. **LLM layer & orchestration** (`src/neuroforge/llm/`):
   - OpenAI-compatible, local/Ollama, Anthropic and Gemini adapters with adapter-specific tool/structured-output mapping.
   - Bounded retries with exponential backoff, `Retry-After` handling, normalized auth/rate-limit/timeout/server/request/response errors and secret scrubbing.
   - Token usage, user-configured dated cost book (unknown not zero), streaming SSE, JSON parsing.
   - Orchestrator: deterministic plan pre-analysis → budgeted context → tool loop → structured final JSON → trace and searchable `memory/llm_runs/`.
   - Controlled tool registry with JSON-Schema validation + permission checks (10 default tools; Report Mode read-only; model cannot pass arbitrary test commands).
   - CLI `llm status|ask|models`; config `ProviderConfig` extended; env overrides.
2. **Tree-sitter analyzers**: JS/TS/TSX + Dart structural parsing (symbols, components, classes/methods/fields, interfaces/types/enums, imports/exports, Next App Router, NestJS, Express, Flutter routes, API calls), regex fallback kept; cross-language `api_contract` edges in the SQLite index; TS ESM `.js` → `.ts` resolution; new `treesitter` optional extra.
3. **Deployment intelligence**: `deployment/cost.py` (dated catalog, four tiers, missing price = unknown, no FX), `strategy.py` (six topologies, transparent scoring), `runbook.py` (unexecuted grounded runbook), extended capacity models (background queue workers/backlog, WebSockets, RAM, bandwidth, DB query p95, saturation view), CLI `cost`, `deploy-strategy`, `runbook`, extended `capacity`.
4. **Testing/security infra**: PostgreSQL schema-per-run adapter (`postgres.py`, optional psycopg/Testcontainers; production/remote guards, fake-driver tested, Docker unavailable here), OpenAPI 3 contract linter/runner (`contract.py`, local $refs, valid/invalid generation, protected ops blocked without auth), ZAP/Schemathesis adapters (blocked without binaries; fake/mocked execution tested), OSV dependency scanner with manifest inventory (`dependencies.py`), CLI `deps`, `contract`.
5. **Research**: conditional HTTP cache, freshness window, retries/backoff, per-host min interval, disabled/invalid/DOCTYPE feed handling, trust annotation, stack-focused source selection, deterministic actionable insight extraction, security/deprecation watch + actionable-insights + technology-radar views, `sources.yaml`/README archive docs, expanded authoritative source registry, auto-research in `plan` when `auto_research=true` and network allowed (failure-safe), CLI `research run --max-age|--force|--for-stack`, `research watch`.
6. **LLM evaluation harness**: 16 independently accepted tasks across all required categories (`benchmark/llm_tasks.py`), isolated runner/config/metrics/cost/secret scrubbing/report (`llm_harness.py`), CLI `eval tasks|run`, example config; every task proven to fail untouched and pass an oracle in tests; strong-vs-lazy scripted self-test (synthetic only).
7. **OpenCode + MCP**: dependency-free V2 plugin entry (`{id, setup}`), direct tools (`codemode:false`), fit-to-host-limit valid JSON payloads, hardened installer with backups/validation/uninstall, live validation on OpenCode 2.6.5 (8 scenarios/30 checks) with isolated config and mock model, MCP stdio server (`mcp.py`, `neuroforge-mcp`), version bump to 0.2.0.
8. **CI/CD**: Python 3.11/3.12/3.13 matrix, ruff, compileall, core+demo+Node tests, packaging clean-wheel smoke job, scheduled pip-audit workflow, tag release workflow.

## Verified evidence (see final mission report for exact fresh numbers)

- **Final local verification (2026-12-20):** ruff clean on `src tests examples scripts`; `200 passed` core pytest (226.62 s); `23 passed` demo store (4.31 s); `12/12` Node plugin tests; live OpenCode v2.6.5 check 8/8 scenarios, 30/30 checks (`docs/evidence/opencode_live_validation.{json,md}`); wheel built (`neuroforge-0.2.0`) and installed in a clean venv with version/analyze/eval/MCP smoke pass.
- No live calls to paid LLM providers were made. PostgreSQL/Testcontainers/ZAP/Schemathesis live integrations were not exercised because Docker daemon, psycopg driver/Postgres server and those binaries are absent; their refusal/blocked and mocked paths are tested. No real LLM A/B result is claimed.

## Where to continue

- Configure real provider/agent wrappers for `neuroforge eval run` (see `docs/EVALUATION_HARNESS.md`); never commit keys.
- Install optional PostgreSQL/Testcontainers/ZAP/Schemathesis extras in an isolated environment and run live adapter checks; adapter commands are isolated in their modules.
- OpenCode plugin: verify on macOS/Linux and a live paid model when desired; V1 wrapper not provided; GUI-only TUI plugin functions not implemented.
- Remaining nice-to-haves: reference-project pattern extraction lab, mypy/pyright type gate, external-client MCP UI test, container security scan.
