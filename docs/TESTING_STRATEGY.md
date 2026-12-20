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

Latest full run: `146 passed` (~117 s), `23 passed` (~4 s), Node `8/8 pass`. Ruff lint on `src tests examples scripts`: clean.

## Honest gaps

- No PostgreSQL/MySQL test-database adapters, Testcontainers, Schemathesis, Hypothesis property tests, ZAP, or coverage thresholds yet.
- Browser tests run headless Chromium for flows; WebKit/Firefox were verified in the live multi-engine audit but not in every automated flow test.
- No physical-device tests, no cross-browser visual diff, no full accessibility audit.
- No load tests beyond modest local loopback runs.
