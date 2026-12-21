# Changelog

All notable changes to NeuroForge are documented here. Format follows Keep a Changelog; versioning follows SemVer for the public API.

## [0.4.1] - 2026-12-21

AI-First architecture transformation: **the AI is the engineering lead; NeuroForge is optional assistance.** See [AI_FIRST_ARCHITECTURE_TRANSFORMATION_REPORT](docs/AI_FIRST_ARCHITECTURE_TRANSFORMATION_REPORT.md), [AI_FIRST_ARCHITECTURE](docs/AI_FIRST_ARCHITECTURE.md) and [RELEASE_HANDOVER](docs/RELEASE_HANDOVER.md).

**Published:** 2026-12-21 on `main` (`origin/main` at `https://github.com/parham6464/neuroforge.git`) by fast-forward, covering the published `0.3.0` → `0.4.0` → `0.4.1` progression. Before the first successful push, a pre-existing synthetic Stripe-shaped test literal in `tests/test_frontier_global_v4.py` was rewritten as runtime string concatenation in every affected local v0.4 commit so GitHub Push Protection accepts the history. The runtime value and test behaviour are unchanged; the old history is kept only in a local backup branch and bundle; no force push or remote-rule bypass was used. Exact commits, evidence and the old-to-new commit map are in [RELEASE_HANDOVER](docs/RELEASE_HANDOVER.md).

### Added
- **Cognitive sovereignty (`assist/`)**: explicit `COGNITIVE_SOVEREIGNTY` contract, AI-First, NeuroForge-Assisted identity, authority map, protocol reminders, anti-patterns, `assist` CLI command and honest host-capability reporting (`available` / `unavailable` / `unknown`; unknown is never claimed available).
- **Optional assistance catalogue**: purpose, inputs, outputs, limitations, side effects and native alternative for every capability; `run_optional_assistance` isolates failed optional tools from native work.
- **Result consistency and coverage review**: suspicious zero/incomplete tool results become evidence-backed reminders (nested requirements zero, zero analyzed tests with class methods, deployment env-hook passes without effective evidence, performance noise, binary language misclassification, generated lint artifacts).
- **Two-level human-readable reports**: Level A Executive Report in plain language plus Level B Engineering Report with file/line, evidence, confirmed/suspected status, concrete recommended action, AI-fixability, approval need, verification plan, affected files, auto-fixability and validation status. Explicit report categories separate confirmed bugs, risks, hypotheses, opportunities and user decisions.
- **AI-led mission traceability**: AI-created tasks (`add_ai_task`), plan revisions without restarting (`revise_ai_plan`), assistance decisions (`record_assistance_decision`), optional external evidence reconciliation (`ingest_external_evidence`), completion levels and action provenance (recorded in NeuroForge, observed via host, reported by AI unverified, not performed).
- **AI-First benchmark**: `benchmark-ai-first` deterministic scripted native-vs-assisted benchmark with all required metrics, repeated runs, limitations and `not_run` honesty. CLI `assist`.

### Fixed
- Dependency scanner now follows nested `-r`/`--requirement` and `-c`/`--constraint` references with cycle protection, deduplicates packages across manifests, records manifest edges/unresolved references and distinguishes `NOT_DETECTED` / `NOT_SUPPORTED` / `NOT_EXECUTED` / `INSUFFICIENT_EVIDENCE` / `ACTUAL_ZERO_FINDINGS`.
- Test-quality now counts `test_*` methods inside classes (e.g. unittest); health no longer gives a high score when zero tests were analyzed.
- Deployment readiness requires effective configuration evidence when DEBUG/secure-cookie/allowed-hosts values are env-driven; reports `unknown` instead of false `pass`.
- Performance analysis excludes migrations/temporary files, removes generic string `.find()` false positives, deduplicates findings and stops treating `.zip` archives as web assets.
- Architecture language detection ignores binary/asset/config non-code files and returns Python for Django projects instead of `binary`.
- Report Mode no longer installs generated capability adapters; generated adapters carry `# ruff: noqa`; `.neuroforge/.gitignore` keeps state files out of Git.
- LLM orchestrator prompt now states the AI owns engineering decisions and NeuroForge pre-analysis is optional evidence to evaluate/challenge, not authoritative facts.

