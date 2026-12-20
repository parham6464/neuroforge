"""Curated registry of authoritative sources with explicit trust classification."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlparse

_OFFICIAL_DOMAINS = {
    "owasp.org", "docs.djangoproject.com", "www.djangoproject.com", "playwright.dev", "docs.python.org",
    "www.postgresql.org", "dev.mysql.com", "sqlite.org", "web.dev", "developers.google.com", "www.w3.org",
    "docs.gunicorn.org", "opentelemetry.io", "fastapi.tiangolo.com", "flask.palletsprojects.com", "react.dev",
    "nextjs.org", "docs.docker.com", "docs.flutter.dev", "dart.dev", "nodejs.org", "learn.microsoft.com",
    "docs.github.com", "www.anthropic.com", "martinfowler.com", "www.eventstorming.com", "www.nngroup.com",
}

_COMMUNITY_DOMAINS = {"medium.com", "dev.to", "stackoverflow.com", "reddit.com", "news.ycombinator.com", "hashnode.dev"}


@dataclass
class Source:
    name: str
    url: str
    categories: list[str] = field(default_factory=list)
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SourceAssessment:
    url: str
    host: str
    trust: str  # official | community | unverified | invalid
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SourceValidator:
    """Heuristic provenance classification; it does not browse or vouch for content."""

    def assess(self, url: str) -> SourceAssessment:
        try:
            parsed = urlparse(url)
        except ValueError:
            return SourceAssessment(url, "", "invalid", "URL cannot be parsed")
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return SourceAssessment(url, parsed.netloc, "invalid", "only http(s) URLs with a host are accepted")
        host = parsed.hostname.lower()
        base = ".".join(host.split(".")[-2:])
        if host in _OFFICIAL_DOMAINS or base in _OFFICIAL_DOMAINS:
            return SourceAssessment(url, host, "official", "official project, standards body or primary documentation domain")
        if host.startswith("docs.") or host.startswith("developer."):
            return SourceAssessment(url, host, "recognized", "documentation subdomain; verify the organisation owns it")
        if base in _COMMUNITY_DOMAINS:
            return SourceAssessment(url, host, "community", "community content: useful for ideas, not authoritative proof")
        return SourceAssessment(url, host, "unverified", "domain is not in the curated trust registry")


class SourceRegistry:
    def __init__(self) -> None:
        self.sources: list[Source] = [
            Source("OWASP Web Security Testing Guide", "https://owasp.org/www-project-web-security-testing-guide/", ["security", "testing"], "Methodology for security and business-logic testing"),
            Source("OWASP Cheat Sheet Series", "https://cheatsheetseries.owasp.org/", ["security", "payments", "uploads"], "Short implementation guidance on security topics"),
            Source("OWASP ASVS", "https://owasp.org/www-project-application-security-verification-standard/", ["security", "requirements"], "Application security requirements checklist"),
            Source("Django documentation", "https://docs.djangoproject.com/en/stable/", ["python", "django", "database"], "Official Django framework docs"),
            Source("Playwright documentation", "https://playwright.dev/docs/intro", ["testing", "browser"], "Official browser automation and test docs"),
            Source("pytest documentation", "https://docs.pytest.org/en/stable/", ["testing", "python"], "Official pytest docs"),
            Source("PostgreSQL documentation", "https://www.postgresql.org/docs/current/", ["database", "postgresql"], "Official PostgreSQL manual"),
            Source("Gunicorn design", "https://docs.gunicorn.org/en/stable/design.html", ["deployment", "python"], "Worker models and server design"),
            Source("web.dev Core Web Vitals", "https://web.dev/articles/vitals", ["web", "performance", "seo"], "Performance metrics explained by Google Chrome team"),
            Source("Google Search Central", "https://developers.google.com/search/docs", ["seo"], "Official search documentation"),
            Source("W3C WCAG 2.2", "https://www.w3.org/TR/WCAG22/", ["accessibility", "frontend"], "Accessibility standard"),
            Source("OpenTelemetry documentation", "https://opentelemetry.io/docs/", ["observability", "deployment"], "Open standard for traces, metrics and logs"),
            Source("FastAPI documentation", "https://fastapi.tiangolo.com/", ["python", "backend"], "Official FastAPI docs"),
            Source("React documentation", "https://react.dev/", ["frontend", "javascript"], "Official React docs"),
            Source("Next.js documentation", "https://nextjs.org/docs", ["frontend", "seo"], "Official Next.js docs"),
            Source("Flutter documentation", "https://docs.flutter.dev/", ["mobile", "dart"], "Official Flutter docs"),
            Source("Docker documentation", "https://docs.docker.com/", ["deployment", "infrastructure"], "Official Docker docs"),
            Source("Martin Fowler — architecture", "https://martinfowler.com/architecture/", ["architecture"], "Established architecture writing and patterns"),
            Source("EventStorming", "https://www.eventstorming.com/", ["product", "domain"], "Collaborative domain discovery method"),
            Source("Anthropic — effective context engineering", "https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents", ["ai-engineering"], "Agent context engineering guidance"),
        ]

    def search(self, query: str) -> list[Source]:
        tokens = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) >= 2]
        scored: list[tuple[int, Source]] = []
        for source in self.sources:
            hay = f"{source.name} {source.description} {' '.join(source.categories)}".lower()
            score = sum(1 for t in tokens if t in hay)
            if score:
                scored.append((score, source))
        scored.sort(key=lambda pair: (-pair[0], pair[1].name))
        return [source for _, source in scored]

    def for_stack(self, technologies: list[str]) -> list[Source]:
        query = " ".join(technologies)
        return self.search(query)
