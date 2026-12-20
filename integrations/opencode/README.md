# NeuroForge for OpenCode (V2)

This directory contains the OpenCode integration:

- `neuroforge-plugin/` — dependency-free OpenCode V2 plugin exposing 8 direct tools in the `neuroforge` namespace:
  `neuroforge_plan`, `neuroforge_analyze`, `neuroforge_impact`, `neuroforge_verify`, `neuroforge_memory_search`, `neuroforge_record_decision`, `neuroforge_tech_recommend`, `neuroforge_research_latest`.
- `skills/neuroforge/SKILL.md` — the agent workflow rules (plan first, implement discovered essentials, verify with real evidence, gate before completion).
- `install.ps1` — validated installer/uninstaller. It never edits your `opencode.json(c)`.
- Live host validation: `scripts/live_opencode_plugin_check.py` and `docs/evidence/opencode_live_validation.{json,md}`.

## Install (Windows)

```powershell
# uses the repository .venv Python by default; or pass a Python that can import neuroforge
powershell -ExecutionPolicy Bypass -File integrations\opencode\install.ps1 -PythonExe "D:\neuroforge\.venv\Scripts\python.exe"

# machine-readable report
powershell -ExecutionPolicy Bypass -File integrations\opencode\install.ps1 -Json
```

The installer:

1. validates that the chosen Python imports `neuroforge` and resolves its real executable;
2. copies only `package.json` + `src/` to `<config>\plugins\neuroforge` and `SKILL.md` to `<config>\skills\neuroforge`;
3. backs up any existing NeuroForge plugin/skill under `<config>\backups\neuroforge-<timestamp>` before replacing;
4. writes `runtime.json` (`python`, versions, installedAt) so the plugin calls the right CLI;
5. validates installed files, JSON config, Node import of the installed entry point (`id=neuroforge`, `setup=function`), and runs a CLI smoke test;
6. leaves `opencode.jsonc` and all unrelated configuration untouched.

Options: `-OpenCodeConfig <dir>` (default `~/.config/opencode`), `-DryRun`, `-SkipValidation`, `-Uninstall`, `-Json`.

```powershell
# preview without writing
powershell -ExecutionPolicy Bypass -File integrations\opencode\install.ps1 -DryRun -Json

# remove plugin + skill (backs up first, leaves other config files untouched)
powershell -ExecutionPolicy Bypass -File integrations\opencode\install.ps1 -Uninstall -Json
```

Restart OpenCode (or reload plugins/server). No manual plugin entry is required for local discovery under `<config>\plugins\<dir>`. If you prefer configuration, you can add the copied directory explicitly to `plugins`; see the OpenCode docs for the exact schema of your installed version.

## How tools appear on OpenCode V2

`src/index.js` exports a plain `{ id: "neuroforge", async setup(ctx) }` object (no `@opencode/plugin` import, no npm install needed). It registers tools through `ctx.tool.transform` with `options: { namespace: "neuroforge", codemode: false }`. This makes them appear directly to the model as `neuroforge_*` tools with full input schemas, instead of hiding them behind Code Mode's `execute` + `search` namespace lookup. The earlier `codemode: true` variant was tested and found to hide tools behind search; direct tools match the skill instructions (`neuroforge_plan`, ...) and are simpler for models to call.

`neuroforge_plan` returns compact, valid JSON under the host's 12,000-character tool-result cap. If a payload still exceeds ~10.5 KB it is trimmed in stages (always valid JSON, never broken mid-string); full details remain in `plan_file` and the CLI `neuroforge plan --json`. Other JSON tools use a valid JSON truncation envelope if they ever exceed the cap.

## Compatibility and verification

- Verified live on **OpenCode v2.6.5** (Windows) in an isolated config directory using a scripted local OpenAI-compatible mock model server:
  - plugin listed active by `/api/plugin` (`source: local`, `state: active`);
  - all 8 tools visible to the model (`neuroforge_*`);
  - real CLI execution through the host: analyze, report-only plan (no source changes), debug plan, impact analysis, passing `verify`, failing `verify` reported as FAIL with evidence, ADR + memory search + tech recommendation + research latest, and invalid-argument rejection by host schema validation;
  - see `docs/evidence/opencode_live_validation.md` (8/8 scenarios, 30/30 checks).
- Tool unit tests (`node --test test/tools.test.mjs test/plugin.test.mjs`) exercise the real CLI on the sample Django project and the plugin entry point with a simulated V2 context.
- **Not verified:** paid real models on OpenCode (only a local mock protocol server was used), macOS/Linux installer paths (PowerShell installer is Windows-first), OpenCode V1 (`@opencode-ai/plugin`) compatibility, or GUI-only flows.
- **MCP alternative:** `neuroforge-mcp --project <dir>` exposes the same eight tools over MCP stdio for other clients. See `docs/LLM_AND_TOOL_ORCHESTRATION.md`.

## Test

```powershell
cd integrations\opencode\neuroforge-plugin
node --test test\tools.test.mjs test\plugin.test.mjs
```

Set `NEUROFORGE_PYTHON` if your Python executable is elsewhere. The live host check is `python scripts/live_opencode_plugin_check.py` (requires an OpenCode executable; it does not use your real config or paid API credentials).
