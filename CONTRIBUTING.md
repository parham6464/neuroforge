# Contributing to NeuroForge

Thanks for helping make coding agents more rigorous.

## Development setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m playwright install chromium
```

On Linux/macOS use `source .venv/bin/activate` and `playwright install chromium`; add `firefox webkit` for live multi-engine audits.

## Before you open a PR

```powershell
# lint (must be clean)
.\.venv\Scripts\python.exe -m ruff check src tests examples scripts

# core tests (includes real Chromium browser tests, loopback LLM protocol servers,
# Tree-sitter analyzers, contract/OSV/PostgreSQL fake-driver/ads adapters, MCP, eval harness)
.\.venv\Scripts\python.exe -m pytest -o addopts="" -q tests

# demo store tests (23; real SQLite + real HTTP)
.\.venv\Scripts\python.exe -m pytest -o addopts="" -q examples\demo_store\tests

# OpenCode plugin tool + entry-point tests (12)
cd integrations\opencode\neuroforge-plugin
node --test test\tools.test.mjs test\plugin.test.mjs

# optional: live OpenCode v2.6 host validation with isolated config + mock model
cd ..\..\..
.\.venv\Scripts\python.exe scripts\live_opencode_plugin_check.py

# optional: full live proof (updates docs/evidence and screenshots)
.\.venv\Scripts\python.exe scripts\live_verification.py
```

CI (`.github/workflows/ci.yml`) runs lint, compile, core/demo pytest and Node plugin tests on Ubuntu Python 3.11/3.12/3.13 with Playwright Chromium, then builds sdist/wheel, installs the wheel in a clean venv for smoke checks and validates the Node plugin pack. A scheduled `security.yml` runs `pip-audit` and NeuroForge's own static scan. `release.yml` builds artifacts on `v*` tags.

Optional extras: `pip install -e ".[treesitter]"` for AST parsers (included in `[dev]`), `.[postgres]` for psycopg, `.[testcontainers]` for container PostgreSQL. ZAP/Schemathesis are external CLIs configured via `NEUROFORGE_ZAP_BIN` / `NEUROFORGE_SCHEMATHESIS_BIN`; they are never bundled and return BLOCKED evidence when absent.

## Engineering rules

1. **TDD where practical**: write a failing test for new behaviour, then make it pass. Bug fixes get regression tests.
2. **Best-first, no intentional debt**: do not leave a known-obvious improvement for "later" with a TODO in a user-visible path. Do classify truly speculative ideas in the roadmap instead.
3. **Evidence honesty**: any doc/PR claim about tests, browser checks, databases or benchmarks must point to a command that was actually run. Say what is untested.
4. **No fabricated data**: never invent benchmark numbers, feed results, source quotes or prices. Curated scores are labelled as judgements.
5. **Small, focused modules**: one responsibility per module; avoid circular imports; keep functions typed and documented where the contract is public.
6. **Security defaults**: network off by default, `shell=False`, no secrets in files/logs, validate SQL identifiers, production actions approval-gated.
7. **No hidden chain-of-thought prompts**: ask for concise evidence, decisions, assumptions and uncertainty.

## Adding a domain pack

Create `src/neuroforge/product/packs/<id>.yaml` following `docs/PRODUCT_INTELLIGENCE.md`. Run `pytest tests/test_product.py`. If you add a new domain, update the pack count/domain list test intentionally and explain your sourcing for requirements in the PR (curated domain knowledge, not legal advice).

## Adding corpus knowledge

Add a Markdown file with frontmatter (`title`, `url`, `publisher`, `category`) under `src/neuroforge/knowledge/corpus/`. Prefer official documentation/standards. Keep sections concise and factual. No copied long passages without compatible licensing.

## Adding a benchmark case

Subclass nothing: create a `BenchmarkCase` with an evaluator returning numeric metrics for each config. Ground truth must be independently defensible; include fixture files in the PR and document known limitations in `docs/BENCHMARKS.md`.

## Commit / PR style

- Explain the problem, approach and evidence (commands + results).
- Keep commits logically scoped; update CHANGELOG.md under "Unreleased" for user-visible changes.
- Note untested areas explicitly.

## License

By contributing you agree your contributions are licensed under the MIT License.
