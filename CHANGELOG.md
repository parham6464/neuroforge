# Changelog

All notable changes to NeuroForge are documented here. Format follows Keep a Changelog; versioning follows SemVer for the public API.

## [0.1.0] — 2026-12-20

First working reference implementation.

### Added

- **Core**: `NeuroForge` orchestrator with `plan` / `verify` / analysis helpers; Report, Debug and Full Engineering modes only; Persian/English intent detection with explicit overrides; JSONL traces; risk-based permission policy; Best-First policy with deferral scanner; priority-budgeted context manager; living Blueprint planner; Markdown reporting and session handover.
- **Codebase intelligence**: incremental SHA-256 SQLite index with deleted-file handling; Python AST analyzer (symbols, classes, imports, Django models/routes/serializers/views, Flask/FastAPI routes, tests); heuristic JS/TS and Dart analyzers; generic limited extractor; dependency graph (resolved internal imports + Django `include()` edges); architecture/stack detection with evidence; change-impact analysis with routes/models/tests/migration/risk reasons; root-cause hypothesis tracker and traceback correlation.
- **Product intelligence**: 10 curated domain packs (10 domains, 87 requirements, 12 lifecycles, 20 journeys) with bilingual keywords; implicit requirement discovery and essential/expected/optional/assumption classification; completeness coverage signals; lifecycle state/actor validator; product open questions.
- **Project memory**: human-readable ADRs with supersession, failure lessons, sessions, handover, architecture snapshots, state, benchmark archive; search, staleness and contradiction detection.
- **Knowledge engine**: cited corpus (11 files, 38 chunks) with offline BM25 retrieval; 20-source registry with trust classification; technology selector (5 layers, 19 options, 6 profiles), TDR generator and technology radar; RSS/Atom research radar (10 official feeds) with stack-aware scoring, dedupe, global archive, source error reporting, explicit offline mode and manual technique library.
- **Real-world testing**: `TestDataManager` disposable SQLite DBs with production guard, manifests, fresh-connection verification, transactions and guaranteed cleanup; `CommandTestRunner` with pytest counts; input-variation generator + HTTP `ApiProbe`; Playwright `BrowserAuditor` (multi-viewport console/network/overflow/a11y/screenshot checks, Chromium channel fallback, BLOCKED on unavailable engine) and `BrowserSession`; secret/static scanners and header review; HTTP `LoadTester`; `QualityGate` (PASS/FAIL/INCOMPLETE).
- **Deployment intelligence**: transparent capacity arithmetic with measured-vs-calculated confidence and bottlenecks; readiness checks from project files; runtime hints; six-stage scaling roadmap.
- **Agents**: ten role contracts with permissions and acceptance criteria; deterministic independent reviewer (scope, protected files, deferral, security, test evidence, shortcuts, verdicts); self-correction engine with failure taxonomy, duplicate-strategy rejection, budgets and escalation.
- **Benchmarks**: reproducible harness + three built-in deterministic cases comparing naive baseline vs NeuroForge.
- **CLI**: Typer CLI with `--json` on every command and commands for init/status/analyze/impact/product/plan/report/debug/verify/review/security/loadtest/capacity/deploy-review/benchmark/memory/tech/research/sources.
- **OpenCode integration**: V2 plugin exposing eight `neuroforge_*` tools with compact plan output, skill guide and PowerShell installer; Node tests.
- **Examples**: `examples/sample_django` fixture; `examples/demo_store` dependency-free cafe storefront (SQLite, idempotent orders, stock concurrency, audit events, RTL Persian UI, 23 tests).
- **Evidence & docs**: `scripts/live_verification.py`, live verification JSON + screenshots, live research run JSON, architecture/vision/modules/protocol/testing/deployment/security/benchmark/roadmap docs, CI workflow.

### Known limitations

JS/TS/Dart analysis is regex-based; no PostgreSQL/Testcontainers/ZAP/Schemathesis/Hypothesis adapters; no MCP/Claude Code/OpenCode V1 wrapper; no cost estimator; optional LLM provider not wired into default review; OpenCode plugin wrapper not exercised in a live host; no LLM A/B benchmark results claimed.

[0.1.0]: https://github.com/parham6464/neuroforge/releases/tag/v0.1.0
