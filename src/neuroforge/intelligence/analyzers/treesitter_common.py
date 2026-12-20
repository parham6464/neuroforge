"""Tree-sitter loading and small AST helpers. Optional: callers fall back to regex when unavailable."""

from __future__ import annotations

import re
from typing import Any

try:  # optional dependency group: pip install -e ".[treesitter]"
    import tree_sitter_dart as _dart
    import tree_sitter_javascript as _javascript
    import tree_sitter_typescript as _typescript
    from tree_sitter import Language, Parser

    TREE_SITTER_AVAILABLE = True
except Exception:  # pragma: no cover - exercised only where optional wheels are absent
    Language = Parser = None  # type: ignore[assignment,misc]
    _dart = _javascript = _typescript = None
    TREE_SITTER_AVAILABLE = False

_PARSERS: dict[str, Any] = {}
_LANGUAGES: dict[str, str] = {
    "javascript": "javascript",
    "typescript": "typescript",
    "tsx": "tsx",
    "dart": "dart",
}


def _load_language(name: str) -> Any:
    if not TREE_SITTER_AVAILABLE:
        raise RuntimeError("tree-sitter is not installed")
    if name == "javascript":
        return Language(_javascript.language())
    if name == "typescript":
        return Language(_typescript.language_typescript())
    if name == "tsx":
        return Language(_typescript.language_tsx())
    if name == "dart":
        return Language(_dart.language())
    raise KeyError(f"unknown Tree-sitter grammar: {name}")


def get_parser(grammar: str) -> Any:
    if grammar not in _PARSERS:
        if not TREE_SITTER_AVAILABLE:
            raise RuntimeError("tree-sitter is not installed")
        _PARSERS[grammar] = Parser(_load_language(grammar))
    return _PARSERS[grammar]


def parse(grammar: str, text: str) -> tuple[Any, bytes]:
    source = text.encode("utf-8")
    tree = get_parser(grammar).parse(source)
    return tree, source


def node_text(node: Any, source: bytes) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def line_of(node: Any) -> int:
    return int(node.start_point[0]) + 1


def strip_quotes(text: str) -> str:
    value = text.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"', "`"}:
        return value[1:-1]
    return value


def string_value(node: Any, source: bytes) -> str | None:
    """Return the text of a string-ish AST node, handling template literals."""
    if node is None:
        return None
    kind = node.type
    if kind in {"string", "string_literal", "template_string"}:
        raw = node_text(node, source)
        if raw.startswith("`"):
            inner = raw[1:-1]
            return re.sub(r"\$\{[^}]*\}", ":param", inner)
        return strip_quotes(raw)
    return None


def first_named_children(node: Any) -> list[Any]:
    return [child for child in node.children if child.is_named]


def iter_nodes(root: Any) -> list[Any]:
    """Pre-order traversal without recursion (safe for deeply nested files)."""
    result: list[Any] = []
    stack = [root]
    while stack:
        node = stack.pop()
        result.append(node)
        children = [child for child in node.children if child.is_named]
        stack.extend(reversed(children))
    return result
