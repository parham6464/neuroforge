"""General pluggable repair strategies for NeuroForge 0.4.

Each strategy declares its categories, languages, risk, required evidence,
validation requirements, rollback and known limitations. All file operations
still flow through the transactional RepairEngine (snapshot, apply, validate,
independent diff review, exact rollback).
"""

from __future__ import annotations

import ast
import difflib
import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..core.models import RiskLevel
from ..workspace import IGNORED_DIRS
from .models import FileChange, RepairCandidate, RepairContext, RepairRequest
from .providers import (
    DependencyPinRepairProvider,
    EncodingRepairProvider,
    JsonFormattingRepairProvider,
    PythonUnusedImportProvider,
    RepairProvider,
    default_repair_providers,
)

_STDLIB_MODULES = {
    "json", "os", "sys", "re", "math", "time", "random", "hashlib", "base64", "csv", "io", "sqlite3",
    "tempfile", "shutil", "subprocess", "pathlib", "datetime", "collections", "itertools", "functools",
    "dataclasses", "typing", "decimal", "statistics", "uuid", "logging", "unittest", "html", "urllib",
    "http", "email", "socket", "threading", "asyncio", "inspect", "importlib", "textwrap", "string",
    "secrets", "copy", "enum", "abc", "contextlib", "warnings", "xml", "tomllib",
}
_SYMBOL_IMPORTS = {
    "Path": ("from pathlib import Path", "Path"),
    "Decimal": ("from decimal import Decimal", "Decimal"),
    "dataclass": ("from dataclasses import dataclass", "dataclass"),
    "field": ("from dataclasses import field", "field"),
    "Counter": ("from collections import Counter", "Counter"),
    "defaultdict": ("from collections import defaultdict", "defaultdict"),
    "deque": ("from collections import deque", "deque"),
    "partial": ("from functools import partial", "partial"),
    "reduce": ("from functools import reduce", "reduce"),
    "deepcopy": ("from copy import deepcopy", "deepcopy"),
}


@dataclass(frozen=True)
class StrategyMetadata:
    id: str
    version: str
    title: str
    description: str
    categories: tuple[str, ...]
    languages: tuple[str, ...]
    frameworks: tuple[str, ...]
    risk: str
    preconditions: tuple[str, ...]
    required_evidence: tuple[str, ...]
    allowed_modifications: tuple[str, ...]
    validation_requirements: tuple[str, ...]
    rollback: str
    confidence: float
    limitations: tuple[str, ...]
    permissions: tuple[str, ...] = ("read.project", "write.source")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RepairStrategy(RepairProvider):
    """A provider with explicit engineering metadata and safety contract."""

    metadata: StrategyMetadata

    def describe(self) -> dict[str, Any]:
        return self.metadata.to_dict()


class LegacyProviderStrategy(RepairStrategy):
    """Expose one of the four v0.3 providers through the v0.4 strategy contract."""

    def __init__(self, provider: RepairProvider) -> None:
        self.provider = provider
        risk = {
            "encoding.bom": RiskLevel.LOW.value,
            "python.unused-imports": RiskLevel.LOW.value,
            "dependency.safe-pin": RiskLevel.LOW.value,
            "format.json": RiskLevel.LOW.value,
        }.get(provider.id, RiskLevel.LOW.value)
        languages = ("python",) if provider.id == "python.unused-imports" else ("*",)
        self.metadata = StrategyMetadata(
            id=provider.id,
            version="1.0.0",
            title={
                "encoding.bom": "UTF-8 BOM normalization",
                "python.unused-imports": "AST unused-import cleanup",
                "dependency.safe-pin": "Same-major advisory dependency pin",
                "format.json": "Valid JSON formatting normalization",
            }.get(provider.id, provider.id),
            description="Legacy v0.3 semantic provider preserved behind the v0.4 strategy interface.",
            categories=tuple(provider.categories),
            languages=languages,
            frameworks=(),
            risk=risk,
            preconditions=("target files exist and are declared", "no protected path or symlink is targeted"),
            required_evidence=("matching diagnostic or advisory metadata", "target file content parseable by the provider"),
            allowed_modifications=("declared target files only", "no test assertions, suppressions or secrets added"),
            validation_requirements=("static parse/decode checks", "independent diff review", "supplied targeted/broader commands must pass"),
            rollback="RepairEngine restores exact snapshot bytes on any failed validation or review.",
            confidence=0.9,
            limitations=("only the narrow defect class implemented by the legacy provider", "major upgrades and unknown cases require approval or manual work"),
        )

    @property
    def id(self) -> str:
        return self.provider.id

    @property
    def categories(self) -> tuple[str, ...]:
        return tuple(self.provider.categories)

    def propose(self, request: RepairRequest, context: RepairContext) -> list[RepairCandidate]:
        return self.provider.propose(request, context)


