"""v0.4 adaptive capability acquisition, registry, rollback and feedback-loop tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from neuroforge.capabilities import (
    ACQUISITION_STAGES,
    CapabilityAcquisitionEngine,
    CapabilityFeedbackLoop,
    CapabilityGap,
    CapabilityLifecycle,
    CapabilityPoc,
    CapabilityRecord,
    CapabilityRegistry,
    CapabilityStatus,
    CapabilityUnavailable,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_capability_registry_persists_lifecycle_validation_and_disable_remove(tmp_path: Path) -> None:
    registry = CapabilityRegistry(tmp_path / ".neuroforge")
    record = CapabilityRecord(
        capability_id="parser.demo",
        version="1.0.0",
        title="Demo parser",
        description="Test parser capability",
        category="parser",
        languages=["demo"],
        adapter_implementation="installed/parser.demo/1.0.0/adapter.py",
        dependencies=[],
        installation_requirements=[],
        permissions=["read.project"],
        security_classification="low",
        known_limitations=["test only"],
        maturity_level=2,
        conformance={"passed": True, "checks": 3},
        security_review={"approved": True, "findings": []},
        evidence_refs=["pytest"],
    )
    assert record.status == CapabilityStatus.PROPOSED.value
    with pytest.raises(ValueError):
        CapabilityRecord(capability_id="../escape", version="1.0.0", title="bad", description="", category="parser", languages=[], adapter_implementation="", dependencies=[], installation_requirements=[], permissions=[], security_classification="low", known_limitations=[], maturity_level=0, conformance={}, security_review={}, evidence_refs=[])
    # Cannot activate before verification evidence exists.
    with pytest.raises(ValueError):
        registry.register(record, activate=True)
    registry.register(record)
    verified = registry.mark_verified("parser.demo", "1.0.0", conformance={"passed": True, "checks": 3}, security_review={"approved": True}, maturity_level=2, evidence_refs=["pytest"])
    assert verified.status == CapabilityStatus.VERIFIED.value
    active = registry.activate("parser.demo", "1.0.0")
    assert active.status == CapabilityStatus.ACTIVE.value and active.last_verification
    reloaded = CapabilityRegistry(tmp_path / ".neuroforge")
    loaded = reloaded.get("parser.demo", "1.0.0")
    assert loaded is not None and loaded.status == "ACTIVE" and loaded.maturity_level == 2
    disabled = reloaded.disable("parser.demo", "1.0.0", reason="test disable")
    assert disabled.status == CapabilityStatus.DISABLED.value
    assert reloaded.get("parser.demo", "1.0.0").status == "DISABLED"
    reloaded.register(record, replace=True)
    reloaded.mark_verified("parser.demo", "1.0.0", conformance={"passed": True}, security_review={"approved": True}, maturity_level=2)
    reloaded.activate("parser.demo", "1.0.0")
    assert reloaded.remove("parser.demo", "1.0.0") is True
    assert reloaded.get("parser.demo", "1.0.0") is None


def test_toml_gap_is_acquired_in_isolation_registered_reused_and_rolled_back(tmp_path: Path) -> None:
    _write(tmp_path / "config.toml", "[project]\nname = 'demo'\nversion = '1.0'\n")
    project_before = (tmp_path / "config.toml").read_bytes()
    engine = CapabilityAcquisitionEngine(tmp_path)
    gaps = engine.detect_gaps(request="Parse TOML configuration files and validate them.")
    assert any(gap.gap_id == "parser.toml" and gap.category == "missing_parser" for gap in gaps)
    gap = next(gap for gap in gaps if gap.gap_id == "parser.toml")

    pending = engine.acquire(gap, approve=False)
    assert pending.status == "awaiting_approval"
    assert pending.registry_record is None
    assert engine.registry.list_all() == []
    assert not (tmp_path / ".neuroforge" / "capabilities" / "installed").exists()

    run = engine.acquire(gap, approve=True, activate=True)
    assert run.status == "active", run.to_dict()
    assert run.conformance and run.conformance["passed"] is True
    assert run.security_review and run.security_review["approved"] is True
    assert [item["stage"] for item in run.lifecycle] == list(ACQUISITION_STAGES)
    assert run.registry_record and run.registry_record["status"] == "ACTIVE"
    assert run.registry_record["maturity_level"] >= 2
    assert run.installed_files and all((tmp_path / ".neuroforge" / "capabilities" / rel).is_file() for rel in run.installed_files)

    parsed = engine.execute("parser.toml", "parse", {"text": "[project]\nname = 'demo'\n[tool.demo]\nenabled = true\n"})
    assert parsed["ok"] is True
    assert parsed["data"]["project"]["name"] == "demo"
    assert parsed["data"]["tool"]["demo"]["enabled"] is True
    invalid = engine.execute("parser.toml", "parse", {"text": "[project\nname = 'broken'\n"})
    assert invalid["ok"] is False and invalid["diagnostics"]
    assert "line" in invalid["diagnostics"][0].lower() or "col" in invalid["diagnostics"][0].lower()

    # Rollback removes installed files and disables the capability without touching project files.
    rolled = engine.rollback(run.acquisition_id)
    assert rolled["rolled_back"] is True
    record = engine.registry.get("parser.toml", run.version)
    assert record is not None and record.status == "DISABLED" and record.installed_files == []
    with pytest.raises(CapabilityUnavailable):
        engine.execute("parser.toml", "parse", {"text": "a = 1\n"})
    assert (tmp_path / "config.toml").read_bytes() == project_before


def test_failed_poc_conformance_leaves_no_partial_state_or_registry_entry(tmp_path: Path) -> None:
    _write(tmp_path / "config.toml", "[a]\nb = 1\n")
    engine = CapabilityAcquisitionEngine(tmp_path)
    gap = CapabilityGap(
        gap_id="parser.broken-demo",
        category="missing_parser",
        description="A deliberately failing proof of concept.",
        capability_kind="parser",
        target="broken-demo",
        evidence=["unit test failure injection"],
    )
    bad_poc = CapabilityPoc(
        adapter_source=(
            "def execute(action, payload):\n"
            "    return {'ok': True, 'data': {'value': 1}, 'diagnostics': []}\n"
        ),
        conformance_source=(
            "import importlib.util, pathlib\n"
            "spec = importlib.util.spec_from_file_location('adapter', pathlib.Path(__file__).with_name('adapter.py'))\n"
            "mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)\n"
            "result = mod.execute('parse', {'text': 'x'})\n"
            "assert result['data']['value'] == 2, 'adapter returned the wrong contract value'\n"
        ),
        fixture_files={"fixture.txt": "x\n"},
        metadata={"strategy": "build_internal_adapter"},
    )
    run = engine.acquire(gap, approve=True, activate=True, poc=bad_poc)
    assert run.status == "conformance_failed", run.to_dict()
    assert run.conformance and run.conformance["passed"] is False
    assert engine.registry.list_all() == []
    installed_root = tmp_path / ".neuroforge" / "capabilities" / "installed"
    assert not installed_root.exists() or not list(installed_root.rglob("adapter.py"))
    assert (tmp_path / "config.toml").read_text(encoding="utf-8") == "[a]\nb = 1\n"
    assert run.lifecycle[-1]["stage"] == CapabilityLifecycle.CONFORMANCE_TESTS_EXECUTED.value


def test_missing_native_tool_gap_only_returns_approved_installation_plan(tmp_path: Path) -> None:
    engine = CapabilityAcquisitionEngine(tmp_path)
    gap = CapabilityGap(
        gap_id="runtime.rust-cargo",
        category="missing_runtime",
        description="Rust runtime/cargo is required for native tests but is not available.",
        capability_kind="runtime",
        target="rust",
        evidence=["cargo executable not found on PATH"],
    )
    run = engine.acquire(gap, approve=False)
    assert run.status == "requires_approval"
    assert run.installation_plan and any("cargo" in step.lower() or "rust" in step.lower() for step in run.installation_plan["steps"])
    assert run.registry_record is None
    assert engine.registry.list_all() == []
    # Approval of a privileged external install still must not execute it automatically.
    run2 = engine.acquire(gap, approve=True)
    assert run2.status == "requires_approval"
    assert "not executed" in run2.summary.lower() or "approval" in run2.summary.lower()
    assert not (tmp_path / ".neuroforge" / "capabilities" / "installed").exists()


def test_capability_feedback_loop_acquires_once_and_refuses_blind_retry(tmp_path: Path) -> None:
    _write(tmp_path / "pyproject.toml", "[project]\nname = 'demo'\nversion = '1.0.0'\n")
    loop = CapabilityFeedbackLoop(tmp_path)
    gap = loop.record_failure(
        mission_id="mission-1",
        request="Parse and validate TOML configuration.",
        failure_reason="No active parser capability for TOML files.",
        evidence=["pyproject.toml present", "missing capability parser.toml"],
        gap_id="parser.toml",
    )
    assert gap.gap_id == "parser.toml"
    first = loop.recover(gap, approve=True)
    assert first["acquired"] is True and first["retry_allowed"] is True
    assert first["capability_id"] == "parser.toml"
    second = loop.recover(gap, approve=True)
    assert second["acquired"] is False and second["retry_allowed"] is False
    assert "already" in second["reason"].lower() or "unchanged" in second["reason"].lower()
    # Persisted feedback state survives a new instance.
    reloaded = CapabilityFeedbackLoop(tmp_path)
    assert reloaded.attempts_for(gap.gap_id) >= 1
    assert reloaded.record_failure(mission_id="mission-2", request="Parse TOML again", failure_reason="still missing", evidence=["missing"], gap_id="parser.toml").gap_id == "parser.toml"


def test_acquisition_and_feedback_state_are_persisted_versioned_json(tmp_path: Path) -> None:
    _write(tmp_path / "settings.toml", "x = 1\n")
    engine = CapabilityAcquisitionEngine(tmp_path)
    gap = next(g for g in engine.detect_gaps(request="validate toml settings") if g.gap_id == "parser.toml")
    run = engine.acquire(gap, approve=True)
    assert run.status == "active"
    acq_file = tmp_path / ".neuroforge" / "capabilities" / "acquisitions" / f"{run.acquisition_id}.json"
    assert acq_file.is_file()
    data = json.loads(acq_file.read_text(encoding="utf-8"))
    assert data["status"] == "active" and len(data["lifecycle"]) == 12
    registry_data = json.loads((tmp_path / ".neuroforge" / "capabilities" / "registry.json").read_text(encoding="utf-8"))
    assert registry_data["schema_version"] == 1
    assert registry_data["capabilities"]["parser.toml"]["1.0.0"]["status"] == "ACTIVE"
