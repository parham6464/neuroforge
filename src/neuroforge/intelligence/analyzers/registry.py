"""Language detection and analyzer selection."""

from __future__ import annotations

from pathlib import Path

from .base import Analyzer
from .dart import DartAnalyzer
from .generic import GenericAnalyzer
from .js_ts import JsTsAnalyzer
from .python_ast import PythonAnalyzer

_EXTENSIONS: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".dart": "dart",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".swift": "swift",
    ".php": "php",
    ".rb": "ruby",
    ".cs": "csharp",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".hpp": "cpp",
    ".vue": "vue",
    ".svelte": "svelte",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "css",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".md": "markdown",
    ".mdx": "markdown",
    ".txt": "text",
    ".sql": "sql",
    ".plsql": "plsql",
    ".pls": "plsql",
    ".tsql": "tsql",
    ".pgsql": "plpgsql",
    ".sol": "solidity",
    ".vy": "vyper",
    ".move": "move",
    ".cairo": "cairo",
    ".gd": "gdscript",
    ".proto": "protobuf",
    ".thrift": "thrift",
    ".graphql": "graphql",
    ".gql": "graphql",
    ".tf": "terraform",
    ".hcl": "hcl",
    ".nix": "nix",
    ".scala": "scala",
    ".ex": "elixir",
    ".exs": "elixir",
    ".erl": "erlang",
    ".hs": "haskell",
    ".fs": "fsharp",
    ".ml": "ocaml",
    ".clj": "clojure",
    ".cljs": "clojure",
    ".lua": "lua",
    ".pl": "perl",
    ".pm": "perl",
    ".jl": "julia",
    ".r": "r",
    ".zig": "zig",
    ".nim": "nim",
    ".cr": "crystal",
    ".d": "d",
    ".f90": "fortran",
    ".f95": "fortran",
    ".cob": "cobol",
    ".cbl": "cobol",
    ".asm": "assembly",
    ".sh": "shell",
    ".bash": "shell",
    ".ps1": "powershell",
    ".xml": "xml",
    ".ini": "ini",
    ".cfg": "ini",
    ".env": "text",
}

_FILENAMES: dict[str, str] = {
    "dockerfile": "dockerfile",
    "containerfile": "dockerfile",
    "makefile": "make",
    "procfile": "text",
    "gemfile": "ruby",
    "rakefile": "ruby",
    "pubspec.yaml": "yaml",
    "package.json": "json",
}


def detect_language(path: str) -> str:
    name = Path(path).name.lower()
    if name in _FILENAMES:
        return _FILENAMES[name]
    suffix = "".join(Path(name).suffixes[-2:]) if name.endswith(".d.ts") else Path(name).suffix.lower()
    return _EXTENSIONS.get(suffix, "text")


def get_analyzer(language: str) -> Analyzer:
    if language == "python":
        return PythonAnalyzer()
    if language in {"javascript", "typescript"}:
        return JsTsAnalyzer()
    if language == "dart":
        return DartAnalyzer()
    generic = GenericAnalyzer()
    return _GenericAdapter(generic, language)


class _GenericAdapter:
    def __init__(self, generic: GenericAnalyzer, language: str) -> None:
        self.generic = generic
        self.language = language

    def analyze(self, text: str, path: str):
        return self.generic.analyze(text, path, self.language)
