# Autonomous Engineering Orchestration (v0.3)

NeuroForge is an autonomous, independent, evidence-driven software engineering intelligence. It is not merely a chatbot, code generator, prompt executor, or collection of scripts.

This document describes **implemented** behaviour. It does not claim capabilities that lack an executable provider or conformance evidence.

## Ordinary requests and modes

Exactly three modes exist: `report`, `debug`, `full_engineering`. There is no "normal" mode.

| Request example | Mode | Workflow |
|---|---|---|
| "Inspect this project." / "Review this codebase." | `report` | `inspect` / `review` |
| "Fix the problems." / "Find and fix performance issues." | `debug` | `fix_defects` / `fix_performance` |
| "Improve this application." / "Make sure everything works." | `full_engineering` | `improve` / `verify_all` |
| "Make this project production-ready." | `full_engineering` | `production_ready` (external dependency audit required) |
| "Build the missing functionality." | `full_engineering` | `build_missing` (safe deterministic scope only; otherwise BLOCKED) |
| Any other ordinary request | `full_engineering` | `general` |

`classify_workflow()` in `src/neuroforge/mission/workflows.py` selects short-task workflows. `MissionOrchestrator` persists the workflow and task graph before executing any action.

## Persistent state machine

`src/neuroforge/mission/states.py` defines 13 states and an explicit transition table. Invalid transitions and self-transitions raise `InvalidMissionTransition`.

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> DISCOVERING
    DISCOVERING --> ANALYZING
    ANALYZING --> INVESTIGATING
    INVESTIGATING --> PLANNING
    PLANNING --> IMPLEMENTING
    PLANNING --> TESTING
    IMPLEMENTING --> TESTING
    TESTING --> REPAIRING
    TESTING --> REVIEWING
    TESTING --> VERIFYING
    REPAIRING --> TESTING
    REPAIRING --> REVIEWING
    REPAIRING --> VERIFYING
    REVIEWING --> VERIFYING
    VERIFYING --> COMPLETED
    VERIFYING --> FAILED
    VERIFYING --> BLOCKED
    BLOCKED --> DISCOVERING: resume re-inspection
    FAILED --> DISCOVERING: explicit reopen
    COMPLETED --> DISCOVERING: explicit reopen
