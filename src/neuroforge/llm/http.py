"""HTTP transport with bounded retries, rate-limit handling and secret scrubbing."""

from __future__ import annotations

import email.utils
import http.client
import json
import random
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ..errors import (
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderRequestError,
    ProviderResponseError,
    ProviderServerError,
    ProviderTimeoutError,
)

RETRYABLE_STATUS = frozenset({408, 409, 425, 429, 500, 502, 503, 504})
_UA = "NeuroForge/0.2 (+https://github.com/parham6464/neuroforge)"


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    url: str = ""

    def json(self) -> Any:
        try:
            return json.loads(self.body.decode("utf-8", errors="replace"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderResponseError("provider returned a non-JSON response", category="invalid_response") from exc

    def text(self, limit: int = 2000) -> str:
        return self.body[:limit].decode("utf-8", errors="replace")


class TransportError(Exception):
    def __init__(self, message: str, *, kind: str = "network", timeout: bool = False) -> None:
        super().__init__(message)
        self.kind = kind
        self.timeout = timeout


class Transport:
    def send(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> HttpResponse:
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return HttpResponse(
                    status=response.status,
                    headers={k.lower(): v for k, v in response.headers.items()},
                    body=response.read(),
                    url=url,
                )
        except urllib.error.HTTPError as exc:
            try:
                payload = exc.read()
            except OSError:
                payload = b""
            return HttpResponse(
                status=exc.code,
                headers={k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])},
                body=payload,
                url=url,
            )
        except urllib.error.URLError as exc:
            reason = exc.reason
            timeout = isinstance(reason, TimeoutError) or "timed out" in str(reason).lower()
            raise TransportError(f"{type(reason).__name__}: {reason}", timeout=timeout) from exc
        except TimeoutError as exc:
            raise TransportError(f"TimeoutError: {exc}", timeout=True) from exc
        except (OSError, http.client.HTTPException) as exc:
            raise TransportError(f"{type(exc).__name__}: {exc}") from exc

    def open(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> Any:
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            try:
                payload = exc.read()
            except OSError:
                payload = b""
            return _ErrorResponse(
                status=exc.code,
                headers={k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])},
                body=payload,
            )
        except urllib.error.URLError as exc:
            reason = exc.reason
            timeout_flag = isinstance(reason, TimeoutError) or "timed out" in str(reason).lower()
            raise TransportError(f"{type(reason).__name__}: {reason}", timeout=timeout_flag) from exc
        except TimeoutError as exc:
            raise TransportError(f"TimeoutError: {exc}", timeout=True) from exc
        except (OSError, http.client.HTTPException) as exc:
            raise TransportError(f"{type(exc).__name__}: {exc}") from exc


