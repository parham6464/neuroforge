# NeuroForge for OpenCode

This directory contains the OpenCode integration:

- `neuroforge-plugin/` — OpenCode V2 plugin (`@opencode/plugin`, `Plugin.define`) exposing the `neuroforge` tool namespace:
  `neuroforge_plan`, `neuroforge_analyze`, `neuroforge_impact`, `neuroforge_verify`, `neuroforge_memory_search`, `neuroforge_record_decision`, `neuroforge_tech_recommend`, `neuroforge_research_latest`.
- `skills/neuroforge/SKILL.md` — the working rules for coding agents (plan first, implement discovered essentials, verify with real evidence, gate before completion).
- `install.ps1` — copies the plugin and skill into `~/.config/opencode/plugins` and `~/.config/opencode/skills`, and writes `runtime.json` so the plugin calls NeuroForge with the right Python.

## Install (Windows)

```powershell
# from the repository root; uses .venv\Scripts\python.exe by default
powershell -ExecutionPolicy Bypass -File integrations\opencode\install.ps1
# or pick a specific Python that can `import neuroforge`:
powershell -ExecutionPolicy Bypass -File integrations\opencode\install.ps1 -PythonExe "D:\neuroforge\.venv\Scripts\python.exe"
```

Restart OpenCode (or reload plugins) afterwards. The tools appear under the `neuroforge` namespace; the skill is available as `neuroforge`.

To configure manually instead, add the plugin directory to `~/.config/opencode/opencode.jsonc`:

```jsonc
{
  "plugins": [
    {
      "package": "D:/neuroforge/integrations/opencode/neuroforge-plugin",
      "options": { "python": "D:/neuroforge/.venv/Scripts/python.exe" }
    }
  ]
}
```

## Compatibility note

The plugin uses the current OpenCode V2 plugin API (`Plugin.define` + `ctx.tool.transform`). The tool definitions live in `src/tools.js` as plain functions and are tested with `node --test` against the real NeuroForge CLI on the sample project; the thin `src/index.js` wrapper requires a live OpenCode host to exercise end-to-end. Older OpenCode V1 (`@opencode-ai/plugin`) needs a small wrapper; open an issue or migrate using OpenCode's V1→V2 plugin guide.

## Test

```powershell
cd integrations\opencode\neuroforge-plugin
node --test test/tools.test.mjs
```

Set `NEUROFORGE_PYTHON` if your Python executable is elsewhere.
