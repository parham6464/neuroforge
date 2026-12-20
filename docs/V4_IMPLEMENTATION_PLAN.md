# NeuroForge 0.4.0 Implementation Plan

**Baseline:** v0.3.0 at `49f877f`, 340 core + 23 demo + 15 Node tests passing, clean worktree. Work is isolated on local branch `feat/v0.4-autonomous-engineer`; nothing is pushed.

## Architectural approach

Extend the existing mission, repair, evidence, maturity, quality-gate, CLI, MCP and OpenCode layers instead of creating a second framework.

| Area | Module boundary | Integration point |
|---|---|---|
| Root-cause investigation | `neuroforge.debugging` | Called by `RepairEngine` before proposing changes; suspected cause becomes confirmed only after reproduction + post-repair validation |
| General repair strategies | `neuroforge.repair.strategies` | Transactional `RepairEngine` accepts strategy metadata, multi-file operations and validation commands |
| Capability acquisition | `neuroforge.capabilities` | Persistent registry, isolated POC, subprocess conformance, security review, explicit approval, rollback, reuse, mission feedback loop |
| Business intelligence | `neuroforge.product.business` | Traceable domain/rule models and generated pytest tests from project rule evidence |
| Browser and UI engineering | `neuroforge.ui` | Playwright journeys, form discovery/testing, DOM/a11y/visual checks and overflow repair via transactional engine |
| Test intelligence | `neuroforge.testing.test_intelligence` | Behavior test generation, test quality findings, isolated mutation testing |
| Performance and security | `neuroforge.testing.performance`, `neuroforge.testing.security_workflow` | Measurements, SQLite query plans, N+1/static analysis, confirmed-vs-potential security findings |
| Engineering agents | `neuroforge.agents.engineering_roles`, `neuroforge.agents.engine` | 14 real tool-backed role handlers with structured outputs; legacy 10-role API remains compatible |
| Self-engineering | `neuroforge.agents.self_engineering` | Protected policy/config paths, baseline verification, one-time capability feedback retry |
| Health and delivery | `neuroforge.intelligence.health`, `neuroforge.mission.delivery`, `neuroforge.deployment.infrastructure` | Per-dimension evidence-backed health, adaptive lifecycle phases, infrastructure options with risks |
| Engineering benchmark | `neuroforge.benchmark.engineering` | Isolated snapshots, hidden tests, three arms, raw results and honest NOT_RUN for unconfigured arms |
| Deep Engineering Orchestrator (DEO) | `neuroforge.deo` | Always-deep provider-neutral intent analysis, context validation, capability/agent selection, dependency-aware task graph and decision ledger; routed through CLI, MCP and OpenCode |
| Interactive Engineering Harness | `neuroforge.harness` | Interactive Decision Engine, structured questions, durable interaction states, answer validation, decision ledger, event bus/hooks, CLI/MCP/OpenCode interaction transport |
| Interfaces | `cli.py`, `mcp.py`, OpenCode plugin | New commands/tools while preserving existing commands and tool contracts |

## Added specifications (DEO + Interactive Harness)

- **DEO:** every incoming engineering interface (CLI, MCP, OpenCode) routes through one Deep Engineering Orchestrator. Deep Engineering is the permanent default, never a shallow mode. Intent analysis combines lexical, contextual, repository-state, permission and consequence signals; explicit Report/Debug/Full Engineering scope and approval boundaries are preserved.
- **DEO task graph:** tasks carry objective, inputs, responsible agent, required capabilities, evidence requirements, risk, permissions, acceptance criteria, validation procedure, retry policy, rollback and status. Missing capabilities trigger acquisition logic; minimum effective agent set is selected per request.
- **Fadak-ready reporting:** reports separate current-state findings, verified vs suspected root causes, applied fixes, missing capabilities vs bugs vs proposed features/product ideas, upgrade proposals and verification status. Unverified items are never reported as passed.
- **Interactive Harness:** provider-independent decision engine evaluates uncertainty dimensions and impact/reversibility; investigates repository evidence before asking; generates short structured questions with options, recommendation, evidence and consequences. Clarification and authorization are separate protocol types.
- **Durable interaction:** mission states for clarification/human decision/approval/waiting/answer/resolved/resuming, persistent question/decision ledger, answer validation, assumption invalidation, task suspension/continuation, event bus + hooks, context reconstruction after restart/compaction.
- **Transports:** CLI interactive prompts and non-interactive `--answers-file`/pending-question persistence; MCP structured question/answer tools that honestly report when a client cannot answer interactively; OpenCode uses actual supported question/interaction interface when available, otherwise persists pending questions and reports waiting.