class _ErrorResponse:
    def __init__(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.status = status
        self.headers = headers
        self._body = body

    def read(self, *_: Any) -> bytes:
        return self._body

    def close(self) -> None:
        return None

    def __enter__(self) -> _ErrorResponse:
        return self

    def __exit__(self, *_: Any) -> bool:
        self.close()
        return False


def _retry_after_seconds(headers: dict[str, str]) -> float | None:
    value = headers.get("retry-after")
    if not value:
        return None
    try:
        return max(0.0, float(value.strip()))
    except ValueError:
        try:
            parsed = email.utils.parsedate_to_datetime(value)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            return max(0.0, (parsed - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError):
            return None


def _safe_error_detail(response: HttpResponse, secrets: tuple[str, ...]) -> tuple[str, str]:
    text = response.text(3000)
    detail = ""
    code = ""
    try:
        data = json.loads(text)
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, dict):
            detail = str(error.get("message") or "")
            code = str(error.get("type") or error.get("code") or error.get("status") or "")
        elif isinstance(error, str):
            detail = error
        elif isinstance(data, dict):
            detail = str(data.get("message") or data.get("detail") or "")
            code = str(data.get("code") or data.get("type") or "")
    except json.JSONDecodeError:
        detail = " ".join(text.split())
    detail = detail[:240]
    for secret in secrets:
        if secret and len(secret) >= 4:
            detail = detail.replace(secret, "[redacted]")
            code = code.replace(secret, "[redacted]")
    return code[:60], " ".join(detail.split())


def raise_for_response(
    response: HttpResponse,
    *,
    provider: str,
    secrets: tuple[str, ...] = (),
) -> None:
    if 200 <= response.status < 300:
        return
    code, detail = _safe_error_detail(response, secrets)
    message = f"{provider}: HTTP {response.status}" + (f" ({code})" if code else "") + (f": {detail}" if detail else "")
    common = {"provider": provider, "status": response.status}
    if response.status in {401, 403}:
        raise ProviderAuthError(message, **common)
    if response.status == 429:
        raise ProviderRateLimitError(message, retry_after=_retry_after_seconds(response.headers), **common)
    if response.status in {408, 504}:
        raise ProviderTimeoutError(message, **common)
    if response.status >= 500:
        raise ProviderServerError(message, **common)
    raise ProviderRequestError(message, **common)


@dataclass
class HttpClient:
    max_retries: int = 3
    backoff_base: float = 0.5
    max_backoff: float = 8.0
    sleep: Callable[[float], None] = time.sleep
    jitter: float = 0.1
    on_retry: Callable[[int, str, float], None] | None = None
    transport: Transport = field(default_factory=Transport)
    retries_used: int = 0

    def _delay(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(retry_after, self.max_backoff)
        base = min(self.max_backoff, self.backoff_base * (2 ** max(attempt - 1, 0)))
        return base + (random.uniform(0, base * self.jitter) if self.jitter else 0.0)

    def _headers(self, headers: dict[str, str]) -> dict[str, str]:
        merged = {"User-Agent": _UA}
        merged.update(headers)
        return merged

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
        body: bytes | None = None,
        timeout: float = 60.0,
        provider: str = "provider",
        secrets: tuple[str, ...] = (),
        allow_statuses: frozenset[int] = frozenset(),
    ) -> HttpResponse:
        data = body
        send_headers = self._headers({"Accept": "application/json", **(headers or {})})
        if json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            send_headers["Content-Type"] = "application/json"
        attempts = max(0, self.max_retries) + 1
        last_error: ProviderError | None = None
        for attempt in range(1, attempts + 1):
            try:
                response = self.transport.send(method, url, send_headers, data, timeout)
            except TransportError as exc:
                last_error = (
                    ProviderTimeoutError(f"{provider}: request timed out ({exc})", provider=provider)
                    if exc.timeout
                    else ProviderServerError(f"{provider}: network error ({exc})", provider=provider)
                )
                if attempt < attempts:
                    delay = self._delay(attempt, None)
                    self.retries_used += 1
                    if self.on_retry:
                        self.on_retry(attempt, "transport_error", delay)
                    self.sleep(delay)
                    continue
                raise last_error from exc
            if response.status in RETRYABLE_STATUS and response.status not in allow_statuses and attempt < attempts:
                delay = self._delay(attempt, _retry_after_seconds(response.headers))
                self.retries_used += 1
                if self.on_retry:
                    self.on_retry(attempt, f"http_{response.status}", delay)
                self.sleep(delay)
                continue
            if response.status not in allow_statuses:
                raise_for_response(response, provider=provider, secrets=secrets)
            return response
        raise last_error or ProviderError(f"{provider}: request failed", provider=provider)

    def stream(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
        timeout: float = 60.0,
        provider: str = "provider",
        secrets: tuple[str, ...] = (),
    ) -> Iterator[tuple[str, str]]:
        """Yield ``(event, data)`` pairs from a server-sent-events response."""
        body = json.dumps(json_body, ensure_ascii=False).encode("utf-8") if json_body is not None else None
        send_headers = self._headers({"Accept": "text/event-stream", "Content-Type": "application/json", **(headers or {})})
        attempts = max(0, self.max_retries) + 1
        response: Any = None
        for attempt in range(1, attempts + 1):
            try:
                response = self.transport.open(method, url, send_headers, body, timeout)
            except TransportError as exc:
                if attempt < attempts:
                    delay = self._delay(attempt, None)
                    self.retries_used += 1
                    if self.on_retry:
                        self.on_retry(attempt, "transport_error", delay)
                    self.sleep(delay)
                    continue
                if exc.timeout:
                    raise ProviderTimeoutError(f"{provider}: streaming request timed out", provider=provider) from exc
                raise ProviderServerError(f"{provider}: network error ({exc})", provider=provider) from exc
            status = getattr(response, "status", 200)
            if isinstance(response, _ErrorResponse) or status >= 400:
                raw = response.read()
                response.close()
                fake = HttpResponse(status=status, headers=dict(getattr(response, "headers", {}) or {}), body=raw if isinstance(raw, bytes) else bytes(raw or b""))
                if status in RETRYABLE_STATUS and attempt < attempts:
                    delay = self._delay(attempt, _retry_after_seconds(fake.headers))
                    self.retries_used += 1
                    if self.on_retry:
                        self.on_retry(attempt, f"http_{status}", delay)
                    self.sleep(delay)
                    continue
                raise_for_response(fake, provider=provider, secrets=secrets)
            break
        if response is None:
            raise ProviderServerError(f"{provider}: no stream response", provider=provider)
        event = ""
        data_lines: list[str] = []
        try:
            while True:
                raw_line = response.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n") if isinstance(raw_line, bytes) else str(raw_line).rstrip("\r\n")
                if line == "":
                    if data_lines:
                        yield event or "message", "\n".join(data_lines)
                    event, data_lines = "", []
                    continue
                if line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data_lines.append(line[5:].lstrip())
            if data_lines:
                yield event or "message", "\n".join(data_lines)
        finally:
            try:
                response.close()
            except Exception:
                pass
