"""Representative polyglot fixtures and autonomous-engineering project evidence."""

from __future__ import annotations

from pathlib import Path

import pytest

from neuroforge.intelligence.codebase import CodebaseIndex
from neuroforge.testing.providers import BuiltinCheckProvider
from neuroforge.testing.test_planning import TestPlanner
from neuroforge.universal import discover_inventory, inventory_dependencies

EXPECTED_FIXTURES = {
    "python_django": ("python", {"Django"}),
    "javascript_react": ("typescript", {"React"}),
    "java_spring": ("java", {"Spring Boot"}),
    "cpp_cmake": ("cpp", set()),
    "csharp_aspnet": ("csharp", {"ASP.NET Core"}),
    "go_gin": ("go", {"Gin"}),
    "rust_axum": ("rust", {"Axum"}),
    "php_laravel": ("php", {"Laravel"}),
    "ruby_rails": ("ruby", {"Ruby on Rails"}),
    "dart_flutter": ("dart", {"Flutter"}),
    "swift_swiftui": ("swift", {"SwiftUI"}),
    "kotlin_compose": ("kotlin", {"Jetpack Compose"}),
    "sql_analytics": ("sql", set()),
    "solidity_foundry": ("solidity", {"Foundry (Solidity)"}),
    "gdscript_godot": ("gdscript", {"Godot"}),
}


@pytest.mark.parametrize(("name", "primary", "frameworks"), [(name, primary, frameworks) for name, (primary, frameworks) in EXPECTED_FIXTURES.items()])
def test_polyglot_fixture_detection_indexing_and_toolchains(repo_root: Path, tmp_path: Path, name: str, primary: str, frameworks: set[str]) -> None:
    root = repo_root / "examples" / "polyglot_fixtures" / name
    assert root.is_dir()
    inv = discover_inventory(root)
    assert inv.primary_language == primary, (name, inv.primary_language)
    assert frameworks <= {fw.name for fw in inv.frameworks}, (name, [fw.name for fw in inv.frameworks])
    # jsx + an ESLint JS config is genuinely mixed JS/TS; all other single-ecosystem fixtures stay monolingual.
    assert inv.is_polyglot is (name == "javascript_react")
    assert inv.tools, "native toolchain candidates must be discovered from manifests/config"
    assert all(tool.source for tool in inv.tools)
    # Recognition is not parsing/indexing: the real index must process at least the primary sources.
    idx = CodebaseIndex(root, state_dir=tmp_path / f"index-{name}")
    stats = idx.build(force=True)
    assert stats.total >= 1
    langs = {analysis.language for analysis in idx.load_analyses().values()}
    assert primary in langs or any(primary in lang for lang in langs), (name, langs)
    assert idx.overview()["file_count"] >= 1
    checks = BuiltinCheckProvider().discover(root, inv)
    if name in {"cpp_cmake", "dart_flutter", "javascript_react", "rust_axum"}:
        assert checks, f"{name} should discover native checks from its manifest/scripts"


def test_polyglot_mixed_repository_is_not_forced_into_one_language(repo_root: Path, tmp_path: Path) -> None:
    root = repo_root / "examples" / "polyglot_fixtures" / "polyglot_mixed"
    inv = discover_inventory(root)
    assert inv.is_polyglot is True
    assert inv.primary_language in {"python", "javascript"}
    assert len(inv.components) >= 4
    component_paths = {c.path for c in inv.components}
    assert {"api", "web", "mobile"} <= component_paths
    assert {"Flask", "React", "Flutter"} <= {f.name for f in inv.frameworks}
    assert any("polyglot" in note.lower() for note in inv.notes)
    idx = CodebaseIndex(root, state_dir=tmp_path / "index-polyglot")
    idx.build(force=True)
    languages = {a.language for a in idx.load_analyses().values()}
    assert {"python", "javascript", "dart"} <= languages
    # No framework claim comes from a manifest alone.
    for framework in inv.frameworks:
        assert framework.source and framework.confidence in {"high", "medium"}


def test_cross_language_api_contract_edges_are_detected(tmp_path: Path) -> None:
    (tmp_path / "backend").mkdir()
    (tmp_path / "frontend").mkdir()
    (tmp_path / "backend" / "app.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n\n@app.get('/api/orders')\ndef orders():\n    return []\n", encoding="utf-8")
    (tmp_path / "frontend" / "client.ts").write_text("export async function load() { return fetch('/api/orders'); }\n", encoding="utf-8")
    idx = CodebaseIndex(tmp_path, state_dir=tmp_path / ".neuroforge")
    idx.build(force=True)
    edges = idx.api_contract_edges()
    assert edges, "frontend fetch should be linked to backend route across languages"


def test_autonomous_fixture_projects_and_nested_requirements_evidence(repo_root: Path, tmp_path: Path) -> None:
    auto = repo_root / "examples" / "autonomous_fixtures"
    expected = {"django_lint", "python_lint", "broken_test", "dependency_vulnerability", "nested_requirements", "utf8_bom", "browser_failure", "performance_defect", "accessibility_issue", "business_rule_defect"}
    assert expected <= {p.name for p in auto.iterdir() if p.is_dir()}
    deps = inventory_dependencies(auto / "nested_requirements")
    assert {"requests", "urllib3", "rich", "pytest"} <= {d.name for d in deps.dependencies}
    assert deps.constraints == ["constraints.txt"]
    assert not deps.cycles
    # BOM fixture is actually encoded with EF BB BF.
    bom = auto / "utf8_bom" / "legacy.py"
    assert bom.read_bytes().startswith(b"\xef\xbb\xbf")
    # Pure static defect fixtures are discovered by real codebase indexing and test planning.
    for name, need_id in (("browser_failure", "browser:journey"), ("performance_defect", "performance:query-count"), ("accessibility_issue", "browser:a11y")):
        root = auto / name
        idx = CodebaseIndex(root, state_dir=tmp_path / f"index-{name}")
        idx.build(force=True)
        plan = TestPlanner().plan(idx)
        assert any(need.id == need_id for need in plan.needs), f"{name} should plan {need_id}; got {[n.id for n in plan.needs]}"
    # Dependency vulnerability fixture carries explicit offline advisory evidence; it is labelled a fixture, not a real CVE.
    advisory = (auto / "dependency_vulnerability" / "advisory.json").read_text(encoding="utf-8")
    assert "LOCAL-FIXTURE-0001" in advisory and "not a real advisory" in advisory
    _ = expected


def test_adapter_conformance_fixture_native_execution_for_python_and_js(repo_root: Path, tmp_path: Path) -> None:
    """Native probes are exercised in isolated temp directories, never on fixture source."""
    from neuroforge.universal.adapters.builtins import get_builtin_adapters
    from neuroforge.universal.conformance import run_conformance

    adapters = get_builtin_adapters()
    python_report = run_conformance(adapters["python"], run_native=True)
    assert python_report.maturity.capability("native_execution").status in {"SUPPORTED", "BLOCKED"}
    js_report = run_conformance(adapters["javascript_typescript"], run_native=True)
    assert js_report.maturity.capability("native_execution").status in {"SUPPORTED", "BLOCKED"}
    assert not (repo_root / "test_conformance.py").exists()
    _ = tmp_path
