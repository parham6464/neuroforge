"""Atomic, inspectable mission persistence under ``.neuroforge/missions``."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from ..core.models import utc_now
from .models import Mission


class MissionStore:
    def __init__(self, state_dir: str | Path) -> None:
        self.state_dir = Path(state_dir).expanduser().resolve()
        self.missions_dir = self.state_dir / "missions"
        self.missions_dir.mkdir(parents=True, exist_ok=True)

    def _dir(self, mission_id: str) -> Path:
        if not mission_id or any(ch in mission_id for ch in "\\/:*?\"<>|.."):
            raise ValueError(f"invalid mission id: {mission_id}")
        return self.missions_dir / mission_id

    def mission_path(self, mission_id: str) -> Path:
        return self._dir(mission_id) / "mission.json"

    def events_path(self, mission_id: str) -> Path:
        return self._dir(mission_id) / "events.jsonl"

    def save(self, mission: Mission) -> Path:
        folder = self._dir(mission.id)
        folder.mkdir(parents=True, exist_ok=True)
        mission.updated_at = utc_now()
        path = folder / "mission.json"
        payload = json.dumps(mission.to_dict(), ensure_ascii=False, indent=2, default=str) + "\n"
        fd, temp_name = tempfile.mkstemp(prefix=".mission-", suffix=".tmp", dir=str(folder))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        return path

    def append_event(self, mission_id: str, event: dict[str, Any]) -> None:
        folder = self._dir(mission_id)
        folder.mkdir(parents=True, exist_ok=True)
        record = {"at": utc_now(), **event}
        with (folder / "events.jsonl").open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    def load(self, mission_id: str) -> Mission:
        path = self.mission_path(mission_id)
        if not path.is_file():
            raise FileNotFoundError(f"mission not found: {mission_id}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("mission state must be a JSON object")
        return Mission.from_dict(data)

    def exists(self, mission_id: str) -> bool:
        return self.mission_path(mission_id).is_file()

    def list(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        if not self.missions_dir.is_dir():
            return rows
        for folder in sorted(self.missions_dir.iterdir()):
            path = folder / "mission.json"
            if not folder.is_dir() or not path.is_file():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                graph = data.get("task_graph", {})
                rows.append(
                    {
                        "id": data.get("id", folder.name),
                        "state": data.get("state"),
                        "mode": data.get("mode"),
                        "workflow": (data.get("workflow") or {}).get("id"),
                        "request": str(data.get("request", ""))[:160],
                        "updated_at": data.get("updated_at"),
                        "outcome": data.get("outcome", ""),
                        "task_counts": graph.get("counts", {}) if isinstance(graph, dict) else {},
                        "gate_verdict": (data.get("gate_report") or {}).get("verdict") if isinstance(data.get("gate_report"), dict) else None,
                    }
                )
            except (OSError, ValueError, AttributeError):
                continue
        return sorted(rows, key=lambda row: str(row.get("updated_at") or ""), reverse=True)

    def latest(self, *, resumable_only: bool = False) -> Mission:
        for row in self.list():
            if resumable_only and row.get("state") in {"COMPLETED", "FAILED"}:
                continue
            try:
                return self.load(str(row["id"]))
            except (OSError, ValueError, FileNotFoundError):
                continue
        raise FileNotFoundError("no resumable mission found" if resumable_only else "no missions found")

    def events(self, mission_id: str) -> list[dict[str, Any]]:
        path = self.events_path(mission_id)
        if not path.is_file():
            return []
        rows = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        return rows


__all__ = ["MissionStore"]
