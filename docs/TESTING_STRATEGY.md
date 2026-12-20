# Testing Strategy

NeuroForge's testing philosophy is simple: **a claim without executed evidence is not a result.** Tests cover NeuroForge itself and provide reusable real-world verification engines for the projects it analyses.

## Evidence model (`core.models.Evidence`)

Every executed check records: id, kind (`command`, `db`, `api`, `browser`, `e2e`, `static`, `load`), name, status, expected, actual, input data, detailed results/logs, artifact paths, source files, timestamps/duration.

Statuses: `passed`, `failed`, `skipped`, `blocked`, `not_run`, `not_applicable`. A missing browser Playwright binary produces `blocked`, never a pass. Not running a check is never counted as success.

## Layers implemented

| Layer | Implementation | What it proves / does not prove |
|---|---|---|
| Static analysis & security | `testing.security.SecurityScanner`, `SecurityHeaders`; reviewer anti-deferral/shortcut checks | Finds known secret patterns and dangerous code patterns in scanned files; heuristic, not full SAST. Skips tests/examples/fixtures by default; placeholders and `nf: allow`/`nosec` suppression lines are respected. |
| Unit tests | `CommandTestRunner` runs real commands (`shell=False`), parses pytest summary (`passed/failed/errors/skipped/xfailed/xpassed/deselected`), detects "no tests ran", timeouts and missing executables | Proves the command's exit code and counts; the planner/verifier reports exact counts. |
| Database integration | `TestDataManager` (SQLite, real file), plus demo store's SQLite schema and 12 business tests | Real persistence verified through a **new connection**; not an in-memory dict. Does not yet manage PostgreSQL/MySQL containers or Django's test runner adapters. |
| API & input variation | `InputVariationGenerator` + `ApiProbe.run_variations` | Valid baseline must be accepted; invalid variations (missing required, empty, null, wrong type, boundary min-1/max+1, oversized, bad enum/format, empty object, malformed JSON) must get 4xx, not 2xx acceptance and not 5xx; Unicode valid cases where allowed. |
| Real browser | `BrowserAuditor` (multi-viewport audit) and `BrowserSession` (scripted user flows) via Playwright Chromium; WebKit/Firefox configurable | Requires a real launched browser; checks console errors, uncaught page errors, failed network requests, HTTP ≥400 responses, horizontal overflow (`scrollWidth > clientWidth`) with offending elements, basic accessibility (form labels, image alt, accessible name on buttons/links), full-page screenshots, for each viewport. Not a full WCAG audit or pixel-diff visual regression. |
| Load / performance | `LoadTester` thread-pool HTTP client | Measures completed responses, RPS, average/p50/p95/p99/max latency, status distribution and transport errors. Loopback numbers are machine-specific. Duration mode supported. |
| Quality Gate | `QualityGate.evaluate` | Required checks and blocking findings produce `PASS` / `FAIL` / `INCOMPLETE`. |

## TestDataManager safety contract

1. Refuses to start if `NEUROFORGE_ENV` is `production`/`prod` or the target path looks production-like.
2. Generates or validates a run id; creates a new disposable file `testdata-<run_id>.sqlite` (unique per run) in the given base directory; applying optional schema SQL.
3. Validates every SQL table/column identifier; inserts/updates record rows in a manifest with the run id, timestamp and operation.
4. `fetch_persisted` / `verify_persisted` open a fresh connection to read back state.
5. `transaction()` wraps `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK`.
6. `cleanup()` closes the connection, deletes manifest rows by primary key from the disposable DB, verifies the file is gone, removes the DB + `-journal`/`-wal`/`-shm` sidecars, and writes the cleanup report into the manifest. Idempotent.
7. Context manager `__exit__` always calls cleanup, even after exceptions.

Scope: cleanup deletes the test database created for that run only. It never touches `examples/`/production databases; multiple managers can run concurrently in the same base directory because each file is run-specific.

## Quality Gate semantics

`QualityGate.evaluate(evidence, findings, require_tests=True, require_browser=False, require_database=False, require_static=False)`:

| Condition | Result |
|---|---|
| Any evidence has status `failed` | `FAIL` (check "no failing evidence") |
| Required tests requested and at least one test-like evidence passed, none failed | check passes |
| Test-like evidence exists and all failed | `FAIL` |
| No test-like evidence and tests required | `INCOMPLETE` — "tests executed and passed" is `not_run` |
| `require_browser` / `require_database`, no passed evidence of that kind | `INCOMPLETE` (or `BLOCKED` if evidence reported blocked → still incomplete overall) |
| Lint evidence only cannot satisfy the test requirement | tests still `INCOMPLETE` |
| Any finding with `blocks_completion=true`, or high/critical finding | `FAIL` (blocking check) |
| All required checks pass | `PASS` |