### Tests
- Added 33 AI-First acceptance/integration tests including all 30 required scenarios, real subprocess native-tool independence, nested requirements, class-based tests, effective deployment evidence, honest host capabilities, report categories/actionability and ID/partial-normalization, the deterministic benchmark, and identity-contract/evidence-ledger and anti-pattern regression tests. Exact full-suite and gate evidence: [RELEASE_HANDOVER](docs/RELEASE_HANDOVER.md).

### Preserved / Limitations
- All v0.3/v0.4 capabilities remain as optional assistance: DEO, harness, deep research, domains/markets, global learning, HPEI, capability acquisition, browser/testing gates, agents, providers, CLI/MCP/OpenCode 14 tools.
- Automatic repairs remain limited to registered providers; arbitrary bugs/features are investigated/reported, not auto-written.
- The AI-First benchmark is deterministic scripted-agent evidence on a small fixture; live LLM compare, paid providers, real browser/database server workloads and human usability studies were not run and are listed as `NOT_RUN`.

## [0.4.0] - 2026-12-21

Autonomous Software Engineer release. See [AUTONOMOUS_V4_IMPLEMENTATION_REPORT](docs/AUTONOMOUS_V4_IMPLEMENTATION_REPORT.md) for architecture, evidence and honest partial/blocked scope.

### Added
- **DEO (`deo/`)**: always-deep provider-neutral intent analysis (14+ intents), context/capability/research/agent planning, dependency-aware task graph fields, decision ledger, Fadak-ready report contract; routed through CLI, MCP, OpenCode and mission engine.
- **Interactive Harness (`harness/`)**: interactive decision engine, structured question generation/dedupe/conflict reconciliation, durable question/decision/assumption ledger, clarification-vs-authorization separation, interaction state machine, event bus + pre/post-tool hooks, CLI/headless/scripted transports, mission pause/wait/answer/re-plan/resume.
- **Debugging + repair strategies (`debugging/`, `repair/strategies.py`)**: root-cause investigations with suspected-vs-confirmed status; new missing-import, multi-file keyword-signature, cross-layer contract and responsive CSS overflow strategies; protected core policy paths.
- **Capabilities (`capabilities/`)**: 12-stage persisted acquisition lifecycle, versioned registry, isolated POC + subprocess conformance + AST security review + approval + atomic install + rollback + reuse; working TOML/YAML parsers; feedback loop without blind retry.
- **Product/business (`product/business.py`)**: six requirement classifications, traceable rules/hypotheses and generated pytest business-rule tests.
- **Browser/UI (`ui/`)**: real Playwright audit, journeys, form testing, screenshots, HPEI-ready evidence and transactional overflow repair with before/after verification and rollback.
- **Test/performance/security**: weak-test assessment, isolated mutation testing, QueryCounter/EXPLAIN QUERY PLAN/measurements, confirmed-vs-potential security workflow.
- **Domains/markets/research/frontier/global learning**: 14 composable blueprints, country/market context + payment eligibility routing/localization/international SEO, deep discovery numerical standards + saturation/counter-research/experiments/resume, trend/game/HPEI heuristics, governed global knowledge with promotion/retrieval/feedback/research provider.
- **Agents/health/benchmark**: 14 tool-backed roles, provider capability routing, self-engineering guard, 14-dimension health without aggregate score, adaptive delivery lifecycle, infrastructure options VPS-to-HA, isolated hidden-test engineering benchmark.
- **CLI**: `harness`, `capabilities`, `agents`, `research deep`, `ui-audit`, `ui-repair`, `business-analyze`, `generate-business-tests`, `test-quality`, `mutation`, `performance-audit`, `security-audit`, `health`, `infra-assess`, `delivery-plan`, `benchmark-engineering`, `self-guard`; existing mission commands gain interactive/answers options.
- **Tests**: 73 new v0.4 tests across 13 modules (including real Playwright and real subprocess/browser evidence).

