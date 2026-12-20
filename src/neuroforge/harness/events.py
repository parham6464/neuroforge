"""Persistent event bus and deterministic pre/post-tool hooks."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..core.models import new_id, utc_now

EVENT_TYPES = (
    "SESSION_STARTED", "USER_REQUEST_RECEIVED", "INTENT_CLASSIFIED", "PLAN_CREATED", "TASK_STARTED", "TASK_COMPLETED",
    "TOOL_CALL_REQUESTED", "TOOL_CALL_STARTED", "TOOL_CALL_COMPLETED", "TOOL_CALL_FAILED", "PERMISSION_REQUIRED",
    "QUESTION_CREATED", "QUESTION_PRESENTED", "ANSWER_RECEIVED", "DECISION_RECORDED", "ASSUMPTION_CREATED",
    "ASSUMPTION_INVALIDATED", "CAPABILITY_GAP_DETECTED", "CAPABILITY_ACQUIRED", "CONTEXT_COMPACTION_REQUIRED",
    "CONTEXT_RESTORED", "VERIFICATION_STARTED", "VERIFICATION_FAILED", "VERIFICATION_COMPLETED", "MISSION_SUSPENDED",
    "MISSION_RESUMED", "MISSION_COMPLETED",
)


class HarnessEventBus:
    def __init__(self, state_dir: str | Path, mission_id: str) -> None:
        self.state_dir = Path(state_dir).expanduser().resolve()
        self.mission_id = mission_id
        self.directory = self.state_dir / mission_id
        self.path = self.directory / "events.jsonl"
        self._hooks: dict[str, list[Callable[[dict[str, Any]], Any]]] = {"pre_tool": [], "post_tool": [], "event": []}
        self._events: list[dict[str, Any]] = []
        if self.path.is_file():
            for line in self.path.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.strip():
                    try:
                        self._events.append(json.loads(line))
                    except ValueError:
                        continue

    def subscribe(self, hook_type: str, hook: Callable[[dict[str, Any]], Any]) -> None:
        if hook_type not in self._hooks:
            raise ValueError(f"unknown hook type: {hook_type}")
        self._hooks[hook_type].append(hook)

    def _append(self, event: dict[str, Any]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self._events.append(event)

    def emit(self, event_type: str, payload: dict[str, Any] | None = None, *, mission_id: str | None = None, correlation_id: str | None = None) -> dict[str, Any]:
        event = {
            "id": new_id("evt"),
            "at": utc_now(),
            "event": event_type,
            "mission_id": mission_id or self.mission_id,
            "correlation_id": correlation_id or new_id("corr"),
            "payload": dict(payload or {}),
        }
        self._append(event)
        for hook in self._hooks["event"]:
            try:
                hook(event)
            except Exception as exc:
                self._append({"id": new_id("evt"), "at": utc_now(), "event": "HOOK_ERROR", "mission_id": event["mission_id"], "correlation_id": event["correlation_id"], "payload": {"hook": "event", "error": f"{type(exc).__name__}: {exc}"}})
        return event

    def events(self) -> list[dict[str, Any]]:
        return list(self._events)

    def run_tool(self, tool: str, args: dict[str, Any] | None = None, *, mission_id: str | None = None, correlation_id: str | None = None, executor: Callable[[], Any] | None = None) -> dict[str, Any]:
        corr = correlation_id or new_id("corr")
        payload = {"tool": tool, "args": dict(args or {})}
        self.emit("TOOL_CALL_REQUESTED", payload, mission_id=mission_id, correlation_id=corr)
        hook_event = {"event": "pre_tool", "tool": tool, "payload": payload, "mission_id": mission_id or self.mission_id, "correlation_id": corr}
        allowed = True
        block_reason = ""
        for hook in self._hooks["pre_tool"]:
            try:
                decision = hook(hook_event)
                if decision is False:
                    allowed = False
                    block_reason = "blocked by pre_tool hook"
                    break
            except Exception as exc:
                allowed = False
                block_reason = f"pre_tool hook failed closed: {type(exc).__name__}: {exc}"
                break
        if not allowed:
            self.emit("TOOL_CALL_FAILED", {**payload, "reason": block_reason}, mission_id=mission_id, correlation_id=corr)
            return {"status": "blocked", "allowed": False, "tool": tool, "reason": block_reason, "correlation_id": corr}
        self.emit("TOOL_CALL_STARTED", payload, mission_id=mission_id, correlation_id=corr)
        try:
            result = executor() if executor is not None else {"ok": True, "note": "no executor supplied; tool request recorded as a controlled placeholder"}
        except Exception as exc:
            self.emit("TOOL_CALL_FAILED", {**payload, "reason": f"{type(exc).__name__}: {exc}"}, mission_id=mission_id, correlation_id=corr)
            return {"status": "failed", "allowed": True, "tool": tool, "reason": f"{type(exc).__name__}: {exc}", "correlation_id": corr}
        self.emit("TOOL_CALL_COMPLETED", {**payload, "result": result}, mission_id=mission_id, correlation_id=corr)
        post_event = {"event": "post_tool", "payload": {"tool": tool, "args": dict(args or {}), "result": result}, "mission_id": mission_id or self.mission_id, "correlation_id": corr}
        for hook in self._hooks["post_tool"]:
            try:
                hook(post_event)
            except Exception as exc:
                self._append({"id": new_id("evt"), "at": utc_now(), "event": "HOOK_ERROR", "mission_id": post_event["mission_id"], "correlation_id": corr, "payload": {"hook": "post_tool", "error": f"{type(exc).__name__}: {exc}"}})
        return {"status": "completed", "allowed": True, "tool": tool, "result": result, "correlation_id": corr}


__all__ = ["EVENT_TYPES", "HarnessEventBus"]
