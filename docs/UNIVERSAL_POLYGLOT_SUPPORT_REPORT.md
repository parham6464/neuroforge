# NeuroForge Universal Polyglot Support Report

Generated for NeuroForge `0.3.0` from a fresh isolated conformance run. Project: `D:\neuroforge`.

> Official maturity is evidence-based. Registration and name recognition never imply parsing, semantic analysis, native execution, or autonomous repair. L4/L5 are SUPPORTED only after real isolated probes passed in this run.

## Executive counts

- **Language specifications recognized (registry):** 73
- **Built-in adapters with L1 recognition conformant:** 15 / 15
- **Adapters with L2 structural parsing (SUPPORTED or PARTIAL):** python, javascript_typescript, dart, go, rust, java_kotlin, c_cpp, csharp, php, ruby, swift, smart_contracts, gdscript
- **Adapters with L3 semantic intelligence SUPPORTED:** python, javascript_typescript, dart
- **Adapters with L4 native execution SUPPORTED in this environment:** python, javascript_typescript, dart
- **L4 declared but BLOCKED by missing native tool:** go, rust, c_cpp, swift, gdscript
- **L4 declared, tool present/declared but no isolated execution probe:** java_kotlin, csharp
- **Adapters with L5 autonomous engineering SUPPORTED:** python
- **Framework detection rules with source/config evidence:** 40
- **Fresh conformance wall time:** 181.04 seconds

## Per-adapter official maturation matrix

| Adapter | Declared version | Official level | Status | L1 Recognition | L2 Parsing | L3 Semantic | L4 Native Execution | L5 Autonomous | Toolchain version | Tested version |
|---|---|---|---|---|---|---|---|---|---|---|
| Python (`python`) | 3.0.0 | L5 Autonomous Engineering | SUPPORTED | SUPPORTED | SUPPORTED | SUPPORTED | SUPPORTED | SUPPORTED | Python 3.13.3 | pytest 9.2.0 |
| JavaScript / TypeScript (`javascript_typescript`) | 3.0.0 | L4 Native Engineering Execution | PARTIAL | SUPPORTED | SUPPORTED | SUPPORTED | SUPPORTED | NOT_RUN | v22.11.0 | node v22.11.0 |
| Dart / Flutter (`dart`) | 3.0.0 | L4 Native Engineering Execution | SUPPORTED | SUPPORTED | SUPPORTED | SUPPORTED | SUPPORTED | NOT_SUPPORTED | Dart SDK version: 3.6.0-216.1.beta (beta) (Wed Sep 4 14:34:46 2024 -0700) on "windows_x64" | Dart SDK version: 3.6.0-216.1.beta (beta) (Wed Sep 4 14:34:46 2024 -0700) on "windows_x64" |
| Go (`go`) | 3.0.0 | L2 Parsing | PARTIAL | SUPPORTED | SUPPORTED | NOT_SUPPORTED | BLOCKED | NOT_SUPPORTED | n/a | n/a |
| Rust (`rust`) | 3.0.0 | L2 Parsing | PARTIAL | SUPPORTED | SUPPORTED | NOT_SUPPORTED | BLOCKED | NOT_SUPPORTED | n/a | n/a |
| Java / Kotlin (`java_kotlin`) | 3.0.0 | L2 Parsing | PARTIAL | SUPPORTED | SUPPORTED | NOT_SUPPORTED | NOT_RUN | NOT_SUPPORTED | n/a | n/a |
| C / C++ (`c_cpp`) | 3.0.0 | L2 Parsing | PARTIAL | SUPPORTED | SUPPORTED | NOT_SUPPORTED | BLOCKED | NOT_SUPPORTED | n/a | n/a |
| C# / .NET (`csharp`) | 3.0.0 | L1 Recognition | PARTIAL | SUPPORTED | PARTIAL | NOT_SUPPORTED | NOT_RUN | NOT_SUPPORTED | n/a | n/a |
| PHP (`php`) | 3.0.0 | L2 Parsing | SUPPORTED | SUPPORTED | SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | n/a | n/a |
| Ruby (`ruby`) | 3.0.0 | L2 Parsing | SUPPORTED | SUPPORTED | SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | n/a | n/a |
| Swift (`swift`) | 3.0.0 | L2 Parsing | PARTIAL | SUPPORTED | SUPPORTED | NOT_SUPPORTED | BLOCKED | NOT_SUPPORTED | n/a | n/a |
| SQL (`sql`) | 3.0.0 | L1 Recognition | SUPPORTED | SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | n/a | n/a |
| Solidity / Vyper / Move / Cairo (`smart_contracts`) | 3.0.0 | L2 Parsing | SUPPORTED | SUPPORTED | SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | n/a | n/a |
| GDScript / Godot (`gdscript`) | 3.0.0 | L2 Parsing | PARTIAL | SUPPORTED | SUPPORTED | NOT_SUPPORTED | BLOCKED | NOT_SUPPORTED | n/a | n/a |
| Shell and PowerShell (`shell`) | 3.0.0 | L1 Recognition | SUPPORTED | SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | n/a | n/a |

