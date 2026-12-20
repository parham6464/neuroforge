"""Project memory: architecture facts, decisions (ADRs), failures, sessions, state.

Everything is plain JSON/Markdown under ``.neuroforge/memory`` so a human can
read, diff and review it. Memory is treated as fallible: records carry source
and date, can be superseded, and are checked for staleness/contradictions.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..workspace import safe_slug


def _now_compact() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class ProjectMemory:
    def __init__(self, memory_dir: str | Path, project_root: str | Path | None = None) -> None:
        self.base = Path(memory_dir)
        self.project_root = Path(project_root) if project_root else self.base.parent.parent
        for sub in ("architecture", "decisions", "failures", "sessions", "benchmarks", "state", "business_rules", "constraints"):
            (self.base / sub).mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ low level
    def _next_number(self, directory: str, prefix: str) -> int:
        numbers = []
        for file in (self.base / directory).glob(f"{prefix}-*.json"):
            match = re.match(rf"{re.escape(prefix)}-(\d+)", file.name)
            if match:
                numbers.append(int(match.group(1)))
        return max(numbers, default=0) + 1

    def _write_json(self, path: Path, data: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # ------------------------------------------------------------------ decisions
    def record_decision(
        self,
        title: str,
        context: str,
        decision: str,
        *,
        alternatives: list[str] | None = None,
        consequences: list[str] | None = None,
        affected_files: list[str] | None = None,
        sources: list[str] | None = None,
        supersedes: str | None = None,
        topic: str | None = None,
        status: str = "active",
    ) -> dict[str, Any]:
        if not title.strip() or not decision.strip():
            raise ValueError("a decision needs a title and a decision statement")
        number = self._next_number("decisions", "adr")
        decision_id = f"adr-{number:04d}"
        record = {
            "id": decision_id,
            "title": title.strip(),
            "topic": (topic or safe_slug(title, 50)),
            "status": status,
            "context": context.strip(),
            "decision": decision.strip(),
            "alternatives": list(alternatives or []),
            "consequences": list(consequences or []),
            "affected_files": list(affected_files or []),
            "sources": list(sources or []),
            "created_at": _now_iso(),
            "supersedes": supersedes,
            "superseded_by": None,
        }
        self._write_json(self.base / "decisions" / f"{decision_id}.json", record)
        markdown = [
            f"# {decision_id}: {record['title']}",
            "",
            f"- **Status:** {status}",
            f"- **Date:** {record['created_at']}",
            f"- **Topic:** `{record['topic']}`",
            "",
            "## Context",
            record["context"] or "_Not recorded._",
            "",
            "## Decision",
            record["decision"],
        ]
        if record["alternatives"]:
            markdown += ["", "## Alternatives considered", *[f"- {a}" for a in record["alternatives"]]]
        if record["consequences"]:
            markdown += ["", "## Consequences", *[f"- {c}" for c in record["consequences"]]]
        if record["affected_files"]:
            markdown += ["", "## Affected files", *[f"- `{f}`" for f in record["affected_files"]]]
        if record["sources"]:
            markdown += ["", "## Sources / evidence", *[f"- {s}" for s in record["sources"]]]
        (self.base / "decisions" / f"{decision_id}.md").write_text("\n".join(markdown) + "\n", encoding="utf-8")
        if supersedes:
            old_path = self.base / "decisions" / f"{supersedes}.json"
            if old_path.exists():
                old = json.loads(old_path.read_text(encoding="utf-8"))
                old["status"] = "superseded"
                old["superseded_by"] = decision_id
                self._write_json(old_path, old)
        return record

    def record_architecture(self, facts: dict[str, Any], *, source: str = "analyze") -> dict[str, Any]:
        record = {"captured_at": _now_iso(), "source": source, "facts": facts}
        self._write_json(self.base / "architecture" / "latest.json", record)
        return record

    def record_business_rules(self, rules: list[str], *, source: str = "product-intelligence") -> None:
        if not rules:
            return
        self._write_json(self.base / "business_rules" / "latest.json", {"captured_at": _now_iso(), "source": source, "rules": rules})

    def decisions(self, status: str | None = None) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for file in sorted((self.base / "decisions").glob("adr-*.json")):
            try:
                record = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if status and record.get("status") != status:
                continue
            records.append(record)
        return records

    # ------------------------------------------------------------------ failures
    def record_failure(
        self,
        *,
        task: str,
        category: str,
        hypothesis: str,
        attempt: str,
        outcome: str,
        lesson: str,
        strategy_reassessed: bool = False,
    ) -> dict[str, Any]:
        number = self._next_number("failures", "fail")
        record = {
            "id": f"fail-{number:04d}",
            "task": task,
            "category": category,
            "hypothesis": hypothesis,
            "attempt": attempt,
            "outcome": outcome,
            "lesson": lesson,
            "strategy_reassessed": strategy_reassessed,
            "created_at": _now_iso(),
        }
        self._write_json(self.base / "failures" / f"{record['id']}.json", record)
        return record

    def failures(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for file in sorted((self.base / "failures").glob("fail-*.json")):
            try:
                records.append(json.loads(file.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        return records

    # ------------------------------------------------------------------ sessions & state
    def save_session(self, run: dict[str, Any], handover_markdown: str) -> dict[str, str]:
        run_id = run.get("run_id") or "run"
        stamp = _now_compact()
        session_path = self.base / "sessions" / f"{stamp}-{run_id}.json"
        self._write_json(session_path, {"saved_at": _now_iso(), "run": run})
        handover_path = self.base / "sessions" / "latest-handover.md"
        handover_path.write_text(handover_markdown, encoding="utf-8")
        state = self.load_state()
        state.update(
            {
                "last_run_id": run_id,
                "last_mode": (run.get("mode") or {}).get("value") if isinstance(run.get("mode"), dict) else run.get("mode"),
                "last_request": run.get("request", ""),
                "last_finished_at": _now_iso(),
                "last_session_file": session_path.name,
            }
        )
        self._write_json(self.base / "state" / "current.json", state)
        return {"session_file": str(session_path), "handover_file": str(handover_path)}

    def load_state(self) -> dict[str, Any]:
        path = self.base / "state" / "current.json"
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def set_state(self, key: str, value: Any) -> None:
        state = self.load_state()
        state[key] = value
        self._write_json(self.base / "state" / "current.json", state)

    def save_benchmark(self, name: str, payload: dict[str, Any]) -> Path:
        path = self.base / "benchmarks" / f"{_now_compact()}-{safe_slug(name)}.json"
        self._write_json(path, payload)
        return path

    # ------------------------------------------------------------------ retrieval & health
    def search(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        terms = [t for t in re.split(r"[^a-z0-9\u0600-\u06FF]+", query.lower()) if len(t) >= 3]
        if not terms:
            return []
        hits: list[tuple[int, dict[str, Any]]] = []
        for file in self.base.rglob("*.json"):
            try:
                data = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            hay = json.dumps(data, ensure_ascii=False).lower()
            score = sum(hay.count(term) for term in terms)
            if score <= 0:
                continue
            title = data.get("title") or data.get("task") or data.get("last_request") or data.get("facts") and "architecture map" or file.stem
            excerpt_source = data.get("decision") or data.get("outcome") or data.get("lesson") or data.get("context") or hay[:200]
            hits.append(
                (
                    score,
                    {
                        "category": str(file.parent.relative_to(self.base).as_posix()),
                        "id": data.get("id", file.stem),
                        "title": str(title)[:140],
                        "excerpt": str(excerpt_source)[:220],
                        "score": score,
                        "file": str(file.relative_to(self.base).as_posix()),
                    },
                )
            )
        hits.sort(key=lambda pair: (-pair[0], pair[1]["file"]))
        return [item for _, item in hits[:limit]]

    def stale_decisions(self, known_files: set[str]) -> list[dict[str, Any]]:
        """Decisions that mention affected files which no longer exist in the index."""
        if not known_files:
            return []
        stale: list[dict[str, Any]] = []
        for record in self.decisions(status="active"):
            affected = [f for f in record.get("affected_files", []) if f]
            if affected and not any(f in known_files for f in affected):
                stale.append(record)
        return stale

    def contradictions(self) -> list[dict[str, Any]]:
        """Active decisions on the same topic that assert different decisions."""
        by_topic: dict[str, list[dict[str, Any]]] = {}
        for record in self.decisions(status="active"):
            by_topic.setdefault(record.get("topic", ""), []).append(record)
        conflicts: list[dict[str, Any]] = []
        for topic, records in by_topic.items():
            if len(records) < 2:
                continue
            for i, left in enumerate(records):
                for right in records[i + 1 :]:
                    if left.get("decision", "").strip() != right.get("decision", "").strip():
                        conflicts.append(
                            {
                                "topic": topic,
                                "first": left["id"],
                                "second": right["id"],
                                "message": f"active decisions {left['id']} and {right['id']} disagree on '{topic}'; supersede one explicitly",
                            }
                        )
        return conflicts

    def stats(self) -> dict[str, Any]:
        sessions = list((self.base / "sessions").glob("*.json"))
        return {
            "decisions": len(list((self.base / "decisions").glob("adr-*.json"))),
            "failures": len(list((self.base / "failures").glob("fail-*.json"))),
            "sessions": len(sessions),
            "benchmarks": len(list((self.base / "benchmarks").glob("*.json"))),
            "has_architecture": (self.base / "architecture" / "latest.json").exists(),
            "state": self.load_state(),
        }
