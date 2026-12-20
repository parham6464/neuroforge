"""LLM layer tests: real loopback HTTP servers for OpenAI-compatible, Anthropic and Gemini protocols."""

from __future__ import annotations

import json
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from neuroforge.core.config import ProviderConfig, load_config
from neuroforge.core.models import ExecutionMode
from neuroforge.core.permissions import PermissionManager
from neuroforge.errors import (
    ProviderAuthError,
    ProviderError,
)
from neuroforge.llm import (
    AnthropicProvider,
    GeminiProvider,
    HttpClient,
    LLMMessage,
    LLMOrchestrator,
    LocalOpenAIProvider,
    NullProvider,
    OpenAICompatibleProvider,
    PriceBook,
    SchemaValidationError,
    TokenUsage,
    ToolCall,
    ToolRegistry,
    ToolSpec,
    build_default_tools,
    build_provider,
    redact_mapping,
    validate_json,
)
from neuroforge.llm.orchestrator import extract_json_object, normalize_summary
from neuroforge.llm.providers import parse_json_text
from neuroforge.orchestrator import NeuroForge

SECRET = "sk-test-super-secret-key-1234567890"
PRICING = [
    {
        "provider": "openai_compatible",
        "model": "mock-1",
        "input_per_million": 2.0,
        "output_per_million": 4.0,
        "cached_input_per_million": 0.5,
        "source": "unit-test fixture (not a live price)",
        "retrieved_at": "2026-12-20",
    }
]


class StubState:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.queues: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.handler: Any = None

    def queue(self, method: str, path: str, *responses: dict[str, Any]) -> None:
        self.queues.setdefault((method, path), []).extend(responses)

    def next_response(self, method: str, path: str, body: Any) -> dict[str, Any]:
        if self.handler is not None:
            result = self.handler(method, path, body)
            if result is not None:
                return result
        key = (method, path.split("?", 1)[0])
        queue = self.queues.get(key) or self.queues.get((method, path))
        if not queue:
            return {"status": 500, "json": {"error": {"message": f"no queued response for {method} {path}"}}}
        return queue.pop(0)


def _json_response(status: int, payload: Any, headers: dict[str, str] | None = None) -> dict[str, Any]:
    return {"status": status, "json": payload, "headers": headers or {}}


