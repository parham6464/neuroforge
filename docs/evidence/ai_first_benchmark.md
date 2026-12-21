# AI-First Autonomy Benchmark

- **Method:** deterministic scripted host agent on isolated temporary fixture; repeated identical runs
- **Runs:** 3
- **Measured improvement on this fixture:** yes

| Metric | A: native host tools | B: same host + NeuroForge |
|---|---|---|
| Defects discovered | 1.0 | 4.0 |
| False positives | 0.0 | 0.0 |
| Missed planted issues | 3.0 | 0.0 |
| Investigation completeness (%) | 25.0 | 100.0 |
| Root-cause quality (%) | 100.0 | 100.0 |
| Repair quality (%) | 100.0 | 100.0 |
| Regression rate (%) | 0.0 | 0.0 |
| Evidence quality (%) | 25.0 | 100.0 |
| Human readability (%) | 20.0 | 100.0 |
| Unnecessary user questions | 0.0 | 0.0 |
| Failed-tool recovery (%) | 100.0 | 100.0 |
| Alternative methods discovered | 1.0 | 2.0 |

## Discovered issue IDs
- A: wrong_arithmetic_operator
- B: offline_dependency_advisory, unresolved_nested_requirement, weak_test_coverage, wrong_arithmetic_operator

## Human-experience quality
- A: `not_applicable` — The benchmark fixture is a Python library with no rendered UI; HPEI is not applicable and no human experience claim is made.
- B: `not_applicable` — The benchmark fixture is a Python library with no rendered UI; HPEI is not applicable and no human experience claim is made.

## Limitations and not-run items
- This is a deterministic scripted-agent benchmark, not a live LLM comparison; results show the fixture's measurable assistance value and do not prove general model performance.
- Arm A is intentionally a simple native script that reads the failing test and repairs it; a stronger native agent could inspect more files independently.
- No paid model or multi-model live run was executed; real-LLM arms remain NOT_RUN.
- The fixture is a small Python project; no browser, database server or production workload is exercised.
- Repeated runs are deterministic copies of the same fixture, so variance across model sampling is not measured.
- NOT_RUN: live LLM arm A/B comparison
- NOT_RUN: multi-model provider benchmark
- NOT_RUN: human-usability study with real users

The AI stays the engineering lead in both arms. Arm B only adds optional NeuroForge assistance; it never gates native capability.
