# Release Handover — NeuroForge 0.4.1 (AI-First, NeuroForge-Assisted)

**Last updated:** 2026-12-21
**Repository:** `D:\neuroforge` → `https://github.com/parham6464/neuroforge.git`
**Branch:** `main`
**Version:** `0.4.1` (base `0.4.0`, commit `9113893`; 24 local v0.4 commits were already ahead of `origin/main` at task start)
**Commit hash:** `68d8e8eee4ed07d1b9a2fd7a83c045785f973086 (transformation commit on local `main`; documentation finalization follows in the next local commit)`
**Remote status:** `NOT PUBLISHED — GitHub Push Protection rejected `git push origin main` (GH013, repository rule violations) because two pre-existing local v0.4 commits contain a synthetic Stripe-API-key-shaped test string: `58a869da965f6b9aa1478e39e57f75d677733ad3` at `tests/test_frontier_global_v4.py:46` and `d431ffc3a9a6586d93ce3b5223583e0c9186742d` at `tests/test_frontier_global_v4.py:50`. `origin/main` remains `a609a6aaec8856da3cc3a5e180c089cebb206d07`; local `main` is 25 commits ahead before this docs commit. No history rewrite, secret unblock, or force push was performed.`

## What changed in this release

- Added `src/neuroforge/assist/` with `COGNITIVE_SOVEREIGNTY`, **AI-First, NeuroForge-Assisted** contract, authority map, protocol reminders, optional capability catalogue, host capability honesty and `run_optional_assistance`.
- Added `RESULT_CONSISTENCY_AND_COVERAGE_REVIEW` (result states, suspicious zero/incomplete result reminders for dependencies, tests, deployment, performance, language, generated artifacts).
- Redesigned reporting: Level A Executive Report + Level B Engineering Report, 9 explicit finding categories, concrete recommended actions, approval/AI-fixability/verification fields, group BOM noise, completion levels, provenance.
- AI-led mission traceability: `add_ai_task`, `revise_ai_plan`, `record_assistance_decision`, `ingest_external_evidence`, `mission_status`; advisory DEO plans and blueprints with alternative strategies.
- Fixed recursive dependency requirements resolution (`-r`/`-c`, cycles, dedupe, unresolved refs, result states), class-aware test quality, honest zero-test health score, effective-config deployment readiness, performance false positives, language detection and generated lint artifacts.
- Updated LLM prompt to AI-first; pre-analysis is no longer "authoritative facts".
- Added CLI `assist` and `benchmark-ai-first`; kept the same 14 MCP/OpenCode tools and compatibility.
- Added 32 tests (`tests/test_ai_first_v041.py`), auditor/architecture/contract/report docs, and `docs/evidence/ai_first_benchmark.{json,md}`.

## Verification commands and evidence

All commands run from `D:\neuroforge` with `.venv\Scripts\python.exe`.

```powershell
.\.venv\Scripts\python.exe -m pytest -o addopts="" -q tests
.\.venv\Scripts\python.exe -m pytest -o addopts="" -q examples\demo_store\tests
.\.venv\Scripts\python.exe -m ruff check src tests scripts
.\.venv\Scripts\python.exe -m compileall -q src
cd integrations\opencode\neuroforge-plugin; node --test test\tools.test.mjs test\plugin.test.mjs
.\.venv\Scripts\python.exe -m neuroforge verify --project . --test-cmd "<targeted feature tests>" --lint-cmd ".\.venv\Scripts\python.exe -m ruff check src tests scripts" --label v0.4.1-ai-first-gate --json
.\.venv\Scripts\python.exe -m neuroforge benchmark-ai-first --runs 3 --project . --json
.\.venv\Scripts\python.exe -m build --outdir artifacts\tmp\v041-dist
```

