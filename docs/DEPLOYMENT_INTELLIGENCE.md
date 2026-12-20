# Deployment & Capacity Intelligence

The purpose is to give a defensible, assumption-explicit estimate and a staged growth path, not a marketing user count. All arithmetic lives in `deployment.capacity` and is tested in `tests/test_deployment.py`.

## 1. Capacity estimator (`CapacityPlanner`)

### Inputs (`CapacityInputs`)

One of registered users / MAU / DAU; requests per session (default 20); peak window hours (8); peak factor (3); average response seconds (0.25); app workers (4); threads per worker (1); CPU cores; RAM GB; DB `max_connections` (100); DB connections per worker (2); safety margin (0.7); optional measured RPS and p95 latency; optional active concurrency limit.

### Formulas

- DAU source:
  - DAU provided → used directly.
  - MAU only → `DAU = MAU × 0.20` (stated planning assumption).
  - Registered only → `DAU = registered × 0.10` (stated planning assumption).
- Peak-window traffic:
  - `per_user_peak_rps = requests_per_session / (peak_window_hours × 3600) × peak_factor`
  - `expected_peak_rps = DAU × per_user_peak_rps` (when demand inputs exist)
- Worker throughput:
  - `theoretical_worker_rps = app_workers × threads_per_worker / avg_response_seconds`
  - `planned_rps = theoretical_worker_rps × safety_margin`
- If measured throughput exists:
  - `confidence = "measured"`
  - `sustainable_rps = measured_rps × safety_margin`
- Else:
  - `confidence = "calculations_only"` with validation text saying no load test was executed.