class _Handler(BaseHTTPRequestHandler):
    server_version = "NeuroForgeTest/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return None

    def do_GET(self) -> None:  # noqa: N802
        self._handle()

    def do_POST(self) -> None:  # noqa: N802
        self._handle()

    def _handle(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8")) if raw else None
        except json.JSONDecodeError:
            body = raw.decode("utf-8", errors="replace")
        self.server.state.requests.append(  # type: ignore[attr-defined]
            {"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body}
        )
        response = self.server.state.next_response(self.command, self.path, body)  # type: ignore[attr-defined]
        if "delay" in response:
            import time

            time.sleep(float(response["delay"]))
        status = int(response.get("status", 200))
        headers = dict(response.get("headers") or {})
        if "sse" in response:
            payload = "".join(f"{line}\n" for line in response["sse"]).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(payload)
            self.wfile.flush()
            return
        if "body" in response:
            payload = str(response["body"]).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", response.get("content_type", "text/plain"))
        else:
            payload = json.dumps(response.get("json", {})).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture()
def stub() -> Any:
    state = StubState()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.state = state  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield {"url": base_url, "state": state, "server": server}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _openai_completion(text: str = "ok", *, usage: dict[str, Any] | None = None, tool_calls: list[dict[str, Any]] | None = None, finish: str = "stop") -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": text}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return _json_response(
        200,
        {
            "id": "cmpl-test-1",
            "model": "mock-1",
            "choices": [{"index": 0, "message": message, "finish_reason": finish}],
            "usage": usage or {"prompt_tokens": 100, "completion_tokens": 50, "prompt_tokens_details": {"cached_tokens": 20}},
        },
    )


def make_provider(stub: Any, **overrides: Any) -> OpenAICompatibleProvider:
    options = {
        "base_url": stub["url"],
        "model": "mock-1",
        "api_key_env": "NF_TEST_KEY",
        "pricing": PRICING,
        "client": HttpClient(max_retries=2, backoff_base=0.001, jitter=0.0, sleep=lambda _delay: None),
    }
    options.update(overrides)
    return OpenAICompatibleProvider(**options)


def make_nf(tmp_path: Path, sample_django: Path, provider: dict[str, Any] | None = None, *, allow_network: bool = True) -> NeuroForge:
    project = tmp_path / "proj"
    shutil.copytree(sample_django, project, ignore=shutil.ignore_patterns(".neuroforge", "__pycache__", "*.pyc"))
    state = project / ".neuroforge"
    state.mkdir(exist_ok=True)
    payload: dict[str, Any] = {"allow_network": allow_network}
    if provider is not None:
        payload["provider"] = provider
    (state / "config.json").write_text(json.dumps(payload), encoding="utf-8")
    return NeuroForge(project)


# --------------------------------------------------------------------------- pricing & config
def test_price_book_requires_dated_source_and_handles_missing_prices() -> None:
    with pytest.raises(ValueError):
        PriceBook.from_config([{"model": "m", "input_per_million": 1, "output_per_million": 2}])
    with pytest.raises(ValueError):
        PriceBook.from_config([{"model": "m", "input_per_million": -1, "output_per_million": 2, "source": "x", "retrieved_at": "2026-01-01"}])
    book = PriceBook.from_config(PRICING)
    usage = TokenUsage(input_tokens=1000, output_tokens=500, cached_input_tokens=200)
    cost, note = book.estimate("openai_compatible", "mock-1", usage)
    assert cost is not None and note == ""
    assert cost.amount == pytest.approx((800 * 2 + 200 * 0.5 + 500 * 4) / 1_000_000)
    assert cost.source.startswith("unit-test fixture") and cost.retrieved_at == "2026-12-20"
    missing, note = book.estimate("openai_compatible", "other-model", usage)
    assert missing is None and "unknown" in note


def test_provider_config_env_overrides_and_unknown_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".neuroforge").mkdir()
    (tmp_path / ".neuroforge" / "config.json").write_text(
        json.dumps({"provider": {"kind": "openai_compatible", "enabled": False, "pricing": PRICING}}), encoding="utf-8"
    )
    monkeypatch.setenv("NEUROFORGE_LLM_KIND", "anthropic")
    monkeypatch.setenv("NEUROFORGE_LLM_MODEL", "claude-test")
    monkeypatch.setenv("NEUROFORGE_LLM_ENABLED", "true")
    config = load_config(tmp_path)
    assert config.provider.kind == "anthropic" and config.provider.model == "claude-test" and config.provider.enabled is True
    assert config.provider.pricing == PRICING
    assert "sk-test" not in json.dumps(config.to_public_dict())
    (tmp_path / ".neuroforge" / "config.json").write_text(json.dumps({"provider": {"api_key": "nope"}}), encoding="utf-8")
    from neuroforge.errors import ConfigError

    with pytest.raises(ConfigError):
        load_config(tmp_path)


def test_build_provider_selects_adapters_and_safe_null() -> None:
    assert isinstance(build_provider(ProviderConfig(enabled=False)), NullProvider)
    openai = build_provider(ProviderConfig(enabled=True, kind="openai_compatible", base_url="https://x.test/v1", model="m"))
    assert isinstance(openai, OpenAICompatibleProvider)
    anthropic = build_provider(ProviderConfig(enabled=True, kind="anthropic", model="claude-test"))
    assert isinstance(anthropic, AnthropicProvider) and anthropic.base_url == "https://api.anthropic.com"
    gemini = build_provider(ProviderConfig(enabled=True, kind="gemini", model="gemini-test"))
    assert isinstance(gemini, GeminiProvider) and gemini.base_url.startswith("https://generativelanguage.googleapis.com")
    local = build_provider(ProviderConfig(enabled=True, kind="ollama", model="llama3"))
    assert isinstance(local, LocalOpenAIProvider) and local.base_url == "http://127.0.0.1:11434/v1"
    assert local.available is True  # local servers need no key
    assert isinstance(build_provider(ProviderConfig(enabled=True, kind="local", base_url="http://127.0.0.1:9999/v1", model="x")), LocalOpenAIProvider)


