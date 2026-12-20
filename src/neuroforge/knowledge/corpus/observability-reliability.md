---
title: Observability, structured logs and safe incident response
url: https://opentelemetry.io/docs/
publisher: OpenTelemetry documentation
category: observability
---
## Logs, metrics and traces
Structured logs are machine-readable events with a timestamp, severity, service name, a correlation/request id and relevant business identifiers. A trace follows one request across services and database calls; OpenTelemetry standardises how traces, metrics and logs are produced. For a small project, JSON logs plus request ids and a few key metrics (request rate, error rate, p95 latency, queue depth, DB connections) already beat ad-hoc print statements. Never log passwords, tokens, full card numbers or medical details; redact at the logger or serialiser boundary.

## Failures and retries
Retries help only when the operation is safe to repeat. Pair retries with exponential backoff and jitter, a maximum attempt count, an overall timeout and idempotency keys for writes. Do not retry validation errors or non-idempotent payment captures without checking status first. Circuit breakers and bulkheads stop one slow dependency from consuming all workers. Background jobs need idempotent consumers and a dead-letter path so a bad message is visible instead of looping forever.

## Caching and consistency
Cache-aside is the common default: read cache, fall back to the database, populate with a TTL. Invalidate on writes where stale data is unacceptable, and always use cache keys that include tenant or user scope when data is private. Redis is fast but adds a network dependency; handle its failure gracefully rather than turning a cache outage into a site outage. Health endpoints should distinguish liveness (process alive) from readiness (can serve traffic, including database connectivity).
