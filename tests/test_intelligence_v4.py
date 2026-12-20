"""v0.4 test intelligence: quality assessment and isolated mutation testing."""

from __future__ import annotations

import sys
from pathlib import Path

from neuroforge.testing.test_intelligence import MutationTester, TestQualityAssessor


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_quality_assessor_detects_weak_tests_and_does_not_combine_into_opaque_score(tmp_path: Path) -> None:
    _write(
        tmp_path / "tests" / "test_weak.py",
        "from unittest.mock import MagicMock\n"
        "import pytest\n"
        "CACHE = []\n\n"
        "def test_always_passes():\n"
        "    assert True\n\n"
        "def test_without_assertion():\n"
        "    value = 1 + 1\n"
        "    MagicMock()\n\n"
        "@pytest.mark.skipif(True, reason='temporarily disabled')\n"
        "def test_silently_skipped():\n"
        "    assert add(1, 2) == 3\n\n"
        "def test_implementation_detail():\n"
        "    CACHE.append(1)\n"
        "    service = object()\n"
        "    assert service._cache == {}\n\n"
        "def test_only_happy_path():\n"
        "    assert add(2, 3) == 5\n",
    )
    _write(
        tmp_path / "tests" / "test_strong.py",
        "import pytest\nfrom calc import divide\n\n"
        "def test_divide_normal():\n"
        "    assert divide(6, 3) == 2\n\n"
        "def test_divide_by_zero_rejected():\n"
        "    with pytest.raises(ZeroDivisionError):\n"
        "        divide(1, 0)\n\n"
        "def test_divide_empty_input_rejected():\n"
        "    with pytest.raises(TypeError):\n"
        "        divide(None, 2)\n",
    )
    report = TestQualityAssessor().analyze(tmp_path)
    rules = {finding.rule for finding in report.findings}
    assert {"always_pass", "no_assertions", "silent_skip", "implementation_detail", "missing_negative", "missing_boundary", "broad_mock", "shared_state"} <= rules
    weak_rules = {finding.rule for finding in report.findings if finding.file == "tests/test_weak.py"}
    assert "always_pass" in weak_rules and "no_assertions" in weak_rules and "silent_skip" in weak_rules
    assert "implementation_detail" in weak_rules and "broad_mock" in weak_rules and "shared_state" in weak_rules
    strong_rules = {finding.rule for finding in report.findings if finding.file == "tests/test_strong.py"}
    assert not ({"always_pass", "no_assertions", "silent_skip", "missing_negative", "missing_boundary"} & strong_rules)
    data = report.to_dict()
    assert "overall_score" not in data
    assert data["files_analyzed"] == 2 and data["findings_count"] == len(report.findings)
    assert "Test Quality" in report.to_markdown()


def test_mutation_testing_kills_weak_logic_and_reports_survivors_without_touching_original(tmp_path: Path) -> None:
    _write(
        tmp_path / "calc.py",
        "def add(a, b):\n    return a + b\n\n\ndef is_adult(age):\n    return age >= 18\n",
    )
    _write(
        tmp_path / "tests" / "test_calc.py",
        "from calc import add, is_adult\n\n"
        "def test_add():\n    assert add(2, 3) == 5\n\n"
        "def test_is_adult():\n    assert is_adult(18) is True\n",
    )
    original = (tmp_path / "calc.py").read_bytes()
    tester = MutationTester(tmp_path)
    report = tester.run([sys.executable, "-m", "pytest", "-q"], max_mutants=12)
    assert report.baseline_passed is True and report.status == "completed"
    assert report.total_mutants >= 2 and report.killed >= 2
    assert report.survived == 0, report.to_dict()
    assert (tmp_path / "calc.py").read_bytes() == original
    assert all(m.status == "killed" for m in report.mutants if m.file == "calc.py" and m.line in {2, 6})
    assert "Mutation Testing" in report.to_markdown()

    # Remove the only test that distinguishes age >= 18 from age > 18; that mutant must survive.
    _write(tmp_path / "tests" / "test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n")
    weak = MutationTester(tmp_path).run([sys.executable, "-m", "pytest", "-q"], max_mutants=12)
    assert weak.survived >= 1
    survivors = [m for m in weak.mutants if m.status == "survived"]
    assert any(m.line == 6 and m.original == ">=" and m.replacement == ">" for m in survivors)
    assert (tmp_path / "calc.py").read_bytes() == original


def test_mutation_tester_reports_baseline_failure_honestly(tmp_path: Path) -> None:
    _write(tmp_path / "app.py", "def add(a, b):\n    return a + b\n")
    _write(tmp_path / "tests" / "test_app.py", "from app import add\n\ndef test_bad():\n    assert add(1, 1) == 3\n")
    report = MutationTester(tmp_path).run([sys.executable, "-m", "pytest", "-q"], max_mutants=5)
    assert report.baseline_passed is False and report.status == "baseline_failed"
    assert report.total_mutants == 0 and report.mutants == []