## Languages recognized

`neuroforge.universal.registry` registers 73 language/dialect specifications covering general-purpose, web/application, game/graphics, infrastructure/configuration and smart-contract targets listed in `docs/POLYGLOT_AND_MATURITY.md`.

## Languages parsed and indexed

- **L2 parsing:** python, javascript_typescript, dart, go, rust, java_kotlin, c_cpp, csharp, php, ruby, swift, smart_contracts, gdscript. Structural parsing for Python, JS/TS and Dart uses AST/Tree-sitter-backed analyzers; generic adapters are explicitly lexical and do not claim semantic support.
- **L3 semantic/indexed:** Python, JavaScript/TypeScript and Dart. They implement symbols, imports, route/API extraction and cross-language `api_contract` edges where available. Other adapters are indexed with conservative lexical symbols only (or recognition-only where parsing is NOT_SUPPORTED).
- SQL and shell/PowerShell are recognition-only in conformance (no structural parser claimed).

## Native build and test support

- Native command discovery is manifest/script driven; NeuroForge never auto-installs tools. Supported check discovery currently covers Python/Django (pytest, ruff, configured mypy/pyright, Django check/migrations), JS/TS (package scripts, local ESLint/Prettier/tsc/vitest/jest/node:test), Dart/Flutter (analyze/test/format), Go (vet/build/test), Rust (check/test/clippy/fmt), Maven/Gradle test, .NET build/test, CMake/CTest, Composer/PHPUnit, Bundler/RSpec/RuboCop, SwiftPM, Foundry, Godot headless check and sqlfluff when configured.
- **Actual L4 conformance probes executed in this run:** python, javascript_typescript, dart.
- Python probe runs an isolated pytest fixture; JS/TS runs `node --test`; Dart (when SDK present) runs real `dart analyze`; Go (when toolchain present) runs isolated `go test`; C/C++ (when gcc/clang present) compiles and executes an isolated C probe. Other declared native toolchains remain NOT_RUN or BLOCKED without an execution probe.
- Native build (compilation/package build) is not individually conformance-verified for every adapter; check discovery and blocking behaviour are tested, and tool presence is never promoted to L4 SUPPORTED.

## Autonomous repair support

- **L5 SUPPORTED:** python. The Python conformance probe reproduces a failing UTF-8 BOM regression test, lets the transactional RepairEngine propose/apply/validate/review, runs targeted `py_compile` and broader `pytest`, and confirms the test passes with BOM removed.
- The repair engine also implements AST-based unused-import cleanup and same-major advisory dependency pin updates with mandatory rollback on failed/absent verification; their provider tests exist, but the L5 probe currently covers the BOM defect class only.
- No L5 claim is made for arbitrary business-rule fixes, feature generation, UI repair, performance optimization, other languages or major dependency upgrades.

## Framework coverage

40 evidence-coupled rules: Django, FastAPI, Flask, Pyramid; React, Next.js, Vue, Nuxt, Angular, Svelte, Astro, Express, NestJS, React Native, Electron, Tauri; Flutter; Gin, Fiber; Actix, Axum, Rocket, Bevy; Spring Boot, Android SDK, Jetpack Compose; ASP.NET Core, .NET MAUI, Avalonia, Unity; Unreal Engine, Qt, GTK; Laravel, Symfony; Ruby on Rails; SwiftUI, UIKit; Godot; Foundry (Solidity). A manifest dependency alone is not treated as proof of active framework use.

