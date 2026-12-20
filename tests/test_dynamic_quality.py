"""Dynamic, evidence-based Quality Gate and behavior-oriented test planning."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from neuroforge.intelligence.codebase import CodebaseIndex
from neuroforge.testing.providers import (
    BuiltinCheckProvider,
    CheckSpec,
    DynamicQualityGate,
    QualityCheckProvider,
    QualityPlan,
)
from neuroforge.testing.test_planning import TestPlanner


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _ok(code: str = "print('ok')") -> list[str]:
    return [sys.executable, "-c", code]


class FixedProvider(QualityCheckProvider):
    id = "test"

    def __init__(self, checks: list[CheckSpec]) -> None:
        self.checks = checks

    def discover(self, root: Path, inventory) -> list[CheckSpec]:
        _ = (root, inventory)
        return list(self.checks)


def test_discover_dynamic_checks_from_real_manifest_and_config(tmp_path: Path) -> None:
    _write(tmp_path / "app.py", "import os\n\ndef add(a, b):\n    return a + b\n")
    _write(tmp_path / "test_app.py", "from app import add\n\ndef test_add():\n    assert add(1, 2) == 3\n")
    _write(tmp_path / "pyproject.toml", '[tool.ruff]\nline-length = 120\n\n[tool.ruff.lint]\nselect = ["F"]\n')
    gate = DynamicQualityGate()
    plan = gate.discover(tmp_path)
    ids = {c.id for c in plan.checks}
    assert "python:pytest" in ids
    assert "python:ruff" in ids
    assert "python:dependency-audit" in ids and next(c for c in plan.checks if c.id == "python:dependency-audit").requires_network
    assert next(c for c in plan.checks if c.id == "python:ruff").required
    # Missing tools are declared unavailable, never silently skipped.
    custom = [{"id": "custom:must-fail", "name": "Required missing tool", "command": [sys.executable, "-c", "print(1)"], "kind": "custom", "required": True}]
    with_custom = gate.discover(tmp_path, custom_checks=custom)
    assert any(c.id == "custom:must-fail" and c.required for c in with_custom.checks)
    with pytest.raises(ValueError):
        gate.discover(tmp_path, custom_checks=[{"id": "custom:bad", "command": []}])
    with pytest.raises(ValueError):
        gate.discover(tmp_path, custom_checks=[{"id": "python:pytest", "command": [sys.executable, "-c", "print(1)"]}])


def test_discover_flutter_dart_javascript_and_other_ecosystems(repo_root: Path) -> None:
    provider = BuiltinCheckProvider()
    from neuroforge.universal import discover_inventory

    expectations = {
        "dart_flutter": {"dart:.:analyze", "dart:.:test"},
        "rust_axum": {"rust:check", "rust:test"},
        "go_gin": {"go:vet", "go:build", "go:test"},
        "cpp_cmake": {"cpp:configure", "cpp:build", "cpp:test"},
        "csharp_aspnet": {"dotnet:build"},
        "java_spring": {"jvm:test"},
        "solidity_foundry": {"solidity:build", "solidity:test"},
        "javascript_react": {"js:.:test", "js:.:lint", "js:.:build"},
        "php_laravel": {"php:test", "php:phpunit"},
        "ruby_rails": {"ruby:rspec"},
    }
    poly = repo_root / "examples" / "polyglot_fixtures"
    for name, expected in expectations.items():
        root = poly / name
        checks = provider.discover(root, discover_inventory(root))
        ids = {c.id for c in checks}
        missing = expected - ids
        assert not missing, f"{name} missing discovered checks: {missing}; got {sorted(ids)}"
    # Tool availability is reported explicitly for missing native tools and never blocks discovery.
    for root_name in ("rust_axum", "dart_flutter", "go_gin", "php_laravel", "ruby_rails", "solidity_foundry"):
        root = poly / root_name
        for check in provider.discover(root, discover_inventory(root)):
            assert isinstance(check.command, list)


def test_dependency_order_failure_blocks_dependent_without_executing_it(tmp_path: Path) -> None:
    marker = tmp_path / "dependent-ran.txt"
    provider = FixedProvider(
        [
            CheckSpec("first", "First fails", "custom", "custom", _ok("raise SystemExit(3)"), required=True),
            CheckSpec("second", "Second must not run", "custom", "custom", _ok(f"from pathlib import Path; Path(r'{marker}').write_text('ran')"), required=True, depends_on=["first"]),
        ]
    )
    gate = DynamicQualityGate(provider=provider)
    plan = gate.discover(tmp_path)
    report = gate.run(plan, tmp_path)
    assert report.verdict == "FAIL"
    results = {c.id: c for c in report.checks}
    assert results["first"].status == "failed" and results["first"].classification == "product_defect"
    assert results["second"].status == "blocked" and results["second"].classification == "dependency_failed"
    assert not marker.exists(), "dependent check must not execute after prerequisite failure"
    assert "investigate" in results["first"].recommendation.lower()


def test_required_missing_tool_blocks_pass_optional_is_not_run(tmp_path: Path) -> None:
    plan = QualityPlan(
        root=str(tmp_path),
        checks=[
            CheckSpec("missing-required", "Required native tool", "python", "tests", ["definitely-missing-tool"], required=True, unavailable_reason="tool missing"),
            CheckSpec("ok", "Passing command", "custom", "custom", _ok(), required=True),
        ],
    )
    report = DynamicQualityGate(provider=FixedProvider(plan.checks)).run(plan, tmp_path)
    results = {c.id: c for c in report.checks}
    assert results["ok"].status == "passed"
    assert results["missing-required"].status == "blocked" and results["missing-required"].required
    assert report.verdict == "BLOCKED"
    assert "install/configure" in results["missing-required"].recommendation.lower()

    optional = QualityPlan(root=str(tmp_path), checks=[CheckSpec("optional", "Optional missing", "python", "format", ["nope"], required=False, unavailable_reason="optional tool missing")])
    optional_report = DynamicQualityGate().run(optional, tmp_path)
    assert optional_report.verdict == "INCOMPLETE"
    assert optional_report.checks[0].status == "not_run"


def test_no_checks_or_only_optional_checks_is_never_a_pass(tmp_path: Path) -> None:
    gate = DynamicQualityGate(provider=FixedProvider([]))
    plan = gate.discover(tmp_path)
    report = gate.run(plan, tmp_path)
    assert report.verdict == "INCOMPLETE" and not report.checks
    only_optional = QualityPlan(root=str(tmp_path), checks=[CheckSpec("optional", "Optional pass", "custom", "custom", _ok(), required=False)])
    optional_report = gate.run(only_optional, tmp_path)
    assert optional_report.checks[0].status == "passed"
    assert optional_report.verdict == "INCOMPLETE", "passing only optional checks is not full project PASS"


def test_external_network_check_needs_external_verification_and_custom_config(tmp_path: Path) -> None:
    plan = QualityPlan(
        root=str(tmp_path),
        checks=[
            CheckSpec("audit", "External vulnerability audit", "python", "dependency_audit", [], required=True, role="audit", requires_network=True),
        ],
    )
    report = DynamicQualityGate(provider=FixedProvider(plan.checks)).run(plan, tmp_path, allow_network=False)
    assert report.verdict == "BLOCKED"
    assert report.checks[0].status == "needs_external_verification"
    assert report.checks[0].classification == "requires_external_verification"
    # A network flag cannot make an unexecuted audit adapter magically pass.
    offline = QualityPlan(root=str(tmp_path), checks=[CheckSpec("audit2", "Audit no adapter", "python", "dependency_audit", [], required=True, unavailable_reason="offline inventory only")])
    assert DynamicQualityGate(provider=FixedProvider(offline.checks)).run(offline, tmp_path, allow_network=True).checks[0].status == "needs_external_verification"


def test_dynamic_graph_rejects_cycles_unknown_dependencies_and_unsafe_cwd(tmp_path: Path) -> None:
    gate = DynamicQualityGate()
    with pytest.raises(ValueError, match="unknown check"):
        gate._validate_graph([CheckSpec("a", "A", "x", "x", _ok(), depends_on=["missing"])])
    with pytest.raises(ValueError, match="cycle"):
        gate._validate_graph([CheckSpec("a", "A", "x", "x", _ok(), depends_on=["b"]), CheckSpec("b", "B", "x", "x", _ok(), depends_on=["a"])])
    with pytest.raises(ValueError, match="cannot depend on itself"):
        gate._validate_graph([CheckSpec("a", "A", "x", "x", _ok(), depends_on=["a"])])
    plan = QualityPlan(root=str(tmp_path), checks=[CheckSpec("escape", "Escape cwd", "custom", "custom", _ok(), cwd="..", required=True)])
    report = gate.run(plan, tmp_path)
    assert report.verdict == "BLOCKED"
    assert report.checks[0].classification == "configuration_error"


def test_static_scan_and_test_planning_detect_behavior_needs(repo_root: Path, tmp_path: Path) -> None:
    import shutil

    auto = repo_root / "examples" / "autonomous_fixtures"
    fixture = repo_root / "examples" / "sample_django"
    idx = CodebaseIndex(fixture, state_dir=tmp_path / "sample-index")
    idx.build(force=True)
    plan = TestPlanner().plan(idx, request="Fix duplicate payment and inventory stock problems with discounts")
    categories = set(plan.by_category())
    assert {"database", "api", "security", "regression"} <= categories
    regression = next(n for n in plan.needs if n.id == "business:rules")
    assert "duplicate" in " ".join(regression.suggested_inputs).lower()
    for name, expected in (("browser_failure", "browser"), ("performance_defect", "performance"), ("accessibility_issue", "accessibility")):
        root = tmp_path / name
        shutil.copytree(auto / name, root)
        idx2 = CodebaseIndex(root, state_dir=tmp_path / f"{name}-index")
        idx2.build(force=True)
        plan2 = TestPlanner().plan(idx2)
        cats = set(plan2.by_category())
        assert expected in cats, f"{name} should plan {expected} needs, got {cats}"
        assert plan2.needs and all(n.rationale for n in plan2.needs)
        assert TestPlanner.missing_categories(plan2, set())
