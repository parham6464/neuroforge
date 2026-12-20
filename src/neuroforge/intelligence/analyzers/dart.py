"""Dart/Flutter analyzer backed by a Tree-sitter AST with regex fallback."""

from __future__ import annotations

import re
from typing import Any

from .base import ApiCallInfo, FileAnalysis, ImportRef, ModelInfo, RouteInfo, SymbolInfo
from .dart_regex import RegexDartAnalyzer
from .treesitter_common import TREE_SITTER_AVAILABLE, iter_nodes, line_of, node_text, parse


def _first_identifier(node: Any, source: bytes) -> str:
    for child in node.children:
        if child.type == "identifier":
            return node_text(child, source).strip()
        if child.is_named and child.type not in {"class_body", "enum_body", "extension_body"}:
            found = _first_identifier(child, source)
            if found:
                return found
    return ""


def _field_entries(body: Any, source: bytes) -> dict[str, str]:
    fields: dict[str, str] = {}
    for child in body.children:
        if child.type != "declaration":
            continue
        type_text = ""
        names: list[str] = []
        for part in child.children:
            if part.type in {"type_identifier", "nullable_type", "function_type", "record_type", "void_type"}:
                type_text = node_text(part, source).strip()
            elif part.type == "initialized_identifier_list":
                for item in part.children:
                    if item.type == "initialized_identifier":
                        first = next((c for c in item.children if c.type == "identifier"), None)
                        if first is not None:
                            name = node_text(first, source).strip()
                            if name and name != "this" and len(name) > 1:
                                names.append(name)
            elif part.type == "static_final_declaration_list":
                for item in part.children:
                    if item.type == "static_final_declaration":
                        first = next((c for c in item.children if c.type == "identifier"), None)
                        if first is not None:
                            name = node_text(first, source).strip()
                            if name:
                                names.append(name)
            elif part.type == "identifier" and not type_text:
                type_text = node_text(part, source).strip()
        for name in names:
            fields[name] = type_text or "dynamic"
    return fields


def _signature_name(signature: Any, source: bytes, owner: str = "") -> tuple[str, str]:
    text = node_text(signature, source).strip()
    kind = "method"
    for child in signature.children:
        if child.type == "constructor_signature":
            text = node_text(child, source).strip()
            kind = "constructor"
            match = re.match(r"(?:const\s+)?([A-Za-z_]\w*)(?:\.([A-Za-z_]\w*))?\s*\(", text)
            if match:
                return (f"{match.group(1)}.{match.group(2)}" if match.group(2) else match.group(1), kind)
            break
        if child.type == "function_signature":
            text = node_text(child, source).strip()
            break
    match = re.search(r"(?:^|\s)(?:get|set)\s+([A-Za-z_]\w*)\b", text)
    if match:
        return match.group(1), "getter" if " get " in f" {text} " else "setter"
    match = re.search(r"([A-Za-z_]\w*)\s*(?:<[^()]*>)?\s*\(", text)
    if match:
        name = match.group(1)
        if owner and name == owner and kind == "constructor":
            return name, kind
        return name, kind
    match = re.search(r"([A-Za-z_]\w*)\s*$", text)
    return (match.group(1) if match else "", kind)


