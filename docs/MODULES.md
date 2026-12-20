# Modules

Every module below exists as executable code with tests unless explicitly marked.

| Module | Responsibility | Key public API | Tests |
|---|---|---|---|
| `core.models` | Shared dataclasses/enums and JSON-safe serialisation | `ExecutionMode`, `Evidence`, `Finding`, `Blueprint`, `RunResult`, `GateResult` | `tests/test_core.py`, others |
| `core.config` | Load/validate `.neuroforge/config.json` + env overrides; safe defaults | `load_config`, `write_default_config`, `NeuroForgeConfig` | `tests/test_core.py` |
| `core.modes` | Persian/English intent detection with transparent signals; explicit override wins | `classify_intent`, `normalize_text` | `tests/test_core.py` |
| `core.permissions` | Risk classification, read-only mode, approvals/grants, audit history | `PermissionManager.require/evaluate/grant`, `ACTION_RISKS` | `tests/test_core.py` |
| `core.policy` | Best-First rules: deferral scanner on text/unified diffs, work categories A–D, anti-shortcut review | `BestFirstPolicy`, `classify_work`, `WorkCategory` | `tests/test_core.py` |
| `core.events` | Per-run JSONL trace | `TraceLogger.emit` | covered via orchestrator tests |
| `core.providers` | Optional OpenAI-compatible provider adapter; never required; keys only from env | `OpenAICompatibleProvider`, `NullProvider`, `build_provider` | covered indirectly; provider requests not exercised against a real API |
| `core.context` | Priority-budgeted context packing | `ContextManager.build`, `ContextPack.render` | `tests/test_core.py` |
| `core.planner` | Evidence → living Blueprint with mode-specific steps, scope, risks, tests, rollback | `StrategicPlanner.create_blueprint` | `tests/test_orchestrator_cli.py` |
| `orchestrator` | End-to-end planning, analysis helpers, verification, review | `NeuroForge.plan/verify/analyze/impact/product/tech_recommend/research/capacity/benchmark` | orchestrator/CLI/benchmark tests |
| `reporting` | Markdown report + session handover | `render_plan_markdown`, `build_handover` | orchestrator tests |
| `intelligence.analyzers.python_ast` | Deep Python AST extraction: symbols, imports, Django models/routes/includes, DRF serializers/views, Flask/FastAPI routes, tests | `PythonAnalyzer.analyze` | `tests/test_codebase.py` |
| `intelligence.analyzers.js_ts` | Regex/heuristic JS/TS imports, exports, functions, components, Express routes, Next.js file routes | `JsTsAnalyzer.analyze` | `tests/test_codebase.py` |
| `intelligence.analyzers.dart` | Heuristic Dart/Flutter imports, classes/models, functions, tests, named routes | `DartAnalyzer.analyze` | `tests/test_codebase.py` |
| `intelligence.analyzers.generic` | Limited symbol/import extraction for Go/Rust/Java/Kotlin/C-family/PHP/Ruby/Swift/C# | `GenericAnalyzer.analyze` | not individually tested |
| `intelligence.codebase` | Scan (ignored dirs, `.neuroforgeignore`), language detection, SHA-256 incremental index, import resolution, overview/search/terms | `CodebaseIndex.build/load_analyses/...` | `tests/test_codebase.py` |
| `intelligence.graph` | File dependency graph, reverse traversal, external dependencies, Mermaid | `DependencyGraph` | `tests/test_codebase.py` |
| `intelligence.architecture` | Stack + style detection with evidence and unknowns | `ArchitectureDetector.detect` | `tests/test_codebase.py` |
| `intelligence.impact` | Blast radius, routes/models/tests, migration hint, risk reasons | `ImpactAnalyzer.analyze` | `tests/test_codebase.py`, benchmark |
| `intelligence.root_cause` | Hypothesis/evidence tracker, Python/JS traceback parsing, frame correlation | `RootCauseAnalyzer`, `parse_traceback`, `correlate_frames` | `tests/test_codebase.py` |
| `product.domain` | Domain pack loader/validator + bilingual weighted detection | `load_packs`, `DomainDetector.detect` | `tests/test_product.py` |
| `product.requirements` | Product requirements blueprint, implicit discovery, classification, coverage signal review | `ProductIntelligence.analyze`, `CompletenessReview.review` | `tests/test_product.py` |
| `product.lifecycle` | Valid state transitions, actors, conditions, side effects, invalid-transition listing | `LifecycleEngine.check/invalid_transitions` | `tests/test_product.py` |
| `product.packs/*.yaml` | 10 curated domain packs: 87 requirements, 12 lifecycles, 20 journeys + edge/security/testing scenarios | data | `tests/test_product.py` |
| `memory.store` | ADRs + supersession, failure lessons, sessions/handover/state, search, staleness, contradictions, benchmark archive | `ProjectMemory` | `tests/test_memory.py` |
| `knowledge.retrieval` | Frontmatter corpus loader, chunking, BM25 search, provenance hits | `KnowledgeEngine.search` | `tests/test_knowledge.py` |
| `knowledge.sources` | Curated source registry + heuristic trust classification | `SourceRegistry`, `SourceValidator` | `tests/test_knowledge.py` |
| `knowledge.technology` | Weighted technology selection, TDR generation, radar | `TechnologySelector.recommend`, `TechnologyRadar.build` | `tests/test_knowledge.py` |
| `knowledge.research` | RSS/Atom parsing, relevance scoring, dedupe, global archive, technique library, explicit offline reporting | `ResearchRadar.collect`, `parse_feed`, `score_item` | `tests/test_knowledge.py` + live run |
| `testing.testdata` | Disposable SQLite test DB, manifest, persistence verification via fresh connection, transaction helper, production guard, guaranteed cleanup | `TestDataManager` | `tests/test_testing.py` + live proof |
| `testing.runner` | Safe subprocess test/lint execution, pytest summary parsing, timeout/no-test detection | `CommandTestRunner.run`, `parse_pytest_summary` | `tests/test_testing.py` |
| `testing.api` | Input-variation generation from field specs + HTTP probes with evidence | `InputVariationGenerator`, `ApiProbe.run_variations` | `tests/test_testing.py` + live proof |
| `testing.browser` | Playwright multi-viewport audit (console/page errors, failed/HTTP-error requests, overflow, a11y basics, screenshots), session helper, blocked status | `BrowserAuditor.audit`, `BrowserSession` | `tests/test_browser.py` + live proof |
| `testing.security` | Secret patterns, static dangerous-pattern rules, placeholder/suppression handling, header review | `SecurityScanner`, `SecurityHeaders` | `tests/test_testing.py` |
| `testing.loadtest` | Concurrent HTTP load runner, latency percentiles, status/error stats, evidence | `LoadTester.run`, `LoadResult` | `tests/test_testing.py` + live proof |
| `testing.quality_gate` | Evidence + findings → PASS/FAIL/INCOMPLETE with required checks | `QualityGate.evaluate/render` | `tests/test_testing.py` |
| `deployment.capacity` | Capacity arithmetic, measured vs calculated confidence, readiness checks, runtime hints, scaling roadmap | `CapacityPlanner`, `DeploymentReadiness`, `DeploymentAnalyzer`, `ScalingRoadmap` | `tests/test_deployment.py` |
| `agents.roles` | 10 role contracts and prompts, validated permissions | `ROLES`, `get_role`, `AgentRole.prompt` | `tests/test_agents.py` |
| `agents.review` | Working-tree diff review: scope, protected files, deferral, security, evidence, shortcuts; verdicts | `IndependentReviewer.review` | `tests/test_agents.py` |
| `agents.self_correct` | Failure classification, duplicate-strategy rejection, budgets, escalation, failure memory | `SelfCorrectionEngine`, `FailureCategory` | `tests/test_agents.py` |
| `benchmark.harness/tasks` | Reproducible benchmark runner and 3 built-in deterministic cases | `BenchmarkHarness`, `builtin_cases` | `tests/test_benchmark.py` |
| `cli` | Typer CLI; `--json` on all commands; exit codes 0/1/2 | `main` | CLI subprocess tests |
| `integrations/opencode/neuroforge-plugin` | V2 OpenCode plugin and 8 tool wrappers around the CLI (Node) + compact plan payload | `src/index.js`, `src/tools.js` | 8 Node tests |
| `scripts/live_verification.py` | End-to-end proof run producing evidence JSON and screenshots | script | executed; evidence in `docs/evidence/` |

## Not implemented modules from the original design

The following ideas are intentionally **not** present as empty folders: MCP server, Claude Code adapter, OpenCode V1 wrapper, cost estimator, semantic/embedding retrieval, ZAP/Testcontainers/Schemathesis/Hypothesis adapters, Proof-of-Concept Lab, dedicated product-intelligence review agent loop, and LLM-provider-driven narrative reviewers. See [ROADMAP.md](ROADMAP.md).