`QualityGate.render` outputs a Markdown table with required flag, status and reason for every check. `neuroforge verify` saves evidence+findings+gate to `.neuroforge/evidence/<label>-<id>.json` and exits 0 only on `PASS`.

## Browser audit details (`testing.browser`)

- Default viewports: desktop 1440×900, laptop 1024×768, tablet 768×1024, mobile 390×844, small 320×640.
- Launch tries bundled Playwright browser; for Chromium falls back to installed Chrome then Edge channels (useful when playwright package/browser revisions differ).
- `BrowserSession` collects the same error streams during user flows, provides `goto/fill/select/click/text/wait_for_selector/wait_for_text/screenshot/evaluate` and builds `Evidence`.
- A viewport fails if any console error, page error, failed request, HTTP ≥400 resource (excluding favicon) or overflow occurs.
- Basic a11y issues are reported as low-severity findings without failing the viewport; they do not constitute an accessibility certification.

## API variation details (`testing.api`)

`FieldSpec(name, type, required, min, max, min_length, max_length, format, enum, unicode_ok)` generates deterministic cases:

- `valid_payload`, `empty_object`, `malformed_json`
- for required fields: `missing_<field>`
- every field: `null_<field>` and type-appropriate wrong type
- strings: `empty_<field>`, `oversized_<field>` (above max+200 chars), bad enum, bad format (email/date/uuid/phone), Unicode-within-max `unicode_<field>` (unless `unicode_ok=False` for keys/codes)
- integers/numbers: min-1 / max+1 boundary cases, bad enum, wrong type

The probe counts a case as passed if a valid case returns an expected 2xx/3xx status, or an invalid case returns 4xx. 2xx acceptance of invalid input and 5xx server errors are failures with explicit actuals. Network errors are failed evidence with `http_status=None`.

## Security scanner rules (v0.1.0)

- Secrets: private key blocks, AWS access key ids, GitHub PAT, Slack tokens, Stripe live secret keys, generic hard-coded credential assignments ≥12 chars with placeholder filtering.
- Static: `yaml.load(` without Loader, SQL built with f-string/%/+, `subprocess` with `shell=True`, dynamic `eval`/`exec`, `pickle.load(s)`, Django debug true, wildcard `ALLOWED_HOSTS`, JS `.innerHTML =`, `dangerouslySetInnerHTML`, `document.write`.
- Headers baseline (`SecurityHeaders.assess`): CSP, X-Content-Type-Options nosniff, Referrer-Policy, frame protection (X-Frame-Options or CSP frame-ancestors), HSTS when HTTPS. Advisory helper, not wired as a blocking gate check.
- Limitations: regex/heuristic only; no taint analysis, no dependency CVE database, no ZAP/DAST.

## Test inventory (v0.1.0)

| Suite | Tests |
|---|---|
| `tests/test_core.py` — modes, permissions, policy, config, context | 39 |
| `tests/test_memory.py` — ADRs, supersession, contradictions, staleness, failures, sessions | 8 |
| `tests/test_codebase.py` — analyzers, incremental index, graph, architecture, impact, root cause | 15 |
| `tests/test_product.py` — packs, detection, implicit requirements, lifecycles, coverage | 22 |
| `tests/test_knowledge.py` — BM25, sources, technology, radar, RSS/Atom, collection, dedupe, offline | 12 |
| `tests/test_testing.py` — test data, runner, API probe, scanners, load, quality gate | 19 |
| `tests/test_browser.py` — real browser audits (pass/fail/blocked) and UI→DB→cancel flow | 5 |
| `tests/test_agents.py` — roles, self-correction, independent review in real git repos | 8 |
| `tests/test_deployment.py` — capacity math/confidence, readiness, roadmap | 6 |
| `tests/test_orchestrator_cli.py` — read-only guarantees, full/debug plans, real CLI JSON, live verify | 10 |
| `tests/test_benchmark.py` — built-in naive-vs-NeuroForge benchmarks | 2 |
| **Root tests total** | **146** |
| `examples/demo_store/tests` — business/DB/concurrency + real HTTP | **23** |
| OpenCode plugin Node tests (`node --test`) | **8** |

Latest v0.1 run: `146 passed` (~117 s), `23 passed` (~4 s), Node `8/8 pass`.

## v0.2.0 test inventory