## Later v0.4.0 specifications folded into the same architecture

- **Universal business & specialized software intelligence (`domains/`)**: 14 composable blueprints, domain + repository evidence detection, architecture decision records, technology discovery with truthful maturity, trading/licensing/WordPress/GeckoView safety rules.
- **Country, market & regional intelligence (`markets/`)**: language is a signal not a country; operating/legal/customer/target markets separated; versioned country packs with official refs/freshness; merchant vs customer payment eligibility; verified-only provider selection; locale formatting, RTL/LTR, international SEO; market change invalidation.
- **Deep Discovery & Research Intelligence (`deepresearch/`)**: numerical focused/deep/comprehensive standards, multi-source providers, expansion/saturation/counter-research, source independence/dedupe, evidence classifications, experiments, budgets, resumable state, prompt-injection trust boundary.
- **Trend/frontier/game/HPEI (`frontier/`)**: freshness-warned trend profiles, game engineering/asset/license guidance, human-perception beyond-sufficiency heuristics separate from technical passing and never claiming human feelings.
- **Global Learning (`knowledge/global_knowledge.py`)**: governed cross-project knowledge promotion with secret redaction, preference separation, project hashing, validation levels, duplicate consolidation, feedback review, superseding history, country applicability, and non-primary research provider.
- **14 real tool-backed engineering agents, provider capability routing, self-engineering guard, 14-dimension health, adaptive delivery lifecycle, infrastructure options VPS→HA and isolated hidden-test engineering benchmark.**

## Milestones

1. Plan, ADR, baseline evidence.
2. Debugging + strategies with real multi-file keyword-call repair, cross-layer contract repair and UI overflow repair.
3. Capability acquisition with TOML parser capability acquired, registered, reused and rolled back in tests.
4. Business rules/domain model + generated tests from traceable rule evidence.
5. Browser journeys, form testing, UI audit and transactional UI repair with before/after screenshots.
6. Test quality/mutation, performance measurements, security investigation.
7. 14-role agents, self-engineering guard, provider capability/routing records.
8. Health, delivery lifecycle, infrastructure and benchmark.
9. CLI/MCP/OpenCode, fixtures, docs, version bump, reports and release artifacts.
10. Full regression, live verification, independent review and final report.

## Acceptance mapping

- **Existing 0.3 behaviour:** full regression suite remains green; additive models default safely.
- **More repair categories:** legacy 4 + missing stdlib import, multi-file keyword signature mismatch, cross-layer API field mismatch, responsive overflow CSS.
- **Real multi-file + cross-layer:** fixture `examples/v4_fixtures/multi_file_signature` and `cross_layer_contract`, each reproduced failing then repaired and regression-tested.
- **Traceable business tests:** `business_rules.json` with source lines generates executable pytest tests.
- **Browser/UI:** Playwright form/journey tests, `examples/v4_fixtures/ui_overflow`, before/after screenshots and multi-viewport check.
- **Capability acquisition:** TOML parser gap -> alternatives -> isolated POC -> conformance -> security -> approved -> registered -> maturity -> reuse; failing POC and rollback leave no unsafe state.
- **Independent review & bounded loops:** existing diff reviewer blocks suppressions/secrets/assertion removal; SelfCorrectionEngine + mission dedupe prevent repeats.
- **Truthful reports:** unknown/unconfigured items are BLOCKED/NOT_RUN; no aggregate unexplained score; paid models/external installs are not fabricated.
- **Integrations:** CLI/MCP/OpenCode updated and live-validated; version 0.4.0; local commits only.
