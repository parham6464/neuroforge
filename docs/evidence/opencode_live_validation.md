# Live OpenCode V2 Plugin Validation

- **Generated:** 2026-12-21T03:26:14Z  •  **OpenCode:** `opencode v2.6.6`  •  **All passed:** `True`
- **Isolation:** Isolated temporary OpenCode config and mock OpenAI-compatible model server; no paid model or real API credentials were used.
- **Installer:** ok=True, plugin=0.4.1, python=D:\neuroforge\.venv\Scripts\python.exe
- **Plugin list probe:** loaded
- **Tools visible to model:** edit, execute, glob, grep, neuroforge_analyze, neuroforge_impact, neuroforge_improve, neuroforge_inspect, neuroforge_maturity, neuroforge_memory_search, neuroforge_mission_status, neuroforge_plan, neuroforge_record_decision, neuroforge_repair, neuroforge_research_latest, neuroforge_resume, neuroforge_tech_recommend, neuroforge_verify, question, read, shell, skill, subagent, webfetch, websearch, write

| Scenario | Passed | Checks | Duration ms |
|---|---|---|---:|
| inspect | PASS | 4/4 | 10057 |
| report | PASS | 4/4 | 8042 |
| debug | PASS | 3/3 | 8414 |
| impact | PASS | 3/3 | 8064 |
| verify | PASS | 4/4 | 7632 |
| verify_fail | PASS | 3/3 | 7644 |
| workflow | PASS | 5/5 | 16702 |
| mission | PASS | 5/5 | 12187 |
| invalid_args | PASS | 4/4 | 4367 |

_Raw evidence with checks and tool-result excerpts: `opencode_live_validation.json`._