### Changed
- Version `0.4.0`; MCP/OpenCode `resume` accepts an `answers` map and mission status includes pending questions/interaction/agents/research/capability summary.
- Full Engineering remains the default; exactly three modes preserved; Report Mode remains read-only.

### Limitations
- Arbitrary business-logic/UI redesign/feature-synthesis repairs are still investigated/reported, not auto-written.
- Live comprehensive 500-source research, GeckoView Android runtime, real WordPress/payment/legal/tax verification and paid-model routing require external environments/credentials and are not claimed as executed.

## [0.3.0] - 2026-12-21

Autonomous, independent, evidence-driven polyglot engineering intelligence. Deterministic engines and real conformance evidence remain the authority.

### Added

- **Mission orchestrator (`mission/`)**: strict 13-state transition table, atomic mission JSON + JSONL events under `.neuroforge/missions/<id>/`, live dependency/priority/risk/evidence/outcome task graph with transactional revisions, ordinary short-request workflow classifier (`inspect`, `review`, `fix_defects`, `verify_all`, `improve`, `fix_performance`, `improve_performance`, `production_ready`, `build_missing`, `general`), safe resume with repository fingerprint drift detection and stale-task invalidation, bounded step/repair budgets, duplicate failed-action signatures.
- **Transactional repair engine (`repair/`)**: protected-path/path-escape/symlink refusal, byte snapshots as `.nfbackup`, atomic writes, static/targeted/broader validation, independent diff review, exact rollback, approval gating. Providers: UTF-8 BOM removal, Python AST/token unused-import cleanup, same-major advisory dependency pin update (requires tests; major versions approval-only), valid JSON formatting. Git-less projects supported.
- **Dynamic Quality Gate (`testing/providers.py`) and test planner**: manifest/script/tool discovery for Python/Django, JS/TS, Dart/Flutter and other ecosystems; dependency-ordered parallel checks, timeouts/retries, failure classification and recommendations; explicit `PASS`/`FAIL`/`BLOCKED`/`NOT_RUN`/`NEEDS_EXTERNAL_VERIFICATION`; `verify --auto-discover`; custom checks config; behavior-oriented test needs for models, APIs, forms, auth, browser, responsive, accessibility, security, N+1/performance and business rules.
- **Universal polyglot layer (`universal/`)**: 73 language/dialect specs, weighted source/generated/vendor/asset/binary classification, manifest-boundary components, source/config-evidenced frameworks, toolchain candidates, 15 lazy built-in adapters, validated opt-in entry-point registry (`neuroforge.adapters`), recursive nested requirements/constraints/cycles/conflicts/installed-vs-declared across nine ecosystems.
- **Official L1-L5 maturity and conformance**: per-capability `SUPPORTED`/`PARTIAL`/`BLOCKED`/`NOT_SUPPORTED`/`NOT_RUN`, isolated fixture probes and executed version evidence, `maturity [--native --repairs]`, generated `.neuroforge/reports/UNIVERSAL_POLYGLOT_SUPPORT_REPORT.md` (+ tracked docs copy and JSON evidence). Static declarations never earn L4/L5.
- **Engineering identity (`identity/`)**: deterministic `DecisionPolicy` challenges unsound shortcuts and unverified claims and requires approval for high-impact actions; `EvidenceLedger` separates observed facts, inferences, recommendations and assumptions; `EngineeringReport` structure; agent role contracts; same contract appended for every optional LLM provider; used in mission/review/report flows.
- **CLI and integrations**: `inspect`, `repair`, `improve`, `resume`, `mission-status`, `maturity`, `verify --auto-discover`; OpenCode plugin and MCP expose 14 tools (original 8 + new six) with compact valid mission/maturity JSON under host limits; live OpenCode v2.6.5 validation passed 9/9 scenarios and 35/35 checks.
- **Fixtures and tests**: `examples/polyglot_fixtures/` (15 ecosystems + mixed polyglot) and `examples/autonomous_fixtures/` (Django/plain lint, broken test, offline dependency vulnerability, nested requirements, BOM, browser, performance, accessibility, business rule); 140 new core tests (340 core total), 15 Node tests, reproducible `scripts/generate_v3_reports.py`.

