# NeuroForge

**An engineering intelligence layer for AI coding agents.**

> *The user's request is not the complete specification.*

NeuroForge is a Python CLI/library plus an OpenCode plugin that helps coding agents behave more like an experienced software engineering team: it inspects the real codebase first, discovers requirements the user did not spell out, maps the blast radius of a change, retrieves cited engineering knowledge, keeps durable project memory, verifies behaviour in a real database and a real browser, and **refuses to call work complete until the evidence passes a quality gate**.

It is not another prompt collection or a folder of empty module skeletons. Every engine in the table below is implemented, runs offline by default, and is covered by executable tests. Nothing here claims to make a model smarter by magic, and no DeepSeek-vs-Claude benchmark is claimed: see [Benchmarks](#benchmarks-honest-and-deterministic).

| | |
|---|---|
| **Version** | `0.1.0` (alpha, working reference implementation) |
| **Runtime** | Python 3.11+ (developed on 3.13), stdlib-first; `typer`, `rich`, `PyYAML`; `playwright` optional |
| **Repo** | <https://github.com/parham6464/neuroforge> |
| **License** | MIT |
| **Tests** | **169 pytest tests** (146 core + 23 demo store) and **8 Node tests** for the OpenCode plugin — all passing at the time of writing |
| **Live evidence** | [`docs/evidence/live_verification.json`](docs/evidence/live_verification.json) |

---

## What is actually implemented

| Engine | What it does | Status |
|---|---|---|
| **Core orchestrator** | Three missions only: `report` (read-only), `debug` (root-cause fix), `full_engineering` (everything else). Intent detection in Persian and English, explicit overrides, JSONL tracing, handover, risk-based permission policy. **There is no "normal/quick" mode that lowers quality.** | Implemented |
| **Strategic planner** | A living `Blueprint`: goal, current state, ordered steps, affected files, must-not-touch list, dependencies, business rules, discovered scope, risks, alternatives, test requirements, acceptance criteria, rollback, open questions. Revised when evidence changes. | Implemented |
| **Context manager** | Priority-budgeted context assembly: task → blueprint → affected symbol outlines → requirements → knowledge → memory. Drops low-priority sections under a tight character budget. | Implemented |
| **Codebase intelligence** | Incremental SQLite index (SHA-256 invalidation, deleted files removed). Deep Python AST analyzer; JS/TS and Dart analyzers (heuristic, clearly labelled); generic analyzer for other languages. Resolves internal imports, Django `include()` edges, symbols, routes, models, serializers, tests, external dependencies. Architecture/stack detection with per-claim evidence. | Implemented (JS/TS/Dart are regex heuristics, not full ASTs) |
| **Impact analysis** | Reverse dependency traversal from changed files, `file::Symbol` or changed symbols. Reports direct/transitive dependents, affected routes/models/tests, API-boundary and migration risk, risk level with reasons, explicit unknowns. | Implemented |
| **Root-cause helper** | Hypothesis bookkeeping with evidence for/against and decisive tests; Python/JS traceback frame correlation to indexed files, dependents and tests. No private chain-of-thought transcripts. | Implemented |
| **Product intelligence** | 10 domain packs (e-commerce, cafe/restaurant, payments/fintech, SaaS subscriptions, booking, CRM, LMS, logistics, healthcare clinic, social/community): **87 requirements, 12 lifecycles, 20 user journeys** plus edge cases, security and testing scenarios. Bilingual (Persian/English) domain detection, implicit requirement discovery, classification into `essential` / `expected` / `optional` / `assumption`, signal-based coverage review, lifecycle state/actor validator. | Implemented; packs are curated starting knowledge, not legal advice |
| **Project memory** | Human-readable JSON + Markdown under `.neuroforge/memory`: ADRs with supersession, failure lessons, sessions, handover, architecture snapshots, state. Search, stale-file detection, contradiction detection. | Implemented |
| **Knowledge engine** | 11 cited corpus files (38 BM25-indexed chunks) with provenance; source registry of 20 authoritative sources with trust classification; offline retrieval with no paid API. | Implemented (no embeddings/vector DB yet) |
| **Technology selection** | Weighted comparison across 5 layers (backend, frontend, mobile, database, infrastructure) and **19 options** for 6 product profiles, generating Technology Decision Records and a technology radar. Scores are **explicit curated judgements, not benchmarks**. | Implemented |
| **AI research radar** | Official RSS/Atom feeds (10 configured), relevance scoring against the project stack, dedupe, daily/category archive, actionable technique library; stored in a global archive separate from project memory. Network access is explicit (`--online`) and never silently faked. | Implemented; live run below |
| **Real-world testing** | Disposable SQLite test databases with manifest-scoped cleanup (guaranteed on failure); command runner (never `shell=True`) with pytest parsing; API input-variation generator and HTTP probe; Playwright browser audits (console/page errors, failed requests/HTTP ≥400, horizontal overflow at 5 viewports, basic accessibility, screenshots); browser session helper for user flows; secret + dangerous-pattern scanners; security-header review; HTTP load tester. | Implemented; see [Testing](#real-world-verification) |
| **Quality gate** | Aggregates evidence and findings into `PASS` / `FAIL` / `INCOMPLETE`. A missing or blocked required check is `INCOMPLETE`, never a pass. Blocking/high/critical findings fail the gate. Saves evidence JSON. | Implemented |
| **Multi-agent roles** | 10 role contracts with missions, inputs, outputs, permissions and acceptance criteria, including prompt builders. Optional OpenAI-compatible provider adapter exists, but deterministic engines never require an LLM. | Implemented (role separation + deterministic reviewer); optional LLM narration not wired into the default flow |
| **Independent review** | Reviews the actual working-tree diff against blueprint scope, protected files, high-signal deferral language, security scan, test evidence and shortcut markers. Returns `approved` / `changes_requested` / `blocked`. | Implemented (deterministic checks) |
| **Self-correction** | Failure taxonomy, retry budget, duplicate-strategy rejection (`reassess`), permission-block escalation, failure memory. Stops blind retry loops. | Implemented |
| **Deployment & capacity** | Transparent capacity arithmetic (Little's Law, worker throughput, DB connection headroom) with confidence `measured` only when load-test data exists; readiness checklist from actual project evidence; 6-stage scaling roadmap. | Implemented; cost estimation is not implemented yet |
| **Benchmarks** | Reproducible harness + 3 deterministic cases comparing a naive baseline with NeuroForge on the same fixtures. | Implemented; LLM A/B protocol documented, not executed |
| **OpenCode integration** | V2 plugin exposing 8 tools in the `neuroforge` namespace, an agent skill, and a PowerShell installer. Tool definitions are tested with Node against the real CLI. | Implemented; wrapper loading inside a live OpenCode host was not exercised in this environment |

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

# deterministic benchmarks
.\.venv\Scripts\python.exe -m neuroforge benchmark -p examples\sample_django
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

NeuroForge does not edit project source itself. It is the intelligence and verification layer **around** the coding agent; the CLI commands are read-only with respect to source files. A coding agent (or you) implements the blueprint, then runs `verify`.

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

**Not tested:** physical phones/tablets, production servers, real payment gateways, live OpenCode plugin loading, and any LLM A/B benchmark. See [Limitations](#explicit-limitations-and-what-is-not-done).

## Benchmarks, honest and deterministic

`neuroforge benchmark` compares a deliberately naive baseline (only the literal file, no tools, no product knowledge) with the real NeuroForge engines on identical fixtures in `examples/sample_django`. Results from the latest run:

| Case | Naive baseline | NeuroForge |
|---|---|---|
| Impact dependents of `payments/services.py` (7 hand-verified files) | P 0.00 · R 0.00 · F1 0.00 | **P 1.00 · R 1.00 · F1 1.00** |
| Implicit requirements for “online store admin panel … payments” (8 critical expected) | R 0.00 | **critical recall 1.00** · R 1.00 · P 0.36 · F1 0.53 |
| Stack detection on sample Django (Django, DRF, PostgreSQL) | F1 0.00 | **P 1.00 · R 1.00 · F1 1.00** |

Read the requirements precision honestly: the narrow expected set contains only 8 critical requirements; the other 14 legitimate discovered requirements are counted as false positives by that metric. This measures NeuroForge's deterministic engines against a strawman, **not** DeepSeek vs Claude. The protocol for a real A/B evaluation (raw model vs skills vs NeuroForge on identical repositories and acceptance tests) is in [docs/BENCHMARKS.md](docs/BENCHMARKS.md); no results are claimed until such runs exist.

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
    ├── state/current.json
    └── benchmarks/

~/.neuroforge/research/                # GLOBAL archive, shared across projects
├── items/<id>.json
├── categories/*.md
├── archive/YYYY-MM-DD.md
├── latest.md
├── runs/*.json
└── techniques/                        # actionable technique library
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

## OpenCode integration

Files: [`integrations/opencode/`](integrations/opencode/)

- **Plugin** (`neuroforge-plugin/`): OpenCode V2 API, namespace `neuroforge`, eight tools: `neuroforge_plan`, `neuroforge_analyze`, `neuroforge_impact`, `neuroforge_verify`, `neuroforge_memory_search`, `neuroforge_record_decision`, `neuroforge_tech_recommend`, `neuroforge_research_latest`. `neuroforge_plan` returns a compacted, valid JSON payload that fits an agent context window (full record stays on disk/CLI).
- **Skill** (`skills/neuroforge/SKILL.md`): tells the agent when and how to use the tools and which rules change its behaviour.
- **Installer** (`install.ps1`): copies the plugin and skill into `~/.config/opencode/plugins/neuroforge` and `~/.config/opencode/skills/neuroforge`, and writes `runtime.json` so the plugin calls the right Python.

```powershell
powershell -ExecutionPolicy Bypass -File integrations\opencode\install.ps1
# then restart OpenCode
```

Node tests (`node --test test/tools.test.mjs`) ran the actual tool definitions against the real CLI and sample Django project: **8/8 passed** (schemas, analyze, plan in full and report modes, impact, ADR persistence + memory search, tech recommendation, verify PASS/FAIL, error handling).

**Compatibility note:** the plugin uses the current OpenCode V2 plugin API (`@opencode/plugin`, `Plugin.define`, `ctx.tool.transform`). A live OpenCode host was not available in the build environment, so the thin `src/index.js` wrapper was not loaded inside OpenCode; only the tool layer was executed. Older OpenCode V1 plugin loading is not provided.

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
| `capacity --dau ... --workers ... [--measured-rps ...]` | Capacity estimate with stated assumptions |
| `deploy-review --product ecommerce` | Readiness checklist, runtime hints, roadmap, radar |
| `tech recommend --layer database --product fintech [--tdr]`, `tech radar --product ...` | Technology selection & radar |
| `research run --online [--stack django,python]`, `research latest`, `research stats` | Global research archive |
| `memory search\|decisions\|failures\|record-decision\|record-failure\|show-handover` | Project memory |
| `benchmark` | Deterministic baseline comparison |
| `sources --query payments` | Curated authoritative sources with trust class |

## Repository layout

```
src/neuroforge/
├── cli.py, orchestrator.py, reporting.py, workspace.py, errors.py
├── core/        models, config, modes, permissions, events, providers, policy, planner, context
├── intelligence/ analyzers/{python_ast,js_ts,dart,generic,registry}, codebase, graph, architecture, impact, root_cause
├── product/     domain, requirements, lifecycle + packs/*.yaml (10 domains)
├── knowledge/   retrieval (BM25), corpus/*.md, sources, technology, radar, research, feeds.yaml
├── memory/      store (ADRs, failures, sessions, health checks)
├── testing/     testdata, runner, api, browser, security, loadtest, quality_gate
├── deployment/  capacity (planner, readiness, runtime analyzer, roadmap)
├── agents/      roles, review, self_correct
└── benchmark/   harness, tasks
integrations/opencode/   V2 plugin + skill + installer + node tests
examples/sample_django/  analysis/impact/benchmark fixture
examples/demo_store/     real dependency-free cafe store with 23 tests
scripts/live_verification.py
tests/                   146 pytest tests
docs/                    architecture, protocols, testing strategy, roadmap, benchmarks, evidence
```

## Explicit limitations and what is not done

- **Not an LLM benchmark.** Internal numbers compare deterministic engines with a naive baseline on tiny fixtures. Real model A/B testing is planned and specified, not run.
- **Not a full static analyzer.** Python uses the AST; JS/TS and Dart analyses are regex heuristics and can miss dynamic imports, aliases, framework magic and computed routes. Other languages get limited symbol extraction. Tree-sitter integration is planned.
- **No full LLM-orchestrated agent loop.** The optional OpenAI-compatible provider adapter is not used by the default flow; `review` and the quality gate are deterministic checks, not an independent model reviewer. There is no hidden chain-of-thought prompting.
- **ZAP, Testcontainers, Schemathesis and Hypothesis are not integrated.** Real SQLite databases and a real browser are used; PostgreSQL/container/Django test-database adapters and schema-based API fuzzing are roadmap items. Test data cleanup covers the disposable SQLite databases created by `TestDataManager`.
- **No MCP server, no Claude Code adapter, no OpenCode V1 wrapper, no cost estimator, no background daemon.** Global research and cost estimation are not scheduled automatically; capacity costs need user-provided prices once that module exists.
- **Coverage review is keyword/signal-based**, not semantic proof of implemented behaviour.
- **Feeds change.** The live research run reflects 2026-12-20; broken or changed feeds are reported in `source_errors`, never hidden.
- **No physical-device or payment-gateway tests.** The demo store is a local example, not a production payment system.

See [docs/ROADMAP.md](docs/ROADMAP.md) for the next phases and [docs/SECURITY.md](docs/SECURITY.md) for threat boundaries.

## Documentation

[VISION](docs/VISION.md) · [ARCHITECTURE](docs/ARCHITECTURE.md) · [MODULES](docs/MODULES.md) · [AGENT_PROTOCOL](docs/AGENT_PROTOCOL.md) · [PRODUCT_INTELLIGENCE](docs/PRODUCT_INTELLIGENCE.md) · [KNOWLEDGE_ENGINE](docs/KNOWLEDGE_ENGINE.md) · [TESTING_STRATEGY](docs/TESTING_STRATEGY.md) · [DEPLOYMENT_INTELLIGENCE](docs/DEPLOYMENT_INTELLIGENCE.md) · [SECURITY](docs/SECURITY.md) · [BENCHMARKS](docs/BENCHMARKS.md) · [ROADMAP](docs/ROADMAP.md) · [CONTRIBUTING](CONTRIBUTING.md) · [CHANGELOG](CHANGELOG.md)

## Contributing & license

Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md). The project is released under the [MIT License](LICENSE).
