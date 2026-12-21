# Architecture

## AI-First, NeuroForge-Assisted (v0.4.1 governing contract)

The AI is the engineering lead; NeuroForge is an optional, model-independent assistance and oversight layer. `assist/sovereignty.py` defines `COGNITIVE_SOVEREIGNTY`, the authority map, safety boundaries and anti-patterns. `assist/consistency.py` implements `RESULT_CONSISTENCY_AND_COVERAGE_REVIEW` to flag suspicious zero/incomplete tool results as advisory reminders with evidence. DEO plans and task graphs are advisory (`decision_authority="AI"`, `task_graph_advisory=True`) and the AI can add tasks, revise plans, reject/challenge suggestions and reconcile independent host actions in mission evidence. Reports are two-level (Level A executive plain-language; Level B engineering evidence) with explicit confirmed/risk/hypothesis/opportunity/decision categories. See [AI_FIRST_ARCHITECTURE.md](AI_FIRST_ARCHITECTURE.md) for the full contract, [AI_FIRST_ARCHITECTURE_AUDIT.md](AI_FIRST_ARCHITECTURE_AUDIT.md) for root causes and evidence, and [AI_FIRST_ARCHITECTURE_TRANSFORMATION_REPORT.md](AI_FIRST_ARCHITECTURE_TRANSFORMATION_REPORT.md) for the verified release.

The deterministic engines below remain unchanged in capability and operate as optional assistance when the AI chooses them; native host tools (filesystem, shell, browser, tests) remain independent and are never gated by NeuroForge.

## Overall shape

NeuroForge is a modular Python package (`src/neuroforge`) with a thin Typer CLI (`cli.py`), an orchestration facade (`orchestrator.py`) and independent engines under `core/`, `intelligence/`, `product/`, `knowledge/`, `memory/`, `testing/`, `deployment/`, `agents/` and `benchmark/`. Every engine is importable and testable without a CLI, database server or LLM.

```mermaid
flowchart TB
    CLI[cli.py / Python API / OpenCode plugin] --> NF[NeuroForge orchestrator]
    NF --> CFG[core.config + permissions]
    NF --> IDX[intelligence.codebase<br/>SQLite incremental index]
    IDX --> AN[analyzers: Python AST · JS/TS · Dart · generic]
    IDX --> GR[intelligence.graph + architecture + impact]
    NF --> PROD[product: domain detection · requirements · lifecycle]
    NF --> KNOW[knowledge: BM25 retrieval · sources · technology · research]
    NF --> MEM[memory.store: ADRs · failures · sessions]
    NF --> PLAN[core.planner + context]
    NF --> VER[testing: runner · testdata · api · browser · security · load]
    VER --> GATE[testing.quality_gate]
    NF --> REV[agents.review + self_correct]
    NF --> BENCH[benchmark.harness + tasks]
    NF --> DEP[deployment.capacity]
```

## Data flow of `NeuroForge.plan(request, mode=None, run_tests=False, ...)`

1. `classify_intent(request, explicit_mode)` → `IntentDecision(mode, confidence, signals, explicit)`. Explicit read-only instructions override everything. Unknown mode raises.
2. `PermissionManager(read_only=(mode == REPORT))` is created; `read.project` and `write.memory` are required. In Report Mode source writes, command execution, test DB and browser actions are denied.
3. `CodebaseIndex.build()` performs an incremental scan (SHA-256 per file; re-analyse only changed files; remove deleted ones; resolve imports; add Django `include()` edges). Parse errors are kept in the index, never hidden.
4. `ArchitectureDetector.detect()` derives stack/evidence; `index.overview()` summarises counts; `index.codebase_terms()` collects identifiers for product signal checks.
5. `DomainDetector` scores bilingual domain packs against the request (higher weight) and codebase hints. `ProductIntelligence.analyze()` merges requirements, lifecycles, journeys, scenarios; `CompletenessReview.run()` computes signal-based coverage.
6. `ImpactAnalyzer(index).analyze(relevant_files)` computes reverse-dependency blast radius for the request's most relevant files. If it fails, the error is traced and planning continues without impact data.
7. `KnowledgeEngine.search(request + essential titles)` retrieves top cited chunks; `ProjectMemory.search(request)` retrieves relevant past decisions/failures.
8. `StrategicPlanner.create_blueprint(...)` produces a living `Blueprint` with mode-specific steps, discovered scope (Categories A/B/C), product-decision ideas (D), business rules, risks, tests, acceptance criteria, rollback and open questions.
9. `ContextManager.build(...)` packs task → blueprint → affected symbol outlines → requirements → knowledge → architecture → memory inside `max_context_chars`, dropping low-priority sections first.
10. Optionally (`run_tests=True`, non-Report): configured test/lint commands execute via `CommandTestRunner`; failures become blocking findings; `QualityGate.evaluate(...)` runs (`PASS`/`FAIL`/`INCOMPLETE`). Report Mode never executes commands. For non-Report runs with no evidence, the gate is `INCOMPLETE` by design.
11. The plan is saved to `.neuroforge/plans/<task-id>.md`, session JSON + handover Markdown are written, state updated, trace JSONL completed. `RunResult` contains everything and renders through `reporting.render_plan_markdown`.

`verify()` follows the same evidence/gate model: it executes tests/lint, runs the static/secret scan, optionally audits a live URL with Playwright, saves evidence JSON under `.neuroforge/evidence/`, and returns a gate; CLI exit code is 0 only for `PASS`.

## Key contracts

