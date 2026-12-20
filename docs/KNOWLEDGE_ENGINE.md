# Knowledge Engine & Research Radar

## 1. Retrieval with provenance (`knowledge.retrieval`)

- **Corpus**: 11 curated Markdown files under `knowledge/corpus/` (38 sections/chunks) covering access control, payments/idempotency, Django/PostgreSQL data integrity, Playwright testing, database test data, web performance/SEO, accessibility, deployment/capacity, uploads/SSRF, observability/reliability and context engineering.
- Every file has frontmatter: `title`, `url` (publisher documentation / standards body), `publisher`, `category`. Every chunk keeps title, section heading, publisher, URL and score.
- **Algorithm**: Okapi BM25 (`k1=1.5`, `b=0.75`) over tokenised headings/text with a small stopword list (English + Persian) and a query-synonym table (e.g. payment → idempotency, webhook, ledger). No network, no embedding provider, deterministic.
- **API**: `KnowledgeEngine.search(query, k=4, category=None, min_score=0.05) -> list[RetrievalHit]`; `hit.citation()` returns `Title — Publisher (URL)`.
- Plan reports list only citations (unique URLs); the context manager includes the top chunks under a budget.
- **Adding knowledge**: create `knowledge/corpus/<name>.md` with frontmatter; keep claims accurate and sourced to primary documentation. The BM25 index rebuilds at construction.

**Limits**: keyword/synonym retrieval does not understand every paraphrase; corpus content is foundational guidance, not a substitute for checking the current official docs before major technology decisions. No semantic/vector retrieval is implemented yet.

## 2. Source registry & validation (`knowledge.sources`)

`SourceRegistry` lists 20 authoritative starting points (OWASP WSTG/Cheat Sheets/ASVS, Django, Playwright, pytest, PostgreSQL, Gunicorn, web.dev, Google Search Central, W3C WCAG, OpenTelemetry, FastAPI, React, Next.js, Flutter, Docker, Martin Fowler, EventStorming, Anthropic context engineering).

`SourceValidator.assess(url)` classifies a URL:
- `official` — known official documentation / standards / primary domains
- `recognized` — `docs.*` / `developer.*` subdomain (organisation must still be verified)
- `community` — Medium, dev.to, Stack Overflow, Reddit, Hacker News etc.: ideas, not proof
- `unverified` — not in registry
- `invalid` — non-http(s)

This is a provenance heuristic, not a guarantee of current content accuracy.

## 3. Technology selection (`knowledge.technology`)

- **Catalog**: 5 layers and 19 options — backend (Django, FastAPI, Flask, Node.js/NestJS/Express), frontend (Next.js, React SPA, Django templates+HTMX, Vue/Nuxt), mobile (Flutter, React Native, Native Kotlin+Swift), database (PostgreSQL, MySQL/MariaDB, SQLite, MongoDB), infrastructure (single VPS + Docker Compose, managed PaaS, Kubernetes, serverless).
- **Profiles**: `ecommerce`, `fintech`, `saas`, `content`, `mobile`, `internal`; each defines explicit weights across 11 criteria (performance, accuracy, SEO, UI power, usability, scalability, security, ecosystem, maintainability, cost efficiency, compatibility). Weights sum to 1.
- **Scoring**: weighted average of curated 0–10 option scores → 0–100. Example: `content` profile favours Next.js for frontend (SEO weight 26%), while `internal` favours Django templates + HTMX (low cost/maintenance); `fintech` favours PostgreSQL for database. Current-stack options are flagged `in_current_stack`.
- **Honest caveat** printed in every report: *these are curated engineering judgements for the profile, not measured benchmarks; validate high-cost/uncertain choices with a proof of concept.*
- **TDR**: `TechnologyRecommendation.to_tdr()` produces Problem/requirements, criteria weights, weighted comparison, rationale/rejected alternatives, risks/migration notes, sources, date and confidence ("curated estimate — not benchmarked on this project").
- **Radar**: `TechnologyRadar.build(product_type, current_stack)` marks in-use technologies `adopt`, top non-adopted choice `trial`, competitive options `assess`, and known anti-patterns/end-of-life choices `hold`.

