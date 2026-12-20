"""OpenAPI 3.x contract linting and deterministic live contract checks.

Generates deterministic valid and invalid requests from the spec's own JSON
Schemas, sends them to an explicitly supplied base URL and validates response
shape. Operations protected by a security scheme are reported as blocked when
no ``auth_headers`` are supplied, never as passed.
"""

from __future__ import annotations

import json
import time
import urllib.parse
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ..core.models import Evidence, TestStatus
from ..llm.tools import SchemaValidationError, validate_json
from .api import ApiProbe

_METHODS = ("get", "post", "put", "patch", "delete", "options", "head")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class SpecResolver:
    def __init__(self, spec: dict[str, Any]) -> None:
        self.spec = spec

    def resolve(self, node: Any, seen: tuple[str, ...] = ()) -> Any:
        if isinstance(node, dict) and "$ref" in node:
            ref = str(node["$ref"])
            if not ref.startswith("#/"):
                raise ValueError(f"only local $ref values are supported; refusing remote reference: {ref[:120]}")
            if ref in seen:
                raise ValueError(f"cyclic $ref: {ref}")
            target: Any = self.spec
            for part in ref[2:].split("/"):
                part = part.replace("~1", "/").replace("~0", "~")
                if not isinstance(target, dict) or part not in target:
                    raise ValueError(f"unresolved $ref: {ref}")
                target = target[part]
            return self.resolve(target, (*seen, ref))
        if isinstance(node, dict):
            return {k: self.resolve(v, seen) for k, v in node.items()}
        if isinstance(node, list):
            return [self.resolve(item, seen) for item in node]
        return node


def _sample(schema: Any, resolver: SpecResolver, depth: int = 0) -> Any:
    if depth > 8 or not isinstance(schema, dict):
        return "sample"
    schema = resolver.resolve(schema)
    if "example" in schema:
        return schema["example"]
    if "default" in schema:
        return schema["default"]
    if "const" in schema:
        return schema["const"]
    if isinstance(schema.get("enum"), list) and schema["enum"]:
        return schema["enum"][0]
    if "allOf" in schema:
        merged: dict[str, Any] = {"type": "object", "properties": {}, "required": []}
        for part in schema["allOf"]:
            part = resolver.resolve(part)
            merged["properties"].update(part.get("properties", {}) or {})
            merged["required"] += list(part.get("required", []) or [])
        return _sample(merged, resolver, depth + 1)
    for key in ("oneOf", "anyOf"):
        if isinstance(schema.get(key), list) and schema[key]:
            return _sample(schema[key][0], resolver, depth + 1)
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "string")
    if kind == "object" or "properties" in schema:
        properties = schema.get("properties", {}) or {}
        required = list(schema.get("required", []) or [])
        names = required or list(properties)[:8]
        return {name: _sample(properties.get(name, {}), resolver, depth + 1) for name in names}
    if kind == "array":
        count = int(schema.get("minItems") or 1)
        item = _sample(schema.get("items", {"type": "string"}), resolver, depth + 1)
        return [item for _ in range(max(1, min(count, 3)))]
    if kind == "integer":
        value = int(schema.get("minimum", 1)) if schema.get("minimum") is not None else 1
        if schema.get("maximum") is not None:
            value = min(value, int(schema["maximum"]))
        return value
    if kind == "number":
        value = float(schema.get("minimum", 1.0)) if schema.get("minimum") is not None else 1.0
        if schema.get("maximum") is not None:
            value = min(value, float(schema["maximum"]))
        return value
    if kind == "boolean":
        return True
    if kind == "string" or kind is None:
        fmt = schema.get("format")
        if fmt == "email":
            return "user@example.com"
        if fmt == "date":
            return "2026-12-20"
        if fmt == "date-time":
            return "2026-12-20T12:00:00Z"
        if fmt == "uuid":
            return "123e4567-e89b-12d3-a456-426614174000"
        if fmt == "uri":
            return "https://example.test/resource"
        if fmt == "phone":
            return "09123456789"
        minimum = max(int(schema.get("minLength", 2)), 2)
        value = "sample" if minimum <= 6 else "s" * minimum
        if schema.get("maxLength") is not None:
            value = value[: int(schema["maxLength"])]
        return value
    return None


