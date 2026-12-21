# Handover and progress (v0.4.1)

This file lets another agent or maintainer continue without rediscovering the whole repository. Last updated 2026-12-21.

## Current state (0.4.1 — AI-First, NeuroForge-Assisted)

- **Governing contract:** [AI_FIRST_ARCHITECTURE.md](AI_FIRST_ARCHITECTURE.md) — AI is engineering lead; NeuroForge is optional, model-independent assistance/oversight. Audit: [AI_FIRST_ARCHITECTURE_AUDIT.md](AI_FIRST_ARCHITECTURE_AUDIT.md). Final report: [AI_FIRST_ARCHITECTURE_TRANSFORMATION_REPORT.md](AI_FIRST_ARCHITECTURE_TRANSFORMATION_REPORT.md). Release handover: [RELEASE_HANDOVER.md](RELEASE_HANDOVER.md).
- **New modules:** `assist/sovereignty.py` (`COGNITIVE_SOVEREIGNTY`, host capability honesty, optional catalogue, anti-patterns, `run_optional_assistance`); `assist/consistency.py` (`RESULT_CONSISTENCY_AND_COVERAGE_REVIEW`, result states, blind-spot reminders); `benchmark/ai_first.py` deterministic native-vs-assisted benchmark.
- **Fixed defects:** recursive `-r`/`-c` dependencies and dedupe; class-aware test quality (71 files/498 tests on Fadak); honest zero-test health score; effective-config deployment readiness (`unknown` for env-dependent debug/cookies/hosts); performance noise removal; Python language detection; Report Mode no longer installs capability adapters; generated adapters carry `# ruff: noqa`; `.neuroforge/.gitignore`.
- **AI-first integration:** advisory DEO/Blueprint with alternative strategies; `MissionOrchestrator.add_ai_task`, `revise_ai_plan`, `record_assistance_decision`, `ingest_external_evidence`, `mission_status`; two-level Level A Executive + Level B Engineering reports with 9 explicit categories, concrete actions, completion levels and action provenance; LLM prompt no longer treats NeuroForge pre-analysis as authoritative.
- **New CLI:** `assist [--host-capability name=available|unavailable|unknown]`, `benchmark-ai-first [--runs N]`. Same 14 MCP/OpenCode tool names and compatibility preserved.
- **Tests/docs:** `tests/test_ai_first_v041.py` (33 tests), `docs/evidence/ai_first_benchmark.{json,md}`, version `0.4.1`. Fresh full verification and exact remote status: [RELEASE_HANDOVER.md](RELEASE_HANDOVER.md).

## Historical state (0.4.0 — preserved below)

- Version `0.4.0` (Autonomous Software Engineer); base `0.3.0` was `49f877f`. Its capabilities are preserved as optional assistance under the v0.4.1 AI-first contract above.
- Fresh v0.4 report: [AUTONOMOUS_V4_IMPLEMENTATION_REPORT.md](AUTONOMOUS_V4_IMPLEMENTATION_REPORT.md) — read its implemented vs partial/blocked section before claiming capabilities.
- Core v0.4 additions: `deo/` (always-deep planner used by missions/CLI/MCP/OpenCode), `harness/` (questions, decisions, assumptions, hooks, pause/resume), `debugging/`, `capabilities/`, `domains/`, `markets/`, `deepresearch/`, `frontier/`, `ui/`, `knowledge/global_knowledge.py`, expanded `repair/strategies.py`, `testing/test_intelligence.py`, `testing/performance.py`, `testing/security_workflow.py`, `agents/engineering_roles.py`, `agents/engine.py`, `agents/self_engineering.py`, `llm/capabilities.py`, `intelligence/health.py`, `mission/delivery.py`, `deployment/infrastructure.py`, `benchmark/engineering.py`.
- Interactive missions: ambiguous high-impact decisions pause as `BLOCKED`/`waiting_for_user` with persisted questions. Answer with `neuroforge harness answer <mission> <question> --answer ... --source USER_CLARIFIED|USER_EXPLICIT`, `neuroforge resume <mission> --answer qid=value`, or `--interactive`/`--answers-file`. Clarification answers never authorize restricted operations; authorization requires `USER_EXPLICIT` approve/deny on an authorization question.

## Previous v0.3 state (preserved)

# Handover and progress (v0.3.0)

This file lets another agent or maintainer continue without rediscovering the whole repository. Last updated 2026-12-21.

## Current state

