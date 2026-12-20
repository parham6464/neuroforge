"""PostgreSQL isolation adapters, OpenAPI contract checks, ZAP/Schemathesis adapters and OSV dependency scanning."""

from __future__ import annotations

import json
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from neuroforge.core.models import TestStatus
from neuroforge.errors import DatabaseAdapterUnavailable, PermissionDenied, UnsafeTestDatabaseError
from neuroforge.testing.adapters import SchemathesisAdapter, ZapBaselineAdapter
from neuroforge.testing.contract import OpenApiContractTester
from neuroforge.testing.dependencies import DependencyScanner, inventory
from neuroforge.testing.postgres import (
    PostgresTestDatabase,
    TestcontainersPostgres,
    postgres_capability,
    validate_test_dsn,
)


# --------------------------------------------------------------------------- PostgreSQL
class FakePgState:
    def __init__(self) -> None:
        self.schemas: set[str] = set()
        self.log: list[tuple[str, Any]] = []
        self.connects: list[str] = []
        self.commits = 0
        self.closed = 0
        self.fail_drop = False


class FakeCursor:
    def __init__(self, state: FakePgState) -> None:
        self.state = state
        self.rows: list[tuple[Any, ...]] = []

    def execute(self, sql: str, params: Any = None) -> None:
        self.state.log.append((sql, params))
        upper = " ".join(sql.upper().split())
        if upper.startswith("CREATE SCHEMA"):
            self.state.schemas.add(sql.split('"')[1])
            self.rows = [(1,)]
        elif upper.startswith("DROP SCHEMA"):
            if self.state.fail_drop:
                raise RuntimeError("permission denied for drop schema")
            self.state.schemas.discard(sql.split('"')[1])
            self.rows = [(1,)]
        elif "INFORMATION_SCHEMA.SCHEMATA" in upper:
            self.rows = [(1,)] if params and params[0] in self.state.schemas else []
        else:
            self.rows = [(1,)]

    def fetchone(self) -> tuple[Any, ...] | None:
        return self.rows[0] if self.rows else None

    def close(self) -> None:
        return None


class FakeConn:
    def __init__(self, state: FakePgState, dsn: str) -> None:
        self.state = state
        self.dsn = dsn

    def cursor(self) -> FakeCursor:
        return FakeCursor(self.state)

    def commit(self) -> None:
        self.state.commits += 1

    def rollback(self) -> None:
        return None

    def close(self) -> None:
        self.state.closed += 1


def _pg_factory(state: FakePgState):
    def factory(dsn: str, connect_timeout: int = 10) -> FakeConn:
        state.connects.append(dsn)
        return FakeConn(state, dsn)

    return factory


def test_postgres_dsn_safety_masks_passwords_and_refuses_production_or_remote() -> None:
    info = validate_test_dsn("postgresql://tester:supersecret@localhost:5432/testdb")
    assert info["host"] == "localhost" and info["database"] == "testdb" and info["has_password"] is True and "supersecret" not in json.dumps(info)
    for bad in ("postgresql://u:p@db.example.com:5432/testdb",):
        with pytest.raises(UnsafeTestDatabaseError):
            validate_test_dsn(bad)
    assert validate_test_dsn("postgresql://u:p@db.example.com:5432/testdb", allow_remote=True)["host"] == "db.example.com"
    with pytest.raises(UnsafeTestDatabaseError):
        validate_test_dsn("postgresql://u:p@localhost:5432/production_app")
    with pytest.raises(UnsafeTestDatabaseError):
        validate_test_dsn("postgresql://u:p@prod-db.internal:5432/testdb", allow_remote=True)
    with pytest.raises(ValueError):
        validate_test_dsn("mysql://u:p@localhost/testdb")
    with pytest.raises(UnsafeTestDatabaseError):
        PostgresTestDatabase("postgresql://u:p@localhost:5432/testdb", env={"NEUROFORGE_ENV": "production"})
    db = PostgresTestDatabase("postgresql://tester:supersecret@localhost:5432/testdb", run_id="pytest1")
    assert db.schema == "nf_test_pytest1" and db.safe_dsn == "postgresql://tester:***@localhost:5432/testdb" and "supersecret" not in db.safe_dsn
    with pytest.raises(ValueError):
        PostgresTestDatabase("postgresql://u:p@localhost:5432/testdb", run_id="bad name!")