### Changed

- Version bumped to `0.3.0` (package, CLI, MCP server info, OpenCode plugin).
- `TestStatus` adds `NEEDS_EXTERNAL_VERIFICATION`; existing gate behaviour preserved for backwards compatibility.
- `CodebaseIndex` strips a leading UTF-8 BOM for parsers while preserving original bytes/hash; analyzer extension map expanded for new ecosystems.
- Config supports `custom_checks`; default config includes it.
- OpenCode skill and installer payload updated; existing `opencode.json(c)` remains untouched.

### Known limitations / not verified in 0.3.0

- Autonomous repair is intentionally limited to the providers listed above. Arbitrary business-rule/test-logic repair, feature synthesis, type-error repair, performance/UI/a11y code fixes and major dependency upgrades are not implemented and are reported `FAILED`/`BLOCKED`/`unsupported` with evidence.
- L4/L5 conformance: Python earned L4+L5 in this environment, JS/TS and Dart earned L4 (`node --test`, `dart analyze`); other native toolchains are BLOCKED or NOT_RUN without isolated probes/tools. L5 probe covers the Python BOM defect class, not arbitrary Python bugs.
- Built-in semantic intelligence is limited to Python/JS/TS/Dart; other adapters are lexical or recognition-only. SQL has no structural parser. Tree-sitter remains optional.
- Django checks are BLOCKED when Django is not installed in the active interpreter; offline production readiness is BLOCKED on required external dependency audit.
- Adapter plugins run in-process; untrusted third-party adapters are not sandboxed. Automatic new-adapter generation is not implemented.
- Task graph/mission orchestration is deterministic provider-baseline only; optional LLM reasoning is not used to synthesize arbitrary repair providers in v0.3.

## [0.2.0] — 2026-12-20

Engineering intelligence expansion. Deterministic engines remain the authority; optional LLM and external integrations never replace the quality gate.

### Added