def _wrong_type_value(schema: dict[str, Any]) -> Any:
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "string")
    if kind == "string":
        return 12345
    if kind in {"integer", "number"}:
        return "not-a-number"
    if kind == "boolean":
        return "maybe"
    if kind == "array":
        return "not-an-array"
    if kind == "object":
        return "not-an-object"
    return 12345


@dataclass
class ContractOperation:
    method: str
    path: str
    operation_id: str
    parameters: list[dict[str, Any]] = field(default_factory=list)
    request_schema: dict[str, Any] | None = None
    response_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    secured: bool = False
    valid_statuses: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContractRunResult:
    spec_source: str
    base_url: str
    started_at: str
    duration_ms: int = 0
    operations: int = 0
    lint_issues: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    summary: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "spec_source": self.spec_source,
            "base_url": self.base_url,
            "started_at": self.started_at,
            "duration_ms": self.duration_ms,
            "operations": self.operations,
            "lint_issues": self.lint_issues,
            "evidence": [ev.to_dict() for ev in self.evidence],
            "summary": self.summary,
        }


class OpenApiContractTester:
    def __init__(self, spec: dict[str, Any], *, source: str = "<memory>") -> None:
        if not isinstance(spec, dict):
            raise ValueError("OpenAPI spec must be an object")
        self.spec = spec
        self.source = source
        self.resolver = SpecResolver(spec)
        self.issues: list[str] = []
        self.operations: list[ContractOperation] = []
        self._parse()

    @classmethod
    def load(cls, path: str | Path) -> OpenApiContractTester:
        file = Path(path)
        if not file.is_file():
            raise FileNotFoundError(f"OpenAPI spec not found: {file}")
        text = file.read_text(encoding="utf-8")
        try:
            data = yaml.safe_load(text) if file.suffix.lower() in {".yaml", ".yml"} else json.loads(text)
        except Exception as exc:
            raise ValueError(f"cannot parse OpenAPI spec {file.name}: {type(exc).__name__}") from exc
        return cls(data, source=str(file))

    def _parse(self) -> None:
        version = str(self.spec.get("openapi") or "")
        if not version.startswith("3."):
            if self.spec.get("swagger"):
                self.issues.append(f"Swagger {self.spec.get('swagger')} is not supported directly; convert to OpenAPI 3.x")
            else:
                self.issues.append("missing or unsupported 'openapi' version (3.x required)")
        if not isinstance(self.spec.get("info"), dict):
            self.issues.append("missing info object")
        paths = self.spec.get("paths")
        if not isinstance(paths, dict) or not paths:
            self.issues.append("spec has no paths")
            return
        global_security = self.spec.get("security")
        for raw_path, raw_item in paths.items():
            try:
                path_item = self.resolver.resolve(raw_item)
            except ValueError as exc:
                self.issues.append(f"{raw_path}: {exc}")
                path_item = raw_item
            if not isinstance(path_item, dict) or "$ref" in path_item:
                continue
            shared_params = list(path_item.get("parameters") or [])
            path_vars = set(part.split("}", 1)[0] for part in raw_path.split("{") if "}" in part)
            for method in _METHODS:
                raw_op = path_item.get(method)
                if not isinstance(raw_op, dict):
                    continue
                op_id = str(raw_op.get("operationId") or f"{method}:{raw_path}")
                try:
                    op = self.resolver.resolve(raw_op)
                except ValueError as exc:
                    self.issues.append(f"{method.upper()} {raw_path}: {exc}")
                    op = raw_op
                params: list[dict[str, Any]] = []
                for raw_param in shared_params + list(op.get("parameters") or []):
                    try:
                        param = self.resolver.resolve(raw_param)
                    except ValueError as exc:
                        self.issues.append(f"{method.upper()} {raw_path}: {exc}")
                        continue
                    if isinstance(param, dict) and param.get("in") == "path" and "required" not in param:
                        self.issues.append(f"{method.upper()} {raw_path}: path parameter '{param.get('name')}' should be required=true")
                    if isinstance(param, dict):
                        params.append(param)
                declared_path_params = {p.get("name") for p in params if p.get("in") == "path"}
                for missing in sorted(path_vars - declared_path_params):
                    self.issues.append(f"{method.upper()} {raw_path}: path variable '{{{missing}}}' has no parameter definition")
                responses = op.get("responses")
                if not isinstance(responses, dict) or not responses:
                    self.issues.append(f"{method.upper()} {raw_path}: no responses declared")
                    responses = {}
                valid_statuses = sorted({int(str(code)) for code in responses if str(code).startswith("2") and str(code).isdigit()})
                response_schemas: dict[str, dict[str, Any]] = {}
                for code, raw_response in responses.items():
                    try:
                        response = self.resolver.resolve(raw_response)
                    except ValueError as exc:
                        self.issues.append(f"{method.upper()} {raw_path} response {code}: {exc}")
                        continue
                    if not isinstance(response, dict):
                        continue
                    content = response.get("content") or {}
                    media = content.get("application/json") if isinstance(content, dict) else None
                    if isinstance(media, dict) and isinstance(media.get("schema"), dict):
                        response_schemas[str(code)] = self.resolver.resolve(media["schema"])
                req_schema: dict[str, Any] | None = None
                request_body = op.get("requestBody")
                if isinstance(request_body, dict):
                    try:
                        request_body = self.resolver.resolve(request_body)
                    except ValueError as exc:
                        self.issues.append(f"{method.upper()} {raw_path} requestBody: {exc}")
                        request_body = None
                    if isinstance(request_body, dict):
                        content = request_body.get("content") or {}
                        media = content.get("application/json") if isinstance(content, dict) else None
                        if isinstance(media, dict) and isinstance(media.get("schema"), dict):
                            req_schema = self.resolver.resolve(media["schema"])
                            if not isinstance(req_schema.get("type"), str) and "properties" not in req_schema and "$ref" not in req_schema:
                                self.issues.append(f"{method.upper()} {raw_path}: requestBody JSON schema has no type/properties")
                        elif request_body.get("required"):
                            self.issues.append(f"{method.upper()} {raw_path}: required requestBody has no application/json schema")
                security = op.get("security", global_security)
                secured = isinstance(security, list) and len(security) > 0 and not any(rule == {} for rule in security)
                self.operations.append(
                    ContractOperation(
                        method=method.upper(),
                        path=raw_path,
                        operation_id=op_id,
                        parameters=params,
                        request_schema=req_schema,
                        response_schemas=response_schemas,
                        secured=secured,
                        valid_statuses=valid_statuses or [200, 201, 204],
                    )
                )

    def lint(self) -> list[str]:
        return list(self.issues)

    def _build_valid_request(self, op: ContractOperation, base_url: str, extra_headers: dict[str, str] | None) -> tuple[str, Any, dict[str, str]]:
        path = op.path
        query: list[tuple[str, str]] = []
        headers = dict(extra_headers or {})
        for param in op.parameters:
            location, name = param.get("in"), str(param.get("name") or "")
            schema = self.resolver.resolve(param.get("schema") or {"type": "string"})
            value = param.get("example", _sample(schema, self.resolver))
            if location == "path":
                path = path.replace("{" + name + "}", urllib.parse.quote(str(value), safe=""))
            elif location == "query" and (param.get("required") or value is not None):
                if isinstance(value, (dict, list)):
                    value = json.dumps(value)
                query.append((name, str(value)))
            elif location == "header":
                headers.setdefault(name, str(value))
        url = base_url.rstrip("/") + "/" + path.lstrip("/")
        if query:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(query)
        payload = _sample(op.request_schema, self.resolver) if op.request_schema is not None else None
        return url, payload, headers

    def run(
        self,
        base_url: str,
        *,
        auth_headers: dict[str, str] | None = None,
        operation_id: str | None = None,
        timeout: int = 10,
        probe: ApiProbe | None = None,
    ) -> ContractRunResult:
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("base_url must be http(s)")
        result = ContractRunResult(spec_source=self.source, base_url=base_url, started_at=_now(), operations=len(self.operations), lint_issues=self.lint())
        probe = probe or ApiProbe()
        started = time.perf_counter()
        ops = [op for op in self.operations if operation_id is None or op.operation_id == operation_id]
        for op in ops:
            url, valid_payload, headers = self._build_valid_request(op, base_url, auth_headers)
            name = f"{op.method} {op.path}"
            if op.secured and not auth_headers:
                result.evidence.append(
                    Evidence(
                        kind="api",
                        name=f"{name} [blocked: auth required]",
                        status=TestStatus.BLOCKED,
                        expected="security scheme satisfied before contract checks",
                        actual="no auth_headers supplied; protected operation was not tested",
                        details={"contract": True, "operation_id": op.operation_id, "case": "blocked_auth"},
                    )
                )
                continue
            send_headers = {k: v for k, v in headers.items() if k.lower() not in {"content-type", "content-length", "host"}}
            response = probe.request(op.method, url, json_body=valid_payload if op.request_schema is not None else None, headers=send_headers, timeout=timeout)
            success = response.status in op.valid_statuses
            detail = f"HTTP {response.status}" if response.status is not None else f"network error: {response.error}"
            expected = f"HTTP status in {op.valid_statuses} with contract-valid JSON response"
            if success and response.status != 204 and op.response_schemas:
                schema = op.response_schemas.get(str(response.status)) or op.response_schemas.get("default")
                if schema is not None and response.body:
                    try:
                        parsed = json.loads(response.body)
                        validate_json(parsed, schema)
                    except json.JSONDecodeError:
                        success, detail = False, f"HTTP {response.status} but response is not valid JSON"
                    except SchemaValidationError as exc:
                        success, detail = False, f"HTTP {response.status} but response violates schema: {exc}"
                elif schema is not None and not response.body:
                    success, detail = False, f"HTTP {response.status} but response body is empty; expected JSON matching schema"
            elif not success and response.status is not None:
                detail = f"HTTP {response.status} — expected one of {op.valid_statuses}"
            result.evidence.append(
                Evidence(
                    kind="api",
                    name=f"{name} [contract: valid request]",
                    status=TestStatus.PASSED if success else TestStatus.FAILED,
                    expected=expected,
                    actual=detail,
                    input_data={"payload": valid_payload} if valid_payload is not None else None,
                    details={"contract": True, "operation_id": op.operation_id, "case": "valid", "http_status": response.status, "response_excerpt": response.body[:500], "url": url, "elapsed_ms": response.elapsed_ms},
                    duration_ms=response.elapsed_ms,
                )
            )
            schema = op.request_schema
            if not isinstance(schema, dict) or op.method not in {"POST", "PUT", "PATCH", "DELETE"}:
                continue
            if not isinstance(valid_payload, dict) or valid_payload == {} and not schema.get("required"):
                continue
            properties = schema.get("properties", {}) or {}
            required = list(schema.get("required", []) or [])
            invalid_cases: list[tuple[str, Any, str]] = []
            if required:
                missing = dict(valid_payload)
                missing.pop(required[0], None)
                invalid_cases.append((f"missing_{required[0]}", missing, f"required field '{required[0]}' omitted"))
                first_schema = properties.get(required[0], {})
                if isinstance(first_schema, dict):
                    invalid_cases.append((f"wrong_type_{required[0]}", {**valid_payload, required[0]: _wrong_type_value(self.resolver.resolve(first_schema))}, f"wrong type for '{required[0]}'"))
            if not required and properties:
                first_name = next(iter(properties))
                first_schema = properties[first_name] if isinstance(properties[first_name], dict) else {}
                invalid_cases.append((f"wrong_type_{first_name}", {**valid_payload, first_name: _wrong_type_value(self.resolver.resolve(first_schema))}, f"wrong type for '{first_name}'"))
            for case_name, payload, description in invalid_cases[:2]:
                bad = probe.request(op.method, url, json_body=payload, headers=send_headers, timeout=timeout)
                rejected = bad.status is not None and 400 <= bad.status < 500 and bad.status not in {401, 403, 404, 405}
                result.evidence.append(
                    Evidence(
                        kind="api",
                        name=f"{name} [contract: {case_name}]",
                        status=TestStatus.PASSED if rejected else TestStatus.FAILED,
                        expected="validation rejection (400/409/422-style 4xx, not 401/403/404/405)",
                        actual=(f"HTTP {bad.status}" + (" — invalid input accepted or server error" if not rejected else "")) if bad.status is not None else f"network error: {bad.error}",
                        input_data={"payload": payload},
                        details={"contract": True, "operation_id": op.operation_id, "case": "invalid", "description": description, "http_status": bad.status, "response_excerpt": bad.body[:300], "url": url, "elapsed_ms": bad.elapsed_ms},
                        duration_ms=bad.elapsed_ms,
                    )
                )
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        counts: dict[str, int] = {"passed": 0, "failed": 0, "blocked": 0}
        for ev in result.evidence:
            if ev.status == TestStatus.PASSED:
                counts["passed"] += 1
            elif ev.status == TestStatus.FAILED:
                counts["failed"] += 1
            elif ev.status == TestStatus.BLOCKED:
                counts["blocked"] += 1
        counts["total"] = len(result.evidence)
        result.summary = counts
        return result