def test_postgres_adapter_creates_isolates_and_verifies_schema_teardown() -> None:
    state = FakePgState()
    factory = _pg_factory(state)
    with PostgresTestDatabase("postgresql://tester:supersecret@localhost:5432/testdb", run_id="run42", connect_factory=factory) as db:
        assert state.schemas == {"nf_test_run42"}
        assert any(sql.strip().upper().startswith("CREATE SCHEMA") for sql, _ in state.log)
        db.execute("CREATE TABLE orders (id integer primary key, note text)", ())
        with db.connection() as conn:
            cursor = conn.cursor()
            cursor.execute("INSERT INTO orders (id, note) VALUES (%s, %s)", (1, "hello"))
        app_dsns = [dsn for dsn in state.connects if "options=" in dsn]
        assert app_dsns and "search_path%3Dnf_test_run42" in app_dsns[0]
        assert any("SET search_path TO" in sql and "nf_test_run42" in sql for sql, _ in state.log)
        assert "supersecret" not in " ".join(state.log[i][0] for i in range(len(state.log)))
    report = db.cleanup()
    assert report.schema_dropped is True and report.verified_absent is True and report.error == ""
    assert "nf_test_run42" not in state.schemas and report.connections_closed == 0 and state.closed >= 1
    assert any("INFORMATION_SCHEMA.SCHEMATA" in sql.upper() for sql, _ in state.log)
    again = db.cleanup()
    assert again.to_dict() == report.to_dict()  # idempotent


def test_postgres_adapter_cleans_up_on_exception_and_reports_failed_cleanup() -> None:
    state = FakePgState()
    factory = _pg_factory(state)
    db = PostgresTestDatabase("postgresql://u:p@127.0.0.1:5432/testdb", run_id="runerr", connect_factory=factory)
    with pytest.raises(RuntimeError, match="application failure"):
        with db:
            assert state.schemas == {"nf_test_runerr"}
            db.execute("SELECT 1")
            raise RuntimeError("application failure")
    report = db.cleanup()
    assert report.schema_dropped is True and report.verified_absent is True and state.schemas == set()
    with pytest.raises(RuntimeError):
        with db:
            raise RuntimeError("boom")

    state2 = FakePgState()
    state2.fail_drop = True
    db2 = PostgresTestDatabase("postgresql://u:p@localhost:5432/testdb", run_id="runfail", connect_factory=_pg_factory(state2))
    with pytest.raises(RuntimeError):
        with db2:
            raise RuntimeError("trigger cleanup")
    bad = db2.cleanup()
    assert bad.schema_dropped is False and bad.verified_absent is False and "permission denied" in bad.error
    assert "nf_test_runfail" in state2.schemas  # honest reporting: schema was not removed


