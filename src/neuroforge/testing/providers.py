"""Technology-aware dynamic Quality Gate.

Checks are discovered from actual manifests, scripts and available native tools.
No tool is auto-installed. A required check that cannot run blocks a PASS verdict.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import Evidence, TestStatus
from ..core.permissions import PermissionManager
from ..universal.discovery import discover_inventory
from ..universal.models import TechnologyInventory
from ..workspace import IGNORED_DIRS
from .runner import CommandTestRunner


@dataclass
class CheckSpec:
    id: str
    name: str
    ecosystem: str
    kind: str  # tests | lint | format | typecheck | build | framework | security | dependency_audit | custom
    command: list[str]
    cwd: str = "."
    required: bool = True
    depends_on: list[str] = field(default_factory=list)
    timeout: int = 300
    retries: int = 0
    role: str = "test"  # test | lint | build | security | audit
    source: str = "manifest"
    unavailable_reason: str = ""
    requires_network: bool = False
    env: dict[str, str] = field(default_factory=dict)
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CheckResult:
    id: str
    name: str
    ecosystem: str
    kind: str
    required: bool
    status: str  # TestStatus value
    actual: str
    expected: str = "exit code 0 with real execution evidence"
    command: list[str] = field(default_factory=list)
    cwd: str = "."
    attempts: int = 0
    duration_ms: int = 0
    classification: str = "not_run"
    recommendation: str = ""
    output_excerpt: str = ""
    evidence: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class QualityPlan:
    root: str
    checks: list[CheckSpec] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    inventory_summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"root": self.root, "checks": [c.to_dict() for c in self.checks], "notes": list(self.notes), "inventory_summary": dict(self.inventory_summary)}


@dataclass
class DynamicGateReport:
    verdict: str  # PASS | FAIL | BLOCKED | INCOMPLETE
    summary: str
    checks: list[CheckResult] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    duration_ms: int = 0
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for check in self.checks:
            counts[check.status] = counts.get(check.status, 0) + 1
        return {
            "verdict": self.verdict,
            "status": self.verdict,
            "summary": self.summary,
            "counts": counts,
            "checks": [c.to_dict() for c in self.checks],
            "evidence": [e.to_dict() for e in self.evidence],
            "duration_ms": self.duration_ms,
            "notes": list(self.notes),
        }

    def to_markdown(self) -> str:
        lines = ["## Dynamic Quality Gate — " + self.verdict, "", self.summary, "", "| Check | Required | Status | Classification | Evidence |", "|---|---|---|---|---|"]
        for check in self.checks:
            lines.append(f"| {check.name.replace('|', '/')} | {'yes' if check.required else 'no'} | `{check.status}` | {check.classification} | {check.actual.replace('|', '/')[:180]} |")
        unmet = [c for c in self.checks if c.recommendation]
        if unmet:
            lines += ["", "### Repair recommendations"]
            lines += [f"- **{c.name}:** {c.recommendation}" for c in unmet]
        return "\n".join(lines) + "\n"


class QualityCheckProvider:
    """Provider interface: inspect a project and return native checks."""

    id: str = "base"

    def discover(self, root: Path, inventory: TechnologyInventory) -> list[CheckSpec]:
        raise NotImplementedError


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def _files(root: Path, limit: int = 8000) -> list[str]:
    result: list[str] = []
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and d not in {"node_modules", ".dart_tool", ".gradle", "target", "Pods"})
        for name in sorted(names):
            result.append((Path(current) / name).relative_to(root).as_posix())
            if len(result) >= limit:
                return result
    return result


def _tool_map(inventory: TechnologyInventory) -> dict[str, Any]:
    return {tool.name: tool for tool in inventory.tools}


def _python_tool(tools: dict[str, Any], module: str, executable: str | None = None) -> tuple[list[str], bool]:
    name = executable or module
    candidate = tools.get(name) or tools.get(module)
    if candidate is not None:
        return list(candidate.command), bool(candidate.available)
    import importlib.util

    if importlib.util.find_spec(module) is not None:
        return [sys.executable, "-m", module], True
    exe = shutil.which(name)
    return ([exe] if exe else [name]), bool(exe)


def _has_ruff_config(root: Path) -> bool:
    if any((root / name).exists() for name in ("ruff.toml", ".ruff.toml")):
        return True
    for name in ("pyproject.toml", "setup.cfg", "tox.ini"):
        path = root / name
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace") if path.is_file() else ""
        except OSError:
            continue
        if name == "pyproject.toml" and "[tool.ruff" in text:
            return True
        if name != "pyproject.toml" and re.search(r"^\[(?:tool:)?ruff", text, re.MULTILINE):
            return True
    return False


def _has_type_config(root: Path) -> tuple[bool, str]:
    for name, marker in (("pyproject.toml", "[tool.mypy"), ("mypy.ini", "["), ("pyproject.toml", "[tool.pyright"), ("pyrightconfig.json", "{")):
        path = root / name
        try:
            if path.is_file() and marker in path.read_text(encoding="utf-8-sig", errors="replace"):
                if "pyright" in marker or name == "pyrightconfig.json":
                    return True, "pyright"
                return True, "mypy"
        except OSError:
            continue
    return False, ""


class PythonDjangoProvider(QualityCheckProvider):
    id = "python"

    def discover(self, root: Path, inventory: TechnologyInventory) -> list[CheckSpec]:
        tools = _tool_map(inventory)
        files = _files(root)
        python_files = [f for f in files if f.endswith((".py", ".pyi"))]
        if not python_files:
            return []
        checks: list[CheckSpec] = []
        django_manifests = sorted(f for f in files if Path(f).name == "manage.py")
        _, django_available = _python_tool(tools, "django", "django")
        django_reason = "" if django_available else "Django package is not installed in the active Python environment"
        for manifest in django_manifests:
            cwd = str(Path(manifest).parent.as_posix())
            if cwd == ".":
                cwd = ""
            checks.append(CheckSpec(f"python:django-check:{cwd or 'root'}", "Django system check", "python", "framework", [sys.executable, Path(manifest).name if not cwd else manifest, "check"], cwd or ".", True, source=manifest, role="lint", unavailable_reason=django_reason, description="manage.py check"))
            checks.append(CheckSpec(f"python:django-migrations:{cwd or 'root'}", "Django missing migrations check", "python", "framework", [sys.executable, Path(manifest).name if not cwd else manifest, "makemigrations", "--check", "--dry-run"], cwd or ".", True, source=manifest, role="lint", unavailable_reason=django_reason, description="detect model changes without migrations"))
        test_files = [f for f in python_files if f.startswith(("tests/", "test/")) or "/tests/" in f or "/test/" in f or Path(f).name.startswith("test_") or Path(f).name.endswith("_test.py")]
        cmd, ok = _python_tool(tools, "pytest", "pytest")
        if test_files:
            checks.append(CheckSpec("python:pytest", "Python test suite (pytest)", "python", "tests", [*cmd, "-q"], ".", True, timeout=600, source=test_files[0], unavailable_reason="" if ok else "pytest module/executable is not available in this environment", role="test", description=f"{len(test_files)} test file(s) discovered"))
        cfg_ruff = _has_ruff_config(root)
        ruff_dep = any((root / name).is_file() and "ruff" in (root / name).read_text(encoding="utf-8-sig", errors="replace").lower() for name in ("pyproject.toml", "requirements-dev.txt", "requirements.txt"))
        cmd, ok = _python_tool(tools, "ruff", "ruff")
        if cfg_ruff or ruff_dep:
            checks.append(CheckSpec("python:ruff", "Python lint (ruff)", "python", "lint", [*cmd, "check", "--exclude", ".neuroforge", "."], ".", True, source="ruff config/dependency", role="lint", unavailable_reason="" if ok else "ruff module/executable is not available"))
        configured_type, type_tool = _has_type_config(root)
        if configured_type:
            cmd, ok = _python_tool(tools, type_tool, type_tool)
            checks.append(CheckSpec(f"python:{type_tool}", f"Python type check ({type_tool})", "python", "typecheck", [*cmd, "."], ".", True, source=f"{type_tool} config", role="lint", unavailable_reason="" if ok else f"{type_tool} is configured but not installed"))
        if any((root / name).is_file() for name in ("requirements.txt", "pyproject.toml", "requirements-dev.txt")):
            checks.append(CheckSpec("python:dependency-audit", "Dependency vulnerability lookup (OSV.dev)", "python", "dependency_audit", [], ".", False, role="audit", source="manifest", requires_network=True, unavailable_reason="requires explicit online OSV lookup; offline inventory is available via neuroforge deps", description="External vulnerability database check; required in production-readiness mode when network is enabled."))
        return checks


class JsTsProvider(QualityCheckProvider):
    id = "javascript_typescript"

    def discover(self, root: Path, inventory: TechnologyInventory) -> list[CheckSpec]:
        checks: list[CheckSpec] = []
        files = _files(root)
        package_files = [f for f in files if f == "package.json" or f.endswith("/package.json")]
        tools = _tool_map(inventory)
        for manifest in package_files:
            directory = Path(manifest).parent
            if directory == Path("."):
                directory = Path("")
            pkg = _read_json(root / manifest)
            if not pkg:
                continue
            scripts = pkg.get("scripts", {}) if isinstance(pkg.get("scripts"), dict) else {}
            deps: dict[str, str] = {}
            for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
                if isinstance(pkg.get(section), dict):
                    deps.update(pkg[section])
            cwd = directory.as_posix() or "."
            prefix = f"js:{cwd}"
            manager = "npm"
            for lock, candidate in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lockb", "bun"), ("bun.lock", "bun")):
                if (root / directory / lock).is_file():
                    manager = candidate
                    break
            manager_path = shutil.which(manager)
            local_node_modules = root / directory / "node_modules" / ".bin"
            base = [manager_path] if manager_path else [manager]
            for script_name, check_id, kind, required, role in (
                ("test", f"{prefix}:test", "tests", True, "test"),
                ("lint", f"{prefix}:lint", "lint", True, "lint"),
                ("typecheck", f"{prefix}:typecheck", "typecheck", True, "lint"),
                ("type-check", f"{prefix}:type-check", "typecheck", True, "lint"),
                ("build", f"{prefix}:build", "build", True, "build"),
                ("format:check", f"{prefix}:format-check", "format", True, "lint"),
            ):
                if script_name not in scripts or any(c.id == check_id for c in checks):
                    continue
                reason = ""
                if not tools.get(manager_path or manager, None) and not shutil.which(manager):
                    # _tool detection above is authoritative enough for PATH managers.
                    reason = f"{manager} executable is not available" if not manager_path else ""
                if script_name in {"format:check"} and not required:
                    continue
                checks.append(CheckSpec(check_id, f"JS/TS {script_name} ({manifest})", "javascript/typescript", kind, [*base, "run", script_name], cwd, required, source=manifest, role=role, unavailable_reason=reason, description=str(scripts.get(script_name, ""))[:200]))
            tests = [f for f in files if (f.startswith(directory.as_posix().strip(".") + "/") if directory.as_posix() not in {"", "."} else True) and (".test." in f or ".spec." in f or f.startswith("test/") or "/test/" in f or "__tests__/" in f)]
            test_script_added = any(c.id in {f"{prefix}:test"} for c in checks)
            if tests and not test_script_added:
                local_vitest = local_node_modules / ("vitest.cmd" if os.name == "nt" else "vitest")
                local_jest = local_node_modules / ("jest.cmd" if os.name == "nt" else "jest")
                if "vitest" in deps or local_vitest.exists():
                    cmd = [str(local_vitest), "run"] if local_vitest.exists() else ["npx", "--no-install", "vitest", "run"]
                    reason = "" if local_vitest.exists() or shutil.which("npx") else "vitest is not installed in node_modules"
                    checks.append(CheckSpec(f"{prefix}:vitest", "JS/TS tests (vitest)", "javascript/typescript", "tests", cmd, cwd, True, source=tests[0], role="test", unavailable_reason=reason))
                elif "jest" in deps or local_jest.exists():
                    cmd = [str(local_jest), "--ci"] if local_jest.exists() else ["npx", "--no-install", "jest", "--ci"]
                    reason = "" if local_jest.exists() or shutil.which("npx") else "jest is not installed in node_modules"
                    checks.append(CheckSpec(f"{prefix}:jest", "JS/TS tests (jest)", "javascript/typescript", "tests", cmd, cwd, True, source=tests[0], role="test", unavailable_reason=reason))
                else:
                    node_tests = [f for f in tests if f.endswith((".js", ".mjs", ".cjs"))]
                    node = shutil.which("node")
                    if node_tests and node and any("node:test" in (root / f).read_text(encoding="utf-8-sig", errors="replace")[:5000] for f in node_tests):
                        checks.append(CheckSpec(f"{prefix}:node-test", "JS tests (node:test)", "javascript/typescript", "tests", [node, "--test", *node_tests], cwd, True, source=node_tests[0], role="test"))
                    elif tests:
                        checks.append(CheckSpec(f"{prefix}:tests-unconfigured", "JS/TS test runner", "javascript/typescript", "tests", [], cwd, True, role="test", unavailable_reason="test files exist but no project-native test runner/script is configured or installed", source=tests[0]))
            if (root / directory / "tsconfig.json").is_file():
                local_tsc = local_node_modules / ("tsc.cmd" if os.name == "nt" else "tsc")
                already = any(c.kind == "typecheck" for c in checks)
                if not already:
                    if local_tsc.exists():
                        checks.append(CheckSpec(f"{prefix}:tsc", "TypeScript type check", "javascript/typescript", "typecheck", [str(local_tsc), "--noEmit"], cwd, True, source="tsconfig.json", role="lint"))
                    else:
                        checks.append(CheckSpec(f"{prefix}:tsc", "TypeScript type check", "javascript/typescript", "typecheck", ["npx", "--no-install", "tsc", "--noEmit"], cwd, True, source="tsconfig.json", role="lint", unavailable_reason="" if shutil.which("npx") else "npx/tsc not available; TypeScript compiler is not installed locally"))
            if any(c.kind == "lint" for c in checks) is False and any(re.search(r"eslint", str(f)) for f in files if Path(f).name.startswith(".eslintrc") or Path(f).name in {"eslint.config.js", "eslint.config.mjs", "eslint.config.cjs"}):
                local_eslint = local_node_modules / ("eslint.cmd" if os.name == "nt" else "eslint")
                checks.append(CheckSpec(f"{prefix}:eslint", "JavaScript lint (eslint)", "javascript/typescript", "lint", [str(local_eslint), "."], cwd, True, source="eslint config", role="lint", unavailable_reason="" if local_eslint.exists() else "eslint config exists but eslint is not installed in node_modules"))
            if any((root / directory / name).is_file() for name in ("package-lock.json", "pnpm-lock.yaml", "yarn.lock")):
                checks.append(CheckSpec(f"{prefix}:dependency-audit", "npm dependency audit", "javascript/typescript", "dependency_audit", [], cwd, False, role="audit", requires_network=True, unavailable_reason="requires explicit network access and package-manager audit", source=manifest))
        return checks


class DartFlutterProvider(QualityCheckProvider):
    id = "dart"

    def discover(self, root: Path, inventory: TechnologyInventory) -> list[CheckSpec]:
        checks: list[CheckSpec] = []
        tools = _tool_map(inventory)
        files = _files(root)
        for manifest in [f for f in files if f == "pubspec.yaml" or f.endswith("/pubspec.yaml")]:
            directory = Path(manifest).parent
            cwd = directory.as_posix() or "."
            prefix = f"dart:{cwd}"
            text = (root / manifest).read_text(encoding="utf-8-sig", errors="replace")
            is_flutter = bool(re.search(r"^\s*flutter\s*:", text, re.MULTILINE) and ("sdk: flutter" in text or "flutter:\n" in text or "uses-material-design: true" in text))
            dart_test = any(f.endswith("_test.dart") and f.startswith((directory / "test").as_posix()) for f in files)
            if is_flutter:
                tool = "flutter"
                cmd, available = (tools.get("flutter").command, tools.get("flutter").available) if tools.get("flutter") else ([tool], bool(shutil.which(tool)))
                checks.append(CheckSpec(f"{prefix}:analyze", "Flutter static analysis", "dart", "lint", [*cmd, "analyze", "--no-pub"], cwd, True, source=manifest, role="lint", unavailable_reason="" if available else "flutter SDK is not available on PATH", description="Native flutter analyze"))
                if dart_test:
                    checks.append(CheckSpec(f"{prefix}:test", "Flutter widget/unit tests", "dart", "tests", [*cmd, "test", "--no-pub"], cwd, True, source=manifest, role="test", unavailable_reason="" if available else "flutter SDK is not available on PATH"))
            else:
                tool = "dart"
                cmd, available = (tools.get("dart").command, tools.get("dart").available) if tools.get("dart") else ([tool], bool(shutil.which(tool)))
                checks.append(CheckSpec(f"{prefix}:analyze", "Dart static analysis", "dart", "lint", [*cmd, "analyze"], cwd, True, source=manifest, role="lint", unavailable_reason="" if available else "dart SDK is not available on PATH"))
                if dart_test:
                    checks.append(CheckSpec(f"{prefix}:test", "Dart unit tests", "dart", "tests", [*cmd, "test"], cwd, True, source=manifest, role="test", unavailable_reason="" if available else "dart SDK is not available on PATH"))
            checks.append(CheckSpec(f"{prefix}:format", "Dart format check", "dart", "format", [*cmd, "format", "--output=none", "--set-exit-if-changed", "lib", "test"], cwd, False, source=manifest, role="lint", unavailable_reason="" if available else f"{tool} SDK is not available on PATH"))
        return checks


def _which_cmd(*candidates: str) -> tuple[list[str], bool]:
    for candidate in candidates:
        exe = shutil.which(candidate)
        if exe:
            return [exe], True
    return [candidates[0]], False


class OtherToolchainProvider(QualityCheckProvider):
    """Manifest-driven native checks for compiled and interpreted ecosystems."""

    id = "other_toolchains"

    def discover(self, root: Path, inventory: TechnologyInventory) -> list[CheckSpec]:
        files = _files(root)
        name_set = {Path(f).name for f in files}
        lower_set = {n.lower() for n in name_set}
        checks: list[CheckSpec] = []

        if "go.mod" in lower_set:
            go_cmd, go_ok = _which_cmd("go")
            checks.append(CheckSpec("go:vet", "Go vet", "go", "lint", [*go_cmd, "vet", "./..."], ".", True, source="go.mod", role="lint", unavailable_reason="" if go_ok else "go executable not found"))
            checks.append(CheckSpec("go:build", "Go build", "go", "build", [*go_cmd, "build", "./..."], ".", True, source="go.mod", role="build", unavailable_reason="" if go_ok else "go executable not found"))
            if any(f.endswith("_test.go") for f in files):
                checks.append(CheckSpec("go:test", "Go tests", "go", "tests", [*go_cmd, "test", "./..."], ".", True, source="go.mod", role="test", unavailable_reason="" if go_ok else "go executable not found"))
        if "cargo.toml" in lower_set:
            cargo_cmd, cargo_ok = _which_cmd("cargo")
            checks.append(CheckSpec("rust:check", "Cargo check", "rust", "build", [*cargo_cmd, "check"], ".", True, source="Cargo.toml", role="build", unavailable_reason="" if cargo_ok else "cargo executable not found"))
            checks.append(CheckSpec("rust:test", "Cargo tests", "rust", "tests", [*cargo_cmd, "test"], ".", True, source="Cargo.toml", role="test", unavailable_reason="" if cargo_ok else "cargo executable not found"))
            if shutil.which("cargo-clippy") or shutil.which("cargo"):
                checks.append(CheckSpec("rust:clippy", "Cargo clippy", "rust", "lint", [*cargo_cmd, "clippy", "--", "-D", "warnings"], ".", False, source="Cargo.toml", role="lint", unavailable_reason="" if cargo_ok else "cargo executable not found"))
            checks.append(CheckSpec("rust:fmt", "Rust formatting", "rust", "format", [*cargo_cmd, "fmt", "--", "--check"], ".", False, source="Cargo.toml", role="lint", unavailable_reason="" if cargo_ok else "cargo executable not found"))
        if "pom.xml" in lower_set:
            wrapper = root / ("mvnw.cmd" if os.name == "nt" else "mvnw")
            cmd, ok = ([str(wrapper)], wrapper.exists()) if wrapper.exists() else _which_cmd("mvn")
            checks.append(CheckSpec("jvm:test", "Maven tests", "java/kotlin", "tests", [*cmd, "test"], ".", True, source="pom.xml", role="test", unavailable_reason="" if ok else "Maven wrapper/mvn not available"))
        if any(n in lower_set for n in ("build.gradle", "build.gradle.kts")):
            wrapper = root / ("gradlew.bat" if os.name == "nt" else "gradlew")
            cmd, ok = ([str(wrapper)], wrapper.exists()) if wrapper.exists() else _which_cmd("gradle")
            checks.append(CheckSpec("jvm:test", "Gradle tests", "java/kotlin", "tests", [*cmd, "test"], ".", True, source="build.gradle", role="test", unavailable_reason="" if ok else "Gradle wrapper/gradle not available"))
        if any(n.endswith((".sln", ".csproj", ".fsproj")) for n in name_set):
            dotnet_cmd, dotnet_ok = _which_cmd("dotnet")
            checks.append(CheckSpec("dotnet:build", ".NET build", "csharp", "build", [*dotnet_cmd, "build", "--nologo"], ".", True, source=".NET manifest", role="build", unavailable_reason="" if dotnet_ok else "dotnet SDK not available"))
            checks.append(CheckSpec("dotnet:test", ".NET tests", "csharp", "tests", [*dotnet_cmd, "test", "--nologo"], ".", False, source=".NET manifest", role="test", unavailable_reason="" if dotnet_ok else "dotnet SDK not available"))
        if "cmakelists.txt" in lower_set:
            cmake_cmd, cmake_ok = _which_cmd("cmake")
            ctest_cmd, ctest_ok = _which_cmd("ctest")
            build_dir = ".neuroforge/build"
            checks.append(CheckSpec("cpp:configure", "CMake configure", "c_cpp", "build", [*cmake_cmd, "-S", ".", "-B", build_dir], ".", True, source="CMakeLists.txt", role="build", unavailable_reason="" if cmake_ok else "cmake not available"))
            checks.append(CheckSpec("cpp:build", "CMake build", "c_cpp", "build", [*cmake_cmd, "--build", build_dir], ".", True, depends_on=["cpp:configure"], source="CMakeLists.txt", role="build", unavailable_reason="" if cmake_ok else "cmake not available"))
            if "enable_testing" in (root / "CMakeLists.txt").read_text(encoding="utf-8-sig", errors="replace").lower() or "add_test" in (root / "CMakeLists.txt").read_text(encoding="utf-8-sig", errors="replace").lower():
                checks.append(CheckSpec("cpp:test", "CTest", "c_cpp", "tests", [*ctest_cmd, "--test-dir", build_dir, "--output-on-failure"], ".", True, depends_on=["cpp:build"], source="CMakeLists.txt", role="test", unavailable_reason="" if ctest_ok else "ctest not available"))
        if "composer.json" in lower_set:
            composer = _read_json(root / "composer.json") or {}
            scripts = composer.get("scripts", {}) if isinstance(composer.get("scripts"), dict) else {}
            composer_cmd, composer_ok = _which_cmd("composer")
            if "test" in scripts:
                checks.append(CheckSpec("php:test", "PHP test script", "php", "tests", [*composer_cmd, "run-script", "test"], ".", True, source="composer.json", role="test", unavailable_reason="" if composer_ok else "composer not available"))
            if (root / "phpunit.xml").is_file() or (root / "phpunit.xml.dist").is_file():
                phpunit_cmd, phpunit_ok = _which_cmd("phpunit")
                checks.append(CheckSpec("php:phpunit", "PHPUnit", "php", "tests", phpunit_cmd, ".", True, source="phpunit.xml", role="test", unavailable_reason="" if phpunit_ok else "phpunit not available"))
        if "gemfile" in lower_set:
            bundle_cmd, bundle_ok = _which_cmd("bundle")
            if (root / "spec").is_dir():
                checks.append(CheckSpec("ruby:rspec", "RSpec", "ruby", "tests", [*bundle_cmd, "exec", "rspec"], ".", True, source="Gemfile/spec", role="test", unavailable_reason="" if bundle_ok else "bundler not available"))
            if (root / ".rubocop.yml").is_file():
                checks.append(CheckSpec("ruby:rubocop", "RuboCop", "ruby", "lint", [*bundle_cmd, "exec", "rubocop"], ".", True, source=".rubocop.yml", role="lint", unavailable_reason="" if bundle_ok else "bundler not available"))
        if "package.swift" in lower_set:
            swift_cmd, swift_ok = _which_cmd("swift")
            checks.append(CheckSpec("swift:build", "Swift build", "swift", "build", [*swift_cmd, "build"], ".", True, source="Package.swift", role="build", unavailable_reason="" if swift_ok else "swift toolchain not available"))
            checks.append(CheckSpec("swift:test", "Swift tests", "swift", "tests", [*swift_cmd, "test"], ".", False, source="Package.swift", role="test", unavailable_reason="" if swift_ok else "swift toolchain not available"))
        if "foundry.toml" in lower_set:
            forge_cmd, forge_ok = _which_cmd("forge")
            checks.append(CheckSpec("solidity:build", "Foundry build", "smart_contracts", "build", [*forge_cmd, "build"], ".", True, source="foundry.toml", role="build", unavailable_reason="" if forge_ok else "forge not available"))
            checks.append(CheckSpec("solidity:test", "Foundry tests", "smart_contracts", "tests", [*forge_cmd, "test"], ".", True, source="foundry.toml", role="test", unavailable_reason="" if forge_ok else "forge not available"))
        if "project.godot" in lower_set:
            godot_cmd, godot_ok = _which_cmd("godot")
            checks.append(CheckSpec("godot:check", "Godot headless project check", "gdscript", "lint", [*godot_cmd, "--headless", "--path", ".", "--quit"], ".", False, source="project.godot", role="lint", unavailable_reason="" if godot_ok else "godot binary not available"))
        if any(f.endswith(".sql") for f in files) and (root / ".sqlfluff").is_file():
            sql_cmd, sql_ok = _which_cmd("sqlfluff")
            checks.append(CheckSpec("sql:lint", "SQL lint (sqlfluff)", "sql", "lint", [*sql_cmd, "lint"], ".", True, source=".sqlfluff", role="lint", unavailable_reason="" if sql_ok else "sqlfluff not available"))
        return checks


class BuiltinCheckProvider(QualityCheckProvider):
    id = "builtin"

    def __init__(self) -> None:
        self.providers: tuple[QualityCheckProvider, ...] = (PythonDjangoProvider(), JsTsProvider(), DartFlutterProvider(), OtherToolchainProvider())

    def discover(self, root: Path, inventory: TechnologyInventory) -> list[CheckSpec]:
        checks: list[CheckSpec] = []
        seen: set[str] = set()
        for provider in self.providers:
            try:
                found = provider.discover(root, inventory)
            except Exception:
                # Provider isolation: a broken ecosystem provider must not hide other checks.
                continue
            for check in found:
                if check.id not in seen:
                    checks.append(check)
                    seen.add(check.id)
        return checks


def custom_checks_to_specs(custom_checks: Iterable[dict[str, Any]] | None) -> list[CheckSpec]:
    specs: list[CheckSpec] = []
    for index, raw in enumerate(custom_checks or []):
        if not isinstance(raw, dict):
            raise ValueError(f"custom check #{index + 1} must be an object")
        command = raw.get("command")
        if isinstance(command, str):
            import shlex

            command = [part.strip('"') for part in shlex.split(command, posix=False)]
        if not isinstance(command, list) or not command or not all(isinstance(part, (str, int, float)) for part in command):
            raise ValueError(f"custom check #{index + 1} needs a non-empty command string/list")
        depends = raw.get("depends_on", []) or []
        if not isinstance(depends, list):
            raise ValueError("custom check depends_on must be a list")
        specs.append(
            CheckSpec(
                id=str(raw.get("id") or f"custom:{index + 1}"),
                name=str(raw.get("name") or raw.get("id") or f"Custom check {index + 1}"),
                ecosystem="custom",
                kind=str(raw.get("kind") or "custom"),
                command=[str(part) for part in command],
                cwd=str(raw.get("cwd") or "."),
                required=bool(raw.get("required", True)),
                depends_on=[str(d) for d in depends],
                timeout=int(raw.get("timeout") or 300),
                retries=max(0, int(raw.get("retries") or 0)),
                role=str(raw.get("role") or "test"),
                source="custom_checks config",
                unavailable_reason=str(raw.get("unavailable_reason") or ""),
                requires_network=bool(raw.get("requires_network", False)),
                env={str(k): str(v) for k, v in (raw.get("env") or {}).items()},
                description=str(raw.get("description") or "project custom check"),
            )
        )
    return specs


class DynamicQualityGate:
    def __init__(self, *, runner: CommandTestRunner | None = None, provider: QualityCheckProvider | None = None, max_workers: int = 4) -> None:
        self.runner = runner or CommandTestRunner()
        self.provider = provider or BuiltinCheckProvider()
        self.max_workers = max(1, max_workers)

    def discover(self, project_root: str | Path, *, inventory: TechnologyInventory | None = None, custom_checks: Iterable[dict[str, Any]] | None = None) -> QualityPlan:
        root = Path(project_root).expanduser().resolve()
        inv = inventory or discover_inventory(root)
        checks = self.provider.discover(root, inv)
        existing = {c.id for c in checks}
        for spec in custom_checks_to_specs(custom_checks):
            if spec.id in existing:
                raise ValueError(f"duplicate check id: {spec.id}")
            checks.append(spec)
            existing.add(spec.id)
        notes = list(inv.notes)
        if not checks:
            notes.append("No native test/lint/build checks were discovered. This is not evidence that the project is verified.")
        self._validate_graph(checks)
        summary = {"primary_language": inv.primary_language, "is_polyglot": inv.is_polyglot, "languages": [item.language for item in inv.languages if item.source_files or item.test_files], "frameworks": [f.name for f in inv.frameworks]}
        return QualityPlan(root=str(root), checks=checks, notes=notes, inventory_summary=summary)

    @staticmethod
    def _validate_graph(checks: list[CheckSpec]) -> None:
        ids = {c.id for c in checks}
        if len(ids) != len(checks):
            raise ValueError("duplicate check ids in QualityPlan")
        for check in checks:
            missing = [dep for dep in check.depends_on if dep not in ids]
            if missing:
                raise ValueError(f"check {check.id} depends on unknown check(s): {', '.join(missing)}")
            if check.id in check.depends_on:
                raise ValueError(f"check {check.id} cannot depend on itself")
        visiting: set[str] = set()
        visited: set[str] = set()
        by_id = {c.id: c for c in checks}

        def visit(node: str) -> None:
            if node in visiting:
                raise ValueError(f"cycle detected in check dependencies at {node}")
            if node in visited:
                return
            visiting.add(node)
            for dep in by_id[node].depends_on:
                visit(dep)
            visiting.remove(node)
            visited.add(node)

        for check in checks:
            visit(check.id)

    @staticmethod
    def _blocked_result(check: CheckSpec, actual: str, classification: str, recommendation: str) -> CheckResult:
        status = TestStatus.BLOCKED.value if check.required else TestStatus.NOT_RUN.value
        return CheckResult(check.id, check.name, check.ecosystem, check.kind, check.required, status, actual, command=check.command, cwd=check.cwd, classification=classification, recommendation=recommendation if check.required else "")

    def _run_one(self, check: CheckSpec, root: Path, permissions: PermissionManager | None) -> CheckResult:
        started = time.perf_counter()
        if check.unavailable_reason and check.kind == "dependency_audit":
            return CheckResult(check.id, check.name, check.ecosystem, check.kind, check.required, TestStatus.NEEDS_EXTERNAL_VERIFICATION.value, check.unavailable_reason, command=check.command, cwd=check.cwd, classification="requires_external_verification", recommendation="Run the external audit in an authorized environment and attach evidence; do not treat it as passed.")
        if check.requires_network:
            return CheckResult(check.id, check.name, check.ecosystem, check.kind, check.required, TestStatus.NEEDS_EXTERNAL_VERIFICATION.value, "network access is disabled for this run", command=check.command, cwd=check.cwd, classification="requires_external_verification", recommendation="Enable authorized network verification or supply external audit evidence.")
        if check.unavailable_reason or not check.command:
            return self._blocked_result(check, check.unavailable_reason or "no native command is configured", "environment_failure", "Install/configure the project-native tool in an isolated environment, or explicitly mark a justified project decision. Do not hide the check.")
        if permissions is not None:
            permissions.require("run.tests", str(root))
        if check.kind == "dependency_audit":
            return CheckResult(check.id, check.name, check.ecosystem, check.kind, check.required, TestStatus.NEEDS_EXTERNAL_VERIFICATION.value, "external dependency audit adapter was not executed", classification="requires_external_verification", recommendation="Attach OSV/npm audit evidence.")
        cwd = (root / check.cwd).resolve()
        try:
            cwd.relative_to(root)
        except ValueError:
            return self._blocked_result(check, f"check cwd leaves project root: {check.cwd}", "configuration_error", "Keep custom check cwd inside the project.")
        if not cwd.is_dir():
            return self._blocked_result(check, f"check cwd does not exist: {check.cwd}", "configuration_error", "Fix the check working directory in configuration.")
        attempts = 0
        last_evidence: Evidence | None = None
        max_attempts = 1 + max(0, check.retries)
        while attempts < max_attempts:
            attempts += 1
            last_evidence = self.runner.run(check.command, cwd=cwd, name=f"{check.kind}: {check.name}", timeout=check.timeout, env=check.env or None)
            if last_evidence.details.get("role") is None:
                last_evidence.details["role"] = check.role
            if last_evidence.status != TestStatus.BLOCKED and not last_evidence.details.get("timed_out"):
                break
            # Retry only transient missing-environment/timeout cases when explicitly configured.
        assert last_evidence is not None
        duration = int((time.perf_counter() - started) * 1000)
        status = last_evidence.status.value
        details = last_evidence.details
        actual = last_evidence.actual
        output = ((details.get("stdout_tail") or "") + "\n" + (details.get("stderr_tail") or "")).strip()
        timeout = bool(details.get("timed_out"))
        if timeout:
            status, classification = TestStatus.BLOCKED.value if check.required else TestStatus.NOT_RUN.value, "timeout"
            actual = f"timed out after {check.timeout}s; result is unknown"
            recommendation = "Investigate the hang or raise the timeout only with evidence; never treat timeout as pass."
        elif status == "passed":
            classification, recommendation = "verified", ""
        elif status == "blocked":
            classification, recommendation = "environment_failure", "Make the native tool available in an isolated environment and rerun."
        elif status == "failed":
            if re.search(r"(no module named|command not found|is not recognized as an internal|not installed|cannot find module)", output, re.IGNORECASE):
                classification, recommendation = "environment_failure", "Install the project's declared dependency/tool in an isolated environment and rerun."
            else:
                classification = "product_defect"
                recommendation = {
                    "tests": "Reproduce the failure, fix the product or an incorrect test expectation at its root, and rerun the smallest test then the suite.",
                    "lint": "Resolve reported diagnostics without disabling rules or weakening checks.",
                    "typecheck": "Resolve type errors while preserving runtime behavior; do not blanket-ignore.",
                    "build": "Fix the build error before claiming completion.",
                    "format": "Run the project formatter only on the declared scope and review the diff.",
                }.get(check.kind, "Investigate the failed custom check and rerun after a targeted fix.")
        else:
            classification, recommendation = "not_run", "Provide execution evidence for this check."
        return CheckResult(
            id=check.id,
            name=check.name,
            ecosystem=check.ecosystem,
            kind=check.kind,
            required=check.required,
            status=status,
            actual=actual,
            expected=last_evidence.expected,
            command=check.command,
            cwd=check.cwd,
            attempts=attempts,
            duration_ms=duration,
            classification=classification,
            recommendation=recommendation,
            output_excerpt=output[-2400:],
            evidence=last_evidence.to_dict(),
        )

    def run(self, plan: QualityPlan, project_root: str | Path, *, permissions: PermissionManager | None = None, allow_network: bool = False, only: Iterable[str] | None = None) -> DynamicGateReport:
        started = time.perf_counter()
        root = Path(project_root).expanduser().resolve()
        checks = list(plan.checks)
        self._validate_graph(checks)
        by_id = {c.id: c for c in checks}
        if only is not None:
            selected = set(only)
            changed = True
            while changed:
                changed = False
                for cid in list(selected):
                    if cid in by_id:
                        for dep in by_id[cid].depends_on:
                            if dep not in selected:
                                selected.add(dep)
                                changed = True
            checks = [c for c in checks if c.id in selected]
        results: dict[str, CheckResult] = {}
        pending = {c.id for c in checks}
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            while pending:
                ready = [by_id[cid] for cid in [c.id for c in checks] if cid in pending and all(dep in results for dep in by_id[cid].depends_on)]
                if not ready:
                    for cid in sorted(pending):
                        check = by_id[cid]
                        results[cid] = self._blocked_result(check, "dependency cycle or unresolved dependency", "configuration_error", "Fix check dependency graph.")
                    break
                futures = {}
                for check in ready:
                    failed_deps = [self._dep_label(by_id[dep], results[dep]) for dep in check.depends_on if results[dep].status != TestStatus.PASSED.value]
                    if failed_deps:
                        results[check.id] = self._blocked_result(check, "dependency did not pass: " + ", ".join(failed_deps), "dependency_failed", "Resolve the prerequisite check first; this dependent check was not executed.")
                        pending.discard(check.id)
                        continue
                    if check.requires_network and not allow_network:
                        results[check.id] = CheckResult(check.id, check.name, check.ecosystem, check.kind, check.required, TestStatus.NEEDS_EXTERNAL_VERIFICATION.value, "network access is disabled for this run", command=check.command, cwd=check.cwd, classification="requires_external_verification", recommendation="Enable authorized network verification or supply external audit evidence.")
                        pending.discard(check.id)
                        continue
                    pending.discard(check.id)
                    futures[pool.submit(self._run_one, check, root, permissions)] = check.id
                for future in as_completed(futures):
                    cid = futures[future]
                    try:
                        results[cid] = future.result()
                    except Exception as exc:
                        check = by_id[cid]
                        results[cid] = self._blocked_result(check, f"internal runner error: {type(exc).__name__}: {exc}", "tool_failure", "Inspect the tool output; this check did not complete and cannot pass.")
        ordered = [results[c.id] for c in checks if c.id in results]
        verdict, summary = self._verdict(ordered)
        evidence: list[Evidence] = []
        for check in plan.checks:
            result = results.get(check.id)
            if result and isinstance(result.evidence, dict):
                try:
                    ev = Evidence(**{k: v for k, v in result.evidence.items() if k in Evidence.__dataclass_fields__})
                    evidence.append(ev)
                except Exception:
                    pass
        duration = int((time.perf_counter() - started) * 1000)
        notes = list(plan.notes)
        if not ordered:
            notes.append("No checks were selected; an empty gate is not a PASS.")
        return DynamicGateReport(verdict=verdict, summary=summary, checks=ordered, evidence=evidence, duration_ms=duration, notes=notes)

    @staticmethod
    def _dep_label(check: CheckSpec, result: CheckResult) -> str:
        return f"{check.id} ({result.status})"

    @staticmethod
    def _verdict(results: list[CheckResult]) -> tuple[str, str]:
        required = [r for r in results if r.required]
        if not results:
            return "INCOMPLETE", "No checks were executed; this cannot be a PASS."
        failed = [r for r in required if r.status == TestStatus.FAILED.value]
        if failed:
            return "FAIL", f"{len(failed)} required check(s) failed: {', '.join(r.name for r in failed[:4])}"
        blocked = [r for r in required if r.status == TestStatus.BLOCKED.value]
        external = [r for r in required if r.status == TestStatus.NEEDS_EXTERNAL_VERIFICATION.value]
        not_run = [r for r in required if r.status == TestStatus.NOT_RUN.value]
        if blocked or external:
            return "BLOCKED", "required verification is blocked or needs external evidence: " + ", ".join(r.name for r in (blocked + external)[:5])
        if not_run:
            return "INCOMPLETE", "required checks were not run: " + ", ".join(r.name for r in not_run[:5])
        if not required:
            return "INCOMPLETE", "Only optional checks exist; nothing required was verified."
        passed = [r for r in required if r.status == TestStatus.PASSED.value]
        return "PASS", f"All {len(passed)} required check(s) passed with executed evidence."


__all__ = [
    "BuiltinCheckProvider",
    "CheckResult",
    "CheckSpec",
    "DynamicGateReport",
    "DynamicQualityGate",
    "QualityCheckProvider",
    "QualityPlan",
    "custom_checks_to_specs",
]
