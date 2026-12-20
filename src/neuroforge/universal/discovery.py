"""Weighted polyglot discovery of source roles, components, frameworks and tools."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

from ..workspace import IGNORED_DIRS
from .models import FrameworkEvidence, LanguageUsage, ProjectComponent, TechnologyInventory, ToolCandidate
from .plugins import AdapterRegistry
from .registry import DEFAULT_LANGUAGE_REGISTRY, LanguageRegistry

_ASSET_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".pdf", ".mp3", ".mp4", ".woff", ".woff2", ".ttf", ".eot", ".zip", ".gz", ".tar", ".7z", ".psd", ".ai", ".bmp", ".avif"}
_DOC_EXT = {".md", ".mdx", ".rst", ".txt", ".adoc"}
_CONFIG_NAMES = {"package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "tsconfig.json", "jsconfig.json", "pyproject.toml", "setup.cfg", "setup.py", "tox.ini", "pytest.ini", "manage.py", "requirements.txt", "pubspec.yaml", "pubspec.lock", "go.mod", "go.sum", "cargo.toml", "cargo.lock", "composer.json", "composer.lock", "gemfile", "gemfile.lock", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "pom.xml", "cmakelists.txt", "makefile", "dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml", ".env.example", "mix.exs", "package.swift", "project.godot"}
_CONFIG_EXT = {".yaml", ".yml", ".toml", ".json", ".jsonc", ".ini", ".cfg", ".conf", ".properties", ".xml", ".xsd", ".plist", ".gradle"}
_INFRA_EXT = {".tf", ".tfvars", ".hcl", ".nix", ".dockerfile"}
_INFRA_NAMES = {"dockerfile", "containerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml", "procfile", "makefile", "cmakelists.txt", "jenkinsfile", ".gitlab-ci.yml"}
_TEST_DIRS = {"tests", "test", "__tests__", "spec", "specs", "e2e", "integration_tests", "unit_tests", "testdata", "fixtures"}
_MANIFEST_NAMES = _CONFIG_NAMES - {"tsconfig.json", "jsconfig.json", "setup.cfg", "tox.ini", "pytest.ini", ".env.example", "makefile", "dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}
_MANIFEST_EXT = {".csproj", ".fsproj", ".sln", ".xcodeproj", ".xcworkspace", ".cabal", ".gemspec", ".rockspec"}

_GENERATED_PATTERNS = (
    re.compile(r"\.(?:g|freezed|mocks|config)\.dart$"),
    re.compile(r"(?:^|/)(?:.*[._-])?pb2(?:_grpc)?\.pyi?$"),
    re.compile(r"\.pb\.go$|_grpc\.pb\.go$|\.pb\.cc$|\.pb\.h$"),
    re.compile(r"(?:^|/)(?:dist|build|out|coverage|htmlcov|target)/"),
    re.compile(r"\.min\.(?:js|css)$"),
    re.compile(r"\.(?:generated|gen)\.(?:ts|tsx|js|jsx|cs|java|go|rs)$"),
    re.compile(r"(?:^|/)(?:package-lock\.json|pnpm-lock\.yaml|yarn\.lock|poetry\.lock|uv\.lock|cargo\.lock|pubspec\.lock|composer\.lock|gemfile\.lock)$"),
)
_VENDOR_SEGMENTS = {"vendor", "third_party", "third-party", "external", "bower_components"}

_FRAMEWORK_RULES: tuple[dict[str, Any], ...] = (
    {"name": "Django", "id": "python", "manifest": ("django",), "source": (r"\bfrom\s+django\b", r"\bimport\s+django\b", r"DJANGO_SETTINGS_MODULE"), "files": ("manage.py",)},
    {"name": "FastAPI", "id": "python", "manifest": ("fastapi",), "source": (r"\bFastAPI\s*\(", r"\bfrom\s+fastapi\b", r"\bimport\s+fastapi\b")},
    {"name": "Flask", "id": "python", "manifest": ("flask",), "source": (r"\bFlask\s*\(", r"\bfrom\s+flask\b", r"\bimport\s+flask\b")},
    {"name": "Pyramid", "id": "python", "manifest": ("pyramid",), "source": (r"\bfrom\s+pyramid\b", r"\bConfigurator\s*\(")},
    {"name": "React", "id": "javascript_typescript", "manifest": ("react",), "source": (r"from\s+['\"]react['\"]", r"require\(\s*['\"]react['\"]\s*\)")},
    {"name": "Next.js", "id": "javascript_typescript", "manifest": ("next",), "source": (r"from\s+['\"]next(?:/[^'\"]+)?['\"]", r"require\(\s*['\"]next(?:/[^'\"]+)?['\"]\s*\)"), "files": ("next.config.js", "next.config.mjs", "next.config.ts")},
    {"name": "Vue", "id": "javascript_typescript", "manifest": ("vue",), "source": (r"from\s+['\"]vue['\"]", r"createApp\s*\("), "exts": (".vue",)},
    {"name": "Nuxt", "id": "javascript_typescript", "manifest": ("nuxt",), "source": (r"from\s+['\"]nuxt['\"]", r"#app|#imports"), "files": ("nuxt.config.ts", "nuxt.config.js")},
    {"name": "Angular", "id": "javascript_typescript", "manifest": ("@angular/core",), "source": (r"from\s+['\"]@angular/core['\"]",), "files": ("angular.json",)},
    {"name": "Svelte", "id": "javascript_typescript", "manifest": ("svelte",), "source": (r"from\s+['\"]svelte(?:/[^'\"]+)?['\"]",), "exts": (".svelte",)},
    {"name": "Astro", "id": "javascript_typescript", "manifest": ("astro",), "source": (r"from\s+['\"]astro",), "exts": (".astro",)},
    {"name": "Express", "id": "javascript_typescript", "manifest": ("express",), "source": (r"require\(\s*['\"]express['\"]\s*\)", r"from\s+['\"]express['\"]")},
    {"name": "NestJS", "id": "javascript_typescript", "manifest": ("@nestjs/core",), "source": (r"from\s+['\"]@nestjs/core['\"]", r"@nestjs/common")},
    {"name": "React Native", "id": "javascript_typescript", "manifest": ("react-native",), "source": (r"from\s+['\"]react-native['\"]",)},
    {"name": "Electron", "id": "javascript_typescript", "manifest": ("electron",), "source": (r"from\s+['\"]electron['\"]", r"require\(\s*['\"]electron['\"]\s*\)")},
    {"name": "Tauri", "id": "javascript_typescript", "manifest": ("@tauri-apps/api",), "source": (r"from\s+['\"]@tauri-apps/api", r"tauri::"), "files": ("tauri.conf.json",)},
    {"name": "Flutter", "id": "dart", "manifest": ("flutter",), "source": (r"package:flutter/", r"sdk:\s*flutter\b")},
    {"name": "Gin", "id": "go", "manifest": ("github.com/gin-gonic/gin",), "source": (r"github\.com/gin-gonic/gin", r"\bgin\.Default\s*\(")},
    {"name": "Fiber", "id": "go", "manifest": ("github.com/gofiber/fiber",), "source": (r"github\.com/gofiber/fiber", r"\bfiber\.New\s*\(")},
    {"name": "Actix", "id": "rust", "manifest": ("actix-web",), "source": (r"actix_web::", r"#\[actix_web::main\]")},
    {"name": "Axum", "id": "rust", "manifest": ("axum",), "source": (r"axum::", r"Router::new\s*\(")},
    {"name": "Rocket", "id": "rust", "manifest": ("rocket",), "source": (r"#\[macro_use\]\s*extern\s+crate\s+rocket", r"rocket::")},
    {"name": "Bevy", "id": "rust", "manifest": ("bevy",), "source": (r"use\s+bevy::", r"App::new\s*\(")},
    {"name": "Spring Boot", "id": "java_kotlin", "manifest": ("org.springframework.boot", "spring-boot"), "source": (r"@SpringBootApplication", r"org\.springframework\.boot")},
    {"name": "Android SDK", "id": "java_kotlin", "manifest": ("com.android.application", "androidx.appcompat"), "source": (r"\bimport\s+android\.",), "files": ("AndroidManifest.xml",)},
    {"name": "Jetpack Compose", "id": "java_kotlin", "manifest": ("androidx.compose",), "source": (r"androidx\.compose\.", r"@Composable\b")},
    {"name": "ASP.NET Core", "id": "csharp", "manifest": ("Microsoft.AspNetCore", "Microsoft.NET.Sdk.Web"), "source": (r"Microsoft\.AspNetCore", r"WebApplication\.CreateBuilder\s*\(")},
    {"name": ".NET MAUI", "id": "csharp", "manifest": ("Microsoft.Maui",), "source": (r"using\s+Microsoft\.Maui", r"ContentPage\b")},
    {"name": "Avalonia", "id": "csharp", "manifest": ("Avalonia",), "source": (r"using\s+Avalonia", r"Avalonia\.")},
    {"name": "Unity", "id": "csharp", "manifest": ("UnityEngine",), "source": (r"using\s+UnityEngine\b", r"MonoBehaviour\b"), "files": ("ProjectVersion.txt",)},
    {"name": "Unreal Engine", "id": "c_cpp", "manifest": ("UnrealEngine",), "source": (r"#include\s+[\"'](?:Engine|Core|GameFramework)/", r"UCLASS\s*\("), "exts": (".uproject",)},
    {"name": "Qt", "id": "c_cpp", "manifest": ("Qt5", "Qt6", "find_package(Qt"), "source": (r"#include\s*<Q[A-Z]\w+>", r"QApplication\b")},
    {"name": "GTK", "id": "c_cpp", "manifest": ("gtk+-3.0", "gtk4"), "source": (r"#include\s*<gtk/gtk\.h>", r"gtk_init\b")},
    {"name": "Laravel", "id": "php", "manifest": ("laravel/framework",), "source": (r"Illuminate\\", r"artisan")},
    {"name": "Symfony", "id": "php", "manifest": ("symfony/framework-bundle", "symfony/console"), "source": (r"Symfony\\Component\\", r"Symfony\\Bundle\\FrameworkBundle")},
    {"name": "Ruby on Rails", "id": "ruby", "manifest": ("rails", "railties"), "source": (r"Rails\.application", r"< ApplicationRecord", r"< ActionController::"), "files": ("config/application.rb",)},
    {"name": "SwiftUI", "id": "swift", "manifest": ("swiftui",), "source": (r"^\s*import\s+SwiftUI\b", r"\bstruct\s+\w+\s*:\s*View\b")},
    {"name": "UIKit", "id": "swift", "manifest": (), "source": (r"^\s*import\s+UIKit\b", r"\bUIViewController\b")},
    {"name": "Godot", "id": "gdscript", "manifest": (), "source": (r"^\s*extends\s+(?:Node|CharacterBody|Area|Control|RefCounted)", r"=\s*preload\("), "files": ("project.godot",)},
    {"name": "Foundry (Solidity)", "id": "smart_contracts", "manifest": ("forge-std",), "source": (r"\bimport\s+[\"']forge-std/", r"\bcontract\s+\w+\s+is\s+Test\b"), "files": ("foundry.toml",)},
)


def _classify(rel: str) -> str:
    path = Path(rel)
    lower = rel.lower()
    name = path.name.lower()
    parts = {part.lower() for part in path.parts[:-1]}
    if any(pattern.search(lower) for pattern in _GENERATED_PATTERNS):
        return "generated"
    if parts & _VENDOR_SEGMENTS or "node_modules" in parts or "site-packages" in parts:
        return "vendor"
    if parts & _TEST_DIRS or re.search(r"(?:^|[/_.-])(?:test|spec)(?:s)?(?:[/_.-]|$)", name) or name.endswith("_test.py") or name.endswith("_test.go") or name.endswith("_test.dart"):
        return "tests"
    if path.suffix.lower() in _ASSET_EXT:
        return "assets"
    if parts & {"docs", "doc", "documentation", "examples"} or path.suffix.lower() in _DOC_EXT or name.startswith(("readme", "license", "changelog", "contributing")):
        return "docs"
    if name in _INFRA_NAMES or path.suffix.lower() in _INFRA_EXT or "k8s" in parts or "helm" in parts or "terraform" in parts or "ansible" in parts:
        return "infra"
    if name in _CONFIG_NAMES or path.suffix.lower() in _CONFIG_EXT or name.startswith(".env") or name.startswith("requirements") or name.startswith("constraints"):
        return "config"
    return "source"


def _manifest_dirs(files: list[str]) -> dict[str, list[str]]:
    dirs: dict[str, list[str]] = defaultdict(list)
    for rel in files:
        path = Path(rel)
        name = path.name.lower()
        if name in _MANIFEST_NAMES or path.suffix.lower() in _MANIFEST_EXT or name.endswith((".csproj", ".fsproj", ".sln")):
            dirs[path.parent.as_posix().strip(".")].append(rel)
    dirs.setdefault("", [])
    return dict(dirs)


def _nearest_component(rel: str, component_dirs: list[str]) -> str:
    parent = Path(rel).parent.as_posix()
    if parent == ".":
        parent = ""
    matches = [d for d in component_dirs if d == "" or parent == d or parent.startswith(d + "/")]
    return max(matches, key=len) if matches else ""


def _read_text(path: Path, limit: int = 500_000) -> str | None:
    try:
        if path.stat().st_size > limit:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:2048]:
        return None
    return data.decode("utf-8-sig", errors="replace")


def _manifest_packages(root: Path, manifest_files: list[str]) -> dict[str, set[str]]:
    """Extract dependency names only for evidence coupling, never as standalone framework claims."""
    packages: dict[str, set[str]] = defaultdict(set)
    for rel in manifest_files:
        path = root / rel
        lower = path.name.lower()
        text = _read_text(path, 2_000_000) or ""
        if not text:
            continue
        try:
            if lower.endswith((".json", ".csproj", ".fsproj")):
                if lower.endswith(".json"):
                    data = json.loads(text)
                    if isinstance(data, dict):
                        for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                            if isinstance(data.get(section), dict):
                                packages[rel].update(str(k) for k in data[section])
                else:
                    packages[rel].update(re.findall(r"(?:Include|Update)=\"([^\"]+)\"", text))
            elif lower == "pyproject.toml":
                import tomllib

                data = tomllib.loads(text)
                project = data.get("project", {}) if isinstance(data, dict) else {}
                for value in project.get("dependencies", []) or []:
                    match = re.match(r"([A-Za-z0-9_.-]+)", str(value))
                    if match:
                        packages[rel].add(match.group(1).lower())
                for values in (project.get("optional-dependencies", {}) or {}).values():
                    for value in values or []:
                        match = re.match(r"([A-Za-z0-9_.-]+)", str(value))
                        if match:
                            packages[rel].add(match.group(1).lower())
                poetry = data.get("tool", {}).get("poetry", {}) if isinstance(data, dict) else {}
                for section in ("dependencies", "dev-dependencies"):
                    for key in (poetry.get(section, {}) or {}) if isinstance(poetry, dict) else []:
                        packages[rel].add(str(key).lower())
            elif lower.startswith("requirements") and lower.endswith(".txt") or lower == "constraints.txt":
                for line in text.splitlines():
                    match = re.match(r"^\s*([A-Za-z0-9_.-]+)", line.split("#", 1)[0])
                    if match:
                        packages[rel].add(match.group(1).lower().replace("_", "-"))
            elif lower == "pubspec.yaml":
                data = yaml.safe_load(text) or {}
                for section in ("dependencies", "dev_dependencies"):
                    if isinstance(data.get(section), dict):
                        packages[rel].update(str(k).lower() for k in data[section])
            elif lower in {"composer.json", "package.json"}:
                data = json.loads(text)
                for section in ("require", "require-dev", "dependencies", "devDependencies"):
                    if isinstance(data.get(section), dict):
                        packages[rel].update(str(k).lower() for k in data[section])
            elif lower == "gemfile":
                packages[rel].update(m.group(1).lower() for m in re.finditer(r"^\s*gem\s+['\"]([^'\"]+)['\"]", text, re.MULTILINE))
            elif lower in {"go.mod"}:
                packages[rel].update(re.findall(r"^\s*(?:require\s+)?([a-zA-Z0-9._-]+\.[a-zA-Z0-9._/-]+)\s+v", text, re.MULTILINE))
            elif lower == "cargo.toml":
                import tomllib

                data = tomllib.loads(text)
                for section in ("dependencies", "dev-dependencies", "build-dependencies"):
                    if isinstance(data.get(section), dict):
                        packages[rel].update(str(k).lower() for k in data[section])
            elif lower == "pom.xml":
                packages[rel].update(re.findall(r"<artifactId>\s*([^<\s]+)\s*</artifactId>", text))
            elif lower in {"build.gradle", "build.gradle.kts"}:
                packages[rel].update(re.findall(r"['\"]([^:'\"]+:[^:'\"]+):[^'\"]+['\"]", text))
            elif lower == "package.swift":
                packages[rel].update(re.findall(r"\.package\(\s*(?:name:\s*\"[^\"]+\",\s*)?url:\s*\"[^\"]*/([^/\"]+?)(?:\.git)?\"", text))
            elif lower == "cmakelists.txt":
                packages[rel].update(re.findall(r"find_package\(\s*([A-Za-z0-9_+-]+)", text, re.IGNORECASE))
        except Exception:
            # Malformed manifests are reported by dependency intelligence; discovery stays available.
            continue
    return packages


def _package_version(root: Path, manifest_files: list[str], keys: tuple[str, ...]) -> str | None:
    for rel in manifest_files:
        path = root / rel
        lower = path.name.lower()
        text = _read_text(path, 1_000_000) or ""
        if not text:
            continue
        if lower == "package.json":
            try:
                data = json.loads(text)
                for section in ("dependencies", "devDependencies"):
                    values = data.get(section, {}) if isinstance(data, dict) else {}
                    for key in keys:
                        if isinstance(values, dict) and key in values:
                            return str(values[key]).lstrip("^~=v")
            except ValueError:
                pass
        elif lower == "pyproject.toml":
            import tomllib

            try:
                data = tomllib.loads(text)
            except tomllib.TOMLDecodeError:
                continue
            for raw in (data.get("project", {}) or {}).get("dependencies", []) or []:
                match = re.match(r"([A-Za-z0-9_.-]+)\s*[<>=!~]+\s*([^;\s]+)", str(raw))
                if match and match.group(1).lower() in keys:
                    return match.group(2)
        elif lower == "pubspec.yaml":
            try:
                data = yaml.safe_load(text) or {}
            except yaml.YAMLError:
                continue
            for section in ("dependencies", "dev_dependencies"):
                for key in keys:
                    value = (data.get(section, {}) or {}).get(key) if isinstance(data.get(section), dict) else None
                    if isinstance(value, str) and re.match(r"\d", value):
                        return value
        elif lower in {"go.mod"}:
            for key in keys:
                match = re.search(rf"^\s*(?:require\s+)?{re.escape(key)}\s+(v[^\s]+)", text, re.MULTILINE)
                if match:
                    return match.group(1)
        elif lower == "cargo.toml":
            for key in keys:
                match = re.search(rf"^\s*{re.escape(key)}\s*=\s*[\"']?([^\"'\n]+)", text, re.MULTILINE)
                if match:
                    return match.group(1).strip("{} ")
    return None


def _tool(python_module: str | None, executable: str, name: str, kind: str, source: str, *, required: bool = False, command: list[str] | None = None, version: str | None = None) -> ToolCandidate:
    available = False
    cmd: list[str] = list(command or [executable])
    if python_module:
        available = importlib.util.find_spec(python_module) is not None or shutil.which(executable) is not None
        cmd = [sys.executable, "-m", python_module]
    else:
        available = shutil.which(executable) is not None
    return ToolCandidate(name=name, kind=kind, command=cmd, available=available, source=source, version=version, required=required)


def _discover_tools(root: Path, inventory: TechnologyInventory, manifests_by_dir: dict[str, list[str]]) -> list[ToolCandidate]:
    tools: dict[str, ToolCandidate] = {}
    languages = {lang.language for lang in inventory.languages}
    frameworks = {fw.name for fw in inventory.frameworks}
    all_manifests = [m for values in manifests_by_dir.values() for m in values]
    names = {Path(m).name.lower() for m in all_manifests}

    def add(tool: ToolCandidate) -> None:
        tools.setdefault(tool.name, tool)

    if "python" in languages or "pyproject.toml" in names or any(n.startswith("requirements") for n in names):
        add(_tool("pytest", "pytest", "pytest", "test", "Python project", required=False))
        add(_tool("ruff", "ruff", "ruff", "lint/format", "Python project"))
        add(_tool("mypy", "mypy", "mypy", "typecheck", "Python optional"))
        add(_tool("pyright", "pyright", "pyright", "typecheck", "Python optional"))
        add(_tool("bandit", "bandit", "bandit", "security", "Python optional"))
        if "Django" in frameworks or any(Path(m).name == "manage.py" for m in inventory_file_sample(root)):
            add(_tool(None, "python", "django-checks", "framework-check", "manage.py", command=[sys.executable, "manage.py", "check"]))
    if "javascript" in languages or "typescript" in languages or "package.json" in names:
        lock = "pnpm-lock.yaml" in names and "pnpm" or "yarn.lock" in names and "yarn" or "bun.lockb" in names and "bun" or "npm"
        add(_tool(None, lock, lock, "package-manager", "lockfile/manifest"))
        add(_tool(None, "node", "node", "runtime", "JavaScript project"))
        for module, exe, kind in ((None, "eslint", "lint"), (None, "prettier", "format"), (None, "tsc", "typecheck"), (None, "vitest", "test"), (None, "jest", "test"), (None, "playwright", "browser-test")):
            local = root / "node_modules" / ".bin" / (exe + (".cmd" if os.name == "nt" else ""))
            candidate = _tool(module, exe, exe, kind, "JS/TS project", command=[str(local)] if local.exists() else None)
            if local.exists():
                candidate.available = True
            add(candidate)
    if "dart" in languages or "pubspec.yaml" in names:
        add(_tool(None, "dart", "dart", "runtime", "Dart SDK/Flutter project"))
        add(_tool(None, "flutter", "flutter", "runtime/build/test", "Flutter project"))
    if "go" in languages or "go.mod" in names:
        for exe, kind in (("go", "build/test/runtime"), ("gofmt", "format"), ("staticcheck", "lint")):
            add(_tool(None, exe, exe, kind, "go.mod"))
    if "rust" in languages or "cargo.toml" in names:
        for exe, kind in (("cargo", "build/test"), ("cargo-clippy", "lint"), ("rustfmt", "format"), ("cargo-audit", "security")):
            add(_tool(None, exe, exe, kind, "Cargo.toml"))
    if {"java", "kotlin"} & languages or any(n in {"pom.xml", "build.gradle", "build.gradle.kts"} for n in names):
        for exe, kind in (("mvn", "build/test"), ("gradle", "build/test"), ("javac", "compiler"), ("kotlinc", "compiler"), ("checkstyle", "lint"), ("detekt", "lint"), ("ktlint", "format/lint")):
            add(_tool(None, exe, exe, kind, "JVM manifest"))
    if {"c", "cpp", "objective-c"} & languages:
        for exe, kind in (("cmake", "build"), ("ninja", "build"), ("make", "build"), ("ctest", "test"), ("clang", "compiler"), ("gcc", "compiler"), ("clang-tidy", "lint"), ("g++", "compiler")):
            add(_tool(None, exe, exe, kind, "C/C++ sources"))
    if {"csharp", "fsharp"} & languages or any(n.endswith((".csproj", ".fsproj", ".sln")) for n in names):
        add(_tool(None, "dotnet", "dotnet", "build/test/runtime", ".NET project"))
    if "php" in languages or "composer.json" in names:
        for exe, kind in (("php", "runtime"), ("composer", "package-manager"), ("phpunit", "test"), ("phpstan", "lint"), ("psalm", "lint")):
            add(_tool(None, exe, exe, kind, "PHP project"))
    if "ruby" in languages or "gemfile" in names:
        for exe, kind in (("ruby", "runtime"), ("bundle", "package-manager"), ("rspec", "test"), ("rubocop", "lint"), ("bundler-audit", "security")):
            add(_tool(None, exe, exe, kind, "Ruby project"))
    if "swift" in languages or "package.swift" in names:
        for exe, kind in (("swift", "build/test"), ("swiftlint", "lint"), ("xcodebuild", "build/test")):
            add(_tool(None, exe, exe, kind, "Swift package"))
    if {"sql", "plsql", "tsql", "plpgsql"} & languages:
        for exe, kind in (("sqlfluff", "lint"), ("sqlite3", "database"), ("psql", "database")):
            add(_tool(None, exe, exe, kind, "SQL sources"))
    if languages & {"solidity", "vyper", "move", "cairo"}:
        for exe, kind in (("forge", "build/test"), ("solc", "compiler"), ("vyper", "compiler"), ("aptos", "build/test"), ("sui", "build/test")):
            add(_tool(None, exe, exe, kind, "Smart-contract sources"))
    if "gdscript" in languages or "project.godot" in names:
        for exe, kind in (("godot", "runtime/test"), ("gdlint", "lint"), ("gdformat", "format")):
            add(_tool(None, exe, exe, kind, "Godot project"))
    if "bash" in languages or "powershell" in languages:
        for exe, kind in (("shellcheck", "lint"), ("pwsh", "runtime")):
            add(_tool(None, exe, exe, kind, "Shell scripts"))
    return sorted(tools.values(), key=lambda t: t.name)


def inventory_file_sample(root: Path) -> list[str]:
    """Small helper for tool discovery without forcing a full second scan."""
    path = root / "manage.py"
    return ["manage.py"] if path.is_file() else []


def discover_inventory(root: str | Path, *, registry: AdapterRegistry | LanguageRegistry | None = None, max_files: int = 20000, max_bytes: int = 800_000) -> TechnologyInventory:
    root_path = Path(root).expanduser().resolve()
    if not root_path.is_dir():
        raise FileNotFoundError(f"project root does not exist: {root_path}")
    lang_registry = registry if isinstance(registry, LanguageRegistry) else DEFAULT_LANGUAGE_REGISTRY
    adapters = registry if isinstance(registry, AdapterRegistry) else AdapterRegistry(builtins=True)
    inventory = TechnologyInventory(root=str(root_path), generated_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    files: list[str] = []
    categories: Counter[str] = Counter()
    language_files: dict[str, dict[str, Any]] = defaultdict(lambda: {"source_files": 0, "test_files": 0, "config_files": 0, "generated_files": 0, "vendor_files": 0, "doc_files": 0, "weight": 0.0})
    source_cache: dict[str, str] = {}
    for current, dirs, names in os.walk(root_path):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and d not in {".git", ".hg", ".svn", ".tox", ".nox"})
        base = Path(current)
        for name in sorted(names):
            path = base / name
            rel = path.relative_to(root_path).as_posix()
            files.append(rel)
            if len(files) >= max_files:
                inventory.notes.append(f"file limit reached at {max_files}; discovery coverage is partial")
                break
            if path.is_symlink():
                inventory.skipped_files += 1
                continue
            try:
                size = path.stat().st_size
            except OSError:
                inventory.skipped_files += 1
                continue
            if size > max_bytes:
                categories["oversized"] += 1
                inventory.skipped_files += 1
                continue
            category = _classify(rel)
            if category in {"generated", "vendor"}:
                lang = lang_registry.detect(rel)
                bucket = language_files[lang]
                if category == "generated":
                    bucket["generated_files"] += 1
                    inventory.generated_files.append(rel)
                else:
                    bucket["vendor_files"] += 1
                    inventory.vendor_files.append(rel)
                categories[category] += 1
                continue
            if category == "assets":
                # Static assets are counted separately even when their container format is binary.
                categories["assets"] += 1
                continue
            # Read only potentially textual relevant files (bounded).
            data = b""
            try:
                with path.open("rb") as handle:
                    data = handle.read(4096)
            except OSError:
                inventory.skipped_files += 1
                continue
            if b"\x00" in data:
                categories["binary"] += 1
                continue
            text = None
            if category in {"source", "tests", "config", "infra"} or Path(rel).suffix.lower() in {".yaml", ".yml", ".m"}:
                text = _read_text(path, min(max_bytes, 500_000))
            if text is None and category in {"source", "tests"}:
                categories["binary"] += 1
                continue
            language = lang_registry.detect(rel, text)
            categories[category] += 1
            if category in {"source", "tests", "config", "infra", "docs"} and language != "unknown":
                bucket = language_files[language]
                if category == "source":
                    bucket["source_files"] += 1
                    weight = 3.0
                    if language in {"json", "yaml", "toml", "xml", "ini", "markdown", "text", "rst"}:
                        weight = 0.25
                    elif language in {"dockerfile", "hcl", "terraform", "nix"}:
                        weight = 0.4
                    elif language in {"html", "css", "scss", "sass", "less"}:
                        weight = 0.8
                    bucket["weight"] += weight
                    if text is not None and len(text) <= 250_000:
                        source_cache[rel] = text
                elif category == "tests":
                    bucket["test_files"] += 1
                    bucket["weight"] += 0.25
                elif category == "config":
                    bucket["config_files"] += 1
                elif category == "docs":
                    bucket["doc_files"] += 1
        if len(files) >= max_files:
            break
    inventory.file_counts = dict(sorted(categories.items()))

    # ---- components by manifest boundary
    manifest_dirs = _manifest_dirs(files)
    component_dirs = sorted(manifest_dirs, key=lambda d: (d.count("/"), d))
    comp_files: dict[str, list[str]] = defaultdict(list)
    for rel in files:
        if _classify(rel) in {"generated", "vendor"}:
            continue
        comp_files[_nearest_component(rel, component_dirs)].append(rel)

    # ---- package names per component from manifests
    comp_packages: dict[str, set[str]] = {}
    for directory in component_dirs:
        manifests = manifest_dirs.get(directory, [])
        comp_packages[directory] = set().union(*_manifest_packages(root_path, manifests).values()) if manifests else set()

    def source_language_set(directory: str) -> set[str]:
        result: set[str] = set()
        for rel in comp_files.get(directory, []):
            category = _classify(rel)
            if category not in {"source", "tests"}:
                continue
            lang = lang_registry.detect(rel, source_cache.get(rel))
            if lang not in {"unknown", "json", "yaml", "toml", "xml", "ini", "markdown", "text", "rst"}:
                result.add(lang)
        return result

    for directory in component_dirs:
        rels = comp_files.get(directory, [])
        manifests = manifest_dirs.get(directory, [])
        packages = comp_packages[directory]
        comp_lang_counts: Counter[str] = Counter()
        for rel in rels:
            if _classify(rel) not in {"source", "tests"}:
                continue
            lang = lang_registry.detect(rel, source_cache.get(rel))
            if lang not in {"unknown", "json", "yaml", "toml", "xml", "ini", "markdown", "text", "rst"}:
                comp_lang_counts[lang] += 1
        comp = ProjectComponent(
            id="component:" + (directory or "."),
            path=directory or ".",
            manifests=manifests,
            languages=[lang for lang, _ in comp_lang_counts.most_common()],
        )
        # Framework evidence is coupled to source imports/distinctive config, never manifest-only.
        for rule in _FRAMEWORK_RULES:
            adapter_langs = set()
            adapter = adapters.get(str(rule["id"]))
            if adapter:
                adapter_langs = set(adapter.metadata.languages) | ({"javascript"} if "typescript" in adapter.metadata.languages else set())
            if source_language_set(directory) and not (source_language_set(directory) & adapter_langs) and not (str(rule["id"]) == "javascript_typescript" and source_language_set(directory) & {"javascript", "typescript"}):
                continue
            if str(rule["id"]) == "java_kotlin":
                adapter_langs |= {"java", "kotlin"}
            if str(rule["id"]) == "c_cpp":
                adapter_langs |= {"c", "cpp", "objective-c"}
            if str(rule["id"]) == "python":
                adapter_langs = {"python"}
            if str(rule["id"]) == "dart":
                adapter_langs = {"dart"}
            if str(rule["id"]) == "go":
                adapter_langs = {"go"}
            if str(rule["id"]) == "rust":
                adapter_langs = {"rust"}
            if str(rule["id"]) == "csharp":
                adapter_langs = {"csharp", "fsharp"}
            matched_source: list[str] = []
            matched_config: list[str] = []
            for rel in rels:
                path = Path(rel)
                if any(path.name == marker or path.as_posix().endswith("/" + marker) for marker in rule.get("files", ())):
                    matched_config.append(f"distinctive file: {rel}")
                if path.suffix.lower() in rule.get("exts", ()):
                    matched_config.append(f"file type: {rel}")
                if _classify(rel) not in {"source", "tests"}:
                    continue
                lang = lang_registry.detect(rel, source_cache.get(rel))
                if lang not in adapter_langs and not (str(rule["id"]) == "javascript_typescript" and lang in {"javascript", "typescript"}) and not (str(rule["id"]) == "smart_contracts" and lang == "solidity"):
                    continue
                text = source_cache.get(rel, "")
                for pattern in rule.get("source", ()):
                    if re.search(pattern, text, re.MULTILINE):
                        matched_source.append(f"{rel}: matches {pattern}")
                        break
            matched_packages = sorted(p for p in packages if any(p == key or p.startswith(key + "/") or key in p for key in rule.get("manifest", ())))
            if not matched_source and not matched_config:
                continue
            confidence = "high" if matched_source or any("distinctive file" in item or "file type" in item for item in matched_config) else "medium"
            evidence = (matched_source[:4] + matched_config[:2] + [f"manifest dependency: {p}" for p in matched_packages[:3]])
            version = _package_version(root_path, manifests, tuple(rule.get("manifest", ())))
            entry = FrameworkEvidence(name=str(rule["name"]), language=str(rule["id"]), confidence=confidence, source=evidence, version=version)
            if not any(fw.name == entry.name and fw.language == entry.language for fw in inventory.frameworks):
                inventory.frameworks.append(entry)
            if entry.name not in comp.frameworks:
                comp.frameworks.append(entry.name)
        # Package manager and build system hints (manifest evidence).
        for rel in manifests:
            name = Path(rel).name.lower()
            if name == "package.json":
                lock_names = {Path(m).name.lower() for m in manifests}
                manager = "pnpm" if "pnpm-lock.yaml" in lock_names else "yarn" if "yarn.lock" in lock_names else "bun" if "bun.lockb" in lock_names else "npm"
                comp.package_managers.append(manager)
            elif name in {"requirements.txt", "pyproject.toml"}:
                comp.package_managers.append("pip")
            elif name == "pubspec.yaml":
                comp.package_managers.append("pub")
            elif name == "go.mod":
                comp.package_managers.append("go modules")
                comp.build_systems.append("go")
            elif name == "cargo.toml":
                comp.package_managers.append("cargo")
                comp.build_systems.append("cargo")
            elif name in {"pom.xml"}:
                comp.package_managers.append("maven")
                comp.build_systems.append("maven")
            elif name in {"build.gradle", "build.gradle.kts"}:
                comp.package_managers.append("gradle")
                comp.build_systems.append("gradle")
            elif name == "cmakelists.txt":
                comp.build_systems.append("cmake")
            elif name == "makefile":
                comp.build_systems.append("make")
            elif name == "composer.json":
                comp.package_managers.append("composer")
            elif name == "gemfile":
                comp.package_managers.append("bundler")
            elif name == "package.swift":
                comp.package_managers.append("swiftpm")
                comp.build_systems.append("swiftpm")
            elif name.endswith(".csproj"):
                comp.build_systems.append("msbuild")
        comp.package_managers = sorted(set(comp.package_managers))
        comp.build_systems = sorted(set(comp.build_systems))
        inventory.components.append(comp)

    # ---- languages with weighted source score
    for language, counts in language_files.items():
        if language == "unknown":
            continue
        adapter_list = adapters.for_language(language)
        best = max((adapter.support_level() for adapter in adapter_list), default=1)
        parser = "tree-sitter/AST" if any(a.capabilities.semantic for a in adapter_list) else "lexical" if adapter_list else "none"
        inventory.languages.append(
            LanguageUsage(
                language=language,
                source_files=counts["source_files"],
                test_files=counts["test_files"],
                config_files=counts["config_files"],
                generated_files=counts["generated_files"],
                vendor_files=counts["vendor_files"],
                doc_files=counts["doc_files"],
                source_weight=round(counts["weight"], 2),
                support_level=int(best),
                parser=parser,
            )
        )
    inventory.languages.sort(key=lambda item: (-item.source_weight, -item.source_files, item.language))
    weighted = [lang for lang in inventory.languages if lang.source_files > 0 and lang.language not in {"dockerfile", "json", "yaml", "toml", "xml", "ini", "markdown", "text", "rst"}]
    if weighted:
        inventory.primary_language = weighted[0].language
    source_weighted = [lang for lang in inventory.languages if lang.source_weight > 0 and lang.source_files > 0]
    if not inventory.primary_language and source_weighted:
        inventory.primary_language = source_weighted[0].language
    code_like = [lang for lang in weighted if lang.language not in {"css", "scss", "sass", "less", "html", "graphql", "sql", "plsql", "tsql", "plpgsql"} or lang.source_files >= 2]
    inventory.is_polyglot = len([lang for lang in code_like if lang.source_files > 0]) >= 2
    if inventory.is_polyglot:
        inventory.notes.append("Multiple programming languages have first-class source files; classified as polyglot.")
    if not inventory.languages:
        inventory.notes.append("No recognized source/configuration language was found.")
    inventory.tools = _discover_tools(root_path, inventory, manifest_dirs)
    return inventory


__all__ = ["discover_inventory"]
