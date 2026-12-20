"""Fallback regex JavaScript/TypeScript analyzer used only when Tree-sitter is unavailable."""

from __future__ import annotations

import re

from .base import FileAnalysis, ImportRef, RouteInfo, SymbolInfo

_IDENT = r"[A-Za-z_$][\w$]*"


def _line(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _strip_comments(text: str) -> str:
    """Remove // and /* */ comments while preserving newlines."""
    def repl(match: re.Match[str]) -> str:
        return "\n" * match.group(0).count("\n")

    text = re.sub(r"/\*.*?\*/", repl, text, flags=re.DOTALL)
    return re.sub(r"(?m)(^|[^:])//[^\n]*", r"\1", text)


class RegexJsTsAnalyzer:
    def analyze(self, text: str, path: str) -> FileAnalysis:
        language = "typescript" if path.endswith((".ts", ".tsx")) and not path.endswith(".d.ts") else "javascript"
        analysis = FileAnalysis(path=path, language=language, size=len(text.encode("utf-8")))
        clean = _strip_comments(text)
        seen_imports: set[tuple[str, int, str]] = set()

        def add_import(raw: str, names: list[str], line: int, kind: str) -> None:
            key = (raw, line, kind)
            if key not in seen_imports:
                seen_imports.add(key)
                analysis.imports.append(ImportRef(raw=raw, names=names, line=line, kind=kind))

        for m in re.finditer(r"import\s+(?:type\s+)?([^;'\"`]+?)\s+from\s+['\"]([^'\"]+)['\"]", clean):
            clause, raw = m.group(1), m.group(2)
            names: list[str] = []
            brace = re.search(r"\{([^}]*)\}", clause)
            if brace:
                names += [part.strip().split(" as ")[-1].strip() for part in brace.group(1).split(",") if part.strip()]
            default = clause.split("{")[0].replace(",", " ").strip()
            if default and not default.startswith("*"):
                names.append(default.split()[0])
            add_import(raw, names, _line(clean, m.start()), "from")
        for m in re.finditer(r"(?:export|import)\s+(?:\*|\{[^}]*\})\s+from\s+['\"]([^'\"]+)['\"]", clean):
            add_import(m.group(1), [], _line(clean, m.start()), "reexport")
        for m in re.finditer(r"import\s+['\"]([^'\"]+)['\"]", clean):
            add_import(m.group(1), [], _line(clean, m.start()), "side_effect")
        for m in re.finditer(r"require\(\s*['\"]([^'\"]+)['\"]\s*\)", clean):
            add_import(m.group(1), [], _line(clean, m.start()), "require")
        for m in re.finditer(r"import\(\s*['\"]([^'\"]+)['\"]\s*\)", clean):
            add_import(m.group(1), [], _line(clean, m.start()), "dynamic")

        symbols: list[SymbolInfo] = []
        defined: set[tuple[str, int]] = set()

        def add_symbol(name: str, kind: str, line: int, **data) -> None:
            name = name.strip()
            if not name or (name, line) in defined:
                return
            defined.add((name, line))
            symbols.append(SymbolInfo(name=name, kind=kind, line=line, **data))

        for m in re.finditer(rf"(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+({_IDENT})(?:\s+extends\s+([\w$.<>]+))?", clean):
            add_symbol(m.group(1), "class", _line(clean, m.start()), bases=[m.group(2)] if m.group(2) else [])
        for m in re.finditer(rf"(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*({_IDENT})\s*\(([^)]*)\)", clean):
            name = m.group(1)
            uppercase = name[:1].isupper()
            add_symbol(name, "component" if uppercase else "function", _line(clean, m.start()), signature=f"({m.group(2)[:160]})")
        for m in re.finditer(rf"(?:export\s+)?(?:const|let|var)\s+({_IDENT})\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|{_IDENT})\s*=>", clean):
            name = m.group(1)
            add_symbol(name, "component" if name[:1].isupper() else "function", _line(clean, m.start()))
        for m in re.finditer(rf"(?:export\s+)?(?:const|let|var)\s+({_IDENT})\s*=\s*(?:async\s+)?function\b", clean):
            name = m.group(1)
            add_symbol(name, "component" if name[:1].isupper() else "function", _line(clean, m.start()))
        for m in re.finditer(rf"(?:export\s+)?(?:const|let|var)\s+({_IDENT})\s*(?::[^=]+)?=", clean):
            add_symbol(m.group(1), "constant", _line(clean, m.start()))
        for m in re.finditer(rf"(?:export\s+)?(interface|type|enum)\s+({_IDENT})", clean):
            add_symbol(m.group(2), m.group(1), _line(clean, m.start()))
        for m in re.finditer(r"\b(?:test|it)\(\s*['\"`]([^'\"`]+)['\"`]", clean):
            add_symbol(f"test: {m.group(1)[:80]}", "test", _line(clean, m.start()))
        analysis.symbols = symbols

        exports: set[str] = set()
        for m in re.finditer(rf"export\s+(?:default\s+)?(?:async\s+)?(?:class|function|const|let|var|interface|type|enum)\s+({_IDENT})", clean):
            exports.add(m.group(1))
        for m in re.finditer(r"export\s*\{([^}]+)\}", clean):
            for part in m.group(1).split(","):
                name = part.strip().split(" as ")[-1].strip()
                if name:
                    exports.add(name)
        for m in re.finditer(rf"export\s+default\s+({_IDENT})\s*;", clean):
            exports.add(m.group(1))
        for m in re.finditer(r"module\.exports\s*=\s*\{([^}]+)\}", clean):
            exports.update(part.strip().split(":")[0].strip() for part in m.group(1).split(",") if part.strip())
        analysis.exports = sorted(exports)

        routes: list[RouteInfo] = []
        for m in re.finditer(
            rf"\b(?:app|router|server|api)\.(get|post|put|patch|delete|all)\(\s*['\"`]([^'\"`]+)['\"`]\s*(?:,\s*(?:async\s*)?(?:function\s*)?({_IDENT})?)?",
            clean,
        ):
            method = "*" if m.group(1) == "all" else m.group(1).upper()
            routes.append(RouteInfo(method=method, path=m.group(2), handler=m.group(3) or "anonymous", framework="express", line=_line(clean, m.start())))

        # File-based Next.js routes
        normalized = path.replace("\\", "/")
        next_match = re.search(r"(?:^|/)(?:src/)?(?:pages|app)/(.+?)\.(?:jsx?|tsx?)$", normalized)
        if next_match and "/api/" in f"/{next_match.group(1)}" or (next_match and re.search(r"(?:^|/)app/.+/(page|route)\.(?:jsx?|tsx?)$", normalized)):
            inner = next_match.group(1)
            is_api = inner.startswith("api/")
            inner = re.sub(r"(?:^|/)(index|page|route)$", "", inner)
            route_path = "/" + re.sub(r"\[([^\]]+)\]", r":\1", inner) if inner else "/"
            routes.append(RouteInfo(method="*" if is_api else "GET", path=route_path, handler=path.rsplit("/", 1)[-1], framework="nextjs", line=1))
        analysis.routes = routes
        return analysis
