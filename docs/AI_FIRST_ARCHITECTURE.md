# AI-First, NeuroForge-Assisted Architecture (v0.4.1)

> **The AI is the engineer. NeuroForge is there to help the engineer. The user retains authority. Evidence determines confidence.**

This document is the governing architectural contract for NeuroForge 0.4.1. It supersedes older wording that described NeuroForge as the autonomous engineer or "engineering intelligence" that owns decisions. The v0.3/v0.4 engines remain available, but explicitly as **optional assistance and oversight**, not as a controller of the AI's reasoning or an exclusive tool gateway.

## 1. The five principles

1. **Cognitive Sovereignty (`COGNITIVE_SOVEREIGNTY`)**: the AI owns intent understanding, reasoning, problem decomposition, engineering strategy, architecture and technology selection, research strategy, tool selection, code/browser inspection, experiments, debugging, root-cause analysis, implementation decisions, verification strategy and final engineering judgment.
2. **Non-Exclusive Assistance**: NeuroForge capabilities are discoverable and callable when useful, but they are never the only route. The AI may use native host tools, ignore non-mandatory suggestions, or work entirely without NeuroForge. NeuroForge only contributes optional help, so disabling it should not prevent the AI from engineering.
3. **Proactive Blind-Spot Awareness**: NeuroForge raises possible omissions as reminders with evidence and suggested independent checks. They are advisory by default; the AI decides whether and how to investigate unless a genuine safety or authorization rule applies.
4. **Evidence-Based Oversight**: observed facts, verified results, inferences, hypotheses, recommendations and unverified assumptions remain distinct. Tool output is evidence to evaluate, never unquestionable truth. Recording a hypothesis never converts it into a confirmed fact.
5. **Human Authority**: the user retains authority over protected operations. AI autonomy never overrides explicit user authorization, security policies or operational restrictions.

## 2. Ownership map

| Topic | Primary owner |
|---|---|
| Understand the user's intent | AI |
| Choose engineering strategy and plan | AI |
| Research, source selection and tool selection | AI |
| Inspect code, browser, logs, database and experiments | AI, with native host capabilities |
| Architecture and technology selection | AI |
| Debugging, root cause and implementation decisions | AI |
| Verification strategy and final judgment | AI |
| Protocol reminders, blind-spot hints and evidence/quality checks | NeuroForge (optional assistance) |
| Security/approval reminders | NeuroForge (optional assistance) |
| Authorization of protected operations | User |

The machine-readable version lives in `neuroforge.assist.sovereignty.AUTHORITY_MAP` and `cognitive_sovereignty_contract()`.

## 3. What NeuroForge provides (and what it must not do)

NeuroForge provides optional context (project memory, decisions, business rules, protocols, relevant knowledge), blind-spot detection, evidence/verification helpers, research and capability suggestions, decision traceability and specialized optional tools (dependency intelligence, browser audit, test planning, performance/security investigation, capability acquisition, HPEI, global knowledge).

It must **not**:

- require every reasoning step to pass through its planner or task graph;
- force the AI to use only registered NeuroForge tools or ignore native host tools;
- turn every reminder into a mandatory task;
- treat a missing scanner or zero result as proof that something does not exist;
- turn a suggestion or assistant decision into a confirmed fact;
- block useful, safe, reversible work for a non-safety reason;
- present internal workflow completion as engineering completion.

These are recorded in `ANTI_PATTERNS` and covered by regression tests.

## 4. Host capability honesty ("the AI has its own eyes")

`assist.sovereignty.detect_host_capabilities(provided=None)` reports `filesystem`, `shell`, `browser`, `image_view`, `network`, `database`, `tests` and `package_metadata` as `available`, `unavailable` or `unknown` only from actual host facts supplied by the caller. Default is `unknown`, which is never claimed as available. The AI keeps direct access to every observation capability the host provides; NeuroForge may add structured observations but never becomes the exclusive perception layer or wraps native reading, shell, browser, image or filesystem access in a mandatory interface.

CLI example:

```powershell
python -m neuroforge assist --host-capability filesystem=available --host-capability browser=unavailable --json
```

