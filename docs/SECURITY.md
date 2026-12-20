# Security Policy & Design

## Reporting a vulnerability

Please open a private security advisory on the GitHub repository (Security → Report a vulnerability) instead of a public issue, and include reproduction steps and affected version. This is a v0.1.0 alpha maintained on a best-effort basis; no bug bounty is offered.

## Design principles

- **Least privilege by default.** `PermissionManager` centralises action risks. Local reads, memory writes, tests, local test DB, local browser and (by the coding agent) source edits are allowed in ordinary local work. Network reads require explicit configuration/flag. Deleting files, pushing, intrusive security tests, production databases, production deploys and financial actions require explicit grants/approval and are denied otherwise.
- **Report Mode is strictly read-only** for project files, external databases and commands. It writes only NeuroForge's own trace/memory under `.neuroforge/`.
- **Secrets never belong in NeuroForge data.** Config stores only the *name* of an environment variable for an optional LLM provider (`api_key_env`); the value is read from the environment at call time and never logged or persisted. No provider API key is needed for any deterministic engine.
- **No shell interpolation.** `CommandTestRunner`, reviewer git calls and the OpenCode plugin spawn argument arrays with `shell=False`. Test commands come from trusted local configuration or explicit CLI input.
- **Project code is never imported or executed by analyzers.** Python uses `ast.parse`; JS/TS/Dart use Tree-sitter ASTs (optional extra) with regex fallback when wheels are absent. Files are read as text.
- **Network is opt-in.** The research radar fetches public feeds only with `--online` (or explicit API call), uses a user agent, timeout and size cap, parses XML with stdlib ElementTree, accepts only http(s) links, and never executes downloaded content or scripts.
- **Test data cannot touch production.** `TestDataManager` refuses production-looking environments/paths, creates a unique disposable SQLite file per run, validates identifiers, records a manifest, verifies persisted rows via fresh connections and removes only its own database even on failure.
- **Evidence over trust.** Reviewers act on the real working tree diff; the Quality Gate only passes when required checks actually executed and passed.

## Security scanning in NeuroForge

`testing.security.SecurityScanner` is a conservative heuristic helper:

- Secrets: private key blocks, AWS access key ids, GitHub tokens, Slack tokens, Stripe live secret keys, generic hard-coded credential assignments with placeholder filtering.
- Dangerous patterns: unsafe `yaml.load`, string-formatted SQL, `subprocess(..., shell=True)`, `eval`/`exec`, `pickle.load(s)`, debug mode/wildcard hosts in settings, `.innerHTML =`, `dangerouslySetInnerHTML`, `document.write`.
- Inline suppression: `nf: allow` or `nosec` on the line.
- `scan_files` skips tests/examples/fixtures and ignored directories by default; `IndependentReviewer` scans only changed files (including tests) for secrets/static issues.

It is **not** a replacement for dedicated SAST/DAST/dependency scanners (Semgrep, Bandit, pip-audit, OWASP ZAP, Dependabot). Regex rules can miss obfuscated secrets and can flag look-alike patterns; findings require human judgement. Our own repository is scanned in tests to keep high/critical findings at zero.

## Data handled by the demo store

The `examples/demo_store` RTL cafe app stores customer name, phone, product/order details in a local disposable SQLite DB for demonstration. It sets CSP, X-Content-Type-Options, X-Frame-Options, Referrer-Policy and no-store caching; escapes output by building DOM nodes with `textContent`; validates input server-side; uses parameterised SQL, row checks and idempotency keys. It is a local example, not a hardened public payment portal (no TLS termination, authentication, rate limiting or real gateway signature verification).

## v0.2.0 security updates

- **LLM providers:** API keys are read only from named environment variables; headers are never logged; provider/transport error messages are scrubbed of key values; trace events record counts/usage, not keys or full prompt bodies; model tool arguments are redacted for secret-looking keys. Defaults keep network blocked (`allow_network=false`); enabling a provider alone does not bypass network permission.
- **Tool registry:** every model-requested tool passes JSON-Schema validation and `PermissionManager` before execution. `read_file` blocks traversal/absolute paths, ignored dirs, `.neuroforge`, `.env*`, `.pem`, `.key` and configured protected paths. `run_project_tests` runs only the configured `test_command`; the model cannot supply arbitrary commands. Report Mode denies all write/test tools.
- **Pricing/estimator:** no bundled or fabricated provider prices; every entry needs source + retrieval date; missing prices are unknown, not zero; no FX conversion.
- **Research:** untrusted feed XML rejects `DOCTYPE`/`ENTITY`; HTTP cache and rate limits bound network use; insights are labelled low-confidence metadata heuristics.
- **OpenCode plugin:** dependency-free entry point removes npm supply-chain dependency; installer writes no secrets and does not edit `opencode.json(c)`; backups before reinstall; dry-run/uninstall; validation imports installed plugin with Node and runs CLI smoke. Tool JSON is kept valid within host limits.
- **DAST adapters:** require explicit authorization, refuse `NEUROFORGE_ENV=production`, default to localhost only unless remote explicitly allowed; absent tools return BLOCKED evidence.
- **Dependency audit:** OSV lookup is explicit online opt-in; dependency versions come from manifests/lockfiles; failures are unknown; scheduled CI security workflow runs `pip-audit` and NeuroForge static scan.

## Known security limitations (v0.2.0)

- The optional LLM/agent integrations send prompts/context to whatever endpoint you configure; results are not sandboxed. Paid provider live calls and real model benchmarks were not exercised.
- Tool-using agents can still do harmful things outside NeuroForge; the permission policy is enforced on NeuroForge APIs/CLI/plugin/MCP paths, not as an OS sandbox. Run untrusted code in containers/VMs.
- The three-mode router and review checks are heuristics; a determined or confused agent could ignore NeuroForge entirely. Integrations should require `verify` PASS for completion claims.
- No encrypted-at-rest memory; `.neuroforge` should be git-ignored (default) and protected like any project notes.
- Print/JSON reports may include code snippets or model/command outputs; avoid pasting real secrets into project files or prompts.
- PostgreSQL/Testcontainers adapters were fake-driver tested only; DAST adapters were mocked/blocked only; live scans/permissions should be validated in your authorized isolated environment. CI `pip-audit` schedule results appear once pushed to GitHub.
