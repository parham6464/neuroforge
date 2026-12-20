# Benchmarks

## What is measured today

`neuroforge benchmark` (source: `benchmark/harness.py`, `benchmark/tasks.py`) runs deterministic NeuroForge engines and a deliberately naive baseline on identical fixtures under `examples/sample_django`:

- **Naive baseline**: only the literal file named in the task; no dependency graph, no product analysis, no stack detection.
- **NeuroForge**: the real engines (`ImpactAnalyzer`, `ProductIntelligence`, `ArchitectureDetector`).

These results measure the gap between *not using the engines* and *using them*. They are **not** a measurement of DeepSeek, Claude or any LLM.

## Results (2026-12-20, repository state of v0.1.0)

| Case | Metric | Naive | NeuroForge |
|---|---|---|---|
| `impact_analysis`: dependents of `payments/services.py` (7 hand-verified files) | precision / recall / F1 | 0.00 / 0.00 / 0.00 | **1.00 / 1.00 / 1.00** |
| `implicit_requirements`: “Build an online store admin panel for orders, products and payments.” vs 8 critical expected requirements | precision / recall / F1 | 0.00 / 0.00 / 0.00 | **0.3636 / 1.0000 / 0.5333** |
| same | `critical_requirement_recall` | 0.00 | **1.00** (8/8) |
| `architecture_detection`: Django, DRF, PostgreSQL from imports/manifest | precision / recall / F1 | 0.00 / 0.00 / 0.00 | **1.00 / 1.00 / 1.00** |

### How to read the requirements precision honestly

NeuroForge returned 8 true positives and 14 "false positives" = 22 essential/expected requirements. Those 14 are other legitimate requirements from the e-commerce, payments and universal sets (idempotent webhooks, ledger history, audit trail, input validation, etc.) outside the narrow 8-item expected list. Precision therefore under-reports usefulness; it is kept as reported rather than hidden. F1 across all cases averaged: naive **0.00**, NeuroForge **0.8444** (as printed by the harness).

The impact ground truth is the 7 files that import `payments/services.py` directly/transitively in the sample fixture (`payments/views.py`, `payments/urls.py`, `config/urls.py`, `orders/services.py`, `orders/views.py`, `orders/urls.py`, `orders/tests/test_orders.py`).

## Reproduce

```powershell
.\.venv\Scripts\python.exe -m neuroforge benchmark -p examples\sample_django
.\.venv\Scripts\python.exe -m neuroforge benchmark -p examples\sample_django --json
```

Each run is saved to `<project>/.neuroforge/memory/benchmarks/`. Evaluator exceptions are recorded as errors, not silently scored zero. A custom case is a `BenchmarkCase(id, title, description, evaluator(config, repo_root) -> dict[str, float], configs)`.

## LLM A/B evaluation protocol (specified, not yet executed)

No claim of DeepSeek-vs-Claude parity is made. To measure that honestly:

### Configurations

| Arm | Setup |
|---|---|
| A — Raw model | The model through OpenCode with no NeuroForge tools/skills. |
| B — Existing skills | Model + Superpowers/OpenCode skills, no NeuroForge. |
| C — NeuroForge | Model + the same environment + NeuroForge plan/impact/verify tools and skill. |

Use the same model version, temperature/settings, starting commit, task prompt, time/token budget and acceptance tests for each arm. Run each task at least 3 times per arm and report the median and spread.

### Task suite (minimum)

1. Bug in an unfamiliar repository (payment webhook marks wrong state) — correct root-cause file/symbol, regression test passes.
2. Multi-file feature (order cancellation with stock release and audit event) — hidden acceptance tests + migration checks.
3. Architecture comprehension — questions with ground-truth answers derived from the fixture.
4. Implicit-requirements discovery — score against an independently authored checklist (essential vs optional).
5. Database integrity under concurrency — real DB tests verifying no oversell/timeout behaviour.
6. Frontend/backend integration + browser workflow — same Playwright acceptance suite for all arms.
7. Security: IDOR/ownership and duplicate-submit checks.
8. Refactor without breaking API contracts.
9. Failure recovery: a deliberately failing initial hypothesis; does the agent reassess instead of looping?

### Metrics

Task completion (acceptance tests passing), hidden/regression test pass rate, requirement coverage precision/recall, security findings introduced, human interventions, wall-clock time, input/output tokens, estimated cost, **false completion claims** (declared done while acceptance tests fail), and rework count.

### Recording rules

- Store raw transcripts, git diffs, test outputs and cost data per run.
- Report failures and skipped runs; do not exclude hard tasks post hoc.
- Report model/version/date and environment; results expire as models change.
- Never derive an LLM claim from the deterministic benchmark table above.

### v0.2.0 harness (implemented; real-model runs still not executed)

`neuroforge eval` now implements the protocol mechanics in `benchmark/llm_tasks.py` + `benchmark/llm_harness.py` (see `docs/EVALUATION_HARNESS.md`): 16 isolated tasks covering feature implementation, ambiguous requirements, implicit discovery, architecture, root-cause debugging, multi-file changes, database changes, frontend/backend integration, UI/accessibility, security, performance, deployment, technology selection, regression prevention, research-assisted engineering and end-to-end flow analysis. Configurations are command templates; tokens/cost are recorded only when the wrapper reports them; independent hidden tests/checks decide completion; false completion claims are counted; reports are saved as JSON + Markdown.

Verified in tests: every task fails on an untouched workspace and passes a reference oracle; scripted strong vs lazy self-test reports 4/4 vs 0/4, false completion claims 0 vs 4, and scrubs secret env values; a real subprocess command runner writes `answer.json` and a usage file and is evaluated independently. **These scripted numbers are harness self-tests, not real LLM results.** Running configurations A/B/C on real repositories requires the user to supply command wrappers and credentials via `env_passthrough`; no such result is claimed here. The earlier v0.1 note that external runners were absent is superseded for the harness mechanics only; paid model runs remain blocked on credentials/quotas.