**Limits**: only the five layers above; scores are static curated data, not dynamically benchmarked on the user's hardware or workload. Reassess on measured limits, security/maintenance changes or materially superior alternatives (policy documented in the original design; not automated as a daemon).

## 4. AI News & Research Radar (`knowledge.research`)

Sources are configured in `knowledge/feeds.yaml` (10 feeds at v0.1.0):

| Source | Category | Tags |
|---|---|---|
| OpenAI News | ai-models | ai, llm, models, agents |
| Hugging Face Blog | ai-models | ai, llm, models, transformers, python |
| GitHub Blog / Changelog | coding-tools | github, devtools, ai, security, copilot |
| arXiv cs.AI | research | ai, research, agents, llm |
| Django Weblog | project-stack | django, python, web, security |
| Python Insider | project-stack | python, django, release |
| PostgreSQL News | project-stack | postgresql, database, sql |
| Flutter Blog (Medium mirror) | project-stack | flutter, dart, mobile |
| web.dev Blog | web | web, performance, seo |

### Collection rules

- **Explicit network only**: `neuroforge research run --online` (or `NeuroForge.research(online=True)` with network enabled). Without it the run is `skipped` with reason; it never claims to have fetched anything.
- Stdlib `urllib` request (UA `NeuroForgeResearch/0.1`, timeout, response size cap 2.5 MB, `Accept-Encoding: identity`), parsed by `xml.etree.ElementTree` for RSS 2.0 and Atom. Item links are restricted to `http(s)`; summaries have HTML/script stripped and are unescaped/truncated.
- **Relevance scoring**: `0.5` base + `1.2` per stack tag found in title/summary (capped at 5 tags) + up to `1.2` weak source-tag bonus (`0.3` per matching source tag not in the text) + `0.3` for high-signal categories. Labels: `high` ≥5, `useful` ≥3, `watching` ≥1.5, else `low`. Stack tags come from the project's detected stack (e.g. `django`, `python`, `postgresql`, `flutter`) or `--stack`.
- **Dedupe**: item id = first 16 hex chars of SHA-256 of link (or title). Existing ids are skipped; duplicate count is reported.
- **Errors**: network/parse failures are recorded per source in `source_errors`; status is `partial` if some fail, `failed` if all fail. No retries/backoff yet.
- **Storage (global, separate from project memory)** under `~/.neuroforge/research` (or `NEUROFORGE_HOME`):
  - `items/<id>.json`
  - `categories/<category>.md`
  - `archive/YYYY-MM-DD.md`
  - `latest.md`
  - `runs/<timestamp>.json`
  - `techniques/<slug>.json` + `techniques/README.md` via `ResearchRadar.save_technique(title, steps, when_to_use, source_url)` — the actionable Technique Library (manual curation, not automatic extraction yet).

### Live run on 2026-12-20 (isolated archive)

Command: `neuroforge research run --online --stack django,flutter,python,ai --limit 3 --project examples/sample_django`

Result: `status=ok`, `sources_ok=10/10`, `fetched=1691`, `new_items=27`, `duplicates=0`, `source_errors=[]`. Record: [`docs/evidence/research_live_run.json`](evidence/research_live_run.json). Headlines trend quickly, so treat the run as a snapshot and re-run before relying on it; items are leads to verify at the original source.

### Limits

- No automatic scheduling/daemon: run the CLI or schedule it externally.
- No full-text extraction of linked articles, no automatic technique extraction, no semantic dedupe of syndicated copies, no retry/backoff.
- Feeds can change format or block automated clients; failures are surfaced rather than hidden.
- Nothing is executed or installed from a feed item.

## 5. Agent knowledge usage

In `plan`, knowledge is retrieved by combining the request with the titles of the top essential requirements (`KnowledgeEngine.search(..., k=4)`). In `ContextManager` the top 3 chunks are included as short excerpt + citation under a 2,800-char cap and dropped first when the context budget is tight. Research archive items are retrieved on demand (`neuroforge_research_latest` tool / `research latest` CLI), not injected wholesale.
