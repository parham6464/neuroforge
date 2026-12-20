"""Enhanced research radar tests: caching, retries, rate limits, insights, watches, stack selection and plan integration."""

from __future__ import annotations

import json
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
import yaml

from neuroforge.knowledge.research import FeedSource, ResearchRadar, extract_insight, parse_feed
from neuroforge.knowledge.sources import SourceRegistry, SourceValidator
from neuroforge.orchestrator import NeuroForge

RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Test Feed</title>
<item><title>Django security release fixes CVE-2026-1234 vulnerability</title><link>https://example.org/django-security</link><pubDate>Mon, 20 Dec 2026 08:00:00 GMT</pubDate><description>Django security patch for python teams; upgrade affected versions.</description></item>
<item><title>New open model released for python agents</title><link>https://example.org/new-model</link><pubDate>Sun, 19 Dec 2026 08:00:00 GMT</pubDate><description>Release of a large language model with python tooling.</description></item>
</channel></rss>
"""

INSIGHT_RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Insights</title>
<item><title>Django security release fixes CVE-2026-1234 vulnerability</title><link>https://example.org/sec</link><pubDate>Mon, 20 Dec 2026 08:00:00 GMT</pubDate><description>Django security patch and advisory for python teams.</description></item>
<item><title>OpenAI announces deprecation and end-of-life of legacy API</title><link>https://example.org/dep</link><pubDate>Sun, 19 Dec 2026 08:00:00 GMT</pubDate><description>The legacy completion endpoint reaches end-of-life; a migration guide is published.</description></item>
<item><title>How to migrate database schema safely: guide</title><link>https://example.org/guide</link><pubDate>Sat, 18 Dec 2026 08:00:00 GMT</pubDate><description>Practical playbook for PostgreSQL migrations and rollback.</description></item>
<item><title>New open model released for python agents</title><link>https://example.org/model</link><pubDate>Fri, 17 Dec 2026 08:00:00 GMT</pubDate><description>Release of a new model with python tooling.</description></item>
</channel></rss>
"""


class FeedState:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.routes: dict[str, dict[str, Any]] = {}
        self.counts: dict[str, int] = {}

    def route(self, path: str, body: str = RSS, *, etag: str = "", statuses: list[int] | None = None, retry_after: str = "") -> None:
        self.routes[path] = {"body": body, "etag": etag, "statuses": statuses or [200], "retry_after": retry_after}


class FeedHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return None

    def do_GET(self) -> None:  # noqa: N802
        state: FeedState = self.server.state  # type: ignore[attr-defined]
        state.requests.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}})
        route = state.routes.get(self.path)
        if route is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        count = state.counts.get(self.path, 0)
        state.counts[self.path] = count + 1
        status = route["statuses"][min(count, len(route["statuses"]) - 1)]
        if status == 200 and route.get("etag") and self.headers.get("If-None-Match") == route["etag"]:
            self.send_response(304)
            self.send_header("ETag", route["etag"])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        payload = route["body"].encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/rss+xml; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        if route.get("etag"):
            self.send_header("ETag", route["etag"])
        self.send_header("Last-Modified", "Mon, 20 Dec 2026 08:00:00 GMT")
        if route.get("retry_after") or status == 429:
            self.send_header("Retry-After", route.get("retry_after") or "0")
        self.end_headers()
        if status == 200:
            self.wfile.write(payload)


class FeedServer(ThreadingHTTPServer):
    daemon_threads = True


