"""Controlled tool registry for model-requested actions.

Every model-triggered tool call passes through JSON-Schema-like validation and
NeuroForge's permission policy before any handler runs. Handlers in the default
registry are deterministic engines; nothing here lets a model edit source or
run arbitrary shell commands.
"""

from __future__ import annotations

import fnmatch
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..core.permissions import PermissionManager
from ..errors import PathEscapeError, PermissionDenied, PermissionRequired
from ..workspace import IGNORED_DIRS, ensure_within, read_text_safe
from .types import ToolResult, ToolSpec

__all__ = [
    "SchemaValidationError",
    "ToolDefinition",
    "ToolRegistry",
    "build_default_tools",
    "redact_mapping",
    "validate_json",
]

_SECRET_KEY = re.compile(r"(secret|token|password|passwd|api[_-]?key|authorization|cookie|credential|private[_-]?key)", re.IGNORECASE)
_SECRET_ENV_NAME = re.compile(r"(key|secret|token|password|passwd|credential|auth)", re.IGNORECASE)


class SchemaValidationError(ValueError):
    """Tool arguments do not match the declared schema."""


def _type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def validate_json(value: Any, schema: dict[str, Any], path: str = "$") -> None:
    """Validate a JSON value against the subset of JSON Schema used by tools."""
    if not isinstance(schema, dict):
        return
    if "anyOf" in schema:
        errors: list[str] = []
        for option in schema["anyOf"]:
            try:
                validate_json(value, option, path)
                break
            except SchemaValidationError as exc:
                errors.append(str(exc))
        else:
            raise SchemaValidationError(f"{path}: does not match any allowed shape ({errors[0] if errors else 'no options'})")
        return
    if "oneOf" in schema:
        matches = 0
        for option in schema["oneOf"]:
            try:
                validate_json(value, option, path)
                matches += 1
            except SchemaValidationError:
                pass
        if matches != 1:
            raise SchemaValidationError(f"{path}: must match exactly one allowed shape (matched {matches})")
        return
    expected = schema.get("type")
    if isinstance(expected, list):
        if not any(_type_matches(value, item) for item in expected):
            raise SchemaValidationError(f"{path}: expected one of {expected}, got {type(value).__name__}")
    elif isinstance(expected, str) and not _type_matches(value, expected):
        raise SchemaValidationError(f"{path}: expected {expected}, got {type(value).__name__}")
    if "enum" in schema and value not in schema["enum"]:
        raise SchemaValidationError(f"{path}: value must be one of {schema['enum']}")
    if "const" in schema and value != schema["const"]:
        raise SchemaValidationError(f"{path}: value must equal {schema['const']!r}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < int(schema["minLength"]):
            raise SchemaValidationError(f"{path}: shorter than {schema['minLength']} characters")
        if "maxLength" in schema and len(value) > int(schema["maxLength"]):
            raise SchemaValidationError(f"{path}: longer than {schema['maxLength']} characters")
        if "pattern" in schema and not re.search(str(schema["pattern"]), value):
            raise SchemaValidationError(f"{path}: does not match the required pattern")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise SchemaValidationError(f"{path}: below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise SchemaValidationError(f"{path}: above maximum {schema['maximum']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < int(schema["minItems"]):
            raise SchemaValidationError(f"{path}: needs at least {schema['minItems']} item(s)")
        if "maxItems" in schema and len(value) > int(schema["maxItems"]):
            raise SchemaValidationError(f"{path}: allows at most {schema['maxItems']} item(s)")
        if "items" in schema:
            for index, item in enumerate(value):
                validate_json(item, schema["items"], f"{path}[{index}]")
    if isinstance(value, dict):
        for name in schema.get("required", []) or []:
            if name not in value:
                raise SchemaValidationError(f"{path}: missing required field '{name}'")
        properties = schema.get("properties", {}) or {}
        for name, item in value.items():
            if name in properties:
                validate_json(item, properties[name], f"{path}.{name}")
            elif schema.get("additionalProperties") is False:
                raise SchemaValidationError(f"{path}: unexpected field '{name}'")
            elif isinstance(schema.get("additionalProperties"), dict):
                validate_json(item, schema["additionalProperties"], f"{path}.{name}")


def redact_mapping(value: Any) -> Any:
    """Redact secret-looking keys from trace payloads (never log credentials)."""
    if isinstance(value, dict):
        return {str(k): ("[redacted]" if _SECRET_KEY.search(str(k)) else redact_mapping(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_mapping(v) for v in value]
    if isinstance(value, str) and len(value) > 400:
        return value[:400] + "…"
    return value


def _scrub_environment_secrets(text: str, limit: int = 800) -> str:
    for name, value in os.environ.items():
        if value and len(value) >= 6 and _SECRET_ENV_NAME.search(name):
            text = text.replace(value, "[redacted]")
    return text[:limit]


@dataclass
class ToolDefinition:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any], dict[str, Any]], Any]
    permission_action: str = "read.project"
    target: Callable[[dict[str, Any]], str] | str = "project"
    modes: tuple[str, ...] = ("report", "debug", "full_engineering")
    timeout_seconds: int = 60

    def spec(self) -> ToolSpec:
        return ToolSpec(name=self.name, description=self.description, input_schema=self.input_schema)


@dataclass
class ToolRegistry:
    tools: dict[str, ToolDefinition] = field(default_factory=dict)

    def register(
        self,
        name: str,
        description: str,
        input_schema: dict[str, Any],
        handler: Callable[[dict[str, Any], dict[str, Any]], Any],
        *,
        permission_action: str = "read.project",
        target: Callable[[dict[str, Any]], str] | str = "project",
        modes: tuple[str, ...] = ("report", "debug", "full_engineering"),
        timeout_seconds: int = 60,
    ) -> None:
        if not re.match(r"^[a-z][a-z0-9_]{1,48}$", name):
            raise ValueError(f"invalid tool name: {name!r}")
        if name in self.tools:
            raise ValueError(f"tool already registered: {name}")
        self.tools[name] = ToolDefinition(name, description, input_schema, handler, permission_action, target, tuple(modes), timeout_seconds)

    def specs(self, allowed: list[str] | tuple[str, ...] | None = None, *, mode: str | None = None) -> list[ToolSpec]:
        selected: list[ToolSpec] = []
        for name, tool in self.tools.items():
            if allowed is not None and name not in allowed:
                continue
            if mode is not None and mode not in tool.modes:
                continue
            selected.append(tool.spec())
        return selected

    def names(self) -> list[str]:
        return sorted(self.tools)

    def invoke(
        self,
        name: str,
        arguments: Any,
        permissions: PermissionManager,
        *,
        context: dict[str, Any] | None = None,
    ) -> ToolResult:
        started = time.perf_counter()
        tool = self.tools.get(name)
        if tool is None:
            return ToolResult(name=name, status="error", ok=False, error=f"unknown tool: {name}", duration_ms=0)
        ctx = dict(context or {})
        mode = ctx.get("mode")
        if mode and str(mode) not in tool.modes:
            return ToolResult(name=name, status="denied", ok=False, error=f"tool '{name}' is not available in mode '{mode}'", duration_ms=0)
        if arguments is None:
            arguments = {}
        try:
            validate_json(arguments, tool.input_schema)
        except SchemaValidationError as exc:
            return ToolResult(name=name, status="error", ok=False, error=f"invalid arguments: {exc}", duration_ms=int((time.perf_counter() - started) * 1000))

        target = tool.target(arguments) if callable(tool.target) else str(tool.target)
        decision = permissions.evaluate(tool.permission_action, target)
        if not decision.allowed:
            status = "approval_required" if decision.requires_approval else "denied"
            return ToolResult(
                name=name,
                status=status,
                ok=False,
                error=f"permission blocked for {tool.permission_action}: {decision.reason}",
                duration_ms=int((time.perf_counter() - started) * 1000),
                permission=decision.to_dict(),
            )
        try:
            output = tool.handler(arguments, ctx)
            if isinstance(output, ToolResult):
                if not output.duration_ms:
                    output.duration_ms = int((time.perf_counter() - started) * 1000)
                return output
            return ToolResult(name=name, status="ok", ok=True, content=output, duration_ms=int((time.perf_counter() - started) * 1000), permission=decision.to_dict())
        except PermissionRequired as exc:
            return ToolResult(name=name, status="approval_required", ok=False, error=_scrub_environment_secrets(str(exc)), permission=decision.to_dict(), duration_ms=int((time.perf_counter() - started) * 1000))
        except PermissionDenied as exc:
            return ToolResult(name=name, status="denied", ok=False, error=_scrub_environment_secrets(str(exc)), permission=decision.to_dict(), duration_ms=int((time.perf_counter() - started) * 1000))
        except Exception as exc:  # tool failures are returned as structured errors, never crash the loop
            return ToolResult(
                name=name,
                status="error",
                ok=False,
                error=_scrub_environment_secrets(f"{type(exc).__name__}: {exc}"),
                duration_ms=int((time.perf_counter() - started) * 1000),
                permission=decision.to_dict(),
            )


def _is_protected_path(nf: Any, rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    lowered = rel.lower()
    if name == ".env" or name.startswith(".env.") or name.endswith((".pem", ".key", ".p12", ".pfx")):
        return True
    patterns = list(getattr(nf.config, "protected_paths", []) or []) + list(getattr(nf.config, "never_touch", []) or [])
    for pattern in patterns:
        if fnmatch.fnmatch(lowered, str(pattern).lower()) or fnmatch.fnmatch(name.lower(), str(pattern).lower().lstrip("*/")):
            return True
    return False


def build_default_tools(nf: Any, *, mode: str | None = None) -> ToolRegistry:
    """Deterministic, permission-checked tools wired to real NeuroForge engines."""
    from ..intelligence.architecture import ArchitectureDetector
    from ..intelligence.impact import ImpactAnalyzer
    from ..knowledge.retrieval import KnowledgeEngine
    from ..product.requirements import ProductIntelligence

    registry = ToolRegistry()
    all_modes = ("report", "debug", "full_engineering")

    def ensure_index() -> None:
        if not nf.index.is_built():
            nf.index.build()

    def overview(_args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
        ensure_index()
        overview_data = nf.index.overview()
        profile = ArchitectureDetector().detect(nf.index)
        profile_data = profile.to_dict()
        return {
            "overview": overview_data,
            "architecture": {
                "style": profile_data.get("architecture_style", ""),
                "stack": profile.stack_technologies(),
                "primary_language": profile_data.get("primary_language", ""),
            },
            "architecture_details": profile_data,
            "test_files": nf.index.test_files()[:30],
            "note": "Indexed facts only; not proof that tests pass or the app runs.",
        }

    registry.register(
        "codebase_overview",
        "Return indexed file/language/symbol counts, detected architecture and stack, and test files. Read-only; facts from the local index.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        overview,
        permission_action="read.project",
        target="indexed project",
        modes=all_modes,
    )

    def search_code(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
        ensure_index()
        query = str(args["query"])
        limit = int(args.get("limit") or 8)
        return {"query": query, "results": nf.index.search(query, limit=limit)}

    registry.register(
        "search_code",
        "Search the incremental code index for files matching keywords (symbols, routes, models, docs). Read-only.",
        {
            "type": "object",
            "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 300}, "limit": {"type": "integer", "minimum": 1, "maximum": 20}},
            "required": ["query"],
            "additionalProperties": False,
        },
        search_code,
        permission_action="read.project",
        target="indexed project",
        modes=all_modes,
    )

    def read_file(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
        raw_path = str(args["path"]).replace("\\", "/")
        if raw_path.startswith("/") or re.match(r"^[A-Za-z]:", raw_path):
            raise PathEscapeError("absolute paths are not accepted; pass a project-relative path")
        try:
            resolved = ensure_within(nf.root, raw_path)
        except PathEscapeError as exc:
            raise PathEscapeError(str(exc)) from exc
        rel = resolved.relative_to(nf.root).as_posix()
        parts = rel.split("/")
        if any(part in IGNORED_DIRS or part == ".neuroforge" for part in parts):
            raise PermissionDenied(f"path is outside readable project sources: {rel}")
        if _is_protected_path(nf, rel):
            raise PermissionDenied(f"protected path cannot be read by a model tool: {rel}")
        if not resolved.is_file():
            raise FileNotFoundError(f"file not found: {rel}")
        text = read_text_safe(resolved)
        if text is None:
            raise ValueError(f"file is binary or too large to read safely: {rel}")
        max_chars = int(args.get("max_chars") or 6000)
        return {"path": rel, "chars": len(text), "truncated": len(text) > max_chars, "content": text[:max_chars]}

    registry.register(
        "read_file",
        "Read a UTF-8 project file by project-relative path, bounded by max_chars. Protected files (.env, keys, never_touch) and paths outside the project are refused.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "minLength": 1, "maxLength": 300},
                "max_chars": {"type": "integer", "minimum": 200, "maximum": 16000},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        read_file,
        permission_action="read.project",
        target=lambda a: str(a.get("path", "")),
        modes=all_modes,
    )

    def impact(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
        ensure_index()
        report = ImpactAnalyzer(nf.index).analyze(list(args["files"]), list(args.get("symbols") or []), depth=int(args.get("depth") or 3))
        return {"report": report.to_dict(), "markdown": report.to_markdown()}

    registry.register(
        "impact_analysis",
        "Analyse the blast radius of changing files/symbols: dependents, affected routes/models/tests, risk and migration hint.",
        {
            "type": "object",
            "properties": {
                "files": {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 1, "maxItems": 10},
                "symbols": {"type": "array", "items": {"type": "string"}, "maxItems": 10},
                "depth": {"type": "integer", "minimum": 1, "maximum": 5},
            },
            "required": ["files"],
            "additionalProperties": False,
        },
        impact,
        permission_action="read.project",
        target="indexed project",
        modes=all_modes,
    )

    def requirements(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
        ensure_index()
        blueprint = ProductIntelligence().analyze(str(args["request"]), nf.index.codebase_terms())
        data = blueprint.to_dict()
        data["markdown"] = blueprint.to_markdown()
        return data

    registry.register(
        "product_requirements",
        "Analyse a product request (Persian or English) and discover explicit/implicit requirements, roles and open questions.",
        {
            "type": "object",
            "properties": {"request": {"type": "string", "minLength": 3, "maxLength": 4000}},
            "required": ["request"],
            "additionalProperties": False,
        },
        requirements,
        permission_action="read.project",
        target="product analysis",
        modes=all_modes,
    )

    def knowledge_search(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
        hits = KnowledgeEngine().search(str(args["query"]), k=int(args.get("k") or 4))
        return {"hits": [hit.to_dict() for hit in hits]}

    registry.register(
        "knowledge_search",
        "Search the cited engineering knowledge corpus (BM25) and return provenance for each hit.",
        {
            "type": "object",
            "properties": {"query": {"type": "string", "minLength": 2, "maxLength": 400}, "k": {"type": "integer", "minimum": 1, "maximum": 8}},
            "required": ["query"],
            "additionalProperties": False,
        },
        knowledge_search,
        permission_action="read.project",
        target="knowledge corpus",
        modes=all_modes,
    )

    def memory_search(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
        hits = nf.memory.search(str(args["query"]), limit=int(args.get("limit") or 6))
        return {"hits": hits}

    registry.register(
        "memory_search",
        "Search project memory (ADRs, failure lessons, architecture facts and prior sessions).",
        {
            "type": "object",
            "properties": {"query": {"type": "string", "minLength": 2, "maxLength": 400}, "limit": {"type": "integer", "minimum": 1, "maximum": 12}},
            "required": ["query"],
            "additionalProperties": False,
        },
        memory_search,
        permission_action="read.project",
        target="project memory",
        modes=all_modes,
    )

    def record_decision(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
        return nf.memory.record_decision(
            str(args["title"]),
            str(args.get("context") or ""),
            str(args["decision"]),
            topic=args.get("topic"),
            sources=list(args.get("sources") or []),
        )

    if mode != "report":
        registry.register(
            "record_decision",
            "Record an Architecture Decision Record (ADR) in project memory. Use only for significant, user-requested or clearly justified decisions.",
            {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 3, "maxLength": 160},
                    "decision": {"type": "string", "minLength": 3, "maxLength": 2000},
                    "context": {"type": "string", "maxLength": 2000},
                    "topic": {"type": "string", "maxLength": 80},
                    "sources": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
                },
                "required": ["title", "decision"],
                "additionalProperties": False,
            },
            record_decision,
            permission_action="write.memory",
            target="project memory",
            modes=("debug", "full_engineering"),
        )

        def run_tests(_args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
            command = nf.config.test_command
            if not command:
                raise ValueError("no test_command configured; add it to .neuroforge/config.json or pass it from the CLI")
            evidence = nf.test_runner.run(command, cwd=nf.root, name="tests: configured command")
            return evidence.to_dict()

        registry.register(
            "run_project_tests",
            "Run the project's pre-configured test command and return real evidence (status, output excerpt, duration). The model cannot supply arbitrary commands.",
            {"type": "object", "properties": {}, "additionalProperties": False},
            run_tests,
            permission_action="run.tests",
            target="configured test command",
            modes=("debug", "full_engineering"),
        )

    def git_diff(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
        from ..agents.review import IndependentReviewer

        reviewer = IndependentReviewer(nf.root)
        changed = reviewer.working_tree_changes()
        diff = reviewer.diff_unified(changed) if changed else ""
        max_chars = int(args.get("max_chars") or 6000)
        return {"changed_files": changed, "diff_chars": len(diff), "truncated": len(diff) > max_chars, "diff": diff[:max_chars]}

    registry.register(
        "git_diff",
        "List working-tree changed files and return the unified diff (bounded). Read-only; useful for review.",
        {"type": "object", "properties": {"max_chars": {"type": "integer", "minimum": 500, "maximum": 12000}}, "additionalProperties": False},
        git_diff,
        permission_action="read.project",
        target="working tree diff",
        modes=all_modes,
    )

    return registry
