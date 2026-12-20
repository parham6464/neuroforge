"""Structured execution tracing (JSONL, one file per run)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import new_id, utc_now


class TraceLogger:
    """Collects and persists events for observability without storing secrets."""

    def __init__(self, path: Path | None = None, run_id: str | None = None) -> None:
        self.run_id = run_id or new_id("run")
        self.path = path
        self.events: list[dict[str, Any]] = []
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, kind: str, **data: Any) -> dict[str, Any]:
        event = {"time": utc_now(), "run_id": self.run_id, "kind": kind, **data}
        self.events.append(event)
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
        return event
