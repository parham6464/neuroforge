"""Modular research source providers. External content is always untrusted data."""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Any

from ..knowledge.sources import SourceRegistry
from .models import SourceRecord


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def html_to_text(html: str, limit: int = 12000) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(html)
    except Exception:
        pass
    text = re.sub(r"\s+", " ", " ".join(parser.parts)).strip()
    return text[:limit]


class ResearchProvider:
    name: str = "base"
    category: str = "web"
    requires_network: bool = False
    capabilities: tuple[str, ...] = ("search",)

    def search(self, query: str, *, limit: int = 20, round_no: int = 0) -> list[SourceRecord]:
        raise NotImplementedError

    def fetch(self, source: SourceRecord) -> SourceRecord | None:
        return source if source.content else None


class OfficialDocsProvider(ResearchProvider):
    """Search curated official documentation; optionally fetch and inspect live pages."""

    name = "official_docs"
    category = "official_docs"

    def __init__(self, *, allow_network: bool = False, timeout: float = 12.0) -> None:
        self.allow_network = allow_network
        self.timeout = timeout
        self.registry = SourceRegistry()
        self.requires_network = False
        # Add specialized official docs beyond the base registry.
        self.extra = [
            ("WordPress Developer Documentation", "https://developer.wordpress.org/", ["wordpress", "cms", "php"]),
            ("GeckoView Documentation", "https://mozilla.github.io/geckoview/", ["geckoview", "android", "browser"]),
            ("Qt for Python (PySide6)", "https://doc.qt.io/qtforpython-6/", ["desktop", "python", "qt", "pyside"]),
            ("OpenCV Documentation", "https://docs.opencv.org/", ["opencv", "vision", "image"]),
            ("ONNX Runtime Documentation", "https://onnxruntime.ai/docs/", ["onnx", "ai", "inference"]),
            ("ccxt Documentation", "https://docs.ccxt.com/", ["trading", "exchange", "ccxt"]),
            ("Python tomllib Documentation", "https://docs.python.org/3/library/tomllib.html", ["python", "toml", "tomllib", "parser"]),
        ]

    def search(self, query: str, *, limit: int = 20, round_no: int = 0) -> list[SourceRecord]:
        tokens = [t for t in re.findall(r"[a-z0-9+#.-]{3,}", query.lower()) if t not in {"the", "and", "for", "with", "best", "what", "which", "how", "official", "documentation", "alternatives", "limitations", "failures", "benchmark", "security", "advisory", "compatibility", "github", "repository"}]
        scored: list[tuple[int, str, str, list[str]]] = []
        for item in self.registry.sources:
            hay = f"{item.name} {item.description} {' '.join(item.categories)}".lower()
            score = sum(1 for token in set(tokens) if token in hay)
            if score:
                scored.append((score, item.name, item.url, list(item.categories)))
        for name, url, categories in self.extra:
            hay = f"{name} {' '.join(categories)}".lower()
            score = sum(1 for token in set(tokens) if token in hay)
            if score:
                scored.append((score + 1, name, url, list(categories)))
        scored.sort(key=lambda row: (-row[0], row[1]))
        results: list[SourceRecord] = []
        for index, (_, name, url, categories) in enumerate(scored[:limit]):
            results.append(
                SourceRecord(
                    id=f"official-{abs(hash(url)) % 100000}-{index}",
                    url=url,
                    title=name,
                    provider=self.name,
                    category=self.category,
                    is_primary=True,
                    snippet=", ".join(categories),
                    content="",
                    metadata={"categories": categories, "round": round_no, "retrieval_mode": "catalog_only"},
                )
            )
        return results

    def fetch(self, source: SourceRecord) -> SourceRecord | None:
        if source.content:
            return source
        if not self.allow_network:
            source.accessible = False
            source.metadata["fetch_error"] = "network disabled; catalog metadata is not substantive inspection"
            return None
        try:
            request = urllib.request.Request(source.url, headers={"User-Agent": "NeuroForge-Research/0.4 (+local engineering agent)"})
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                content_type = response.headers.get("Content-Type", "")
                raw = response.read(400_000)
                text = raw.decode("utf-8", errors="replace")
            if "html" in content_type.lower() or "<html" in text[:500].lower():
                text = html_to_text(text)
            if len(text.strip()) < 120:
                source.accessible = False
                source.metadata["fetch_error"] = "fetched content was not substantive"
                return None
            source.content = text[:12000]
            source.accessible = True
            return source
        except Exception as exc:
            source.accessible = False
            source.metadata["fetch_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
            return None


class GitHubRepositoryProvider(ResearchProvider):
    """GitHub repository search and metadata/README inspection through the public REST API."""

    name = "github"
    category = "source_code"
    requires_network = True

    def __init__(self, *, allow_network: bool = False, timeout: float = 12.0) -> None:
        self.allow_network = allow_network
        self.timeout = timeout

    def _get(self, url: str) -> Any:
        request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "NeuroForge-Research/0.4"})
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read(500_000).decode("utf-8", errors="replace"))

    def search(self, query: str, *, limit: int = 15, round_no: int = 0) -> list[SourceRecord]:
        if not self.allow_network:
            return []
        cleaned = re.sub(r"\b(?:official documentation|limitations|failures|security advisory|benchmark|alternatives)\b", " ", query, flags=re.IGNORECASE)
        words = [w for w in re.findall(r"[A-Za-z0-9_.+-]{2,}", cleaned) if w.lower() not in {"what", "which", "best", "find", "compare", "and", "the", "for", "with"}]
        q = " ".join(words[:8]) or query[:100]
        url = "https://api.github.com/search/repositories?q=" + urllib.parse.quote(q) + f"&sort=stars&order=desc&per_page={min(limit, 30)}"
        try:
            data = self._get(url)
        except Exception:
            raise
        results: list[SourceRecord] = []
        for index, repo in enumerate(data.get("items", [])[:limit]):
            full_name = repo.get("full_name") or f"repo-{index}"
            results.append(
                SourceRecord(
                    id=f"github-{full_name}",
                    url=repo.get("html_url") or f"https://github.com/{full_name}",
                    title=full_name,
                    provider=self.name,
                    category=self.category,
                    is_primary=True,
                    published_at=str(repo.get("pushed_at") or ""),
                    snippet=str(repo.get("description") or ""),
                    content="",
                    candidates=[
                        {
                            "id": full_name.lower().replace("/", "-"),
                            "name": full_name,
                            "description": str(repo.get("description") or ""),
                            "repo_url": repo.get("html_url"),
                            "scores": {
                                "maintenance": 9 if str(repo.get("pushed_at") or "") >= "2025" and not repo.get("archived") else 4,
                                "security": 6,
                                "functional_fit": 7,
                            },
                            "risks": (["repository archived"] if repo.get("archived") else []),
                            "maturity": "mature" if (repo.get("stargazers_count") or 0) > 500 else "emerging",
                            "cost": 0.0,
                            "license": (repo.get("license") or {}).get("spdx_id") if isinstance(repo.get("license"), dict) else None,
                            "stars": repo.get("stargazers_count"),
                        }
                    ],
                    metadata={"round": round_no, "stars": repo.get("stargazers_count"), "forks": repo.get("forks_count"), "open_issues": repo.get("open_issues_count"), "pushed_at": repo.get("pushed_at"), "archived": repo.get("archived"), "license": (repo.get("license") or {}).get("spdx_id") if isinstance(repo.get("license"), dict) else None},
                )
            )
        return results

    def fetch(self, source: SourceRecord) -> SourceRecord | None:
        if source.content:
            return source
        if not self.allow_network:
            return None
        full_name = source.title
        try:
            repo = self._get(f"https://api.github.com/repos/{full_name}")
            readme_text = ""
            try:
                request = urllib.request.Request(f"https://api.github.com/repos/{full_name}/readme", headers={"Accept": "application/vnd.github.raw+json", "User-Agent": "NeuroForge-Research/0.4"})
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    readme_text = response.read(300_000).decode("utf-8", errors="replace")
            except Exception as exc:
                source.metadata["readme_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
            content_parts = [
                f"Repository: {full_name}",
                f"Description: {repo.get('description') or ''}",
                f"Archived: {repo.get('archived')}; stars: {repo.get('stargazers_count')}; forks: {repo.get('forks_count')}; open issues: {repo.get('open_issues_count')}; pushed_at: {repo.get('pushed_at')}",
                f"Default branch: {repo.get('default_branch')}; license: {(repo.get('license') or {}).get('spdx_id') if isinstance(repo.get('license'), dict) else 'unknown'}",
                f"Topics: {', '.join(repo.get('topics') or [])}",
                readme_text[:9000],
            ]
            source.content = "\n".join(content_parts).strip()
            if len(source.content) < 120:
                source.accessible = False
                return None
            source.metadata.update({"round": source.metadata.get("round", 0), "license": (repo.get("license") or {}).get("spdx_id") if isinstance(repo.get("license"), dict) else None, "archived": repo.get("archived"), "pushed_at": repo.get("pushed_at")})
            return source
        except Exception as exc:
            source.accessible = False
            source.metadata["fetch_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
            return None


class ArxivProvider(ResearchProvider):
    name = "arxiv"
    category = "scientific"
    requires_network = True

    def __init__(self, *, allow_network: bool = False, timeout: float = 12.0) -> None:
        self.allow_network = allow_network
        self.timeout = timeout

    def search(self, query: str, *, limit: int = 10, round_no: int = 0) -> list[SourceRecord]:
        if not self.allow_network:
            return []
        words = re.findall(r"[A-Za-z]{3,}", query)[:8]
        if not words:
            return []
        url = "https://export.arxiv.org/api/query?search_query=" + urllib.parse.quote(" AND ".join(f"all:{w}" for w in words)) + f"&start=0&max_results={min(limit, 20)}"
        request = urllib.request.Request(url, headers={"User-Agent": "NeuroForge-Research/0.4"})
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            xml = response.read(500_000)
        root = ET.fromstring(xml)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        results: list[SourceRecord] = []
        for entry in root.findall("a:entry", ns)[:limit]:
            link = entry.find("a:id", ns)
            title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
            summary = (entry.findtext("a:summary", default="", namespaces=ns) or "").strip()
            published = entry.findtext("a:published", default="", namespaces=ns) or ""
            entry_url = link.text if link is not None else ""
            if not entry_url:
                continue
            results.append(SourceRecord(id=f"arxiv-{abs(hash(entry_url)) % 100000}", url=entry_url, title=title, provider=self.name, category=self.category, is_primary=True, published_at=published, snippet=summary[:300], content="", metadata={"round": round_no, "abstract": summary}, stance="inconclusive"))
        return results

    def fetch(self, source: SourceRecord) -> SourceRecord | None:
        abstract = str(source.metadata.get("abstract") or "")
        if len(abstract) >= 120:
            source.content = f"{source.title}\nAbstract: {abstract}"
            return source
        source.accessible = False
        return None


def build_default_research_providers(*, allow_network: bool = False) -> list[ResearchProvider]:
    providers: list[ResearchProvider] = [OfficialDocsProvider(allow_network=allow_network)]
    if allow_network:
        providers.extend([GitHubRepositoryProvider(allow_network=True), ArxivProvider(allow_network=True)])
    return providers


__all__ = ["ArxivProvider", "GitHubRepositoryProvider", "OfficialDocsProvider", "ResearchProvider", "build_default_research_providers", "html_to_text"]
