"""Shared analyzer data structures and the analyzer protocol."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Protocol


@dataclass
class SymbolInfo:
    name: str
    kind: str
    line: int = 0
    signature: str = ""
    bases: list[str] = field(default_factory=list)
    decorators: list[str] = field(default_factory=list)
    doc: str = ""
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ImportRef:
    raw: str
    names: list[str] = field(default_factory=list)
    line: int = 0
    kind: str = "import"
    is_external: bool = True
    resolved: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RouteInfo:
    method: str
    path: str
    handler: str
    framework: str
    line: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ModelInfo:
    name: str
    fields: dict[str, str] = field(default_factory=dict)
    bases: list[str] = field(default_factory=list)
    line: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ApiCallInfo:
    method: str
    path: str
    line: int = 0
    client: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FileAnalysis:
    path: str
    language: str
    size: int = 0
    sha256: str = ""
    imports: list[ImportRef] = field(default_factory=list)
    symbols: list[SymbolInfo] = field(default_factory=list)
    routes: list[RouteInfo] = field(default_factory=list)
    models: list[ModelInfo] = field(default_factory=list)
    exports: list[str] = field(default_factory=list)
    doc: str = ""
    parse_error: str | None = None
    api_calls: list[ApiCallInfo] = field(default_factory=list)
    analyzer: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_db_dict(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "size": self.size,
            "sha256": self.sha256,
            "doc": self.doc,
            "parse_error": self.parse_error,
            "imports": [i.to_dict() for i in self.imports],
            "symbols": [s.to_dict() for s in self.symbols],
            "routes": [r.to_dict() for r in self.routes],
            "models": [m.to_dict() for m in self.models],
            "exports": self.exports,
            "api_calls": [c.to_dict() for c in self.api_calls],
            "analyzer": self.analyzer,
        }

    @classmethod
    def from_db_dict(cls, path: str, data: dict[str, Any]) -> FileAnalysis:
        return cls(
            path=path,
            language=data.get("language", "unknown"),
            size=data.get("size", 0),
            sha256=data.get("sha256", ""),
            imports=[ImportRef(**i) for i in data.get("imports", [])],
            symbols=[SymbolInfo(**s) for s in data.get("symbols", [])],
            routes=[RouteInfo(**r) for r in data.get("routes", [])],
            models=[ModelInfo(**m) for m in data.get("models", [])],
            exports=data.get("exports", []),
            doc=data.get("doc", ""),
            parse_error=data.get("parse_error"),
            api_calls=[ApiCallInfo(**c) for c in data.get("api_calls", [])],
            analyzer=data.get("analyzer", ""),
        )


class Analyzer(Protocol):
    language: str

    def analyze(self, text: str, path: str) -> FileAnalysis: ...