@pytest.fixture()
def feed_server() -> Any:
    state = FeedState()
    server = FeedServer(("127.0.0.1", 0), FeedHandler)
    server.state = state  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield {"url": f"http://127.0.0.1:{server.server_address[1]}", "state": state}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_http_cache_conditional_revalidation_freshness_and_force(feed_server: dict[str, Any], tmp_path: Path) -> None:
    base, state = feed_server["url"], feed_server["state"]
    state.route("/feed.xml", RSS, etag='"v1"')
    radar = ResearchRadar(tmp_path / "research")
    source = FeedSource("Example", base + "/feed.xml", "project-stack", ["django", "python"], refresh_minutes=30)

    run1 = radar.collect([source], ["django", "python"])
    assert run1.status == "ok" and run1.new_items == 2 and run1.insights_created == 2 and run1.not_modified == 0
    assert len(state.requests) == 1
    cache = radar._load_cache()
    assert cache[base + "/feed.xml"]["etag"] == '"v1"' and cache[base + "/feed.xml"]["trust"] == "unverified"

    # freshness window: no network request at all
    run2 = radar.collect([source], ["django", "python"], max_age_minutes=60)
    assert run2.cache_hits == 1 and run2.new_items == 0 and run2.status == "ok" and len(state.requests) == 1
    assert run2.source_results[0]["action"] == "fresh_cache"

    # revalidate with If-None-Match -> 304, nothing downloaded
    run3 = radar.collect([source], ["django", "python"], max_age_minutes=0)
    assert run3.not_modified == 1 and run3.status == "ok" and run3.sources_ok == 1 and run3.new_items == 0
    assert len(state.requests) == 2 and state.requests[-1]["headers"].get("if-none-match") == '"v1"'
    assert run3.duplicates == 0 and len(radar.all_items()) == 2

    # force ignores freshness and conditional headers -> full download, duplicates counted
    run4 = radar.collect([source], ["django", "python"], force=True, max_age_minutes=60)
    assert run4.not_modified == 0 and run4.duplicates == 2 and run4.new_items == 0 and run4.cache_hits == 0
    assert len(state.requests) == 3 and "if-none-match" not in state.requests[-1]["headers"]


def test_transient_retries_rate_limit_invalid_urls_disabled_and_unsafe_xml(feed_server: dict[str, Any], tmp_path: Path) -> None:
    base, state = feed_server["url"], feed_server["state"]
    state.route("/flaky.xml", RSS, statuses=[503, 502, 200])
    radar = ResearchRadar(tmp_path / "research-a")
    sleeps: list[float] = []
    source = FeedSource("Flaky", base + "/flaky.xml", "project-stack", ["django"])
    run = radar.collect([source], ["django"], retries=2, backoff_seconds=0.25, sleep_fn=sleeps.append)
    assert run.status == "ok" and run.retries == 2 and run.new_items == 2 and state.counts["/flaky.xml"] == 3
    assert sleeps == [0.25, 0.5]  # exponential backoff across two transient failures

    state.route("/down.xml", "", statuses=[503])
    radar2 = ResearchRadar(tmp_path / "research-b")
    down_sleeps: list[float] = []
    run2 = radar2.collect([FeedSource("Down", base + "/down.xml", "project-stack", ["django"])], [], retries=1, backoff_seconds=1.5, sleep_fn=down_sleeps.append)
    assert run2.status == "failed" and run2.retries == 1 and down_sleeps == [1.5]
    assert run2.source_errors and "HTTP Error 503" in run2.source_errors[0]["error"]

    # rate limit per host across consecutive sources
    state.route("/a.xml", RSS)
    state.route("/b.xml", RSS)
    radar3 = ResearchRadar(tmp_path / "research-c")
    rate_sleeps: list[float] = []
    sources = [
        FeedSource("A", base + "/a.xml", "project-stack", ["django"]),
        FeedSource("B", base + "/b.xml", "project-stack", ["django"]),
    ]
    run3 = radar3.collect(sources, ["django"], min_interval_seconds=0.5, sleep_fn=rate_sleeps.append, backoff_seconds=0.0)
    assert run3.status == "ok" and len(rate_sleeps) == 1 and 0.0 < rate_sleeps[0] <= 0.5

    # invalid URL, disabled source and DOCTYPE refusal are explicit, never silently passed
    state.route("/doctype.xml", '<!DOCTYPE rss [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rss version="2.0"><channel><item><title>x</title><link>https://example.org/x</link></item></channel></rss>')
    radar4 = ResearchRadar(tmp_path / "research-d")
    run4 = radar4.collect(
        [
            FeedSource("Invalid", "javascript:alert(1)", "x", []),
            FeedSource("Disabled", base + "/disabled.xml", "x", [], enabled=False),
            FeedSource("DOCTYPE", base + "/doctype.xml", "x", []),
        ],
        [],
        retries=0,
    )
    assert run4.status == "failed" and run4.sources_ok == 0
    errors = {e["source"]: e["error"] for e in run4.source_errors}
    assert "invalid URL" in errors["Invalid"]
    assert "DOCTYPE" in errors["DOCTYPE"]
    disabled_result = next(r for r in run4.source_results if r["source"] == "Disabled")
    assert "Disabled" not in errors and disabled_result["action"] == "disabled"
    assert not any(req["path"] == "/disabled.xml" for req in state.requests)


