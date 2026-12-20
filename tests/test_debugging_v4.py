"""v0.4 evidence-driven root-cause investigation tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from neuroforge.debugging import RootCauseEngine


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_investigation_reproduces_ranks_hypotheses_and_confirms_only_with_evidence(tmp_path: Path) -> None:
    _write(
        tmp_path / "calc.py",
        "def total(items, discount=0.0):\n    return sum(items) - discount\n",
    )
    _write(
        tmp_path / "checkout.py",
        "from calc import total\n\ndef run():\n    return total([10, 20], discount_percent=5)\n",
    )
    engine = RootCauseEngine(tmp_path)
    repro = [sys.executable, "-c", "import checkout; checkout.run()"]
    report = engine.investigate(
        "defect-001",
        "Checkout raises TypeError after applying a discount.",
        target_files=["checkout.py", "calc.py"],
        output_excerpt="TypeError: total() got an unexpected keyword argument 'discount_percent'",
        reproduction_command=repro,
        metadata={"category": "type_error"},
    )
    assert report.reproduced is True
    assert report.reproduction and report.reproduction["exit_code"] != 0
    assert report.root_cause_status == "suspected"
    assert report.primary_hypothesis is not None
    assert report.primary_hypothesis.category == "signature_mismatch"
    assert "discount_percent" in report.primary_hypothesis.statement
    assert report.affected_files and "checkout.py" in report.affected_files
    assert any(h.category != report.primary_hypothesis.category for h in report.hypotheses)
    assert report.hypotheses == sorted(report.hypotheses, key=lambda h: -h.likelihood)
    saved = tmp_path / ".neuroforge" / "investigations" / "defect-001.json"
    assert saved.is_file() and json.loads(saved.read_text(encoding="utf-8"))["root_cause_status"] == "suspected"

    confirmed = engine.confirm(report, validation_evidence=["targeted pytest passed"], passed=True)
    assert confirmed.root_cause_status == "confirmed"
    assert confirmed.primary_hypothesis and confirmed.primary_hypothesis.status == "confirmed"
    assert json.loads(saved.read_text(encoding="utf-8"))["root_cause_status"] == "confirmed"


def test_unreproduced_claim_is_never_promoted_to_verified_root_cause(tmp_path: Path) -> None:
    _write(tmp_path / "app.py", "def total():\n    return json.loads('[]')\n")
    report = RootCauseEngine(tmp_path).investigate(
        "defect-002",
        "NameError in app.total",
        target_files=["app.py"],
        output_excerpt="NameError: name 'json' is not defined",
    )
    assert report.reproduced is False
    assert report.root_cause_status == "suspected"
    assert report.primary_hypothesis and report.primary_hypothesis.category == "undefined_name"
    unchanged = RootCauseEngine(tmp_path).confirm(report, validation_evidence=["static check only"], passed=True)
    assert unchanged.root_cause_status == "suspected"
    assert unchanged.primary_hypothesis and unchanged.primary_hypothesis.status == "supported"
    assert "not reproduced" in " ".join(unchanged.confirmation_notes).lower()


def test_unknown_symptom_has_no_fabricated_cause(tmp_path: Path) -> None:
    report = RootCauseEngine(tmp_path).investigate("defect-003", "Something feels slow sometimes")
    assert report.root_cause_status == "unknown"
    assert report.primary_hypothesis is None
    assert report.affected_files == []
    assert report.hypotheses == []


def test_traceback_frames_and_js_errors_are_extracted(tmp_path: Path) -> None:
    _write(tmp_path / "payments.py", "def charge():\n    raise RuntimeError('gateway down')\n")
    output = (
        'Traceback (most recent call last):\n  File "payments.py", line 2, in charge\n    raise RuntimeError("gateway down")\n'
        "RuntimeError: gateway down\n"
    )
    report = RootCauseEngine(tmp_path).investigate("defect-004", "Payment crash", output_excerpt=output, target_files=["payments.py"])
    assert "payments.py" in report.affected_files
    assert any("charge" in symbol for symbol in report.affected_symbols)
    assert report.execution_path
    js = RootCauseEngine(tmp_path).investigate(
        "defect-005",
        "Browser error",
        output_excerpt="TypeError: Cannot read properties of undefined (reading 'total')\n    at formatOrder (frontend/client.js:12:9)",
    )
    assert any("frontend/client.js" in path for path in js.affected_files)
