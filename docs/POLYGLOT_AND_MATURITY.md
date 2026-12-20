# Universal Polyglot Architecture and Official L1-L5 Maturity (v0.3)

## Design goal

One language-independent core lifecycle calls technology adapters. Adding a language, framework, parser or toolchain must not change the mission state machine. Recognition is deliberately separated from parsing, semantic indexing, native execution and autonomous repair.

## Discovery (`src/neuroforge/universal/`)

### Language registry

`registry.py` registers **73 language/dialect identifiers** with extensions, filenames, shebangs and content disambiguation. Initial targets include:

- General: Python, JavaScript, TypeScript, Java, C, C++, C#, Go, Rust, PHP, Ruby, Kotlin, Swift, Objective-C, Scala, Dart, Elixir, Erlang, Haskell, F#, OCaml, Clojure, Lisp, Lua, Perl, Julia, R, MATLAB, Zig, Nim, Crystal, D, Fortran, COBOL, Assembly.
- Web/data: HTML, CSS, SCSS, Sass, Less, JSX/TSX, Vue, Svelte, Astro, GraphQL, SQL, PL/SQL, T-SQL, PL/pgSQL, Protobuf, Thrift.
- Game/graphics: GDScript, C#, C++, Lua, HLSL, GLSL, WGSL, ShaderLab.
- Infrastructure/config: Bash, PowerShell, Dockerfile, YAML, TOML, JSON, HCL, Terraform, Nix, XML, INI, Kubernetes, Ansible, Helm.
- Smart contracts: Solidity, Vyper, Move, Cairo, Rust ecosystems.
- Docs/assets/binary categories.

Content resolves collisions: `.m` is Objective-C for `#import/@interface/NSString` and MATLAB for `%`/`function`/`end`; YAML may resolve to Kubernetes, Ansible or Helm manifests.

### Weighted polyglot classification

`discovery.py` does not pick a primary language by raw extension count. It walks the project once and classifies files as source, test, config, docs, generated, vendor, infrastructure, static asset or binary.

- Generated (`*.g.dart`, `*.pb.go`, `*_pb2.py`, `dist/`, `build/`, lock files) and vendor (`third_party/`, `vendor/`, etc.) files are excluded from source-language weight; ignored build/vendor dirs are not scanned.
- Static assets are counted separately from binary/toolchain files.
- Source weight is 3.0 for general code, 0.8 for web markup/styles, 0.4 for infra and 0.25 for config-like text; tests add 0.25.
- Components are discovered from manifest boundaries (`pyproject.toml`, `manage.py`, `package.json`, `pubspec.yaml`, `go.mod`, `Cargo.toml`, Maven/Gradle, CMake, `.csproj`, `composer.json`, `Gemfile`, `Package.swift`, `foundry.toml`, `project.godot`, etc.). Files attach to the nearest manifest component; nested applications are separate components.
- `is_polyglot` is true when at least two programming languages have first-class source files; the most weighted language is still reported as `primary_language`, never as the only language.
- Framework claims require source/config evidence plus manifest evidence where available (Django `manage.py`/imports, React imports/JSX source, Flutter SDK + Dart import, Spring annotations, Gin imports, Axum imports, Laravel `Illuminate`, Rails application class, SwiftUI import, Compose imports, Godot scripts/project, Foundry test imports, etc.). A dependency listed in a manifest alone is not reported as an active framework. Malformed manifests are isolated.
- Native toolchain candidates are discovered from project conventions and actual PATH/module/`node_modules` availability. Nothing is auto-installed or executed during discovery.

### Dependency intelligence

`dependencies.py` parses recursively and records manifest path, dependency chain, kind, scope, exact version, installed version, constraints and conflicts:

- Python requirements with `-r`/`--requirement`, `-c`/`--constraint`, nested paths, comments, BOM, cycles, missing includes, root-escape refusal, exact-pin/constraint conflicts and installed-vs-declared differences.
- `pyproject.toml` (PEP 621 + Poetry), `poetry.lock`, `uv.lock`.
- `package.json`, `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`.
- `pubspec.yaml`, `pubspec.lock`.
- `go.mod`, `Cargo.toml`, `Cargo.lock`, `composer.json`, `Gemfile`, Maven `pom.xml`, Gradle build files, NuGet `.csproj`/`.fsproj`.

Full semantic-version range solving and transitive resolution for arbitrary package managers are **not** claimed; range conflicts requiring a resolver are explicit limitations, while exact-pin conflicts and cycles are reported.

## Adapter and plugin contract

`universal/adapters/base.py` defines `LanguageAdapter` with metadata, explicit `AdapterCapabilities`, and optional operations: `detect_project`, `detect_version`, `parse_source`, `index_symbols`, `discover_dependencies`, `discover_build_system`, `discover_tests`, `discover_toolchains`, `collect_diagnostics`, `generate_regression_tests`.