- Version `0.3.0`; package builds sdist + wheel; branch `main`, remote `https://github.com/parham6464/neuroforge.git`.
- Fresh evidence: [AUTONOMOUS_V3_IMPLEMENTATION_REPORT.md](AUTONOMOUS_V3_IMPLEMENTATION_REPORT.md), [UNIVERSAL_POLYGLOT_SUPPORT_REPORT.md](UNIVERSAL_POLYGLOT_SUPPORT_REPORT.md), [polyglot_conformance.json](evidence/polyglot_conformance.json), [opencode_live_validation.md](evidence/opencode_live_validation.md).
- Test commands (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m ruff check src tests examples scripts
.\.venv\Scripts\python.exe -m pytest -o addopts="" -q tests
.\.venv\Scripts\python.exe -m pytest -o addopts="" -q examples\demo_store\tests
cd integrations\opencode\neuroforge-plugin; node --test test\tools.test.mjs test\plugin.test.mjs
.\.venv\Scripts\python.exe scripts\generate_v3_reports.py
.\.venv\Scripts\python.exe scripts\live_opencode_plugin_check.py
```

## Implemented in v0.3.0

1. **Universal polyglot layer (`src/neuroforge/universal/`):**
   - `models.py`: official L1-L5 `SupportLevel` plus status vocabulary `SUPPORTED/PARTIAL/BLOCKED/NOT_SUPPORTED/NOT_RUN`.
   - `registry.py`: 73 language/dialect specs with extension/filename/shebang/content resolution (Objective-C vs MATLAB, Kubernetes/Ansible/Helm).
   - `discovery.py`: weighted polyglot inventory; classifies source/tests/config/docs/generated/vendor/infra/assets/binary; manifest-boundary components; evidence-coupled framework detection; native toolchain candidate availability.
   - `dependencies.py`: recursive requirements with chains/constraints/cycles/conflicts/root-escape protection, plus pyproject/locks/npm/Pub/Go/Cargo/Composer/Gemfile/Maven/Gradle/NuGet. Not a full range resolver; exact conflicts and cycles are reported.
   - `adapters/`: stable `LanguageAdapter` contract, explicit capabilities, 15 lazy built-ins; `plugins.py` validated registry with opt-in entry points (`neuroforge.adapters`), broken plugin isolation, no project auto-loading.
   - `maturity.py` + `conformance.py`: per-capability conformance in temporary fixtures; static declarations never earn L4/L5; native/repair probes record versions/evidence.

2. **Dynamic Quality Gate and test planning (`testing/providers.py`, `testing/test_planning.py`):**
   - Providers discover manifest/script-driven checks for Python/Django, JS/TS, Dart/Flutter, Go, Rust, JVM, C/C++, .NET, PHP, Ruby, Swift, Foundry, Godot, sqlfluff; custom checks from config.
   - Dependency-ordered parallel execution, timeouts/retries, explicit classifications/statuses including `needs_external_verification`; required missing tools/blocked checks never PASS; no checks or only optional checks never PASS.
   - `verify --auto-discover` integrated into existing `NeuroForge.verify`; static scan/browser additional evidence can only lower a PASS.
   - `TestPlanner` proposes behavior-oriented needs (models, APIs, forms, auth, browser, responsive/a11y, security, performance/N+1, business rule regression).

3. **Transactional repair engine (`repair/`):**
   - Models/provider protocol; providers: UTF-8 BOM, Python unused imports via AST/token analysis, same-major advisory dependency pin update (requires verification commands; major upgrades approval-only), valid JSON formatting. Provider category ownership enforced; protected paths/escapes/symlinks refused; `.nfbackup` snapshots; atomic writes; targeted/broader validation; independent diff review; exact rollback; bounded attempts.
   - L5 probe: isolated BOM defect fixture reproduces failing test, repairs, validates targeted `py_compile` + broader `pytest`, reviews diff, passes. Only this defect class is L5-verified.

4. **Autonomous mission orchestrator (`mission/`):**
   - `states.py`: 13 states, explicit transition table, invalid/self transitions raise `InvalidMissionTransition`.
   - `models.py`: live task graph (transactional revisions, dependency checks, cascade removal safe with cycles, priorities/risk/evidence/outcomes) and persisted mission model.
   - `store.py`: atomic `mission.json`, append-only `events.jsonl`, `latest(resumable_only=True)`.
   - `workflows.py`: ordinary short-request routing across three modes and workflow-specific requirements.
   - `engine.py`: discovery → analysis → investigation → planning → implementing/testing/repair/review → verification; dynamic check tasks and repair tasks from real failures; fresh reruns after edits; review checks post-repair drift, diff verdicts and fresh changed-file security; resume refreshes fingerprint/drift/invalidates stale tasks; `build_missing` cannot fake completion; production readiness requires external dependency audit (offline BLOCKED); reports `EngineeringReport` with evidence classifications and boundaries.

5. **Engineering identity (`identity/`):**
   - `DecisionPolicy`: rejects disabling/skipping checks, weakening assertions/deleting tests, fake completion claims, silent error suppression, blanket suppressions, hardcoded secrets; approval required for production deploy/push/destructive/secret/major upgrades; respects governing negations.
   - `EvidenceLedger`: observed facts/inferences/recommendations/assumptions with source-required verification.
   - `EngineeringReport` + `ROLE_CONTRACTS`; optional LLM orchestrator appends same provider-independent contract for all providers.

6. **CLI/config/integrations:**
   - New commands: `inspect`, `repair`, `improve`, `resume`, `mission-status`, `maturity`; `verify --auto-discover`; `custom_checks` config field.
   - OpenCode plugin + MCP: 14 tools (original 8 + new six), compact valid mission/maturity payloads (tested under 10.5 KB), updated skill docs; installer preserves `opencode.json(c)`.
   - Fixtures: `examples/polyglot_fixtures/` 15 ecosystems + mixed polyglot; `examples/autonomous_fixtures/` 10 defect fixtures; root ruff excludes fixture workspaces because some intentionally fail lint.
   - `scripts/generate_v3_reports.py` produces `.neuroforge/reports/UNIVERSAL_POLYGLOT_SUPPORT_REPORT.md`, docs copy and JSON evidence.

## Verified evidence

- Fresh full local run (2026-12-21): `340 passed` core pytest + `23 passed` demo store; ruff clean; 15/15 Node plugin tests; clean wheel/sdist build + install smoke; full conformance report generated (Python L4+L5 in this environment, JS/TS and Dart L4; others truthful BLOCKED/NOT_RUN/NOT_SUPPORTED). Live OpenCode validation updated and passed: 9/9 scenarios, 35/35 checks, 14 `neuroforge_*` tools visible, in `docs/evidence/opencode_live_validation.*`.
- No paid LLM calls, real production deploys, external pushes by NeuroForge, or native tool auto-installs were performed.

## Where to continue

- Add transaction-safe repair providers one category at a time (each with conformance fixtures, rollback tests and explicit category ownership) and extend the L5 probe beyond the BOM class.
- Add native execution probes for JVM, .NET, PHP, Ruby, Swift, smart contracts and GDScript; currently tool presence without a probe remains NOT_RUN.
- Replace lexical adapters with official parsers incrementally while preserving explicit capability declarations and L1/L2 separation.
- Optional: dependency range resolver, isolated subprocess sandbox for third-party adapter plugins, automatic adapter proposals, real LLM-assisted task/provider synthesis under the same validation/review gates.
- **Real online research** (`research deep ... --online --profile focused --max-queries 14 --max-seconds 45`): `budget_limited`, 14 queries, 119 discovered, 19 unique, 18 inspected, 18 primary, 1 failed retrieval; saved `.neuroforge/reports/research_live_v4.json`. Honest non-completion, not a comprehensive claim.
- **v0.4 verification commands:**
  - `.venv\Scripts\python.exe -m ruff check src tests examples scripts` → passed
  - `.venv\Scripts\python.exe -m pytest -o addopts="" -q tests` → **413 passed in 744.29s**
  - `.venv\Scripts\python.exe -m pytest -o addopts="" -q examples\demo_store\tests` → **23 passed in 17.25s**
  - `cd integrations\opencode\neuroforge-plugin; node --test test\tools.test.mjs test\plugin.test.mjs` → **15/15**
  - `.venv\Scripts\python.exe -m build --outdir artifacts\tmp\v4-dist` → wheel/sdist 0.4.0 built; clean venv wheel smoke passed
  - `.venv\Scripts\python.exe -m neuroforge verify ... --label v0.4-final-feature-gate-pass --json` → **PASS**, 73 feature tests + lint + static scan; evidence `.neuroforge/evidence/v0.4-final-feature-gate-pass-6ba613ca828c.json`
  - Real benchmark example: `benchmark-engineering --config examples\engineering_benchmark.example.json` → NeuroForge arm hidden tests passed; raw-model/OpenCode arms NOT_RUN honestly.
  - Real online research smoke saved `.neuroforge/reports/research_live_v4.json` (`budget_limited`, 14 queries, 119 discovered, 19 unique, 18 inspected, 18 primary, 1 failed retrieval).
- **Interactive example:** `neuroforge improve "Build an online store."` pauses waiting for market questions; answer with `neuroforge harness answer <mission> market.operating_country --answer Germany`, answer customer countries, then `neuroforge resume <mission>`. For OpenCode/MCP use `mission_status` to read pending questions, ask the developer with the host question tool, then call `resume` with `answers`.
- Not verified live after v0.4 plugin changes: OpenCode V2.6.5 full live validation (run `scripts/live_opencode_plugin_check.py` after reinstall/restart); paid models, real Fadak evaluation, real GeckoView/WordPress/payment/legal checks remain environment/user-approval dependent.
