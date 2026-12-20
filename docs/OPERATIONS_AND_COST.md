# Cost estimation, deployment strategy and runbooks (v0.2.0)

All three capabilities operate on explicit user inputs and never pretend to know live provider prices or that a production command was executed.

## 1. Infrastructure cost estimator (`deployment.cost`)

- Input: `PriceCatalog.from_file(path)` (YAML/JSON) + `Workload(...)`.
- Four tiers: `minimum_viable`, `recommended_production`, `growth`, `high_availability` covering app servers, load balancer, managed PostgreSQL variants/replica, Redis, workers, object/log/backup storage, CDN egress, monitoring and AI API tokens.
- Each output line carries quantity, basis, unit, unit price, source, retrieval date, price type (`user_configured`/`live_snapshot`/`estimate`) and monthly cost.
- **No bundled prices** and no live price fetching. Every entry must have a non-empty `source` and `retrieved_at`; null or negative prices are rejected. `examples/pricing.template.yaml` contains comments and no invented numbers.
- **Missing prices are unknown, not zero.** A tier with unpriced resources has a partial total and `complete=false`; missing/currency-mismatched resources are listed. No FX conversion is performed.
- Partial-month costs are not prorated; taxes, support plans, labour and one-off migration effort are excluded.
- CLI:

```powershell
neuroforge cost --prices my-dated-prices.yaml --dau 5000 --storage-gb 100 --egress-gb 200 `
  --ai-input-tokens 2000000 --ai-output-tokens 500000 --background-jobs-per-day 2880 --json
```

Price catalog shape:

```yaml
currency: USD
source: "https://provider.example/pricing or quote reference"
retrieved_at: "2026-12-20"
prices:
  app_server_small: {unit: server_month, unit_price: 0.00, label: "2 vCPU / 4 GB VPS"}
  # ... one entry per resource you have actually priced
```

## 2. Deployment strategy advisor (`deployment.strategy`)

`StrategyAdvisor.recommend(StrategyContext(...))` ranks six topologies with transparent rule-based scores and cautions:

1. `single_vps` — cheapest, single point of failure; for launch/low traffic.
2. `docker_compose` — reproducible single-host containers, HTTPS proxy and off-host backups.
3. `separated_app_db` — stateless app host + managed PostgreSQL + object storage/CDN; typical web production default.
4. `managed_paas` — managed containers/PaaS with managed database; less patching, possible lock-in/cold starts.
5. `multiple_app_load_balancer` — 2+ stateless app instances, LB, shared cache, workers; when zero-downtime or traffic/load triggers exist.
6. `orchestration_ha` — multi-zone managed orchestration/Kubernetes with HA DB/replicas and DR; only when multi-region/compliance/many services and a platform-capable team justify it.

The output is a transparent heuristic over stated constraints, not a benchmark. CLI: `neuroforge deploy-strategy --team-size 2 --zero-downtime --json`. For a 6-person team with compliance/multi-region needs and five services it recommends `orchestration_ha`; for a solo low-traffic project with managed services allowed it recommends `separated_app_db`; with managed services disallowed it recommends `docker_compose`.

## 3. Operational runbook generator (`deployment.runbook`)

Generates an unexecuted Markdown/JSON template grounded in the detected stack and `DeploymentReadiness` results (including failed/unknown readiness items):

- scope/evidence and prerequisites/secrets;
- pre-deploy verification (stack-specific hints: Django check/migrate/collectstatic, DRF API smoke, Next.js/Vite build, Prisma migrate, Flutter signed builds, PostgreSQL PITR, etc.);
- backup and restore drill (RPO/RTO placeholders, isolated restore verification);
- step-by-step deployment, incremental rollout for multi-instance strategies;
- migration safety (backup first, single migration job, expand/contract, never edit applied migrations);
- health/smoke/real-browser verification;
- rollback and incident response;
- monitoring/alerting thresholds and CI/CD gates;
- open readiness gaps and evidence log template.

Every environment-specific value uses `<placeholders>`. The output explicitly states `executed=false`; it never claims readiness while failed checks remain open.

```powershell
neuroforge runbook --project . --strategy auto --team-size 2 --output runbooks/release.md
neuroforge runbook --project . --strategy separated_app_db --json
```

`auto` picks the strategy advisor result. Unknown strategy ids and missing projects fail with a clear error. Runbook tests on the sample Django fixture check the generated sections/content and require the unexecuted warning; no real deployment was performed.