- **`ExecutionMode`**: `report`, `debug`, `full_engineering`. No normal mode exists in the enum.
- **`Evidence`**: `kind` (`command`, `db`, `api`, `browser`, `e2e`, `static`, `load`), `name`, `status` (`passed`, `failed`, `skipped`, `blocked`, `not_run`, `not_applicable`), `expected`, `actual`, `input_data`, `details`, `artifacts`, `source_files`, timings.
- **`Finding`**: `title`, `severity` (`critical`/`high`/`medium`/`low`/`info`), `category`, `message`, `evidence`, `file`, `line`, `blocks_completion`.
- **`Blueprint`**: mutable-with-revision plan; `revise(**changes)` increments `revision` and `updated_at`.
- **`GateResult`**: `status` (`PASS`/`FAIL`/`INCOMPLETE`), list of `GateCheck(name, status, reason, required)`, summary.
- **`RunResult`**: request, project, mode, intent, sections, blueprint, evidence, findings, gate, memory updates, trace events.

All models serialise to JSON-safe primitives (`core.models.to_primitive`).

## Storage

| Path | Content |
|---|---|
| `<project>/.neuroforge/config.json` | Safe defaults; unknown keys are rejected; secrets are never stored. |
| `<project>/.neuroforge/index.sqlite` | Tables `files(path, language, size, sha256, analysis JSON)`, `edges(src, dst, kind)`, `meta`. |
| `<project>/.neuroforge/memory/...` | ADR JSON + Markdown, failures, sessions, state, architecture, benchmarks. |
| `<project>/.neuroforge/traces/<run-id>.jsonl` | One JSON event per line with `time`, `run_id`, `kind`, payload. |
| `<project>/.neuroforge/evidence/` | Verification evidence JSON and optional screenshots. |
| `~/.neuroforge/research/` (or `NEUROFORGE_HOME`) | Global research archive: `items/`, `categories/`, `archive/`, `latest.md`, `runs/`, `techniques/`. |

## Security boundaries

- `PermissionManager` centralises risk categories and approvals. High/critical actions are never auto-granted; unknown actions default to approval required.
- `Subprocess` calls use argument arrays with `shell=False` (`CommandTestRunner`, `IndependentReviewer` git calls, plugin `spawnSync`).
- `TestDataManager` creates only a new disposable SQLite file, refuses production-looking environments/paths, validates identifiers, scopes cleanup to its own run, and closes/removes the database even when a test raises.
- Path helpers (`workspace.ensure_within`) prevent path escapes where used; the analyzer never imports or executes project code.
- Network research requires explicit `--online` and config permission; the research parser uses stdlib `xml.etree.ElementTree` without external entity expansion and stores only `http(s)` links.
- Review blocks `.env`/protected-file changes and high-signal deferral language, and reports high/critical secret/static findings.

## Extension points

| To add… | Do this |
|---|---|
| A language analyzer | Implement `analyze(text, path) -> FileAnalysis` in `intelligence/analyzers/`, register extension(s) in `registry.py`, add tests. |
| A domain pack | Add `src/neuroforge/product/packs/<id>.yaml` following existing schema; pack loading validates required fields and duplicate ids on load. |
| A corpus source | Add a Markdown file with frontmatter (`title`, `url`, `publisher`, `category`) under `knowledge/corpus/`. |
| A research feed | Add an entry in `knowledge/feeds.yaml` or pass a custom file with `--feeds`. |
| A new gate requirement | Add evidence of the relevant `kind`, then extend `QualityGate.evaluate` with an explicit required check and tests. |

## v0.2.0 architecture additions

```mermaid
flowchart LR
    U[User request / OpenCode / MCP] --> NF[NeuroForge deterministic plan]
    NF -->|budgeted evidence context| LLM[Optional LLM provider layer<br/>OpenAI-compatible / local / Anthropic / Gemini]
    LLM -->|tool calls: schema + permission checked| TR[Tool registry<br/>read / impact / memory / configured tests]
    TR --> NF
    LLM --> SUM[Structured summary + trace + llm_runs record]
    NF --> TSI[Tree-sitter analyzers + api_contract edges]
    NF --> DEP[Capacity / cost / strategy / runbook]
    NF --> RES[Research cache + insights + watch views]
    OPEN[OpenCode V2 plugin: direct tools] --> CLI[neuroforge CLI --json]
    MCP[MCP stdio server: 8 tools] --> CLI
    CLI --> NF
    EVAL[Eval harness: 16 isolated tasks] --> CHECKS[Independent hidden acceptance]
```

- LLM providers are optional and never replace deterministic parsing, indexing, permissions, verification or the quality gate.
- OpenCode plugin (`integrations/opencode/neuroforge-plugin`) and MCP (`src/neuroforge/mcp.py`) are thin CLI clients; they share the same JSON tool schemas and permission boundaries.
- Cost/runbooks/strategy consume explicit user data and static project evidence; research archive lives globally under `NEUROFORGE_HOME`.

## Concurrency & limits

- The codebase index is a single-process SQLite database; incremental builds are deterministic. Very large repositories are capped by `max_index_files` (20,000) and `max_file_bytes` (800 KB).
- Browser audits and flows are synchronous Playwright sessions; missing browsers produce `BLOCKED` evidence, never a pass. Chromium launch falls back to installed Chrome/Edge channels if the bundled browser revision is unavailable.
- Load tester is a thread-pool HTTP client intended for local/isolated targets with modest load, not a distributed load platform.