def test_testcontainers_adapter_uses_fake_container_and_reports_blocked_when_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    started = {"start": 0, "stop": 0}

    class FakeContainer:
        def __init__(self, image: str, driver: str = "") -> None:
            self.image = image and driver

        def start(self) -> None:
            started["start"] += 1

        def get_connection_url(self) -> str:
            return "postgresql+psycopg://tester:supersecret@localhost:5433/testdb"

        def stop(self) -> None:
            started["stop"] += 1

    with TestcontainersPostgres(container_factory=FakeContainer) as tc:
        assert tc.report.started is True and started["start"] == 1
        assert tc.report.connection_url_safe == "postgresql://tester:***@localhost:5433/testdb" and "supersecret" not in tc.report.connection_url_safe
        assert tc.database is not None and tc.database.schema.startswith("nf_test_")
    assert tc.report.stopped is True and started["stop"] == 1
    assert tc.report.cleanup["verified_absent"] is True

    def unavailable(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("docker daemon is not running")

    with pytest.raises(DatabaseAdapterUnavailable, match="Docker/Testcontainers PostgreSQL unavailable") as exc:
        with TestcontainersPostgres(container_factory=unavailable):
            pass
    assert "docker daemon" in str(exc.value)
    caps = postgres_capability()
    assert {"psycopg_installed", "testcontainers_installed", "docker_cli_on_path", "live_database_tested", "note"} <= set(caps)
    assert caps["live_database_tested"] is False


# --------------------------------------------------------------------------- OpenAPI contract
class _ApiServerState:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.fail_osv = False


class _ApiHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return None

    def _send(self, status: int, payload: Any) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        self.server.state.requests.append({"method": "GET", "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}})  # type: ignore[attr-defined]
        if self.path == "/api/broken":
            self._send(200, {"id": "not-an-integer", "name": "bad", "quantity": 1})
        elif self.path == "/api/admin":
            self._send(200, {"ok": True})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = None
        self.server.state.requests.append({"method": "POST", "path": self.path, "body": body, "raw": raw, "headers": {k.lower(): v for k, v in self.headers.items()}})  # type: ignore[attr-defined]
        if self.path.startswith("/v1/querybatch"):
            if self.server.state.fail_osv:  # type: ignore[attr-defined]
                self._send(500, {"error": "osv down"})
                return
            payload = body or {}
            results = []
            for query in payload.get("queries", []):
                name = (query.get("package") or {}).get("name")
                if str(name).lower() == "django":
                    results.append({"vulns": [{"id": "GHSA-test-1234", "summary": "Test advisory for Django", "database_specific": {"severity": "HIGH"}, "references": [{"type": "ADVISORY", "url": "https://example.test/advisory"}]}]})
                else:
                    results.append({})
            self._send(200, {"results": results})
            return
        if self.path == "/api/orders":
            valid = isinstance(body, dict) and isinstance(body.get("name"), str) and len(body["name"]) >= 2 and isinstance(body.get("quantity"), int) and not isinstance(body.get("quantity"), bool) and body["quantity"] >= 1
            if not valid:
                self._send(400, {"error": "invalid order"})
            else:
                self._send(201, {"id": 1, "name": body["name"], "quantity": body["quantity"]})
            return
        self._send(404, {"error": "not found"})


class _QuietServer(ThreadingHTTPServer):
    daemon_threads = True


@pytest.fixture()
def local_api() -> Any:
    state = _ApiServerState()
    server = _QuietServer(("127.0.0.1", 0), _ApiHandler)
    server.state = state  # type: ignore[attr-defined]
    import threading

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield {"url": f"http://127.0.0.1:{server.server_address[1]}", "state": state}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


OPENAPI_SPEC = """
openapi: 3.0.3
info: {title: Orders API, version: "1.0.0"}
paths:
  /api/orders:
    post:
      operationId: createOrder
      requestBody:
        required: true
        content:
          application/json:
            schema: {$ref: '#/components/schemas/OrderInput'}
      responses:
        '201':
          description: created
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Order'}
        '400': {description: bad request}
  /api/broken:
    get:
      operationId: brokenOrder
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Order'}
  /api/admin:
    get:
      operationId: adminOnly
      security: [{bearerAuth: []}]
      responses:
        '200': {description: ok}
components:
  securitySchemes:
    bearerAuth: {type: http, scheme: bearer}
  schemas:
    OrderInput:
      type: object
      required: [name, quantity]
      properties:
        name: {type: string, minLength: 2}
        quantity: {type: integer, minimum: 1}
    Order:
      type: object
      required: [id, name, quantity]
      properties:
        id: {type: integer}
        name: {type: string}
        quantity: {type: integer}
"""


def test_openapi_contract_live_valid_invalid_schema_and_auth_blocked(local_api: dict[str, Any], tmp_path: Path) -> None:
    spec_path = tmp_path / "openapi.yaml"
    spec_path.write_text(OPENAPI_SPEC, encoding="utf-8")
    tester = OpenApiContractTester.load(spec_path)
    assert tester.lint() == [] and len(tester.operations) == 3
    result = tester.run(local_api["url"], timeout=5)
    by_name = {ev.name: ev for ev in result.evidence}
    assert result.summary == {"passed": 3, "failed": 1, "blocked": 1, "total": 5}
    post = local_api["state"].requests[0]
    assert post["method"] == "POST" and post["body"]["name"] == "sample" and post["body"]["quantity"] == 1
    valid_ev = by_name["POST /api/orders [contract: valid request]"]
    assert valid_ev.status == TestStatus.PASSED and valid_ev.details["http_status"] == 201
    missing = by_name["POST /api/orders [contract: missing_name]"]
    assert missing.status == TestStatus.PASSED and missing.input_data["payload"] == {"quantity": 1}
    wrong = by_name["POST /api/orders [contract: wrong_type_name]"]
    assert wrong.status == TestStatus.PASSED and wrong.input_data["payload"]["name"] == 12345
    broken = by_name["GET /api/broken [contract: valid request]"]
    assert broken.status == TestStatus.FAILED and "violates schema" in broken.actual
    admin = by_name["GET /api/admin [blocked: auth required]"]
    assert admin.status == TestStatus.BLOCKED and admin.details["case"] == "blocked_auth"
    assert not any(req["path"] == "/api/admin" for req in local_api["state"].requests)

    authed = tester.run(local_api["url"], auth_headers={"Authorization": "Bearer test-token"}, operation_id="adminOnly", timeout=5)
    assert authed.summary == {"passed": 1, "failed": 0, "blocked": 0, "total": 1}
    admin_req = next(req for req in local_api["state"].requests if req["path"] == "/api/admin")
    assert admin_req["headers"]["authorization"] == "Bearer test-token"
    payload = result.to_dict()
    assert payload["summary"]["passed"] == 3 and payload["operations"] == 3 and payload["lint_issues"] == []


def test_openapi_contract_lint_rejects_bad_specs_and_remote_refs(tmp_path: Path) -> None:
    bad = OpenApiContractTester(
        {
            "openapi": "3.1.0",
            "info": {"title": "Bad", "version": "1"},
            "paths": {
                "/items/{item_id}": {
                    "get": {
                        "responses": {},
                        "requestBody": {"content": {"application/json": {"schema": {"$ref": "https://evil.test/schema.json"}}}},
                    }
                }
            },
        }
    )
    issues = "\n".join(bad.lint())
    assert "no responses declared" in issues and "has no parameter definition" in issues and "only local $ref" in issues
    swagger = OpenApiContractTester({"swagger": "2.0", "info": {}, "paths": {}})
    assert any("Swagger 2.0" in issue or "openapi" in issue for issue in swagger.lint())
    with pytest.raises(ValueError):
        OpenApiContractTester({"openapi": "3.0.3", "info": {"title": "x"}, "paths": {}}).run("ftp://example.test")


# --------------------------------------------------------------------------- ZAP / Schemathesis adapters
def test_zap_adapter_authorization_blocked_and_fake_script_execution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("neuroforge.testing.adapters.shutil.which", lambda name: None)
    adapter = ZapBaselineAdapter(env={})
    assert adapter.capability()["available"] is False
    with pytest.raises(PermissionDenied):
        adapter.scan("http://127.0.0.1:8000", authorized=False, env={})
    with pytest.raises(PermissionDenied):
        adapter.scan("http://127.0.0.1:8000", authorized=True, env={"NEUROFORGE_ENV": "production"})
    with pytest.raises(PermissionDenied):
        adapter.scan("https://example.com", authorized=True, env={})
    blocked = adapter.scan("http://127.0.0.1:8000", authorized=True, env={})
    assert blocked.status == TestStatus.BLOCKED and "not run" in blocked.actual and blocked.details["scan_executed"] is False

    script = tmp_path / "zap-baseline.py"
    script.write_text(
        "import json, sys\n"
        "args = sys.argv[1:]\n"
        "json_path = args[args.index('-J') + 1]\n"
        "with open(json_path, 'w', encoding='utf-8') as fh:\n"
        "    json.dump({'site': [{'alerts': [{'riskcode': '1'}, {'riskcode': '0'}]}]}, fh)\n"
        "print('zap fake completed')\n",
        encoding="utf-8",
    )
    good = ZapBaselineAdapter(binary=str(script), env={}).scan("http://127.0.0.1:8000", authorized=True, report_dir=tmp_path / "report1", timeout=20)
    assert good.status == TestStatus.PASSED and good.details["scan_executed"] is True and good.details["report_parsed"] is True
    assert good.details["alert_counts"] == {"high": 0, "medium": 0, "low": 1, "informational": 1}
    assert good.artifacts and Path(good.artifacts[0]).exists()

    high_script = tmp_path / "zap-baseline-high.py"
    high_script.write_text(
        script.read_text(encoding="utf-8").replace("[{'riskcode': '1'}, {'riskcode': '0'}]", "[{'riskcode': '3'}]"),
        encoding="utf-8",
    )
    bad = ZapBaselineAdapter(binary=str(high_script), env={}).scan("http://127.0.0.1:8000", authorized=True, report_dir=tmp_path / "report2", timeout=20)
    assert bad.status == TestStatus.FAILED and bad.details["alert_counts"]["high"] == 1


def test_schemathesis_adapter_blocked_and_mocked_execution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("neuroforge.testing.adapters.shutil.which", lambda name: None)
    missing = SchemathesisAdapter(env={})
    with pytest.raises(PermissionDenied):
        missing.run("http://127.0.0.1:8000/openapi.json", "http://127.0.0.1:8000", authorized=False, env={})
    blocked = missing.run("http://127.0.0.1:8000/openapi.json", "http://127.0.0.1:8000", authorized=True, env={})
    assert blocked.status == TestStatus.BLOCKED and "not run" in blocked.actual and blocked.details["scan_executed"] is False

    capture: dict[str, Any] = {}

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        capture["command"] = command
        report = Path(command[command.index("--junit-xml") + 1])
        report.write_text("<testsuite tests='3' failures='0'/>", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "3 passed", "")

    monkeypatch.setattr("neuroforge.testing.adapters.subprocess.run", fake_run)
    adapter = SchemathesisAdapter(binary="C:/tools/schemathesis.exe", env={})
    passed = adapter.run("http://127.0.0.1:8000/openapi.json", "http://127.0.0.1:8000", authorized=True, report_dir=tmp_path / "sch", timeout=30, env={})
    assert passed.status == TestStatus.PASSED and passed.details["scan_executed"] is True
    assert capture["command"][:2] == ["C:/tools/schemathesis.exe", "run"] and "--checks" in capture["command"]
    assert passed.artifacts and Path(passed.artifacts[0]).exists()

    def failing_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, "", "failure found")

    monkeypatch.setattr("neuroforge.testing.adapters.subprocess.run", failing_run)
    failed = SchemathesisAdapter(binary="C:/tools/schemathesis.exe", env={}).run("http://127.0.0.1:8000/openapi.json", "http://127.0.0.1:8000", authorized=True, report_dir=tmp_path / "sch2", timeout=30, env={})
    assert failed.status == TestStatus.FAILED and failed.details["returncode"] == 1


# --------------------------------------------------------------------------- dependencies / OSV
def test_dependency_inventory_offline_and_online_osv_scan(local_api: dict[str, Any], tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text("Django==4.2.0\nrequests>=2.0  # range is unpinned\n-r other.txt\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\ndependencies=['httpx==0.27.0']\n", encoding="utf-8")
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"lodash": "4.17.21", "react": "^18.2.0"}}), encoding="utf-8")
    (tmp_path / "package-lock.json").write_text(json.dumps({"lockfileVersion": 3, "packages": {"": {"name": "demo"}, "node_modules/lodash": {"version": "4.17.21"}}}), encoding="utf-8")
    (tmp_path / "pubspec.yaml").write_text("name: demo\ndependencies:\n  flutter:\n    sdk: flutter\n  http: 1.2.0\n  provider: ^6.0.0\n", encoding="utf-8")

    deps = inventory(tmp_path)
    by_key = {(d.ecosystem, d.name): d for d in deps}
    assert by_key[("PyPI", "django")].version == "4.2.0" and by_key[("PyPI", "django")].pinned
    assert by_key[("PyPI", "requests")].version is None and not by_key[("PyPI", "requests")].pinned
    assert by_key[("PyPI", "httpx")].version == "0.27.0"
    assert by_key[("npm", "lodash")].version == "4.17.21" and by_key[("npm", "lodash")].manifest == "package-lock.json"
    assert by_key[("npm", "react")].version is None
    assert by_key[("Pub", "http")].version == "1.2.0" and by_key[("Pub", "provider")].version is None
    assert "flutter" not in by_key.get(("Pub", "flutter"), ()) or ("Pub", "flutter") not in by_key
    assert len(deps) == 7

    offline = DependencyScanner().scan(tmp_path, online=False)
    assert offline.total_dependencies == 7 and offline.pinned_dependencies == 4 and offline.unpinned_dependencies == 3
    assert offline.ecosystems == {"PyPI": 3, "npm": 2, "Pub": 2}
    assert offline.service_status == "not_run" and offline.findings == [] and "No vulnerability claim" in offline.message
    assert offline.queried == [] and offline.to_dict()["online"] is False

    scanner = DependencyScanner(osv_url=local_api["url"] + "/v1/querybatch", timeout=10)
    report = scanner.scan(tmp_path, online=True)
    assert report.service_status == "ok" and len(report.findings) == 1 and len(report.queried) == 4
    finding = report.findings[0]
    assert finding.severity == "high" and finding.blocks_completion is True and finding.category == "dependency"
    assert "django==4.2.0" in finding.title and "GHSA-test-1234" in finding.title
    assert "OSV:GHSA-test-1234" in finding.evidence and "https://example.test/advisory" in finding.evidence
    assert "unpinned" in " ".join(report.notes) and "3 dependency range" in " ".join(report.notes)
    osv_requests = [r for r in local_api["state"].requests if r["path"].startswith("/v1/querybatch")]
    assert len(osv_requests) == 1 and len(osv_requests[0]["body"]["queries"]) == 4

    local_api["state"].fail_osv = True
    failed = scanner.scan(tmp_path, online=True)
    assert failed.service_status == "failed" and failed.findings == [] and "failed" in failed.message.lower()
    assert "incomplete/unknown" in failed.message

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    empty = DependencyScanner().scan(empty_dir, online=False)
    assert empty.total_dependencies == 0 and empty.service_status == "not_run" and "not evidence" in " ".join(empty.notes)


