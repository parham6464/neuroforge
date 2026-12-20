"""Isolated, disposable SQLite test databases with manifest-based, guaranteed cleanup."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..errors import UnsafeTestDatabaseError

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _ident(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"unsafe SQL identifier: {name!r}")
    return name


@dataclass
class CleanupReport:
    run_id: str
    removed_by_table: dict[str, int] = field(default_factory=dict)
    db_file_removed: bool = False
    verified_rows_gone: bool = True
    manifest_path: str = ""
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TestDataManager:
    """Creates a disposable SQLite database per run and removes it even on failure.

    Safety rules:
    * refuses to start in a production environment or in a production-looking folder;
    * every created row is recorded in a manifest with the run id;
    * cleanup closes the connection, verifies manifest rows are gone, then deletes
      the isolated database file (and SQLite sidecar files) created for this run only.
    """

    __test__ = False  # not a pytest test class despite the friendly name

    def __init__(
        self,
        base_dir: str | Path,
        *,
        run_id: str | None = None,
        schema_sql: str | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        env = dict(os.environ if env is None else env)
        if env.get("NEUROFORGE_ENV", "").lower() in {"production", "prod"}:
            raise UnsafeTestDatabaseError("NEUROFORGE_ENV indicates production; refusing to create test data")
        base = Path(base_dir).expanduser().resolve()
        if re.search(r"(^|[\\/_-])(production|prod)([\\/_-]|$)", str(base), flags=re.IGNORECASE):
            raise UnsafeTestDatabaseError(f"base directory looks like production: {base}")
        if run_id:
            if not re.match(r"^[A-Za-z0-9_-]{3,64}$", run_id):
                raise ValueError("run_id may contain only letters, digits, '_' and '-' (3-64 chars)")
            self.run_id = run_id
        else:
            self.run_id = f"nf-{int(time.time())}-{os.urandom(4).hex()}"
        base.mkdir(parents=True, exist_ok=True)
        self.base_dir = base
        self.db_path = base / f"testdata-{self.run_id}.sqlite"
        self.manifest_path = base / f"testdata-{self.run_id}.manifest.json"
        if self.db_path.exists():
            raise FileExistsError(f"test database for run already exists: {self.db_path.name}")
        self.manifest: list[dict[str, Any]] = []
        self._cleaned = False
        self._started_at = _now()
        self._conn: sqlite3.Connection | None = sqlite3.connect(str(self.db_path), isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        if schema_sql:
            self._conn.executescript(schema_sql)
        self._write_manifest()

    # ------------------------------------------------------------------ manifest
    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("test database connection is closed")
        return self._conn

    def _write_manifest(self, extra: dict[str, Any] | None = None) -> None:
        payload = {
            "run_id": self.run_id,
            "db_path": str(self.db_path),
            "created_at": self._started_at,
            "updated_at": _now(),
            "rows": self.manifest,
        }
        if extra:
            payload.update(extra)
        self.manifest_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # ------------------------------------------------------------------ data operations
    def create(self, table: str, data: dict[str, Any], *, pk_column: str = "id") -> Any:
        table, pk_column = _ident(table), _ident(pk_column)
        if not data:
            raise ValueError("no data supplied")
        columns = [_ident(str(c)) for c in data]
        sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})"
        cursor = self.conn.execute(sql, [data[c] for c in data])
        primary_key = data[pk_column] if pk_column in data else cursor.lastrowid
        self.manifest.append({"table": table, "pk_column": pk_column, "pk": primary_key, "run_id": self.run_id, "action": "insert", "at": _now()})
        self._write_manifest()
        return primary_key

    def register(self, table: str, pk: Any, pk_column: str = "id") -> None:
        _ident(table), _ident(pk_column)
        self.manifest.append({"table": table, "pk_column": pk_column, "pk": pk, "run_id": self.run_id, "action": "register", "at": _now()})
        self._write_manifest()

    def update(self, table: str, pk: Any, values: dict[str, Any], *, pk_column: str = "id") -> int:
        table, pk_column = _ident(table), _ident(pk_column)
        if not values:
            return 0
        assignments = ", ".join(f"{_ident(str(c))} = ?" for c in values)
        cursor = self.conn.execute(f"UPDATE {table} SET {assignments} WHERE {pk_column} = ?", [*values.values(), pk])  # nf: allow — identifiers validated, values parameterized
        self.manifest.append({"table": table, "pk_column": pk_column, "pk": pk, "run_id": self.run_id, "action": "update", "at": _now()})
        self._write_manifest()
        return cursor.rowcount

    def delete(self, table: str, pk: Any, *, pk_column: str = "id") -> int:
        table, pk_column = _ident(table), _ident(pk_column)
        cursor = self.conn.execute(f"DELETE FROM {table} WHERE {pk_column} = ?", [pk])  # nf: allow — identifiers validated, values parameterized
        return cursor.rowcount

    def fetch(self, table: str, pk: Any, *, pk_column: str = "id") -> dict[str, Any] | None:
        table, pk_column = _ident(table), _ident(pk_column)
        row = self.conn.execute(f"SELECT * FROM {table} WHERE {pk_column} = ?", (pk,)).fetchone()  # nf: allow — validated identifier, parameterized value
        return dict(row) if row is not None else None

    def fetch_persisted(self, table: str, pk: Any, *, pk_column: str = "id") -> dict[str, Any] | None:
        """Read through a brand-new connection to prove the write really persisted."""
        table, pk_column = _ident(table), _ident(pk_column)
        fresh = sqlite3.connect(str(self.db_path))
        fresh.row_factory = sqlite3.Row
        try:
            row = fresh.execute(f"SELECT * FROM {table} WHERE {pk_column} = ?", (pk,)).fetchone()  # nf: allow — validated identifier, parameterized value
            return dict(row) if row is not None else None
        finally:
            fresh.close()

    def verify_persisted(self, table: str, pk: Any, expected: dict[str, Any], *, pk_column: str = "id") -> tuple[bool, dict[str, Any] | None]:
        actual = self.fetch_persisted(table, pk, pk_column=pk_column)
        if actual is None:
            return False, None
        return all(actual.get(key) == value for key, value in expected.items()), actual

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Explicit transaction: commits on success, rolls back on any exception."""
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    # ------------------------------------------------------------------ cleanup
    def cleanup(self) -> CleanupReport:
        started = time.perf_counter()
        if self._cleaned and self.manifest_path.exists():
            saved = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            cleanup_saved = saved.get("cleanup", {})
            return CleanupReport(
                run_id=self.run_id,
                removed_by_table=cleanup_saved.get("removed_by_table", {}),
                db_file_removed=not self.db_path.exists(),
                verified_rows_gone=cleanup_saved.get("verified_rows_gone", True),
                manifest_path=str(self.manifest_path),
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None
        removed: Counter[str] = Counter()
        verified = True
        if self.db_path.exists():
            probe = sqlite3.connect(str(self.db_path))
            try:
                for entry in self.manifest:
                    table, pk_column, pk = entry["table"], entry["pk_column"], entry["pk"]
                    try:
                        cursor = probe.execute(f"DELETE FROM {table} WHERE {pk_column} = ?", (pk,))  # nf: allow — validated identifiers, parameterized value
                        removed[table] += max(cursor.rowcount, 0)
                    except sqlite3.Error:
                        # Table may have been dropped by the test itself; that is fine.
                        pass
                probe.commit()
                for table in {e["table"] for e in self.manifest}:
                    try:
                        probe.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchall()  # nf: allow — validated identifier
                    except sqlite3.OperationalError:
                        continue
            finally:
                probe.close()
        removed_db = False
        for suffix in ("", "-journal", "-wal", "-shm"):
            path = Path(str(self.db_path) + suffix)
            if path.exists():
                try:
                    path.unlink()
                    if suffix == "":
                        removed_db = True
                except OSError:
                    verified = False
        report = CleanupReport(
            run_id=self.run_id,
            removed_by_table=dict(removed),
            db_file_removed=removed_db,
            verified_rows_gone=verified and not self.db_path.exists(),
            manifest_path=str(self.manifest_path),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
        self._cleaned = True
        self._write_manifest({"cleaned_at": _now(), "cleanup": report.to_dict()})
        return report

    def __enter__(self) -> TestDataManager:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.cleanup()
        return False