| Suite | Tests | Coverage highlights |
|---|---:|---|
| Existing suites (core, memory, codebase, product, knowledge, testing, browser, agents, deployment, CLI, benchmark) | 146 | Unchanged behaviour regressions; test_orchestrator_cli now reads version dynamically |
| `tests/test_llm.py` | 17 | Loopback HTTP OpenAI-compatible/Anthropic/Gemini protocol, SSE streaming, tools, structured JSON, 429/503 retries/exhaustion, secret scrubbing, pricing, schema/permissions, orchestrator tool loop/Report safety/cost/trace |
| `tests/test_treesitter.py` | 5 | JS/TS/TSX/Dart AST extraction, NestJS/Next routes/API calls, syntax-error tolerance + regex fallback, cross-language `api_contract` edges, ESM `.js`→`.ts` |
| `tests/test_deployment_cost.py` | 7 | Price catalog validation/template, cost tiers/math/provenance/partial/currency mismatch, strategy proportionality, runbook grounded/unexecuted/gaps, extended capacity saturation, orchestrator+CLI |
| `tests/test_testing_advanced.py` | 10 | PostgreSQL DSN safety/fake-driver isolation/teardown/failed cleanup, Testcontainers fake/blocked, OpenAPI contract live valid/invalid/schema/auth-block, ZAP fake script/blocked, Schemathesis mocked/blocked, OSV inventory/online/failed lookup, CLI `deps`/`contract` |
| `tests/test_research_enhanced.py` | 6 | ETag/Last-Modified cache & freshness, force, retries/backoff, rate-limit sleep, invalid/disabled/DOCTYPE feeds, actionable insights/watch views, stack source selection, expanded source trust, plan `auto_research` + cache + failure degradation |
| `tests/test_llm_benchmark.py` | 6 | 16 task categories/ids, every task fails untouched & passes oracle, strong vs lazy scripted/metrics/cost/secret scrub, real subprocess runner minimal env/usage, config rejection, CLI eval |
| `tests/test_mcp.py` | 3 | initialize/list/call/error handling, real CLI invoke tools + verify, real subprocess stdio roundtrip |
| **Root tests total (v0.2.0)** | **200** | `pytest -q tests` |
| `examples/demo_store/tests` | **23** | real SQLite + HTTP |
| OpenCode plugin Node tests (`tools.test.mjs` 8 + `plugin.test.mjs` 4) | **12** | CLI-backed tools + dependency-free V2 entry/tool registration |
| Live OpenCode host check (`scripts/live_opencode_plugin_check.py`) | 8 scenarios / 30 checks | OpenCode v2.6.5, isolated config + local mock model; evidence committed |

Final v0.2.0 local run (Windows, Python 3.13.3, 2026-12-20): **200 passed** in 226.62 s; demo store **23 passed** in 4.31 s; Node plugin **12/12**; ruff clean on `src tests examples scripts`; live OpenCode check **8/8 scenarios / 30/30 checks**. No real paid LLM provider, live PostgreSQL/Testcontainers, real ZAP/Schemathesis or real-model A/B run was executed.

## v0.2.0 additions

- **PostgreSQL/Testcontainers adapter** (`testing.postgres`): schema-per-run isolation, production-name/remote-host/`NEUROFORGE_ENV=production` refusal, password-masked DSNs, verified `DROP SCHEMA` + absence check even on exceptions. Tested with an injected fake driver; live PostgreSQL/Testcontainers were not run because psycopg/Docker daemon/PostgreSQL server were unavailable. The adapter reports `DatabaseAdapterUnavailable` or BLOCKED rather than success.
- **OpenAPI 3 contract testing** (`testing.contract`): local `$ref` resolver (refuses remote refs), lint of path vars/responses/request schemas, deterministic valid + invalid request generation, independent response schema validation, security-required operations reported BLOCKED unless auth headers are explicitly supplied. Tested against a real loopback API server. CLI `contract --url ... --authorized` requires explicit authorization; production safety for active scans enforced by adapters.
- **ZAP/Schemathesis adapters** (`testing.adapters`): return BLOCKED when binaries absent; require `authorized=True`, non-production environment and local URL unless remote explicitly allowed; mocked/fake-script execution tests parse reports and fail on missing reports/high alerts. Real ZAP/Schemathesis binaries were not installed.
- **Dependency inventory + OSV scanner** (`testing.dependencies`, CLI `deps`): requirements*.txt/pyproject.toml/package.json/package-lock.json/pubspec.yaml parsing; offline is inventory only with no vulnerability claim; `--online` query batch tested against a loopback OSV mock for findings, failure=unknown and unpinned-range notes.

## Honest gaps

- Real PostgreSQL/Testcontainers/Docker/ZAP/Schemathesis executions are not covered by automated tests in this environment; adapters are designed to fail safe.
- No Hypothesis property tests, MySQL adapter, full axe-core accessibility audit, or physical-device tests.
- Browser tests run headless Chromium for flows; WebKit/Firefox were verified in the live multi-engine audit but not in every automated flow test.
- No cross-browser visual diff and no real load test beyond modest loopback runs.
