"""Real-world testing engine tests: DB test data, runners, API probes, security, load, quality gate."""

from __future__ import annotations

import http.server
import json
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

from examples.demo_store.server import serve_in_thread
from neuroforge.core.models import Evidence, Finding, TestStatus
from neuroforge.errors import UnsafeTestDatabaseError
from neuroforge.testing.api import ApiProbe, FieldSpec, InputVariationGenerator
from neuroforge.testing.loadtest import LoadTester
from neuroforge.testing.quality_gate import QualityGate
from neuroforge.testing.runner import CommandTestRunner, parse_pytest_summary
from neuroforge.testing.security import SecurityHeaders, SecurityScanner
from neuroforge.testing.testdata import TestDataManager

USER_SCHEMA = """
CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT UNIQUE);
CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id), body TEXT NOT NULL);
"""


@pytest.fixture()
def live_demo(tmp_path: Path):
    server, _thread, base_url = serve_in_thread(tmp_path / "live.sqlite")
    try:
        yield base_url
    finally:
        server.shutdown()
        server.server_close()


# --------------------------------------------------------------------------- TestDataManager
def test_testdata_persists_to_real_database_and_verifies_through_new_connection(tmp_path: Path) -> None:
    db = TestDataManager(tmp_path / "testdb", run_id="run-alpha-001", schema_sql=USER_SCHEMA)
    try:
        user_id = db.create("users", {"name": "Sara", "email": "sara@example.test"})
        note_id = db.create("notes", {"user_id": user_id, "body": "first note"})
        assert isinstance(user_id, int) and user_id > 0 and note_id > 0
        persisted = db.fetch_persisted("users", user_id)
        assert persisted == {"id": user_id, "name": "Sara", "email": "sara@example.test"}
        ok, actual = db.verify_persisted("users", user_id, {"name": "Sara"})
        assert ok and actual["email"] == "sara@example.test"
        assert db.update("users", user_id, {"name": "Sarah"}) == 1
        assert db.fetch_persisted("users", user_id)["name"] == "Sarah"
        ok_mismatch, _ = db.verify_persisted("users", user_id, {"name": "Wrong"})
        assert ok_mismatch is False
        with pytest.raises(sqlite3.IntegrityError):
            db.create("users", {"name": "Duplicate", "email": "sara@example.test"})
        manifest = json.loads(Path(db.manifest_path).read_text(encoding="utf-8"))
        assert manifest["run_id"] == "run-alpha-001"
        assert [r["action"] for r in manifest["rows"]] == ["insert", "insert", "update"]
        assert all(r["run_id"] == "run-alpha-001" for r in manifest["rows"])
        assert db.db_path.exists()
    finally:
        report = db.cleanup()
    assert report.db_file_removed is True and report.verified_rows_gone is True
    assert report.removed_by_table == {"users": 1, "notes": 1}
    assert not db.db_path.exists()
    saved = json.loads(Path(report.manifest_path).read_text(encoding="utf-8"))
    assert saved["cleanup"]["db_file_removed"] is True and "cleaned_at" in saved
    # cleanup is idempotent and can be reported again without touching anything
    again = db.cleanup()
    assert again.db_file_removed is True and again.verified_rows_gone is True


def test_testdata_context_manager_cleans_up_after_failure(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError):
        with TestDataManager(tmp_path / "testdb", schema_sql=USER_SCHEMA) as db:
            user_id = db.create("users", {"name": "Ali", "email": "ali@example.test"})
            assert db.fetch_persisted("users", user_id)["name"] == "Ali"
            raise RuntimeError("assertion failed in the middle of the test")
    assert not db.db_path.exists()
    assert db.manifest_path.exists()
    manifest = json.loads(db.manifest_path.read_text(encoding="utf-8"))
    assert manifest["cleanup"]["db_file_removed"] is True and manifest["cleanup"]["verified_rows_gone"] is True


def test_cleanup_is_scoped_to_the_disposable_database_of_this_run(tmp_path: Path) -> None:
    base = tmp_path / "testdb"
    first = TestDataManager(base, run_id="run-one-001", schema_sql=USER_SCHEMA)
    second = TestDataManager(base, run_id="run-two-002", schema_sql=USER_SCHEMA)
    first.create("users", {"name": "A", "email": "a@example.test"})
    b = second.create("users", {"name": "B", "email": "b@example.test"})
    assert first.db_path != second.db_path
    first.cleanup()
    assert not first.db_path.exists()
    assert second.db_path.exists()
    assert second.fetch_persisted("users", b) == {"id": b, "name": "B", "email": "b@example.test"}
    assert second.manifest_path.exists() and first.manifest_path.exists()
    second.cleanup()
    assert not second.db_path.exists()