Rules enforced by `AdapterRegistry.validate()`:

- Metadata requires id, display name, semantic version, at least one language.
- Repair capability requires semantic + parse capability; index requires parse; runtime inspection requires native tests.
- New adapters can be registered at runtime or via Python entry point group `neuroforge.adapters`. Entry-point loading is **opt-in** (`AdapterRegistry(load_entry_points=True)` / `build_adapter_registry(load_entry_points=True)`); one broken plugin is recorded in `load_errors` and does not hide built-ins.
- Adapters are Python code and run in-process; NeuroForge never auto-loads adapters from the inspected repository. Third-party adapters must be installed explicitly and are expected to use subprocess sandboxing for untrusted toolchains.
- Built-ins: `PythonAdapter` (Python AST/import/index), `JsTsAdapter` (Tree-sitter JS/TS/TSX when installed, regex fallback; semantic symbols/contracts), `DartAdapter` (Tree-sitter Dart when installed; regex fallback; Flutter routes/API calls), plus conservative lexical adapters for Go, Rust, Java/Kotlin, C/C++/Objective-C, C#/F#, PHP, Ruby, Swift, SQL dialects, smart contracts, GDScript/Godot and shell/PowerShell.

## Official support maturity: L1-L5

`SupportLevel` in `universal/models.py` is the official five-level scale. Every capability reports `SUPPORTED`, `PARTIAL`, `BLOCKED`, `NOT_SUPPORTED` or `NOT_RUN`.

| Level | Name | What must be evidenced |
|---|---|---|
| **L1** | Recognition | Detect language/file type, framework/platform, configuration/manifest files; distinguish generated/vendor/asset/binary/source. Conformance checks representative fixtures for every declared language. |
| **L2** | Parsing | Parse source with declared parser(s); build structural representation with source locations; detect syntax errors. Conformance parses representative fixtures and checks structural symbols, not just file extension. |
| **L3** | Semantic Intelligence | Index symbols, classes, functions, types, imports and dependencies; cross-file/cross-language relationships where supported; impact analysis. Conformance checks symbol indexing. Only Python, JS/TS and Dart built-ins claim this currently. |
| **L4** | Native Engineering Execution | Discover and run native formatters/linters/type checkers/compilers/builders/test runners and collect real execution evidence. **Only a real isolated subprocess probe earns SUPPORTED.** Missing tools are `BLOCKED`; tool presence with no probe is `NOT_RUN`. |
| **L5** | Autonomous Engineering | Investigate, root-cause, design targeted bounded fix, add/use regression checks, validate, verify no regressions, report with evidence. **Only real repair conformance earns SUPPORTED.** Currently the Python adapter earns L5 through an isolated BOM-defect probe that reproduces a failing regression test, runs the transactional repair engine, validates targeted `py_compile` + broader `pytest`, and independently reviews the diff. Other repair categories/languages are not claimed. |

### Conformance and truthfulness

- `run_conformance(adapter, run_native=False, run_repairs=False)` and `run_registry_conformance(...)` execute per-adapter fixture checks in temporary directories and never modify project source.
- `run_native=False` reports L4/L5 as `NOT_RUN` (never supported) even if declared.
- The Python L5 probe currently verifies the BOM defect class; it does **not** imply arbitrary Python bugs can be fixed autonomously.
- Static `support_level()` never exceeds L3; only conformance can promote L4/L5.
- `neuroforge maturity` prints official levels per adapter, detected project languages and conformance options; `--native --repairs` runs isolated probes. `library_maturity()` is explicitly marked `DECLARED_NOT_CONFORMANCE_TESTED`.
- Toolchain/tested versions are recorded for executed probes (for example `Python 3.13.x`, `pytest 9.x`, Node version where available).

### Current built-in coverage summary (v0.3, verified by conformance run)