## 5. Optional assistance catalogue

`assist.assistance_catalog()` lists each optional capability with purpose, inputs, outputs, limitations, side effects, `optional: true` and a `native_alternative`. `assistance_overview(host_capabilities)` combines the contract, catalogue, protocols and host status for CLI/API/host integration. The AI can choose relevant capabilities or use native alternatives. A missing capability or failed optional tool is data (`run_optional_assistance` returns `status: failed`), not a mission-ending error.

## 6. `RESULT_CONSISTENCY_AND_COVERAGE_REVIEW`

`ResultConsistencyReviewer` reviews tool results against independent project evidence and returns `ConsistencyFinding` reminders with `rule`, `severity`, `message`, `why_it_matters`, `evidence`, `recommended_action`, `result_state` and `advisory: true`.

Result states are never collapsed into a single empty result: `NOT_DETECTED`, `NOT_SUPPORTED`, `NOT_EXECUTED`, `INSUFFICIENT_EVIDENCE`, `ACTUAL_ZERO_FINDINGS`.

Examples implemented and tested:

- **Dependencies**: zero dependencies while `requirements.txt` contains `-r requirements/base.txt` → `dependency_zero_with_references`, state `NOT_DETECTED`; the AI is reminded to follow references, inspect installed packages and not conclude absence. Unresolved `-r` targets → `dependency_unresolved_references`.
- **Tests**: zero tests analyzed while test definitions exist in classes/functions → `test_quality_zero_tests_despite_definitions`; zero analyzed tests never yields a perfect health score.
- **Deployment**: `debug_off` or `secure_cookie` marked `pass` from env-conditional hooks without effective configuration evidence → `deployment_debug_unverified` / `deployment_cookie_unverified`; readiness check itself reports `unknown`.
- **Performance**: findings in migrations/tmp, string `.find()` misclassified as ORM lookups or `.zip` archives treated as web assets → noise reminders.
- **Language**: primary language `binary`/`unknown` while real source files exist → `language_misclassified`.
- **Generated state**: generated Python state files without lint suppression → `generated_artifact_lint_risk`.

## 7. AI-led engineering loop and mission traceability

The illustrative loop is: user objective → AI interpretation → independent reasoning → optional NeuroForge context/reminders → AI chooses strategy/tools → AI investigates/performs work → AI evaluates/challenges evidence → AI makes authorized changes → AI verifies → NeuroForge helps preserve evidence/knowledge → AI writes the understandable report. It is illustrative, not a required sequence: the AI may repeat, reorder, parallelize, delegate, change tools, abandon ineffective strategies, add tasks or continue without NeuroForge.

Mission tracking does not control cognition:

- **Advisory plan**: `DeepEngineeringPlan` exposes `decision_authority="AI"`, `task_graph_advisory=True`, `strategy_is_suggestion=True`, `alternative_strategies`, and the `cognitive_sovereignty` contract. `Blueprint` marks itself `advisory_only=True`.
- **AI-created tasks**: `MissionOrchestrator.add_ai_task(mission_id, ...)` adds tasks with `metadata.source="AI"`, `decision_owner="AI"`, `advisory=False`.
- **Plan revisions**: `MissionOrchestrator.revise_ai_plan(mission_id, reason=..., strategy=..., add_tasks=..., skip_task_ids=...)` records a revision in the same mission without restarting it.
- **Assistance decisions**: `MissionOrchestrator.record_assistance_decision(mission_id, claim=..., decision=..., rationale=..., evidence=...)` records `REJECTED`, `ACCEPTED`, `CHALLENGED` or `ADAPTED` AI judgment; the suggestion is not forced into the task graph.
- **Optional evidence reconciliation**: `MissionOrchestrator.ingest_external_evidence(mission_id, actions=[...])` attaches independent actions without mandatory routing. Provenance distinguishes:
  - `RECORDED_IN_NEUROFORGE` (recorded in NeuroForge),
  - `OBSERVED_VIA_HOST` (observed through host integrations),
  - `REPORTED_BY_AI_NOT_INDEPENDENTLY_OBSERVED` (reported by AI, not independently observed),
  - `NOT_PERFORMED`.
