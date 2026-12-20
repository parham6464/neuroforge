# LLM integration, tool orchestration and MCP

NeuroForge's deterministic engines never require a paid model. The optional LLM layer adds provider-independent reasoning on top of the same evidence, with permission-checked tools and explicit provenance.

## Providers

All providers share `LLMProvider` (`complete`, structured JSON, streaming, model discovery through `list_models`, usage accounting, retries). Adapters live in `src/neuroforge/llm/providers.py`; HTTP retry/timeout logic is in `llm/http.py`.

| Kind | Endpoint | Notes |
|---|---|---|
| `openai_compatible` (aliases `openai`, `deepseek`, `openrouter`, `vllm`, `litellm`) | `<base_url>/chat/completions` | Bearer key from `api_key_env`; tools and `response_format` JSON schema mapped to OpenAI function calling. |
| `local` (aliases `ollama`, `lmstudio`) | default `http://127.0.0.1:11434/v1/chat/completions` | No API key required; OpenAI-compatible protocol. |
| `anthropic` (alias `claude`) | default `https://api.anthropic.com/v1/messages` | `x-api-key` + `anthropic-version` headers; system separated; tool_use/tool_result mapping; cache usage read. |
| `gemini` (aliases `google`, `google_gemini`) | default `https://generativelanguage.googleapis.com/v1beta` | Key sent as `x-goog-api-key` header, never in the URL; functionDeclarations/functionResponse mapping; OpenAPI-subset schema cleanup. |

Never put API keys in config files. `api_key_env` names the environment variable; the key is read at call time, sent only to that provider, and scrubbed from error messages, traces and results. Optional `providers` list and `NEUROFORGE_LLM_*` env overrides exist for extra configuration (`NEUROFORGE_LLM_KIND`, `NEUROFORGE_LLM_BASE_URL`, `NEUROFORGE_LLM_MODEL`, `NEUROFORGE_LLM_API_KEY_ENV`, `NEUROFORGE_LLM_ENABLED`).

### Configuration example (`.neuroforge/config.json`)

```json
{
  "allow_network": true,
  "provider": {
    "kind": "openai_compatible",
    "enabled": true,
    "base_url": "https://api.example.com/v1",
    "model": "your-model-id",
    "api_key_env": "NEUROFORGE_LLM_API_KEY",
    "timeout_seconds": 60,
    "max_retries": 3,
    "backoff_base_seconds": 0.5,
    "max_tokens": 1200,
    "temperature": 0.2,
    "pricing": [
      {
        "model": "your-model-id",
        "input_per_million": 0.0,
        "output_per_million": 0.0,
        "source": "replace with your provider price page or invoice reference",
        "retrieved_at": "YYYY-MM-DD"
      }
    ]
  }
}
```

Pricing is never invented or fetched. A cost is returned only when a matching entry carries a source and retrieval date; otherwise cost is `null` with an "unknown, not zero" note. No FX conversion is performed. Network permission (`allow_network`) is still required even when a provider is enabled.

### CLI

```powershell
neuroforge llm status -p examples/sample_django --json     # ready/available without network or secrets
neuroforge llm ask "فقط معماری را گزارش بده" -p examples/sample_django --mode report --max-steps 4
neuroforge llm models -p examples/sample_django            # requires network + configured provider
```

`llm ask` runs the model-assisted workflow: deterministic `plan` pre-analysis (mode/product/impact/context) → budgeted context pack → model tool loop → structured final JSON summary → trace and summary record under `.neuroforge/memory/llm_runs/`. The final shape (`FINAL_SCHEMA` in `llm/orchestrator.py`) asks for a concise `summary`, `reasoning_summary`, `requirements_covered`, `assumptions`, `risks`, `recommended_actions`, `next_steps`, `evidence_refs`, `confidence` and `needs_human_approval`. It never asks for private chain-of-thought. Report Mode stays read-only for project source; the trace and model summary are the only writes.

## Controlled tools (model-requested actions)

`llm/tools.py` validates arguments against JSON schemas and checks `PermissionManager` before any handler runs. Unknown tools, invalid arguments, denied permissions and high-risk approval requirements become structured tool results; handlers never bypass policy.

| Tool | Permission | Modes | Notes |
|---|---|---|---|
| `codebase_overview` | `read.project` | all | Indexed facts, architecture/stack, test files; explicitly not proof tests pass. |
| `search_code` | `read.project` | all | Query over the incremental code index. |
| `read_file` | `read.project` | all | Project-relative UTF-8 only; blocks path escape, ignored dirs, `.neuroforge`, `.env*`, `*.pem`, `*.key`, `protected_paths`/`never_touch`. |
| `impact_analysis` | `read.project` | all | Real reverse dependency/route/model/test analysis. |
| `product_requirements` | `read.project` | all | Product Intelligence discovery for a request. |
| `knowledge_search` | `read.project` | all | BM25 corpus with citations. |
| `memory_search` | `read.project` | all | ADRs, failures, architecture, sessions. |
| `record_decision` | `write.memory` | debug, full_engineering | ADR write; unavailable in Report Mode. |
| `run_project_tests` | `run.tests` | debug, full_engineering | Runs only the configured `test_command`; the model cannot supply arbitrary commands. Blocked in Report Mode. |
| `git_diff` | `read.project` | all | Working-tree changed files + bounded unified diff. |

Traces (`llm.request`, `llm.response`, `llm.tool_result`, `llm_run.finished`) include counts, statuses and redacted argument mappings, never keys or full context.

## Test status

- **Verified:** provider protocol behavior against real loopback HTTP servers for OpenAI-compatible, Anthropic and Gemini (including streaming SSE, tool calls, structured output, 429/503 retries, bounded retry exhaustion, auth errors with secret scrubbing), pricing math, tool registry validation/permissions, and orchestrator tool loops on the sample Django project.
- **Not verified:** calls to real OpenAI/Anthropic/Gemini/DeepSeek paid endpoints (no keys used), live model quality, provider-specific rate-limit edge cases not covered by the mock servers.

## MCP stdio server

`python -m neuroforge mcp --project <dir>` (or `neuroforge-mcp --project <dir>`) is a dependency-free MCP server using newline-delimited JSON-RPC 2.0. It exposes the same eight tools as the OpenCode plugin (`plan`, `analyze`, `impact`, `verify`, `memory_search`, `record_decision`, `tech_recommend`, `research_latest`) with the same JSON schemas and shells out to `neuroforge ... --json` with `shell=False`. Supports `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`, and returns empty `resources/list`/`prompts/list`. Unknown tools, invalid arguments and CLI failures return `isError: true` text content, never crash the loop.

Example configuration shape for any MCP client that supports stdio servers:

```json
{
  "mcpServers": {
    "neuroforge": {
      "command": "neuroforge-mcp",
      "args": ["--project", "D:/your-project", "--python", "D:/neuroforge/.venv/Scripts/python.exe"]
    }
  }
}
```

Tested with direct handler calls and a real subprocess pipe (`tests/test_mcp.py`), not yet inside a third-party MCP client UI.