def _read_text(root: Path, rel: str) -> str | None:
    try:
        path = (root / rel).resolve()
        path.relative_to(root)
        return path.read_text(encoding="utf-8-sig")
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def _is_test_path(rel: str) -> bool:
    parts = {part.lower() for part in Path(rel).parts}
    name = Path(rel).name.lower()
    return bool(parts & {"tests", "test", "__tests__", "spec"}) or name.startswith("test_") or name.endswith(("_test.py", ".test.js", ".test.ts", ".spec.js", ".spec.ts"))


def _project_files(root: Path, suffixes: tuple[str, ...], *, limit: int = 500, include_tests: bool = False) -> list[str]:
    found: list[str] = []
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and d not in {".git", ".neuroforge", "node_modules", ".venv", "venv", "dist", "build", "target", ".dart_tool", ".gradle"})
        for name in sorted(names):
            if not name.lower().endswith(suffixes):
                continue
            rel = (Path(current) / name).relative_to(root).as_posix()
            if not include_tests and _is_test_path(rel):
                continue
            found.append(rel)
            if len(found) >= limit:
                return found
    return found


def _extract_undefined_names(request: RepairRequest, output: str) -> list[str]:
    names: list[str] = []
    for item in request.metadata.get("undefined_names") or []:
        if isinstance(item, str) and item.isidentifier():
            names.append(item)
    sources = [output]
    sources.extend(str(d.message or "") for d in request.diagnostics)
    for text in sources:
        for pattern in (
            r"name ['\"](?P<name>[A-Za-z_]\w*)['\"] is not defined",
            r"[Uu]ndefined name [`'\"](?P<name>[A-Za-z_]\w*)[`'\"]",
            r"F821[^\n]*?[`'\"](?P<name>[A-Za-z_]\w*)[`'\"]",
        ):
            for match in re.finditer(pattern, text):
                name = match.group("name")
                if name not in names:
                    names.append(name)
    return names