# --------------------------------------------------------------------------- OpenAI-compatible
def test_openai_complete_parses_usage_cost_models_and_never_leaks_key(stub: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NF_TEST_KEY", SECRET)
    stub["state"].queue("POST", "/chat/completions", _openai_completion("hello world"))
    stub["state"].queue("GET", "/models", _json_response(200, {"data": [{"id": "mock-1"}, {"id": "mock-2"}]}))
    provider = make_provider(stub)
    response = provider.complete([LLMMessage(role="user", content="hi")])
    assert response.text == "hello world" and response.provider == "openai_compatible" and response.model == "mock-1"
    assert response.usage.input_tokens == 100 and response.usage.output_tokens == 50 and response.usage.cached_input_tokens == 20
    assert response.usage.total_tokens == 150 and response.usage.requests == 1 and response.usage.retries == 0
    assert response.cost is not None and response.cost.amount == pytest.approx(0.00037)
    sent = stub["state"].requests[0]
    assert sent["headers"]["authorization"] == f"Bearer {SECRET}"  # sent only on the wire
    assert sent["body"]["max_tokens"] == 1200 and sent["body"]["temperature"] == 0.2
    assert provider.list_models() == ["mock-1", "mock-2"]
    assert SECRET not in json.dumps(response.to_dict()) and SECRET not in json.dumps(provider._finalize.__doc__ or "")


def test_openai_retries_rate_limit_and_redacts_secret_from_errors(stub: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NF_TEST_KEY", SECRET)
    sleeps: list[float] = []
    stub["state"].queue(
        "POST",
        "/chat/completions",
        _json_response(429, {"error": {"message": f"rate limited for {SECRET}"}}, {"Retry-After": "0"}),
        _openai_completion("after retry"),
    )
    provider = make_provider(stub, client=HttpClient(max_retries=2, backoff_base=0.5, jitter=0.0, sleep=sleeps.append))
    response = provider.complete([LLMMessage(role="user", content="hi")])
    assert response.text == "after retry" and sleeps == [0.0] and response.usage.retries == 1
    assert len(stub["state"].requests) == 2

    stub["state"].requests.clear()
    stub["state"].queue("POST", "/chat/completions", _json_response(401, {"error": {"message": f"bad key {SECRET}", "type": "auth_error"}}))
    with pytest.raises(ProviderAuthError) as exc:
        provider.complete([LLMMessage(role="user", content="hi")])
    assert len(stub["state"].requests) == 1  # auth errors are not retried
    assert SECRET not in str(exc.value) and "[redacted]" in str(exc.value)
    assert exc.value.category == "auth" and exc.value.status == 401


def test_openai_bounded_retries_exhaust_and_timeout_normalized(stub: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NF_TEST_KEY", SECRET)
    sleeps: list[float] = []
    stub["state"].handler = lambda method, path, body: _json_response(503, {"error": {"message": "overloaded"}})
    provider = make_provider(stub, client=HttpClient(max_retries=2, backoff_base=0.25, jitter=0.0, sleep=sleeps.append))
    with pytest.raises(ProviderError) as exc:
        provider.complete([LLMMessage(role="user", content="hi")])
    assert exc.value.category == "server_error" and exc.value.status == 503
    assert len(stub["state"].requests) == 3 and sleeps == [0.25, 0.5]


def test_openai_tool_call_parsing_structured_output_and_streaming(stub: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NF_TEST_KEY", SECRET)
    stub["state"].queue(
        "POST",
        "/chat/completions",
        _openai_completion(
            "",
            finish="tool_calls",
            tool_calls=[{"id": "call_1", "type": "function", "function": {"name": "codebase_overview", "arguments": "{\"limit\": 3}"}}],
        ),
    )
    provider = make_provider(stub)
    tools = [ToolSpec(name="codebase_overview", description="overview", input_schema={"type": "object", "properties": {}})]
    response = provider.complete([LLMMessage(role="user", content="look")], tools=tools)
    assert response.tool_calls == [ToolCall(id="call_1", name="codebase_overview", arguments={"limit": 3}, arguments_raw='{"limit": 3}')]
    sent = stub["state"].requests[-1]["body"]
    assert sent["tools"][0]["function"]["name"] == "codebase_overview" and sent["tools"][0]["type"] == "function"

    stub["state"].queue("POST", "/chat/completions", _openai_completion('{"summary": "done"}'))
    structured = provider.complete_json([LLMMessage(role="user", content="json")], schema={"type": "object", "properties": {"summary": {"type": "string"}}})
    assert structured.parsed == {"summary": "done"}  # type: ignore[attr-defined]
    rf = stub["state"].requests[-1]["body"]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True and rf["json_schema"]["name"] == "response"

    stub["state"].queue(
        "POST",
        "/chat/completions",
        {
            "status": 200,
            "sse": [
                'data: {"id":"s1","model":"mock-1","choices":[{"delta":{"content":"Hel"}}]}',
                "",
                'data: {"id":"s1","model":"mock-1","choices":[{"delta":{"content":"lo"}}]}',
                "",
                'data: {"id":"s1","model":"mock-1","choices":[],"usage":{"prompt_tokens":5,"completion_tokens":2}}',
                "",
                "data: [DONE]",
                "",
            ],
            "headers": {"Content-Type": "text/event-stream"},
        },
    )
    events = list(provider.stream([LLMMessage(role="user", content="stream")]))
    assert [e["text"] for e in events if e["type"] == "delta"] == ["Hel", "lo"]
    done = events[-1]["response"]
    assert done.text == "Hello" and done.usage.input_tokens == 5 and done.usage.output_tokens == 2
    assert stub["state"].requests[-1]["body"]["stream"] is True


# --------------------------------------------------------------------------- Anthropic
def test_anthropic_complete_tool_mapping_usage_and_streaming(stub: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NF_TEST_KEY", SECRET)
    provider = AnthropicProvider(base_url=stub["url"], model="claude-mock", api_key_env="NF_TEST_KEY", pricing=PRICING)
    stub["state"].queue(
        "POST",
        "/v1/messages",
        _json_response(
            200,
            {
                "id": "msg_1",
                "model": "claude-mock",
                "stop_reason": "tool_use",
                "content": [
                    {"type": "text", "text": "Checking."},
                    {"type": "tool_use", "id": "toolu_1", "name": "codebase_overview", "input": {"x": 1}},
                ],
                "usage": {"input_tokens": 120, "output_tokens": 30, "cache_read_input_tokens": 40},
            },
        ),
    )
    messages = [
        LLMMessage(role="system", content="system rules"),
        LLMMessage(role="user", content="first"),
        LLMMessage(role="assistant", content="calling", tool_calls=[ToolCall(id="toolu_0", name="x", arguments={"a": 1})]),
        LLMMessage(role="tool", content='{"ok": true}', tool_call_id="toolu_0", name="x"),
    ]
    tools = [ToolSpec(name="x", description="X tool", input_schema={"type": "object", "properties": {"a": {"type": "integer"}}})]
    response = provider.complete(messages, tools=tools)
    assert response.text == "Checking." and response.tool_calls[0].id == "toolu_1" and response.tool_calls[0].arguments == {"x": 1}
    assert response.usage.input_tokens == 120 and response.usage.output_tokens == 30 and response.usage.cached_input_tokens == 40
    assert response.finish_reason == "tool_use"
    sent = stub["state"].requests[-1]
    assert sent["headers"]["x-api-key"] == SECRET and sent["headers"]["anthropic-version"] == "2023-06-01"
    assert sent["body"]["system"] == "system rules"
    assert sent["body"]["tools"] == [{"name": "x", "description": "X tool", "input_schema": {"type": "object", "properties": {"a": {"type": "integer"}}}}]
    wire = sent["body"]["messages"]
    assert wire[1]["role"] == "assistant" and wire[1]["content"][1]["type"] == "tool_use"
    assert wire[2] == {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_0", "content": '{"ok": true}'}]}

    stub["state"].queue(
        "POST",
        "/v1/messages",
        {
            "status": 200,
            "sse": [
                'event: message_start\ndata: {"type":"message_start","message":{"id":"msg_s","model":"claude-mock","usage":{"input_tokens":11,"cache_read_input_tokens":2}}}',
                "",
                'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}',
                "",
                'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Hi"}}',
                "",
                'event: content_block_start\ndata: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"toolu_s","name":"x","input":{}}}',
                "",
                'event: content_block_delta\ndata: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\\"a\\": 2}"}}',
                "",
                'event: content_block_stop\ndata: {"type":"content_block_stop","index":1}',
                "",
                'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":7}}',
                "",
                "event: message_stop\ndata: {\"type\":\"message_stop\"}",
                "",
            ],
            "headers": {"Content-Type": "text/event-stream"},
        },
    )
    events = list(provider.stream([LLMMessage(role="user", content="hi")], tools=tools))
    assert [e["text"] for e in events if e["type"] == "delta"] == ["Hi"]
    done = events[-1]["response"]
    assert done.text == "Hi" and done.tool_calls[0].arguments == {"a": 2} and done.usage.output_tokens == 7 and done.usage.input_tokens == 11
    assert stub["state"].requests[-1]["body"]["stream"] is True


# --------------------------------------------------------------------------- Gemini
def test_gemini_generate_tool_mapping_schema_cleanup_and_streaming(stub: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NF_TEST_KEY", SECRET)
    provider = GeminiProvider(base_url=stub["url"], model="gemini-mock", api_key_env="NF_TEST_KEY", pricing=PRICING)
    stub["state"].queue(
        "POST",
        "/models/gemini-mock:generateContent",
        _json_response(
            200,
            {
                "responseId": "resp_1",
                "modelVersion": "gemini-mock",
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {"text": "Checking."},
                                {"functionCall": {"name": "x", "args": {"a": 3}}},
                            ]
                        },
                    }
                ],
                "usageMetadata": {"promptTokenCount": 70, "candidatesTokenCount": 12, "cachedContentTokenCount": 10},
            },
        ),
    )
    messages = [
        LLMMessage(role="system", content="rules"),
        LLMMessage(role="user", content="first"),
        LLMMessage(role="assistant", content="calling", tool_calls=[ToolCall(id="c1", name="x", arguments={"a": 1})]),
        LLMMessage(role="tool", content='{"ok": true}', tool_call_id="c1", name="x"),
    ]
    tools = [
        ToolSpec(
            name="x",
            description="X tool",
            input_schema={"type": "object", "$schema": "x", "additionalProperties": False, "properties": {"a": {"type": "integer", "default": 1}}},
        )
    ]
    response = provider.complete(
        messages,
        tools=tools,
        response_format={"type": "json_schema", "schema": {"type": "object", "additionalProperties": False, "properties": {"summary": {"type": "string"}}}},
    )
    assert response.text == "Checking." and response.tool_calls[0].arguments == {"a": 3}
    assert response.usage.input_tokens == 70 and response.usage.output_tokens == 12 and response.usage.cached_input_tokens == 10
    sent = stub["state"].requests[-1]
    assert SECRET not in sent["path"] and sent["headers"]["x-goog-api-key"] == SECRET
    assert sent["body"]["systemInstruction"] == {"parts": [{"text": "rules"}]}
    params = sent["body"]["tools"][0]["functionDeclarations"][0]["parameters"]
    assert "$schema" not in params and "additionalProperties" not in params
    assert sent["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert "additionalProperties" not in sent["body"]["generationConfig"]["responseSchema"]
    assert sent["body"]["contents"][1]["role"] == "model" and sent["body"]["contents"][1]["parts"][1]["functionCall"]["args"] == {"a": 1}
    assert sent["body"]["contents"][2]["parts"][0]["functionResponse"]["response"] == {"content": '{"ok": true}'}

    stub["state"].queue(
        "POST",
        "/models/gemini-mock:streamGenerateContent",
        {
            "status": 200,
            "sse": [
                'data: {"modelVersion":"gemini-mock","candidates":[{"content":{"parts":[{"text":"A"}]}}]}',
                "",
                'data: {"modelVersion":"gemini-mock","candidates":[{"content":{"parts":[{"text":"B"}]},"finishReason":"STOP"}],"usageMetadata":{"promptTokenCount":3,"candidatesTokenCount":2}}',
                "",
            ],
            "headers": {"Content-Type": "text/event-stream"},
        },
    )
    events = list(provider.stream([LLMMessage(role="user", content="hi")]))
    assert [e["text"] for e in events if e["type"] == "delta"] == ["A", "B"]
    done = events[-1]["response"]
    assert done.text == "AB" and done.usage.input_tokens == 3 and done.usage.output_tokens == 2


# --------------------------------------------------------------------------- tools & schema
def test_schema_validation_and_redaction() -> None:
    schema = {
        "type": "object",
        "properties": {"path": {"type": "string", "minLength": 1}, "limit": {"type": "integer", "minimum": 1, "maximum": 3}},
        "required": ["path"],
        "additionalProperties": False,
    }
    validate_json({"path": "a.py", "limit": 2}, schema)
    for bad in ({}, {"path": ""}, {"path": "a", "limit": True}, {"path": "a", "limit": 9}, {"path": "a", "extra": 1}, {"path": 5}):
        with pytest.raises(SchemaValidationError):
            validate_json(bad, schema)
    assert redact_mapping({"api_key": "x", "nested": {"password": "y", "ok": 1}, "list": [{"token": "z"}]}) == {
        "api_key": "[redacted]",
        "nested": {"password": "[redacted]", "ok": 1},
        "list": [{"token": "[redacted]"}],
    }


def test_tool_registry_enforces_schema_permission_and_read_only() -> None:
    calls: list[dict[str, Any]] = []
    registry = ToolRegistry()

    def handler(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
        calls.append(args)
        return {"echo": args["path"]}

    schema = {"type": "object", "properties": {"path": {"type": "string", "minLength": 1}}, "required": ["path"], "additionalProperties": False}
    registry.register("write_thing", "write", schema, handler, permission_action="write.source")
    registry.register("danger", "delete", {"type": "object", "properties": {}}, handler, permission_action="delete.files")
    reporting = PermissionManager(read_only=True)
    result = registry.invoke("write_thing", {"path": "a.py"}, reporting, context={"mode": "report"})
    assert result.status == "denied" and not result.ok and not calls
    assert registry.invoke("write_thing", {}, reporting).error.startswith("invalid arguments")
    assert registry.invoke("write_thing", {"path": "a.py", "x": 1}, PermissionManager()).error.startswith("invalid arguments")
    assert registry.invoke("missing_tool", {}, PermissionManager()).status == "error"
    assert registry.invoke("write_thing", {"path": "a.py"}, PermissionManager()).content == {"echo": "a.py"}
    high = registry.invoke("danger", {}, PermissionManager())
    assert high.status == "approval_required" and high.permission and high.permission["requires_approval"] is True
    custom = ToolRegistry()
    custom.register("oops", "fails", {"type": "object", "properties": {}}, lambda a, c: (_ for _ in ()).throw(RuntimeError("boom secret-value-123456")), permission_action="read.project")
    failed = custom.invoke("oops", {}, PermissionManager())
    assert failed.status == "error" and "boom" in failed.error


def test_default_tools_block_escape_protected_paths_and_report_mutations(tmp_path: Path, copy_sample_django: Path) -> None:
    project = tmp_path / "p"
    shutil.copytree(copy_sample_django, project)
    (project / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (project / ".neuroforge").mkdir(exist_ok=True)
    (project / ".neuroforge" / "config.json").write_text('{"test_command": []}', encoding="utf-8")
    nf = NeuroForge(project)
    registry = build_default_tools(nf, mode="report")
    assert "run_project_tests" not in registry.names() and "record_decision" not in registry.names()
    base = PermissionManager(read_only=True)
    for bad_path in ("../outside.py", ".env", ".neuroforge/config.json", "C:/Windows/win.ini"):
        result = registry.invoke("read_file", {"path": bad_path}, base, context={"mode": "report"})
        assert not result.ok and result.status in {"denied", "error"}, (bad_path, result.to_dict())
    ok = registry.invoke("read_file", {"path": "orders/services.py", "max_chars": 500}, base, context={"mode": "report"})
    assert ok.ok and ok.content["path"] == "orders/services.py" and ok.content["truncated"] is True
    overview = registry.invoke("codebase_overview", {}, base, context={"mode": "report"})
    assert overview.ok and overview.content["architecture"]["stack"]
    impact = registry.invoke("impact_analysis", {"files": ["payments/services.py"], "depth": 3}, base, context={"mode": "report"})
    assert impact.ok and "report" in impact.content
    debug_registry = build_default_tools(nf, mode="debug")
    assert "run_project_tests" in debug_registry.names() and "record_decision" in debug_registry.names()
    tests = debug_registry.invoke("run_project_tests", {}, PermissionManager(), context={"mode": "debug"})
    assert not tests.ok and "no test_command configured" in tests.error
    assert debug_registry.invoke("run_project_tests", {}, PermissionManager(read_only=True), context={"mode": "debug"}).status == "denied"


def test_json_extraction_and_summary_normalization() -> None:
    assert parse_json_text('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json_object('prefix {"summary": "ok"} suffix') == {"summary": "ok"}
    assert extract_json_object("not json") is None
    normalized = normalize_summary({"summary": "s", "confidence": 5, "risks": "single", "needs_human_approval": True}, "")
    assert normalized["confidence"] == 1.0 and normalized["risks"] == ["single"] and normalized["needs_human_approval"] is True
    assert normalized["structured"] is True
    fallback = normalize_summary(None, "plain text answer")
    assert fallback["structured"] is False and fallback["summary"] == "plain text answer"


# --------------------------------------------------------------------------- orchestrator
def test_orchestrator_runs_report_mode_tool_loop_with_real_fixture_and_safe_trace(tmp_path: Path, sample_django: Path, stub: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NF_TEST_KEY", SECRET)
    provider_cfg = {
        "kind": "openai_compatible",
        "enabled": True,
        "base_url": stub["url"],
        "model": "mock-1",
        "api_key_env": "NF_TEST_KEY",
        "pricing": PRICING,
        "max_retries": 1,
        "backoff_base_seconds": 0.001,
    }
    nf = make_nf(tmp_path, sample_django, provider_cfg, allow_network=True)
    before = {p.relative_to(nf.root).as_posix(): p.read_bytes() for p in nf.root.rglob("*") if p.is_file() and ".neuroforge" not in p.parts}

    def handler(method: str, path: str, body: dict[str, Any]) -> dict[str, Any] | None:
        messages = body.get("messages", []) if isinstance(body, dict) else []
        tool_messages = [m for m in messages if m.get("role") == "tool"]
        if not tool_messages:
            return _openai_completion(
                "",
                finish="tool_calls",
                tool_calls=[
                    {"id": "call_overview", "type": "function", "function": {"name": "codebase_overview", "arguments": "{}"}},
                    {"id": "call_read", "type": "function", "function": {"name": "read_file", "arguments": '{"path": ".env"}'}},
                ],
            )
        overview_payload = json.loads(tool_messages[0]["content"])
        assert overview_payload["status"] == "ok" and overview_payload["result"]["architecture"]["stack"]
        assert json.loads(tool_messages[1]["content"])["status"] == "denied"
        final = {
            "summary": "The project is a Django/DRF/PostgreSQL orders API; no files changed.",
            "reasoning_summary": ["Indexed architecture reports Django, DRF and PostgreSQL."],
            "requirements_covered": ["architecture inspection"],
            "assumptions": [],
            "risks": ["Report only; runtime behaviour was not executed."],
            "recommended_actions": ["Run pytest before any future change."],
            "next_steps": [],
            "evidence_refs": ["dex:overview"],
            "confidence": 0.8,
            "needs_human_approval": False,
        }
        return _openai_completion(json.dumps(final))

    stub["state"].handler = handler
    provider = make_provider(stub)
    result = LLMOrchestrator(nf, provider).run("Only analyze the architecture and report; do not modify files.", max_steps=4)
    assert result.status == "completed" and result.mode == ExecutionMode.REPORT.value
    assert result.steps == 2 and result.usage.requests == 2 and result.usage.input_tokens == 200 and result.usage.output_tokens == 100
    assert result.cost is not None and result.cost.amount == pytest.approx(0.00074)
    assert result.summary["summary"].startswith("The project is a Django/DRF/PostgreSQL")
    assert [c["name"] for c in result.tool_calls] == ["codebase_overview", "read_file"]
    assert result.tool_calls[1]["status"] == "denied" and result.tool_calls[1]["ok"] is False
    assert result.evidence_refs and result.plan_file
    assert Path(result.plan_file).exists() and Path(result.trace_file).exists()
    trace_text = Path(result.trace_file).read_text(encoding="utf-8")
    assert SECRET not in trace_text and "Authorization" not in trace_text
    assert "llm.tool_result" in trace_text and "llm_run.finished" in trace_text
    assert '"tool_calls": 2' in trace_text
    after = {p.relative_to(nf.root).as_posix(): p.read_bytes() for p in nf.root.rglob("*") if p.is_file() and ".neuroforge" not in p.parts}
    assert before == after, "Report Mode LLM run must not modify project files"
    saved = json.loads((nf.config.llm_runs_dir / f"{result.run_id}.json").read_text(encoding="utf-8"))
    assert saved["status"] == "completed" and SECRET not in json.dumps(saved)
    assert nf.memory.search("Django/DRF/PostgreSQL")
    # Only two provider requests were made even though the second tool was denied.
    assert len([r for r in stub["state"].requests if r["path"] == "/chat/completions"]) == 2


def test_orchestrator_blocks_when_network_or_provider_unavailable(tmp_path: Path, sample_django: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NF_TEST_KEY", raising=False)
    provider_cfg = {"kind": "openai_compatible", "enabled": True, "base_url": "http://127.0.0.1:9", "model": "mock-1", "api_key_env": "NF_TEST_KEY"}
    nf = make_nf(tmp_path, sample_django, provider_cfg, allow_network=False)
    result = LLMOrchestrator(nf).run("Report the architecture only.")
    assert result.status == "blocked" and result.error and result.error["category"] == "permission"
    assert result.steps == 0 and result.usage.requests == 0

    nf2 = make_nf(tmp_path / "two", sample_django, provider_cfg, allow_network=True)
    result2 = LLMOrchestrator(nf2).run("Report the architecture only.")
    assert result2.status == "blocked" and result2.error and result2.error["category"] == "provider_unavailable"


def test_orchestrator_max_steps_and_provider_error_are_reported(tmp_path: Path, sample_django: Path, stub: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NF_TEST_KEY", SECRET)
    provider_cfg = {"kind": "openai_compatible", "enabled": True, "base_url": stub["url"], "model": "mock-1", "api_key_env": "NF_TEST_KEY", "pricing": PRICING}
    nf = make_nf(tmp_path / "a", sample_django, provider_cfg, allow_network=True)
    stub["state"].handler = lambda method, path, body: _openai_completion(
        "", finish="tool_calls", tool_calls=[{"id": "c", "type": "function", "function": {"name": "codebase_overview", "arguments": "{}"}}]
    )
    result = LLMOrchestrator(nf, make_provider(stub)).run("Report architecture only.", mode="report", max_steps=2)
    assert result.status == "max_steps" and result.steps == 2 and result.error and result.error["category"] == "max_steps"

    stub["state"].handler = lambda method, path, body: _json_response(429, {"error": {"message": "slow down"}}, {"Retry-After": "0"})
    provider = make_provider(stub, client=HttpClient(max_retries=0, sleep=lambda _d: None))
    nf2 = make_nf(tmp_path / "b", sample_django, provider_cfg, allow_network=True)
    result2 = LLMOrchestrator(nf2, provider).run("Report architecture only.", mode="report", max_steps=2)
    assert result2.status == "provider_error" and result2.error and result2.error["category"] == "rate_limit"
    assert SECRET not in json.dumps(result2.to_dict())


def test_anthropic_and_gemini_work_through_orchestrator(tmp_path: Path, sample_django: Path, stub: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NF_TEST_KEY", SECRET)
    final_json = json.dumps({"summary": "Plan ready.", "recommended_actions": ["Add health check"], "confidence": 0.7})
    # Anthropic
    stub["state"].queue(
        "POST",
        "/v1/messages",
        _json_response(
            200,
            {"id": "m1", "model": "claude-mock", "stop_reason": "end_turn", "content": [{"type": "text", "text": final_json}], "usage": {"input_tokens": 10, "output_tokens": 5}},
        ),
    )
    nf = make_nf(tmp_path / "a", sample_django, None, allow_network=True)
    anth = AnthropicProvider(base_url=stub["url"], model="claude-mock", api_key_env="NF_TEST_KEY")
    res = LLMOrchestrator(nf, anth).run("Only report the architecture.", max_steps=2)
    assert res.status == "completed" and res.summary["summary"] == "Plan ready." and res.provider == "anthropic"
    assert res.cost is None and "unknown" in res.cost_note

    # Gemini
    stub["state"].queue(
        "POST",
        "/models/gemini-mock:generateContent",
        _json_response(
            200,
            {
                "modelVersion": "gemini-mock",
                "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": final_json}]}}],
                "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 8},
            },
        ),
    )
    nf2 = make_nf(tmp_path / "b", sample_django, None, allow_network=True)
    gem = GeminiProvider(base_url=stub["url"], model="gemini-mock", api_key_env="NF_TEST_KEY")
    res2 = LLMOrchestrator(nf2, gem).run("Only report the architecture.", max_steps=2)
    assert res2.status == "completed" and res2.provider == "gemini" and res2.usage.input_tokens == 20
    assert res2.summary["structured"] is True and res2.summary["recommended_actions"] == ["Add health check"]