## Fixture detection evidence

| Fixture | Primary language | Polyglot | Frameworks | Components | Discovery ms |
|---|---|---|---|---|---|
| `cpp_cmake` | cpp | False | none | 1 | 430.6 |
| `csharp_aspnet` | csharp | False | ASP.NET Core | 1 | 30.1 |
| `dart_flutter` | dart | False | Flutter | 1 | 107.8 |
| `gdscript_godot` | gdscript | False | Godot | 1 | 211.9 |
| `go_gin` | go | False | Gin | 1 | 189.1 |
| `java_spring` | java | False | Spring Boot | 1 | 297.1 |
| `javascript_react` | typescript | True | React | 1 | 367.0 |
| `kotlin_compose` | kotlin | False | Jetpack Compose | 1 | 385.8 |
| `php_laravel` | php | False | Laravel | 1 | 449.8 |
| `polyglot_mixed` | javascript | True | Flask, Flutter, React | 4 | 651.1 |
| `python_django` | python | False | Django | 1 | 261.3 |
| `ruby_rails` | ruby | False | Ruby on Rails | 1 | 298.6 |
| `rust_axum` | rust | False | Axum | 1 | 307.2 |
| `solidity_foundry` | solidity | False | Foundry (Solidity) | 1 | 281.2 |
| `sql_analytics` | sql | False | none | 1 | 223.4 |
| `swift_swiftui` | swift | False | SwiftUI | 1 | 328.3 |

The mixed fixture (`api` Flask/Python, `web` React/JSX, `mobile` Flutter/Dart) is classified as polyglot with separate components rather than forced into one primary language.

## Newly implemented adapters and extension points

- Formal `LanguageAdapter` contract and `AdapterRegistry` with capability validation, safe call isolation, opt-in entry-point discovery (`neuroforge.adapters`) and explicit no-project-auto-load policy.
- Built-in lazy adapters: Python, JavaScript/TypeScript, Dart, Go, Rust, Java/Kotlin, C/C++/Objective-C, C#/F#, PHP, Ruby, Swift, SQL dialects, smart contracts, GDScript/Godot, Shell/PowerShell (15 adapters).
- Weighted polyglot inventory, framework evidence, toolchain candidate discovery, recursive polyglot dependency intelligence, official L1-L5 maturity models and isolated conformance suite.
- Adding a new language does not modify the mission state machine; register a new adapter and add fixtures/conformance checks. Automatic generation of new adapters for unfamiliar languages is not implemented (documented limitation).

## Performance impact

- Full isolated conformance run (including native and repair probes, with temp fixture cleanup): 181.04 s.
- Per-fixture weighted discovery times are shown above; they are single-run wall-clock measurements on this machine and are not a benchmark claim.
- Codebase indexing remains incremental by SHA-256; weighted discovery is a separate single-pass discovery layer and reads only bounded textual prefixes for classification.
- Dart/Go/Python native probes spawned subprocesses only in temporary directories; project files were not modified.

## Known limitations

- Semantic analysis is limited to Python, JS/TS and Dart built-ins; all other adapters are lexical or recognition-only as listed above.
- No structural SQL parser, no JVM/.NET/PHP/Ruby/Swift/smart-contract native execution probe yet; unavailable toolchains report BLOCKED/NOT_RUN, never SUPPORTED.
- JS/TS and Dart semantic parsing relies on optional Tree-sitter wheels with regex fallback when absent; reduced coverage applies in fallback mode.
- Monorepo component detection is manifest-boundary based; unusual project layouts or manifest-less applications attach to the root component.
- Version range solving across ecosystems and automatic adapter synthesis are not claimed.
- Conformance L5 verifies a single isolated Python BOM defect class; it is not proof of general-purpose autonomous coding.

## Reproduce

```powershell
.venv\Scripts\python.exe -m pytest -q tests/test_universal.py tests/test_fixtures_v3.py tests/test_maturity_identity.py tests/test_dynamic_quality.py tests/test_repair_engine.py tests/test_mission.py
.venv\Scripts\python.exe scripts\generate_v3_reports.py
.venv\Scripts\python.exe -m neuroforge maturity --native --repairs --json
```