class PythonMissingImportStrategy(RepairStrategy):
    metadata = StrategyMetadata(
        id="python.missing-import",
        version="1.0.0",
        title="Missing standard-library import repair",
        description="Adds a scoped top-level import for an undefined Python name that maps to a known standard-library module or symbol.",
        categories=("undefined_name", "name_error", "import_error", "lint"),
        languages=("python",),
        frameworks=(),
        risk=RiskLevel.LOW.value,
        preconditions=("target is a UTF-8 Python file", "name is not already imported, defined, assigned or bound as an argument"),
        required_evidence=("NameError/ReferenceError text or F821 undefined-name diagnostic", "undefined name maps to a known standard-library module/symbol"),
        allowed_modifications=("insert one import statement after module docstring/__future__ imports", "target file only"),
        validation_requirements=("Python AST parse", "supplied targeted/broader tests or compile check must pass"),
        rollback="Exact byte snapshot restored by RepairEngine if validation or review fails.",
        confidence=0.9,
        limitations=("does not invent project-local imports or third-party package guesses", "does not fix names shadowed by local assignments"),
    )

    def propose(self, request: RepairRequest, context: RepairContext) -> list[RepairCandidate]:
        root = Path(context.root)
        output = str(request.metadata.get("output_excerpt") or request.output_excerpt or "") + "\n" + "\n".join(d.raw for d in request.diagnostics)
        names = _extract_undefined_names(request, output)
        if not names:
            return []
        files = [rel for rel in dict.fromkeys([*context.target_files, *(d.file for d in request.diagnostics if d.file)]) if rel and rel.endswith(".py")]
        candidates: list[RepairCandidate] = []
        for rel in files:
            source = _read_text(root, rel)
            if source is None or not source.strip():
                continue
            try:
                tree = ast.parse(source)
            except SyntaxError:
                continue
            imported: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(a.asname or a.name.split(".", 1)[0] for a in node.names)
                elif isinstance(node, ast.ImportFrom):
                    imported.update(a.asname or a.name for a in node.names)
            defined: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    defined.add(node.name)
                elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                    defined.add(node.id)
                elif isinstance(node, ast.arg):
                    defined.add(node.arg)
            loaded = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}
            imports: list[str] = []
            fixed_names: list[str] = []
            for name in names:
                if name in imported or name in defined or name not in loaded:
                    continue
                statement = ""
                if name in _SYMBOL_IMPORTS:
                    statement, bound = _SYMBOL_IMPORTS[name]
                    if bound in imported:
                        continue
                elif name in _STDLIB_MODULES:
                    statement = f"import {name}"
                if statement and statement not in imports:
                    imports.append(statement)
                    fixed_names.append(name)
            if not imports:
                continue
            newline = "\r\n" if "\r\n" in source else "\n"
            lines = source.splitlines(keepends=True)
            insert_after = 0
            for index, node in enumerate(tree.body):
                if index == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                    insert_after = max(insert_after, node.end_lineno or node.lineno)
                elif isinstance(node, ast.ImportFrom) and node.module == "__future__":
                    insert_after = max(insert_after, node.end_lineno or node.lineno)
                else:
                    break
            block = [stmt + newline for stmt in imports]
            if insert_after and insert_after < len(lines) and lines[insert_after - 1].strip():
                block = [newline, *block]
            new_lines = [*lines[:insert_after], *block, *lines[insert_after:]]
            new_source = "".join(new_lines)
            try:
                ast.parse(new_source)
            except SyntaxError:
                continue
            candidates.append(
                RepairCandidate(
                    id=f"python.missing-import:{rel}:{','.join(fixed_names)}",
                    title=f"Import missing standard-library name(s) {', '.join(fixed_names)} in {rel}",
                    category="undefined_name",
                    root_cause=f"Name(s) {', '.join(fixed_names)} are used without a definition or import in {rel}.",
                    rationale="The names map to Python standard-library modules/symbols; a minimal top-level import restores the missing binding without changing call sites.",
                    operations=[FileChange(path=rel, new_content=new_source, reason=f"add missing stdlib import(s): {', '.join(imports)}")],
                    confidence=0.9,
                    risk=RiskLevel.LOW.value,
                    expected_effect=f"Name(s) {', '.join(fixed_names)} resolve via standard-library imports and existing behavior is unchanged.",
                    alternatives=["Fully qualify the references at every call site (larger diff, same effect)."],
                    requires_verification_commands=True,
                    provider=self.id,
                    metadata={"undefined_names": fixed_names, "imports": imports},
                )
            )
        return candidates