def test_actionable_insights_extraction_views_and_watch_queries(feed_server: dict[str, Any], tmp_path: Path) -> None:
    base, state = feed_server["url"], feed_server["state"]
    state.route("/insights.xml", INSIGHT_RSS)
    radar = ResearchRadar(tmp_path / "research")
    source = FeedSource("Example", base + "/insights.xml", "project-stack", ["django", "python", "postgresql", "openai", "api"])
    run = radar.collect([source], ["django", "postgresql"])
    assert run.new_items == 4 and run.insights_created == 4
    insights = {record["link"]: record for record in radar.insights()}
    security = insights["https://example.org/sec"]
    deprecation = insights["https://example.org/dep"]
    technique = insights["https://example.org/guide"]
    release = insights["https://example.org/model"]
    assert security["kind"] == "security" and "Possible security relevance" in security["security_implications"]
    assert deprecation["kind"] == "deprecation" and "Deprecated" in deprecation["why_it_matters"]
    assert technique["kind"] == "technique" and "playbook" in technique["what_changed"].lower() or "migrate" in technique["what_changed"].lower()
    assert release["kind"] == "release"
    for record in (security, deprecation, technique, release):
        assert {"what_changed", "why_it_matters", "applicable_technologies", "practical_use_cases", "limitations", "security_implications", "compatibility", "evidence", "recommended_validation", "confidence", "extraction_method"} <= set(record)
        assert record["confidence"] == "low" and "deterministic" in record["extraction_method"]
        assert record["evidence"]["url"].startswith("https://example.org/")
        assert isinstance(record["limitations"], list) and record["limitations"]
        assert "primary source" in record["recommended_validation"]
    assert radar.insights("security") and all(r["kind"] == "security" for r in radar.insights("security"))
    assert [r["link"] for r in radar.watch("security")] == ["https://example.org/sec"]
    assert [r["link"] for r in radar.watch("deprecation")] == ["https://example.org/dep"]
    assert len(radar.watch("all")) == 2
    for name in ("README.md", "sources.yaml", "latest.md", "actionable-insights.md", "security-watch.md", "deprecation-watch.md", "technology-radar.md"):
        assert (radar.base / name).exists(), name
    assert "Django security release" in (radar.base / "security-watch.md").read_text(encoding="utf-8")
    assert "Verify affected versions" in (radar.base / "security-watch.md").read_text(encoding="utf-8")
    assert "end-of-life" in (radar.base / "deprecation-watch.md").read_text(encoding="utf-8")
    actionable = (radar.base / "actionable-insights.md").read_text(encoding="utf-8")
    assert "**What changed:**" in actionable and "**Why it matters:**" in actionable and "**Recommended validation:**" in actionable and "**Confidence:** low" in actionable
    radar_md = (radar.base / "technology-radar.md").read_text(encoding="utf-8")
    assert "not an adoption radar" in radar_md.lower() and "## django" in radar_md.lower()
    stats = radar.stats()
    assert stats["insights"] == 4 and stats["security_watch"] == 1 and stats["deprecation_watch"] == 1 and stats["cache_entries"] == 1
    saved_readme = (radar.base / "README.md").read_text(encoding="utf-8")
    ResearchRadar(tmp_path / "research")
    assert (tmp_path / "research" / "README.md").read_text(encoding="utf-8") == saved_readme


def test_extract_insight_is_metadata_only_and_handles_empty_summary() -> None:
    item = parse_feed(RSS, FeedSource("Example", "https://example.org/feed", "ai-models", ["ai"]))[0]
    insight = extract_insight(item)
    assert insight["kind"] == "security" and insight["item_id"] == item.id
    assert "Django security" in insight["what_changed"] and insight["applicable_technologies"]
    plain_rss = RSS.replace("Django security release fixes CVE-2026-1234 vulnerability", "Weekly community roundup").replace("Django security patch for python teams; upgrade affected versions.", "A general update about community events.")
    item2 = parse_feed(plain_rss, FeedSource("x", "https://example.org/f", "general", []))[0]
    insight2 = extract_insight(item2)
    assert insight2["kind"] == "general" and "No direct security impact" in insight2["security_implications"]