| Adapter | L1 | L2 | L3 semantic | L4 native | L5 autonomous | Honest scope |
|---|---|---|---|---|---|---|
| Python | ✓ | ✓ | ✓ | ✓ when pytest probe passes | ✓ when repair probe passes (BOM class) | Full AST/import/index plus Ruff-provider repairs for unused imports; Django checks require Django installed |
| JavaScript / TypeScript | ✓ | ✓ | ✓ | ✓ when Node probe passes | NOT_SUPPORTED (declared formatting not conformance-verified) | Tree-sitter when installed; native test probe uses Node `node:test` |
| Dart / Flutter | ✓ | ✓ | ✓ | BLOCKED or SUPPORTED (real `dart analyze` probe when SDK exists) | NOT_SUPPORTED | Tree-sitter Dart when installed; Flutter checks require SDK |
| Go | ✓ | ✓ (lexical) | NOT_SUPPORTED | BLOCKED/NOT_RUN real probe when Go exists | NOT_SUPPORTED | Lexical symbols; `go vet/build/test` discovered, no auto-install |
| Rust | ✓ | ✓ (lexical) | NOT_SUPPORTED | BLOCKED/NOT_RUN | NOT_SUPPORTED | Lexical symbols; Cargo checks discovered; no semantic claim |
| Java / Kotlin | ✓ | ✓ (lexical) | NOT_SUPPORTED | BLOCKED/NOT_RUN (no isolated probe) | NOT_SUPPORTED | Maven/Gradle/JUnit/Compose discovery only; tool presence is not execution |
| C / C++ / Objective-C | ✓ | ✓ (lexical) | NOT_SUPPORTED | probe registered for C compiler (`gcc`/`clang`); objective-c not native-verified | NOT_SUPPORTED | CMake/CTest discovery; lexical only |
| C# / F# | ✓ | PARTIAL | NOT_SUPPORTED | BLOCKED/NOT_RUN | NOT_SUPPORTED | F# `let` sample lacks structural symbol; dotnet build/test discovery |
| PHP, Ruby | ✓ | ✓ (lexical) | NOT_SUPPORTED | NOT_SUPPORTED (no native capability declared) | NOT_SUPPORTED | Composer/PHPUnit/Laravel and Bundler/RSpec/Rails hints only |
| Swift | ✓ | ✓ (lexical) | NOT_SUPPORTED | BLOCKED/NOT_RUN | NOT_SUPPORTED | SwiftPM/XCTest discovery |
| SQL dialects | ✓ | NOT_SUPPORTED (no real SQL parser) | NOT_SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | Dialect recognition and `sqlfluff` when configured only |
| Smart contracts | ✓ | ✓ (lexical) | NOT_SUPPORTED | NOT_SUPPORTED (no built-in probe) | NOT_SUPPORTED | Solidity/Vyper/Move/Cairo recognition; Foundry/forge checks discovered |
| GDScript/Godot | ✓ | ✓ (lexical) | NOT_SUPPORTED | BLOCKED/NOT_RUN | NOT_SUPPORTED | Project/script detection; `godot --headless` optional check |
| Shell / PowerShell | ✓ | NOT_SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED | Recognition and tool discovery only |

Actual generated evidence and versions are in `.neuroforge/reports/UNIVERSAL_POLYGLOT_SUPPORT_REPORT.md` (tracked copy at `docs/UNIVERSAL_POLYGLOT_SUPPORT_REPORT.md`). This table is a summary; the generated report is authoritative for the last conformance run.

## Representative fixtures

`examples/polyglot_fixtures/` contains 15 ecosystem fixtures: Python/Django, JS/React (TSX), Java/Spring, C++/CMake, C#/ASP.NET Core, Go/Gin, Rust/Axum, PHP/Laravel, Ruby/Rails, Dart/Flutter, Swift/SwiftUI, Kotlin/Compose, SQL, Solidity/Foundry and GDScript/Godot, plus `polyglot_mixed` with API (Python/Flask), web (React) and mobile (Flutter) components. Tests verify detection, framework evidence, indexing and toolchain/check discovery; native tools are not assumed installed. Fixture projects are isolated from root lint because intentionally broken fixtures exist.

`examples/autonomous_fixtures/` contains Django lint, plain Python lint, broken test, offline dependency vulnerability, nested requirements/constraints, UTF-8 BOM, browser failure, static performance/N+1, accessibility and business-rule defect fixtures.

## Known limitations

- Built-in semantic analysis exists only for Python, JS/TS and Dart. Other languages use conservative lexical structure; L1/L2 claims are reported separately.
- No native probe currently exists for JVM, .NET, Ruby, PHP, Swift, GDScript, smart-contract toolchains; when tools exist they are `NOT_RUN` until a real probe is implemented/executed. Missing tools are `BLOCKED`.
- SQL has no structural parser; it remains recognition-only in conformance.
- Tree-sitter is optional; when wheels are absent, JS/TS and Dart use regex fallback and should be treated as reduced semantic coverage for those constructs.
- The dependency parser is not a full package resolver; range compatibility beyond exact conflicts/constraints is not proven.
- Auto-support expansion (proposing and generating a new adapter for an unfamiliar language automatically) is not implemented. Existing extension points and proposals are documented, but a human/agent must implement and register a new adapter.
- Toolchain version detection during ordinary project discovery is lazy (availability not version); conformance probes record executed tool versions.
- Adapter plugins run in-process; untrusted third-party adapter code is not sandboxed.