def test_testdata_refuses_production_and_invalid_identifiers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(UnsafeTestDatabaseError):
        TestDataManager(tmp_path / "db", env={"NEUROFORGE_ENV": "production"})
    with pytest.raises(UnsafeTestDatabaseError):
        TestDataManager(tmp_path / "production-data")
    monkeypatch.setenv("NEUROFORGE_ENV", "staging")
    with pytest.raises(ValueError):
        TestDataManager(tmp_path / "db", run_id="bad id!")
    db = TestDataManager(tmp_path / "db", schema_sql=USER_SCHEMA)
    try:
        with pytest.raises(ValueError):
            db.create("users; DROP TABLE users", {"name": "x"})
        with pytest.raises(ValueError):
            db.create("users", {"name": "x"} | {"bad-column": 1})
        assert db.manifest == []
    finally:
        db.cleanup()


def test_testdata_transaction_rollback_and_commit(tmp_path: Path) -> None:
    with TestDataManager(tmp_path / "testdb", schema_sql=USER_SCHEMA) as db:
        with pytest.raises(ZeroDivisionError):
            with db.transaction() as conn:
                conn.execute("INSERT INTO users (name, email) VALUES (?, ?)", ("Rolled Back", "rollback@example.test"))
                raise ZeroDivisionError("simulated failure mid-transaction")
        conn = sqlite3.connect(str(db.db_path))
        try:
            rows = conn.execute("SELECT name FROM users").fetchall()
            assert rows == []
            with db.transaction() as tx:
                tx.execute("INSERT INTO users (name, email) VALUES (?, ?)", ("Committed", "commit@example.test"))
            rows = conn.execute("SELECT name FROM users").fetchall()
            assert rows == [("Committed",)]
        finally:
            conn.close()


# --------------------------------------------------------------------------- CommandTestRunner
def test_parse_pytest_summary_counts() -> None:
    output = "....F..s [100%]\n1 failed, 6 passed, 1 skipped, 2 warnings in 0.42s\n"
    assert parse_pytest_summary(output) == {"failed": 1, "passed": 6, "skipped": 1}
    assert parse_pytest_summary("3 passed in 0.01s") == {"passed": 3}
    assert parse_pytest_summary("no tests ran") == {}


def test_runner_executes_real_passing_and_failing_pytest(tmp_path: Path) -> None:
    (tmp_path / "test_ok.py").write_text("def test_math():\n    assert 2 + 2 == 4\n", encoding="utf-8")
    (tmp_path / "test_bad.py").write_text("def test_math_is_wrong_here():\n    assert 2 + 2 == 5\n", encoding="utf-8")
    (tmp_path / "test_empty.py").write_text("# no tests in this file\n", encoding="utf-8")
    runner = CommandTestRunner(default_timeout=60)
    passed = runner.run([sys.executable, "-m", "pytest", "-q", "test_ok.py"], cwd=tmp_path)
    assert passed.kind == "command" and passed.status == TestStatus.PASSED
    assert passed.details["exit_code"] == 0 and passed.details["counts"] == {"passed": 1}
    failed = runner.run([sys.executable, "-m", "pytest", "-q", "test_bad.py"], cwd=tmp_path)
    assert failed.status == TestStatus.FAILED and failed.details["counts"]["failed"] == 1
    assert "failed=1" in failed.actual and "AssertionError" in failed.details["stdout_tail"]
    empty = runner.run([sys.executable, "-m", "pytest", "-q", "test_empty.py"], cwd=tmp_path)
    assert empty.status == TestStatus.FAILED and "no tests" in empty.actual
    missing = runner.run(["definitely-not-a-real-executable-xyz"], cwd=tmp_path)
    assert missing.status == TestStatus.BLOCKED and "not found" in missing.actual