| Verification | Fresh result |
|---|---|
| Targeted new/affected suites | `PASS — 33 new acceptance/benchmark tests passed; Quality Gate subset (new tests + deployment, maturity/identity, DEO/harness, MCP) passed all required checks` |
| Full core pytest | `446 passed in 424.12s (exit 0; log docs/evidence/v0.4.1/full-tests.txt)` |
| Demo store pytest | `23 passed in 12.10s (exit 0; log docs/evidence/v0.4.1/demo-tests.txt)` |
| Ruff | `All checks passed (ruff check src tests scripts; exit 0; log docs/evidence/v0.4.1/ruff.txt)` |
| Quality Gate feature label | `PASS — all required checks passed with executed evidence: no failing evidence, tests executed and passed, static/security scan passed, no blocking findings; DB/browser checks not_applicable for this non-UI feature scope. Evidence docs/evidence/v0.4.1-ai-first-gate.json` |
| Build + clean venv smoke | `wheel + sdist neuroforge-0.4.1 built; clean venv pip install exit 0; version=0.4.1; assist identity=AI-First, NeuroForge-Assisted / COGNITIVE_SOVEREIGNTY / decision_authority=AI; nested-requirements deps=2 pinned=2 in clean venv (docs/evidence/v0.4.1/clean-venv-smoke.txt)` |
| Node plugin tests | `15/15 passed (exit 0; OpenCode plugin tools + plugin tests)` |
| MCP compatibility | `tests/test_mcp.py passed within Quality Gate subset; same 14 MCP tool names/schemas verified; no paid provider calls` |
| OpenCode live check | `PASS — isolated OpenCode v2.6.5 live check exit 0; all 9 scenarios true (inspect, report, debug, impact, verify, verify_fail, workflow, mission, invalid_args); docs/evidence/opencode_live_validation.{json,md}` |
| AI-First benchmark | `3 deterministic runs exit 0: A=1 defect, B=4 defects; missed 3→0; false positives 0→0; readability 20→100; evidence quality 25→100; measured_improvement=true; documented limits: not a live LLM study` |

Evidence directory: `docs/evidence/v0.4.1/ , docs/evidence/v0.4.1-ai-first-gate.json , docs/evidence/opencode_live_validation.{json,md} , docs/evidence/ai_first_benchmark.{json,md} ; raw working logs in C:\Users\10\OpenBot\Agents\agent-8d03be31-680e-44aa-809a-850398489ed0\v041-evidence`

## How to use the new assistance surface

```powershell
# Contract, catalogue and honest host capabilities (only real host facts)
.\.venv\Scripts\python.exe -m neuroforge assist --host-capability filesystem=available --host-capability browser=available --json

# Deterministic native-vs-assisted benchmark (saves .neuroforge/reports/ai_first_benchmark.{json,md})
.\.venv\Scripts\python.exe -m neuroforge benchmark-ai-first --runs 3 --json

# Dependency scan now follows nested -r/-c references (read-only; online is explicit)
.\.venv\Scripts\python.exe -m neuroforge deps --online -p D:\fadak\fadak --json
```

Python/host integration for AI-led work on a mission: `MissionOrchestrator.add_ai_task(...)`, `revise_ai_plan(...)`, `record_assistance_decision(...)`, `ingest_external_evidence(...)`. These are additive optional APIs; the same 14 MCP/OpenCode tools remain compatible.

## Security and publication checks

- Inspect `git status --short` and full `git diff` before release; ensure no secrets, credentials, personal data, temporary reports or unintended artifacts are committed. `.neuroforge/`, `artifacts/`, `build/`, virtualenvs and caches are ignored.
- `origin` is `https://github.com/parham6464/neuroforge.git`; branch `main`; no force push. Fetch remote and confirm `origin/main` is an ancestor before pushing; if diverged, stop and report.
- Release-critical failures block push. Never claim push success without remote confirmation.
- The user explicitly authorized publication of this completed transformation in the provided prompt ("The user authorizes publication...") and earlier chat ("دیگه push کنیم"); still verify all gates before pushing.

## Known limitations / not verified

- AI-First benchmark is a deterministic scripted-agent run on an isolated fixture; live LLM A/B, paid/multi-model providers, human usability study and production workload are `NOT_RUN`.
- Existing auto-repair providers are limited; arbitrary business-logic/feature/UI redesign is investigated/reported, not auto-written.
- No live deployment/payment/SMS/GeckoView/WordPress/legal/tax/real hardware verification was done in this task.
- Historical `AUTONOMOUS_*` docs preserve old 0.3/0.4 wording; v0.4.1 README/VISION/ARCHITECTURE/AI_FIRST docs and skill are authoritative for AI-first behavior.

## Release completeness decision

`NO (local implementation and verification are complete at `68d8e8e`; remote publication is BLOCKED and the release is not published until the user either unblocks the synthetic test string in GitHub Push Protection or explicitly authorizes sanitizing the two pre-existing local commits; no remote release exists yet)` — see the transformation report section 12 for the exact commit, remote status, and any remaining limits. This handover does not declare development finished; it pins the AI-first architecture and verified release state.
