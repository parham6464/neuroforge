"""Built-in, lazy adapter declarations. Recognition is deliberately separated from support."""

from __future__ import annotations

from typing import Any

from ...intelligence.analyzers.dart import DartAnalyzer
from ...intelligence.analyzers.generic import GenericAnalyzer
from ...intelligence.analyzers.js_ts import JsTsAnalyzer
from ...intelligence.analyzers.python_ast import PythonAnalyzer
from ..models import AdapterCapabilities, AdapterMetadata
from .base import LanguageAdapter, ProjectContext


class _LexicalAdapter(LanguageAdapter):
    """Conservative lexical fallback. Never advertised as semantic or repair-capable."""

    def __init__(self, id: str, display: str, languages: list[str], *, semantic: bool = False, notes: tuple[str, ...] = ()) -> None:
        self.metadata = AdapterMetadata(
            id=id,
            version="3.0.0",
            display_name=display,
            languages=languages,
            security_constraints=["parse only; never executes project code"],
        )
        self.capabilities = AdapterCapabilities(
            parse=True,
            index=True,
            semantic=semantic,
            dependency_discovery=True,
            native_build=False,
            native_tests=False,
            runtime_inspection=False,
            test_generation=False,
            notes=list(notes or ("Conservative lexical analysis; no full AST or semantic claim.",)),
        )

    def parse_source(self, text: str, path: str) -> Any:
        return GenericAnalyzer().analyze(text, path, self.metadata.languages[0] if self.metadata.languages else "generic")

    def discover_build_system(self, context: ProjectContext) -> list[str]:
        return []


class PythonAdapter(_LexicalAdapter):
    def __init__(self) -> None:
        super().__init__("python", "Python", ["python"], semantic=True)
        self.capabilities.native_build = True
        self.capabilities.native_tests = True
        self.capabilities.repair_categories = ["lint", "encoding", "imports"]
        self.capabilities.tools = ["pytest", "ruff", "pyright", "mypy", "bandit", "django"]
        if self.metadata.source == "builtin":
            self.metadata.frameworks = ["Django", "Flask", "FastAPI", "Pyramid"]

    def parse_source(self, text: str, path: str) -> Any:
        return PythonAnalyzer().analyze(text, path)

    def discover_dependencies(self, root: str) -> list[Any]:
        from ..dependencies import inventory_dependencies

        return [dep for dep in inventory_dependencies(root).dependencies if dep.ecosystem == "PyPI"]

    def discover_tests(self, context: ProjectContext) -> list[str]:
        return [f for f in context.files if f.endswith(".py") and (f.startswith("tests/") or "/tests/" in f or f.rsplit("/", 1)[-1].startswith("test_"))]


class JsTsAdapter(_LexicalAdapter):
    def __init__(self) -> None:
        super().__init__("javascript_typescript", "JavaScript / TypeScript", ["javascript", "typescript"], semantic=True)
        self.capabilities.native_build = True
        self.capabilities.native_tests = True
        self.capabilities.repair_categories = ["formatting"]
        self.capabilities.tools = ["eslint", "prettier", "tsc", "vitest", "jest", "playwright", "npm", "pnpm", "yarn", "bun"]
        self.metadata.frameworks = ["React", "Next.js", "Vue", "Nuxt", "Svelte", "Astro", "Express", "NestJS", "Angular"]

    def parse_source(self, text: str, path: str) -> Any:
        return JsTsAnalyzer().analyze(text, path)

    def discover_dependencies(self, root: str) -> list[Any]:
        from ..dependencies import inventory_dependencies

        return [dep for dep in inventory_dependencies(root).dependencies if dep.ecosystem == "npm"]

    def discover_tests(self, context: ProjectContext) -> list[str]:
        return [f for f in context.files if any(part in f.rsplit("/", 1)[-1] for part in (".test.", ".spec."))]


class DartAdapter(_LexicalAdapter):
    def __init__(self) -> None:
        super().__init__("dart", "Dart / Flutter", ["dart"], semantic=True)
        self.capabilities.native_build = True
        self.capabilities.native_tests = True
        self.capabilities.tools = ["flutter", "dart"]
        self.metadata.frameworks = ["Flutter"]

    def parse_source(self, text: str, path: str) -> Any:
        return DartAnalyzer().analyze(text, path)

    def discover_dependencies(self, root: str) -> list[Any]:
        from ..dependencies import inventory_dependencies

        return [dep for dep in inventory_dependencies(root).dependencies if dep.ecosystem == "Pub"]

    def discover_tests(self, context: ProjectContext) -> list[str]:
        return [f for f in context.files if f.endswith("_test.dart")]


