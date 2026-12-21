"""Evidence-based architecture and stack detection."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

from ..workspace import read_text_safe
from .codebase import CodebaseIndex

_PY_PACKAGES = {
    "django": "Django",
    "rest_framework": "Django REST Framework",
    "fastapi": "FastAPI",
    "flask": "Flask",
    "sqlalchemy": "SQLAlchemy",
    "celery": "Celery",
    "redis": "Redis",
    "pytest": "pytest",
    "playwright": "Playwright",
    "psycopg": "PostgreSQL",
    "psycopg2": "PostgreSQL",
    "pymysql": "MySQL",
    "mysqlclient": "MySQL",
    "pymongo": "MongoDB",
    "httpx": "httpx",
    "pydantic": "Pydantic",
}

_REQ_TECH = {
    "django": "Django",
    "djangorestframework": "Django REST Framework",
    "fastapi": "FastAPI",
    "flask": "Flask",
    "sqlalchemy": "SQLAlchemy",
    "celery": "Celery",
    "redis": "Redis",
    "psycopg": "PostgreSQL",
    "psycopg2-binary": "PostgreSQL",
    "psycopg2": "PostgreSQL",
    "mysqlclient": "MySQL",
    "pymysql": "MySQL",
    "pymongo": "MongoDB",
    "pytest": "pytest",
    "playwright": "Playwright",
    "gunicorn": "Gunicorn",
    "uvicorn": "Uvicorn",
}


@dataclass
class ArchitectureProfile:
    primary_language: str = "unknown"
    backend: list[str] = field(default_factory=list)
    frontend: list[str] = field(default_factory=list)
    mobile: list[str] = field(default_factory=list)
    databases: list[str] = field(default_factory=list)
    infrastructure: list[str] = field(default_factory=list)
    testing: list[str] = field(default_factory=list)
    architecture_style: str = "Unknown / general software project"
    entry_points: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    unknowns: list[str] = field(default_factory=list)

    @property
    def frameworks(self) -> list[str]:
        return sorted(dict.fromkeys(self.backend + self.frontend + self.mobile))

    def stack_technologies(self) -> list[str]:
        return sorted(dict.fromkeys(self.frameworks + self.databases + self.infrastructure + self.testing))

    def stack_tags(self) -> list[str]:
        """Lower-case tokens used to match research sources."""
        tags: set[str] = set()
        for tech in self.stack_technologies() + [self.primary_language]:
            tags.update(part.lower() for part in tech.replace("/", " ").split() if len(part) > 1)
        return sorted(tags)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["frameworks"] = self.frameworks
        data["stack"] = self.stack_technologies()
        return data

    def to_markdown(self) -> str:
        def bullets(items: list[str]) -> str:
            return ", ".join(items) if items else "_none detected_"

        lines = [
            "# Architecture Map",
            "",
            f"- **Primary language:** {self.primary_language}",
            f"- **Style:** {self.architecture_style}",
            f"- **Backend:** {bullets(self.backend)}",
            f"- **Frontend:** {bullets(self.frontend)}",
            f"- **Mobile:** {bullets(self.mobile)}",
            f"- **Databases / stores:** {bullets(self.databases)}",
            f"- **Infrastructure:** {bullets(self.infrastructure)}",
            f"- **Testing:** {bullets(self.testing)}",
            f"- **Entry points:** {bullets(self.entry_points)}",
            "",
            "## Evidence",
            *[f"- {e}" for e in self.evidence],
        ]
        if self.unknowns:
            lines += ["", "## Unknowns", *[f"- {u}" for u in self.unknowns]]
        return "\n".join(lines) + "\n"


class ArchitectureDetector:
    """Detect stack from actual files and imports, recording evidence for each claim."""

    def detect(self, index: CodebaseIndex) -> ArchitectureProfile:
        analyses = index.load_analyses()
        profile = ArchitectureProfile()
        backend = _Adder(profile, "backend")
        frontend = _Adder(profile, "frontend")
        mobile = _Adder(profile, "mobile")
        databases = _Adder(profile, "databases")
        infra = _Adder(profile, "infrastructure")
        testing = _Adder(profile, "testing")

        if not analyses:
            profile.unknowns.append("no indexed files")
            return profile

        non_primary = {"binary", "unknown", "text", "json", "yaml", "toml", "markdown", "html", "css", "scss", "sass", "less", "xml", "ini", "rst", "dockerfile", "makefile", "shell", "bash", "powershell", "batch", "sql"}
        langs = Counter(a.language for a in analyses.values() if (a.language or "").lower() not in non_primary)
        if not langs:
            langs = Counter(a.language for a in analyses.values() if a.language and (a.language or "").lower() not in {"binary", "unknown"})
        if langs:
            profile.primary_language = langs.most_common(1)[0][0]

        # ---- imports
        seen_import_evidence: set[tuple[str, str]] = set()
        for rel, analysis in analyses.items():
            for imp in analysis.imports:
                if analysis.language == "python":
                    root = imp.raw.lstrip(".").split(".")[0]
                    tech = _PY_PACKAGES.get(root)
                    if tech and ("py", tech) not in seen_import_evidence:
                        seen_import_evidence.add(("py", tech))
                        _bucket_for(tech, backend, frontend, databases, infra, testing)
                        profile.evidence.append(f"{tech} imported in {rel}")
                elif analysis.language in {"javascript", "typescript"} and not imp.raw.startswith("."):
                    pkg = "/".join(imp.raw.split("/")[:2]) if imp.raw.startswith("@") else imp.raw.split("/")[0]
                    if pkg in {"react", "next", "vue", "nuxt", "svelte", "astro", "vite", "tailwindcss", "express", "fastify", "@nestjs/core", "typescript", "mongoose", "pg", "mysql2", "better-sqlite3", "prisma", "@prisma/client", "jest", "vitest", "playwright", "cypress"}:
                        key = ("js", pkg)
                        if key not in seen_import_evidence:
                            seen_import_evidence.add(key)
                            _js_package(pkg, profile, backend, frontend, databases, testing)
                            profile.evidence.append(f"{pkg} imported in {rel}")
                elif analysis.language == "dart":
                    if imp.raw == "package:flutter/material.dart" or imp.raw.startswith("package:flutter/"):
                        if "Flutter" not in mobile:
                            mobile.add("Flutter", "flutter")
                            profile.evidence.append(f"Flutter framework imported in {rel}")
                    elif imp.raw == "package:flutter_test/flutter_test.dart":
                        testing.add("flutter_test", "flutter_test import")

        # ---- manifests
        pkg_json = analyses.get("package.json") or analyses.get("frontend/package.json")
        if pkg_json:
            try:
                pkg_path = index.root / (pkg_json.path)
                payload = json.loads(pkg_path.read_text(encoding="utf-8"))
                deps = {**payload.get("dependencies", {}), **payload.get("devDependencies", {})}
                for dep in deps:
                    if dep in {"react", "next", "vue", "nuxt", "svelte", "astro", "vite", "tailwindcss", "express", "fastify", "@nestjs/core", "typescript", "mongoose", "pg", "mysql2", "better-sqlite3", "prisma", "@prisma/client", "jest", "vitest", "playwright", "cypress"}:
                        if ("js", dep) not in seen_import_evidence:
                            seen_import_evidence.add(("js", dep))
                            _js_package(dep, profile, backend, frontend, databases, testing)
                            profile.evidence.append(f"{dep} listed in package.json dependencies")
            except (OSError, ValueError, TypeError):
                profile.unknowns.append("package.json could not be parsed")

        for rel, analysis in analyses.items():
            if analysis.language == "dart" or rel.endswith("pubspec.yaml"):
                text = read_text_safe(index.root / rel) or ""
                if "flutter" in text and (rel.endswith("pubspec.yaml") or "package:flutter" in text):
                    if "Flutter" not in mobile:
                        mobile.add("Flutter", "pubspec.yaml declares Flutter" if rel.endswith("pubspec.yaml") else f"Flutter import in {rel}")
                        profile.evidence.append("Flutter declared in pubspec.yaml" if rel.endswith("pubspec.yaml") else f"Flutter package used in {rel}")
                for dep, tech, bucket in (
                    ("flutter_riverpod", "Riverpod", None), ("provider", "Provider", None), ("dio", "Dio", None),
                    ("go_router", "go_router", None), ("sqflite", "SQLite", databases), ("http", "http", None),
                    ("cloud_firestore", "Firestore", databases), ("firebase_auth", "Firebase Auth", None),
                ):
                    if rel.endswith("pubspec.yaml") and f"{dep}:" in text:
                        if bucket is not None:
                            bucket.add(tech, f"pubspec.yaml uses {dep}")
                        profile.evidence.append(f"{dep} declared in pubspec.yaml")

        for rel in analyses:
            name = rel.rsplit("/", 1)[-1].lower()
            text = read_text_safe(index.root / rel) or ""
            if name.startswith("requirements") or name == "pyproject.toml":
                lowered = text.lower()
                for req, tech in _REQ_TECH.items():
                    if req in lowered:
                        marker = f"{rel} declares {tech}"
                        if marker not in profile.evidence and tech not in (backend.items + frontend.items + mobile.items + databases.items + testing.items + infra.items):
                            _bucket_for(tech, backend, frontend, databases, infra, testing)
                            profile.evidence.append(marker)

        # ---- files/patterns
        names = set(analyses)
        if "manage.py" in names or any(n.endswith("/manage.py") for n in names):
            backend.add("Django", "manage.py present")
            profile.evidence.append("manage.py present (Django entry point)")
        for rel in sorted(names):
            base = rel.rsplit("/", 1)[-1]
            if base in {"wsgi.py", "asgi.py"}:
                profile.entry_points.append(rel)
            if base in {"Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}:
                infra.add("Docker", f"{base} present")
                if base != "Dockerfile":
                    infra.add("Docker Compose", f"{base} present")
                profile.evidence.append(f"{base} found at {rel}")
            if base in {"main.py", "app.py", "server.py", "server.js", "index.js", "main.ts", "main.tsx", "lib/main.dart", "main.dart"} and rel.count("/") <= 3:
                profile.entry_points.append(rel)

        # architecture style + settings hints
        settings_blob = "\n".join(
            read_text_safe(index.root / rel) or ""
            for rel in names
            if rel.rsplit("/", 1)[-1] in {"settings.py", "settings", "config.py"} or rel.endswith("settings/base.py")
        )[:200_000]
        low_settings = settings_blob.lower()
        if "sqlite3" in low_settings or any(i.raw.startswith("sqlite3") for a in analyses.values() for i in a.imports):
            databases.add("SQLite", "sqlite3 detected")
        if "postgresql" in low_settings or "postgres" in low_settings:
            databases.add("PostgreSQL", "PostgreSQL DATABASES engine in settings")
        if "mysql" in low_settings:
            databases.add("MySQL", "MySQL DATABASES engine in settings")
        if "redis" in low_settings and "Redis" not in infra.items:
            infra.add("Redis", "redis referenced in settings")
        if "debug = true" in low_settings:
            profile.unknowns.append("DEBUG=True appears in Django settings; verify it is not used in production")
        elif "debug = false" in low_settings:
            profile.evidence.append("DEBUG=False configured in settings")

        if "Flutter" in mobile.items and (backend.items):
            profile.architecture_style = f"Flutter mobile client with a {backend.items[0]} backend API"
        elif "Next.js" in frontend.items:
            profile.architecture_style = "Next.js full-stack web application"
        elif frontend.items and backend.items:
            profile.architecture_style = f"API + SPA ({frontend.items[0]} frontend, {backend.items[0]} backend)"
        elif "Django" in backend.items:
            profile.architecture_style = "Django full-stack monolith"
        elif backend.items:
            profile.architecture_style = f"{backend.items[0]} service"
        elif mobile.items:
            profile.architecture_style = f"{mobile.items[0]} client application"
        elif frontend.items:
            profile.architecture_style = f"{frontend.items[0]} frontend project"
        else:
            profile.architecture_style = f"{profile.primary_language} project (no web framework detected)"
            profile.unknowns.append("no application framework was detected from imports or manifests")

        if not profile.entry_points:
            profile.unknowns.append("no conventional entry point found")
        profile.entry_points = sorted(dict.fromkeys(profile.entry_points))
        return profile


class _Adder:
    def __init__(self, profile: ArchitectureProfile, bucket: str) -> None:
        self.items: list[str] = getattr(profile, bucket)
        self.evidence: list[str] = profile.evidence
        self.profile = profile

    def add(self, tech: str, evidence: str) -> None:
        if tech not in self.items:
            self.items.append(tech)
            if evidence and evidence not in self.evidence:
                self.evidence.append(evidence)

    def __contains__(self, tech: str) -> bool:
        return tech in self.items


def _bucket_for(tech: str, backend: _Adder, frontend: _Adder, databases: _Adder, infra: _Adder, testing: _Adder) -> None:
    if tech in {"Django", "Django REST Framework", "FastAPI", "Flask", "SQLAlchemy", "Pydantic", "httpx"}:
        backend.add(tech, "")
    elif tech in {"PostgreSQL", "MySQL", "SQLite", "MongoDB"}:
        databases.add(tech, "")
    elif tech == "pytest":
        testing.add(tech, "")
    elif tech == "Playwright":
        testing.add(tech, "")
    else:
        infra.add(tech, "")


def _js_package(pkg: str, profile: ArchitectureProfile, backend: _Adder, frontend: _Adder, databases: _Adder, testing: _Adder) -> None:
    mapping = {
        "react": ("frontend", "React"),
        "next": ("frontend", "Next.js"),
        "vue": ("frontend", "Vue"),
        "nuxt": ("frontend", "Nuxt"),
        "svelte": ("frontend", "Svelte"),
        "astro": ("frontend", "Astro"),
        "tailwindcss": ("frontend", "Tailwind CSS"),
        "vite": ("frontend", "Vite"),
        "typescript": ("frontend", "TypeScript"),
        "express": ("backend", "Express"),
        "fastify": ("backend", "Fastify"),
        "@nestjs/core": ("backend", "NestJS"),
        "mongoose": ("databases", "MongoDB"),
        "pg": ("databases", "PostgreSQL"),
        "mysql2": ("databases", "MySQL"),
        "better-sqlite3": ("databases", "SQLite"),
        "prisma": ("databases", "Prisma"),
        "@prisma/client": ("databases", "Prisma"),
        "jest": ("testing", "Jest"),
        "vitest": ("testing", "Vitest"),
        "playwright": ("testing", "Playwright"),
        "cypress": ("testing", "Cypress"),
    }
    entry = mapping.get(pkg)
    if not entry:
        return
    bucket_name, tech = entry
    bucket = {"frontend": frontend, "backend": backend, "databases": databases, "testing": testing}[bucket_name]
    bucket.add(tech, "")
