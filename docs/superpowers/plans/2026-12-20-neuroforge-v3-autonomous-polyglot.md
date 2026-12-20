# NeuroForge v3 Autonomous Polyglot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkboxes.

**Goal:** Evolve NeuroForge 0.2 into an evidence-driven, persistent, language-independent autonomous engineering system while preserving all existing commands and tests.

**Architecture:** Add four cohesive layers around the existing deterministic engines: (1) `universal/` discovers weighted source languages, frameworks, toolchains, explicit capability levels, and pluggable adapters; (2) `testing/providers.py` turns adapter-declared native checks into a dependency-aware dynamic Quality Gate; (3) `repair/` owns semantic, transactional repair providers with rollback; (4) `mission/` persists a strict state machine and live task graph, and chooses actions from evidence. Existing `NeuroForge`, CLI, MCP and OpenCode plugin remain compatible entry points.

**Tech Stack:** Python 3.11+, standard library, PyYAML, existing Typer/Rich CLI, pytest, optional native tools discovered (never auto-installed).

**Spec:** User-supplied v3.0 missions `pasted-text.txt` (Autonomous Engineering Intelligence) and `pasted-text-2.txt` (Universal Polyglot Architecture), 2026-12-20.

## Global Constraints

- Exactly three modes: `report`, `debug`, `full_engineering`; full engineering is the default for ordinary requests.
- Report Mode never edits project source or runs mutating commands.
- No paid LLM is required; deterministic providers are the baseline, LLM hooks stay optional.
- Never convert unresolved, blocked, or unexecuted required checks into PASS.
- Never auto-install ecosystem tools or execute a project-supplied adapter as code.
- High-impact actions (deploy, push, deletion, secrets, production, irreversible migrations, major upgrades) require approval and are never auto-executed.
- No false capability claims: every adapter declares explicit recognized/parsed/indexed/semantic/native-test/repair levels.

## Review Focus

- Malformed manifests, BOM files, unknown extensions and mixed-language repositories must degrade gracefully and never crash discovery.
- Resume must reload repository fingerprint and insert a fresh discovery step instead of replaying stale mutations.
- Repair rollback must restore exact bytes if targeted/broader validation fails, and must never touch protected files.
- Required native checks that are missing or blocked must yield BLOCKED/NEEDS_EXTERNAL_VERIFICATION, never PASS.
- A parser/plugin failure must be isolated to that adapter and recorded as reduced coverage.

## Task 1: Universal discovery and adapter registry

**Files:** `src/neuroforge/universal/{__init__,models,registry,discovery,plugins,dependencies}.py`, `src/neuroforge/universal/adapters/{__init__,base,builtins}.py`; tests `tests/test_universal.py`.

- [ ] Define `SupportLevel`, `AdapterCapabilities`, `LanguageSpec`, `FrameworkEvidence`, `ToolCandidate`, `TechnologyInventory`, `ProjectComponent`.
- [ ] Register built-in languages and frameworks with evidence and explicit conservative support levels; include lazy adapter loading.
- [ ] Implement weighted classification of source/config/docs/generated/vendor/test/infra/assets/binary and per-component polyglot detection.
- [ ] Implement isolated third-party adapter registry with metadata validation, explicit opt-in loading and no implicit project code execution.
- [ ] Add nested requirement traversal with cycle detection, constraints, installed-vs-declared inspection and conflicts.
- [ ] Test polyglot detection, BOM, unknown files, missing tools, malformed manifests, plugin isolation and nested dependency cycles.

## Task 2: Dynamic Quality Gate and test intelligence

**Files:** `src/neuroforge/testing/{providers,test_planning}.py`; modify `testing/adapters.py`; tests `tests/test_dynamic_quality.py`.

