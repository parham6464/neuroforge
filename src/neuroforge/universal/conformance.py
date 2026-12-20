"""Executable adapter conformance suites for the official L1-L5 standard.

L4 and L5 are never granted from metadata alone. Native probes run only against
fresh temporary fixtures and real discovered tools; missing tools are BLOCKED.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .adapters.base import LanguageAdapter
from .adapters.builtins import get_builtin_adapters
from .maturity import AdapterMaturity, MaturityStatus, build_maturity
from .plugins import AdapterRegistry
from .registry import DEFAULT_LANGUAGE_REGISTRY

SAMPLES: dict[str, tuple[str, str]] = {
    "python": ("sample.py", "def hello(value: int) -> int:\n    return value + 1\n"),
    "javascript": ("sample.js", "export function hello(value) { return value + 1; }\n"),
    "typescript": ("sample.ts", "export function hello(value: number): number { return value + 1; }\n"),
    "dart": ("sample.dart", "int hello(int value) { return value + 1; }\n"),
    "java": ("Sample.java", "public class Sample { public static int hello(int v) { return v + 1; } }\n"),
    "kotlin": ("Sample.kt", "fun hello(value: Int): Int { return value + 1 }\n"),
    "c": ("sample.c", "int hello(int value) { return value + 1; }\n"),
    "cpp": ("sample.cpp", "int hello(int value) { return value + 1; }\n"),
    "objective-c": ("sample.m", "#import <Foundation/Foundation.h>\n@interface Greeter : NSObject\n@end\n@implementation Greeter\n@end\n"),
    "csharp": ("Sample.cs", "public class Sample { public static int Hello(int v) { return v + 1; } }\n"),
    "fsharp": ("Sample.fs", "module Sample\nlet hello value = value + 1\n"),
    "go": ("sample.go", "package sample\nfunc Hello(value int) int { return value + 1 }\n"),
    "rust": ("sample.rs", "pub fn hello(value: i32) -> i32 { value + 1 }\n"),
    "php": ("sample.php", "<?php\nfunction hello(int $value): int { return $value + 1; }\n"),
    "ruby": ("sample.rb", "def hello(value)\n  value + 1\nend\n"),
    "swift": ("Sample.swift", "func hello(_ value: Int) -> Int { return value + 1 }\n"),
    "sql": ("sample.sql", "-- sample query\nSELECT 1 AS value;\n"),
    "plsql": ("sample.plsql", "SELECT 1 FROM dual;\n"),
    "tsql": ("sample.tsql", "SELECT 1 AS value;\n"),
    "plpgsql": ("sample.pgsql", "SELECT 1 AS value;\n"),
    "solidity": ("Sample.sol", "contract Greeter {\n    function hello(uint v) public pure returns (uint) { return v + 1; }\n}\n"),
    "vyper": ("sample.vy", "@external\ndef hello() -> uint256:\n    return 1\n"),
    "move": ("sample.move", "module 0x1::hello { public fun value(): u64 { 1 } }\n"),
    "cairo": ("sample.cairo", "fn hello() -> felt252 { 1 }\n"),
    "gdscript": ("sample.gd", "extends Node\nfunc hello(value: int) -> int:\n    return value + 1\n"),
    "bash": ("sample.sh", "#!/usr/bin/env bash\nhello() { echo hi; }\n"),
    "powershell": ("sample.ps1", "function Get-Hello { return 1 }\n"),
}


@dataclass
class ConformanceCheck:
    adapter_id: str
    capability: str
    target_level: int
    name: str
    status: str
    declared: bool
    evidence: list[str] = field(default_factory=list)
    toolchain_version: str | None = None
    tested_version: str | None = None
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ConformanceReport:
    adapter_id: str
    maturity: AdapterMaturity
    checks: list[ConformanceCheck] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"adapter_id": self.adapter_id, "maturity": self.maturity.to_dict(), "checks": [c.to_dict() for c in self.checks]}


def _version_from_command(command: list[str]) -> str | None:
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=10, encoding="utf-8", errors="replace", shell=False)
        text = (completed.stdout or "") + "\n" + (completed.stderr or "")
        first = next((line.strip() for line in text.splitlines() if line.strip()), "")
        return first[:160] or None
    except (OSError, subprocess.SubprocessError):
        return None


def _package_version(name: str) -> str | None:
    try:
        from importlib import metadata

        return metadata.version(name)
    except Exception:
        return None


def _run_probe(command: list[str], cwd: Path, *, env: dict[str, str] | None = None, timeout: int = 60) -> tuple[bool, str]:
    merged = os.environ.copy()
    merged.setdefault("PYTHONIOENCODING", "utf-8")
    if env:
        merged.update(env)
    try:
        completed = subprocess.run(command, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=merged, shell=False)
        text = ((completed.stdout or "") + "\n" + (completed.stderr or "")).strip().replace("\n", " ")[:240]
        return completed.returncode == 0, text
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _native_probe(adapter_id: str, root: Path) -> tuple[str, list[str], str | None, str | None, str]:
    """Return status, evidence, toolchain_version, tested_version, note for an actual native run."""
    if adapter_id == "python":
        pytest_version = _package_version("pytest")
        if pytest_version is None:
            return MaturityStatus.BLOCKED, ["pytest module not available in this interpreter"], None, None, "install project test dependencies in an isolated environment"
        (root / "test_conformance.py").write_text("def test_native_conformance():\n    assert 1 + 1 == 2\n", encoding="utf-8")
        ok, text = _run_probe([sys.executable, "-m", "pytest", "-q", "--disable-warnings", "test_conformance.py"], root)
        status = MaturityStatus.SUPPORTED if ok else MaturityStatus.PARTIAL
        return status, [f"executed: python -m pytest on isolated fixture (exit={'0' if ok else 'non-zero'})", text], f"Python {sys.version.split()[0]}", f"pytest {pytest_version}", "real subprocess; no project source modified"
    if adapter_id == "javascript_typescript":
        node = shutil.which("node")
        if not node:
            return MaturityStatus.BLOCKED, ["node executable not found"], None, None, "Node.js runtime required for native execution"
        (root / "test_conformance.mjs").write_text("import test from 'node:test';\nimport assert from 'node:assert/strict';\ntest('native conformance', () => assert.equal(1 + 1, 2));\n", encoding="utf-8")
        ok, text = _run_probe([node, "--test", "test_conformance.mjs"], root)
        version = _version_from_command([node, "--version"])
        return (MaturityStatus.SUPPORTED if ok else MaturityStatus.PARTIAL), [f"executed: node --test on isolated fixture (exit={'0' if ok else 'non-zero'})", text], version, f"node {version}" if version else None, "real subprocess; no package install"
    if adapter_id == "go":
        go = shutil.which("go")
        if not go:
            return MaturityStatus.BLOCKED, ["go executable not found"], None, None, "Go toolchain required"
        (root / "go.mod").write_text("module conformance\n\ngo 1.20\n", encoding="utf-8")
        (root / "sample_test.go").write_text("package conformance\n\nimport \"testing\"\n\nfunc TestNative(t *testing.T) { if 1+1 != 2 { t.Fatal(\"bad arithmetic\") } }\n", encoding="utf-8")
        ok, text = _run_probe([go, "test", "./..."], root, env={"GOCACHE": str(root / ".gocache"), "GOPATH": str(root / ".gopath")}, timeout=90)
        version = _version_from_command([go, "version"])
        return (MaturityStatus.SUPPORTED if ok else MaturityStatus.PARTIAL), [f"executed: go test ./... on isolated fixture (exit={'0' if ok else 'non-zero'})", text], version, f"go {version}" if version else None, "real subprocess; no network modules"
    if adapter_id == "dart":
        dart = shutil.which("dart")
        if not dart:
            return MaturityStatus.BLOCKED, ["dart executable not found"], None, None, "Dart/Flutter SDK required"
        (root / "sample.dart").write_text("int hello(int value) { return value + 1; }\n", encoding="utf-8")
        ok, text = _run_probe([dart, "analyze", "sample.dart"], root, timeout=90)
        version = _version_from_command([dart, "--version"])
        return (MaturityStatus.SUPPORTED if ok else MaturityStatus.PARTIAL), [f"executed: dart analyze on isolated fixture (exit={'0' if ok else 'non-zero'})", text], version, version, "real static analysis, not a package test"
    if adapter_id == "c_cpp":
        compiler = shutil.which("gcc") or shutil.which("clang")
        if not compiler:
            return MaturityStatus.BLOCKED, ["gcc/clang not found"], None, None, "C compiler required"
        (root / "sample.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        exe = root / ("sample.exe" if os.name == "nt" else "sample")
        compile_ok, compile_text = _run_probe([compiler, "sample.c", "-o", str(exe)], root)
        if not compile_ok:
            return MaturityStatus.PARTIAL, ["compile probe failed", compile_text], None, _version_from_command([compiler, "--version"]), "native compiler ran but the probe failed"
        run_ok, run_text = _run_probe([str(exe)], root)
        version = _version_from_command([compiler, "--version"])
        return (MaturityStatus.SUPPORTED if run_ok else MaturityStatus.PARTIAL), ["compiled and executed isolated C probe"], version, version, run_text
    # Other ecosystems: truthfully report availability without pretending execution happened.
    adapter = get_builtin_adapters().get(adapter_id)
    tools = adapter.capabilities.tools if adapter else []
    available = []
    for token in tools:
        exe = token.split()[0]
        if shutil.which(exe):
            available.append(exe)
    if not available:
        return MaturityStatus.BLOCKED, [f"none of the native tools are on PATH: {', '.join(tools[:8])}"], None, None, "native toolchain not available in this environment"
    return MaturityStatus.NOT_RUN, [f"native tools found: {', '.join(available[:8])}; no isolated execution probe is registered for this adapter"], None, None, "tool presence is not execution evidence"


def _python_repair_probe(root: Path) -> tuple[str, list[str], str]:
    try:
        from ..repair.conformance import run_python_autonomous_probe
    except Exception as exc:  # repair layer not available yet
        return MaturityStatus.NOT_RUN, [f"repair conformance probe unavailable: {type(exc).__name__}"], "autonomous repair probe not executed"
    try:
        result = run_python_autonomous_probe(root)
    except Exception as exc:
        return MaturityStatus.PARTIAL, [f"repair probe error: {type(exc).__name__}: {exc}"], "repair probe failed unexpectedly"
    return str(result.get("status", MaturityStatus.PARTIAL)), list(result.get("evidence", [])), str(result.get("note", ""))


def run_conformance(adapter: LanguageAdapter, *, run_native: bool = False, run_repairs: bool = False) -> ConformanceReport:
    """Execute conformance checks in isolation; no repository source is modified."""
    checks: list[ConformanceCheck] = []
    adapter_id = adapter.metadata.id
    languages = list(adapter.metadata.languages)
    # L1: every declared language must be recognized from content/path when a sample exists.
    l1_failures: list[str] = []
    l1_evidence: list[str] = []
    for language in languages:
        sample = SAMPLES.get(language)
        if not sample:
            l1_failures.append(f"no conformance sample registered for {language}")
            continue
        path, text = sample
        detected = DEFAULT_LANGUAGE_REGISTRY.detect(path, text)
        if detected != language:
            l1_failures.append(f"{path}: expected {language}, detected {detected}")
        else:
            l1_evidence.append(f"{path} -> {language}")
    checks.append(
        ConformanceCheck(
            adapter_id,
            "recognition",
            1,
            "detect declared language/file type from representative fixture",
            MaturityStatus.SUPPORTED if not l1_failures else (MaturityStatus.PARTIAL if l1_evidence else MaturityStatus.NOT_SUPPORTED),
            True,
            l1_evidence + l1_failures,
            note="; ".join(l1_failures),
        )
    )
    # L2: parse every declared language sample and inspect structural result.
    if adapter.capabilities.parse:
        failures: list[str] = []
        evidence: list[str] = []
        parses_any = False
        for language in languages:
            sample = SAMPLES.get(language)
            if not sample:
                failures.append(f"no parsing sample for {language}")
                continue
            path, text = sample
            try:
                parsed = adapter.parse_source(text, path)
                parses_any = True
                symbols = list(getattr(parsed, "symbols", []) or [])
                error = getattr(parsed, "parse_error", None)
                if error:
                    failures.append(f"{language}: parse_error={error}")
                elif not symbols:
                    failures.append(f"{language}: parsed with lexical coverage but no structural symbols")
                else:
                    evidence.append(f"{language}: {len(symbols)} symbol(s), locations preserved")
            except Exception as exc:
                failures.append(f"{language}: {type(exc).__name__}: {exc}")
        status = MaturityStatus.SUPPORTED if not failures else (MaturityStatus.PARTIAL if parses_any and evidence else MaturityStatus.NOT_SUPPORTED)
        checks.append(ConformanceCheck(adapter_id, "parsing", 2, "parse representative fixtures and inspect structural symbols", status, True, evidence + failures, note="; ".join(failures)))
    else:
        checks.append(ConformanceCheck(adapter_id, "parsing", 2, "parse representative fixtures", MaturityStatus.NOT_SUPPORTED, False, ["adapter does not declare parsing"]))

    # L3: semantic + index evidence on samples.
    if adapter.capabilities.semantic and adapter.capabilities.index:
        evidence: list[str] = []
        failures: list[str] = []
        for language in languages:
            sample = SAMPLES.get(language)
            if not sample:
                failures.append(f"no semantic sample for {language}")
                continue
            path, text = sample
            try:
                symbols = adapter.index_symbols(text, path)
                if symbols:
                    evidence.append(f"{language}: indexed {len(symbols)} symbol(s) with source line(s)")
                else:
                    failures.append(f"{language}: no indexed symbols")
            except Exception as exc:
                failures.append(f"{language}: {type(exc).__name__}: {exc}")
        checks.append(
            ConformanceCheck(
                adapter_id,
                "semantic",
                3,
                "index symbols and structural relationships",
                MaturityStatus.SUPPORTED if not failures else (MaturityStatus.PARTIAL if evidence else MaturityStatus.NOT_SUPPORTED),
                True,
                evidence + failures,
                note="; ".join(failures),
            )
        )
    else:
        checks.append(ConformanceCheck(adapter_id, "semantic", 3, "index symbols and structural relationships", MaturityStatus.NOT_SUPPORTED, False, ["semantic analysis not declared; conservative lexical coverage only"]))

    # L4: only actual subprocess evidence earns SUPPORTED.
    declared_native = bool(adapter.capabilities.native_build or adapter.capabilities.native_tests)
    if declared_native:
        if run_native:
            with tempfile.TemporaryDirectory(prefix=f"nf-conformance-{adapter_id}-") as temp:
                status, evidence, tool_ver, tested_ver, note = _native_probe(adapter_id, Path(temp))
        else:
            status, evidence, tool_ver, tested_ver, note = MaturityStatus.NOT_RUN, ["native conformance not executed (run_native=false)"], None, None, "execution evidence is required for L4"
        checks.append(ConformanceCheck(adapter_id, "native_execution", 4, "execute native tool against isolated fixture", status, True, evidence, tool_ver, tested_ver, note))
    else:
        checks.append(ConformanceCheck(adapter_id, "native_execution", 4, "execute native tool against isolated fixture", MaturityStatus.NOT_SUPPORTED, False, ["adapter does not declare native build/test execution"]))

    # L5: autonomous engineering only with a real repair probe.
    if adapter.capabilities.repair_categories:
        if run_repairs and adapter_id == "python":
            with tempfile.TemporaryDirectory(prefix="nf-repair-conformance-") as temp:
                status, evidence, note = _python_repair_probe(Path(temp))
        else:
            status, evidence, note = MaturityStatus.NOT_RUN, ["autonomous repair conformance was not executed; declared repair categories are not a claim"], "run_repairs=true with a supported probe"
        checks.append(ConformanceCheck(adapter_id, "autonomous_engineering", 5, "discover, repair, regress and verify an isolated defect", status, True, evidence, note=note))
    else:
        checks.append(ConformanceCheck(adapter_id, "autonomous_engineering", 5, "discover, repair, regress and verify an isolated defect", MaturityStatus.NOT_SUPPORTED, False, ["no repair provider declared for this adapter"]))

    maturity = build_maturity(adapter_id, [c.to_dict() for c in checks], declared_version=adapter.metadata.version, display_name=adapter.metadata.display_name)
    return ConformanceReport(adapter_id=adapter_id, maturity=maturity, checks=checks)


def run_registry_conformance(registry: AdapterRegistry | None = None, *, run_native: bool = False, run_repairs: bool = False) -> list[ConformanceReport]:
    registry = registry or AdapterRegistry(builtins=True)
    return [run_conformance(adapter, run_native=run_native, run_repairs=run_repairs) for adapter in registry.all()]


__all__ = ["ConformanceCheck", "ConformanceReport", "SAMPLES", "run_conformance", "run_registry_conformance"]
