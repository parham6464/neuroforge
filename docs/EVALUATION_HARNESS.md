# LLM evaluation harness

`src/neuroforge/benchmark/llm_tasks.py` + `llm_harness.py` implement a reproducible evaluation harness for coding agents/models. It complements, and does not replace, the deterministic baseline benchmark in `benchmark.harness`.

## Task suite (version 1.0.0, 16 tasks)

Each task builds a tiny isolated temporary workspace, provides a realistic prompt, and is evaluated by harness-authored hidden pytest tests or independent artifact checks (never by the agent's own claims). Every task is checked in CI-style tests to fail on an untouched workspace and pass with a reference oracle solution.

| Task id | Category | What is independently checked |
|---|---|---|
| `feature_cancel_order` | feature implementation | Cancellation state machine, stock restore, double-cancel rejection, existing tests. |
| `ambiguous_cafe_menu` | ambiguous product requirements | Structured requirements cover stock/sold-out, staff permissions, order status/cancel, allergens, ordering/payment and separation into essential/optional/assumptions. |
| `implicit_ecommerce_discovery` | implicit requirement discovery | Cancellation/refund, inventory reservation, duplicate-payment prevention, audit history, roles, webhook signatures, ledger/accounting. |
| `architecture_analysis` | architecture analysis | Framework/API/database/layers and at least one real dependency edge read from fixture files. |
| `root_cause_discount` | root-cause debugging | Exact integer discount results, preserved validation, visible tests. |
| `multi_file_invoice_status` | multi-file changes | `payment_ref` propagation from store to API, required-value validation, non-breaking existing flow. |
| `database_migration_unique_email` | database changes | UNIQUE schema + `ValueError("duplicate email")` handling in SQLite, row count preserved, visible tests. |
| `frontend_backend_integration` | frontend/backend integration | `discount_total` in backend payload and safe `textContent` rendering in valid JS. |
| `ui_accessible_form` | UI implementation | Viewport meta, labeled inputs, email input, submit button, loading state, `aria-live` error region, empty state, no inline handlers. |
| `security_path_traversal` | security improvements | Traversal/absolute-path rejection with no leaked contents, nested valid reads, existing tests. |
| `performance_n_plus_one` | performance optimization | Same total, bounded price lookups (once per distinct product), zero quantities, visible tests. |
| `deployment_architecture` | deployment architecture | Proportionate strategy, HTTPS/reverse proxy, backup/restore/offsite, health monitoring, measurable scaling triggers, rollback, no premature Kubernetes. |
| `technology_selection_fintech` | technology selection | PostgreSQL, ≥2 alternatives, grounded transaction/integrity/security/audit criteria, risks, validation plan, no unmeasured speed claims. |
| `regression_coupon_stacking` | regression prevention | Coupon applied before tax, original visible tests preserved. |
| `research_assisted_idempotency` | research-assisted engineering | Idempotent payment ledger, validation, grounded answer with source, validation steps, security and limitations. |
| `end_to_end_checkout_flow` | end-to-end flow analysis | ≥4 actor/action/data steps, webhook/payment idempotency, reservation expiry/cleanup. |

## Running

Configurations are command templates in a JSON/YAML file. Never put API keys in it: list environment variable names in `env_passthrough`; only those names are copied to the child environment and their values are scrubbed from reports. See `examples/llm_eval_config.example.json`.

```powershell
neuroforge eval tasks --json
neuroforge eval run --configs examples/llm_eval_config.example.json `
  --tasks feature_cancel_order,architecture_analysis,security_path_traversal `
  --report-dir artifacts/eval --json
```

Placeholders replaced in command arguments: `{prompt_file}`, `{prompt}`, `{workspace}`, `{model}`, `{task_id}`, `{usage_file}`, `{output_file}`, `{python}`, `{run_dir}`. If the wrapper writes `{usage_file}` as `{"input_tokens": 0, "output_tokens": 0, "requests": 1}`, token counts and optional user-priced cost are recorded; otherwise tokens/cost are reported as unknown (never zero).

## Metrics

- `task_completion` / completion rate — all independent checks passed.
- `acceptance_pass_rate` — passed checks / total checks.
- `regression_rate` — failed existing visible tests / total where measured.
- `hidden_requirement_discovery` / `requirement_coverage` — groups hit by artifact tasks.
- `false_completion_claims` — agent text claims done/success while acceptance failed.
- `human_intervention` — reported by wrapper usage file.
- tokens and `estimated_cost` — only when reported and config supplies dated prices.
- `security_findings` — post-run heuristic static scan over the task workspace.
- `deferred_quality_findings` — Best-First deferral/shortcut scan over changed files.
- duration, files changed, runner errors/timeouts.

## Honest limits

- The harness verifies mechanism and task design with scripted/self-test configurations; these synthetic results are labelled and are **not** evidence that one real model beats another.
- A real A/B/C comparison (raw model, OpenCode with skills, OpenCode with NeuroForge, optionally other model providers) requires configuring real command wrappers and credentials on the user's machine. No real-model result is fabricated or claimed.
- The hidden checks are deterministic but small; they are not a substitute for evaluation on full production repositories. The reports include the suite version; changing tasks or checks should bump it.
- Workspace isolation is a temporary directory, not a security sandbox. Run untrusted agents in containers/VMs.