class DartAnalyzer:
    engine = "tree-sitter" if TREE_SITTER_AVAILABLE else "regex"

    def _fallback(self, text: str, path: str) -> FileAnalysis:
        analysis = RegexDartAnalyzer().analyze(text, path)
        analysis.analyzer = "regex"
        return analysis

    def analyze(self, text: str, path: str) -> FileAnalysis:
        if not TREE_SITTER_AVAILABLE:
            return self._fallback(text, path)
        try:
            tree, source = parse("dart", text)
        except Exception:
            return self._fallback(text, path)
        root = tree.root_node
        analysis = FileAnalysis(path=path, language="dart", size=len(text.encode("utf-8")), analyzer="tree-sitter")
        if root.has_error:
            analysis.parse_error = "Tree-sitter reported syntax errors; extraction is partial"
        symbols: list[SymbolInfo] = []
        defined: set[tuple[str, int]] = set()

        def add_symbol(name: str, kind: str, line: int, **data: Any) -> None:
            name = name.strip()
            if not name or (name, line) in defined:
                return
            defined.add((name, line))
            symbols.append(SymbolInfo(name=name, kind=kind, line=line, **data))

        for node in iter_nodes(root):
            kind = node.type
            if kind == "library_import":
                match = re.search(r"['\"]([^'\"]+)['\"]", node_text(node, source))
                if match:
                    raw = match.group(1)
                    import_kind = "package" if raw.startswith(("package:", "dart:")) else "import"
                    analysis.imports.append(ImportRef(raw=raw, names=[], line=line_of(node), kind=import_kind))
            elif kind in {"part_directive", "part_of_directive"}:
                match = re.search(r"['\"]([^'\"]+)['\"]", node_text(node, source))
                if match:
                    analysis.imports.append(ImportRef(raw=match.group(1), names=[], line=line_of(node), kind="part"))
            elif kind == "class_definition":
                body = next((c for c in node.children if c.type == "class_body"), None)
                name = ""
                for child in node.children:
                    if child.type == "identifier":
                        name = node_text(child, source).strip()
                        break
                if not name or body is None:
                    continue
                header = node_text(node, source).split("{", 1)[0]
                base_match = re.search(r"extends\s+([A-Za-z_][\w<>, ]*?)(?=\s+(?:with|implements|on)\b|$)", header)
                bases = [base_match.group(1).strip()] if base_match else []
                fields = _field_entries(body, source)
                body_text = node_text(body, source)
                is_model = any(token in body_text for token in ("fromJson", "toJson", "fromMap", "toMap")) or bool(fields and re.search(r"\b(?:final|late\s+final)\b", body_text) and "extends" in header)
                symbol_kind = "model" if is_model else "class"
                line = line_of(node)
                add_symbol(name, symbol_kind, line, bases=bases, data={"fields": list(fields)} if fields else {})
                if is_model:
                    analysis.models.append(ModelInfo(name=name, fields=fields, bases=bases, line=line))
                for member in body.children:
                    if member.type == "method_signature":
                        method_name, method_kind = _signature_name(member, source, owner=name)
                        if method_name:
                            add_symbol(method_name, method_kind, line_of(member), data={"owner": name})
                    elif member.type == "declaration":
                        nested = next((c for c in member.children if c.type in {"function_signature", "constructor_signature"}), None)
                        if nested is not None:
                            method_name, method_kind = _signature_name(nested, source, owner=name)
                            if method_name:
                                add_symbol(method_name, method_kind, line_of(member), data={"owner": name})
            elif kind in {"mixin_declaration", "enum_declaration", "extension_declaration"}:
                name = _first_identifier(node, source)
                if name:
                    label = {"mixin_declaration": "mixin", "enum_declaration": "enum", "extension_declaration": "extension"}[kind]
                    add_symbol(name, label, line_of(node))
            elif kind == "function_signature" and node.parent is not None and node.parent.type == "program":
                name = ""
                for child in node.children:
                    if child.type == "identifier":
                        name = node_text(child, source).strip()
                if not name:
                    continue
                if name in {"test", "testWidgets"}:
                    match = re.search(r"['\"]([^'\"]+)['\"]", node_text(node, source))
                    title = match.group(1) if match else ""
                    if title:
                        add_symbol(f"test: {title[:80]}", "test", line_of(node))
                    continue
                add_symbol(name, "function", line_of(node))

        if not analysis.imports:
            for match in re.finditer(r"(?m)^\s*(?:import|export)\s+['\"]([^'\"]+)['\"]", text):
                raw = match.group(1)
                analysis.imports.append(
                    ImportRef(raw=raw, names=[], line=text.count("\n", 0, match.start()) + 1, kind="package" if raw.startswith(("package:", "dart:")) else "import")
                )
        for test_match in re.finditer(r"\b(?:test|testWidgets|group)\(\s*['\"]([^'\"]+)['\"]", text):
            if not any(s.kind == "test" and s.name == f"test: {test_match.group(1)[:80]}" for s in symbols):
                add_symbol(f"test: {test_match.group(1)[:80]}", "test", text.count("\n", 0, test_match.start()) + 1)

        # Flutter routes from map literals and GoRouter declarations
        for match in re.finditer(r"['\"](/[\w\-/:{}<>]*)['\"]\s*:\s*\(", text):
            analysis.routes.append(RouteInfo(method="*", path=match.group(1), handler="builder", framework="flutter", line=text.count("\n", 0, match.start()) + 1))
        for match in re.finditer(r"GoRoute\([^)]*?path\s*:\s*['\"]([^'\"]+)['\"]", text, flags=re.DOTALL):
            analysis.routes.append(RouteInfo(method="*", path=match.group(1), handler="GoRoute", framework="flutter", line=text.count("\n", 0, match.start()) + 1))

        # API calls: http/dio/client + Uri.parse or plain strings, and fetch
        api_patterns = [
            re.compile(r"\b(http|dio|client|api)\.(get|post|put|patch|delete)\s*\(\s*(?:Uri\.parse\(\s*)?['\"]([^'\"]+)['\"]", re.IGNORECASE),
            re.compile(r"\b(fetch)\s*\(\s*(?:Uri\.parse\(\s*)?['\"]([^'\"]+)['\"]", re.IGNORECASE),
        ]
        for pattern in api_patterns:
            for match in pattern.finditer(text):
                if pattern is api_patterns[1]:
                    client, method, path_raw = match.group(1), "GET", match.group(2)
                else:
                    client, method, path_raw = match.group(1), match.group(2), match.group(3)
                path_value = path_raw.split("?", 1)[0].rstrip("/") or "/"
                analysis.api_calls.append(ApiCallInfo(method=method.upper(), path=path_value, line=text.count("\n", 0, match.start()) + 1, client=client))

        analysis.symbols = symbols
        analysis.analyzer = "tree-sitter"
        return analysis


__all__ = ["DartAnalyzer"]
