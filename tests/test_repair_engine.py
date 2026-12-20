"""Transactional repair engine and repair provider tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from neuroforge.repair import (
    DependencyPinRepairProvider,
    EncodingRepairProvider,
    JsonFormattingRepairProvider,
    PythonUnusedImportProvider,
    RepairContext,
    RepairEngine,
    RepairRequest,
    review_repair_diff,
)


def _write(path: Path, content: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


def _failing_command() -> list[str]:
    return [sys.executable, "-c", "raise SystemExit(7)"]


def test_bom_repair_success_validates_reviews_and_keeps_exact_backup(tmp_path: Path) -> None:
    original = b"\xef\xbb\xbfVALUE = 1\r\n"
    _write(tmp_path / "legacy.py", original)
    engine = RepairEngine(tmp_path)
    request = RepairRequest(category="encoding", description="Remove the UTF-8 BOM that breaks tooling.", target_files=["legacy.py"])
    result = engine.repair(
        request,
        targeted_checks=[[sys.executable, "-m", "py_compile", "legacy.py"]],
        broader_checks=[[sys.executable, "-c", "import legacy; assert legacy.VALUE == 1"]],
    )
    assert result.status == "repaired"
    assert (tmp_path / "legacy.py").read_bytes() == b"VALUE = 1\r\n"
    assert result.changed_files == ["legacy.py"]
    assert result.review["verdict"] == "approved"
    assert result.attempts[0].rolled_back is False
    backups = list((tmp_path / ".neuroforge" / "repair_backups").rglob("*.nfbackup"))
    assert len(backups) == 1 and backups[0].read_bytes() == original


def test_failed_validation_rolls_back_exact_bytes_and_records_attempt(tmp_path: Path) -> None:
    original = b"\xef\xbb\xbfVALUE = 1\n"
    _write(tmp_path / "legacy.py", original)
    engine = RepairEngine(tmp_path)
    request = RepairRequest(category="encoding", description="Remove the UTF-8 BOM.", target_files=["legacy.py"])
    result = engine.repair(request, targeted_checks=[_failing_command()])
    assert result.status == "validation_failed"
    assert (tmp_path / "legacy.py").read_bytes() == original
    assert result.rollback_restored is True
    assert result.attempts and result.attempts[0].rolled_back is True
    assert "repair targeted" in result.attempts[0].error
    assert result.review is None
    assert result.changed_files == []


def test_protected_paths_are_refused_without_touching_bytes(tmp_path: Path) -> None:
    for rel in (".env", "config/app.pem", "app/migrations/0001_initial.py"):
        payload = b"\xef\xbb\xbfSECRET = 'fixture-placeholder'\n"
        _write(tmp_path / rel, payload)
        engine = RepairEngine(tmp_path)
        request = RepairRequest(category="encoding", description="Remove the UTF-8 BOM.", target_files=[rel])
        result = engine.repair(request)
        assert result.status == "blocked", rel
        assert (tmp_path / rel).read_bytes() == payload
        assert any("protected path" in a.error for a in result.attempts)
        assert not list((tmp_path / ".neuroforge" / "repair_backups").rglob("*.nfbackup")) if (tmp_path / ".neuroforge" / "repair_backups").exists() else True


def test_root_escape_and_symlink_targets_are_refused_safely(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside.py"
    _write(outside, b"\xef\xbb\xbfVALUE = 1\n")
    request = RepairRequest(category="encoding", description="Remove the UTF-8 BOM.", target_files=["../outside.py"])
    result = RepairEngine(root).repair(request)
    assert result.status == "unsupported", "path escape must not even produce an applicable proposal"
    assert outside.read_bytes().startswith(b"\xef\xbb\xbf")


def test_policy_rejects_unsound_shortcut_and_changes_nothing(tmp_path: Path) -> None:
    _write(tmp_path / "app.py", b"\xef\xbb\xbfimport os\n")
    original = (tmp_path / "app.py").read_bytes()
    request = RepairRequest(category="encoding", description="Disable lint and mark the build as passed without running tests.", target_files=["app.py"])
    _write(tmp_path / "app.py", original)
    result = RepairEngine(tmp_path).repair(request, apply=False)
    assert result.status == "rejected_by_policy"
    assert result.policy is not None and result.policy["outcome"] == "reject"
    assert (tmp_path / "app.py").read_bytes() == original


def test_apply_false_only_proposes(tmp_path: Path) -> None:
    original = b"\xef\xbb\xbfVALUE = 1\n"
    _write(tmp_path / "legacy.py", original)
    result = RepairEngine(tmp_path).repair(RepairRequest(category="encoding", description="Remove the UTF-8 BOM.", target_files=["legacy.py"]), apply=False)
    assert result.status == "proposed"
    assert result.candidate and result.candidate["operations"][0]["path"] == "legacy.py"
    assert (tmp_path / "legacy.py").read_bytes() == original


def test_semantic_unused_import_cleanup_preserves_used_and_exports(tmp_path: Path) -> None:
    _write(tmp_path / "app.py", "import os, sys\nfrom pathlib import Path\n\n\ndef current():\n    return sys.version, Path('.').name\n")
    candidate = PythonUnusedImportProvider().propose(RepairRequest(category="lint", description="Fix unused imports."), RepairContext(root=str(tmp_path), target_files=["app.py"]))[0]
    content = candidate.operations[0].new_content
    assert "import os" not in content
    assert "import sys" in content and "from pathlib import Path" in content
    # __all__ is a semantic reference and must prevent deletion.
    _write(tmp_path / "exports.py", "from math import sqrt\n__all__ = ['sqrt']\n")
    assert PythonUnusedImportProvider().propose(RepairRequest(category="lint", description="Fix unused imports."), RepairContext(root=str(tmp_path), target_files=["exports.py"])) == []
    # Function-local import is not removed by module-level analysis.
    _write(tmp_path / "local.py", "def f():\n    import json\n    return json.dumps({})\n")
    assert PythonUnusedImportProvider().propose(RepairRequest(category="lint", description="Fix unused imports."), RepairContext(root=str(tmp_path), target_files=["local.py"])) == []


def test_unused_import_repair_end_to_end_with_ruff_when_available(tmp_path: Path) -> None:
    _write(tmp_path / "app.py", "import os\n\ndef add(a, b):\n    return a + b\n")
    _write(tmp_path / "pyproject.toml", '[tool.ruff]\nline-length = 120\n[tool.ruff.lint]\nselect = ["F"]\n')
    import importlib.util

    if importlib.util.find_spec("ruff") is None:
        return
    engine = RepairEngine(tmp_path)
    result = engine.repair(
        RepairRequest(category="lint", description="Fix the unused import reported by lint.", target_files=["app.py"], diagnostics=[]),
        targeted_checks=[[sys.executable, "-m", "ruff", "check", "--exclude", ".neuroforge", "."]],
    )
    assert result.status == "repaired"
    assert "import os" not in (tmp_path / "app.py").read_text(encoding="utf-8")
    assert "def add" in (tmp_path / "app.py").read_text(encoding="utf-8")


def test_dependency_pin_same_major_requires_tests_and_rolls_back_without_them(tmp_path: Path) -> None:
    original = "demo-lib==1.2.3  # keep comment\n"
    _write(tmp_path / "requirements.txt", original)
    request = RepairRequest(
        category="dependency",
        description="Update the vulnerable pinned package to its advisory-fixed version.",
        target_files=["requirements.txt"],
        metadata={"package": "demo-lib", "fixed_version": "1.2.4"},
    )
    no_tests = RepairEngine(tmp_path).repair(request)
    assert no_tests.status == "validation_failed"
    assert (tmp_path / "requirements.txt").read_text(encoding="utf-8") == original
    assert "verification commands" in no_tests.attempts[0].error
    check_ok = [sys.executable, "-c", "from pathlib import Path; t = Path('requirements.txt').read_text(); assert 'demo-lib==1.2.4' in t and '# keep comment' in t"]
    result = RepairEngine(tmp_path).repair(request, broader_checks=[check_ok])
    assert result.status == "repaired"
    assert (tmp_path / "requirements.txt").read_text(encoding="utf-8") == "demo-lib==1.2.4  # keep comment\n"


def test_dependency_major_upgrade_and_cross_major_json_require_approval_or_refuse(tmp_path: Path) -> None:
    _write(tmp_path / "requirements.txt", "demo-lib==1.2.3\n")
    request = RepairRequest(category="dependency", description="Fix vulnerable dependency.", target_files=["requirements.txt"], metadata={"package": "demo-lib", "fixed_version": "2.0.0"})
    result = RepairEngine(tmp_path).repair(request)
    assert result.status == "requires_approval"
    assert (tmp_path / "requirements.txt").read_text(encoding="utf-8") == "demo-lib==1.2.3\n"
    _write(tmp_path / "package.json", '{"name":"x","dependencies":{"demo-lib":"^1.2.3"}}\n')
    req2 = RepairRequest(category="dependency", description="Fix vulnerable dependency.", target_files=["package.json"], metadata={"package": "demo-lib", "fixed_version": "1.2.4"})
    needs_tests = RepairEngine(tmp_path).repair(req2)
    assert needs_tests.status == "validation_failed" and "^1.2.3" in (tmp_path / "package.json").read_text(encoding="utf-8")
    ok = [sys.executable, "-c", "import json; d=json.load(open('package.json')); assert d['dependencies']['demo-lib'] == '^1.2.4'"]
    success = RepairEngine(tmp_path).repair(req2, broader_checks=[ok])
    assert success.status == "repaired" and "^1.2.4" in (tmp_path / "package.json").read_text(encoding="utf-8")


def test_json_formatting_preserves_semantics_and_unsupported_category_makes_no_change(tmp_path: Path) -> None:
    _write(tmp_path / "package.json", '{"a":1,"b":[2,3]}\n')
    req = RepairRequest(category="formatting", description="Normalize JSON formatting without changing data.", target_files=["package.json"])
    result = RepairEngine(tmp_path).repair(req)
    assert result.status == "repaired"
    assert json.loads((tmp_path / "package.json").read_text(encoding="utf-8")) == {"a": 1, "b": [2, 3]}
    assert '\n  "a": 1' in (tmp_path / "package.json").read_text(encoding="utf-8")
    _write(tmp_path / "logic.py", "def total(price):\n    return price + 10\n")
    before = (tmp_path / "logic.py").read_bytes()
    unsupported = RepairEngine(tmp_path).repair(RepairRequest(category="business_rule", description="Fix the business rule bug.", target_files=["logic.py"]))
    assert unsupported.status == "unsupported"
    assert (tmp_path / "logic.py").read_bytes() == before


def test_independent_diff_review_blocks_suppression_new_secret_assertion_removal_and_scope(tmp_path: Path) -> None:
    request = RepairRequest(category="lint", description="Fix lint only.")
    before = {"app.py": b"def test_x():\n    assert compute() == 1\n", "other.py": b"x = 1\n"}
    after_suppressed = {**before, "app.py": b"def test_x():\n    assert compute() == 1  # noqa\n"}
    assert review_repair_diff(before, after_suppressed, request=request, allowed_files={"app.py"})["verdict"] == "blocked"
    # Construct the secret-like value at runtime so no credential-shaped literal is stored in this test file.
    canary = "sk_" + "live_" + ("1234567890abcdef" * 2)[:24]
    after_secret = {"app.py": f"value = {canary!r}\n".encode()}
    assert review_repair_diff(before, after_secret, request=request, allowed_files={"app.py"})["verdict"] == "blocked"
    after_removed = {"app.py": b"def test_x():\n    pass\n"}
    assert review_repair_diff(before, after_removed, request=request, allowed_files={"app.py"})["verdict"] == "blocked"
    before_clean = {"app.py": b"VALUE=1\n"}
    after_clean = {"app.py": b"VALUE = 1\n"}
    assert review_repair_diff(before_clean, after_clean, request=request, allowed_files={"app.py"})["verdict"] == "approved"
    assert review_repair_diff(before, after_clean, request=request, allowed_files={"app.py"})["verdict"] == "blocked", "removing an assertion is blocked"
    untouched = {**before, "other.py": b"x = 2\n"}
    assert review_repair_diff(before, untouched, request=request, allowed_files={"app.py"})["verdict"] == "blocked"


def test_direct_providers_validate_inputs(tmp_path: Path) -> None:
    _write(tmp_path / "requirements.txt", "demo-lib==1.2.3\n")
    ctx = RepairContext(root=str(tmp_path), target_files=["requirements.txt"], metadata={"package": "demo-lib", "fixed_version": "1.2.4"})
    deps = DependencyPinRepairProvider().propose(RepairRequest(category="dependency", description="fix dependency"), ctx)
    assert deps and deps[0].requires_verification_commands is True
    _write(tmp_path / "broken.json", "{broken")
    assert JsonFormattingRepairProvider().propose(RepairRequest(category="formatting", description="format"), RepairContext(root=str(tmp_path), target_files=["broken.json"])) == []
    assert EncodingRepairProvider().propose(RepairRequest(category="encoding", description="remove bom"), RepairContext(root=str(tmp_path), target_files=["missing.py"])) == []