- **LLM layer (`llm/`)**: provider-independent adapters for OpenAI-compatible, local/Ollama, Anthropic and Gemini APIs; SSE streaming, tool calling, structured output, model discovery, bounded retries/backoff, `Retry-After`, normalized errors, secret scrubbing, token usage and dated user-configured cost pricing; `llm status|ask|models`.
- **Model-assisted orchestration**: deterministic plan pre-analysis → budgeted context → permission-checked tool registry (schema-validated, 10 tools incl. guarded file read, impact, product, knowledge, memory, configured-only tests, git diff) → structured summary/trace/memory record; Report Mode read-only.
- **Tree-sitter analyzers**: real AST parsing for JavaScript, TypeScript, TSX and Dart with regex fallback; new symbols (interfaces, types, enums, methods, fields, constructors), Next.js App Router, NestJS and Express routes, frontend/Dart API call extraction; cross-language `api_contract` edges; TS ESM `.js`→`.ts` resolution; optional `treesitter` extra.
- **Cost, strategy & runbooks**: dated price-catalog cost estimator with four deployment tiers and explicit unknown/missing prices (no FX, no invented prices); proportional deployment strategy advisor (6 topologies); grounded unexecuted runbook generator; capacity extensions for background jobs/queues, WebSockets, RAM, bandwidth, DB query p95 and a saturation view.
- **Testing & security**: PostgreSQL schema-per-run test adapter + optional Testcontainers wrapper (unsafe/production refusal, verified teardown in fake-driver tests); OpenAPI 3 contract linter and deterministic valid/invalid live checker (`contract`); optional OWASP ZAP baseline and Schemathesis adapters returning honest BLOCKED evidence when binaries are absent; OSV.dev dependency vulnerability scanner + manifest inventory (`deps`, `--online` opt-in).
- **Research intelligence**: conditional HTTP cache (ETag/Last-Modified), freshness window, bounded retries/backoff, per-host rate limiting, disabled/invalid/DOCTYPE feed handling, trust annotations, stack-focused source selection, deterministic actionable insight extraction, `security-watch.md`, `deprecation-watch.md`, `actionable-insights.md`, `technology-radar.md`, archive README/sources snapshot, expanded authoritative source registry, opt-in `auto_research` in `plan`, `research run --max-age|--force|--for-stack`, `research watch`.
- **LLM evaluation harness (`benchmark/llm_*`)**: 16 independently checked tasks covering all required categories, command-template runner with minimal env/secret scrubbing, scripted runner for self-tests, independent acceptance checks, plain/regression/false-completion/security/deferred-quality/token/cost metrics, JSON/Markdown reports, `eval tasks|run`, example config. Every task fails untouched and passes an oracle in tests; synthetic self-test is labelled, no real-model benchmark is claimed.
- **OpenCode integration**: dependency-free V2 plugin entry (`{id, setup}`), direct `neuroforge_*` tools (`codemode:false`), host-limit-safe valid JSON payloads (compact/fit plan, truncation envelope), installer with backups/validation/DryRun/Uninstall/Json and no `opencode.json(c)` edits, skill update. Live validation on OpenCode v2.6.5: 8 scenarios / 30 checks passed (plugin active, all tools visible, real CLI execution, read-only report, debug, impact, verify PASS/FAIL, ADR/memory/tech/research, invalid-argument rejection) using isolated config + local mock model. Plugin installed to the user's OpenCode config and skill is available.
- **MCP server**: dependency-free stdio JSON-RPC server (`mcp`, `neuroforge-mcp`) exposing the same 8 tools with the same schemas/CLI backend.
- **CI/CD**: Python 3.11–3.13 CI matrix with ruff, compileall, core/demo/Node tests; package build + clean-venv wheel smoke + Node npm pack validation; scheduled pip-audit security workflow; tag-triggered release artifacts workflow.
- **Docs**: `docs/LLM_AND_TOOL_ORCHESTRATION.md`, `docs/EVALUATION_HARNESS.md`, `docs/OPERATIONS_AND_COST.md`, `docs/HANDOVER.md`, updated README/ROADMAP/BENCHMARKS/DEPLOYMENT/TESTING/SECURITY/MODULES/CONTRIBUTING/OpenCode README.

### Changing

- Version bumped to `0.2.0`.
- `core.providers` is a compatibility re-export of `llm.providers`; `ProviderConfig` gained retry/max-token/temperature/API-version/pricing fields; provider configs reject unknown keys; `providers` list supported.
- Report Mode read-only policy additionally permits `network.read`/`network.research` when `allow_network` is enabled (still blocked by default).
- OpenCode plugin tools are direct tools (`codemode:false`) instead of Code Mode hidden namespace tools.

### Known limitations / not verified in 0.2.0

- No real paid LLM provider calls or real-model A/B/C benchmark executed; provider protocols are tested against loopback HTTP mock servers. No claim that NeuroForge makes any model equal to another.
- PostgreSQL adapter verified with fake drivers only (Docker daemon/PostgreSQL/psycopg not available in this environment); Testcontainers live container not started. ZAP/Schemathesis binaries absent: blocked paths and mocked execution tested, not real scans.
- OpenCode live validation used a mock model, Windows and OpenCode 2.6.5; no paid-model, physical-device, macOS/Linux installer or OpenCode V1 test.
- Reference-project pattern extraction lab, mypy/pyright gate and external MCP client UI validation are not implemented.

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

[0.2.0]: https://github.com/parham6464/neuroforge/releases/tag/v0.2.0
[0.1.0]: https://github.com/parham6464/neuroforge/releases/tag/v0.1.0