# Explicitly parsed ecosystems: lexical fallback only; native tools are discovered
# and run through the dynamic gate, but no semantic ABI/compiler understanding is claimed.
_DECLARATIONS: tuple[tuple[str, str, list[str], list[str], tuple[str, ...]], ...] = (
    ("go", "Go", ["go"], ["go test", "go vet", "gofmt", "staticcheck"], ("Conservative lexical parsing; native Go toolchain commands are discovered, not auto-installed.",)),
    ("rust", "Rust", ["rust"], ["cargo check", "cargo test", "cargo clippy", "cargo fmt", "cargo audit"], ("Conservative lexical parsing; Cargo commands are discovered only from Cargo.toml.",)),
    ("java_kotlin", "Java / Kotlin", ["java", "kotlin"], ["mvn", "gradle", "javac", "kotlinc", "junit", "checkstyle", "spotbugs", "detekt", "ktlint"], ("JVM sources are lexically indexed; build commands require Maven/Gradle wrappers or config.",)),
    ("c_cpp", "C / C++", ["c", "cpp", "objective-c"], ["cmake", "ninja", "make", "clang", "gcc", "ctest", "clang-tidy"], ("Lexical parsing only; CMake/Make build and test commands require project configuration.",)),
    ("csharp", "C# / .NET", ["csharp", "fsharp"], ["dotnet"], ("Lexical parsing only; dotnet build/test requires a project or solution file.",)),
    ("php", "PHP", ["php"], ["php", "phpunit", "phpstan", "psalm", "composer"], ("Lexical parsing only; Composer scripts and tool availability are detected from composer.json.",)),
    ("ruby", "Ruby", ["ruby"], ["ruby", "bundle", "rspec", "minitest", "rubocop", "bundler-audit"], ("Lexical parsing only; RSpec/Minitest commands are discovered from project files and Gemfile.",)),
    ("swift", "Swift", ["swift"], ["swift", "swift build", "swift test", "swiftlint", "xcodebuild"], ("Lexical parsing only; SwiftPM and XCTest commands require Package.swift.",)),
    ("sql", "SQL", ["sql", "plsql", "tsql", "plpgsql"], ["sqlfluff", "psql", "sqlite3"], ("Dialect recognition and conservative lexical parsing only; no database execution without an isolated adapter.",)),
    ("smart_contracts", "Solidity / Vyper / Move / Cairo", ["solidity", "vyper", "move", "cairo"], ["forge", "solc", "vyper", "aptos", "sui"], ("Recognized and lexically indexed; compilation and tests require the native toolchain.",)),
    ("gdscript", "GDScript / Godot", ["gdscript"], ["godot", "gdlint", "gdformat"], ("Lexical analysis only; Godot headless test execution requires a discovered Godot binary.",)),
    ("shell", "Shell and PowerShell", ["bash", "powershell"], ["shellcheck", "pwsh", "sh"], ("Infrastructure scripts are parsed lexically; shellcheck/PSScriptAnalyzer when configured.",)),
)

_ADAPTER_CACHE: dict[str, LanguageAdapter] = {}


def get_builtin_adapters() -> dict[str, LanguageAdapter]:
    """Lazily materialize only built-in declarations when requested."""
    if not _ADAPTER_CACHE:
        _ADAPTER_CACHE["python"] = PythonAdapter()
        _ADAPTER_CACHE["javascript_typescript"] = JsTsAdapter()
        _ADAPTER_CACHE["dart"] = DartAdapter()
        for id, display, langs, tools, notes in _DECLARATIONS:
            adapter = _LexicalAdapter(id, display, langs, notes=notes)
            adapter.capabilities.tools = list(tools)
            # Native commands are declared where an ecosystem has a canonical build manifest.
            adapter.capabilities.native_build = id in {"go", "rust", "java_kotlin", "c_cpp", "csharp", "swift", "gdscript"}
            adapter.capabilities.native_tests = adapter.capabilities.native_build
            adapter.metadata.frameworks = []
            _ADAPTER_CACHE[id] = adapter
        # Framework names are evidence-only labels emitted by discovery; adapters
        # advertise which ecosystems they know how to inspect, not that they parse them.
        _ADAPTER_CACHE["go"].metadata.frameworks = ["Gin", "Fiber"]
        _ADAPTER_CACHE["rust"].metadata.frameworks = ["Actix", "Axum", "Rocket", "Bevy", "Tauri"]
        _ADAPTER_CACHE["java_kotlin"].metadata.frameworks = ["Spring Boot", "Android SDK", "Jetpack Compose"]
        _ADAPTER_CACHE["csharp"].metadata.frameworks = ["ASP.NET Core", ".NET MAUI", "Avalonia", "Unity"]
        _ADAPTER_CACHE["c_cpp"].metadata.frameworks = ["Unreal Engine", "Qt", "GTK", "Bun", "Node.js addons"]
        _ADAPTER_CACHE["php"].metadata.frameworks = ["Laravel", "Symfony"]
        _ADAPTER_CACHE["ruby"].metadata.frameworks = ["Ruby on Rails"]
        _ADAPTER_CACHE["gdscript"].metadata.frameworks = ["Godot"]
        _ADAPTER_CACHE["swift"].metadata.frameworks = ["SwiftUI", "UIKit"]
        _ADAPTER_CACHE["javascript_typescript"].metadata.frameworks += ["React Native", "Tauri", "Electron"]
        _ADAPTER_CACHE["python"].metadata.frameworks += ["PySide", "Qt"]
    return _ADAPTER_CACHE
