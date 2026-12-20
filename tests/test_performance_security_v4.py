"""v0.4 performance measurements/query plans and security investigation workflow tests."""

from __future__ import annotations

import sqlite3
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading

from neuroforge.testing.performance import (
    BenchmarkComparator,
    PerformanceAnalyzer,
    QueryCounter,
    analyze_query_plan,
)
from neuroforge.testing.security_workflow import SecurityInvestigator


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_performance_analyzer_detects_n_plus_one_blocking_async_large_assets_and_sqlite_scan(tmp_path: Path) -> None:
    _write(
        tmp_path / "app.py",
        "import asyncio\nimport time\n\n"
        "async def fetch():\n"
        "    time.sleep(1)\n"
        "    return 1\n\n"
        "def list_orders(items):\n"
        "    rows = []\n"
        "    for item in items:\n"
        "        rows.append(Order.objects.get(id=item))\n"
        "    return rows\n",
    )
    _write(tmp_path / "static" / "huge.bin", "x" * 700_000)
    db = tmp_path / "shop.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_name TEXT, total INTEGER)")
    conn.executemany("INSERT INTO orders (customer_name, total) VALUES (?, ?)", [(f"customer-{i % 50}", i) for i in range(600)])
    conn.commit()
    conn.close()

    analyzer = PerformanceAnalyzer(tmp_path)
    report = analyzer.analyze(database=db, where_columns={"orders": ["customer_name"]})
    rules = {finding.rule for finding in report.findings}
    assert {"n_plus_one", "blocking_in_async", "large_asset", "missing_index"} <= rules
    n1 = next(f for f in report.findings if f.rule == "n_plus_one")
    assert n1.file == "app.py" and n1.line and n1.evidence
    assert report.measurements == []  # no runtime claim was fabricated by static analysis
    plan = analyze_query_plan(db, "SELECT * FROM orders WHERE customer_name = ?")
    assert plan["uses_scan"] is True and "orders" in plan["detail"].lower()
    assert "index" in plan["recommendation"].lower()
    data = report.to_dict()
    assert data["not_run"] and "runtime benchmark" in " ".join(data["not_run"]).lower()
    assert "overall_score" not in data


def test_query_counter_and_benchmark_comparator_require_real_measurements(tmp_path: Path) -> None:
    db = tmp_path / "counter.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, value TEXT)")
    counter = QueryCounter(conn)
    with counter:
        conn.execute("INSERT INTO t (value) VALUES (?)", ("a",))
        conn.execute("INSERT INTO t (value) VALUES (?)", ("b",))
        conn.execute("SELECT COUNT(*) FROM t").fetchone()
    assert counter.query_count == 3
    assert counter.duration_ms >= 0
    assert len(counter.queries) == 3
    conn.close()

    comparator = BenchmarkComparator()
    improved = comparator.compare_latencies([10.0, 11.0, 10.5, 10.2], [4.0, 4.2, 4.1, 4.3], metric="latency_ms")
    assert improved.verdict == "improved" and improved.delta_percent < -50
    assert improved.before.median == 10.35 and improved.after.median == 4.15
    assert improved.claim == "measured improvement on this workload only"
    noisy = comparator.compare_latencies([10.0, 11.0, 10.5], [10.2, 10.8, 10.4], metric="latency_ms")
    assert noisy.verdict == "no_measured_improvement"
    regressed = comparator.compare_latencies([5.0, 5.2, 5.1], [9.0, 9.1, 9.3], metric="latency_ms")
    assert regressed.verdict == "regressed"
    missing = comparator.compare_latencies([], [4.0], metric="latency_ms")
    assert missing.verdict == "insufficient_evidence" and "measurement" in missing.claim.lower()


def test_security_investigator_confirms_observed_config_and_headers_but_marks_heuristics_potential(tmp_path: Path) -> None:
    _write(
        tmp_path / "settings.py",
        "DEBUG = True\nALLOWED_HOSTS = ['*']\nCORS_ALLOW_ALL_ORIGINS = True\n",
    )
    _write(
        tmp_path / "views.py",
        "from flask import Flask\nfrom flask_login import login_required\napp = Flask(__name__)\n\n"
        "@app.route('/admin/delete')\n"
        "def admin_delete():\n"
        "    return Order.objects.all().delete()\n\n"
        "@csrf_exempt\n"
        "def callback():\n"
        "    return 'ok'\n",
    )
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        report = SecurityInvestigator(tmp_path).investigate(url=url)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    rules = {finding.rule for finding in report.findings}
    assert {"django_debug_true", "wildcard_allowed_hosts", "cors_wildcard", "csrf_exempt", "potential_missing_auth", "missing_security_header"} <= rules
    debug = next(f for f in report.findings if f.rule == "django_debug_true")
    assert debug.confirmation == "confirmed" and debug.evidence
    missing_auth = next(f for f in report.findings if f.rule == "potential_missing_auth")
    assert missing_auth.confirmation == "potential" and "authorized" in report.notes[0].lower() or "isolated" in " ".join(report.notes).lower()
    header = next(f for f in report.findings if f.rule == "missing_security_header")
    assert header.confirmation == "confirmed" and header.evidence and "content-security-policy" in header.evidence[0].lower()
    data = report.to_dict()
    assert data["confirmed"] >= 4 and data["potential"] >= 1
    assert "confirmed" in report.to_markdown().lower() and "potential" in report.to_markdown().lower()