class PythonKeywordArgumentStrategy(RepairStrategy):
    metadata = StrategyMetadata(
        id="python.keyword-signature",
        version="1.0.0",
        title="Stale keyword argument call-site repair",
        description="Finds a renamed function parameter from a TypeError and updates stale keyword arguments across multiple production call sites.",
        categories=("type_error", "signature_mismatch", "broken_test", "multi_file"),
        languages=("python",),
        frameworks=(),
        risk=RiskLevel.MEDIUM.value,
        preconditions=("TypeError names the callee and unexpected keyword", "callee definition has a unique closest declared parameter", "at least one production call site uses the stale keyword"),
        required_evidence=("unexpected keyword argument TypeError evidence", "function definition AST with declared parameters", "call-site AST nodes using the stale keyword"),
        allowed_modifications=("rename keyword argument labels at production call sites", "do not modify tests, function bodies or protected paths"),
        validation_requirements=("Python AST parse", "supplied targeted test must fail before and pass after", "broader compile/test checks must pass"),
        rollback="All changed files are restored byte-for-byte from the RepairEngine snapshot on any failure.",
        confidence=0.84,
        limitations=("only unexpected-keyword TypeErrors with a uniquely matching declared parameter", "does not edit test files or dynamic **kwargs call sites"),
    )

    def _replace_keyword(self, source: str, line_no: int, col_offset: int, old: str, new: str) -> str | None:
        lines = source.splitlines(keepends=True)
        if not (1 <= line_no <= len(lines)):
            return None
        raw_line = lines[line_no - 1]
        ending = "\r\n" if raw_line.endswith("\r\n") else "\n" if raw_line.endswith("\n") else ""
        body = raw_line[: -len(ending)] if ending else raw_line
        try:
            prefix = body.encode("utf-8")[:col_offset].decode("utf-8")
            suffix = body.encode("utf-8")[col_offset:].decode("utf-8")
        except (UnicodeDecodeError, IndexError):
            return None
        if not suffix.startswith(old):
            return None
        lines[line_no - 1] = prefix + new + suffix[len(old):] + ending
        return "".join(lines)

    def propose(self, request: RepairRequest, context: RepairContext) -> list[RepairCandidate]:
        root = Path(context.root)
        output = str(request.metadata.get("output_excerpt") or request.output_excerpt or "") + "\n" + "\n".join(d.message for d in request.diagnostics)
        match = re.search(r"(?:TypeError:\s*)?(?P<func>\w+)\(\)\s+got an unexpected keyword argument ['\"](?P<kw>[^'\"]+)['\"]", output)
        if not match:
            return []
        func_name, old_kw = match.group("func"), match.group("kw")
        files = _project_files(root, (".py",), limit=400)
        for rel in context.target_files:
            if rel.endswith(".py") and rel not in files and not _is_test_path(rel):
                files.append(rel)
        definitions: list[tuple[str, list[str]]] = []
        parsed: dict[str, ast.Module] = {}
        for rel in files:
            source = _read_text(root, rel)
            if source is None:
                continue
            try:
                tree = ast.parse(source)
            except SyntaxError:
                continue
            parsed[rel] = tree
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
                    params = [a.arg for a in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]]
                    definitions.append((rel, params))
        if not definitions:
            return []
        # Pick a unique best-matching declared parameter across definitions.
        scored: list[tuple[float, str, str, list[str]]] = []
        for rel, params in definitions:
            if old_kw in params:
                continue
            for param in params:
                if param in {"self", "cls", "args", "kwargs"}:
                    continue
                score = difflib.SequenceMatcher(None, old_kw, param).ratio()
                if len(os.path.commonprefix([old_kw, param])) >= 4:
                    score += 0.12
                if old_kw.startswith(param) or param.startswith(old_kw):
                    score += 0.1
                scored.append((score, param, rel, params))
        if not scored:
            return []
        scored.sort(key=lambda item: -item[0])
        best = scored[0]
        if best[0] < 0.45:
            return []
        tied = [item for item in scored if abs(item[0] - best[0]) < 0.01 and item[1] != best[1]]
        if tied:
            return []
        new_kw = best[1]
        operations: list[FileChange] = []
        call_sites = 0
        for rel in files:
            source = _read_text(root, rel)
            tree = parsed.get(rel)
            if source is None or tree is None:
                continue
            edits: list[tuple[int, int]] = []
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
                if called != func_name:
                    continue
                present = {kw.arg for kw in node.keywords if kw.arg}
                if new_kw in present:
                    continue
                for kw in node.keywords:
                    if kw.arg == old_kw:
                        edits.append((kw.lineno, kw.col_offset))
            if not edits:
                continue
            updated = source
            for lineno, col in sorted(edits, reverse=True):
                changed = self._replace_keyword(updated, lineno, col, old_kw, new_kw)
                if changed is not None:
                    updated = changed
            if updated == source:
                continue
            try:
                ast.parse(updated)
            except SyntaxError:
                continue
            operations.append(FileChange(path=rel, new_content=updated, reason=f"update stale keyword {old_kw}= to declared parameter {new_kw}="))
            call_sites += len(edits)
        if not operations or call_sites == 0:
            return []
        definition_rel = best[2]
        return [
            RepairCandidate(
                id=f"python.keyword-signature:{func_name}:{old_kw}->{new_kw}",
                title=f"Update {call_sites} call site(s) from {old_kw}= to {new_kw}= for {func_name}()",
                category="type_error",
                root_cause=f"{func_name}() is defined in {definition_rel} with parameter '{new_kw}', but {call_sites} production call site(s) still pass keyword '{old_kw}'.",
                rationale="Align every production caller with the declared parameter name while leaving the function contract and tests intact.",
                operations=operations,
                confidence=0.84,
                risk=RiskLevel.MEDIUM.value,
                expected_effect=f"All updated calls bind to {func_name}(..., {new_kw}=...) and the TypeError disappears.",
                alternatives=[f"Accept {old_kw} as a compatibility alias in {func_name} (leaves callers inconsistent)."],
                requires_verification_commands=True,
                provider=self.id,
                metadata={"function": func_name, "old_keyword": old_kw, "new_keyword": new_kw, "definition": definition_rel, "call_sites": call_sites},
            )
        ]


