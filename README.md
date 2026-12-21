# NeuroForge

**An engineering intelligence layer for AI coding agents.**

> *The user's request is not the complete specification.*

**AI-First, NeuroForge-Assisted.** The AI is the engineering lead and owns intent understanding, reasoning, strategy, tool choice, debugging, implementation judgment and final decisions. NeuroForge is an **optional, model-independent assistance and oversight layer**: it offers context, reminders, blind-spot detection, capability discovery, evidence tools, memory and verification help, but it never dictates how the AI must think, never becomes an exclusive tool gateway and never replaces native host capabilities.

**Published release line:** `0.3.0` (autonomous polyglot engineering) → `0.4.0` (autonomous software engineer) → `0.4.1` (AI-First, NeuroForge-Assisted), published on `main` on 2026-12-21. See [CHANGELOG](CHANGELOG.md) for what changed in each version and [RELEASE_HANDOVER](docs/RELEASE_HANDOVER.md) for the verified commits, evidence and publication history.

> **v0.4.1 architectural contract:** `COGNITIVE_SOVEREIGNTY`, non-exclusive assistance, evidence-based oversight and human authority over protected operations. See [docs/AI_FIRST_ARCHITECTURE.md](docs/AI_FIRST_ARCHITECTURE.md), [docs/AI_FIRST_ARCHITECTURE_AUDIT.md](docs/AI_FIRST_ARCHITECTURE_AUDIT.md) and [docs/AI_FIRST_ARCHITECTURE_TRANSFORMATION_REPORT.md](docs/AI_FIRST_ARCHITECTURE_TRANSFORMATION_REPORT.md). If NeuroForge is disabled, the AI must still be able to engineer; NeuroForge should make it more complete and reliable, not dependent.

NeuroForge is a Python CLI/library plus an OpenCode plugin that helps coding agents behave more like an experienced software engineering team: it inspects the real codebase first, discovers requirements the user did not spell out, maps the blast radius of a change, retrieves cited engineering knowledge, keeps durable project memory, verifies behaviour in a real database and a real browser, and **refuses to call work complete until the evidence passes a quality gate**.

