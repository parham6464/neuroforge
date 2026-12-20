"""API probing and systematic input-variation test generation."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Any

from ..core.models import Evidence, TestStatus


@dataclass
class FieldSpec:
    name: str
    type: str = "string"  # string | integer | number | boolean
    required: bool = True
    min: float | None = None
    max: float | None = None
    min_length: int | None = None
    max_length: int | None = None
    format: str | None = None  # email | date | uuid | phone
    enum: list[Any] | None = None
    unicode_ok: bool = True  # set False for keys/codes/phone fields that must stay ASCII

    def sample(self) -> Any:
        if self.enum:
            return self.enum[0]
        if self.type == "integer":
            value = 1 if self.min is None else int(max(self.min, 1))
            if self.max is not None:
                value = min(value, int(self.max))
            return value
        if self.type == "number":
            return 1.0 if self.min is None else float(max(self.min, 1.0))
        if self.type == "boolean":
            return True
        if self.format == "email":
            return "user@example.com"
        if self.format == "date":
            return "2026-12-20"
        if self.format == "uuid":
            return "123e4567-e89b-12d3-a456-426614174000"
        if self.format == "phone":
            return "09123456789"
        base = "sample"
        minimum = max(self.min_length or 2, 2)
        if len(base) < minimum:
            base = base.ljust(minimum, "x")
        if self.max_length is not None and len(base) > self.max_length:
            base = base[: self.max_length]
        return base

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FieldSpec:
        allowed = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in data.items() if k in allowed})


@dataclass
class ApiTestCase:
    name: str
    kind: str  # valid | invalid | malformed
    payload: Any = None
    raw_body: str | None = None
    expect_valid: bool = False
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class InputVariationGenerator:
    def __init__(self, fields: list[FieldSpec] | list[dict[str, Any]]) -> None:
        self.fields = [f if isinstance(f, FieldSpec) else FieldSpec.from_dict(f) for f in fields]

    def valid_payload(self) -> dict[str, Any]:
        return {f.name: f.sample() for f in self.fields}

    def generate(self) -> list[ApiTestCase]:
        cases: list[ApiTestCase] = []
        valid = self.valid_payload()
        cases.append(ApiTestCase("valid_payload", "valid", payload=valid, expect_valid=True, description="well-formed payload"))
        cases.append(ApiTestCase("empty_object", "invalid", payload={}, expect_valid=False, description="all fields missing"))
        cases.append(ApiTestCase("malformed_json", "malformed", raw_body="{not valid json", expect_valid=False, description="broken JSON body"))
        for spec in self.fields:
            if spec.required:
                payload = dict(valid)
                payload.pop(spec.name, None)
                cases.append(ApiTestCase(f"missing_{spec.name}", "invalid", payload=payload, description="required field omitted"))
            cases.append(ApiTestCase(f"null_{spec.name}", "invalid", payload={**valid, spec.name: None}, description="null value"))
            if spec.type == "string":
                cases.append(ApiTestCase(f"empty_{spec.name}", "invalid", payload={**valid, spec.name: ""}, description="empty string"))
                if spec.enum:
                    bogus = "__not_a_valid_option__"
                    if bogus not in [str(e) for e in spec.enum]:
                        cases.append(ApiTestCase(f"bad_enum_{spec.name}", "invalid", payload={**valid, spec.name: bogus}, description="value outside enum"))
                else:
                    long_length = (spec.max_length if spec.max_length is not None else (spec.min_length or 0) + 300) + 200
                    cases.append(ApiTestCase(f"oversized_{spec.name}", "invalid", payload={**valid, spec.name: "x" * long_length}, description="string far above allowed length"))
                    if spec.format == "email":
                        cases.append(ApiTestCase(f"bad_format_{spec.name}", "invalid", payload={**valid, spec.name: "not-an-email"}, description="invalid email format"))
                    elif spec.format == "date":
                        cases.append(ApiTestCase(f"bad_format_{spec.name}", "invalid", payload={**valid, spec.name: "2026-13-45"}, description="invalid date format"))
                    elif spec.format == "uuid":
                        cases.append(ApiTestCase(f"bad_format_{spec.name}", "invalid", payload={**valid, spec.name: "not-a-uuid"}, description="invalid uuid format"))
                    elif spec.format == "phone":
                        cases.append(ApiTestCase(f"bad_format_{spec.name}", "invalid", payload={**valid, spec.name: "12345"}, description="invalid phone format"))
                    if spec.unicode_ok and spec.max_length is not None and spec.max_length >= 4:
                        unicode_value = ("تست🚀" * ((spec.max_length // 3) + 1))[: spec.max_length]
                        cases.append(ApiTestCase(f"unicode_{spec.name}", "valid", payload={**valid, spec.name: unicode_value}, expect_valid=True, description="unicode within max length"))
                cases.append(ApiTestCase(f"wrong_type_{spec.name}", "invalid", payload={**valid, spec.name: 12345}, description="number sent for string field"))
            elif spec.type == "integer":
                cases.append(ApiTestCase(f"wrong_type_{spec.name}", "invalid", payload={**valid, spec.name: "not-an-integer"}, description="string sent for integer field"))
                if spec.min is not None:
                    cases.append(ApiTestCase(f"below_min_{spec.name}", "invalid", payload={**valid, spec.name: int(spec.min) - 1}, description="below minimum boundary"))
                if spec.max is not None:
                    cases.append(ApiTestCase(f"above_max_{spec.name}", "invalid", payload={**valid, spec.name: int(spec.max) + 1}, description="above maximum boundary"))
                if spec.enum:
                    bogus = max([int(e) for e in spec.enum] + [0]) + 999
                    cases.append(ApiTestCase(f"bad_enum_{spec.name}", "invalid", payload={**valid, spec.name: bogus}, description="integer outside enum"))
            elif spec.type == "number":
                cases.append(ApiTestCase(f"wrong_type_{spec.name}", "invalid", payload={**valid, spec.name: "not-a-number"}, description="string sent for number field"))
                if spec.min is not None:
                    cases.append(ApiTestCase(f"below_min_{spec.name}", "invalid", payload={**valid, spec.name: float(spec.min) - 1}, description="below minimum boundary"))
            elif spec.type == "boolean":
                cases.append(ApiTestCase(f"wrong_type_{spec.name}", "invalid", payload={**valid, spec.name: "maybe"}, description="string sent for boolean field"))
        return cases


@dataclass
class ApiResponse:
    status: int | None
    body: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    elapsed_ms: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ApiProbe:
    def request(
        self,
        method: str,
        url: str,
        *,
        json_body: Any = None,
        raw_body: str | bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: int = 10,
    ) -> ApiResponse:
        hdrs = {"Accept": "application/json", "User-Agent": "NeuroForgeProbe/0.1"}
        if headers:
            hdrs.update(headers)
        data: bytes | None = None
        if raw_body is not None:
            data = raw_body.encode("utf-8") if isinstance(raw_body, str) else raw_body
            hdrs.setdefault("Content-Type", "application/json")
        elif json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(url, data=data, headers=hdrs, method=method.upper())
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read(200_000).decode("utf-8", errors="replace")
                elapsed = int((time.perf_counter() - started) * 1000)
                return ApiResponse(status=response.status, body=body, headers=dict(response.headers.items()), elapsed_ms=elapsed)
        except urllib.error.HTTPError as exc:
            body = exc.read(200_000).decode("utf-8", errors="replace") if exc.fp else ""
            elapsed = int((time.perf_counter() - started) * 1000)
            return ApiResponse(status=exc.code, body=body, headers=dict(exc.headers.items()) if exc.headers else {}, elapsed_ms=elapsed)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            elapsed = int((time.perf_counter() - started) * 1000)
            return ApiResponse(status=None, elapsed_ms=elapsed, error=f"{type(exc).__name__}: {exc}")

    def run_variations(
        self,
        base_url: str,
        endpoint: str,
        fields: list[FieldSpec] | list[dict[str, Any]],
        *,
        method: str = "POST",
        headers: dict[str, str] | None = None,
        expected_valid: tuple[int, ...] = (200, 201, 204),
        timeout: int = 10,
        max_cases: int | None = None,
    ) -> list[Evidence]:
        url = base_url.rstrip("/") + "/" + endpoint.lstrip("/")
        cases = InputVariationGenerator(fields).generate()
        if max_cases is not None:
            # Always keep the valid case, then a deterministic spread of invalid cases.
            valid_cases = [c for c in cases if c.expect_valid][:1]
            invalid = [c for c in cases if not c.expect_valid][: max(max_cases - 1, 0)]
            cases = valid_cases + invalid
        evidence: list[Evidence] = []
        for case in cases:
            response = self.request(
                method, url, json_body=case.payload if case.raw_body is None else None, raw_body=case.raw_body, headers=headers, timeout=timeout
            )
            input_data = {"payload": case.payload} if case.raw_body is None else {"raw_body": case.raw_body}
            if case.expect_valid:
                ok = response.status in expected_valid
                expected = f"status in {list(expected_valid)} (valid input must be accepted)"
                actual = f"HTTP {response.status}" if response.status is not None else f"network error: {response.error}"
            else:
                ok = response.status is not None and 400 <= response.status < 500
                expected = "4xx rejection (invalid input must not be accepted or crash the server)"
                if response.status is None:
                    actual = f"network error: {response.error}"
                elif 200 <= response.status < 300:
                    actual = f"HTTP {response.status} — invalid input was accepted"
                elif response.status >= 500:
                    actual = f"HTTP {response.status} — server error instead of validation error"
                else:
                    actual = f"HTTP {response.status}"
            evidence.append(
                Evidence(
                    kind="api",
                    name=f"{method.upper()} {endpoint} [{case.name}]",
                    status=TestStatus.PASSED if ok else TestStatus.FAILED,
                    expected=expected,
                    actual=actual,
                    input_data=input_data,
                    details={
                        "url": url,
                        "http_status": response.status,
                        "response_excerpt": response.body[:500],
                        "elapsed_ms": response.elapsed_ms,
                        "case_kind": case.kind,
                        "description": case.description,
                        "error": response.error,
                    },
                    duration_ms=response.elapsed_ms,
                )
            )
        return evidence
