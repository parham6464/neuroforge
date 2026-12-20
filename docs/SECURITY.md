# Security Policy & Design

## Reporting a vulnerability

Please open a private security advisory on the GitHub repository (Security → Report a vulnerability) instead of a public issue, and include reproduction steps and affected version. This is a v0.1.0 alpha maintained on a best-effort basis; no bug bounty is offered.

## Design principles

- **Least privilege by default.** `PermissionManager` centralises action risks. Local reads, memory writes, tests, local test DB, local browser and (by the coding agent) source edits are allowed in ordinary local work. Network reads require explicit configuration/flag. Deleting files, pushing, intrusive security tests, production databases, production deploys and financial actions require explicit grants/approval and are denied otherwise.
- **Report Mode is strictly read-only** for project files, external databases and commands. It writes only NeuroForge's own trace/memory under `.neuroforge/`.
- **Secrets never belong in NeuroForge data.** Config stores only the *name* of an environment variable for an optional LLM provider (`api_key_env`); the value is read from the environment at call time and never logged or persisted. No provider API key is needed for any deterministic engine.
- **No shell interpolation.** `CommandTestRunner`, reviewer git calls and the OpenCode plugin spawn argument arrays with `shell=False`. Test commands come from trusted local configuration or explicit CLI input.
- **Project code is never imported or executed by analyzers.** Python uses `ast.parse`; JS/TS/Dart use regex; files are read as text.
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

## Known security limitations (v0.1.0)

- The optional OpenAI-compatible provider sends prompts/context to whatever endpoint the user configures; results are not sandboxed. Provider calls are not part of the default deterministic flow.
- Tool-using agents can still do harmful things outside NeuroForge; the permission policy is enforced on NeuroForge APIs/CLI paths, not as an OS sandbox. Run untrusted code in containers/VMs.
- The three-mode router and review checks are heuristics; a determined or confused agent could ignore NeuroForge entirely. Integrations should require `verify` PASS for completion claims.
- No encrypted-at-rest memory; `.neuroforge` should be git-ignored (default) and protected like any project notes.
- The print/JSON reports may include code snippets or model/command outputs; avoid pasting real secrets into project files or prompts.
- Dependency vulnerabilities: dependencies are limited (`typer`, `rich`, `PyYAML`, optional `playwright`, dev `pytest`, `ruff`); no automated audit job is wired yet. Use updated versions and run `pip audit` in your environment.
