"""AI news & research radar with a persistent, deduplicated global archive.

Network access is explicit. Offline runs are reported as skipped, never as
successful research. Feeds are parsed as untrusted XML (stdlib ElementTree,
no external entities are resolved by default); remote scripts are never run.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from ..workspace import safe_slug

DEFAULT_FEEDS = Path(__file__).parent / "feeds.yaml"
_UA = "NeuroForgeResearch/0.1 (+https://github.com/parham6464/neuroforge)"


@dataclass
class FeedSource:
    name: str
    url: str
    category: str
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FeedItem:
    id: str
    title: str
    link: str
    published: str
    summary: str
    source: str
    category: str
    tags: list[str] = field(default_factory=list)
    fetched_at: str = ""
    relevance_score: float = 0.0
    relevance_label: str = "low"
    matched_tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FeedItem:
        return cls(**{k: data.get(k, v) for k, v in {
            "id": "", "title": "", "link": "", "published": "", "summary": "", "source": "", "category": "general",
            "tags": [], "fetched_at": "", "relevance_score": 0.0, "relevance_label": "low", "matched_tags": [],
        }.items()})


@dataclass
class ResearchRun:
    run_at: str
    status: str  # ok | partial | failed | skipped
    message: str = ""
    offline: bool = False
    sources_total: int = 0
    sources_ok: int = 0
    fetched: int = 0
    new_items: int = 0
    duplicates: int = 0
    source_errors: list[dict[str, str]] = field(default_factory=list)
    new_item_ids: list[str] = field(default_factory=list)
    stack_tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            "# Research Run",
            "",
            f"- **At:** {self.run_at}",
            f"- **Status:** `{self.status}` — {self.message or 'completed'}",
            f"- **Sources:** {self.sources_ok}/{self.sources_total} ok",
            f"- **Items:** fetched {self.fetched}, new {self.new_items}, duplicates {self.duplicates}",
        ]
        if self.source_errors:
            lines += ["", "## Source errors (reported, not hidden)"]
            for error in self.source_errors:
                lines.append(f"- {error.get('source')}: {error.get('error')}")
        if self.stack_tags:
            lines += ["", f"**Stack focus:** {', '.join(self.stack_tags)}"]
        return "\n".join(lines) + "\n"


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_feed_sources(path: str | Path | None = None) -> list[FeedSource]:
    file = Path(path) if path else DEFAULT_FEEDS
    data = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
    raw_sources = data.get("sources", []) if isinstance(data, dict) else []
    sources: list[FeedSource] = []
    for raw in raw_sources:
        if not isinstance(raw, dict) or not raw.get("name") or not raw.get("url"):
            continue
        tags = raw.get("tags", [])
        sources.append(
            FeedSource(
                name=str(raw["name"]),
                url=str(raw["url"]),
                category=str(raw.get("category", "general")),
                tags=[str(t).lower() for t in (tags if isinstance(tags, list) else [])],
            )
        )
    return sources


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _clean_html(text: str, limit: int = 600) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _safe_link(link: str) -> str | None:
    link = (link or "").strip()
    return link if link.startswith(("http://", "https://")) else None


def _item_id(link: str, title: str) -> str:
    return hashlib.sha256((link or title).encode("utf-8")).hexdigest()[:16]


def parse_feed(xml_text: str, source: FeedSource) -> list[FeedItem]:
    """Parse RSS 2.0 or Atom into FeedItems (unscored, unfetched dates)."""
    try:
        root = ET.fromstring(xml_text.strip())
    except ET.ParseError as exc:
        raise ValueError(f"invalid feed XML: {exc}") from exc
    items: list[FeedItem] = []
    for node in root.iter():
        if _local(node.tag) not in {"item", "entry"}:
            continue
        values: dict[str, str] = {}
        link = ""
        for child in list(node):
            name = _local(child.tag)
            if name == "link":
                href = child.attrib.get("href")
                rel = child.attrib.get("rel", "alternate")
                text = (child.text or "").strip()
                if href and rel == "alternate":
                    link = href
                elif text and not href:
                    link = text
                elif href and not link:
                    link = href
                continue
            if name in {"title", "description", "summary", "content", "encoded", "pubdate", "published", "updated", "id", "guid"}:
                text = "".join(child.itertext()).strip()
                if text and name not in values:
                    values[name] = text
        title = _clean_html(values.get("title", ""), 220)
        link = _safe_link(link or values.get("guid", ""))
        if not title or not link:
            continue
        published = values.get("pubdate") or values.get("published") or values.get("updated") or ""
        summary_raw = values.get("description") or values.get("summary") or values.get("content") or values.get("encoded") or ""
        items.append(
            FeedItem(
                id=_item_id(link, title),
                title=title,
                link=link,
                published=published.strip()[:80],
                summary=_clean_html(summary_raw),
                source=source.name,
                category=source.category,
                tags=list(source.tags),
            )
        )
    return items


def score_item(item: FeedItem, stack_tags: list[str] | tuple[str, ...] = ()) -> FeedItem:
    # Relevance is mostly about what the item says (title + summary). Source-level
    # tags give only a small bonus so unrelated items from a focused feed do not
    # outrank genuinely relevant items elsewhere.
    text_hay = f"{item.title} {item.summary}".lower()
    score = 0.5
    matched: list[str] = []
    source_bonus = 0.0
    for tag in dict.fromkeys(t.lower().strip() for t in stack_tags):
        if len(tag) < 2:
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(tag)}(?![a-z0-9])", text_hay):
            matched.append(tag)
        elif tag in item.tags:
            source_bonus += 0.3
    score += min(len(matched), 5) * 1.2 + min(source_bonus, 1.2)
    if item.category in {"ai-models", "agents-mcp", "coding-tools", "research", "project-stack"}:
        score += 0.3
    item.relevance_score = round(min(score, 9.0), 2)
    item.matched_tags = matched
    item.relevance_label = "high" if score >= 5 else "useful" if score >= 3 else "watching" if score >= 1.5 else "low"
    return item


class ResearchRadar:
    def __init__(self, research_dir: str | Path) -> None:
        self.base = Path(research_dir)
        for sub in ("items", "categories", "archive", "runs", "techniques"):
            (self.base / sub).mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ collection
    def collect(
        self,
        sources: list[FeedSource] | None = None,
        stack_tags: list[str] | tuple[str, ...] = (),
        *,
        offline: bool = False,
        limit_per_source: int = 8,
        timeout: int = 12,
    ) -> ResearchRun:
        sources = sources if sources is not None else load_feed_sources()
        run = ResearchRun(
            run_at=_now_iso(), status="skipped", offline=offline, sources_total=len(sources), stack_tags=list(stack_tags),
        )
        if offline:
            run.message = "network research is disabled (offline mode or --online not passed); no feeds were fetched"
            self._write_run(run)
            return run
        existing = {p.stem for p in (self.base / "items").glob("*.json")}
        fetched_at = _now_iso()
        all_new: list[FeedItem] = []
        for source in sources:
            try:
                request = urllib.request.Request(
                    source.url,
                    headers={"User-Agent": _UA, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.5", "Accept-Encoding": "identity"},
                )
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    raw = response.read(2_500_000)
                items = parse_feed(raw.decode("utf-8", errors="replace"), source)
                run.sources_ok += 1
            except (urllib.error.URLError, TimeoutError, ValueError, OSError, UnicodeError) as exc:
                run.source_errors.append({"source": source.name, "error": f"{type(exc).__name__}: {exc}"[:240]})
                continue
            run.fetched += len(items)
            for item in items[:limit_per_source]:
                scored = score_item(item, stack_tags)
                if scored.id in existing:
                    run.duplicates += 1
                    continue
                scored.fetched_at = fetched_at
                existing.add(scored.id)
                self._write_item(scored)
                all_new.append(scored)
        run.new_items = len(all_new)
        run.new_item_ids = [i.id for i in all_new]
        run.status = "ok" if not run.source_errors else ("partial" if run.sources_ok else "failed")
        if run.status == "ok":
            run.message = "all feeds fetched successfully"
        elif run.status == "partial":
            run.message = "some feeds failed; see source_errors"
        else:
            run.message = "all feeds failed; nothing was fetched"
        self._write_run(run, all_new)
        self._rebuild_views()
        return run

    def _write_run(self, run: ResearchRun, new_items: list[FeedItem] | None = None) -> None:
        stamp = re.sub(r"[^0-9T]", "", run.run_at)[:15] or str(int(time.time()))
        payload = run.to_dict()
        (self.base / "runs" / f"{stamp}.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if run.offline:
            return
        lines = [run.to_markdown()]
        if new_items:
            lines += ["## New in this run"]
            for item in new_items:
                lines.append(f"- **[{item.title}]({item.link})** — {item.source} ({item.published or 'date unknown'}) • score {item.relevance_score} `{item.relevance_label}`")
        archive_file = self.base / "archive" / f"{run.run_at[:10]}.md"
        mode = "a" if archive_file.exists() else "w"
        with archive_file.open(mode, encoding="utf-8") as handle:
            if mode == "a":
                handle.write("\n---\n\n")
            handle.write("\n".join(lines) + "\n")

    def _write_item(self, item: FeedItem) -> None:
        (self.base / "items" / f"{item.id}.json").write_text(json.dumps(item.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        category_file = self.base / "categories" / f"{safe_slug(item.category)}.md"
        with category_file.open("a", encoding="utf-8") as handle:
            handle.write(f"- **[{item.title}]({item.link})** — {item.source}; {item.published or 'date unknown'}; tags: {', '.join(item.tags) or '—'}; score {item.relevance_score} `{item.relevance_label}`\n")

    def all_items(self) -> list[FeedItem]:
        items: list[FeedItem] = []
        for file in (self.base / "items").glob("*.json"):
            try:
                items.append(FeedItem.from_dict(json.loads(file.read_text(encoding="utf-8"))))
            except (OSError, json.JSONDecodeError, TypeError):
                continue
        items.sort(key=lambda i: (-i.relevance_score, i.fetched_at, i.title), reverse=False)
        return items

    def latest(self, limit: int = 25) -> list[FeedItem]:
        return self.all_items()[:limit]

    def search(self, query: str, limit: int = 15) -> list[FeedItem]:
        terms = [t for t in re.findall(r"[a-z0-9\u0600-\u06FF]+", query.lower()) if len(t) >= 2]
        if not terms:
            return []
        hits: list[tuple[int, FeedItem]] = []
        for item in self.all_items():
            hay = f"{item.title} {item.summary} {' '.join(item.tags)} {item.source}".lower()
            score = sum(hay.count(term) for term in terms)
            if score:
                hits.append((score, item))
        hits.sort(key=lambda pair: (-pair[0], -pair[1].relevance_score))
        return [item for _, item in hits[:limit]]

    def _rebuild_views(self) -> None:
        items = self.all_items()
        lines = ["# Research Radar — Latest", "", "Global knowledge archive, separate from project memory. Verify claims at the linked primary source before adopting.", ""]
        for item in items[:25]:
            lines.append(f"- **[{item.title}]({item.link})** — {item.source} • {item.category} • {item.fetched_at[:10]} • score {item.relevance_score} `{item.relevance_label}`")
        (self.base / "latest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        by_category: dict[str, list[FeedItem]] = {}
        for item in items:
            by_category.setdefault(item.category, []).append(item)
        for category, entries in by_category.items():
            body = [f"# Research — {category}", ""]
            for item in entries[:50]:
                body.append(f"- **[{item.title}]({item.link})** — {item.source}; {item.published or 'date unknown'}; tags: {', '.join(item.tags) or '—'}; score {item.relevance_score} `{item.relevance_label}`")
            (self.base / "categories" / f"{safe_slug(category)}.md").write_text("\n".join(body) + "\n", encoding="utf-8")

    # ------------------------------------------------------------------ technique library
    def save_technique(self, title: str, steps: list[str], *, when_to_use: str = "", source_url: str = "", item_id: str = "") -> dict[str, Any]:
        if not title.strip() or not steps:
            raise ValueError("a technique needs a title and at least one step")
        if source_url and not _safe_link(source_url):
            raise ValueError("source_url must be http(s)")
        slug = safe_slug(title)
        record = {
            "id": slug,
            "title": title.strip(),
            "when_to_use": when_to_use,
            "steps": [s.strip() for s in steps if s.strip()],
            "source_url": source_url,
            "item_id": item_id,
            "saved_at": _now_iso(),
        }
        (self.base / "techniques" / f"{slug}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self._rebuild_techniques()
        return record

    def techniques(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for file in sorted((self.base / "techniques").glob("*.json")):
            try:
                records.append(json.loads(file.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        return records

    def _rebuild_techniques(self) -> None:
        records = self.techniques()
        lines = ["# Actionable Technique Library", "", "Practical techniques extracted from research. Re-check compatibility and security before adopting.", ""]
        for record in records:
            lines += [f"## {record['title']}", "", f"- When to use: {record.get('when_to_use') or '—'}"]
            if record.get("source_url"):
                lines.append(f"- Source: {record['source_url']}")
            lines += [f"- {step}" for step in record.get("steps", [])]
            lines.append("")
        (self.base / "techniques" / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def runs(self, limit: int = 10) -> list[dict[str, Any]]:
        runs: list[dict[str, Any]] = []
        for file in sorted((self.base / "runs").glob("*.json"), reverse=True)[:limit]:
            try:
                runs.append(json.loads(file.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        return runs

    def stats(self) -> dict[str, Any]:
        items = self.all_items()
        return {
            "archive_dir": str(self.base),
            "items": len(items),
            "sources": sorted({i.source for i in items}),
            "categories": sorted({i.category for i in items}),
            "techniques": len(self.techniques()),
            "high_relevance": sum(1 for i in items if i.relevance_label == "high"),
        }
