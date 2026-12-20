"""Local BM25 retrieval over a curated, cited knowledge corpus.

No embedding provider or network access is required. Every retrieved chunk
keeps its original title, publisher and URL so recommendations can show
provenance.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

CORPUS_DIR = Path(__file__).parent / "corpus"

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "not", "but", "you", "your", "have",
    "has", "had", "can", "could", "should", "would", "will", "into", "when", "then", "than", "also", "its", "their",
    "they", "them", "use", "used", "using", "only", "more", "most", "each", "every", "which", "what", "who", "how",
    "why", "where", "所有", "را", "به", "از", "در", "که", "این", "آن", "با", "برای", "می", "های", "ها", "یک",
    "است", "شود", "کند", "شده", "تا", "هم", "یا", "بر", "نه", "هر", "چه", "اما", "اگر", "باید", "دارد", "بودن",
}

_SYNONYMS: dict[str, list[str]] = {
    "payment": ["idempotency", "webhook", "ledger", "refund", "transaction"],
    "payments": ["idempotency", "webhook", "ledger", "refund", "transaction"],
    "پرداخت": ["idempotency", "webhook", "ledger", "refund"],
    "security": ["authorization", "owasp", "injection", "access", "upload"],
    "امنیت": ["authorization", "owasp", "access"],
    "auth": ["authentication", "authorization", "session", "access"],
    "login": ["authentication", "session", "rate", "limiting"],
    "slow": ["performance", "latency", "index", "caching", "workers"],
    "performance": ["latency", "throughput", "workers", "caching", "vitals"],
    "seo": ["crawlers", "structured", "sitemaps", "canonical", "ssr", "metadata"],
    "test": ["pytest", "playwright", "database", "isolation", "evidence"],
    "testing": ["playwright", "database", "integration", "isolation", "evidence"],
    "database": ["transaction", "constraints", "migration", "locking", "postgresql"],
    "deploy": ["workers", "capacity", "backups", "readiness", "monitoring"],
    "deployment": ["workers", "capacity", "readiness", "backups"],
    "upload": ["upload", "magic", "content-disposition", "svg"],
    "accessibility": ["keyboard", "wcag", "labels", "contrast", "focus"],
    "cache": ["caching", "redis", "ttl", "invalidation"],
    "debug": ["logs", "logging", "trace", "correlation"],
    "observability": ["logs", "metrics", "traces", "opentelemetry"],
}


@dataclass
class KnowledgeChunk:
    id: str
    title: str
    heading: str
    text: str
    url: str
    publisher: str
    category: str
    source_file: str
    tokens: list[str] = field(default_factory=list)
    tf: dict[str, int] = field(default_factory=dict)


@dataclass
class RetrievalHit:
    chunk_id: str
    title: str
    heading: str
    url: str
    publisher: str
    category: str
    text: str
    score: float
    source_file: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def citation(self) -> str:
        return f"{self.title} — {self.publisher} ({self.url})"


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, flags=re.DOTALL)
    if not match:
        return {}, text
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip("\"'")
    return meta, match.group(2)


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9\u0600-\u06FF]+", text.lower()) if len(t) >= 2 and t not in _STOPWORDS]


class KnowledgeEngine:
    def __init__(self, corpus_dir: str | Path | None = None) -> None:
        self.corpus_dir = Path(corpus_dir) if corpus_dir else CORPUS_DIR
        self.chunks: list[KnowledgeChunk] = []
        self._df: Counter[str] = Counter()
        self._load()

    def _load(self) -> None:
        self.chunks = []
        self._df = Counter()
        for file in sorted(self.corpus_dir.glob("*.md")):
            meta, body = _parse_frontmatter(file.read_text(encoding="utf-8"))
            title = meta.get("title", file.stem.replace("-", " "))
            url = meta.get("url", "")
            publisher = meta.get("publisher", "")
            category = meta.get("category", "general")
            sections = re.split(r"(?m)^##\s+(.+?)\s*$", body)
            parts: list[tuple[str, str]]
            if len(sections) >= 3:
                parts = [(title, sections[0])]
                for i in range(1, len(sections), 2):
                    parts.append((sections[i].strip(), sections[i + 1].strip()))
            else:
                parts = [(title, body.strip())]
            for index, (heading, section_text) in enumerate(parts):
                if not section_text.strip():
                    continue
                full_text = f"{heading}\n{section_text.strip()}"
                tokens = _tokenize(f"{title} {full_text}")
                tf = dict(Counter(tokens))
                self.chunks.append(
                    KnowledgeChunk(
                        id=f"{file.stem}#{index}",
                        title=title,
                        heading=heading,
                        text=section_text.strip(),
                        url=url,
                        publisher=publisher,
                        category=category,
                        source_file=file.name,
                        tokens=tokens,
                        tf=tf,
                    )
                )
        for chunk in self.chunks:
            for term in chunk.tf:
                self._df[term] += 1

    @property
    def document_count(self) -> int:
        return len(self.chunks)

    @property
    def avg_doc_length(self) -> float:
        return (sum(len(c.tokens) for c in self.chunks) / len(self.chunks)) if self.chunks else 0.0

    def search(self, query: str, *, k: int = 4, category: str | None = None, min_score: float = 0.05) -> list[RetrievalHit]:
        base_tokens = _tokenize(query)
        if not base_tokens:
            return []
        expanded = list(base_tokens)
        for tok in base_tokens:
            expanded.extend(_SYNONYMS.get(tok, []))
        expanded = list(dict.fromkeys(expanded))
        n_docs = len(self.chunks)
        if n_docs == 0:
            return []
        avgdl = self.avg_doc_length or 1.0
        k1, b = 1.5, 0.75
        hits: list[RetrievalHit] = []
        for chunk in self.chunks:
            if category and chunk.category != category:
                continue
            score = 0.0
            dl = len(chunk.tokens) or 1
            for term in expanded:
                tf = chunk.tf.get(term, 0)
                if tf == 0:
                    continue
                idf = math.log(1 + (n_docs - self._df[term] + 0.5) / (self._df[term] + 0.5))
                score += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / avgdl))
            if score > min_score:
                hits.append(
                    RetrievalHit(
                        chunk_id=chunk.id,
                        title=chunk.title,
                        heading=chunk.heading,
                        url=chunk.url,
                        publisher=chunk.publisher,
                        category=chunk.category,
                        text=chunk.text,
                        score=round(score, 4),
                        source_file=chunk.source_file,
                    )
                )
        hits.sort(key=lambda h: (-h.score, h.chunk_id))
        return hits[:k]

    def categories(self) -> list[str]:
        return sorted({c.category for c in self.chunks})

    def stats(self) -> dict[str, Any]:
        return {
            "chunks": len(self.chunks),
            "files": len({c.source_file for c in self.chunks}),
            "categories": self.categories(),
            "avg_doc_length": round(self.avg_doc_length, 1),
        }
