"""Shared, provider-independent language-model value objects."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    arguments_raw: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LLMMessage:
    role: str  # system | user | assistant | tool
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    requests: int = 0
    retries: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def add(self, other: TokenUsage) -> TokenUsage:
        self.input_tokens += max(int(other.input_tokens), 0)
        self.output_tokens += max(int(other.output_tokens), 0)
        self.cached_input_tokens += max(int(other.cached_input_tokens), 0)
        self.requests += max(int(other.requests), 0)
        self.retries += max(int(other.retries), 0)
        return self

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "total_tokens": self.total_tokens,
            "requests": self.requests,
            "retries": self.retries,
        }


@dataclass
class CostEstimate:
    amount: float
    currency: str
    per_request: float = 0.0
    source: str = ""
    retrieved_at: str = ""
    note: str = "estimate from user-configured pricing; not a live provider invoice"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LLMResponse:
    text: str = ""
    model: str = ""
    provider: str = ""
    usage: TokenUsage = field(default_factory=TokenUsage)
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str = "stop"
    request_id: str = ""
    cost: CostEstimate | None = None
    cost_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "model": self.model,
            "provider": self.provider,
            "usage": self.usage.to_dict(),
            "tool_calls": [call.to_dict() for call in self.tool_calls],
            "finish_reason": self.finish_reason,
            "request_id": self.request_id,
            "cost": self.cost.to_dict() if self.cost else None,
            "cost_note": self.cost_note,
        }


@dataclass
class ToolResult:
    name: str
    status: str  # ok | error | denied | approval_required
    ok: bool
    content: Any = None
    error: str = ""
    duration_ms: int = 0
    permission: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def for_model(self, limit: int = 8000) -> str:
        payload = {"tool": self.name, "status": self.status}
        if self.ok:
            payload["result"] = self.content
        else:
            payload["error"] = self.error or "tool failed"
            if self.permission:
                payload["permission"] = self.permission
        import json

        text = json.dumps(payload, ensure_ascii=False, default=str)
        if len(text) > limit:
            return text[: limit - 30] + "…[truncated]"
        return text


@dataclass
class LLMWorkflowResult:
    status: str  # completed | max_steps | provider_error | blocked | incomplete
    request: str
    mode: str
    provider: str = ""
    model: str = ""
    summary: dict[str, Any] = field(default_factory=dict)
    raw_text: str = ""
    steps: int = 0
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: TokenUsage = field(default_factory=TokenUsage)
    cost: CostEstimate | None = None
    cost_note: str = ""
    evidence_refs: list[str] = field(default_factory=list)
    human_approval_required: bool = False
    error: dict[str, Any] | None = None
    trace_file: str = ""
    plan_file: str = ""
    run_id: str = ""
    created_at: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "request": self.request,
            "mode": self.mode,
            "provider": self.provider,
            "model": self.model,
            "summary": self.summary,
            "raw_text": self.raw_text if self.status == "completed" else self.raw_text[:4000],
            "steps": self.steps,
            "tool_calls": self.tool_calls,
            "usage": self.usage.to_dict(),
            "cost": self.cost.to_dict() if self.cost else None,
            "cost_note": self.cost_note,
            "evidence_refs": self.evidence_refs,
            "human_approval_required": self.human_approval_required,
            "error": self.error,
            "trace_file": self.trace_file,
            "plan_file": self.plan_file,
            "run_id": self.run_id,
            "created_at": self.created_at,
            "events": self.events,
        }

    def to_markdown(self) -> str:
        lines = [
            f"# LLM Engineering Run — {self.status}",
            "",
            f"- **Mode:** `{self.mode}`  •  **Provider:** `{self.provider}`  •  **Model:** `{self.model or 'n/a'}`",
            f"- **Steps:** {self.steps}  •  **Tokens:** in {self.usage.input_tokens}, out {self.usage.output_tokens}  •  **Requests:** {self.usage.requests} (retries {self.usage.retries})",
        ]
        if self.cost:
            lines.append(f"- **Estimated cost:** {self.cost.amount:.6f} {self.cost.currency} — {self.cost.note}")
        elif self.cost_note:
            lines.append(f"- **Estimated cost:** unknown — {self.cost_note}")
        if self.human_approval_required:
            lines.append("- **Human approval required before acting on this output.**")
        if self.error:
            lines.append(f"- **Error:** `{self.error.get('category', 'error')}` — {self.error.get('message', '')}")
        summary = self.summary
        if summary.get("summary"):
            lines += ["", "## Summary", str(summary["summary"])]
        if summary.get("reasoning_summary"):
            lines += ["", "## Reasoning summary (model-provided; not verified chain-of-thought)"]
            points = summary["reasoning_summary"] if isinstance(summary["reasoning_summary"], list) else [summary["reasoning_summary"]]
            lines += [f"- {point}" for point in points]
        for key, title in (
            ("requirements_covered", "Requirements covered"),
            ("risks", "Risks"),
            ("recommended_actions", "Recommended actions"),
            ("assumptions", "Assumptions"),
            ("next_steps", "Next steps"),
        ):
            value = summary.get(key)
            if value:
                items = value if isinstance(value, list) else [value]
                lines += ["", f"## {title}", *[f"- {item}" for item in items]]
        if self.tool_calls:
            lines += ["", "## Tool calls", "| Tool | Status | Duration (ms) |", "|---|---|---|"]
            for call in self.tool_calls:
                lines.append(f"| {call.get('name')} | {call.get('status')} | {call.get('duration_ms', 0)} |")
        if self.evidence_refs:
            lines += ["", "## Evidence references", *[f"- {ref}" for ref in self.evidence_refs]]
        if not summary and self.raw_text and self.status != "completed":
            lines += ["", "## Raw response excerpt", self.raw_text[:2000]]
        lines += ["", f"_Deterministic analysis, tool permissions and verification remain authoritative. Trace: `{self.trace_file}`_"]
        return "\n".join(lines) + "\n"
