"""Project discovery and safe path helpers."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .errors import PathEscapeError

PROJECT_MARKERS = (".neuroforge", ".git", "manage.py", "pyproject.toml", "pubspec.yaml", "package.json")

IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".neuroforge",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "coverage",
    "htmlcov",
    ".dart_tool",
    ".gradle",
    ".idea",
    ".vscode",
    "site-packages",
    "vendor",
}


def find_project_root(start: str | Path | None = None) -> Path:
    """Find the nearest project root, walking up from ``start``."""
    current = Path(start or os.getcwd()).expanduser().resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if any((candidate / marker).exists() for marker in PROJECT_MARKERS):
            return candidate
    return current


def ensure_within(root: Path, target: str | Path) -> Path:
    """Resolve ``target`` and make sure it stays inside ``root``."""
    root_resolved = root.expanduser().resolve()
    candidate = Path(target)
    if not candidate.is_absolute():
        candidate = root_resolved / candidate
    resolved = candidate.expanduser().resolve()
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise PathEscapeError(f"path leaves project root: {target}") from exc
    return resolved


def rel_posix(path: Path, root: Path) -> str:
    """Return a POSIX-style path relative to ``root`` when possible."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def safe_slug(text: str, max_len: int = 60) -> str:
    """Turn arbitrary text into a filesystem-safe slug."""
    slug = re.sub(r"[^a-zA-Z0-9\u0600-\u06FF]+", "-", text.strip().lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return (slug or "item")[:max_len].strip("-") or "item"


def read_text_safe(path: Path, max_bytes: int = 2_000_000) -> str | None:
    """Read UTF-8 text, returning ``None`` for binary or oversized files."""
    try:
        if path.stat().st_size > max_bytes:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:2048]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")
