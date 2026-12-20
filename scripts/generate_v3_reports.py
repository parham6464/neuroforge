"""Generate the polyglot maturity report from a fresh isolated conformance run.

Usage: python scripts/generate_v3_reports.py [--project D:\\neuroforge]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from neuroforge import __version__  # noqa: E402
from neuroforge.universal import discover_inventory  # noqa: E402
from neuroforge.universal.conformance import run_registry_conformance  # noqa: E402
from neuroforge.universal.discovery import _FRAMEWORK_RULES  # noqa: E402
from neuroforge.universal.registry import BUILTIN_LANGUAGES  # noqa: E402


def build(root: Path) -> tuple[str, dict]:
    started = time.perf_counter()
    reports = run_registry_conformance(run_native=True, run_repairs=True)
    elapsed = time.perf_counter() - started
    inv = discover_inventory(root)
    poly = root / "examples" / "polyglot_fixtures"
    fixture_times = {}
    fixture_inventory = {}
    if poly.is_dir():
        for folder in sorted(p for p in poly.iterdir() if p.is_dir()):
            t0 = time.perf_counter()
            i = discover_inventory(folder)
            fixture_times[folder.name] = round((time.perf_counter() - t0) * 1000, 1)
            fixture_inventory[folder.name] = {
                "primary_language": i.primary_language,
                "is_polyglot": i.is_polyglot,
                "frameworks": [f.name for f in i.frameworks],
                "components": len(i.components),
        }
    data = {
        "generated_for_version": __version__,
        "project": str(root),
        "conformance_duration_seconds": round(elapsed, 2),
        "reports": [r.to_dict() for r in reports],
        "detected_project_languages": [
            {"language": item.language, "source_files": item.source_files, "test_files": item.test_files}
            for item in inv.languages
            if item.source_files or item.test_files
        ],
        "framework_coverage_count": len(_FRAMEWORK_RULES),
        "recognized_language_specs": len(BUILTIN_LANGUAGES),
        "fixture_discovery_ms": fixture_times,
        "fixture_inventory": fixture_inventory,
    }
    return render(root, data), data


def render(root: Path, data: dict) -> str:
    reports = data["reports"]
    rows = [r["maturity"] for r in reports]
    recognized = sum(1 for row in rows if next(c for c in row["capabilities"] if c["capability"] == "recognition")["status"] == "SUPPORTED")
    parsed = [row["adapter_id"] for row in rows if next(c for c in row["capabilities"] if c["capability"] == "parsing")["status"] in {"SUPPORTED", "PARTIAL"}]
    semantic = [row["adapter_id"] for row in rows if next(c for c in row["capabilities"] if c["capability"] == "semantic")["status"] == "SUPPORTED"]
    native_supported = [row["adapter_id"] for row in rows if next(c for c in row["capabilities"] if c["capability"] == "native_execution")["status"] == "SUPPORTED"]
    native_blocked = [row["adapter_id"] for row in rows if next(c for c in row["capabilities"] if c["capability"] == "native_execution")["status"] == "BLOCKED"]
    native_not_run = [row["adapter_id"] for row in rows if next(c for c in row["capabilities"] if c["capability"] == "native_execution")["status"] == "NOT_RUN"]
    autonomous = [row["adapter_id"] for row in rows if next(c for c in row["capabilities"] if c["capability"] == "autonomous_engineering")["status"] == "SUPPORTED"]
    lines = [
        "# NeuroForge Universal Polyglot Support Report",
        "",
        f"Generated for NeuroForge `{data['generated_for_version']}` from a fresh isolated conformance run. Project: `{root}`.",
        "",
        "> Official maturity is evidence-based. Registration and name recognition never imply parsing, semantic analysis, native execution, or autonomous repair. L4/L5 are SUPPORTED only after real isolated probes passed in this run.",
        "",
        "## Executive counts",
        "",
        f"- **Language specifications recognized (registry):** {data['recognized_language_specs']}",
        f"- **Built-in adapters with L1 recognition conformant:** {recognized} / {len(rows)}",
        f"- **Adapters with L2 structural parsing (SUPPORTED or PARTIAL):** {', '.join(parsed) or 'none'}",
        f"- **Adapters with L3 semantic intelligence SUPPORTED:** {', '.join(semantic) or 'none'}",
        f"- **Adapters with L4 native execution SUPPORTED in this environment:** {', '.join(native_supported) or 'none'}",
        f"- **L4 declared but BLOCKED by missing native tool:** {', '.join(native_blocked) or 'none'}",
        f"- **L4 declared, tool present/declared but no isolated execution probe:** {', '.join(native_not_run) or 'none'}",
        f"- **Adapters with L5 autonomous engineering SUPPORTED:** {', '.join(autonomous) or 'none'}",
        f"- **Framework detection rules with source/config evidence:** {data['framework_coverage_count']}",
        f"- **Fresh conformance wall time:** {data['conformance_duration_seconds']} seconds",
        "",
        "## Per-adapter official maturation matrix",
        "",
        "| Adapter | Declared version | Official level | Status | L1 Recognition | L2 Parsing | L3 Semantic | L4 Native Execution | L5 Autonomous | Toolchain version | Tested version |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        caps = {c["capability"]: c for c in row["capabilities"]}
        tool = caps["native_execution"].get("toolchain_version") or "n/a"
        tested = caps["native_execution"].get("tested_version") or "n/a"
        lines.append(
            f"| {row['display_name']} (`{row['adapter_id']}`) | {row['declared_version']} | {row['level_name']} | {row['status']} | "
            f"{caps['recognition']['status']} | {caps['parsing']['status']} | {caps['semantic']['status']} | {caps['native_execution']['status']} | {caps['autonomous_engineering']['status']} | {tool} | {tested} |"
        )
    lines += [
        "",
        "## Languages recognized",
        "",
        f"`neuroforge.universal.registry` registers {data['recognized_language_specs']} language/dialect specifications covering general-purpose, web/application, game/graphics, infrastructure/configuration and smart-contract targets listed in `docs/POLYGLOT_AND_MATURITY.md`.",
        "",
        "## Languages parsed and indexed",
        "",
        "- **L2 parsing:** " + ", ".join(parsed) + ". Structural parsing for Python, JS/TS and Dart uses AST/Tree-sitter-backed analyzers; generic adapters are explicitly lexical and do not claim semantic support.",
        "- **L3 semantic/indexed:** Python, JavaScript/TypeScript and Dart. They implement symbols, imports, route/API extraction and cross-language `api_contract` edges where available. Other adapters are indexed with conservative lexical symbols only (or recognition-only where parsing is NOT_SUPPORTED).",
        "- SQL and shell/PowerShell are recognition-only in conformance (no structural parser claimed).",
        "",
        "## Native build and test support",
        "",
        "- Native command discovery is manifest/script driven; NeuroForge never auto-installs tools. Supported check discovery currently covers Python/Django (pytest, ruff, configured mypy/pyright, Django check/migrations), JS/TS (package scripts, local ESLint/Prettier/tsc/vitest/jest/node:test), Dart/Flutter (analyze/test/format), Go (vet/build/test), Rust (check/test/clippy/fmt), Maven/Gradle test, .NET build/test, CMake/CTest, Composer/PHPUnit, Bundler/RSpec/RuboCop, SwiftPM, Foundry, Godot headless check and sqlfluff when configured.",
        "- **Actual L4 conformance probes executed in this run:** " + (", ".join(native_supported) or "none") + ".",
        "- Python probe runs an isolated pytest fixture; JS/TS runs `node --test`; Dart (when SDK present) runs real `dart analyze`; Go (when toolchain present) runs isolated `go test`; C/C++ (when gcc/clang present) compiles and executes an isolated C probe. Other declared native toolchains remain NOT_RUN or BLOCKED without an execution probe.",
        "- Native build (compilation/package build) is not individually conformance-verified for every adapter; check discovery and blocking behaviour are tested, and tool presence is never promoted to L4 SUPPORTED.",
        "",
        "## Autonomous repair support",
        "",
        "- **L5 SUPPORTED:** " + (", ".join(autonomous) or "none") + ". The Python conformance probe reproduces a failing UTF-8 BOM regression test, lets the transactional RepairEngine propose/apply/validate/review, runs targeted `py_compile` and broader `pytest`, and confirms the test passes with BOM removed.",
        "- The repair engine also implements AST-based unused-import cleanup and same-major advisory dependency pin updates with mandatory rollback on failed/absent verification; their provider tests exist, but the L5 probe currently covers the BOM defect class only.",
        "- No L5 claim is made for arbitrary business-rule fixes, feature generation, UI repair, performance optimization, other languages or major dependency upgrades.",
        "",
        "## Framework coverage",
        "",
        f"{data['framework_coverage_count']} evidence-coupled rules: Django, FastAPI, Flask, Pyramid; React, Next.js, Vue, Nuxt, Angular, Svelte, Astro, Express, NestJS, React Native, Electron, Tauri; Flutter; Gin, Fiber; Actix, Axum, Rocket, Bevy; Spring Boot, Android SDK, Jetpack Compose; ASP.NET Core, .NET MAUI, Avalonia, Unity; Unreal Engine, Qt, GTK; Laravel, Symfony; Ruby on Rails; SwiftUI, UIKit; Godot; Foundry (Solidity). A manifest dependency alone is not treated as proof of active framework use.",
        "",
        "## Fixture detection evidence",
        "",
        "| Fixture | Primary language | Polyglot | Frameworks | Components | Discovery ms |",
        "|---|---|---|---|---|---|",
    ]
    for name, info in sorted(data["fixture_inventory"].items()):
        lines.append(f"| `{name}` | {info['primary_language']} | {info['is_polyglot']} | {', '.join(info['frameworks']) or 'none'} | {info['components']} | {data['fixture_discovery_ms'].get(name, 'n/a')} |")
    lines += [
        "",
        "The mixed fixture (`api` Flask/Python, `web` React/JSX, `mobile` Flutter/Dart) is classified as polyglot with separate components rather than forced into one primary language.",
        "",
        "## Newly implemented adapters and extension points",
        "",
        "- Formal `LanguageAdapter` contract and `AdapterRegistry` with capability validation, safe call isolation, opt-in entry-point discovery (`neuroforge.adapters`) and explicit no-project-auto-load policy.",
        "- Built-in lazy adapters: Python, JavaScript/TypeScript, Dart, Go, Rust, Java/Kotlin, C/C++/Objective-C, C#/F#, PHP, Ruby, Swift, SQL dialects, smart contracts, GDScript/Godot, Shell/PowerShell (15 adapters).",
        "- Weighted polyglot inventory, framework evidence, toolchain candidate discovery, recursive polyglot dependency intelligence, official L1-L5 maturity models and isolated conformance suite.",
        "- Adding a new language does not modify the mission state machine; register a new adapter and add fixtures/conformance checks. Automatic generation of new adapters for unfamiliar languages is not implemented (documented limitation).",
        "",
        "## Performance impact",
        "",
        f"- Full isolated conformance run (including native and repair probes, with temp fixture cleanup): {data['conformance_duration_seconds']} s.",
        "- Per-fixture weighted discovery times are shown above; they are single-run wall-clock measurements on this machine and are not a benchmark claim.",
        "- Codebase indexing remains incremental by SHA-256; weighted discovery is a separate single-pass discovery layer and reads only bounded textual prefixes for classification.",
        "- Dart/Go/Python native probes spawned subprocesses only in temporary directories; project files were not modified.",
        "",
        "## Known limitations",
        "",
        "- Semantic analysis is limited to Python, JS/TS and Dart built-ins; all other adapters are lexical or recognition-only as listed above.",
        "- No structural SQL parser, no JVM/.NET/PHP/Ruby/Swift/smart-contract native execution probe yet; unavailable toolchains report BLOCKED/NOT_RUN, never SUPPORTED.",
        "- JS/TS and Dart semantic parsing relies on optional Tree-sitter wheels with regex fallback when absent; reduced coverage applies in fallback mode.",
        "- Monorepo component detection is manifest-boundary based; unusual project layouts or manifest-less applications attach to the root component.",
        "- Version range solving across ecosystems and automatic adapter synthesis are not claimed.",
        "- Conformance L5 verifies a single isolated Python BOM defect class; it is not proof of general-purpose autonomous coding.",
        "",
        "## Reproduce",
        "",
        "```powershell",
        ".venv\\Scripts\\python.exe -m pytest -q tests/test_universal.py tests/test_fixtures_v3.py tests/test_maturity_identity.py tests/test_dynamic_quality.py tests/test_repair_engine.py tests/test_mission.py",
        ".venv\\Scripts\\python.exe scripts\\generate_v3_reports.py",
        ".venv\\Scripts\\python.exe -m neuroforge maturity --native --repairs --json",
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default=str(REPO_ROOT))
    args = parser.parse_args()
    root = Path(args.project).resolve()
    markdown, data = build(root)
    local_dir = root / ".neuroforge" / "reports"
    local_dir.mkdir(parents=True, exist_ok=True)
    (local_dir / "UNIVERSAL_POLYGLOT_SUPPORT_REPORT.md").write_text(markdown, encoding="utf-8")
    docs = root / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "UNIVERSAL_POLYGLOT_SUPPORT_REPORT.md").write_text(markdown, encoding="utf-8")
    evidence = docs / "evidence" / "polyglot_conformance.json"
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"markdown": str(local_dir / "UNIVERSAL_POLYGLOT_SUPPORT_REPORT.md"), "tracked_docs": str(docs / "UNIVERSAL_POLYGLOT_SUPPORT_REPORT.md"), "evidence": str(evidence), "duration_s": data["conformance_duration_seconds"], "native_supported": [r["maturity"]["adapter_id"] for r in data["reports"] if next(c for c in r["maturity"]["capabilities"] if c["capability"] == "native_execution")["status"] == "SUPPORTED"], "autonomous": [r["maturity"]["adapter_id"] for r in data["reports"] if next(c for c in r["maturity"]["capabilities"] if c["capability"] == "autonomous_engineering")["status"] == "SUPPORTED"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