def test_runner_handles_timeout_and_string_commands(tmp_path: Path) -> None:
    (tmp_path / "test_slow.py").write_text("import time\n\ndef test_slow():\n    time.sleep(3)\n", encoding="utf-8")
    runner = CommandTestRunner()
    timed_out = runner.run([sys.executable, "-m", "pytest", "-q", "test_slow.py"], cwd=tmp_path, timeout=2)
    assert timed_out.status == TestStatus.FAILED and "timed out" in timed_out.actual and timed_out.details["timed_out"] is True
    (tmp_path / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    via_string = runner.run(f'"{sys.executable}" -m pytest -q test_ok.py', cwd=tmp_path, timeout=60)
    assert via_string.status == TestStatus.PASSED, via_string.actual


# --------------------------------------------------------------------------- input variation & API probe
def test_input_variation_generator_covers_the_important_classes() -> None:
    fields = [
        FieldSpec("name", "string", max_length=40),
        FieldSpec("email", "string", format="email"),
        FieldSpec("age", "integer", min=18, max=99),
        FieldSpec("plan", "string", enum=["free", "pro"]),
        FieldSpec("agreed", "boolean"),
        FieldSpec("note", "string", required=False),
        FieldSpec("api_key", "string", min_length=8, max_length=16, unicode_ok=False),
    ]
    cases = InputVariationGenerator(fields).generate()
    names = [c.name for c in cases]
    assert len(names) == len(set(names))
    required = {"valid_payload", "empty_object", "malformed_json", "missing_name", "missing_email", "missing_api_key", "null_email", "empty_name", "oversized_name", "bad_format_email", "wrong_type_age", "below_min_age", "above_max_age", "wrong_type_agreed", "bad_enum_plan", "unicode_name"}
    assert required <= set(names), required - set(names)
    by_name = {c.name: c for c in cases}
    assert by_name["valid_payload"].expect_valid and by_name["valid_payload"].payload["email"] == "user@example.com"
    assert by_name["valid_payload"].payload["note"] == "sample"  # all fields supplied in the valid payload
    assert "missing_note" not in names, "optional fields are never reported as missing"
    assert by_name["missing_email"].payload is not None and "email" not in by_name["missing_email"].payload
    assert by_name["below_min_age"].payload["age"] == 17 and by_name["above_max_age"].payload["age"] == 100
    assert by_name["bad_enum_plan"].payload["plan"] == "__not_a_valid_option__"
    assert by_name["malformed_json"].raw_body.startswith("{")
    assert "unicode_name" in by_name and "unicode_api_key" not in by_name  # ascii-only field
    assert by_name["unicode_name"].expect_valid and "تست" in by_name["unicode_name"].payload["name"]


def test_api_probe_runs_real_variations_against_demo_store(live_demo: str) -> None:
    fields = [
        FieldSpec("customer_name", "string", min_length=2, max_length=80, unicode_ok=False),
        FieldSpec("phone", "string", format="phone", unicode_ok=False),
        FieldSpec("product_id", "integer", min=1),
        FieldSpec("quantity", "integer", min=1, max=10),
        FieldSpec("idempotency_key", "string", min_length=8, max_length=64, unicode_ok=False),
    ]
    evidence = ApiProbe().run_variations(live_demo, "/api/orders", fields, timeout=10)
    assert len(evidence) >= 25
    failed = [e for e in evidence if e.status != TestStatus.PASSED]
    assert failed == [], [(e.name, e.actual) for e in failed[:5]]
    assert all(e.kind == "api" for e in evidence)
    names = {e.name.split("api/orders ")[-1] for e in evidence}
    assert {"[valid_payload]", "[missing_phone]", "[malformed_json]", "[bad_format_phone]", "[above_max_quantity]", "[oversized_customer_name]", "[wrong_type_product_id]"} <= names
    # Valid payload created exactly one real order; invalid payloads created none.
    products_response = ApiProbe().request("GET", live_demo + "/api/products")
    assert products_response.status == 200
    payload = json.loads(products_response.body)
    stock = {p["id"]: p["stock"] for p in payload["products"]}
    assert stock[1] == 11  # seed was 12; exactly one accepted valid request


def test_api_probe_flags_accepted_invalid_input_and_server_errors() -> None:
    class AlwaysOk(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            self.rfile.read(length)
            body = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            return

    class Always500(AlwaysOk):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            self.rfile.read(length)
            self.send_response(500)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

    def run_server(handler_cls):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server, f"http://127.0.0.1:{server.server_address[1]}"

    ok_server, ok_base = run_server(AlwaysOk)
    err_server, err_base = run_server(Always500)
    try:
        fields = [FieldSpec("email", "string", format="email")]
        accepted = ApiProbe().run_variations(ok_base, "/accept", fields, expected_valid=(200,))
        by_name = {e.name.split("[")[-1].rstrip("]"): e for e in accepted}
        assert by_name["valid_payload"].status == TestStatus.PASSED
        assert by_name["missing_email"].status == TestStatus.FAILED
        assert "invalid input was accepted" in by_name["missing_email"].actual
        broken = ApiProbe().run_variations(err_base, "/accept", fields, expected_valid=(200,))
        assert all(e.status == TestStatus.FAILED for e in broken)
        assert any("server error instead of validation error" in e.actual for e in broken if "valid_payload" not in e.name)
        network = ApiProbe().run_variations("http://127.0.0.1:9", "/unreachable", fields, timeout=2)
        assert all(e.status == TestStatus.FAILED and e.details["http_status"] is None for e in network)
    finally:
        ok_server.shutdown()
        ok_server.server_close()
        err_server.shutdown()
        err_server.server_close()


# --------------------------------------------------------------------------- security scanning
def test_security_scanner_detects_synthetic_secrets_and_ignores_placeholders() -> None:
    scanner = SecurityScanner()
    aws_key = "AKIA" + "ABCDEFGHIJKLMNOP"
    gh_token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0" * 2
    private_header = "-----BEGIN " + "RSA PRIVATE KEY-----"
    text = "\n".join(
        [
            "AWS_ACCESS_KEY_ID = '" + aws_key + "'",
            "token = '" + gh_token + "'",
            "'" + private_header + "'",
            "api_key = '" + "a1b2c3d4e5f6g7h8i9j0" + "'",
            "api_key = 'your_api_key_here_123456'",  # placeholder: ignored
            "password = os.environ['DB_PASSWORD']",
            "secret = 'a1b2c3d4e5f6g7h8i9j0'  # nf: allow",
        ]
    )
    findings = scanner.scan_text(text, "config.py")
    secret_findings = [f for f in findings if f.category == "secret"]
    assert len(secret_findings) == 4, [(f.line, f.title) for f in secret_findings]
    assert all(f.blocks_completion and f.severity in {"critical", "high"} for f in secret_findings)
    assert {f.line for f in secret_findings} == {1, 2, 3, 4}


def test_static_scanner_finds_dangerous_patterns_only_in_code() -> None:
    scanner = SecurityScanner()
    code = "\n".join(
        [
            "# " + "eval(" + "user) in a comment is not flagged",
            "result = " + "eval(" + "user_input)",
            "import subprocess",
            "subprocess.run(cmd, shell" + "=True)",
            "data = " + "yaml." + "load(open(path))",
            "cursor.execute(f'SELECT * FROM users WHERE id = {user_id}')",
            "DEBUG" + " = True",
            "ALLOWED_HOSTS = ['*']",
            "import pickle",
            "pickle." + "loads(payload)",
        ]
    )
    findings = scanner.scan_text(code, "app/settings.py")
    rules = {f.title for f in findings}
    assert any("yaml.load" in r for r in rules)
    assert any("DEBUG" in r for r in rules)
    assert any("wildcard ALLOWED_HOSTS" in r for r in rules)
    assert any("parameterized" in r for r in rules)
    assert any("shell=True" in r for r in rules)
    assert any("pickle" in r for r in rules)
    assert all(not f.blocks_completion for f in findings)
    assert not any("comment" in f.evidence[0] for f in findings)
    js = "el." + "innerHTML = userInput;\nconst x = " + "dangerouslySetInnerHTML" + "({});\n"
    js_findings = scanner.scan_text(js, "app.js")
    js_rules = {f.title for f in js_findings}
    js_messages = " ".join(f.message for f in js_findings)
    assert any("innerHTML" in r for r in js_rules) and "static.js-dangerous-html" in js_messages and "static.js-innerhtml" in js_messages
    assert scanner.scan_text("def add(a, b):\n    return a + b\n", "safe.py") == []


def test_security_scan_files_skips_tests_examples_and_own_codebase_is_clean(tmp_path: Path, repo_root: Path) -> None:
    project = tmp_path / "proj"
    (project / "app").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "app" / "views.py").write_text("def view():\n    return " + "eval(" + "request.data)\n", encoding="utf-8")
    (project / "tests" / "test_x.py").write_text("token = '" + "ghp_" + "A" * 36 + "'\n", encoding="utf-8")
    findings = SecurityScanner().scan_files(project)
    assert findings and all(not (f.file or "").startswith("tests/") for f in findings)
    own = SecurityScanner().scan_files(repo_root)
    high = [f for f in own if f.severity in {"critical", "high"}]
    assert high == [], [(f.title, f.file, f.line) for f in high]


def test_security_headers_assessment() -> None:
    assessment = SecurityHeaders().assess({"Content-Type": "text/html"}, https=True)
    missing = {m["header"] for m in assessment.missing}
    assert {"content-security-policy", "x-content-type-options", "referrer-policy", "Strict-Transport-Security"} <= missing
    assert len(assessment.findings) >= 4
    complete = SecurityHeaders().assess(
        {
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
        },
        https=True,
    )
    assert complete.findings == [] and complete.missing == []
    assert "strict-transport-security" in complete.present and "content-security-policy" in complete.present
    http_only = SecurityHeaders().assess({}, https=False)
    assert "Strict-Transport-Security" not in {m["header"] for m in http_only.missing}


# --------------------------------------------------------------------------- load tester
def test_load_tester_measures_real_local_throughput(live_demo: str) -> None:
    result = LoadTester().run(live_demo + "/healthz", concurrency=4, total_requests=16, timeout=5)
    assert result.requests_completed == 16 and result.requests_requested == 16
    assert result.errors == [] and result.status_counts == {"200": 16}
    assert result.rps > 0 and result.p50_ms <= result.p95_ms <= result.p99_ms <= result.max_ms
    assert result.avg_ms > 0 and result.duration_s > 0
    evidence = result.to_evidence()
    assert evidence.kind == "load" and evidence.status == TestStatus.PASSED
    assert evidence.details["requests_completed"] == 16


def test_load_tester_reports_errors_against_unreachable_target_and_duration_mode(live_demo: str) -> None:
    dead = LoadTester().run("http://127.0.0.1:9/nope", concurrency=2, total_requests=3, timeout=1)
    assert dead.requests_completed == 0 and len(dead.errors) == 3 and dead.error_rate == 1.0
    assert dead.to_evidence().status == TestStatus.FAILED
    timed = LoadTester().run(live_demo + "/healthz", concurrency=2, duration=0.35, timeout=5)
    assert timed.requests_completed >= 2 and timed.duration_s >= 0.3 and not timed.errors


# --------------------------------------------------------------------------- quality gate
def _evidence(kind: str, status: TestStatus, name: str = "tests: pytest", **details) -> Evidence:
    return Evidence(kind=kind, name=name, status=status, actual="ok", details=details)


def test_quality_gate_pass_fail_and_incomplete() -> None:
    gate = QualityGate()
    passed = gate.evaluate([_evidence("command", TestStatus.PASSED, details={"counts": {"passed": 3}})], [], require_tests=True)
    assert passed.status == "PASS" and passed.summary.startswith("all required checks")
    assert gate.evaluate([], [], require_tests=True).status == "INCOMPLETE"
    assert gate.evaluate([_evidence("command", TestStatus.FAILED)], [], require_tests=True).status == "FAIL"
    lint_only = gate.evaluate([_evidence("command", TestStatus.PASSED, name="lint: ruff", role="lint")], [], require_tests=True)
    assert lint_only.status == "INCOMPLETE"
    blocked = gate.evaluate([_evidence("browser", TestStatus.BLOCKED, name="browser audit")], [], require_tests=False, require_browser=True)
    assert blocked.status == "INCOMPLETE"
    assert next(c for c in blocked.checks if c.name.startswith("real browser")).status is TestStatus.BLOCKED


def test_quality_gate_blocking_findings_and_required_browser_and_db() -> None:
    gate = QualityGate()
    blocker = Finding(title="Hard-coded AWS key", severity="critical", category="secret", blocks_completion=True)
    passed_tests = _evidence("command", TestStatus.PASSED)
    result = gate.evaluate([passed_tests], [blocker], require_tests=True)
    assert result.status == "FAIL"
    critical_non_blocking = Finding(title="Missing auth check", severity="high", category="security", blocks_completion=False)
    assert gate.evaluate([passed_tests], [critical_non_blocking], require_tests=True).status == "FAIL"
    low = Finding(title="Minor note", severity="low", category="notes")
    assert gate.evaluate([passed_tests], [low], require_tests=True).status == "PASS"
    need_browser_and_db = gate.evaluate([passed_tests], [], require_tests=True, require_browser=True, require_database=True)
    assert need_browser_and_db.status == "INCOMPLETE"
    required_names = {c.name for c in need_browser_and_db.checks if c.required and c.status is TestStatus.NOT_RUN}
    assert {"real browser verification", "real database verification"} <= required_names
    complete = gate.evaluate(
        [passed_tests, _evidence("browser", TestStatus.PASSED, name="browser audit"), _evidence("db", TestStatus.PASSED, name="db check")],
        [],
        require_tests=True,
        require_browser=True,
        require_database=True,
    )
    assert complete.status == "PASS"
    failed_browser = gate.evaluate([passed_tests, _evidence("browser", TestStatus.FAILED, name="browser audit")], [], require_browser=True)
    assert failed_browser.status == "FAIL"
    rendered = QualityGate.render(need_browser_and_db)
    assert "Quality Gate — INCOMPLETE" in rendered and "| Check | Required | Result | Detail |" in rendered
