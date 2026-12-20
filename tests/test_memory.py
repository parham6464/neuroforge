"""Project memory tests: ADRs, supersession, staleness, contradictions, failures, sessions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from neuroforge.memory.store import ProjectMemory


@pytest.fixture()
def memory(tmp_path: Path) -> ProjectMemory:
    return ProjectMemory(tmp_path / ".neuroforge" / "memory", tmp_path)


def test_record_decision_writes_json_and_markdown(memory: ProjectMemory) -> None:
    record = memory.record_decision(
        "Use PostgreSQL for orders",
        context="Orders need transactions and constraints.",
        decision="Use PostgreSQL 16 with row locks for stock.",
        alternatives=["SQLite", "MongoDB"],
        consequences=["Requires a managed database on the server"],
        affected_files=["orders/models.py"],
        sources=["architecture analysis 2026-12-20"],
    )
    assert record["id"] == "adr-0001" and record["status"] == "active"
    md = (memory.base / "decisions" / "adr-0001.md").read_text(encoding="utf-8")
    assert "# adr-0001: Use PostgreSQL for orders" in md
    assert "## Alternatives considered" in md and "MongoDB" in md
    assert "orders/models.py" in md
    assert json.loads((memory.base / "decisions" / "adr-0001.json").read_text(encoding="utf-8"))["decision"].startswith("Use PostgreSQL")
    hits = memory.search("PostgreSQL stock")
    assert hits and hits[0]["id"] == "adr-0001"


def test_decision_requires_title_and_decision(memory: ProjectMemory) -> None:
    with pytest.raises(ValueError):
        memory.record_decision("", "ctx", "do it")
    with pytest.raises(ValueError):
        memory.record_decision("Title", "ctx", "  ")


def test_superseding_a_decision_keeps_history(memory: ProjectMemory) -> None:
    first = memory.record_decision("Use SQLite", "small app", "Use SQLite file", topic="database")
    second = memory.record_decision("Use PostgreSQL", "growth", "Use PostgreSQL", topic="database", supersedes=first["id"])
    all_records = {d["id"]: d for d in memory.decisions()}
    assert all_records["adr-0001"]["status"] == "superseded"
    assert all_records["adr-0001"]["superseded_by"] == second["id"]
    assert all_records["adr-0002"]["status"] == "active"
    assert [d["id"] for d in memory.decisions(status="active")] == ["adr-0002"]
    assert memory.contradictions() == []


def test_contradictory_active_decisions_are_flagged(memory: ProjectMemory) -> None:
    memory.record_decision("Use sessions", "login", "Use server sessions", topic="auth")
    memory.record_decision("Use JWT", "login", "Use stateless JWT", topic="auth")
    conflicts = memory.contradictions()
    assert len(conflicts) == 1
    assert conflicts[0]["topic"] == "auth"
    assert {conflicts[0]["first"], conflicts[0]["second"]} == {"adr-0001", "adr-0002"}
    assert "disagree" in conflicts[0]["message"]
    # different topics never conflict
    memory.record_decision("Use Redis", "cache", "Use Redis cache", topic="cache")
    assert len(memory.contradictions()) == 1


def test_stale_decisions_are_detected_against_the_index(memory: ProjectMemory) -> None:
    memory.record_decision("Refactor billing", "old module", "Split billing", affected_files=["billing/legacy.py"], topic="billing")
    memory.record_decision("Unrelated", "docs", "Write docs", affected_files=["docs/guide.md"], topic="docs")
    stale = memory.stale_decisions({"orders/models.py", "docs/guide.md"})
    assert [d["id"] for d in stale] == ["adr-0001"]
    assert memory.stale_decisions({"billing/legacy.py", "docs/guide.md"}) == []


def test_failures_are_recorded_with_sequential_ids(memory: ProjectMemory) -> None:
    f1 = memory.record_failure(task="fix stock", category="wrong_hypothesis", hypothesis="cache is stale", attempt="clear cache", outcome="test still fails", lesson="inspect the SQL instead")
    f2 = memory.record_failure(task="fix stock", category="test_failure", hypothesis="missing constraint", attempt="add check constraint", outcome="test passes", lesson="constraints belong in the DB", strategy_reassessed=True)
    assert (f1["id"], f2["id"]) == ("fail-0001", "fail-0002")
    assert f2["strategy_reassessed"] is True
    assert [f["id"] for f in memory.failures()] == ["fail-0001", "fail-0002"]
    assert memory.stats()["failures"] == 2


def test_session_save_writes_handover_and_state(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path / "memory", tmp_path)
    run = {"run_id": "run-abc123", "request": "Build order panel", "mode": "full_engineering"}
    files = memory.save_session(run, "# Handover\n\nNext: implement the blueprint.\n")
    assert Path(files["session_file"]).exists() and Path(files["handover_file"]).read_text(encoding="utf-8").startswith("# Handover")
    saved = json.loads(Path(files["session_file"]).read_text(encoding="utf-8"))
    assert saved["run"]["run_id"] == "run-abc123" and saved["saved_at"]
    state = memory.load_state()
    assert state["last_run_id"] == "run-abc123" and state["last_request"] == "Build order panel"
    # a new instance on the same directory sees the persisted state (cross-session persistence)
    reopened = ProjectMemory(tmp_path / "memory", tmp_path)
    assert reopened.load_state()["last_run_id"] == "run-abc123"
    assert reopened.stats()["sessions"] == 1
    reopened.set_state("custom_flag", {"a": 1})
    assert reopened.load_state()["custom_flag"] == {"a": 1}


def test_search_returns_empty_for_short_or_unknown_terms(memory: ProjectMemory) -> None:
    memory.record_decision("Deploy with Docker", "ops", "Use Docker Compose on a VPS", topic="deploy")
    assert memory.search("ab") == []
    assert memory.search("nonexistent-xyz-term") == []
    assert memory.search("Docker Compose")[0]["category"] == "decisions"
