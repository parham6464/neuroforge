# Live OpenCode V2 Plugin Validation

- **Generated:** 2026-12-20T12:52:22Z  •  **OpenCode:** `opencode v2.6.5`  •  **All passed:** `True`
- **Isolation:** Isolated temporary OpenCode config and mock OpenAI-compatible model server; no paid model or real API credentials were used.
- **Installer:** ok=True, plugin=0.2.0, python=D:\neuroforge\.venv\Scripts\python.exe
- **Plugin list probe:** loaded
- **Tools visible to model:** edit, execute, glob, grep, neuroforge_analyze, neuroforge_impact, neuroforge_memory_search, neuroforge_plan, neuroforge_record_decision, neuroforge_research_latest, neuroforge_tech_recommend, neuroforge_verify, question, read, shell, skill, subagent, webfetch, websearch, write

| Scenario | Passed | Checks | Duration ms |
|---|---|---|---:|
| inspect | PASS | 4/4 | 7413 |
| report | PASS | 4/4 | 7225 |
| debug | PASS | 3/3 | 6987 |
| impact | PASS | 3/3 | 8520 |
| verify | PASS | 4/4 | 6705 |
| verify_fail | PASS | 3/3 | 7234 |
| workflow | PASS | 5/5 | 14816 |
| invalid_args | PASS | 4/4 | 4295 |

_Raw evidence with checks and tool-result excerpts: `opencode_live_validation.json`._