- **Completion levels**: reports separate `planner_completion`, `tool_execution_completion`, `investigation_completion`, `engineering_completion`, `verification_completion` and `reporting_completion`. Internal workflow completion is never presented as verified engineering completion.

## 8. Reporting: human-understandable first

Every `EngineeringReport` has two levels and the machine-readable JSON keeps both:

- **Level A: Executive Report**: overall project condition, most important problems in plain language, business/user impact, what is working, what is not working, what to fix first, what is already fixed, what requires human approval, what remains unverified.
- **Level B: Engineering Report**: exact files/locations, evidence, how discovered, confirmed vs suspected, root-cause context, concrete recommended action, can the AI fix it independently, does it require human input/approval, verification plan, affected files, auto-fixability, validation status, remaining risks, logs/references, completion levels and action provenance.

Explicit categories never mix opportunities with bugs: `CONFIRMED_BUG`, `CONFIRMED_SECURITY_ISSUE`, `CONFIRMED_PERFORMANCE_ISSUE`, `FUNCTIONAL_GAP`, `QUALITY_GAP`, `POTENTIAL_RISK`, `UNVERIFIED_HYPOTHESIS`, `PRODUCT_OPPORTUNITY`, `USER_DECISION_REQUIRED`.

Recommendations are concrete: e.g. the shared template/file to change and the check to rerun, not "improve accessibility" or "improve SEO". Repetitive low-signal findings such as BOM across many files are grouped so high-impact issues stay visible. Raw findings remain in JSON and the technical section.

## 9. Safety and approval boundaries

Cognitive sovereignty never weakens real safety. Explicit approval remains required for Git push/release publication, deployment, destructive operations, production database changes, secrets/credentials, real financial transactions, real SMS/email, privileged installs, high-risk dependency upgrades and irreversible operations. Clarification answers never authorize restricted operations. Read-only inspection, local analysis, ordinary tests and reversible local work remain unblocked.

## 10. Provider independence

`render_identity_contract()` is provider-independent and is appended to every optional LLM workflow. The LLM system prompt now states the AI is the engineering lead, NeuroForge pre-analysis is optional evidence to evaluate/challenge (no longer "authoritative facts"), native host tools remain valid where the host provides them, and protected operations still need approval. The same contract applies to every provider adapter; provider switching does not change AI-first behavior.

## 11. Benchmark methodology

`python -m neuroforge benchmark-ai-first --runs 3` runs a deterministic scripted-agent benchmark on isolated temporary fixture copies:

- **Arm A**: native host tools only (reads the failing test, repairs the bug and reruns it, producing a simple summary).
- **Arm B**: the same native repair plus optional NeuroForge assistance (recursive dependency scanner, offline advisory finding, consistency reminders, class-aware test quality, performance noise filtering, two-level report).

Metrics: defects discovered, false positives, missed planted issues, investigation completeness, root-cause quality, repair quality, regression rate, evidence quality, human readability, unnecessary user questions, failed-tool recovery, alternative methods discovered and human-experience quality (reported `not_applicable` for the non-UI fixture). It reports limitations and `not_run` items: this is deterministic scripted-agent evidence, **not** a live LLM A/B study, multi-model benchmark, production workload or human usability study. Raw results are saved under `.neuroforge/reports/ai_first_benchmark.{json,md}`.

## 12. Preserved capabilities and honest limits

All prior capabilities remain as optional assistance: DEO, Interactive Harness, deep research, domains/markets, global learning, HPEI, capability acquisition, browser/testing/quality gates, agent roles, provider independence, and CLI/MCP/OpenCode compatibility (same 14 tool names). Automatic repairs remain limited to registered providers; arbitrary bug/feature synthesis is investigated/reported rather than auto-written. See `docs/AI_FIRST_ARCHITECTURE_TRANSFORMATION_REPORT.md` and `docs/RELEASE_HANDOVER.md` for fresh evidence, limitations and exact publication status.