- [ ] Define `CheckSpec`, `CheckResult`, `QualityCheckProvider` and `DynamicQualityGate` with dependency ordering, safe parallelism, timeouts, retries, classification and recommendations.
- [ ] Build check discovery providers for Python/Django, JS/TS, Dart/Flutter and toolchain adapters (Go, Rust, Java/Kotlin, C/C++, C#, PHP, Ruby, Swift, SQL, Solidity/GDScript).
- [ ] Preserve five statuses: PASS, FAIL, BLOCKED, NOT_RUN, NEEDS_EXTERNAL_VERIFICATION; required incomplete checks block PASS.
- [ ] Implement deterministic test-need discovery from models, routes, forms, permissions, business rules and user journeys with priority/rationale.
- [ ] Test missing tools, failed required/optional checks, dependency ordering, custom checks and no-false-PASS behavior.

## Task 3: Transparent transactional repair engine

**Files:** `src/neuroforge/repair/{__init__,models,engine,providers}.py`, `src/neuroforge/repair/providers/*` (small focused modules if needed); tests `tests/test_repair_engine.py`.

- [ ] Snapshot target bytes/hashes; permissions gate; protect `.env`, keys, migrations and user untracked work outside targets.
- [ ] Providers: UTF-8 BOM repair, semantic Python unused-import cleanup via AST/Ruff, safe dependency pin update when fixed version is same-major and known, manifest JSON formatting repair. Each reports confidence, risk, alternatives and evidence.
- [ ] Validation pipeline: targeted check, broader check, deterministic independent diff review; rollback exact bytes on failure; bounded attempts.
- [ ] Test successful repairs, failed validation rollback, protected paths, unsupported defects reported honestly.

## Task 4: Persistent mission orchestrator

**Files:** `src/neuroforge/mission/{__init__,states,models,store,workflows,engine}.py`; tests `tests/test_mission.py`.

- [ ] Implement strict 13-state transition table and invalid-transition rejection.
- [ ] Implement task graph add/revise/remove/ready/topological with dependencies/priority/risk/evidence/outcomes.
- [ ] Implement atomic JSON persistence and JSONL events under `.neuroforge/missions/<id>/`; resume refreshes fingerprint and injects discovery.
- [ ] Classify ordinary requests into workflows: inspect, fix/repair, improve, production-ready, build missing, performance, review, make-it-work, general.
- [ ] Implement budget-bounded evidence-driven loop integrating discovery, dynamic gate, repair, review, self-correction dedup, final verdict, Report Mode read-only.
- [ ] Test report immutability, full engineering repair end-to-end, debug scope, resume after simulated interruption, blocked and failed outcomes.

## Task 5: CLI and integration surface

**Files:** modify `src/neuroforge/cli.py`, `src/neuroforge/orchestrator.py`, `src/neuroforge/mcp.py`, plugin `integrations/opencode/neuroforge-plugin/index.js` and tests as needed.

- [ ] `neuroforge inspect`, `neuroforge repair`, `neuroforge improve`, `neuroforge resume`, `neuroforge mission-status`, and `neuroforge verify --auto-discover`.
- [ ] Expose mission tools in plugin/MCP without hiding existing tools; JSON outputs bounded and machine-readable.
- [ ] Preserve existing function signatures and backward-compatible behavior.

## Task 5b: Official L1-L5 maturity and engineering identity (extension)

**Files:** `src/neuroforge/universal/maturity.py`, `src/neuroforge/universal/conformance.py`, `src/neuroforge/identity/{__init__,policy,reporting}.py`; tests `tests/test_maturity_identity.py`.

- [ ] Make L1 Recognition, L2 Parsing, L3 Semantic Intelligence, L4 Native Engineering Execution and L5 Autonomous Engineering the official maturity scale with statuses SUPPORTED/PARTIAL/BLOCKED/NOT_SUPPORTED/NOT_RUN per capability.
- [ ] Build per-adapter conformance suites/fixtures with evidence, tool versions and tested versions; only claim a level when checks pass.
- [ ] Encode engineering identity as deterministic decision policy, evidence ledger (fact/inference/recommendation), permission boundaries and report structure; challenge unsound shortcuts such as disabling checks or weakening assertions.
- [ ] Use the identity/policy in mission planning, repair acceptance and CLI/report rendering consistently across providers.

## Task 6: Fixtures, verification, reports

**Files:** `examples/polyglot_fixtures/`, `examples/autonomous_fixtures/`, tests `tests/test_fixtures_v3.py`; docs and generated reports.

- [ ] Representative fixtures for required ecosystems and polyglot repository; explicit support-level assertions.
- [ ] Autonomous fixtures: Django lint, broken test, vulnerable dependency pin, nested requirements, BOM, browser failure (static/response fixture or Playwright), performance (N+1 static), accessibility (HTML), business rule defect.
- [ ] Run full test suite, ruff, build, CLI smoke and OpenCode/MCP checks. Independent review of final diff.
- [ ] Generate `.neuroforge/reports/UNIVERSAL_POLYGLOT_SUPPORT_REPORT.md`, autonomous implementation report with actual evidence, tested vs untested.
