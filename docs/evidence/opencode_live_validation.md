# Live OpenCode V2 Plugin Validation

- **Generated:** 2026-12-20T21:13:13Z  •  **OpenCode:** `opencode v2.6.5`  •  **All passed:** `True`
- **Isolation:** Isolated temporary OpenCode config and mock OpenAI-compatible model server; no paid model or real API credentials were used.
- **Installer:** ok=True, plugin=0.3.0, python=D:\neuroforge\.venv\Scripts\python.exe
- **Plugin list probe:** loaded
- **Tools visible to model:** edit, execute, glob, grep, neuroforge_analyze, neuroforge_impact, neuroforge_improve, neuroforge_inspect, neuroforge_maturity, neuroforge_memory_search, neuroforge_mission_status, neuroforge_plan, neuroforge_record_decision, neuroforge_repair, neuroforge_research_latest, neuroforge_resume, neuroforge_tech_recommend, neuroforge_verify, question, read, shell, skill, subagent, webfetch, websearch, write

| Scenario | Passed | Checks | Duration ms |
|---|---|---|---:|
| inspect | PASS | 4/4 | 81648 |
| report | PASS | 4/4 | 82433 |
| debug | PASS | 3/3 | 87305 |
| impact | PASS | 3/3 | 84893 |
| verify | PASS | 4/4 | 45128 |
| verify_fail | PASS | 3/3 | 29526 |
| workflow | PASS | 5/5 | 61245 |
| mission | PASS | 5/5 | 41412 |
| invalid_args | PASS | 4/4 | 17417 |

_Raw evidence with checks and tool-result excerpts: `opencode_live_validation.json`._
