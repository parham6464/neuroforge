"""Knowledge engine tests: BM25 retrieval, sources, technology selection, radar, research feeds."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from neuroforge.knowledge.research import FeedSource, ResearchRadar, load_feed_sources, parse_feed, score_item
from neuroforge.knowledge.retrieval import KnowledgeEngine
from neuroforge.knowledge.sources import SourceRegistry, SourceValidator
from neuroforge.knowledge.technology import PRODUCT_PROFILES, TechnologyRadar, TechnologySelector

RSS_FIXTURE = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Example Feed</title>
<item><title>Django security release for python teams</title><link>https://example.org/django-release</link><pubDate>Mon, 20 Dec 2026 08:00:00 GMT</pubDate><description><![CDATA[<p>New <b>Django</b> patch for python developers &amp; security fixes.</p><script>alert(1)</script>]]></description></item>
<item><title>Rust compiler update</title><link>https://example.org/rust</link><pubDate>Sun, 19 Dec 2026 08:00:00 GMT</pubDate><description>Performance work on the Rust compiler.</description></item>
<item><title>Unsafe link</title><link>javascript:alert(1)</link><description>Should be skipped</description></item>
</channel></rss>"""

ATOM_FIXTURE = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>AI Feed</title>
<entry><title>New open model for coding agents</title><link rel="alternate" href="https://example.org/ai-model"/><published>2026-12-19T10:00:00Z</published><summary>Large language model release for agents and python tooling.</summary></entry>
<entry><title>Feed entry without link</title><updated>2026-12-18T10:00:00Z</updated><summary>Skipped because no link exists.</summary></entry>
</feed>"""


# --------------------------------------------------------------------------- BM25
def test_bm25_retrieval_finds_relevant_sourced_chunks() -> None:
    engine = KnowledgeEngine()
    stats = engine.stats()
    assert stats["chunks"] >= 25 and stats["files"] >= 8
    assert {"security", "testing", "payments", "database"} <= set(stats["categories"])

    payment_hits = engine.search("how to make payment webhooks idempotent and avoid duplicate refunds", k=4)
    assert payment_hits and payment_hits[0].score > 0
    assert any("payment" in (h.category + " " + h.title).lower() for h in payment_hits[:2])
    assert all(h.url.startswith("https://") and h.publisher and h.text for h in payment_hits)
    assert [h.score for h in payment_hits] == sorted([h.score for h in payment_hits], reverse=True)

    browser_hits = engine.search("playwright test browser console errors", k=3)
    assert any("Playwright" in h.title or "browser" in h.title.lower() for h in browser_hits[:2])
    db_hits = engine.search("test data cleanup isolated database run id", k=3)
    assert any("database" in h.title.lower() or "data" in h.title.lower() for h in db_hits[:2])
    assert engine.search("zzzzqqqqxxxx", k=3) == []


def test_category_filter_and_result_serialisation() -> None:
    engine = KnowledgeEngine()
    hits = engine.search("authorization session password security", k=5, category="security")
    assert hits and all(h.category == "security" for h in hits)
    assert len(engine.search("security", k=2)) <= 2
    payload = hits[0].to_dict()
    assert set(payload) >= {"chunk_id", "title", "url", "publisher", "text", "score"}
    assert json.dumps(payload, ensure_ascii=False)
    assert hits[0].citation().endswith(f"({hits[0].url})")


# --------------------------------------------------------------------------- sources
def test_source_validator_trust_classification() -> None:
    validator = SourceValidator()
    assert validator.assess("https://owasp.org/www-project-web-security-testing-guide/").trust == "official"
    assert validator.assess("https://docs.djangoproject.com/en/stable/").trust == "official"
    assert validator.assess("https://docs.python.org/3/").trust == "official"
    assert validator.assess("https://medium.com/@someone/post").trust == "community"
    assert validator.assess("https://random-blog.example.com/post").trust == "unverified"
    assert validator.assess("ftp://example.com/file").trust == "invalid"
    assert validator.assess("not a url").trust == "invalid"


def test_source_registry_search_and_stack_matching() -> None:
    registry = SourceRegistry()
    assert len(registry.sources) >= 18
    for source in registry.sources:
        assert SourceValidator().assess(source.url).trust in {"official", "recognized"}
    hits = registry.search("payments security")
    assert hits and any("OWASP" in s.name for s in hits)
    django_sources = registry.for_stack(["Django", "pytest", "PostgreSQL"])
    names = " ".join(s.name for s in django_sources)
    assert "Django" in names and "pytest" in names


# --------------------------------------------------------------------------- technology
def test_technology_ranking_changes_with_product_profile() -> None:
    selector = TechnologySelector()
    content = selector.recommend("frontend", "content")
    internal = selector.recommend("frontend", "internal")
    assert content.ranked[0].name == "Next.js (React)", [r.name for r in content.ranked]
    assert internal.ranked[0].name == "Django templates + HTMX", [r.name for r in internal.ranked]
    assert content.weights["seo"] > internal.weights["seo"]
    assert internal.weights["cost_efficiency"] > content.weights["cost_efficiency"]
    assert abs(sum(content.weights.values()) - 1.0) < 1e-6

    fintech_db = selector.recommend("database", "fintech")
    assert fintech_db.ranked[0].name == "PostgreSQL"
    assert fintech_db.ranked[0].score > fintech_db.ranked[1].score
    assert all(0 <= r.score <= 100 for r in fintech_db.ranked)

    current = selector.recommend("backend", "ecommerce", current_stack=["Django"])
    django = [r for r in current.ranked if r.name == "Django"][0]
    assert django.in_current_stack is True
    assert "not measured benchmarks" in current.caveat

    with pytest.raises(KeyError):
        selector.recommend("quantum", "saas")
    with pytest.raises(KeyError):
        selector.recommend("backend", "underwater basket weaving")
    assert {"ecommerce", "fintech", "saas", "content", "mobile", "internal"} == set(PRODUCT_PROFILES)
    assert len(selector.evaluate_all("ecommerce")) == 5


def test_tdr_contains_required_decision_sections() -> None:
    rec = TechnologySelector().recommend("backend", "fintech", current_stack=["Django"])
    tdr = rec.to_tdr("TDR-0042")
    assert tdr.startswith("# Technology Decision Record TDR-0042")
    for section in ("Problem and requirements", "Evaluation criteria and weights", "Weighted comparison", "Rationale and rejected alternatives", "Risks, limitations and migration considerations", "Sources", "not benchmarked"):
        assert section in tdr, section
    assert "| Criterion | Weight |" in tdr and "https://docs.djangoproject.com/en/stable/" in tdr
    md = rec.to_markdown()
    assert "Weighted score /100" in md and "Recommended:" in md


def test_technology_radar_rings_and_markdown() -> None:
    radar_builder = TechnologyRadar()
    radar = radar_builder.build(product_type="fintech", current_stack=["Django", "PostgreSQL"])
    rings = {entry["ring"] for entry in radar["entries"]}
    assert {"adopt", "trial", "assess", "hold"} <= rings
    adopted = {e["technology"] for e in radar["entries"] if e["ring"] == "adopt"}
    assert {"Django", "PostgreSQL"} <= adopted
    assert any(e["ring"] == "hold" for e in radar["entries"])
    markdown = radar_builder.to_markdown(radar)
    assert "# Technology Radar" in markdown and "| adopt | Django |" in markdown and "| hold |" in markdown


# --------------------------------------------------------------------------- feeds / research
def test_parse_rss_and_atom_feeds() -> None:
    rss_items = parse_feed(RSS_FIXTURE, FeedSource("Example", "https://example.org/feed", "project-stack", ["django", "python"]))
    assert len(rss_items) == 2
    first = rss_items[0]
    assert first.title == "Django security release for python teams"
    assert first.link == "https://example.org/django-release" and first.published.startswith("Mon")
    assert "Django patch" in first.summary and "&" in first.summary and "<script" not in first.summary and "alert" not in first.summary
    assert first.id and len(first.id) == 16
    assert all(not i.link.startswith("javascript:") for i in rss_items)

    atom_items = parse_feed(ATOM_FIXTURE, FeedSource("AI", "https://example.org/atom", "ai-models", ["ai", "python"]))
    assert len(atom_items) == 1
    assert atom_items[0].link == "https://example.org/ai-model" and atom_items[0].published.startswith("2026-12-19")
    assert atom_items[0].summary.startswith("Large language model release")

    with pytest.raises(ValueError):
        parse_feed("<rss><broken>", FeedSource("bad", "https://example.org/bad", "x"))


def test_score_item_prioritises_stack_relevance() -> None:
    items = parse_feed(RSS_FIXTURE, FeedSource("Example", "https://example.org/feed", "project-stack", ["django", "python"]))
    scored = [score_item(item, ["django", "python"]) for item in items]
    django_item, rust_item = scored
    assert django_item.relevance_score > rust_item.relevance_score
    assert {"django", "python"} <= set(django_item.matched_tags)
    assert django_item.relevance_label in {"useful", "high"}
    assert rust_item.matched_tags == []


def test_default_feed_registry_is_well_formed() -> None:
    sources = load_feed_sources()
    assert len(sources) >= 8
    assert {"OpenAI News", "GitHub Blog", "Django Weblog"} <= {s.name for s in sources}
    for source in sources:
        assert source.url.startswith("https://") and source.category and source.tags


def _serve(files: dict[str, tuple[int, str]]) -> tuple[ThreadingHTTPServer, threading.Thread, str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            status, body = files.get(self.path, (404, "not found"))
            payload = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/rss+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, f"http://127.0.0.1:{server.server_address[1]}"


def test_offline_research_is_explicitly_skipped(tmp_path: Path) -> None:
    radar = ResearchRadar(tmp_path / "research")
    run = radar.collect([FeedSource("Example", "http://127.0.0.1:9/never-called", "ai-models", ["ai"])], ["django"], offline=True)
    assert run.status == "skipped" and run.offline is True and run.fetched == 0 and run.new_items == 0
    assert "disabled" in run.message and run.source_errors == []
    assert radar.latest() == []
    assert len(radar.runs()) == 1 and radar.runs()[0]["status"] == "skipped"
    assert "skipped" in run.to_markdown()


def test_research_collects_dedupes_archives_and_reports_source_errors(tmp_path: Path) -> None:
    server, _thread, base = _serve({"/rss.xml": (200, RSS_FIXTURE), "/atom.xml": (200, ATOM_FIXTURE), "/bad.xml": (200, "<rss><broken>")})
    try:
        sources = [
            FeedSource("Example RSS", base + "/rss.xml", "project-stack", ["django", "python"]),
            FeedSource("Duplicate RSS", base + "/rss.xml", "project-stack", ["django", "python"]),
            FeedSource("AI Atom", base + "/atom.xml", "ai-models", ["ai", "agents"]),
            FeedSource("Broken Feed", base + "/bad.xml", "research", []),
            FeedSource("Missing Feed", base + "/missing.xml", "research", []),
        ]
        radar = ResearchRadar(tmp_path / "global-research")
        run = radar.collect(sources, ["django", "python", "agents"], offline=False, limit_per_source=5, timeout=5)
        assert run.sources_total == 5 and run.sources_ok == 3
        assert run.status == "partial" and len(run.source_errors) == 2
        assert {e["source"] for e in run.source_errors} == {"Broken Feed", "Missing Feed"}
        assert run.new_items == 3  # 2 RSS + 1 Atom; duplicate source contributes duplicates only
        assert run.duplicates == 2
        assert run.fetched == 5
        items = radar.latest()
        assert len(items) == 3
        by_title = {i.title: i for i in items}
        assert "django" in by_title["Django security release for python teams"].matched_tags
        assert by_title["Django security release for python teams"].relevance_score > by_title["Rust compiler update"].relevance_score
        newest = by_title.get("New open model for coding agents")
        assert newest is not None and "agents" in newest.matched_tags and newest.fetched_at
        assert (radar.base / "latest.md").exists() and "Django security release" in (radar.base / "latest.md").read_text(encoding="utf-8")
        assert list((radar.base / "archive").glob("*.md")) and list((radar.base / "categories").glob("*.md"))
        assert list((radar.base / "runs").glob("*.json"))
        assert radar.search("Django security")[0].title.startswith("Django")

        # second run: no new items, everything is de-duplicated
        run2 = radar.collect(sources[:3], ["django"], offline=False, limit_per_source=5, timeout=5)
        assert run2.status == "ok" and run2.new_items == 0 and run2.duplicates == 5
        assert len(radar.all_items()) == 3

        stats = radar.stats()
        assert stats["items"] == 3 and stats["high_relevance"] >= 1 or stats["high_relevance"] == 0
        assert {"project-stack", "ai-models"} <= set(stats["categories"])

        technique = radar.save_technique(
            "Isolate database tests with tmp_path",
            ["Create a fresh SQLite file per test", "Verify rows through a new connection", "Delete the file in teardown"],
            when_to_use="Database integration tests",
            source_url="https://docs.pytest.org/en/stable/how-to/fixtures.html",
        )
        assert technique["id"] == "isolate-database-tests-with-tmp-path"
        assert radar.techniques() and "Isolate database tests" in (radar.base / "techniques" / "README.md").read_text(encoding="utf-8")
        with pytest.raises(ValueError):
            radar.save_technique("Bad source", ["step"], source_url="javascript:alert(1)")
        with pytest.raises(ValueError):
            radar.save_technique("No steps", [])
    finally:
        server.shutdown()
        server.server_close()