def _contract_fields(path: Path) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    fields: list[str] = []

    def add(name: Any) -> None:
        if isinstance(name, str) and name.isidentifier() and name not in fields:
            fields.append(name)

    if isinstance(data.get("response_fields"), list):
        for name in data["response_fields"]:
            add(name)
    if isinstance(data.get("fields"), list):
        for name in data["fields"]:
            add(name)
    elif isinstance(data.get("fields"), dict):
        for name in data["fields"]:
            add(name)
    endpoints = data.get("endpoints")
    if isinstance(endpoints, dict):
        for endpoint in endpoints.values():
            if not isinstance(endpoint, dict):
                continue
            response = endpoint.get("response")
            if isinstance(response, dict):
                props = response.get("properties") if isinstance(response.get("properties"), dict) else response
                for name in props:
                    add(name)
            elif isinstance(response, list):
                for name in response:
                    add(name)
    return fields


class CrossLayerContractStrategy(RepairStrategy):
    metadata = StrategyMetadata(
        id="api.cross-layer-contract",
        version="1.0.0",
        title="Cross-layer API contract field alignment",
        description="Reads a project contract and aligns backend payload keys and frontend property reads that use stale alias names.",
        categories=("api_contract", "cross_layer", "contract_mismatch", "frontend_backend"),
        languages=("python", "javascript", "typescript"),
        frameworks=("stdlib-http", "fetch"),
        risk=RiskLevel.MEDIUM.value,
        preconditions=("a readable contract.json/api-contract.json declares response fields", "stale alias fields exist in both backend and frontend source", "alias maps unambiguously to one contract field"),
        required_evidence=("contract file fields", "backend dict-literal key evidence", "frontend property-access evidence"),
        allowed_modifications=("backend response dictionary keys matching the stale alias", "frontend property reads matching the stale alias"),
        validation_requirements=("Python AST parse", "real cross-layer/contract test or equivalent supplied command must pass"),
        rollback="RepairEngine restores every changed backend/frontend file from exact snapshots on failure.",
        confidence=0.82,
        limitations=("requires an explicit contract.json/api-contract.json", "renames only property reads and dict keys, not arbitrary variables or destructuring patterns"),
    )

    def propose(self, request: RepairRequest, context: RepairContext) -> list[RepairCandidate]:
        root = Path(context.root)
        contract_rel = str(request.metadata.get("contract_file") or "")
        contract_path = (root / contract_rel) if contract_rel else None
        if contract_path is None or not contract_path.is_file():
            for candidate in ("contract.json", "api-contract.json"):
                if (root / candidate).is_file():
                    contract_path = root / candidate
                    contract_rel = candidate
                    break
        if contract_path is None:
            return []
        fields = _contract_fields(contract_path)
        if not fields:
            return []
        py_files = _project_files(root, (".py",), limit=500)
        js_files = _project_files(root, (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"), limit=500)

        def alias_to_field(alias: str) -> str | None:
            if alias in fields:
                return None
            matches = [f for f in fields if alias.startswith(f + "_") or alias.endswith("_" + f)]
            return max(matches, key=len) if matches else None

        aliases: dict[str, str] = {}
        backend_hits: dict[str, list[str]] = {}
        frontend_hits: dict[str, list[str]] = {}
        key_re = re.compile(r"['\"]([A-Za-z_]\w*)['\"]\s*:")
        prop_re = re.compile(r"(?:\?\.|\.)([A-Za-z_]\w*)")
        for rel in py_files:
            text = _read_text(root, rel)
            if text is None:
                continue
            for alias in key_re.findall(text):
                field = alias_to_field(alias)
                if field:
                    aliases[alias] = field
                    backend_hits.setdefault(rel, []).append(alias)
        for rel in js_files:
            text = _read_text(root, rel)
            if text is None:
                continue
            for alias in prop_re.findall(text):
                field = alias_to_field(alias)
                if field:
                    aliases[alias] = field
                    frontend_hits.setdefault(rel, []).append(alias)
        if not aliases or not backend_hits or not frontend_hits:
            return []
        operations: list[FileChange] = []
        for rel in sorted(set(backend_hits) | set(frontend_hits)):
            source = _read_text(root, rel)
            if source is None:
                continue
            updated = source
            used: list[str] = []
            for alias, field in sorted(aliases.items(), key=lambda item: -len(item[0])):
                if rel in backend_hits and alias in backend_hits[rel]:
                    pattern = re.compile(r"(['\"])" + re.escape(alias) + r"\1(\s*:)")
                    updated, count = pattern.subn(lambda m, field=field: f"{m.group(1)}{field}{m.group(1)}{m.group(2)}", updated)
                    if count:
                        used.append(alias)
                if rel in frontend_hits and alias in frontend_hits[rel]:
                    pattern = re.compile(r"(\.)" + re.escape(alias) + r"\b")
                    updated, count = pattern.subn(lambda m, field=field: f"{m.group(1)}{field}", updated)
                    if count:
                        used.append(alias)
                    bracket = re.compile(r"(['\"])" + re.escape(alias) + r"\1")
                    if count:
                        updated = bracket.sub(lambda m, field=field: f"{m.group(1)}{field}{m.group(1)}", updated)
            if updated == source:
                continue
            if rel.endswith(".py"):
                try:
                    ast.parse(updated)
                except SyntaxError:
                    continue
            operations.append(FileChange(path=rel, new_content=updated, reason=f"align stale contract alias(es) {', '.join(sorted(set(used)))} with contract fields"))
        changed_backend = any(op.path in backend_hits for op in operations)
        changed_frontend = any(op.path in frontend_hits for op in operations)
        if not (changed_backend and changed_frontend):
            return []
        return [
            RepairCandidate(
                id=f"api.cross-layer-contract:{contract_rel}:{','.join(sorted(set(aliases.values())))}",
                title=f"Align backend/frontend API field(s) {', '.join(f'{a}->{f}' for a, f in sorted(aliases.items()))} with {contract_rel}",
                category="api_contract",
                root_cause=f"Backend payload keys and frontend property reads use stale alias names while {contract_rel} declares {', '.join(fields)}.",
                rationale="The contract file is the traceable field source; updating producer and consumer together removes the cross-layer mismatch without changing values.",
                operations=operations,
                confidence=0.82,
                risk=RiskLevel.MEDIUM.value,
                expected_effect="Backend responses expose the contract field names and frontend clients read the same fields.",
                alternatives=["Add compatibility aliases on the backend (leaves two field names and frontend debt)."],
                requires_verification_commands=True,
                provider=self.id,
                metadata={"contract_file": contract_rel, "fields": fields, "aliases": aliases, "changed_backend": changed_backend, "changed_frontend": changed_frontend},
            )
        ]


class UIStyleOverflowStrategy(RepairStrategy):
    metadata = StrategyMetadata(
        id="ui.responsive-overflow",
        version="1.0.0",
        title="Responsive CSS overflow repair",
        description="Uses real browser overflow evidence to relax a fixed CSS width/min-width that exceeds the viewport, adding safe max-width constraints.",
        categories=("ui_overflow", "responsive", "layout", "ui", "browser"),
        languages=("css", "html"),
        frameworks=(),
        risk=RiskLevel.LOW.value,
        preconditions=("browser audit reports an overflowing element selector", "matching CSS rule contains a fixed width/min-width larger than the viewport"),
        required_evidence=("real browser overflow_elements and viewport_width", "matching CSS selector and fixed pixel width declaration"),
        allowed_modifications=("replace the oversized width/min-width declaration inside the matched CSS rule", "add max-width:100%"),
        validation_requirements=("re-run the exact browser audit at the affected and regression viewports", "supplied browser check command must pass after repair"),
        rollback="RepairEngine restores the exact CSS snapshot if the post-repair browser audit fails or review rejects the diff.",
        confidence=0.88,
        limitations=("handles explicit fixed pixel width/min-width in a matching CSS rule", "does not redesign layouts or repair overflow caused only by inline styles/JS"),
    )

    def propose(self, request: RepairRequest, context: RepairContext) -> list[RepairCandidate]:
        root = Path(context.root)
        offenders = [str(x) for x in (request.metadata.get("overflow_elements") or [])]
        if not offenders:
            output = str(request.metadata.get("output_excerpt") or "")
            offenders = re.findall(r"([A-Za-z0-9_#.\-]+)\s*\[\s*-?\d+\.\.\d+\s*\]", output)
        if not offenders:
            return []
        viewport = int(request.metadata.get("viewport_width") or 390)
        selectors: list[str] = []
        for item in offenders:
            token = item.split(" [", 1)[0].strip()
            id_match = re.search(r"#([A-Za-z_][\w-]*)", token)
            class_match = re.search(r"\.([A-Za-z_][\w-]*)", token)
            selector = f"#{id_match.group(1)}" if id_match else f".{class_match.group(1)}" if class_match else ""
            if selector and selector not in selectors:
                selectors.append(selector)
        if not selectors:
            return []
        css_files = [rel for rel in dict.fromkeys([*context.target_files, *(d.file for d in request.diagnostics if d.file)]) if rel and rel.endswith(".css")]
        if not css_files:
            css_files = _project_files(root, (".css",), limit=100)
        operations: list[FileChange] = []
        used_selectors: list[str] = []
        for rel in css_files:
            source = _read_text(root, rel)
            if source is None:
                continue
            updated = source
            file_selectors: list[str] = []
            for selector in selectors:
                rule_re = re.compile(r"(?P<pre>[^{}]*?(?<![\w-])" + re.escape(selector) + r"(?![\w-])[^{}]*?)\{(?P<body>[^{}]*)\}", re.DOTALL)
                for match in list(rule_re.finditer(updated)):
                    body = match.group("body")
                    if "max-width" in body and "100%" in body:
                        continue
                    width_match = re.search(r"(?P<prop>\b(?:min-width|width)\b)\s*:\s*(?P<px>\d+)px", body)
                    if not width_match or int(width_match.group("px")) <= viewport:
                        continue
                    if width_match.group("prop") == "min-width":
                        replacement = "min-width: 0; width: 100%; max-width: 100%"
                    else:
                        replacement = "width: auto; max-width: 100%"
                    new_body = body[: width_match.start()] + replacement + body[width_match.end():]
                    updated = updated[: match.start("body")] + new_body + updated[match.end("body"):]
                    if selector not in file_selectors:
                        file_selectors.append(selector)
                    break
            if updated != source:
                operations.append(FileChange(path=rel, new_content=updated, reason=f"relax oversized CSS width for {', '.join(file_selectors)} to max-width:100%"))
                for selector in file_selectors:
                    if selector not in used_selectors:
                        used_selectors.append(selector)
        if not operations:
            return []
        return [
            RepairCandidate(
                id=f"ui.responsive-overflow:{','.join(used_selectors)}",
                title=f"Prevent responsive overflow for {', '.join(used_selectors)}",
                category="ui_overflow",
                root_cause=f"CSS rule(s) for {', '.join(used_selectors)} declare a fixed width/min-width wider than the {viewport}px viewport.",
                rationale="Replacing the fixed oversized dimension with fluid width plus max-width:100% keeps the existing design while preventing horizontal overflow.",
                operations=operations,
                confidence=0.88,
                risk=RiskLevel.LOW.value,
                expected_effect=f"{', '.join(used_selectors)} no longer exceeds the {viewport}px viewport; other viewports keep layout intent.",
                alternatives=["Hide the overflowing element (rejected: removes content).", "Add overflow-x:hidden globally (rejected: hides the symptom and clips content)."],
                requires_verification_commands=True,
                provider=self.id,
                metadata={"selectors": used_selectors, "viewport_width": viewport, "offenders": offenders},
            )
        ]


class StrategyRegistry:
    """Registry of repair strategies with metadata inspection and category lookup."""

    def __init__(self, strategies: list[RepairStrategy] | None = None) -> None:
        self._strategies: dict[str, RepairStrategy] = {}
        for strategy in strategies or []:
            self.register(strategy)

    def register(self, strategy: RepairStrategy, *, replace: bool = False) -> None:
        if not isinstance(strategy, RepairStrategy) or not isinstance(getattr(strategy, "metadata", None), StrategyMetadata):
            raise TypeError("strategy must be a RepairStrategy with StrategyMetadata")
        meta = strategy.metadata
        if not meta.id or not meta.categories or not meta.validation_requirements:
            raise ValueError("strategy metadata requires id, categories and validation_requirements")
        if meta.id in self._strategies and not replace:
            raise ValueError(f"strategy already registered: {meta.id}")
        self._strategies[meta.id] = strategy

    def get(self, strategy_id: str) -> RepairStrategy | None:
        return self._strategies.get(strategy_id)

    def all(self) -> list[RepairStrategy]:
        return list(self._strategies.values())

    def for_category(self, category: str) -> list[RepairStrategy]:
        return [s for s in self._strategies.values() if category in s.metadata.categories]

    def describe_all(self) -> list[dict[str, Any]]:
        return [s.describe() for s in self._strategies.values()]


def default_repair_strategies() -> list[RepairStrategy]:
    legacy = [LegacyProviderStrategy(provider) for provider in default_repair_providers()]
    return [
        *legacy,
        PythonMissingImportStrategy(),
        PythonKeywordArgumentStrategy(),
        CrossLayerContractStrategy(),
        UIStyleOverflowStrategy(),
    ]


def build_strategy_registry() -> StrategyRegistry:
    return StrategyRegistry(default_repair_strategies())


__all__ = [
    "CrossLayerContractStrategy",
    "LegacyProviderStrategy",
    "PythonKeywordArgumentStrategy",
    "PythonMissingImportStrategy",
    "RepairStrategy",
    "StrategyMetadata",
    "StrategyRegistry",
    "UIStyleOverflowStrategy",
    "build_strategy_registry",
    "default_repair_strategies",
]
