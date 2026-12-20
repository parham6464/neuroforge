"""Fallback regex Dart analyzer used only when Tree-sitter is unavailable."""

from __future__ import annotations

import re

from .base import FileAnalysis, ImportRef, ModelInfo, RouteInfo, SymbolInfo


def _line(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


class RegexDartAnalyzer:
    def analyze(self, text: str, path: str) -> FileAnalysis:
        analysis = FileAnalysis(path=path, language="dart", size=len(text.encode("utf-8")))
        for m in re.finditer(r"^\s*(?:import|export)\s+['\"]([^'\"]+)['\"]", text, flags=re.MULTILINE):
            raw = m.group(1)
            kind = "package" if raw.startswith(("package:", "dart:")) else "import"
            analysis.imports.append(ImportRef(raw=raw, names=[], line=_line(text, m.start()), kind=kind))

        symbols: list[SymbolInfo] = []
        defined: set[tuple[str, int]] = set()

        def add(name: str, kind: str, line: int, **data) -> None:
            if (name, line) in defined:
                return
            defined.add((name, line))
            symbols.append(SymbolInfo(name=name, kind=kind, line=line, **data))

        for m in re.finditer(r"\b(?:abstract\s+)?(?:base\s+)?(?:mixin\s+)?class\s+(\w+)(?:\s+extends\s+([\w<>, ]+?))?(?:\s+with\s+([\w<>, ]+))?\s*(?:\{|extends|$)", text, flags=re.MULTILINE):
            name, base = m.group(1), (m.group(2) or "").strip()
            line = _line(text, m.start())
            body_start = m.end()
            body = text[body_start : body_start + 6000]
            kind = "model" if ("fromJson" in body or "toJson" in body or "fromMap" in body) else "class"
            fields: dict[str, str] = {}
            for fm in re.finditer(r"^\s{2,}(?:final|late\s+final|var|const)\s+([\w<>?,\s]+?)\s+(\w+)\s*(?:=|;)", body, flags=re.MULTILINE):
                ftype = " ".join(fm.group(1).split())
                fname = fm.group(2)
                if ftype not in {"return", "void"} and len(fname) > 1:
                    fields[fname] = ftype
            if kind == "model":
                analysis.models.append(ModelInfo(name=name, fields=fields, bases=[base] if base else [], line=line))
            add(name, kind, line, bases=[base] if base else [], data={"fields": list(fields)} if fields else {})
        for m in re.finditer(r"^(?:Future<[^>\n]+>|void|int|String|bool|double|num|Widget|dynamic|[\w<>, ?]+)\s+(\w+)\s*\(", text, flags=re.MULTILINE):
            name = m.group(1)
            if name not in {"if", "for", "while", "switch", "return", "catch", "build"}:
                kind = "test" if name.startswith("test") else "function"
                add(name, kind, _line(text, m.start()))
        for m in re.finditer(r"\b(?:test|testWidgets)\(\s*['\"]([^'\"]+)['\"]", text):
            add(f"test: {m.group(1)[:80]}", "test", _line(text, m.start()))

        analysis.symbols = symbols
        for m in re.finditer(r"['\"](/[\w\-/:{}<>]*)['\"]\s*:\s*\(", text):
            analysis.routes.append(RouteInfo(method="*", path=m.group(1), handler="builder", framework="flutter", line=_line(text, m.start())))
        return analysis
