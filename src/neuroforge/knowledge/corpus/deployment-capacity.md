---
title: Deployment readiness, workers and capacity planning
url: https://docs.gunicorn.org/en/stable/design.html
publisher: Gunicorn and PostgreSQL documentation
category: deployment
---
## Application servers and workers
A synchronous WSGI worker handles one request at a time. Gunicorn's common starting heuristic is (2 x CPU cores) + 1 workers, then measure: memory per worker, average and p95 response time, and error rate decide the real number. Async workers help with slow I/O-bound upstream calls, not with CPU-heavy rendering. Keep request timeouts and proxy timeouts consistent. Database connections multiply with workers: total connections must stay below the database's max_connections with headroom for migrations, admin and monitoring. Use a connection pooler or fewer workers rather than exhausting PostgreSQL connections.

## Little's Law and capacity numbers
For a stable system, concurrent requests L = throughput (requests per second) x average response time in seconds. Demand in RPS can be estimated from daily active users x requests per session / active seconds, multiplied by a peak factor. Distinguish registered users, daily active users, concurrent online users, concurrent requests and queued work. Without a load test all numbers are estimates; label them with assumptions, run a controlled load test in an isolated environment, and keep a safety margin (for example plan for 60-70% of measured capacity).

## Production readiness checklist
Run with DEBUG off and a real secret manager or environment variables. Serve only over HTTPS with HSTS at the proxy. Set secure cookies. Configure allowed hosts and CSRF trusted origins. Automate database migrations as a deliberate deploy step, not on every process start. Take backups automatically, store them off the server, and actually restore one periodically. Add health/readiness endpoints, structured logs, error monitoring and alerts. Supervise processes (systemd, Docker restart policy) and document rollback. Static and media files belong on a CDN or object storage, not on the app server's local disk.
