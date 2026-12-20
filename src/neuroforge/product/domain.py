"""Domain packs loading and bilingual domain detection."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from ..core.modes import normalize_text

PACKS_DIR = Path(__file__).parent / "packs"


@dataclass
class DomainPack:
    id: str
    title: str
    title_fa: str
    keywords: list[str] = field(default_factory=list)
    keywords_fa: list[str] = field(default_factory=list)
    roles: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    lifecycles: list[dict[str, Any]] = field(default_factory=list)
    requirements: list[dict[str, Any]] = field(default_factory=list)
    journeys: list[dict[str, Any]] = field(default_factory=list)
    edge_cases: list[str] = field(default_factory=list)
    security: list[str] = field(default_factory=list)
    testing: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@lru_cache(maxsize=1)
def load_packs(packs_dir: str | None = None) -> tuple[DomainPack, ...]:
    directory = Path(packs_dir) if packs_dir else PACKS_DIR
    packs: list[DomainPack] = []
    for file in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(file.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"domain pack must be a mapping: {file.name}")
        required = {"id", "title", "title_fa", "keywords", "keywords_fa", "requirements"}
        missing = required - set(data)
        if missing:
            raise ValueError(f"domain pack {file.name} is missing: {sorted(missing)}")
        data.setdefault("roles", [])
        data.setdefault("entities", [])
        data.setdefault("lifecycles", [])
        data.setdefault("journeys", [])
        data.setdefault("edge_cases", [])
        data.setdefault("security", [])
        data.setdefault("testing", [])
        packs.append(DomainPack(**data))
    ids = [p.id for p in packs]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate domain pack ids")
    return tuple(packs)


@dataclass
class DomainDetection:
    domain: str
    title: str
    title_fa: str
    score: float
    confidence: str  # high | medium | low
    request_hits: list[str] = field(default_factory=list)
    codebase_hits: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _keyword_hits(text: str, keyword: str) -> bool:
    """Word-boundary-ish match that works for Persian multi-word phrases too."""
    kw = normalize_text(keyword)
    if not kw:
        return False
    if re.search(r"[\u0600-\u06FF]", kw):
        return kw in text
    return re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", text) is not None


class DomainDetector:
    def __init__(self, packs: tuple[DomainPack, ...] | None = None) -> None:
        self.packs = packs or load_packs()

    def detect(self, request: str, codebase_terms: set[str] | None = None, *, top: int | None = 3) -> list[DomainDetection]:
        text = normalize_text(request)
        results: list[DomainDetection] = []
        for pack in self.packs:
            request_hits: list[str] = []
            for kw in list(pack.keywords) + list(pack.keywords_fa):
                if _keyword_hits(text, kw) and kw not in request_hits:
                    request_hits.append(kw)
            code_hits: list[str] = []
            for kw in pack.keywords:
                base = normalize_text(kw).replace(" ", "_").replace("-", "_")
                for token in {base, base.replace("_", "")}:
                    if token and any(token == t or token in t for t in (codebase_terms or set())):
                        code_hits.append(kw)
                        break
            score = len(request_hits) * 3.0 + min(len(code_hits), 8) * 0.5
            if request_hits:
                score += 1.0
            if score <= 0:
                continue
            confidence = "high" if len(request_hits) >= 2 or (request_hits and code_hits) else "medium" if request_hits or len(code_hits) >= 3 else "low"
            results.append(
                DomainDetection(
                    domain=pack.id,
                    title=pack.title,
                    title_fa=pack.title_fa,
                    score=round(score, 2),
                    confidence=confidence,
                    request_hits=request_hits,
                    codebase_hits=code_hits[:10],
                )
            )
        results.sort(key=lambda d: (-d.score, d.domain))
        if top is None:
            return results
        return results[:top]
