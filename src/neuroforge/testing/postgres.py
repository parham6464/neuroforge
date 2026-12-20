"""Isolated PostgreSQL test databases (schema-per-run) and optional Testcontainers wrapper.

Safety rules mirror the SQLite test-data manager:
* refuse production-looking environments/DSNs before connecting;
* default to localhost/unix sockets; remote hosts require explicit authorization;
* create one uniquely named schema, run inside it, drop it in ``finally`` and verify it is gone;
* never print or persist passwords from the DSN.
"""

from __future__ import annotations

import os
import re
import time
import urllib.parse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..errors import DatabaseAdapterUnavailable, UnsafeTestDatabaseError

_IDENT = re.compile(r"^[a-z_][a-z0-9_]{2,62}$")
_PRODUCTION_NAME = re.compile(r"(^|[^a-z])(prod|production)([^a-z]|$)", re.IGNORECASE)
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", ""}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _check_production_env(env: dict[str, str] | None = None) -> None:
    env = env if env is not None else dict(os.environ)
    if env.get("NEUROFORGE_ENV", "").lower() in {"production", "prod"}:
        raise UnsafeTestDatabaseError("NEUROFORGE_ENV indicates production; refusing PostgreSQL test-database work")


def validate_test_dsn(dsn: str, *, allow_remote: bool = False) -> dict[str, Any]:
    """Validate a PostgreSQL URI for test use without ever returning the password."""
    if not isinstance(dsn, str) or not dsn.startswith(("postgresql://", "postgres://")):
        raise ValueError("PostgreSQL test DSN must be a postgresql:// URI")
    parsed = urllib.parse.urlsplit(dsn)
    host = (parsed.hostname or "").lower()
    database = urllib.parse.unquote(parsed.path.lstrip("/")) or ""
    if not database:
        raise ValueError("PostgreSQL test DSN must name a database")
    if _PRODUCTION_NAME.search(database) or _PRODUCTION_NAME.search(host):
        raise UnsafeTestDatabaseError("PostgreSQL DSN looks production-related (database/host name); refusing")
    if host not in _LOCAL_HOSTS and not allow_remote:
        raise UnsafeTestDatabaseError(
            f"PostgreSQL test host '{host}' is not local; pass allow_remote=True only for explicitly authorized isolated test servers"
        )
    return {"host": host or "local", "port": parsed.port or 5432, "database": database, "user": parsed.username or "", "has_password": parsed.password is not None}


def _mask_dsn(dsn: str) -> str:
    parsed = urllib.parse.urlsplit(dsn)
    host = parsed.hostname or "local"
    return f"postgresql://{parsed.username or ''}{':***' if parsed.password else ''}@{host}:{parsed.port or 5432}{parsed.path}"


def _dsn_with_search_path(dsn: str, schema: str) -> str:
    parsed = urllib.parse.urlsplit(dsn)
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    query = [(k, v) for k, v in query if k != "options"]
    query.append(("options", f"-csearch_path={schema}"))
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(query), parsed.fragment))