- `supported_dau_estimate = sustainable_or_planned_rps / per_user_peak_rps` (also uses assumptions; labelled as an estimate).
- `max_concurrent_requests_at_planning_rps = planned_rps × avg_response_seconds` (Little's Law).
- `db_connections_required = app_workers × threads_per_worker × db_connections_per_worker`; headroom = `max_connections − required`.
- `headroom_vs_expected_peak` = expected peak / capacity expressed as percentage used.

### Distinctions preserved

Registered users ≠ MAU ≠ DAU ≠ concurrent online users ≠ concurrent requests ≠ queued work. Assumptions are stored in `estimate.assumptions`; all numbers include a basis string in `estimate.estimates[...]["basis"]`.

### Bottleneck warnings

- Required DB connections > 80% of `max_connections`.
- RAM per worker < 0.5 GB.
- Expected peak exceeds planned/measured capacity.
- Average response time > 1 second (synchronous workers become expensive).

### Confidence rules

`"measured"` only when `measured_rps` is supplied (e.g. from `LoadTester.run(...).rps`, as in `scripts/live_verification.py`). `CapacityPlanner` itself does not execute a load test; callers must run one separately. No capacity figure is presented as guaranteed.

### Live example

From [`live_verification.json`](evidence/live_verification.json): loopback load test on the demo store `GET /api/products` (c=8, n=80) measured **120.17 req/s**, p95 **61.78 ms**, 0 errors. Feeding that into `CapacityPlanner` with 5,000 DAU inputs produced `confidence="measured"`, `sustainable_rps=84.12` (70% margin), estimated supported DAU ≈ 40,377 under the stated assumptions. The test machine and the demo's trivial endpoint make this an illustrative measurement, not a production promise.

### CLI

```powershell
neuroforge capacity --dau 5000 --workers 4 --threads 1 --avg-response 0.25 --db-max-connections 100 --json
neuroforge capacity --dau 5000 --measured-rps 120 --measured-p95 62 --json
```

`neuroforge loadtest URL -n 80 -c 8 --json` records throughput/percentiles that can be fed back via `--measured-rps`.

## 2. Runtime analyzer (`DeploymentAnalyzer`)

Scans up to 400 modest files (skipping `.neuroforge`, `.venv`, `node_modules`, `.git`, `tests`) for signals of: worker/process configuration (gunicorn, uvicorn, celery, `workers=`, `WEB_CONCURRENCY`, pm2), cache/queue (redis, celery, rabbitmq, rq, sidekiq, bullmq), static/media handling (collectstatic, whitenoise, s3, boto3, CDN), external API calls (rate-limit relevance), template/static directories, and database technologies from the architecture profile. Returns lists of file references per category as **hints**, not proof.

## 3. Deployment readiness (`DeploymentReadiness`)

Checks actual files and reports `pass` / `fail` / `unknown` with evidence for each item:

| Item | Evidence used |
|---|---|
| `env_secrets` | source files reading environment variables (`os.environ`/`getenv`/`process.env`) |
| `env_docs` | `.env.example` / `.env.sample` present |
| `gitignore_env` | `.gitignore` covers `.env` patterns |
| `debug_off` | Django-style settings do not enable explicit debug flags |
| `allowed_hosts` | settings do not contain wildcard allowed hosts |
| `secure_cookie` | explicit secure cookie/session settings in settings |
| `docker` | Dockerfile / compose present |
| `ci` | `.github/workflows/*` present |
| `reverse_proxy` | nginx/Caddy/Traefik config present in repo (else `unknown`: may be managed by host/PaaS) |
| `health_endpoint` | code references health/readiness endpoints |
| `logging` | logging configuration/structured logging hints |
| `backups` | backup/dump/restore references in repo (else configure operationally) |
| `tests` | test files exist |

`neuroforge deploy-review` combines architecture, readiness, runtime hints, scaling roadmap and technology radar.

## 4. Scaling roadmap (`ScalingRoadmap`)

Six stages with explicit triggers; Kubernetes appears only at stage 6 and is explicitly discouraged before team/service size and measured needs justify it:

1. Single VPS + Docker Compose (early launch; verified backups).
2. Separate managed database + object storage/CDN + off-server backups (when DB competes for server resources or single-server risk is unacceptable).
3. Redis cache/queue + background workers (slow I/O, scheduled jobs, rising p95).
4. Multiple app servers behind a load balancer + shared state + connection pooler (measured single-server saturation with <30% headroom or zero-downtime deploys needed).
5. Read replicas / reporting separation / partitioning (reporting or read load slows primary writes).
6. High availability, multi-zone failover, orchestration/autoscaling, DR drills (when downtime/compliance cost exceeds operational complexity).

## 5. v0.2.0 additions: cost, strategy and runbooks

- **Cost estimator** (`deployment.cost.CostEstimator`, CLI `neuroforge cost --prices <dated.yaml>`): consumes a user-supplied price catalog with mandatory source/date per price; four tiers (minimum viable, recommended production, growth, high availability); missing or currency-mismatched prices are reported as unknown with a partial total, never zero; no FX conversion and no invented provider prices. `examples/pricing.template.yaml` contains no numbers. See `docs/OPERATIONS_AND_COST.md`.
- **Extended capacity**: optional background job arrival/workers/backlog growth, WebSocket memory, RAM requirement, network Mbps, DB queries/second and query p95 share; saturation view identifies the tightest resource at stated peak. Existing outputs unchanged when new inputs are omitted.
- **Deployment strategy advisor** (`deployment.strategy.StrategyAdvisor`, CLI `deploy-strategy`): six topologies scored from stated constraints/measured loads with cautions; recommends orchestration/HA only when justified.
- **Runbook generator** (`deployment.runbook.RunbookGenerator`, CLI `runbook`): unexecuted Markdown/JSON template grounded in detected stack + readiness gaps, with placeholders for environment-specific values, stack hints (Django/DRF/Next.js/Vite/Prisma/Flutter/PostgreSQL), backup/restore drill, migration safety, smoke/browser verification, rollback, monitoring and evidence log.
- **Not implemented:** fetching live provider prices, automated deployment execution, Prometheus/Redis metric scraping, Kubernetes manifest synthesis, automated load orchestration against staging. Runbooks are templates; no production deployment was performed.
