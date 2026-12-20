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
| `core.providers` | Compatibility re-export of `llm.providers` | `build_provider`, `NullProvider`, `LLMProvider` | `tests/test_llm.py` |
| `core.context` | Priority-budgeted context packing | `ContextManager.build`, `ContextPack.render` | `tests/test_core.py` |
| `core.planner` | Evidence → living Blueprint with mode-specific steps, scope, risks, tests, rollback | `StrategicPlanner.create_blueprint` | `tests/test_orchestrator_cli.py` |
| `orchestrator` | End-to-end planning, analysis helpers, verification, review | `NeuroForge.plan/verify/analyze/impact/product/tech_recommend/research/capacity/benchmark` | orchestrator/CLI/benchmark tests |
| `reporting` | Markdown report + session handover | `render_plan_markdown`, `build_handover` | orchestrator tests |
| `intelligence.analyzers.python_ast` | Deep Python AST extraction: symbols, imports, Django models/routes/includes, DRF serializers/views, Flask/FastAPI routes, tests | `PythonAnalyzer.analyze` | `tests/test_codebase.py` |
| `intelligence.analyzers.js_ts` | Tree-sitter AST for JS/TS/TSX (fallback regex): symbols, interfaces/types/enums, methods/fields, imports/exports, Express/NestJS/Next App Router routes, API calls | `JsTsAnalyzer.analyze`, `normalize_api_path` | `tests/test_codebase.py`, `tests/test_treesitter.py` |
| `intelligence.analyzers.dart` | Tree-sitter AST for Dart (fallback regex): classes/constructors/methods/fields/models, functions, tests, named/GoRouter routes, API calls | `DartAnalyzer.analyze` | `tests/test_codebase.py`, `tests/test_treesitter.py` |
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
| `integrations/opencode/neuroforge-plugin` | Dependency-free V2 plugin (`{id, setup}`), 8 direct CLI-backed tools, host-limit-safe valid JSON | `src/index.js`, `src/tools.js` | 12 Node tests + live host validation |
| `scripts/live_verification.py` | End-to-end proof run producing evidence JSON and screenshots | script | executed; evidence in `docs/evidence/` |

## Added in v0.2.0

| Module | Responsibility | Key public API | Tests |
|---|---|---|---|
| `llm.types/pricing/http` | Messages, usage, cost estimates, price book, HTTP retries/backoff/SSE/error normalization | `TokenUsage`, `PriceBook`, `HttpClient` | `tests/test_llm.py` |
| `llm.providers` | OpenAI-compatible/local, Anthropic, Gemini adapters; streaming, tools, structured output, model discovery | `build_provider`, `OpenAICompatibleProvider`, `AnthropicProvider`, `GeminiProvider`, `LocalOpenAIProvider` | `tests/test_llm.py` (loopback servers) |
| `llm.tools` | JSON-Schema validator, secret redaction, 10-tool permission-checked registry | `ToolRegistry`, `build_default_tools`, `validate_json` | `tests/test_llm.py` |
| `llm.orchestrator` | Deterministic plan → budgeted context → model tool loop → structured summary → trace/memory record | `LLMOrchestrator`, `extract_json_object`, `normalize_summary` | `tests/test_llm.py` |
| `mcp` | Dependency-free MCP stdio JSON-RPC server exposing 8 tools over the CLI | `McpServer`, `main`, `neuroforge-mcp` | `tests/test_mcp.py` |
| `intelligence.analyzers.treesitter_common` | Optional Tree-sitter loading, parse/AST helpers | `parse`, `iter_nodes`, `node_text` | `tests/test_treesitter.py` |
| `deployment.cost` | Dated price catalog + four-tier cost estimator; unknown not zero | `PriceCatalog`, `Workload`, `CostEstimator` | `tests/test_deployment_cost.py` |
| `deployment.strategy` | Transparent six-topology deployment strategy advisor | `StrategyAdvisor`, `StrategyContext` | `tests/test_deployment_cost.py` |
| `deployment.runbook` | Grounded, unexecuted operational runbook generator | `RunbookGenerator`, `Runbook` | `tests/test_deployment_cost.py` |
| `testing.postgres` | Schema-per-run PostgreSQL isolation + optional Testcontainers wrapper, production/remote guards | `PostgresTestDatabase`, `TestcontainersPostgres`, `validate_test_dsn` | `tests/test_testing_advanced.py` (fake driver/mocked container) |
| `testing.contract` | OpenAPI 3 lint + deterministic live contract valid/invalid checks | `OpenApiContractTester` | `tests/test_testing_advanced.py` |
| `testing.adapters` | Optional ZAP baseline / Schemathesis adapters with authorization and blocked evidence | `ZapBaselineAdapter`, `SchemathesisAdapter` | `tests/test_testing_advanced.py` (blocked/mocked/fake script) |
| `testing.dependencies` | Manifest inventory + opt-in OSV.dev vulnerability lookup | `DependencyScanner`, `inventory` | `tests/test_testing_advanced.py` |
| `benchmark.llm_tasks` | 16-task evaluation suite with independent hidden checks | `TASKS`, `list_tasks`, `extract_json?` | `tests/test_llm_benchmark.py` |
| `benchmark.llm_harness` | Isolated runner, command/scripted adapters, secret scrubbing, metrics/cost reports | `EvalSuiteRunner`, `EvalConfig`, `load_eval_configs`, `evaluate` | `tests/test_llm_benchmark.py` |
| CLI additions | `llm status|ask|models`, `cost`, `deploy-strategy`, `runbook`, `deps`, `contract`, `eval tasks|run`, `mcp`; `research watch/--max-age/--force/--for-stack`; extended `capacity` | CLI | CLI tests + new test files |

## Not implemented / limits (v0.2.0)

Not implemented: OpenCode V1 wrapper, real paid-model A/B/C benchmark results, reference-project pattern extraction lab, embedding/vector retrieval, Hypothesis property tests, MySQL test adapter, real PostgreSQL/Testcontainers/ZAP/Schemathesis runs in this environment, Kubernetes manifest synthesis, and an LLM-driven independent reviewer (optional LLM orchestration exists; deterministic review and gate remain authoritative). See [ROADMAP.md](ROADMAP.md) and [HANDOVER.md](HANDOVER.md).

## v0.2.0 extension points

- **LLM providers** implement `LLMProvider` (`llm/providers.py`); add an adapter and register its kind in `build_provider`.
- **Model tools** register via `ToolRegistry.register` with a JSON schema, permission action and modes; default tools live in `llm/tools.py`.
- **Research feeds** are YAML entries in `feeds.yaml` or `research_feeds_file`; per-source policy supports `enabled`, `min_interval_seconds`, `max_items`, `refresh_minutes`.
- **Evaluation tasks** add an `EvalTask` with isolated fixture setup and independent acceptance; bump `SUITE_VERSION` when tasks/checks change.
- **MCP/OpenCode tools** mirror the same CLI JSON contract; the OpenCode plugin lives in `integrations/opencode/neuroforge-plugin`, MCP in `src/neuroforge/mcp.py`.
