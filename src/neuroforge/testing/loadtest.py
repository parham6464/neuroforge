"""Small, dependency-free HTTP load generator with latency percentiles."""

from __future__ import annotations

import math
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Any

from ..core.models import Evidence, TestStatus, utc_now


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    index = max(0, min(len(sorted_values) - 1, math.ceil(pct / 100 * len(sorted_values)) - 1))
    return sorted_values[index]


@dataclass
class LoadResult:
    url: str
    method: str
    concurrency: int
    requests_requested: int
    requests_completed: int
    duration_s: float
    rps: float
    avg_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    status_counts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    error_rate: float = 0.0
    started_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_evidence(self) -> Evidence:
        ok = self.requests_completed > 0 and not self.errors and self.requests_completed >= self.requests_requested
        return Evidence(
            kind="load",
            name=f"load test {self.method} {self.url} (c={self.concurrency}, n={self.requests_requested})",
            status=TestStatus.PASSED if ok else TestStatus.FAILED,
            expected=f"{self.requests_requested} completed responses, 0 transport errors",
            actual=f"{self.requests_completed} completed in {self.duration_s:.2f}s, {self.rps:.1f} req/s, p95={self.p95_ms:.0f}ms, errors={len(self.errors)}",
            input_data={"url": self.url, "method": self.method, "concurrency": self.concurrency, "requests": self.requests_requested},
            details=self.to_dict(),
            duration_ms=int(self.duration_s * 1000),
            started_at=self.started_at,
        )


class LoadTester:
    def run(
        self,
        url: str,
        *,
        method: str = "GET",
        concurrency: int = 5,
        total_requests: int = 50,
        duration: float | None = None,
        timeout: float = 10.0,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
    ) -> LoadResult:
        if concurrency < 1 or (duration is None and total_requests < 1):
            raise ValueError("concurrency and total_requests must be positive")
        method = method.upper()
        if duration is not None:
            per_worker = None
            planned = 0
        else:
            per_worker = [total_requests // concurrency + (1 if i < total_requests % concurrency else 0) for i in range(concurrency)]
            planned = total_requests
        lock = threading.Lock()
        statuses: Counter[str] = Counter()
        errors: list[str] = []
        deadline = (time.perf_counter() + duration) if duration is not None else None
        started_at = utc_now()
        started = time.perf_counter()

        def one() -> tuple[float, str | None, str | None]:
            req = urllib.request.Request(url, method=method, headers={"User-Agent": "NeuroForgeLoadTest/0.1", **(headers or {})}, data=body)
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=timeout) as response:
                    response.read()
                    status = response.status
                return (time.perf_counter() - t0) * 1000, str(status), None
            except urllib.error.HTTPError as exc:
                return (time.perf_counter() - t0) * 1000, str(exc.code), None
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                return (time.perf_counter() - t0) * 1000, None, f"{type(exc).__name__}: {exc}"

        def worker(limit: int | None) -> list[tuple[float, str | None, str | None]]:
            local: list[tuple[float, str | None, str | None]] = []
            count = 0
            while True:
                if deadline is not None and time.perf_counter() >= deadline:
                    break
                if limit is not None and count >= limit:
                    break
                local.append(one())
                count += 1
            return local

        results: list[tuple[float, str | None, str | None]] = []
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = []
            for i in range(concurrency):
                futures.append(pool.submit(worker, per_worker[i] if per_worker is not None else None))
            for future in futures:
                results.extend(future.result())
        elapsed = max(time.perf_counter() - started, 1e-6)
        response_latencies: list[float] = []
        for ms, status, error in results:
            if status is not None:
                response_latencies.append(ms)
                statuses[status] += 1
            if error:
                with lock:
                    if len(errors) < 20:
                        errors.append(error)
        response_latencies.sort()
        completed = len(response_latencies)
        attempts = len(results)
        return LoadResult(
            url=url,
            method=method,
            concurrency=concurrency,
            requests_requested=planned,
            requests_completed=completed,
            duration_s=round(elapsed, 3),
            rps=round(completed / elapsed, 2),
            avg_ms=round(sum(response_latencies) / completed, 2) if completed else 0.0,
            p50_ms=round(_percentile(response_latencies, 50), 2),
            p95_ms=round(_percentile(response_latencies, 95), 2),
            p99_ms=round(_percentile(response_latencies, 99), 2),
            max_ms=round(max(response_latencies), 2) if response_latencies else 0.0,
            status_counts=dict(statuses),
            errors=errors,
            error_rate=round((attempts - completed) / attempts, 4) if attempts else 1.0,
            started_at=started_at,
        )
