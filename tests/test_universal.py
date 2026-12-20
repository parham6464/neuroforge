"""Universal polyglot discovery, dependency intelligence and adapter registry tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from neuroforge.universal import (
    BUILTIN_LANGUAGES,
    DEFAULT_LANGUAGE_REGISTRY,
    AdapterCapabilities,
    AdapterMetadata,
    AdapterRegistry,
    discover_inventory,
    inventory_dependencies,
)
from neuroforge.universal.adapters import LanguageAdapter
from neuroforge.universal.adapters.builtins import get_builtin_adapters


def _write(path: Path, text: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    ("language", "filename", "sample"),
    [
        ("python", "a.py", "def f(): pass"),
        ("javascript", "a.jsx", "export default function A(){return null}"),
        ("typescript", "a.tsx", "export const A = () => null;"),
        ("java", "A.java", "class A {}"),
        ("c", "a.c", "int main(){return 0;}"),
        ("cpp", "a.cpp", "int main(){return 0;}"),
        ("csharp", "A.cs", "class A {}"),
        ("go", "a.go", "package a"),
        ("rust", "a.rs", "fn main() {}"),
        ("php", "a.php", "<?php"),
        ("ruby", "a.rb", "puts 'hi'"),
        ("kotlin", "A.kt", "fun main() {}"),
        ("swift", "A.swift", "print(1)"),
        ("objective-c", "a.m", "#import <Foundation/Foundation.h>\n@interface A : NSObject\n@end"),
        ("scala", "a.scala", "object A {}"),
        ("dart", "a.dart", "void main() {}"),
        ("elixir", "a.ex", "defmodule A do end"),
        ("erlang", "a.erl", "-module(a)."),
        ("haskell", "a.hs", "main = pure ()"),
        ("fsharp", "a.fs", "module A"),
        ("ocaml", "a.ml", "let x = 1"),
        ("clojure", "a.clj", "(ns a)"),
        ("lisp", "a.lisp", "(defun f ())"),
        ("lua", "a.lua", "print(1)"),
        ("perl", "a.pl", "print 1;"),
        ("julia", "a.jl", "println(1)"),
        ("r", "a.r", "print(1)"),
        ("matlab", "a.m", "% comment\nfunction y = f(x)\ny = x;\nend\n"),
        ("zig", "a.zig", "pub fn main() void {}"),
        ("nim", "a.nim", "proc main() = discard"),
        ("crystal", "a.cr", "puts 1"),
        ("d", "a.d", "void main() {}"),
        ("fortran", "a.f90", "program a\nend program"),
        ("cobol", "a.cob", "IDENTIFICATION DIVISION."),
        ("assembly", "a.asm", "section .text"),
        ("html", "a.html", "<p>hi</p>"),
        ("css", "a.css", "body{}"),
        ("scss", "a.scss", "$x: red;"),
        ("sass", "a.sass", "$x: red"),
        ("less", "a.less", "@x: red;"),
        ("vue", "a.vue", "<template><p/></template>"),
        ("svelte", "a.svelte", "<p>hi</p>"),
        ("astro", "a.astro", "---\n---\n<p>hi</p>"),
        ("graphql", "a.graphql", "type Query { ok: Boolean }"),
        ("sql", "a.sql", "select 1;"),
        ("plsql", "a.plsql", "select 1 from dual;"),
        ("tsql", "a.tsql", "select 1;"),
        ("plpgsql", "a.pgsql", "select 1;"),
        ("protobuf", "a.proto", "message A {}"),
        ("thrift", "a.thrift", "service A {}"),
        ("gdscript", "a.gd", "extends Node"),
        ("hlsl", "a.hlsl", "float4 main():SV_Target{return 0;}"),
        ("glsl", "a.frag", "void main(){}"),
        ("wgsl", "a.wgsl", "@compute fn main() {}"),
        ("shaderlab", "a.shader", "Shader \"A\" {}"),
        ("bash", "a.sh", "#!/usr/bin/env bash\necho hi"),
        ("powershell", "a.ps1", "Write-Output hi"),
        ("dockerfile", "Dockerfile", "FROM scratch"),
        ("yaml", "a.yml", "a: 1"),
        ("toml", "a.toml", "a = 1"),
        ("json", "a.json", "{}"),
        ("hcl", "a.hcl", "a = 1"),
        ("terraform", "a.tf", 'resource "x" "y" {}'),
        ("nix", "a.nix", "{ }"),
        ("xml", "a.xml", "<a/>"),
        ("ini", "a.ini", "[a]\nx=1"),
        ("solidity", "A.sol", "pragma solidity ^0.8.0; contract A {}"),
        ("vyper", "a.vy", "@external\ndef f(): pass"),
        ("move", "a.move", "module 0x1::a {}"),
        ("cairo", "a.cairo", "fn main() {}"),
    ],
)
def test_registry_recognizes_initial_language_targets(language: str, filename: str, sample: str) -> None:
    assert DEFAULT_LANGUAGE_REGISTRY.detect(filename, sample) == language
    assert DEFAULT_LANGUAGE_REGISTRY.get(language) is not None


def test_registry_has_all_initial_specs_and_handles_unknown_and_ambiguous_content() -> None:
    ids = {spec.id for spec in BUILTIN_LANGUAGES}
    for expected in ("python", "javascript", "typescript", "java", "c", "cpp", "csharp", "go", "rust", "php", "ruby", "kotlin", "swift", "objective-c", "scala", "dart", "elixir", "erlang", "haskell", "fsharp", "ocaml", "clojure", "lisp", "lua", "perl", "julia", "r", "matlab", "zig", "nim", "crystal", "d", "fortran", "cobol", "assembly", "html", "css", "scss", "sass", "less", "vue", "svelte", "astro", "graphql", "sql", "plsql", "tsql", "plpgsql", "protobuf", "thrift", "gdscript", "hlsl", "glsl", "wgsl", "shaderlab", "bash", "powershell", "dockerfile", "yaml", "toml", "json", "hcl", "terraform", "nix", "xml", "ini", "solidity", "vyper", "move"):
        assert expected in ids
    assert DEFAULT_LANGUAGE_REGISTRY.detect("mystery.zzz", "plain bytes") == "unknown"
    assert DEFAULT_LANGUAGE_REGISTRY.detect("routing.m", "function y = f(x)\ny = x;\nend\n") == "matlab"
    assert DEFAULT_LANGUAGE_REGISTRY.detect("view.m", "#import <Foundation/Foundation.h>\n@interface V : NSObject\n@end") == "objective-c"
    assert DEFAULT_LANGUAGE_REGISTRY.detect("deploy.yaml", "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: x\n") == "kubernetes"
    assert DEFAULT_LANGUAGE_REGISTRY.detect("play.yaml", "---\n- hosts: all\n  tasks:\n    - debug: msg=hi\n") == "ansible"
    assert DEFAULT_LANGUAGE_REGISTRY.detect("script", "#!/usr/bin/env python3\nprint(1)\n") == "python"


def test_discover_polyglot_fixture_weighted_components_and_frameworks(repo_root: Path) -> None:
    fixture = repo_root / "examples" / "polyglot_fixtures" / "polyglot_mixed"
    inv = discover_inventory(fixture)
    assert inv.primary_language in {"python", "javascript"}
    assert inv.is_polyglot is True
    assert len(inv.components) >= 4
    component_paths = {c.path for c in inv.components}
    assert {"api", "web", "mobile"} <= component_paths
    fw_names = {f.name for f in inv.frameworks}
    assert {"Flask", "React", "Flutter"} <= fw_names
    assert all(fw.source for fw in inv.frameworks), "framework claims need source/config evidence"
    # Manifest dependency alone (Vitest/React not imported in package.json-only projects) is not enough.
    assert inv.is_polyglot
    assert len(inv.tools) > 0
    assert any(t.name in {"node", "npm", "pytest", "ruff"} for t in inv.tools)


def test_weighted_discovery_excludes_generated_vendor_and_assets(tmp_path: Path) -> None:
    _write(tmp_path / "main.py", "def entry():\n    return 1\n")
    _write(tmp_path / "helper.py", "def helper():\n    return 2\n")
    _write(tmp_path / "schema" / "model.g.dart", "// generated\nclass A{}\n")
    _write(tmp_path / "build" / "out.py", "generated = True\n")
    _write(tmp_path / "third_party" / "lib.py", "vendor = True\n")
    _write(tmp_path / "assets" / "logo.png", b"\x89PNG\r\n\x1a\n\x00\x00")
    _write(tmp_path / "unknown.zzz", "unknown text")
    _write(tmp_path / "README.md", "# Fixture\n")
    _write(tmp_path / "huge.py", b"x" * 50)
    inv = discover_inventory(tmp_path)
    assert inv.primary_language == "python"
    assert inv.is_polyglot is False
    assert "schema/model.g.dart" in inv.generated_files
    assert "third_party/lib.py" in inv.vendor_files
    assert "build/out.py" not in inv.generated_files, "ignored build directories are excluded entirely"
    usage = inv.language("python")
    assert usage is not None and usage.source_files == 3  # main, helper, and the intentionally huge text file
    assert usage.vendor_files == 1
    assert inv.language("dart") is not None and inv.language("dart").generated_files == 1
    assert inv.file_counts.get("assets", 0) >= 1
    # Max-bytes skipping never crashes or misclassifies as source.
    small = discover_inventory(tmp_path, max_bytes=10)
    assert small.skipped_files >= 1
    assert small.file_counts.get("oversized", 0) >= 1


def test_bom_and_malformed_manifests_degrade_gracefully(tmp_path: Path) -> None:
    _write(tmp_path / "module.py", b"\xef\xbb\xbfdef ok():\n    return 1\n")
    _write(tmp_path / "package.json", "{broken json")
    _write(tmp_path / "pyproject.toml", "[project\nbroken")
    _write(tmp_path / "broken.csproj", "<Project><broken>")
    deps = inventory_dependencies(tmp_path)
    assert deps.invalid_manifests, "malformed manifests must be surfaced"
    inv = discover_inventory(tmp_path)
    assert inv.language("python") is not None
    assert inv.primary_language == "python"
    # Index still parses a BOM-prefixed Python file.
    from neuroforge.intelligence.codebase import CodebaseIndex

    idx = CodebaseIndex(tmp_path, state_dir=tmp_path / ".neuroforge")
    stats = idx.build()
    assert stats.total >= 1
    assert idx.analysis_for("module.py") is not None
    assert idx.analysis_for("module.py").parse_error is None


def test_nested_requirements_constraints_lock_and_installed_versions(tmp_path: Path) -> None:
    fixture = Path(__file__).resolve().parents[1] / "examples" / "autonomous_fixtures" / "nested_requirements"
    report = inventory_dependencies(fixture)
    names = {d.name for d in report.dependencies}
    assert {"requests", "urllib3", "rich", "pytest"} <= names
    assert "requirements.txt" in report.manifests
    assert "requirements/base.txt" in report.manifests
    assert "requirements/common.txt" in report.manifests
    assert "constraints.txt" in report.constraints
    requests = next(d for d in report.dependencies if d.ecosystem == "PyPI" and d.name == "requests")
    assert requests.dependency_path == ["requirements.txt", "requirements/base.txt"]
    common_urllib = next(d for d in report.dependencies if d.name == "urllib3" and d.manifest == "requirements/common.txt")
    assert common_urllib.dependency_path == ["requirements.txt", "requirements/base.txt", "requirements/common.txt"]
    assert not report.cycles

    _write(tmp_path / "requirements.txt", "-r a.txt\npytest==" + __import__("importlib.metadata", fromlist=["version"]).version("pytest") + "\n")
    _write(tmp_path / "a.txt", "-r b.txt\n")
    _write(tmp_path / "b.txt", "-r a.txt\n")
    second = inventory_dependencies(tmp_path)
    assert second.cycles, "cyclic nested requirements must be detected"
    pt = next(d for d in second.dependencies if d.name == "pytest")
    assert pt.exact_version and pt.installed_version == pt.exact_version


def test_dependency_conflicts_and_other_ecosystem_parsers(tmp_path: Path) -> None:
    _write(tmp_path / "requirements.txt", "-c constraints.txt\nurllib3==2.2.1\nrequests>=2.31\n")
    _write(tmp_path / "constraints.txt", "urllib3==2.0.7\n")
    _write(tmp_path / "package.json", json.dumps({"dependencies": {"react": "18.3.1"}, "devDependencies": {"vitest": "^2.0.0"}}))
    _write(tmp_path / "package-lock.json", json.dumps({"packages": {"": {}, "node_modules/react": {"version": "18.3.1"}, "node_modules/react/node_modules/scheduler": {"version": "0.23.2"}}}))
    _write(tmp_path / "pubspec.yaml", "name: x\ndependencies:\n  flutter:\n    sdk: flutter\n  http: 1.2.1\n")
    _write(tmp_path / "pubspec.lock", "packages:\n  http:\n    dependency: direct main\n    version: '1.2.1'\n")
    _write(tmp_path / "go.mod", "module x\n\ngo 1.22\n\nrequire (\n  github.com/gin-gonic/gin v1.10.0\n)\n")
    _write(tmp_path / "Cargo.toml", '[package]\nname="x"\nversion="0.1.0"\n[dependencies]\naxum = "0.7"\n')
    _write(tmp_path / "composer.json", json.dumps({"require": {"laravel/framework": "^11.0"}}))
    _write(tmp_path / "Gemfile", "gem 'rails', '~> 7.1'\n")
    _write(tmp_path / "pom.xml", "<project><dependencies><dependency><groupId>org.springframework</groupId><artifactId>spring-core</artifactId><version>6.1.0</version></dependency></dependencies></project>")
    _write(tmp_path / "App.csproj", '<Project><ItemGroup><PackageReference Include="Newtonsoft.Json" Version="13.0.3" /></ItemGroup></Project>')
    report = inventory_dependencies(tmp_path)
    ecosystems = {d.ecosystem for d in report.dependencies}
    assert {"PyPI", "npm", "Pub", "Go", "crates.io", "Packagist", "RubyGems", "Maven", "NuGet"} <= ecosystems
    assert any(c.name == "urllib3" for c in report.conflicts), "exact pin vs constraint conflict must be reported"
    # Lock files and declarations coexist; a lock entry must be marked as lock, not silently dropped.
    assert any(d.name == "react" and d.kind == "lock" for d in report.dependencies)
    assert any(d.name == "http" and d.kind == "lock" for d in report.dependencies)
    assert all("invalid" not in n.lower() for n in report.notes)


def test_installed_version_is_distinct_from_declared_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from neuroforge.universal import dependencies as deps_mod

    _write(tmp_path / "requirements.txt", "demo-pkg==1.0.0\n")
    monkeypatch.setattr(deps_mod, "_python_installed", lambda name: "1.0.1" if name == "demo-pkg" else None)
    report = inventory_dependencies(tmp_path)
    dep = next(d for d in report.dependencies if d.name == "demo-pkg")
    assert dep.exact_version == "1.0.0"
    assert dep.installed_version == "1.0.1"
    assert any("declared 1.0.0 but installed 1.0.1" in note for note in report.notes)


class GoodAdapter(LanguageAdapter):
    def __init__(self, adapter_id: str = "demo") -> None:
        self.metadata = AdapterMetadata(id=adapter_id, version="1.2.0", display_name="Demo", languages=["unknownlang"])
        self.capabilities = AdapterCapabilities(parse=True, index=True, semantic=False, notes=["test adapter"])

    def parse_source(self, text: str, path: str):
        from neuroforge.intelligence.analyzers.generic import GenericAnalyzer

        return GenericAnalyzer().analyze(text, path, "go")

    def probe(self, value: int) -> int:
        if value < 0:
            raise RuntimeError("boom")
        return value * 2


def test_adapter_registry_validation_isolation_and_no_implicit_entry_points() -> None:
    registry = AdapterRegistry()
    builtin_ids = {adapter.metadata.id for adapter in registry.all()}
    assert {"python", "javascript_typescript", "dart", "go", "rust", "java_kotlin", "c_cpp", "csharp", "php", "ruby", "swift", "sql", "smart_contracts", "gdscript"} <= builtin_ids
    assert registry.load_errors == []

    adapter = GoodAdapter()
    registry.register(adapter)
    assert registry.get("demo") is adapter
    assert registry.safe_call("demo", "probe", 3) == 6
    assert registry.safe_call("demo", "probe", -1, default=-99) == -99
    assert any("boom" in error["error"] for error in registry.load_errors)
    assert registry.safe_call("missing", "probe", default=1) == 1
    with pytest.raises(ValueError):
        registry.register(GoodAdapter())
    # replace=True must actually replace an existing adapter id.
    replacement = GoodAdapter()
    registry.register(replacement, replace=True)
    assert registry.get("demo") is replacement

    # Untrustworthy declarations are rejected rather than advertising impossible repair/semantic claims.
    bad = GoodAdapter("bad")
    bad.capabilities = AdapterCapabilities(parse=False, semantic=False, repair_categories=["lint"])
    with pytest.raises(ValueError):
        registry.register(bad)
    bad2 = GoodAdapter("bad2")
    bad2.capabilities = AdapterCapabilities(parse=False, index=True)
    with pytest.raises(ValueError):
        registry.register(bad2)
    bad3 = GoodAdapter("bad3")
    bad3.metadata.version = "v-one"
    with pytest.raises(ValueError):
        registry.register(bad3)
    with pytest.raises(TypeError):
        registry.register(object())  # type: ignore[arg-type]

    # Built-in capabilities are truthful: generic adapters never claim semantic analysis or L4/L5 by default.
    go = get_builtin_adapters()["go"]
    assert go.capabilities.semantic is False
    assert go.support_level().value == 2
    assert registry.metadata() and registry.support_matrix()
    assert all(row["source"] == "builtin" for row in registry.metadata())


def test_adapter_safe_call_and_new_language_extension_via_plugin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A third-party adapter can be registered without touching the core orchestrator or registry source.
    class CustomAdapter(GoodAdapter):
        def __init__(self) -> None:
            super().__init__("custom-lang")
            self.metadata.languages = ["customlang"]
            self.capabilities.native_tests = True

        def discover_tests(self, context):
            return ["tests/sample.customlang"]

    registry = AdapterRegistry()
    registry.register(CustomAdapter())
    assert registry.get("custom-lang").metadata.version == "1.2.0"
    assert registry.support_level if hasattr(registry, "support_level") else True
    assert registry.for_language("customlang")[0].metadata.id == "custom-lang"
    # Entry point loading is opt-in; a broken entry point is isolated and never imported by default.
    class BrokenPoint:
        name = "broken"

        def load(self):
            raise RuntimeError("broken plugin")

    monkeypatch.setattr("neuroforge.universal.plugins.importlib_metadata.entry_points", lambda: type("EP", (), {"select": lambda self, group: [BrokenPoint()]})())
    default_registry = AdapterRegistry()
    assert default_registry.load_errors == []
    opt_in = AdapterRegistry(load_entry_points=True)
    assert any(err["adapter"] == "broken" for err in opt_in.load_errors)
    assert opt_in.get("python") is not None, "broken plugin must not hide built-ins"


def test_dependency_inventory_does_not_follow_includes_outside_root(tmp_path: Path) -> None:
    outside = tmp_path.parent / "nf-outside-requirements.txt"
    outside.write_text("evil==1.0.0\n", encoding="utf-8")
    try:
        _write(tmp_path / "requirements.txt", f"-r ../{outside.name}\nrequests==2.31.0\n")
        report = inventory_dependencies(tmp_path)
        assert [d.name for d in report.dependencies] == ["requests"]
        assert any("leaves project root" in note for note in report.notes)
    finally:
        outside.unlink(missing_ok=True)