def test_stack_source_selection_and_expanded_authoritative_source_registry(tmp_path: Path) -> None:
    radar = ResearchRadar(tmp_path / "research")
    sources = [
        FeedSource("Django", "https://example.org/django.xml", "project-stack", ["django", "python"]),
        FeedSource("Flutter", "https://example.org/flutter.xml", "project-stack", ["flutter", "dart"]),
        FeedSource("AI Models", "https://example.org/ai.xml", "ai-models", ["ai", "models"]),
        FeedSource("Web SEO", "https://example.org/web.xml", "web", ["web", "seo"]),
        FeedSource("Disabled", "https://example.org/off.xml", "project-stack", ["django"], enabled=False),
    ]
    selected = radar.sources_for_stack(["django", "python"], sources)
    names = {s.name for s in selected}
    assert names == {"Django", "AI Models"}
    assert {s.name for s in radar.sources_for_stack([], sources)} == {"Django", "Flutter", "AI Models", "Web SEO"}

    validator = SourceValidator()
    for url in (
        "https://platform.openai.com/docs",
        "https://docs.anthropic.com/",
        "https://deepmind.google/discover/blog/",
        "https://ai.meta.com/blog/",
        "https://arxiv.org/",
        "https://opencode.ai/docs/",
        "https://modelcontextprotocol.io/docs/",
        "https://python.langchain.com/docs/",
        "https://redis.io/docs/latest/",
        "https://nginx.org/en/docs/",
        "https://www.zaproxy.org/docs/",
        "https://schemathesis.readthedocs.io/",
        "https://docs.flutter.dev/",
    ):
        assert validator.assess(url).trust == "official", url
    registry = SourceRegistry()
    names = {s.name for s in registry.sources}
    assert {"OpenAI documentation", "Anthropic documentation", "Model Context Protocol", "Redis documentation", "Schemathesis documentation", "OpenCode documentation"} <= names
    for source in registry.sources:
        assert validator.assess(source.url).trust in {"official", "recognized"}, source.url
    hits = registry.for_stack(["OpenAI", "MCP", "Redis"])
    assert hits and any("Redis" in s.name or "OpenAI" in s.name or "Context Protocol" in s.name for s in hits)


def test_plan_auto_research_detects_stack_fetches_relevant_feeds_and_degrades_safely(feed_server: dict[str, Any], sample_django: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base, state = feed_server["url"], feed_server["state"]
    state.route("/django.xml", RSS)
    state.route("/flutter.xml", RSS)
    project = tmp_path / "proj"
    shutil.copytree(sample_django, project, ignore=shutil.ignore_patterns(".neuroforge", "__pycache__", "*.pyc"))
    state_dir = project / ".neuroforge"
    state_dir.mkdir(exist_ok=True)
    home = tmp_path / "home"
    monkeypatch.setenv("NEUROFORGE_HOME", str(home))
    feeds = tmp_path / "feeds.yaml"
    feeds.write_text(
        yaml.safe_dump(
            {
                "sources": [
                    {"name": "Django Feed", "url": base + "/django.xml", "category": "project-stack", "tags": ["django", "python"]},
                    {"name": "Flutter Feed", "url": base + "/flutter.xml", "category": "project-stack", "tags": ["flutter", "dart"]},
                ]
            }
        ),
        encoding="utf-8",
    )
    (state_dir / "config.json").write_text(
        json.dumps({"allow_network": True, "auto_research": True, "research_feeds_file": str(feeds), "research_refresh_minutes": 60}),
        encoding="utf-8",
    )
    nf = NeuroForge(project)
    result = nf.plan("Only report the architecture of this project.", write_memory=False)
    research = result.sections.get("research")
    assert research is not None and research["status"] == "ok" and research["new_items"] >= 1
    assert "django" in research["stack_tags"] and "python" in research["stack_tags"]
    requested_paths = {req["path"] for req in state.requests}
    assert "/django.xml" in requested_paths and "/flutter.xml" not in requested_paths
    assert (home / "research" / "actionable-insights.md").exists() and (home / "research" / "latest.md").exists()
    assert any(event["kind"] == "research.completed" for event in result.events)

    # Second plan inside the freshness window uses the cache, no additional feed request.
    before = len(state.requests)
    result2 = nf.plan("Only report the architecture of this project again.", write_memory=False)
    assert result2.sections["research"]["cache_hits"] == 1 and len(state.requests) == before

    # Automatic research failure must not break planning.
    (state_dir / "config.json").write_text(json.dumps({"allow_network": True, "auto_research": True, "research_feeds_file": str(tmp_path / "missing-feeds.yaml")}), encoding="utf-8")
    nf2 = NeuroForge(project)
    result3 = nf2.plan("Only report the architecture.", write_memory=False)
    assert result3.blueprint is not None and result3.sections.get("research") is None
    assert any(event["kind"] == "research.failed" for event in result3.events)
