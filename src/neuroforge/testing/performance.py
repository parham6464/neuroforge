"""Evidence-driven performance analysis, SQLite query counting/plans and measured comparisons."""

from __future__ import annotations

import ast
import math
import os
import sqlite3
import statistics
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..workspace import IGNORED_DIRS, read_text_safe


@dataclass
class PerformanceFinding:
    rule: str
    severity: str
    file: str
    line: int | None
    detail: str
    evidence: list[str] = field(default_factory=list)
    recommendation: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PerformanceReport:
    root: str
    findings: list[PerformanceFinding] = field(default_factory=list)
    measurements: list[dict[str, Any]] = field(default_factory=list)
    not_run: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "findings": [f.to_dict() for f in self.findings],
            "measurements": self.measurements,
            "not_run": self.not_run,
            "notes": self.notes,
            "counts_by_rule": self.counts_by_rule(),
        }

    def counts_by_rule(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for finding in self.findings:
            counts[finding.rule] = counts.get(finding.rule, 0) + 1
        return counts

    def to_markdown(self) -> str:
        lines = [
            "# Performance Investigation",
            "",
            f"- **Root:** `{self.root}`",
            f"- **Static findings:** {len(self.findings)}",
            f"- **Runtime measurements:** {len(self.measurements)}",
            "- **No optimization is claimed without comparable before/after measurements.**",
            "",
            "## Findings",
            "| Rule | Severity | File:Line | Detail | Recommendation |",
            "|---|---|---|---|---|",
        ]
        for finding in self.findings:
            loc = f"{finding.file}:{finding.line}" if finding.line else finding.file
            lines.append(f"| `{finding.rule}` | {finding.severity} | {loc} | {finding.detail.replace('|', '/')[:160]} | {finding.recommendation.replace('|', '/')[:160]} |")
        if not self.findings:
            lines.append("| — | — | — | No static performance signals detected. | — |")
        if self.not_run:
            lines += ["", "## Not run / unverified", *[f"- {item}" for item in self.not_run]]
        if self.notes:
            lines += ["", "## Notes", *[f"- {item}" for item in self.notes]]
        return "\n".join(lines) + "\n"


class QueryCounter:
    """Counts and times real SQL statements on a SQLite connection."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.queries: list[str] = []
        self.duration_ms: float = 0.0
        self._started: float | None = None
        self._previous_callback: Any = None

    @property
    def query_count(self) -> int:
        return len(self.queries)

    def _callback(self, statement: str) -> None:
        stripped = statement.strip()
        if stripped.upper().startswith(("BEGIN", "COMMIT", "END", "ROLLBACK", "SAVEPOINT", "RELEASE")):
            return
        self.queries.append(statement)

    def __enter__(self) -> QueryCounter:
        self.queries = []
        self._started = time.perf_counter()
        try:
            self._previous_callback = self.connection.set_trace_callback(self._callback)
        except AttributeError:
            self._previous_callback = None
            self.connection.set_trace_callback(self._callback)
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if self._started is not None:
            self.duration_ms = (time.perf_counter() - self._started) * 1000
        try:
            self.connection.set_trace_callback(self._previous_callback)
        except Exception:
            pass
        return False


def analyze_query_plan(database: str | Path, query: str, params: tuple[Any, ...] = ()) -> dict[str, Any]:
    conn = sqlite3.connect(str(database))
    try:
        if not params and "?" in query:
            params = tuple("__sample__" for _ in range(query.count("?")))
        rows = conn.execute("EXPLAIN QUERY PLAN " + query, params).fetchall()
        detail = "; ".join(str(row[-1]) for row in rows) or "no plan detail"
        uses_scan = "SCAN" in detail.upper()
        return {
            "query": query,
            "detail": detail,
            "rows": [list(row) for row in rows],
            "uses_scan": uses_scan,
            "recommendation": (
                "Table/index scan observed. Consider an index on the filtered column(s) only after measuring frequency, selectivity and write cost."
                if uses_scan
                else "No full table scan reported by SQLite for this query plan; verify with production-like data volume."
            ),
        }
    finally:
        conn.close()


class PerformanceAnalyzer:
    _ASSET_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".js", ".css", ".woff", ".woff2", ".ttf", ".mp4", ".webm", ".bin"}

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root).expanduser().resolve() if root else None

    def _python_files(self, root: Path) -> list[Path]:
        files: list[Path] = []
        for path in sorted(root.rglob("*.py")):
            rel_parts = set(path.relative_to(root).parts)
            if rel_parts & (IGNORED_DIRS | {".git", ".neuroforge", "node_modules", ".venv", "venv", "tests", "test", "examples", "__pycache__", "migrations", "tmp"}):
                continue
            files.append(path)
        return files

    def analyze(self, root: str | Path | None = None, *, database: str | Path | None = None, where_columns: dict[str, list[str]] | None = None, large_asset_bytes: int = 500_000) -> PerformanceReport:
        if root is None:
            if self.root is None:
                raise ValueError("performance analysis requires a project root")
            root_path = self.root
        else:
            root_path = Path(root).expanduser().resolve()
        report = PerformanceReport(root=str(root_path))
        seen_perf: set[tuple[str, str, int | None, str]] = set()

        def add_perf(rule: str, severity: str, rel: str, line: int | None, detail: str, evidence: list[str], recommendation: str) -> None:
            key = (rule, rel, line, detail)
            if key in seen_perf:
                return
            seen_perf.add(key)
            report.findings.append(PerformanceFinding(rule, severity, rel, line, detail, evidence, recommendation))

        for path in self._python_files(root_path):
            rel = path.relative_to(root_path).as_posix()
            source = read_text_safe(path) or ""
            try:
                tree = ast.parse(source)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and isinstance(node, ast.AsyncFunctionDef):
                    for child in ast.walk(node):
                        if not isinstance(child, ast.Call):
                            continue
                        func = child.func
                        name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
                        if name in {"sleep", "get", "post", "put", "delete", "urlopen", "run"} and not any(isinstance(parent, ast.Await) for parent in []):
                            # time.sleep, requests.*, urllib.request.urlopen inside async def are blocking candidates.
                            is_sleep = name == "sleep" and isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "time"
                            is_network = name in {"get", "post", "put", "delete", "urlopen"} and isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in {"requests", "urllib"}
                            if is_sleep or is_network:
                                add_perf(
                                    "blocking_in_async", "medium", rel, child.lineno,
                                    f"blocking call {name}() inside async function {node.name}()",
                                    [f"{rel}:{child.lineno}: {source.splitlines()[child.lineno - 1].strip()[:160]}"],
                                    "Use an async client/sleep or run blocking work in a bounded worker thread; verify latency under concurrency.",
                                )
                if isinstance(node, (ast.For, ast.While)):
                    for child in ast.walk(node):
                        if not isinstance(child, ast.Call):
                            continue
                        func = child.func
                        chain = ""
                        if isinstance(func, ast.Attribute):
                            chain = func.attr
                            base = func.value
                            if isinstance(base, ast.Attribute):
                                chain = base.attr + "." + chain
                        if chain in {"objects.get", "objects.filter", "objects.all", "objects.first", "objects.exclude", "queryset.get", "queryset.filter", "session.query", "execute", "find_one"}:
                            add_perf(
                                "n_plus_one", "medium", rel, child.lineno,
                                f"database-like lookup '{chain}' inside a loop",
                                [f"{rel}:{child.lineno}: {source.splitlines()[child.lineno - 1].strip()[:160]}"],
                                "Batch/prefetch related rows and measure query count before and after with QueryCounter or ORM query instrumentation.",
                            )
                            break
        # Large static assets.
        for current, dirs, names in os.walk(root_path):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and d not in {".git", ".neuroforge", "node_modules", ".venv", "venv"})
            for name in sorted(names):
                path = Path(current) / name
                rel = path.relative_to(root_path).as_posix()
                parts = set(Path(rel).parts)
                if path.suffix.lower() in {".zip", ".tar", ".gz", ".tgz", ".rar", ".7z", ".bak"}:
                    continue
                if path.suffix.lower() not in self._ASSET_EXTS and not (parts & {"static", "assets", "public"}):
                    continue
                try:
                    size = path.stat().st_size
                except OSError:
                    continue
                if size > large_asset_bytes:
                    add_perf(
                        "large_asset", "low", rel, None,
                        f"static asset is {size:,} bytes (threshold {large_asset_bytes:,})",
                        [f"{rel}: {size} bytes"],
                        "Measure transfer/decoding impact; compress, resize or split the asset only if it affects real user metrics.",
                    )
        # Missing SQLite indexes from schema + configured workload columns.
        if database:
            db_path = Path(database)
            if not db_path.is_absolute():
                db_path = root_path / db_path
            if db_path.is_file():
                conn = sqlite3.connect(str(db_path))
                try:
                    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                    for table, columns in (where_columns or {}).items():
                        if table not in tables:
                            continue
                        indexed_first: set[str] = set()
                        for index_row in conn.execute(f"PRAGMA index_list('{table}')").fetchall():
                            index_name = index_row[1]
                            for info in conn.execute(f"PRAGMA index_info('{index_name}')").fetchall():
                                if info[2]:
                                    indexed_first.add(info[2])
                        for column in columns:
                            if column in indexed_first:
                                continue
                            sample_query = f"SELECT * FROM {table} WHERE {column} = ?"
                            plan = analyze_query_plan(db_path, sample_query, ("sample",))
                            report.findings.append(
                                PerformanceFinding(
                                    "missing_index", "medium", db_path.name, None,
                                    f"no SQLite index starts with {table}.{column}; sample plan: {plan['detail']}",
                                    [f"table={table}", f"column={column}", f"query plan: {plan['detail']}"],
                                    f"Measure this query on realistic data, then consider CREATE INDEX on {table}({column}); evaluate write/storage trade-offs.",
                                )
                            )
                finally:
                    conn.close()
        report.not_run.append("runtime benchmark: no before/after timing measured; static findings require measurement before optimization.")
        report.not_run.append("production-like load, memory profiling and browser performance traces were not executed unless separately provided.")
        report.notes.append("Static patterns are investigation leads, not proof of a bottleneck.")
        return report


@dataclass
class LatencyStats:
    count: int
    minimum: float
    maximum: float
    mean: float
    median: float
    p95: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BenchmarkComparison:
    metric: str
    before: LatencyStats
    after: LatencyStats
    delta_percent: float | None
    verdict: str
    claim: str

    def to_dict(self) -> dict[str, Any]:
        return {"metric": self.metric, "before": self.before.to_dict(), "after": self.after.to_dict(), "delta_percent": self.delta_percent, "verdict": self.verdict, "claim": self.claim}


class BenchmarkComparator:
    @staticmethod
    def _stats(samples: list[float]) -> LatencyStats | None:
        values = [float(x) for x in samples if isinstance(x, (int, float)) and math.isfinite(float(x))]
        if not values:
            return None
        ordered = sorted(values)
        p95_index = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
        return LatencyStats(count=len(ordered), minimum=round(ordered[0], 4), maximum=round(ordered[-1], 4), mean=round(statistics.fmean(ordered), 4), median=round(statistics.median(ordered), 4), p95=round(ordered[p95_index], 4))

    def compare_latencies(self, before: list[float], after: list[float], *, metric: str = "latency_ms") -> BenchmarkComparison:
        before_stats = self._stats(before)
        after_stats = self._stats(after)
        if before_stats is None or after_stats is None:
            placeholder = LatencyStats(0, 0.0, 0.0, 0.0, 0.0, 0.0)
            return BenchmarkComparison(metric, before_stats or placeholder, after_stats or placeholder, None, "insufficient_evidence", "Insufficient measurement evidence; no optimization or regression claim is valid.")
        delta = round((after_stats.median - before_stats.median) / before_stats.median * 100, 2) if before_stats.median != 0 else None
        if after_stats.median <= before_stats.median * 0.9:
            verdict, claim = "improved", "measured improvement on this workload only"
        elif after_stats.median >= before_stats.median * 1.1:
            verdict, claim = "regressed", "measured regression on this workload; investigate before keeping the change"
        else:
            verdict, claim = "no_measured_improvement", "no measured improvement beyond the 10% threshold; do not claim optimization"
        return BenchmarkComparison(metric, before_stats, after_stats, delta, verdict, claim)


__all__ = ["BenchmarkComparator", "BenchmarkComparison", "LatencyStats", "PerformanceAnalyzer", "PerformanceFinding", "PerformanceReport", "QueryCounter", "analyze_query_plan"]