It is not another prompt collection or a folder of empty module skeletons. Every engine in the table below is implemented, runs offline by default, and is covered by executable tests. Nothing here claims to make a model smarter by magic, and no DeepSeek-vs-Claude benchmark is claimed: see [Benchmarks](#benchmarks-honest-and-deterministic). Historical v0.3/v0.4 sections below use the word "autonomous" for mission state, repair and verification capabilities; under v0.4.1 those capabilities are explicitly **assistance**, not a controller of the AI's reasoning.

| | |
|---|---|
| **Version** | `0.4.1` (alpha; **AI-First, NeuroForge-Assisted**: cognitive sovereignty, optional/non-exclusive assistance, two-level human-readable reporting, result consistency review, recursive requirements resolution, class-aware test quality, honest deployment/language/performance checks; all v0.3/v0.4 mission, repair, DEO/harness, domain/market/research/HPEI/global-learning capabilities preserved as optional assistance) |
| **Runtime** | Python 3.11+ (developed on 3.13), stdlib-first; `typer`, `rich`, `PyYAML`; `playwright` optional; optional Tree-sitter extras (`pip install -e ".[treesitter]"`) |
| **Repo** | <https://github.com/parham6464/neuroforge> |
| **License** | MIT |
| **Tests** | Automated pytest acceptance/regression tests, 23 demo-store tests and 15 Node plugin tests; exact fresh counts and any not-run checks are recorded in [docs/AI_FIRST_ARCHITECTURE_TRANSFORMATION_REPORT.md](docs/AI_FIRST_ARCHITECTURE_TRANSFORMATION_REPORT.md) and [docs/RELEASE_HANDOVER.md](docs/RELEASE_HANDOVER.md) |
| **Live evidence** | [`docs/evidence/live_verification.json`](docs/evidence/live_verification.json) · [`docs/evidence/opencode_live_validation.md`](docs/evidence/opencode_live_validation.md) |

---

## What is actually implemented

| Engine | What it does | Status |
|---|---|---|
| **Core orchestrator** | Three missions only: `report` (read-only), `debug` (root-cause fix), `full_engineering` (default for general/improvement requests). Intent detection in Persian and English, explicit overrides, JSONL tracing, handover, risk-based permission policy. **There is no "normal/quick" mode that lowers quality.** | Implemented; v0.3 `MissionOrchestrator` adds durable state machine and live task graph |
| **Autonomous missions (v0.3)** | Strict 13-state evidence-driven state machine (`CREATED` → discovery → analysis → investigation → planning → implementation/testing/repair/review → verification → `COMPLETED`/`FAILED`/`BLOCKED`), atomic persistence under `.neuroforge/missions/`, JSONL events, live dependency-aware task graph with priorities/risk/evidence/outcomes, ordinary short-request workflows (`inspect`, `fix_defects`, `improve`, `production_ready`, `build_missing`, performance, verification), safe resume with repository-drift re-inspection. `inspect`, `repair`, `improve`, `resume`, `mission-status`. | Implemented; deterministic providers, no paid LLM required |
| **Transactional repair engine (v0.3)** | Byte snapshots/backups, protected-path and root-escape refusal, atomic apply, static/targeted/broader validation, independent diff review (scope, shortcuts, secrets, removed assertions, drift), exact rollback, bounded attempts, duplicate-action suppression. Providers: UTF-8 BOM removal, AST/token-aware unused-import cleanup, same-major advisory dependency pin update (tests mandatory), valid JSON formatting. High/major/critical changes require approval. | Implemented; arbitrary bug/feature synthesis is not claimed automatic |
| **Universal polyglot layer (v0.3)** | 73 language/dialect specs, weighted source/generated/vendor/asset/binary classification, manifest-boundary components for monorepos, evidence-coupled framework detection, native toolchain candidate discovery, 15 lazy built-in adapters, validated opt-in plugin registry (`neuroforge.adapters`), recursive nested requirements/constraints/locks/installed-vs-declared/conflicts/cycles across Python, npm, Pub, Go, Cargo, Composer, Ruby, Maven, Gradle, NuGet. | Implemented; semantic support only Python/JS/TS/Dart, other adapters explicitly lexical/recognition |
| **Dynamic Quality Gate & test planning (v0.3)** | Technology-discovered native checks per manifest/script, dependency-ordered parallel execution, timeouts/retries, structured failure classification/recommendations, explicit `PASS`/`FAIL`/`BLOCKED`/`NOT_RUN`/`NEEDS_EXTERNAL_VERIFICATION`; required missing/blocked checks never PASS. Behavior-oriented test-need planner covers models, APIs, forms, auth, browser journeys, responsive/a11y, security, performance/N+1 and business rules. `verify --auto-discover`. | Implemented; no auto-install of tools |
| **Official L1-L5 maturity & identity (v0.3)** | Official L1 Recognition, L2 Parsing, L3 Semantic Intelligence, L4 Native Engineering Execution, L5 Autonomous Engineering with per-capability `SUPPORTED`/`PARTIAL`/`BLOCKED`/`NOT_SUPPORTED`/`NOT_RUN`, isolated conformance probes and tool/tested versions; identity encoded in `DecisionPolicy`, `EvidenceLedger`, role contracts, reports, mission acceptance and optional LLM provider prompt. `maturity [--native --repairs]`. | Implemented; generated evidence in polyglot report; Python L4/L5 and JS/Dart L4 verified in this environment |
| **Strategic planner** | A living `Blueprint`: goal, current state, ordered steps, affected files, must-not-touch list, dependencies, business rules, discovered scope, risks, alternatives, test requirements, acceptance criteria, rollback, open questions. Revised when evidence changes. | Implemented |
| **Context manager** | Priority-budgeted context assembly: task → blueprint → affected symbol outlines → requirements → knowledge → memory. Drops low-priority sections under a tight character budget. | Implemented |
| **Codebase intelligence** | Incremental SQLite index (SHA-256 invalidation, deleted files removed). Python AST analyzer; **Tree-sitter** JS/TS/TSX + Dart analyzers (with regex fallback) extracting interfaces/types/enums/methods/fields/constructors, imports/exports, components, tests, Express/NestJS/Next App Router/Flutter routes and frontend/Dart API calls; cross-language `api_contract` edges; TS ESM `.js`→`.ts` resolution; generic analyzer for other languages. Architecture/stack detection with per-claim evidence. | Implemented; Tree-sitter active when optional wheels installed |
| **Impact analysis** | Reverse dependency traversal from changed files, `file::Symbol` or changed symbols. Reports direct/transitive dependents, affected routes/models/tests, API-boundary and migration risk, risk level with reasons, explicit unknowns. | Implemented |
| **Root-cause helper** | Hypothesis bookkeeping with evidence for/against and decisive tests; Python/JS traceback frame correlation to indexed files, dependents and tests. No private chain-of-thought transcripts. | Implemented |
| **Product intelligence** | 10 domain packs (e-commerce, cafe/restaurant, payments/fintech, SaaS subscriptions, booking, CRM, LMS, logistics, healthcare clinic, social/community): **87 requirements, 12 lifecycles, 20 user journeys** plus edge cases, security and testing scenarios. Bilingual (Persian/English) domain detection, implicit requirement discovery, classification into `essential` / `expected` / `optional` / `assumption`, signal-based coverage review, lifecycle state/actor validator. | Implemented; packs are curated starting knowledge, not legal advice |
| **Project memory** | Human-readable JSON + Markdown under `.neuroforge/memory`: ADRs with supersession, failure lessons, sessions, handover, architecture snapshots, state. Search, stale-file detection, contradiction detection. | Implemented |
| **Knowledge engine** | 11 cited corpus files (38 BM25-indexed chunks) with provenance; source registry of authoritative sources with trust classification (expanded for OpenAI/Anthropic/Gemini/MCP/LangChain/Redis/Nginx/ZAP/Schemathesis/etc.); offline retrieval with no paid API. | Implemented (no embeddings/vector DB yet) |
| **Technology selection** | Weighted comparison across 5 layers (backend, frontend, mobile, database, infrastructure) and **19 options** for 6 product profiles, generating Technology Decision Records and a technology radar. Scores are **explicit curated judgements, not benchmarks**. | Implemented |
| **AI research radar** | Official RSS/Atom feeds (10 configured), stack-aware relevance scoring, dedupe, HTTP conditional caching (ETag/Last-Modified + freshness window), retries/backoff, per-host min interval, DOCTYPE refusal, source trust annotations, stack-focused feed selection, deterministic **actionable insight extraction**, security/deprecation watch, actionable-insights and technology-signal views, technique library; global archive separate from project memory. Network explicit (`--online`); optional `auto_research` in `plan`. | Implemented; live run evidence from v0.1 + new loopback tests |
| **Real-world testing** | Disposable SQLite test databases with manifest-scoped cleanup; **PostgreSQL schema-per-run adapter + optional Testcontainers wrapper** (production/remote guards, verified DROP/absence via fake-driver tests); command runner (`shell=False`); API input-variation generator/probe; **OpenAPI 3 contract linter + live valid/invalid contract checks**; Playwright browser audits/flows; **OSV dependency inventory/scanner**; **optional ZAP/Schemathesis adapters** returning BLOCKED when absent (authorized/non-prod/local guards); secret/static scanners; HTTP load tester. | Implemented; SQLite/browser/contract/OSV loopback live tested; PostgreSQL/Testcontainers/ZAP/Schemathesis real execution not available here (fails safe) |
| **Quality gate** | Aggregates evidence and findings into `PASS` / `FAIL` / `INCOMPLETE`. A missing or blocked required check is `INCOMPLETE`, never a pass. Blocking/high/critical findings fail the gate. Saves evidence JSON. | Implemented |
| **Multi-agent roles & LLM layer** | 10 role contracts with missions/inputs/outputs/permissions/acceptance. **Provider-independent LLM layer**: OpenAI-compatible/local, Anthropic and Gemini adapters; streaming, tool calling, structured JSON, retries/backoff, normalized scrubbed errors, token usage, dated user-configured cost pricing; `llm status|ask|models`. **Tool orchestrator**: deterministic plan pre-analysis → budgeted context → JSON-schema + permission-checked tools (never bypass policy) → concise structured summary + trace/memory record. Deterministic engines never require an LLM. | Implemented; protocols tested with loopback mock servers; no real paid provider calls yet |
| **Independent review** | Reviews the actual working-tree diff against blueprint scope, protected files, high-signal deferral language, security scan, test evidence and shortcut markers. Returns `approved` / `changes_requested` / `blocked`. | Implemented (deterministic checks) |
| **Self-correction** | Failure taxonomy, retry budget, duplicate-strategy rejection (`reassess`), permission-block escalation, failure memory. Stops blind retry loops. | Implemented |
| **Deployment, capacity & cost** | Transparent capacity arithmetic (Little's Law, workers, DB headroom, queues/background workers, WebSockets, RAM, network Mbps, DB query p95, saturation view) with `measured` confidence only when load-test data exists; readiness checklist; 6-stage scaling roadmap; **dated price-catalog cost estimator** (4 tiers; missing/currency-mismatch = unknown, never zero; no FX); **strategy advisor** (6 topologies, proportional complexity); **grounded unexecuted runbook generator**; `cost`, `deploy-strategy`, `runbook`. | Implemented; user prices only; no live provider prices fetched; no real deployment executed |
| **AI-First assistance (v0.4.1)** | `assist/` exports `COGNITIVE_SOVEREIGNTY`, **AI-First, NeuroForge-Assisted** contract, ownership map, protocol reminders, optional capability catalogue with purpose/inputs/outputs/limitations/side effects/native alternative, and honest host-capability reporting (`unknown` is never claimed available). `RESULT_CONSISTENCY_AND_COVERAGE_REVIEW` flags suspicious zero/incomplete tool results as advisory reminders. Optional `run_optional_assistance` isolates tool failures. DEO/Blueprint/task graph are marked advisory; AI can add tasks, revise plans, reject/challenge suggestions and reconcile independent actions in mission evidence. | Implemented; host tool availability is reported only from actual host facts, never invented |
| **Two-level reporting (v0.4.1)** | Every engineering report starts with **Level A: Executive Report** (overall condition, most important problems, business/user impact, what works, fix first, requires approval, remains unverified) and continues with **Level B: Engineering Report** (file/line, evidence, confirmed vs suspected, concrete recommended action, AI-fixability, approval need, verification plan, affected files, auto-fixability, validation status). Explicit categories: `CONFIRMED_BUG`, `CONFIRMED_SECURITY_ISSUE`, `CONFIRMED_PERFORMANCE_ISSUE`, `FUNCTIONAL_GAP`, `QUALITY_GAP`, `POTENTIAL_RISK`, `UNVERIFIED_HYPOTHESIS`, `PRODUCT_OPPORTUNITY`, `USER_DECISION_REQUIRED`. | Implemented; completion levels and action provenance keep internal workflow completion separate from real engineering completion |
| **Benchmarks & evaluation** | Deterministic harness + 3 naive-vs-NeuroForge cases. **Reproducible LLM evaluation harness**: 16 isolated tasks across all required categories with independent hidden checks; command-template and scripted runners; secret scrubbing; plain/regression/hidden-discovery/false-completion/security/deferred-quality/token/cost metrics; JSON+Markdown reports; `eval tasks|run`. **AI-First benchmark**: `benchmark-ai-first` compares a deterministic scripted native host agent with the same agent plus optional NeuroForge assistance on an isolated fixture and reports all metrics/limitations honestly. | Harness Done; scripted self-tests + oracle/baseline proof; no real-model A/B/C results claimed; AI-First benchmark is deterministic scripted-agent evidence, not a live LLM study |
| **OpenCode & MCP** | Dependency-free OpenCode V2 plugin exposing **14** direct `neuroforge_*` tools (original 8 plus `inspect`, `repair`, `improve`, `resume`, `mission_status`, `maturity`), valid host-limit-safe compact mission/maturity JSON, updated skill, installer with backups/validation/dry-run/uninstall. **MCP stdio server** exposes the same 14 tools (`neuroforge-mcp`/`neuroforge mcp`). | Implemented; updated live validation evidence in `docs/evidence/opencode_live_validation.*`; V1 wrapper/paid-model live run not done |

---

## Quick start

```powershell
git clone https://github.com/parham6464/neuroforge.git D:\neuroforge
cd D:\neuroforge
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
# browser checks need Playwright's Chromium (plus WebKit/Firefox if you want them):
.\.venv\Scripts\python.exe -m playwright install chromium
```

```powershell
# inspect a project
.\.venv\Scripts\python.exe -m neuroforge status  -p examples\sample_django
.\.venv\Scripts\python.exe -m neuroforge analyze -p examples\sample_django

# ask for a plan (auto-detects Report / Debug / Full Engineering)
.\.venv\Scripts\python.exe -m neuroforge plan "برای فروشگاه اینترنتی یک پنل مدیریت سفارش بساز" -p examples\sample_django

# read-only report (never edits source, never runs commands)
.\.venv\Scripts\python.exe -m neuroforge report "وضعیت پروژه رو بررسی کن و گزارش بده" -p examples\sample_django

# root-cause debugging request
.\.venv\Scripts\python.exe -m neuroforge debug "چرا بعد از پرداخت خطای 500 می‌گیریم؟" -p examples\sample_django

# change impact for a file or symbol
.\.venv\Scripts\python.exe -m neuroforge impact payments/services.py -p examples\sample_django

# real verification + Quality Gate (exit code 0 only for PASS)
.\.venv\Scripts\python.exe -m neuroforge verify -p examples\demo_store `
  --test-cmd '"D:\neuroforge\.venv\Scripts\python.exe" -m pytest -v tests' `
  --url http://127.0.0.1:8765 --label demo

# v0.4.1 AI-first assistance contract, optional catalogue and honest host capabilities
.\.venv\Scripts\python.exe -m neuroforge assist --host-capability filesystem=available --host-capability browser=available --json
.\.venv\Scripts\python.exe -m neuroforge benchmark-ai-first --runs 3

# v0.3: ordinary short requests and read-only inspection via the mission state machine (optional assistance)
.\.venv\Scripts\python.exe -m neuroforge inspect -p examples\autonomous_fixtures\utf8_bom --json
.\.venv\Scripts\python.exe -m neuroforge repair -p examples\autonomous_fixtures\python_lint "Fix the problems in this project." --json
.\.venv\Scripts\python.exe -m neuroforge improve -p examples\autonomous_fixtures\python_lint "Make this project production-ready." --json
.\.venv\Scripts\python.exe -m neuroforge mission-status -p examples\autonomous_fixtures\python_lint
.\.venv\Scripts\python.exe -m neuroforge verify -p examples\autonomous_fixtures\utf8_bom --auto-discover --json
.\.venv\Scripts\python.exe -m neuroforge maturity -p examples\polyglot_fixtures\polyglot_mixed --native --repairs --json

# deterministic benchmarks
.\.venv\Scripts\python.exe -m neuroforge benchmark -p examples\sample_django

# v0.2: optional LLM status/workflow, dependency scan, OpenAPI contract lint, cost/strategy/runbook, eval harness
.\.venv\Scripts\python.exe -m neuroforge llm status -p examples\sample_django --json
.\.venv\Scripts\python.exe -m neuroforge deps -p examples\sample_django --json
.\.venv\Scripts\python.exe -m neuroforge deploy-strategy --team-size 2 --zero-downtime --json
.\.venv\Scripts\python.exe -m neuroforge runbook -p examples\sample_django --strategy auto
.\.venv\Scripts\python.exe -m neuroforge eval tasks --json
```

`--json` works on every command and is what the OpenCode plugin consumes. Add `neuroforge` to PATH with `pip install -e .` (the `neuroforge` entry point) if you prefer it over `python -m neuroforge`.

Run the demo storefront locally:

```powershell
cd examples\demo_store
..\..\.venv\Scripts\python.exe run.py --port 8765 --db demo.sqlite
```

---

## How a request flows

```mermaid
flowchart LR
    A[User request] --> B[Intent / Mode Router<br/>report · debug · full_engineering]
    B --> C[Codebase Intelligence<br/>incremental index · graph · architecture]
    B --> D[Product Intelligence<br/>domains · implicit requirements · lifecycles]
    C --> E[Impact Analysis<br/>dependents · routes · models · tests]
    D --> F[Strategic Planner<br/>living Blueprint]
    E --> F
    G[Knowledge Engine<br/>BM25 + provenance] --> F
    H[Project Memory<br/>ADRs · failures · sessions] --> F
    F --> I[Context Manager<br/>budgeted context]
    I --> J[Coding agent implements]
    J --> K[Real-world verification<br/>tests · DB · API · browser · load]
    K --> L[Independent Review + Self-Correction]
    L --> M{Quality Gate}
    M -- PASS --> N[Evidence-backed completion]
    M -- FAIL / INCOMPLETE --> J
```

The original `plan`/`report`/`debug`/`verify` layer remains a read-only intelligence and verification layer around a coding agent. Since v0.3, opt-in autonomous missions (`inspect`, `repair`, `improve`, `verify --auto-discover`) can modify source **only through registered, bounded, validated repair providers** with exact rollback, independent diff review and a fresh passing gate; `inspect`/Report Mode remains strictly read-only. Production deployments, Git pushes, secrets, destructive operations and major upgrades always require approval. See [AUTONOMOUS_ORCHESTRATION.md](docs/AUTONOMOUS_ORCHESTRATION.md) and [POLYGLOT_AND_MATURITY.md](docs/POLYGLOT_AND_MATURITY.md).

## Real-world verification

The included [demo cafe store](examples/demo_store) is a dependency-free Python/SQLite/vanilla-JS app with transactional stock deduction, idempotent order creation, ownership checks, an append-only order-event log and a responsive RTL Persian UI.

[`scripts/live_verification.py`](scripts/live_verification.py) ran everything below against a disposable database on 2026-12-20 (full record: [`docs/evidence/live_verification.json`](docs/evidence/live_verification.json)):

| Check | Result |
|---|---|
| Demo store pytest suite | **23 passed** (19 business/DB/API tests + real HTTP tests) |
| Browser audit — Chromium | **passed** at 1440, 1024, 768, 390 and 320 px: no console/page errors, no failed requests/HTTP ≥400, no horizontal overflow, no basic a11y issues |
| Browser audit — WebKit (Safari engine) and Firefox | **passed** at 390 px |
| Browser UI → backend → SQLite flow | Filled and submitted the order form on mobile (Persian digits, product «چای ماسالا» × 2): UI showed order `#1`, total ۲۴۰٬۰۰۰ تومان; SQLite had 1 pending order with total 240000, product stock 15 → 13 and one `created` event. Cancelling in the UI restored stock to 15 and added a `cancelled` event. No UI errors. |
| `TestDataManager` | Wrote customers/orders to a real isolated SQLite DB, verified through a **new connection**, updated, simulated a failure inside the context manager, and confirmed cleanup removed the DB file and manifest rows (`customers: 1`, `orders: 1`). |
| API input variations | **28 / 28 passed** against `POST /api/orders`: valid → 201; missing/null/empty/wrong-type/oversized/boundary/bad-format/malformed inputs → all rejected with 400, no 500s, no writes. |
| Load test (`/api/products`, c=8, n=80) | 80/80 responses, 0 errors, **120.17 req/s**, p50 27.9 ms, p95 61.8 ms, p99 515.9 ms (loopback on this machine; not a production benchmark). |
| `neuroforge verify` | **Quality Gate PASS** — 23 tests passed (`command`), 5-viewport browser audit passed (`browser`), 0 high/critical or medium/low findings (`static`). Evidence saved under `.neuroforge/evidence/`. |
| Research radar (`research run --online`, 10 feeds) | **ok**: 10/10 sources fetched, 1691 feed entries inspected, 27 new items archived (max 3 per source) into the isolated archive on 2026-12-20. Record: [`docs/evidence/research_live_run.json`](docs/evidence/research_live_run.json). |

Sample screenshots: [desktop 1440](docs/evidence/live/chromium-desktop-1440.png) · [mobile 390](docs/evidence/live/chromium-mobile-390.png) · [order confirmation](docs/evidence/live/order-confirmation-mobile-390.png) · [small 320](docs/evidence/live/chromium-small-320.png).

Reproduce:

```powershell
.\.venv\Scripts\python.exe scripts\live_verification.py
```

### v0.2.0 live OpenCode V2 validation

[`scripts/live_opencode_plugin_check.py`](scripts/live_opencode_plugin_check.py) installed the NeuroForge plugin with the real installer into an isolated temporary config and drove a real **OpenCode v2.6.5** process against a scripted local OpenAI-compatible mock model (no paid model or real credentials; user's global config untouched by the check). Result: **8/8 scenarios, 30/30 checks passed** ([evidence markdown](docs/evidence/opencode_live_validation.md) · [JSON](docs/evidence/opencode_live_validation.json)).

| Scenario | What was proven in the live host |
|---|---|
| `inspect` | `/api/plugin` lists `neuroforge` as active local plugin; model sees all 8 `neuroforge_*` tools; `neuroforge_analyze` runs CLI and returns sample Django stack including Django. |
| `report` | `neuroforge_plan` returns compact valid JSON under host cap with `mode=report`, `blueprint.mode=report`, `gate=null`; no project source changed. |
| `debug` | Defect question produces `mode=debug` blueprint with steps. |
| `impact` | `neuroforge_impact` returns real dependents including `payments/views.py` and API-boundary risk reason. |
| `verify` | `neuroforge_verify` executes a real command and returns gate PASS with evidence file created. |
| `verify_fail` | Nonzero test command is reported as gate FAIL with evidence, not hidden or passed. |
| `workflow` | ADR file created, memory search finds it, tech recommendation picks PostgreSQL, research latest returns seeded item. |
| `invalid_args` | Host schema validation rejects `{}` for `neuroforge_plan` (error routed back to model) without crashing or changing source. |

The plugin was then installed into the user's global OpenCode config with the same validated installer (a backup was created under `~/.config/opencode/backups`; `opencode.jsonc` was untouched). Restart/reload OpenCode to load it.

**Not tested in live host:** paid/real model calls (mock model only), physical phones, macOS/Linux installers, OpenCode V1.

## Benchmarks, honest and deterministic

`neuroforge benchmark` compares a deliberately naive baseline (only the literal file, no tools, no product knowledge) with the real NeuroForge engines on identical fixtures in `examples/sample_django`. Results from the latest run:

| Case | Naive baseline | NeuroForge |
|---|---|---|
| Impact dependents of `payments/services.py` (7 hand-verified files) | P 0.00 · R 0.00 · F1 0.00 | **P 1.00 · R 1.00 · F1 1.00** |
| Implicit requirements for “online store admin panel … payments” (8 critical expected) | R 0.00 | **critical recall 1.00** · R 1.00 · P 0.36 · F1 0.53 |
| Stack detection on sample Django (Django, DRF, PostgreSQL) | F1 0.00 | **P 1.00 · R 1.00 · F1 1.00** |

Read the requirements precision honestly: the narrow expected set contains only 8 critical requirements; the other 14 legitimate discovered requirements are counted as false positives by that metric. This measures NeuroForge's deterministic engines against a strawman, **not** DeepSeek vs Claude.

**LLM evaluation harness (v0.2.0):** `neuroforge eval run --configs <file>` runs 16 isolated tasks covering feature implementation, ambiguous/implicit requirements, architecture, debugging, multi-file/DB/frontend integration, UI/accessibility, security, performance, deployment, technology selection, regression prevention, research-assisted engineering and flow analysis. Hidden independent checks decide completion; reports include plain/regression/hidden-discovery/security/false-completion/token/cost metrics and scrub secrets. Tests prove every task fails untouched and passes a reference oracle, and a scripted strong-vs-lazy self-test (synthetic only) is reported. No real-model A/B/C results are claimed until you configure real command wrappers and credentials (`docs/EVALUATION_HARNESS.md`); the protocol is in [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

## Project memory, global knowledge and state

```
<project>/.neuroforge/                 # local, git-ignored by default
├── config.json                        # safe defaults; never stores API keys
├── index.sqlite                       # incremental codebase index
├── plans/<task-id>.md                 # blueprint per run
├── traces/<run-id>.jsonl              # structured execution events
├── evidence/                          # saved verification evidence + screenshots
└── memory/
    ├── architecture/latest.json
    ├── decisions/adr-0001.{json,md}   # append-only history; supersede explicitly
    ├── failures/fail-0001.json        # failed approaches + lessons
    ├── sessions/<stamp>-<run>.json
    ├── sessions/latest-handover.md
    ├── llm_runs/<run>.json + latest.md  # concise model summaries (no chain-of-thought/secrets)
    ├── state/current.json
    └── benchmarks/                     # eval JSON/Markdown reports

~/.neuroforge/research/                 # GLOBAL archive, shared across projects
├── items/<id>.json, insights/<id>.json # raw items + low-confidence actionable insights
├── cache/http.json                     # ETag/Last-Modified/freshness metadata (no feed bodies)
├── categories/*.md, archive/YYYY-MM-DD.md, latest.md
├── actionable-insights.md, security-watch.md, deprecation-watch.md, technology-radar.md
├── README.md, sources.yaml, runs/*.json, techniques/
```

Key rules: Report Mode writes only `.neuroforge` state/traces (never source files or external databases, never commands). Secrets are never stored in config or memory; the optional provider reads its key from an environment variable named in config. Memory is treated as fallible: ADRs carry dates and sources, can be superseded, and stale/contradictory decisions are flagged.

## Permissions and safety

| Action | Default |
|---|---|
| Read project, write NeuroForge memory, run tests, local test DB, local browser, write source (by the agent), local commands | Allowed locally |
| Network reads/research | Blocked unless `allow_network=true` or `--online` |
| Delete files, `git push`, intrusive security tests | Require explicit grant / approval; denied otherwise |
| Production database, production deploy, external financial transactions | Always require explicit grant / approval |
| Report Mode | Everything except reading the project and writing NeuroForge's own state is blocked |

`TestDataManager` refuses to start if `NEUROFORGE_ENV=production`/`prod` or the target path looks like production, validates SQL identifiers, records every created row in a run manifest, and removes only the disposable database created for that run. The command runner never uses a shell. Reviewers block on `.env`/protected-file changes and on high-signal deferral language.

## Context engineering

Long prompts are not the strategy. NeuroForge separates:

- **Stable identity/instructions**: small agent skill / role prompt.
- **Task context**: assembled per request inside a measured budget (`max_context_chars`, default 48,000 ≈ 12k tokens). Low-priority memory/knowledge sections are dropped first; the report shows the budget and dropped sections.
- **Durable memory**: human-readable project records, retrieved by search, never dumped wholesale.
- **Global research**: kept apart from project memory and searched contextually.

## OpenCode integration and MCP

Files: [`integrations/opencode/`](integrations/opencode/); full guide: [`integrations/opencode/README.md`](integrations/opencode/README.md).

- **Plugin** (`neuroforge-plugin/`): dependency-free OpenCode V2 entry `export default { id: "neuroforge", async setup(ctx) }` (no `@opencode/plugin` import or npm install). Registers 8 **direct** tools (`codemode:false`) with full schemas: `neuroforge_plan`, `neuroforge_analyze`, `neuroforge_impact`, `neuroforge_verify`, `neuroforge_memory_search`, `neuroforge_record_decision`, `neuroforge_tech_recommend`, `neuroforge_research_latest`. Plan output is compacted and fitted below the host's 12,000-character tool-result limit while staying valid JSON; other JSON results use a valid truncation envelope.
- **Skill** (`skills/neuroforge/SKILL.md`): tells the agent when/how to use the tools, plus v0.2 optional CLI capabilities.
- **Installer** (`install.ps1`): validates Python, backs up existing plugin/skill, copies only `package.json` + `src/` and skill, writes `runtime.json`, validates installed files + Node import + CLI smoke, supports `-DryRun`, `-Uninstall`, `-Json`, `-OpenCodeConfig`, and never edits `opencode.json(c)`.
- **MCP:** `neuroforge-mcp --project <dir>` / `python -m neuroforge mcp --project <dir>` exposes the same 8 tools over MCP stdio JSON-RPC for other clients.

```powershell
powershell -ExecutionPolicy Bypass -File integrations\opencode\install.ps1 -Json
# restart OpenCode (or reload the server/plugins)
```

Tests: 12 Node tests (`test/tools.test.mjs`, `test/plugin.test.mjs`) run tools against the real CLI and test the entry point with simulated `ctx.tool.transform`; live host validation on OpenCode **v2.6.5** passed 8/8 scenarios / 30/30 checks as detailed above. MCP tested via direct protocol calls and a real subprocess pipe. Not covered: OpenCode V1, paid models, macOS/Linux installer, external MCP UI clients.

## Command reference (most used)

| Command | Purpose |
|---|---|
| `init`, `status`, `analyze` | Project setup, quick status, architecture map/routes/models/graph (`--mermaid` for text diagram) |
| `plan "<request>" [--mode report\|debug\|full_engineering] [--run-tests] [--test-cmd ...]` | Full analysis + blueprint + gate |
| `report "<request>"`, `debug "<request>"` | Mode shortcuts |
| `product "<request>"` | Product blueprint + completeness review |
| `impact FILE... [--symbol X] [--depth N]` | Blast-radius analysis |
| `verify [--test-cmd ...] [--lint-cmd ...] [--url URL] [--screenshots DIR] [--static/--no-static]` | Execute checks, evaluate gate, save evidence; exit 0 only for PASS |
| `review [--file ...]` | Independent deterministic review of working-tree changes |
| `security` | Secret + dangerous-pattern scan |
| `loadtest URL [-n N] [-c N] [--duration S]` | Real HTTP load test |
| `capacity --dau ... --workers ... [--measured-rps ...] [--jobs-per-day ... --job-workers ... --websockets ... --memory-per-worker-mb ... --avg-response-kb ... --bandwidth-mbps ... --db-query-p95-ms ...]` | Capacity estimate with stated assumptions, queues/WebSockets/RAM/network saturation view |
| `cost --prices <dated.yaml> ...` | Four-tier infrastructure cost estimate from user prices (missing = unknown, no FX) |
| `deploy-strategy ...`, `runbook [--strategy auto] [--output FILE]` | Strategy recommendation; grounded unexecuted operational runbook |
| `deploy-review --product ecommerce` | Readiness checklist, runtime hints, roadmap, radar |
| `tech recommend --layer database --product fintech [--tdr]`, `tech radar --product ...` | Technology selection & radar |
| `research run --online [--stack django,python] [--max-age 60] [--force] [--for-stack]`, `research latest`, `research watch [--kind security\|deprecation\|all]`, `research stats` | Global research archive, cache, insights, watch views |
| `deps [--online]`, `contract <openapi.yaml> [--url URL --authorized] [--operation ID]` | Dependency inventory/OSV scan; OpenAPI lint + deterministic live contract checks |
| `llm status`, `llm ask "<request>" [--mode ... --max-steps N]`, `llm models` | Provider availability; model-assisted workflow with permission-checked tools; model discovery |
| `eval tasks`, `eval run --configs <file> [--tasks ...] [--report-dir DIR]` | 16-task evaluation harness (command-template runners, independent hidden checks) |
| `mcp --project ...` / `neuroforge-mcp` | MCP stdio server exposing the same 8 tools |
| `memory search|decisions|failures|record-decision|record-failure|show-handover` | Project memory |
| `benchmark` | Deterministic baseline comparison |
| `sources --query payments` | Curated authoritative sources with trust class |

## Repository layout

```
src/neuroforge/
├── cli.py, orchestrator.py, reporting.py, workspace.py, errors.py, mcp.py
├── core/        models, config, modes, permissions, events, providers (re-export), policy, planner, context
├── llm/         types, pricing, http, providers (OpenAI-compatible/local/Anthropic/Gemini), tools, orchestrator
├── intelligence/ analyzers/{python_ast,js_ts,dart,generic,registry,treesitter_common,*_regex}, codebase, graph, architecture, impact, root_cause
├── product/     domain, requirements, lifecycle + packs/*.yaml (10 domains)
├── knowledge/   retrieval (BM25), corpus/*.md, sources, technology, research (cache/insights/watch), feeds.yaml
├── memory/      store (ADRs, failures, sessions, health checks)
├── testing/     testdata, postgres, runner, api, contract, adapters, dependencies, browser, security, loadtest, quality_gate
├── deployment/  capacity (extended), cost, strategy, runbook
├── agents/      roles, review, self_correct
└── benchmark/   harness, tasks, llm_tasks, llm_harness
integrations/opencode/   dependency-free V2 plugin + skill + hardened installer + Node tests
examples/sample_django/  analysis/impact/benchmark fixture
examples/demo_store/     real dependency-free cafe store with 23 tests
examples/pricing.template.yaml, llm_eval_config.example.json
scripts/live_verification.py, live_opencode_plugin_check.py
tests/                   pytest suites incl. loopback LLM, Tree-sitter, cost/runbooks, contracts, eval harness, MCP
docs/                    architecture, protocols, testing, cost/runbooks, LLM, eval harness, handover, roadmap, evidence
```

## Explicit limitations and what is not done

- **No real-model benchmark claim.** The deterministic benchmark compares engines with a naive baseline; the 16-task evaluation harness is implemented and self-tested with scripted/oracle runners, but real paid-model A/B/C runs were not executed. Do not infer model comparisons from the harness self-tests.
- **Live LLM providers untested.** OpenAI-compatible, Anthropic and Gemini adapters are tested against loopback HTTP mock servers (protocols/streams/tools/retries/cost); no paid provider key was used. Provider-specific edge cases may differ.
- **Optional external tools not live-run.** PostgreSQL/Testcontainers adapters were verified with fake drivers/mocked containers (Docker daemon, PostgreSQL server and psycopg were unavailable); ZAP/Schemathesis were not installed, so only BLOCKED evidence and mocked executions are tested. `contract` and OSV were tested against loopback HTTP servers, not live OSV/third-party APIs.
- **Syntax coverage.** Python uses AST; JS/TS/TSX and Dart use Tree-sitter when optional wheels are installed (regex fallback otherwise). Dynamic imports, computed routes, framework magic and other languages (limited generic extraction) can be missed.
- **OpenCode live validation used a local mock model on Windows v2.6.5.** Paid real models, macOS/Linux installer paths, physical devices and OpenCode V1 are untested. MCP was tested through handler calls and a subprocess pipe, not a third-party MCP UI.
- **Cost estimator has no bundled/live prices.** Users must supply dated, sourced prices; missing prices are unknown (partial totals), and no FX conversion is performed. Cost outputs are estimates, not invoices.
- **Runbooks are unexecuted templates.** No real production deployment, backup restore or load test against staging was performed by the runbook generator.
- **Feeds and insights.** Live research results reflect the run date; keyword-extracted insights are low-confidence metadata heuristics and must be verified at primary sources. `auto_research` is opt-in (`auto_research=true` plus network allowed) and cached by default for 60 minutes.
- **Demo store tests remain local.** No physical-device or real payment-gateway tests.

See [docs/ROADMAP.md](docs/ROADMAP.md), [docs/HANDOVER.md](docs/HANDOVER.md) and [docs/SECURITY.md](docs/SECURITY.md).

## Documentation

[VISION](docs/VISION.md) · [ARCHITECTURE](docs/ARCHITECTURE.md) · [MODULES](docs/MODULES.md) · [AGENT_PROTOCOL](docs/AGENT_PROTOCOL.md) · [PRODUCT_INTELLIGENCE](docs/PRODUCT_INTELLIGENCE.md) · [KNOWLEDGE_ENGINE](docs/KNOWLEDGE_ENGINE.md) · [LLM & TOOL ORCHESTRATION](docs/LLM_AND_TOOL_ORCHESTRATION.md) · [EVALUATION HARNESS](docs/EVALUATION_HARNESS.md) · [OPERATIONS & COST](docs/OPERATIONS_AND_COST.md) · [TESTING_STRATEGY](docs/TESTING_STRATEGY.md) · [DEPLOYMENT_INTELLIGENCE](docs/DEPLOYMENT_INTELLIGENCE.md) · [SECURITY](docs/SECURITY.md) · [BENCHMARKS](docs/BENCHMARKS.md) · [ROADMAP](docs/ROADMAP.md) · [HANDOVER](docs/HANDOVER.md) · [RELEASE_HANDOVER](docs/RELEASE_HANDOVER.md) · [CONTRIBUTING](CONTRIBUTING.md) · [CHANGELOG](CHANGELOG.md)

## Contributing & license

Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md). The project is released under the [MIT License](LICENSE).
