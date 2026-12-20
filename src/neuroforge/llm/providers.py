"""Provider adapters behind one small interface.

Supported: OpenAI-compatible chat-completions servers (OpenAI, DeepSeek,
OpenRouter, vLLM, local servers), Anthropic Messages and Google Gemini.
Keys are read only from named environment variables and never persisted or
included in errors, traces or results.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from typing import Any, Protocol

from ..errors import ConfigError, ProviderRequestError, ProviderResponseError, ProviderUnavailable
from .http import HttpClient
from .pricing import PriceBook
from .types import LLMMessage, LLMResponse, TokenUsage, ToolCall, ToolSpec


def _retries_delta(client: HttpClient, before: int) -> int:
    return max(0, client.retries_used - before)


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def parse_json_text(text: str) -> Any:
    """Parse a JSON value, tolerating a single markdown fence around it."""
    stripped = (text or "").strip()
    fenced = re.match(r"^```(?:json)?\s*\n?(.*?)\n?```\s*$", stripped, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        stripped = fenced.group(1).strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        start, end = stripped.find("{"), stripped.rfind("}")
        if start != -1 and end > start:
            return json.loads(stripped[start : end + 1])
        raise


class LLMProvider(Protocol):
    name: str

    @property
    def available(self) -> bool: ...

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 1200,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        tool_choice: str | None = None,
    ) -> LLMResponse: ...


class NullProvider:
    """Used when no provider is configured; features needing an LLM stay explicit."""

    name = "none"
    kind = "none"
    model = ""

    @property
    def available(self) -> bool:
        return False

    def complete(self, messages: list[LLMMessage], **_: Any) -> LLMResponse:
        raise ProviderUnavailable("no LLM provider configured; deterministic engines remain available")

    def list_models(self) -> list[str]:
        return []


class BaseProvider:
    kind = "base"
    require_key = True
    default_base_url = ""

    def __init__(
        self,
        *,
        base_url: str = "",
        model: str = "",
        api_key_env: str = "NEUROFORGE_LLM_API_KEY",
        timeout_seconds: float = 60.0,
        max_retries: int = 3,
        backoff_base_seconds: float = 0.5,
        max_tokens: int = 1200,
        temperature: float = 0.2,
        api_version: str = "",
        pricing: Any = None,
        client: HttpClient | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.base_url = (base_url or self.default_base_url).rstrip("/")
        self.model = model
        self.api_key_env = api_key_env
        self.timeout_seconds = float(timeout_seconds)
        self.max_retries = max(0, int(max_retries))
        self.backoff_base_seconds = float(backoff_base_seconds)
        self.max_tokens = int(max_tokens)
        self.temperature = float(temperature)
        self.api_version = api_version
        self.pricing = PriceBook.from_config(pricing) if isinstance(pricing, (list, dict)) else (pricing or PriceBook())
        self.client = client or HttpClient(max_retries=self.max_retries, backoff_base=self.backoff_base_seconds)
        self.extra_headers = dict(extra_headers or {})

    @property
    def api_key(self) -> str:
        return os.environ.get(self.api_key_env, "").strip() if self.api_key_env else ""

    @property
    def available(self) -> bool:
        return bool(self.base_url and self.model and (self.api_key or not self.require_key))

    @property
    def name(self) -> str:
        return f"{self.kind}:{self.model}"

    def _secrets(self) -> tuple[str, ...]:
        key = self.api_key
        return (key,) if key else ()

    def _require_ready(self) -> None:
        if not self.available:
            missing = []
            if not self.base_url:
                missing.append("base_url")
            if not self.model:
                missing.append("model")
            if self.require_key and not self.api_key:
                missing.append(f"environment variable {self.api_key_env}")
            raise ProviderUnavailable(f"{self.kind} provider not ready; set {', '.join(missing)}")

    def _finalize(self, response: LLMResponse, usage: TokenUsage, retries: int) -> LLMResponse:
        usage.retries = retries
        usage.requests = usage.requests or 1
        response.usage = usage
        response.provider = self.kind
        response.model = response.model or self.model
        cost, note = self.pricing.estimate(self.kind, response.model, usage)
        if response.cost is None:
            response.cost = cost
        response.cost_note = note if cost is None else ""
        return response

    def estimate_cost(self, usage: TokenUsage, model: str | None = None) -> tuple[Any, str]:
        return self.pricing.estimate(self.kind, model or self.model, usage)

    def list_models(self) -> list[str]:
        raise ProviderUnavailable(f"{self.kind} provider does not implement model discovery")

    def complete_json(
        self,
        messages: list[LLMMessage],
        *,
        schema: dict[str, Any],
        name: str = "response",
        **kwargs: Any,
    ) -> LLMResponse:
        response = self.complete(messages, response_format={"type": "json_schema", "name": name, "schema": schema}, **kwargs)
        try:
            parsed = parse_json_text(response.text)
        except (json.JSONDecodeError, ValueError) as exc:
            raise ProviderResponseError(f"{self.kind}: model did not return valid JSON ({type(exc).__name__})", provider=self.kind) from exc
        if not isinstance(parsed, dict):
            raise ProviderResponseError(f"{self.kind}: structured response must be a JSON object", provider=self.kind)
        response.parsed = parsed  # type: ignore[attr-defined]
        return response


# --------------------------------------------------------------------------- OpenAI-compatible
class OpenAICompatibleProvider(BaseProvider):
    kind = "openai_compatible"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", **self.extra_headers}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _to_wire_messages(self, messages: list[LLMMessage]) -> list[dict[str, Any]]:
        wire: list[dict[str, Any]] = []
        for message in messages:
            if message.role == "tool":
                wire.append({"role": "tool", "tool_call_id": message.tool_call_id or "", "content": message.content})
            elif message.tool_calls:
                wire.append(
                    {
                        "role": "assistant",
                        "content": message.content or None,
                        "tool_calls": [
                            {
                                "id": call.id,
                                "type": "function",
                                "function": {"name": call.name, "arguments": call.arguments_raw or _json_text(call.arguments)},
                            }
                            for call in message.tool_calls
                        ],
                    }
                )
            else:
                wire.append({"role": message.role, "content": message.content})
        return wire

    def _payload(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float,
        max_tokens: int,
        tools: list[ToolSpec] | None,
        response_format: dict[str, Any] | None,
        tool_choice: str | None,
        stream: bool = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self._to_wire_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = [
                {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
                for t in tools
            ]
            if tool_choice:
                payload["tool_choice"] = tool_choice
        if response_format:
            if "json_schema" in response_format:
                payload["response_format"] = response_format
            elif response_format.get("type") == "json_schema":
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": response_format.get("name", "response"),
                        "schema": response_format.get("schema", {"type": "object"}),
                        "strict": True,
                    },
                }
            else:
                payload["response_format"] = response_format
        if stream:
            payload["stream"] = True
            payload["stream_options"] = {"include_usage": True}
        return payload

    @staticmethod
    def _parse_content(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(str(part.get("text", "")) for part in content if isinstance(part, dict) and part.get("type") in {"text", "output_text"})
        return ""

    def _parse_response(self, data: dict[str, Any], usage: TokenUsage) -> LLMResponse:
        try:
            choice = data["choices"][0]
            message = choice.get("message") or {}
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderResponseError(f"{self.kind}: unexpected response shape", provider=self.kind) from exc
        raw_usage = data.get("usage") or {}
        usage.input_tokens = int(raw_usage.get("prompt_tokens") or raw_usage.get("input_tokens") or 0)
        usage.output_tokens = int(raw_usage.get("completion_tokens") or raw_usage.get("output_tokens") or 0)
        details = raw_usage.get("prompt_tokens_details") or raw_usage.get("input_tokens_details") or {}
        usage.cached_input_tokens = int(details.get("cached_tokens") or 0) if isinstance(details, dict) else 0
        calls: list[ToolCall] = []
        for index, item in enumerate(message.get("tool_calls") or []):
            function = item.get("function") or {}
            raw_args = function.get("arguments") or ""
            arguments: dict[str, Any] = {}
            if isinstance(raw_args, dict):
                arguments = raw_args
                raw_args = _json_text(raw_args)
            else:
                try:
                    decoded = json.loads(raw_args) if raw_args.strip() else {}
                    arguments = decoded if isinstance(decoded, dict) else {}
                except json.JSONDecodeError:
                    arguments = {}
            calls.append(
                ToolCall(
                    id=str(item.get("id") or f"call_{index}"),
                    name=str(function.get("name") or ""),
                    arguments=arguments,
                    arguments_raw=str(raw_args),
                )
            )
        return LLMResponse(
            text=self._parse_content(message.get("content")),
            model=str(data.get("model") or self.model),
            tool_calls=calls,
            finish_reason=str(choice.get("finish_reason") or "stop"),
            request_id=str(data.get("id") or ""),
        )

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        tool_choice: str | None = None,
    ) -> LLMResponse:
        self._require_ready()
        before = self.client.retries_used
        payload = self._payload(
            messages,
            temperature=self.temperature if temperature is None else temperature,
            max_tokens=max_tokens or self.max_tokens,
            tools=tools,
            response_format=response_format,
            tool_choice=tool_choice,
        )
        response = self.client.request(
            "POST",
            f"{self.base_url}/chat/completions",
            headers=self._headers(),
            json_body=payload,
            timeout=self.timeout_seconds,
            provider=self.kind,
            secrets=self._secrets(),
        )
        try:
            data = response.json()
        except ProviderResponseError as exc:
            raise ProviderResponseError(f"{self.kind}: provider returned invalid JSON", provider=self.kind) from exc
        usage = TokenUsage()
        result = self._parse_response(data, usage)
        return self._finalize(result, usage, _retries_delta(self.client, before))

    def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        tool_choice: str | None = None,
    ) -> Iterator[dict[str, Any]]:
        self._require_ready()
        before = self.client.retries_used
        payload = self._payload(
            messages,
            temperature=self.temperature if temperature is None else temperature,
            max_tokens=max_tokens or self.max_tokens,
            tools=tools,
            response_format=response_format,
            tool_choice=tool_choice,
            stream=True,
        )
        usage = TokenUsage()
        text_parts: list[str] = []
        calls_by_index: dict[int, dict[str, Any]] = {}
        finish = "stop"
        model = self.model
        request_id = ""
        for _event, data in self.client.stream(
            "POST",
            f"{self.base_url}/chat/completions",
            headers=self._headers(),
            json_body=payload,
            timeout=self.timeout_seconds,
            provider=self.kind,
            secrets=self._secrets(),
        ):
            if not data or data == "[DONE]":
                continue
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            model = str(chunk.get("model") or model)
            request_id = str(chunk.get("id") or request_id)
            raw_usage = chunk.get("usage") or {}
            if raw_usage:
                usage.input_tokens = int(raw_usage.get("prompt_tokens") or 0)
                usage.output_tokens = int(raw_usage.get("completion_tokens") or 0)
                details = raw_usage.get("prompt_tokens_details") or {}
                usage.cached_input_tokens = int(details.get("cached_tokens") or 0) if isinstance(details, dict) else 0
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                piece = self._parse_content(delta.get("content"))
                if piece:
                    text_parts.append(piece)
                    yield {"type": "delta", "text": piece}
                for item in delta.get("tool_calls") or []:
                    index = int(item.get("index") or 0)
                    slot = calls_by_index.setdefault(index, {"id": "", "name": "", "arguments": ""})
                    slot["id"] = item.get("id") or slot["id"]
                    function = item.get("function") or {}
                    slot["name"] += str(function.get("name") or "")
                    slot["arguments"] += str(function.get("arguments") or "")
                if choice.get("finish_reason"):
                    finish = str(choice["finish_reason"])
        calls: list[ToolCall] = []
        for index in sorted(calls_by_index):
            slot = calls_by_index[index]
            try:
                arguments = json.loads(slot["arguments"]) if slot["arguments"].strip() else {}
            except json.JSONDecodeError:
                arguments = {}
            calls.append(ToolCall(id=slot["id"] or f"call_{index}", name=slot["name"], arguments=arguments if isinstance(arguments, dict) else {}, arguments_raw=slot["arguments"]))
        result = LLMResponse(text="".join(text_parts), model=model, tool_calls=calls, finish_reason=finish, request_id=request_id)
        yield {"type": "done", "response": self._finalize(result, usage, _retries_delta(self.client, before)), "text": result.text}

    def list_models(self) -> list[str]:
        self._require_ready()
        response = self.client.request(
            "GET", f"{self.base_url}/models", headers=self._headers(), timeout=self.timeout_seconds, provider=self.kind, secrets=self._secrets()
        )
        data = response.json()
        items = data.get("data", data.get("models", [])) if isinstance(data, dict) else data
        names: list[str] = []
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict) and item.get("id"):
                names.append(str(item["id"]))
            elif isinstance(item, str):
                names.append(item)
        return sorted(dict.fromkeys(names))


class LocalOpenAIProvider(OpenAICompatibleProvider):
    """Local OpenAI-compatible servers (Ollama, LM Studio, vLLM) need no API key."""

    kind = "local"
    require_key = False
    default_base_url = "http://127.0.0.1:11434/v1"


# --------------------------------------------------------------------------- Anthropic
class AnthropicProvider(BaseProvider):
    kind = "anthropic"
    default_base_url = "https://api.anthropic.com"
    ANTHROPIC_VERSION = "2023-06-01"

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": self.api_version or self.ANTHROPIC_VERSION,
            **self.extra_headers,
        }

    def _to_wire(self, messages: list[LLMMessage]) -> tuple[str, list[dict[str, Any]]]:
        system_parts: list[str] = []
        wire: list[dict[str, Any]] = []
        for message in messages:
            if message.role == "system":
                system_parts.append(message.content)
                continue
            if message.role == "tool":
                block = {"type": "tool_result", "tool_use_id": message.tool_call_id or "", "content": message.content}
                if wire and wire[-1]["role"] == "user" and isinstance(wire[-1]["content"], list):
                    wire[-1]["content"].append(block)
                else:
                    wire.append({"role": "user", "content": [block]})
                continue
            if message.role == "assistant" and message.tool_calls:
                blocks: list[dict[str, Any]] = []
                if message.content:
                    blocks.append({"type": "text", "text": message.content})
                for call in message.tool_calls:
                    blocks.append({"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments})
                wire.append({"role": "assistant", "content": blocks})
                continue
            if wire and wire[-1]["role"] == message.role and isinstance(wire[-1]["content"], str):
                wire[-1]["content"] += "\n\n" + message.content
            else:
                wire.append({"role": message.role, "content": message.content})
        return "\n\n".join(system_parts), wire

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        tool_choice: str | None = None,
    ) -> LLMResponse:
        self._require_ready()
        before = self.client.retries_used
        system, wire = self._to_wire(messages)
        if response_format and response_format.get("type") == "json_schema":
            schema = response_format.get("schema", {"type": "object"})
            instruction = "Respond with ONLY one valid JSON object matching this JSON Schema. No markdown fence or prose:\n" + _json_text(schema)
            system = (system + "\n\n" + instruction).strip()
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens or self.max_tokens,
            "temperature": self.temperature if temperature is None else temperature,
            "messages": wire,
        }
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
            if tool_choice == "required":
                payload["tool_choice"] = {"type": "any"}
            elif tool_choice == "none":
                payload["tool_choice"] = {"type": "none"}
            elif tool_choice:
                payload["tool_choice"] = {"type": "auto"}
        response = self.client.request(
            "POST",
            f"{self.base_url}/v1/messages",
            headers=self._headers(),
            json_body=payload,
            timeout=self.timeout_seconds,
            provider=self.kind,
            secrets=self._secrets(),
        )
        data = response.json()
        if not isinstance(data, dict):
            raise ProviderResponseError(f"{self.kind}: unexpected response shape", provider=self.kind)
        usage = TokenUsage()
        raw_usage = data.get("usage") or {}
        usage.input_tokens = int(raw_usage.get("input_tokens") or 0)
        usage.output_tokens = int(raw_usage.get("output_tokens") or 0)
        usage.cached_input_tokens = int(raw_usage.get("cache_read_input_tokens") or 0)
        texts: list[str] = []
        calls: list[ToolCall] = []
        for block in data.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                texts.append(str(block.get("text") or ""))
            elif block.get("type") == "tool_use":
                arguments = block.get("input") if isinstance(block.get("input"), dict) else {}
                calls.append(
                    ToolCall(
                        id=str(block.get("id") or f"toolu_{len(calls)}"),
                        name=str(block.get("name") or ""),
                        arguments=arguments,
                        arguments_raw=_json_text(arguments),
                    )
                )
        result = LLMResponse(
            text="".join(texts),
            model=str(data.get("model") or self.model),
            tool_calls=calls,
            finish_reason=str(data.get("stop_reason") or "end_turn"),
            request_id=str(data.get("id") or ""),
        )
        return self._finalize(result, usage, _retries_delta(self.client, before))

    def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        tool_choice: str | None = None,
    ) -> Iterator[dict[str, Any]]:
        self._require_ready()
        before = self.client.retries_used
        system, wire = self._to_wire(messages)
        if response_format and response_format.get("type") == "json_schema":
            system = (system + "\n\nRespond with ONLY one valid JSON object matching this schema:\n" + _json_text(response_format.get("schema", {}))).strip()
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens or self.max_tokens,
            "temperature": self.temperature if temperature is None else temperature,
            "messages": wire,
            "stream": True,
        }
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
        usage = TokenUsage()
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        current_call: dict[str, Any] | None = None
        finish = "end_turn"
        model = self.model
        request_id = ""
        for event, data in self.client.stream(
            "POST",
            f"{self.base_url}/v1/messages",
            headers={**self._headers(), "Accept": "text/event-stream"},
            json_body=payload,
            timeout=self.timeout_seconds,
            provider=self.kind,
            secrets=self._secrets(),
        ):
            if not data:
                continue
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            kind = chunk.get("type") or event
            if kind == "message_start":
                message = chunk.get("message") or {}
                model = str(message.get("model") or model)
                request_id = str(message.get("id") or request_id)
                raw = message.get("usage") or {}
                usage.input_tokens = int(raw.get("input_tokens") or 0)
                usage.cached_input_tokens = int(raw.get("cache_read_input_tokens") or 0)
            elif kind == "content_block_start":
                block = chunk.get("content_block") or {}
                if block.get("type") == "tool_use":
                    current_call = {"id": str(block.get("id") or ""), "name": str(block.get("name") or ""), "json": ""}
            elif kind == "content_block_delta":
                delta = chunk.get("delta") or {}
                if delta.get("type") == "text_delta" and delta.get("text"):
                    text_parts.append(str(delta["text"]))
                    yield {"type": "delta", "text": str(delta["text"])}
                elif delta.get("type") == "input_json_delta" and current_call is not None:
                    current_call["json"] += str(delta.get("partial_json") or "")
            elif kind == "content_block_stop" and current_call is not None:
                raw_args = current_call["json"]
                try:
                    arguments = json.loads(raw_args) if raw_args.strip() else {}
                except json.JSONDecodeError:
                    arguments = {}
                calls.append(
                    ToolCall(id=current_call["id"] or f"toolu_{len(calls)}", name=current_call["name"], arguments=arguments if isinstance(arguments, dict) else {}, arguments_raw=raw_args)
                )
                current_call = None
            elif kind == "message_delta":
                delta = chunk.get("delta") or {}
                if delta.get("stop_reason"):
                    finish = str(delta["stop_reason"])
                raw = chunk.get("usage") or {}
                if raw.get("output_tokens") is not None:
                    usage.output_tokens = int(raw.get("output_tokens") or 0)
        result = LLMResponse(text="".join(text_parts), model=model, tool_calls=calls, finish_reason=finish, request_id=request_id)
        yield {"type": "done", "response": self._finalize(result, usage, _retries_delta(self.client, before)), "text": result.text}

    def list_models(self) -> list[str]:
        self._require_ready()
        response = self.client.request(
            "GET", f"{self.base_url}/v1/models", headers=self._headers(), timeout=self.timeout_seconds, provider=self.kind, secrets=self._secrets()
        )
        data = response.json()
        items = data.get("data", []) if isinstance(data, dict) else []
        return sorted(str(item["id"]) for item in items if isinstance(item, dict) and item.get("id"))


# --------------------------------------------------------------------------- Gemini
def _gemini_schema(schema: Any) -> Any:
    """Gemini accepts an OpenAPI subset; strip unsupported JSON Schema keywords."""
    if isinstance(schema, dict):
        cleaned: dict[str, Any] = {}
        for key, value in schema.items():
            if key in {"$schema", "$id", "additionalProperties", "default"}:
                continue
            if key in {"properties"} and isinstance(value, dict):
                cleaned[key] = {name: _gemini_schema(sub) for name, sub in value.items()}
            elif key == "items":
                cleaned[key] = _gemini_schema(value)
            elif key in {"anyOf", "oneOf", "allOf"} and isinstance(value, list):
                cleaned[key] = [_gemini_schema(sub) for sub in value]
            else:
                cleaned[key] = value
        return cleaned
    if isinstance(schema, list):
        return [_gemini_schema(item) for item in schema]
    return schema


class GeminiProvider(BaseProvider):
    kind = "gemini"
    default_base_url = "https://generativelanguage.googleapis.com/v1beta"

    def _headers(self) -> dict[str, str]:
        return {"Content-Type": "application/json", "x-goog-api-key": self.api_key, **self.extra_headers}

    def _to_wire(self, messages: list[LLMMessage]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        system_parts: list[str] = []
        contents: list[dict[str, Any]] = []
        for message in messages:
            if message.role == "system":
                system_parts.append(message.content)
                continue
            if message.role == "tool":
                part = {"functionResponse": {"name": message.name or "tool", "response": {"content": message.content}}}
                if contents and contents[-1]["role"] == "user" and "parts" in contents[-1]:
                    contents[-1]["parts"].append(part)
                else:
                    contents.append({"role": "user", "parts": [part]})
                continue
            if message.role == "assistant" and message.tool_calls:
                parts: list[dict[str, Any]] = []
                if message.content:
                    parts.append({"text": message.content})
                for call in message.tool_calls:
                    parts.append({"functionCall": {"name": call.name, "args": call.arguments}})
                contents.append({"role": "model", "parts": parts})
                continue
            role = "model" if message.role == "assistant" else "user"
            if contents and contents[-1]["role"] == role:
                contents[-1]["parts"].append({"text": message.content})
            else:
                contents.append({"role": role, "parts": [{"text": message.content}]})
        system = {"parts": [{"text": "\n\n".join(system_parts)}]} if system_parts else None
        return system, contents

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        tool_choice: str | None = None,
    ) -> LLMResponse:
        self._require_ready()
        before = self.client.retries_used
        system, contents = self._to_wire(messages)
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": self.temperature if temperature is None else temperature,
                "maxOutputTokens": max_tokens or self.max_tokens,
            },
        }
        if system:
            payload["systemInstruction"] = system
        if response_format and response_format.get("type") == "json_schema":
            payload["generationConfig"]["responseMimeType"] = "application/json"
            payload["generationConfig"]["responseSchema"] = _gemini_schema(response_format.get("schema", {"type": "object"}))
        if tools:
            payload["tools"] = [{"functionDeclarations": [{"name": t.name, "description": t.description, "parameters": _gemini_schema(t.input_schema)} for t in tools]}]
            if tool_choice == "none":
                payload["toolConfig"] = {"functionCallingConfig": {"mode": "NONE"}}
            elif tool_choice == "required":
                payload["toolConfig"] = {"functionCallingConfig": {"mode": "ANY"}}
            else:
                payload["toolConfig"] = {"functionCallingConfig": {"mode": "AUTO"}}
        response = self.client.request(
            "POST",
            f"{self.base_url}/models/{self.model}:generateContent",
            headers=self._headers(),
            json_body=payload,
            timeout=self.timeout_seconds,
            provider=self.kind,
            secrets=self._secrets(),
        )
        data = response.json()
        if not isinstance(data, dict):
            raise ProviderResponseError(f"{self.kind}: unexpected response shape", provider=self.kind)
        candidates = data.get("candidates") or []
        if not candidates:
            feedback = data.get("promptFeedback") or {}
            if feedback.get("blockReason"):
                raise ProviderRequestError(f"{self.kind}: prompt blocked ({feedback.get('blockReason')})", provider=self.kind)
            raise ProviderResponseError(f"{self.kind}: response contained no candidates", provider=self.kind)
        candidate = candidates[0] or {}
        parts = (candidate.get("content") or {}).get("parts") or []
        texts: list[str] = []
        calls: list[ToolCall] = []
        for part in parts:
            if not isinstance(part, dict):
                continue
            if part.get("text") is not None and not part.get("thought"):
                texts.append(str(part["text"]))
            if isinstance(part.get("functionCall"), dict):
                call = part["functionCall"]
                arguments = call.get("args") if isinstance(call.get("args"), dict) else {}
                calls.append(ToolCall(id=f"call_{len(calls)}_{call.get('name', '')}", name=str(call.get("name") or ""), arguments=arguments, arguments_raw=_json_text(arguments)))
        usage = TokenUsage()
        raw_usage = data.get("usageMetadata") or {}
        usage.input_tokens = int(raw_usage.get("promptTokenCount") or 0)
        usage.output_tokens = int(raw_usage.get("candidatesTokenCount") or 0)
        usage.cached_input_tokens = int(raw_usage.get("cachedContentTokenCount") or 0)
        finish_map = {"STOP": "stop", "MAX_TOKENS": "length", "SAFETY": "content_filter"}
        result = LLMResponse(
            text="".join(texts),
            model=str(data.get("modelVersion") or self.model),
            tool_calls=calls,
            finish_reason=finish_map.get(str(candidate.get("finishReason") or "STOP"), str(candidate.get("finishReason") or "stop").lower()),
            request_id=str(data.get("responseId") or ""),
        )
        return self._finalize(result, usage, _retries_delta(self.client, before))

    def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        tool_choice: str | None = None,
    ) -> Iterator[dict[str, Any]]:
        self._require_ready()
        before = self.client.retries_used
        system, contents = self._to_wire(messages)
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": self.temperature if temperature is None else temperature,
                "maxOutputTokens": max_tokens or self.max_tokens,
            },
        }
        if system:
            payload["systemInstruction"] = system
        if response_format and response_format.get("type") == "json_schema":
            payload["generationConfig"]["responseMimeType"] = "application/json"
            payload["generationConfig"]["responseSchema"] = _gemini_schema(response_format.get("schema", {"type": "object"}))
        if tools:
            payload["tools"] = [{"functionDeclarations": [{"name": t.name, "description": t.description, "parameters": _gemini_schema(t.input_schema)} for t in tools]}]
        usage = TokenUsage()
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        finish = "stop"
        model = self.model
        request_id = ""
        for _event, data in self.client.stream(
            "POST",
            f"{self.base_url}/models/{self.model}:streamGenerateContent?alt=sse",
            headers=self._headers(),
            json_body=payload,
            timeout=self.timeout_seconds,
            provider=self.kind,
            secrets=self._secrets(),
        ):
            if not data:
                continue
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            raw_usage = chunk.get("usageMetadata") or {}
            if raw_usage:
                usage.input_tokens = int(raw_usage.get("promptTokenCount") or usage.input_tokens)
                usage.output_tokens = int(raw_usage.get("candidatesTokenCount") or usage.output_tokens)
                usage.cached_input_tokens = int(raw_usage.get("cachedContentTokenCount") or usage.cached_input_tokens)
            model = str(chunk.get("modelVersion") or model)
            request_id = str(chunk.get("responseId") or request_id)
            for candidate in chunk.get("candidates") or []:
                for part in (candidate.get("content") or {}).get("parts") or []:
                    if part.get("text") is not None and not part.get("thought"):
                        text_parts.append(str(part["text"]))
                        yield {"type": "delta", "text": str(part["text"])}
                    if isinstance(part.get("functionCall"), dict):
                        call = part["functionCall"]
                        arguments = call.get("args") if isinstance(call.get("args"), dict) else {}
                        calls.append(ToolCall(id=f"call_{len(calls)}_{call.get('name', '')}", name=str(call.get("name") or ""), arguments=arguments, arguments_raw=_json_text(arguments)))
                if candidate.get("finishReason"):
                    finish = str(candidate["finishReason"]).lower()
        result = LLMResponse(text="".join(text_parts), model=model, tool_calls=calls, finish_reason=finish, request_id=request_id)
        yield {"type": "done", "response": self._finalize(result, usage, _retries_delta(self.client, before)), "text": result.text}

    def list_models(self) -> list[str]:
        self._require_ready()
        response = self.client.request(
            "GET", f"{self.base_url}/models", headers=self._headers(), timeout=self.timeout_seconds, provider=self.kind, secrets=self._secrets()
        )
        data = response.json()
        items = data.get("models", []) if isinstance(data, dict) else []
        names: list[str] = []
        for item in items:
            if isinstance(item, dict) and item.get("name"):
                names.append(str(item["name"]).rsplit("/", 1)[-1])
        return sorted(dict.fromkeys(names))


# --------------------------------------------------------------------------- factory
_OPENAI_KINDS = {"openai_compatible", "openai", "openai-compatible", "deepseek", "openrouter", "vllm", "litellm"}
_LOCAL_KINDS = {"local", "ollama", "lmstudio", "lm-studio", "local_openai"}
_ANTHROPIC_KINDS = {"anthropic", "claude"}
_GEMINI_KINDS = {"gemini", "google", "google_gemini"}


def build_provider(provider_config: Any, *, client: HttpClient | None = None) -> LLMProvider:
    """Build a provider from ``ProviderConfig`` or a dict. Missing keys never raise."""
    if isinstance(provider_config, dict):
        data = dict(provider_config)
    else:
        data = {name: getattr(provider_config, name, None) for name in getattr(provider_config, "__dataclass_fields__", {})}
        if not data:
            try:
                data = dict(vars(provider_config))
            except TypeError:
                data = {}
    if not data.get("enabled", False):
        return NullProvider()
    kind = str(data.get("kind") or "openai_compatible").strip().lower()
    common: dict[str, Any] = {
        "base_url": str(data.get("base_url") or ""),
        "model": str(data.get("model") or ""),
        "api_key_env": str(data.get("api_key_env") or "NEUROFORGE_LLM_API_KEY"),
        "timeout_seconds": float(data.get("timeout_seconds") or 60),
        "max_retries": int(data.get("max_retries") if data.get("max_retries") is not None else 3),
        "backoff_base_seconds": float(data.get("backoff_base_seconds") if data.get("backoff_base_seconds") is not None else 0.5),
        "max_tokens": int(data.get("max_tokens") or 1200),
        "temperature": float(data.get("temperature") if data.get("temperature") is not None else 0.2),
        "api_version": str(data.get("api_version") or ""),
        "pricing": data.get("pricing") or [],
        "client": client,
    }
    extra_headers = data.get("extra_headers")
    if isinstance(extra_headers, dict):
        common["extra_headers"] = {str(k): str(v) for k, v in extra_headers.items() if isinstance(v, (str, int, float))}
    if kind in _OPENAI_KINDS:
        return OpenAICompatibleProvider(**common)
    if kind in _LOCAL_KINDS:
        if not common["base_url"]:
            common["base_url"] = LocalOpenAIProvider.default_base_url
        return LocalOpenAIProvider(**common)
    if kind in _ANTHROPIC_KINDS:
        return AnthropicProvider(**common)
    if kind in _GEMINI_KINDS:
        return GeminiProvider(**common)
    raise ConfigError(f"unsupported LLM provider kind: {kind}")


__all__ = [
    "AnthropicProvider",
    "BaseProvider",
    "GeminiProvider",
    "LLMProvider",
    "LocalOpenAIProvider",
    "NullProvider",
    "OpenAICompatibleProvider",
    "build_provider",
    "parse_json_text",
]