@dataclass
class PostgresCleanupReport:
    run_id: str
    schema: str
    schema_dropped: bool = False
    verified_absent: bool = False
    connections_closed: int = 0
    error: str = ""
    duration_ms: int = 0
    dropped_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PostgresTestDatabase:
    """Schema-per-run isolated PostgreSQL test database with guaranteed teardown.

    Requires ``psycopg`` (v3) unless a ``connect_factory`` is injected for tests.
    The admin DSN must point at an existing database where the user may CREATE/DROP schemas.
    """

    def __init__(
        self,
        dsn: str,
        *,
        run_id: str | None = None,
        allow_remote: bool = False,
        connect_factory: Callable[..., Any] | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        _check_production_env(env)
        self.info = validate_test_dsn(dsn, allow_remote=allow_remote)
        self.dsn = dsn
        self.safe_dsn = _mask_dsn(dsn)
        if run_id:
            if not re.match(r"^[A-Za-z0-9_-]{3,40}$", run_id):
                raise ValueError("run_id may contain only letters, digits, '_' and '-' (3-40 chars)")
        else:
            run_id = f"nf-{int(time.time())}-{os.urandom(4).hex()}"
        self.run_id = run_id
        self.schema = re.sub(r"[^a-z0-9_]", "_", f"nf_test_{run_id}".lower())[:63]
        if not _IDENT.match(self.schema):
            raise ValueError("could not derive a safe PostgreSQL schema name")
        self._connect_factory = connect_factory
        self._connections: list[Any] = []
        self._created = False
        self._cleaned = False
        self._cleanup_report: PostgresCleanupReport | None = None

    # ------------------------------------------------------------------ driver
    def _driver(self) -> Callable[..., Any]:
        if self._connect_factory is not None:
            return self._connect_factory
        try:
            import psycopg  # type: ignore[import-not-found]
        except ImportError as exc:
            raise DatabaseAdapterUnavailable("psycopg (v3) is not installed; install with pip install -e '.[postgres]'") from exc
        return psycopg.connect

    def _connect_admin(self) -> Any:
        factory = self._driver()
        try:
            return factory(self.dsn, connect_timeout=10)
        except Exception as exc:
            raise DatabaseAdapterUnavailable(f"could not connect to PostgreSQL test server at {self.safe_dsn}: {type(exc).__name__}") from exc

    def _exec(self, connection: Any, sql: str, params: tuple[Any, ...] | list[Any] | None = None) -> Any:
        cursor = connection.cursor()
        try:
            if params is None:
                cursor.execute(sql)
            else:
                cursor.execute(sql, params)
            return cursor
        finally:
            cursor.close()

    # ------------------------------------------------------------------ lifecycle
    def create(self) -> PostgresTestDatabase:
        if self._created:
            return self
        admin = self._connect_admin()
        try:
            self._exec(admin, f'CREATE SCHEMA "{self.schema}"')
            if hasattr(admin, "commit"):
                admin.commit()
            self._created = True
        except Exception as exc:
            try:
                if hasattr(admin, "rollback"):
                    admin.rollback()
            except Exception:
                pass
            raise UnsafeTestDatabaseError(f"could not create isolated PostgreSQL schema {self.schema}: {type(exc).__name__}: {str(exc)[:200]}") from exc
        finally:
            try:
                admin.close()
            except Exception:
                pass
        return self

    def connect(self) -> Any:
        """Open an application connection whose search_path is this run's schema."""
        if not self._created:
            raise RuntimeError("test schema has not been created; use PostgresTestDatabase as a context manager")
        factory = self._driver()
        connection = factory(_dsn_with_search_path(self.dsn, self.schema), connect_timeout=10)
        self._exec(connection, f'SET search_path TO "{self.schema}"')
        if hasattr(connection, "commit"):
            connection.commit()
        self._connections.append(connection)
        return connection

    @contextmanager
    def connection(self) -> Iterator[Any]:
        connection = self.connect()
        try:
            yield connection
        finally:
            try:
                connection.close()
            except Exception:
                pass
            if connection in self._connections:
                self._connections.remove(connection)

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] | None = None) -> Any:
        """Execute one statement in the isolated schema and commit."""
        with self.connection() as connection:
            cursor = self._exec(connection, sql, params)
            if hasattr(connection, "commit"):
                connection.commit()
            return cursor

    def cleanup(self) -> PostgresCleanupReport:
        started = time.perf_counter()
        if self._cleaned and self._cleanup_report is not None:
            return self._cleanup_report
        closed = 0
        for connection in list(self._connections):
            try:
                connection.close()
                closed += 1
            except Exception:
                pass
        self._connections.clear()
        report = PostgresCleanupReport(run_id=self.run_id, schema=self.schema)
        if self._created:
            admin = None
            try:
                admin = self._connect_admin()
                self._exec(admin, f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')
                if hasattr(admin, "commit"):
                    admin.commit()
                cursor = self._exec(admin, "SELECT 1 FROM information_schema.schemata WHERE schema_name = %s", (self.schema,))
                row = cursor.fetchone()
                cursor.close()
                report.schema_dropped = True
                report.verified_absent = row is None
            except Exception as exc:
                report.error = f"{type(exc).__name__}: {str(exc)[:200]}"
            finally:
                if admin is not None:
                    try:
                        admin.close()
                    except Exception:
                        pass
        else:
            report.schema_dropped = True
            report.verified_absent = True
        report.connections_closed = closed
        report.duration_ms = int((time.perf_counter() - started) * 1000)
        report.dropped_at = _now()
        self._cleaned = True
        self._cleanup_report = report
        return report

    def __enter__(self) -> PostgresTestDatabase:
        try:
            return self.create()
        except Exception:
            self.cleanup()
            raise

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.cleanup()
        return False


@dataclass
class ContainerReport:
    image: str
    started: bool = False
    stopped: bool = False
    connection_url_safe: str = ""
    cleanup: dict[str, Any] = field(default_factory=dict)
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TestcontainersPostgres:
    """Optional ephemeral PostgreSQL container via ``testcontainers``.

    Raises ``DatabaseAdapterUnavailable`` with a clear reason when the optional
    dependency or Docker daemon is unavailable. Never claims success without a
    started container and a completed schema-level cleanup.
    """

    __test__ = False  # helper class name starts with Test; not a pytest test

    def __init__(self, *, image: str = "postgres:16-alpine", run_id: str | None = None, container_factory: Callable[..., Any] | None = None) -> None:
        _check_production_env()
        if not re.match(r"^[a-zA-Z0-9._/-]+(:[A-Za-z0-9._-]+)?$", image):
            raise ValueError("invalid container image reference")
        self.image = image
        self.run_id = run_id
        self._container_factory = container_factory
        self.container: Any = None
        self.database: PostgresTestDatabase | None = None
        self.report = ContainerReport(image=image)
        self._url = ""

    def __enter__(self) -> TestcontainersPostgres:
        try:
            factory = self._container_factory
            if factory is None:
                try:
                    from testcontainers.postgres import PostgresContainer  # type: ignore[import-not-found]
                except ImportError as exc:
                    raise DatabaseAdapterUnavailable("testcontainers is not installed; install with pip install -e '.[testcontainers]'") from exc
                factory = PostgresContainer
            try:
                self.container = factory(self.image, driver="psycopg")
            except TypeError:
                self.container = factory(self.image)
            self.container.start()
            self.report.started = True
            self._url = self.container.get_connection_url()
            if self._url.startswith("postgresql+psycopg2://"):
                self._url = self._url.replace("postgresql+psycopg2://", "postgresql://", 1)
            elif self._url.startswith("postgresql+psycopg://"):
                self._url = self._url.replace("postgresql+psycopg://", "postgresql://", 1)
            self.database = PostgresTestDatabase(self._url, run_id=self.run_id, allow_remote=False)
            self.report.connection_url_safe = self.database.safe_dsn
            try:
                self.database.create()
            except DatabaseAdapterUnavailable:
                # No psycopg driver in the host: still expose the isolated container URL for manual client use.
                pass
            return self
        except DatabaseAdapterUnavailable as exc:
            self.report.error = str(exc)
            self.__exit__(None, None, None)
            raise
        except Exception as exc:
            # Docker/container failures are normalized, never hidden as success.
            self.report.error = f"{type(exc).__name__}: {str(exc)[:240]}"
            self.__exit__(None, None, None)
            raise DatabaseAdapterUnavailable(f"Docker/Testcontainers PostgreSQL unavailable: {type(exc).__name__}: {str(exc)[:200]}") from exc

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if self.database is not None:
            cleanup = self.database.cleanup()
            self.report.cleanup = cleanup.to_dict()
        if self.container is not None and self.report.started and not self.report.stopped:
            try:
                self.container.stop()
                self.report.stopped = True
            except Exception as exc:
                self.report.error = (self.report.error + " | " if self.report.error else "") + f"stop failed: {type(exc).__name__}: {str(exc)[:160]}"
        return False


def postgres_capability() -> dict[str, Any]:
    """Report optional PostgreSQL adapter availability without connecting anywhere."""
    try:
        import psycopg  # type: ignore[import-not-found]  # noqa: F401

        driver = True
    except ImportError:
        driver = False
    try:
        import testcontainers  # type: ignore[import-not-found]  # noqa: F401

        containers = True
    except ImportError:
        containers = False
    docker_cli = any((Path(p) / name).exists() for name in ("",) for p in os.environ.get("PATH", "").split(os.pathsep) for name in ("docker", "docker.exe"))
    return {
        "psycopg_installed": driver,
        "testcontainers_installed": containers,
        "docker_cli_on_path": docker_cli,
        "live_database_tested": False,
        "note": "Capabilities are reported from local imports/PATH only; no PostgreSQL server or container was started.",
    }