```

- **Persistence:** `.neuroforge/missions/<id>/mission.json` is written atomically (`fsync` + `os.replace`); `events.jsonl` is an append-only transition/action log.
- **Resume:** `MissionOrchestrator.resume()` reloads the mission, re-inspects the current repository fingerprint, records `resume.drift`, invalidates stale pending repair/check tasks, clears stale gate reports, resets the bounded step window and transitions back to `DISCOVERING`. Completed missions are returned unchanged.
- **Evidence-driven choice:** each loop iteration transitions based on current findings: concrete repair tasks route to `IMPLEMENTING`/`REPAIRING`; otherwise checks execute; failures become new graph tasks; fresh passing evidence resolves old findings.
- **Step budget:** each run is bounded (`max_steps`, default 32, max 60). Exhaustion becomes `BLOCKED` with the reason; it never becomes completion.

## Live task graph

`TaskGraph` stores tasks with `id`, `title`, `kind`, `priority` (1 highest), `risk`, `depends_on`, `status`, `evidence`, `expected_outcome`, `actual_outcome`, `verification_status` and metadata.

- Adding a task checks unknown/self dependencies and cycles.
- `revise()` is transactional: an invalid revision (cycle/unknown dependency) leaves the old graph intact.
- `remove_task(cascade=True)` safely removes disproven tasks and their dependents even in legacy cyclic data.
- `ready_tasks()` honors dependencies and priority.
- The mission record has an execution status separate from verification status, allowing a check to run successfully (`done`) while its result is failed, blocked or passed.

## Dynamic actions

1. **Discovery:** weighted technology inventory, incremental codebase index, dependency intelligence, behavior-oriented test needs, explicit offline advisory evidence, BOM scan, architecture profile. High-impact dependency conflicts create findings; BOMs create repair tasks.
2. **Analysis:** deterministic static security/secret scan and architecture facts.
3. **Investigation:** native checks discovered from manifests/scripts/tool availability; test-need plan recorded. Report Mode executes nothing mutating.
4. **Testing:** `DynamicQualityGate` runs discovered checks in dependency order (safe parallel execution with a thread pool), maps each result to a graph task and adds repair tasks for failed required checks. A repair triggers a full fresh rerun rather than patching old evidence.
5. **Repairing/implementing:** `RepairEngine` is called with structured diagnostics parsed from real tool output (Ruff classic and modern formats). Provider category ownership is enforced so a JSON formatter cannot "repair" a dependency task.
6. **Reviewing:** fresh check of on-disk hashes against validated repair bytes, aggregate independent diff-review verdicts, and fresh static/secret scan of changed files. Removed assertions, added suppression markers, added secrets, undeclared files and drift block completion.
7. **Verifying:** only a fresh `PASS` dynamic gate, an approved review when files changed, and no unresolved blocking task yields `COMPLETED`. A `FAIL` gate yields `FAILED`; missing tools, missing external evidence or unresolved tasks yield `BLOCKED`. `build_missing` cannot complete without a real change; `production_ready` requires external dependency audit evidence (therefore offline runs are `BLOCKED`, not falsely green).

## Autonomous repair engine

`src/neuroforge/repair/` implements a transactional pipeline:

`define request → provider proposals → path/permission validation → byte snapshot → atomic apply → static validation → targeted commands → broader checks → independent diff review → keep or exact rollback`

Every attempt stores original bytes as `.nfbackup` under `.neuroforge/repair_backups/` (non-source suffix so native test/lint collectors do not consume backups). Protected paths (`.env*`, `*.pem`, `*.key`, existing numbered migrations, `.git`, `.neuroforge`) and path/symlink escapes are refused. High/critical risk candidates require approval. Each run is bounded (max attempts capped at 10; mission repair budget default 4, max 12).

### Implemented safe repair providers (v0.3)

| Provider | Categories | Strategy | Validation |
|---|---|---|---|
| `encoding.bom` | `encoding`, `bom`, `lint` | Verify the exact EF BB BF marker then strip only those bytes | UTF-8 decode, syntax/static checks, optional project checks, diff review |
| `python.unused-imports` | `lint`, `imports`, `unused_import`, `f401` | AST binding analysis + token references outside import statements; respects `__all__` and string annotations; never edits function-local imports; declines multiline partial edits | Python AST parse, project Ruff/check commands when supplied by the gate, diff review |
| `dependency.safe-pin` | `dependency`, `vulnerability`, `security` | Replace an exact pin with an advisory-named fixed version in the same major for requirements files or package.json | Requires explicit verification commands; rollback if tests are absent or fail. Major upgrade returns `requires_approval` |
| `format.json` | `formatting`, `format`, `json` | Parse valid JSON and normalize indentation; malformed JSON is never guessed | JSON reparse, diff review |

**Not yet automatic:** arbitrary business-rule changes, failing implementation logic, test expectation redesign, UI/layout/a11y code, N+1/index optimization, type errors, broad dependency upgrades, security architecture changes, migrations, and feature invention. Deterministic providers return `unsupported` without touching files, and the mission ends `FAILED` or `BLOCKED` with actual diagnostics. Optional LLM reasoning may propose future task/provider implementations, but cannot bypass validation.

## Engineering identity in architecture

`src/neuroforge/identity/` encodes identity beyond prompt text:

- `DecisionPolicy` deterministically rejects shortcuts (disabling/skipping checks, weakening assertions, deleting tests, hiding errors, blanket suppressions, hardcoded secrets, fake completion) with rationale, alternatives and required actions. It challenges completion claims that lack evidence (`needs_evidence`) and routes production deployment, Git push, destructive data changes, secret modification and major upgrades to `approval_required`. Negations are checked only immediately before the action, so "fix without disabling tests" is accepted while "mark passed without running tests" is rejected.
- `EvidenceLedger` separates `observed_fact`, `inference`, `recommendation` and `assumption`; only attaching concrete sources can verify an entry.
- `EngineeringReport` renders objective, discovered findings and why they matter, intended actions, actual changes, executed checks, unresolved issues, risks, permission boundaries, confidence and evidence classification. Mission reports include role responsibilities.
- The same identity/role contract is appended to the optional LLM reasoning prompt for every provider. Provider protocols remain optional; deterministic engines are the baseline.

## CLI and integrations

```powershell
neuroforge inspect -p <project> [--json]
neuroforge repair -p <project> "Fix the problems" [--max-repairs 4] [--json]
neuroforge improve -p <project> "Make this project production-ready" [--mode full_engineering] [--json]
neuroforge resume -p <project> [mission-id] [--json]
neuroforge mission-status -p <project> [mission-id] [--json]
neuroforge verify -p <project> --auto-discover --json
neuroforge maturity -p <project> [--native --repairs] [--json]
```

- Existing `plan`, `report`, `debug`, `verify`, `analyze`, `impact`, `security`, `deps`, memory/tech/research/LLM/eval commands remain compatible. `verify` without `--auto-discover` keeps its original explicit-command behaviour.
- OpenCode plugin and MCP stdio server expose **14 tools**: the original 8 plus `inspect`, `repair`, `improve`, `resume`, `mission_status`, `maturity`. Mission/maturity payloads are compacted to valid JSON under host limits; full evidence stays on disk.
- Mission exit code is 0 only for `COMPLETED`; `FAILED`/`BLOCKED` exit 1 while still emitting machine-readable JSON.

## Permission boundaries

Ordinary local edits/tests run in `debug` and `full_engineering` when `allow_local_writes` is true. `report` is read-only: `.neuroforge` state may be written, project source is never edited, no mutating test command runs. Explicitly out of scope for autonomous execution (approval required): production deploys, Git pushes, destructive/data-deletion operations, real financial/SMS/email actions, irreversible migrations, secret disclosure/modification, significant product changes and major upgrades. Network access is disabled unless configured and required external audits stay `NEEDS_EXTERNAL_VERIFICATION`.

## Persistent state and memory separation

- Project execution/mission state: `.neuroforge/missions/<id>/`.
- Repair backups: `.neuroforge/repair_backups/`.
- Project memory (existing): ADRs, failures, sessions under `.neuroforge/memory/`.
- Global research archive: under `NEUROFORGE_HOME/research/` (never mixed with private project state).
- Generated conformance reports: `.neuroforge/reports/` (local evidence); tracked copies live under `docs/`.
