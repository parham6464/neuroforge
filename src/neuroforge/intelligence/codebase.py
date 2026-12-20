"""Incremental codebase index backed by SQLite.

The first scan parses every supported file. Later scans hash files and only
re-analyse files whose content changed; deleted files are removed from the
index. Analysis never imports or executes project code.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import posixpath
import re
import sqlite3
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..workspace import IGNORED_DIRS, rel_posix
from .analyzers import FileAnalysis, ImportRef, detect_language, get_analyzer

_STOPWORDS = {
    "the", "and", "for", "with", "from", "this", "that", "into", "when", "then", "than", "have", "has", "are", "was",
    "were", "will", "would", "should", "could", "not", "but", "you", "your", "our", "their", "its", "it's", "about",
    "after", "before", "over", "under", "project", "code", "file", "files", "please", "make", "need", "want", "system",
    "add", "new", "using", "use", "can", "all", "any", "how", "what", "why", "where", "which", "who", "them", "they",
}


@dataclass
class IndexStats:
    total: int = 0
    changed: int = 0
    unchanged: int = 0
    removed: int = 0
    parse_errors: int = 0
    edges: int = 0
    duration_ms: int = 0
    built_at: str = ""
    languages: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _split_identifier(name: str) -> list[str]:
    parts = re.split(r"[^A-Za-z0-9]+", name)
    tokens: list[str] = []
    for part in parts:
        if not part:
            continue
        tokens.extend(re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", part))
    return [t.lower() for t in tokens if len(t) >= 2]


def _norm(path: str) -> str:
    value = posixpath.normpath(path)
    return "" if value in {".", "/"} else value.lstrip("/")


def _join(base: str, raw: str) -> str:
    return _norm(posixpath.join(base, raw)) if base else _norm(raw)


# --------------------------------------------------------------------------- import resolution
def _python_roots(files: set[str], importer: str) -> list[str]:
    roots: list[str] = ["", "src"]
    for file in files:
        if file.endswith("/__init__.py"):
            parent = posixpath.dirname(posixpath.dirname(file))
            if parent not in roots:
                roots.append(parent)
    importer_dir = posixpath.dirname(importer)
    if importer_dir not in roots:
        roots.append(importer_dir)
    return [r for r in dict.fromkeys(roots) if r not in {"src", ""} or True]


def _resolve_python(ref: ImportRef, importer: str, files: set[str]) -> str | None:
    raw = ref.raw
    names = ref.names or []
    dots = len(raw) - len(raw.lstrip("."))
    module = raw[dots:]
    if dots:
        base = posixpath.dirname(importer)
        for _ in range(dots - 1):
            base = posixpath.dirname(base)
        module_path = _join(base, module.replace(".", "/")) if module else base
        candidates = [module_path]
        if not module:
            candidates += [_join(base, name.replace(".", "/")) for name in names[:8]]
        for cand in candidates:
            if not cand:
                continue
            for option in (f"{cand}.py", f"{cand}/__init__.py"):
                if option in files:
                    return option
        return None
    parts = module.replace(".", "/")
    for root in _python_roots(files, importer):
        cand = _join(root, parts)
        for option in (f"{cand}.py", f"{cand}/__init__.py"):
            if option in files:
                return option
    # `from package import submodule`
    for root in _python_roots(files, importer):
        cand = _join(root, parts)
        for name in names[:8]:
            sub = _join(cand, name.replace(".", "/"))
            for option in (f"{sub}.py", f"{sub}/__init__.py"):
                if option in files:
                    return option
    return None


_JS_EXTS = ("", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte", ".json", ".css", ".scss", ".less")


def _resolve_js(ref: ImportRef, importer: str, files: set[str]) -> str | None:
    raw = ref.raw
    if raw.startswith((".", "/")):
        base = _join(posixpath.dirname(importer), raw) if raw.startswith(".") else _norm(raw)
        bases = [base]
    elif raw.startswith("@/") or raw.startswith("~/"):
        bases = [_join("src", raw[2:]), _norm(raw[2:]), _join("app", raw[2:])]
    else:
        return None
    for candidate in bases:
        # TypeScript ESM often imports "./foo.js" while the source is foo.ts/tsx.
        options = [candidate]
        if candidate.endswith((".js", ".jsx", ".mjs", ".cjs")):
            stem = candidate.rsplit(".", 1)[0]
            options += [stem + ".ts", stem + ".tsx", stem + ".mts", stem + ".cts"]
        for base_candidate in options:
            for ext in _JS_EXTS:
                if base_candidate + ext in files:
                    return base_candidate + ext
            for ext in _JS_EXTS[1:]:
                if f"{base_candidate}/index{ext}" in files:
                    return f"{base_candidate}/index{ext}"
    return None


def _api_path_key(path: str) -> str:
    """Normalise route/call paths so :id, {id}, <int:id> and /x/ all compare equal."""
    value = (path or "").split("?", 1)[0].split("#", 1)[0]
    if value.startswith(("http://", "https://")):
        from urllib.parse import urlsplit

        value = urlsplit(value).path or "/"
    segments = []
    for segment in value.strip("/").split("/"):
        if not segment:
            continue
        if segment.startswith(":") or (segment.startswith("{") and segment.endswith("}")) or (segment.startswith("<") and segment.endswith(">")):
            segments.append("*")
        elif re.fullmatch(r"\d+", segment):
            segments.append("*")
        else:
            segments.append(segment.lower())
    return "/" + "/".join(segments)


def _method_matches(call_method: str, route_method: str) -> bool:
    call_method, route_method = (call_method or "GET").upper(), (route_method or "*").upper()
    return route_method in {"*", "ANY", call_method} or call_method in {"*", "ANY"}


def _resolve_dart(ref: ImportRef, importer: str, files: set[str]) -> str | None:
    raw = ref.raw
    if raw.startswith("dart:"):
        return None
    candidates: list[str] = []
    if raw.startswith("package:"):
        rest = raw[len("package:") :]
        if "/" not in rest:
            return None
        pkg, sub = rest.split("/", 1)
        candidates = [_join("lib", sub), _join(f"packages/{pkg}/lib", sub), _join(f"packages/{pkg}", sub)]
    elif raw.startswith("."):
        base = _join(posixpath.dirname(importer), raw)
        candidates = [base]
    else:
        return None
    for candidate in candidates:
        if candidate in files:
            return candidate
        if f"{candidate}.dart" in files:
            return f"{candidate}.dart"
    return None


def resolve_import(ref: ImportRef, importer: str, language: str, files: set[str]) -> str | None:
    if language == "python":
        return _resolve_python(ref, importer, files)
    if language in {"javascript", "typescript"}:
        return _resolve_js(ref, importer, files)
    if language == "dart":
        return _resolve_dart(ref, importer, files)
    return None


# --------------------------------------------------------------------------- index
_SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    language TEXT NOT NULL,
    size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    analysis TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS edges (
    src TEXT NOT NULL,
    dst TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'import'
);
CREATE INDEX IF NOT EXISTS idx_edges_src ON edges(src);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class CodebaseIndex:
    def __init__(
        self,
        root: str | Path,
        *,
        state_dir: str | Path | None = None,
        max_files: int = 20000,
        max_bytes: int = 800_000,
        extra_ignore: list[str] | tuple[str, ...] = (),
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        self.state_dir = Path(state_dir) if state_dir else self.root / ".neuroforge"
        self.db_path = self.state_dir / "index.sqlite"
        self.max_files = max_files
        self.max_bytes = max_bytes
        self.extra_ignore = tuple(extra_ignore)
        self._conn: sqlite3.Connection | None = None
        self._ignore_patterns = self._load_ignore_patterns()

    # ------------------------------------------------------------------ setup
    def _load_ignore_patterns(self) -> list[str]:
        patterns = list(self.extra_ignore)
        ignore_file = self.root / ".neuroforgeignore"
        if ignore_file.exists():
            for line in ignore_file.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    patterns.append(line.rstrip("/"))
        return patterns

    def _connect(self) -> sqlite3.Connection:
        if self._conn is None:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(self.db_path)
            self._conn.executescript(_SCHEMA)
            self._conn.commit()
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def _ignored(self, rel: str, is_dir: bool = False) -> bool:
        rel = rel.strip("/")
        for pattern in self._ignore_patterns:
            pat = pattern.lstrip("/")
            if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel.rsplit("/", 1)[-1], pat):
                return True
            if fnmatch.fnmatch(rel, pat + "/*"):
                return True
        return False

    # ------------------------------------------------------------------ scanning
    def scan_files(self) -> list[str]:
        found: list[str] = []
        for current, dirs, files in os.walk(self.root):
            rel_dir = rel_posix(Path(current), self.root)
            rel_dir = "" if rel_dir == "." else rel_dir
            dirs[:] = sorted(
                d for d in dirs if d not in IGNORED_DIRS and not self._ignored(f"{rel_dir}/{d}" if rel_dir else d, is_dir=True)
            )
            for name in sorted(files):
                rel = f"{rel_dir}/{name}" if rel_dir else name
                if rel == ".neuroforgeignore" or self._ignored(rel):
                    continue
                path = Path(current) / name
                try:
                    if not path.is_file() or path.stat().st_size > self.max_bytes:
                        continue
                except OSError:
                    continue
                found.append(rel)
                if len(found) >= self.max_files:
                    return found
        return found

    def analyze_file(self, rel: str, data: bytes | None = None) -> FileAnalysis:
        path = self.root / rel
        if data is None:
            data = path.read_bytes()
        if b"\x00" in data[:2048]:
            return FileAnalysis(path=rel, language="binary", size=len(data), sha256=_sha256(data))
        # A leading UTF-8 BOM is transport metadata, not source content. Strip it for parsers;
        # raw bytes/hash remain those of the original file so incremental indexing is unaffected.
        text = data.decode("utf-8-sig", errors="replace")
        language = detect_language(rel)
        analysis = get_analyzer(language).analyze(text, rel)
        analysis.sha256 = _sha256(data)
        analysis.size = len(data)
        return analysis

    # ------------------------------------------------------------------ build
    def build(self, force: bool = False) -> IndexStats:
        started = time.perf_counter()
        conn = self._connect()
        existing = {row[0]: (row[1], row[2]) for row in conn.execute("SELECT path, sha256, analysis FROM files")}
        rel_files = self.scan_files()
        analyses: dict[str, FileAnalysis] = {}
        changed = unchanged = errors = 0
        for rel in rel_files:
            path = self.root / rel
            try:
                data = path.read_bytes()
            except OSError:
                continue
            digest = _sha256(data)
            previous = existing.get(rel)
            if not force and previous and previous[0] == digest:
                analyses[rel] = FileAnalysis.from_db_dict(rel, json.loads(previous[1]))
                unchanged += 1
                continue
            analysis = self.analyze_file(rel, data)
            analyses[rel] = analysis
            changed += 1
            if analysis.parse_error:
                errors += 1
        removed = sorted(set(existing) - set(analyses))
        known = set(analyses)
        edges: list[tuple[str, str, str]] = []
        for rel, analysis in analyses.items():
            for ref in analysis.imports:
                ref.resolved = resolve_import(ref, rel, analysis.language, known)
                ref.is_external = ref.resolved is None
                if ref.resolved and ref.resolved != rel:
                    edges.append((rel, ref.resolved, "import"))
            # Django `include("app.urls")` is a real dependency edge even though it is not an import statement.
            for route in analysis.routes:
                if route.framework == "django" and route.handler.startswith("include:"):
                    target = route.handler[len("include:") :].replace(".", "/") + ".py"
                    if target in known and target != rel:
                        edges.append((rel, target, "include"))
        # Cross-language API contract edges: frontend/dart callers -> backend route files.
        backend_routes: list[tuple[str, str, str]] = []
        for rel, analysis in analyses.items():
            for route in analysis.routes:
                key = _api_path_key(route.path)
                if key != "/":
                    backend_routes.append((key, route.method, rel))
        seen_api_pairs: set[tuple[str, str]] = set()
        for rel, analysis in analyses.items():
            for call in analysis.api_calls:
                key = _api_path_key(call.path)
                if key == "/":
                    continue
                for route_key, route_method, route_file in backend_routes:
                    if route_file == rel or route_key != key or not _method_matches(call.method, route_method):
                        continue
                    pair = (rel, route_file)
                    if pair not in seen_api_pairs:
                        seen_api_pairs.add(pair)
                        edges.append((rel, route_file, "api_contract"))
        with conn:
            conn.execute("DELETE FROM files")
            conn.executemany(
                "INSERT INTO files(path, language, size, sha256, analysis) VALUES (?, ?, ?, ?, ?)",
                [
                    (rel, a.language, a.size, a.sha256, json.dumps(a.to_db_dict(), ensure_ascii=False))
                    for rel, a in analyses.items()
                ],
            )
            conn.execute("DELETE FROM edges")
            conn.executemany("INSERT INTO edges(src, dst, kind) VALUES (?, ?, ?)", sorted(set(edges)))
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('root', ?)", (str(self.root),))
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('built_at', ?)", (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),))
        duration_ms = int((time.perf_counter() - started) * 1000)
        stats = IndexStats(
            total=len(analyses),
            changed=changed,
            unchanged=unchanged,
            removed=len(removed),
            parse_errors=errors,
            edges=len(set(edges)),
            duration_ms=duration_ms,
            built_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            languages=dict(Counter(a.language for a in analyses.values())),
        )
        return stats

    # ------------------------------------------------------------------ reads
    def is_built(self) -> bool:
        if not self.db_path.exists():
            return False
        try:
            return self._connect().execute("SELECT 1 FROM meta WHERE key='built_at'").fetchone() is not None
        except sqlite3.Error:
            return False

    def load_analyses(self) -> dict[str, FileAnalysis]:
        if not self.is_built():
            return {}
        rows = self._connect().execute("SELECT path, analysis FROM files ORDER BY path").fetchall()
        return {path: FileAnalysis.from_db_dict(path, json.loads(payload)) for path, payload in rows}

    def analysis_for(self, rel: str) -> FileAnalysis | None:
        if not self.is_built():
            return None
        row = self._connect().execute("SELECT analysis FROM files WHERE path=?", (rel.replace("\\", "/"),)).fetchone()
        return FileAnalysis.from_db_dict(rel, json.loads(row[0])) if row else None

    def edges(self) -> list[tuple[str, str, str]]:
        if not self.is_built():
            return []
        return [(r[0], r[1], r[2]) for r in self._connect().execute("SELECT src, dst, kind FROM edges")]

    def meta(self, key: str) -> str | None:
        if not self.db_path.exists():
            return None
        row = self._connect().execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def routes(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for rel, a in self.load_analyses().items():
            for route in a.routes:
                result.append({"file": rel, **route.to_dict()})
        return sorted(result, key=lambda r: (r["path"], r["method"], r["file"]))

    def models(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for rel, a in self.load_analyses().items():
            for model in a.models:
                result.append({"file": rel, **model.to_dict()})
        return sorted(result, key=lambda m: (m["name"], m["file"]))

    def api_calls(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for rel, a in self.load_analyses().items():
            for call in a.api_calls:
                result.append({"file": rel, **call.to_dict()})
        return sorted(result, key=lambda c: (c["path"], c["file"], c["line"]))

    def api_contract_edges(self) -> list[tuple[str, str, str]]:
        return [edge for edge in self.edges() if edge[2] == "api_contract"]

    def find_symbols(self, name: str, kind: str | None = None) -> list[dict[str, Any]]:
        needle = name.lower()
        exact: list[dict[str, Any]] = []
        partial: list[dict[str, Any]] = []
        for rel, a in self.load_analyses().items():
            for sym in a.symbols:
                if kind and sym.kind != kind:
                    continue
                hay = sym.name.lower()
                if hay == needle or hay.rsplit(".", 1)[-1] == needle:
                    exact.append({"file": rel, **sym.to_dict()})
                elif needle in hay and len(needle) >= 3:
                    partial.append({"file": rel, **sym.to_dict()})
        return (exact + partial)[:50]

    def test_files(self) -> list[str]:
        tests: list[str] = []
        for rel, a in self.load_analyses().items():
            name = rel.rsplit("/", 1)[-1]
            if (
                (
                    "/tests/" in f"/{rel}"
                    and name != "__init__.py"
                    and name.endswith((".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"))
                )
                or name.startswith("test_")
                or name.endswith(("_test.py", ".test.js", ".test.ts", ".test.tsx", ".spec.js", ".spec.ts", ".spec.tsx", "_test.dart"))
                or any(s.kind == "test" for s in a.symbols)
            ):
                tests.append(rel)
        return sorted(set(tests))

    def codebase_terms(self) -> set[str]:
        """Lower-case identifiers from paths, symbols, routes, models and doc text."""
        terms: set[str] = set()
        for rel, a in self.load_analyses().items():
            stem = rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            terms.update(_split_identifier(stem))
            for sym in a.symbols:
                terms.update(_split_identifier(sym.name))
                terms.update(_split_identifier(sym.data.get("owner", "")))
                for field_name in sym.data.get("fields", []) or []:
                    terms.update(_split_identifier(str(field_name)))
            for model in a.models:
                terms.update(_split_identifier(model.name))
                for fname in model.fields:
                    terms.update(_split_identifier(fname))
            for route in a.routes:
                terms.update(_split_identifier(route.path.replace("{", " ").replace("}", " ").replace("<", " ").replace(">", " ")))
                terms.update(_split_identifier(route.handler.split(".")[-1]))
            terms.update(_split_identifier(a.language))
        words = set()
        # Also include full compound identifiers so signals like "auditlog" match.
        for rel, a in self.load_analyses().items():
            for sym in a.symbols:
                words.add(re.sub(r"[^a-z0-9]", "", sym.name.lower()))
            words.add(re.sub(r"[^a-z0-9]", "", rel.rsplit("/", 1)[-1].lower()))
        return {t for t in (terms | words) if len(t) >= 2}

    def search(self, query: str, limit: int = 15) -> list[dict[str, Any]]:
        tokens = [t for t in _split_identifier(query) if t not in _STOPWORDS] or [query.lower()]
        analyses = self.load_analyses()
        scored: list[tuple[float, str]] = []
        for rel, a in analyses.items():
            hay = " ".join(
                [rel.lower(), a.doc.lower()]
                + [s.name.lower() for s in a.symbols]
                + [m.name.lower() for m in a.models]
                + [r.path.lower() for r in a.routes]
            )
            score = sum(3.0 if tok in rel.lower() else 1.0 for tok in tokens if tok in hay)
            if score > 0:
                scored.append((score, rel))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [{"file": rel, "score": score} for score, rel in scored[:limit]]

    def relevant_files(self, request: str, limit: int = 12) -> list[str]:
        tokens = {t for t in _split_identifier(request) if t not in _STOPWORDS and len(t) >= 3}
        if not tokens:
            return []
        scored: list[tuple[float, str]] = []
        for rel, a in self.load_analyses().items():
            names = " ".join([rel] + [s.name for s in a.symbols] + [r.path for r in a.routes] + [m.name for m in a.models]).lower()
            hits = sum(1 for tok in tokens if tok in names)
            if hits:
                scored.append((hits / len(tokens) + (0.1 if a.language == "python" else 0), rel))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [rel for _, rel in scored[:limit]]

    def overview(self, limit_files: int = 12) -> dict[str, Any]:
        analyses = self.load_analyses()
        languages = Counter(a.language for a in analyses.values())
        symbol_count = sum(len(a.symbols) for a in analyses.values())
        routes = self.routes()
        models = self.models()
        tests = self.test_files()
        parse_errors = [
            {"file": rel, "error": a.parse_error} for rel, a in analyses.items() if a.parse_error
        ]
        return {
            "root": str(self.root),
            "built_at": self.meta("built_at"),
            "file_count": len(analyses),
            "languages": dict(languages.most_common()),
            "symbol_count": symbol_count,
            "route_count": len(routes),
            "model_count": len(models),
            "test_file_count": len(tests),
            "test_files": tests[:30],
            "edge_count": len(self.edges()),
            "api_call_count": sum(len(a.api_calls) for a in analyses.values()),
            "api_contract_edge_count": sum(1 for edge in self.edges() if edge[2] == "api_contract"),
            "symbol_engines": dict(Counter((a.analyzer or "unknown") for a in analyses.values() if a.language in {"javascript", "typescript", "dart"})),
            "parse_errors": parse_errors[:30],
            "largest_files": sorted(
                ({"file": rel, "size": a.size, "language": a.language} for rel, a in analyses.items()),
                key=lambda x: -x["size"],
            )[:limit_files],
        }