def test_new_testing_cli_commands(tmp_path: Path, copy_sample_django: Path, local_api: dict[str, Any]) -> None:
    from neuroforge.cli import app

    project = tmp_path / "proj"
    import shutil

    shutil.copytree(copy_sample_django, project)
    (project / "requirements.txt").write_text("Django==4.2.0\n", encoding="utf-8")
    runner = CliRunner()
    offline = runner.invoke(app, ["deps", "--project", str(project), "--json"])
    assert offline.exit_code == 0, offline.output
    data = json.loads(offline.stdout)
    assert data["service_status"] == "not_run" and data["total_dependencies"] >= 1
    spec_path = tmp_path / "openapi.yaml"
    spec_path.write_text(OPENAPI_SPEC, encoding="utf-8")
    lint = runner.invoke(app, ["contract", str(spec_path), "--json", "--project", str(project)])
    assert lint.exit_code == 0 and json.loads(lint.stdout)["mode"] == "lint"
    unauthorized = runner.invoke(app, ["contract", str(spec_path), "--url", local_api["url"], "--json", "--project", str(project)])
    assert unauthorized.exit_code == 2 and "authorized" in unauthorized.stdout
    run = runner.invoke(app, ["contract", str(spec_path), "--url", local_api["url"], "--authorized", "--json", "--project", str(project)])
    assert run.exit_code == 1  # the deliberately broken operation fails while valid/invalid/auth cases are reported
    out = json.loads(run.stdout)
    assert out["summary"] == {"passed": 3, "failed": 1, "blocked": 1, "total": 5}
