"""JavaScript/TypeScript/TSX analyzer backed by Tree-sitter ASTs.

Extracts imports/re-exports, symbols (components, classes, methods, interfaces,
types, enums, tests), Express/NestJS/Next.js routes and frontend API calls.
Falls back to the previous regex analyzer only when Tree-sitter wheels are absent.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Any

from .base import ApiCallInfo, FileAnalysis, ImportRef, RouteInfo, SymbolInfo
from .js_ts_regex import RegexJsTsAnalyzer
from .treesitter_common import TREE_SITTER_AVAILABLE, iter_nodes, line_of, node_text, parse, string_value

_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
_EXPRESS_METHODS = {"get", "post", "put", "patch", "delete", "all"}
_TEST_FUNCTIONS = {"test", "it", "test.only", "it.only", "test.skip", "it.skip", "test.concurrent", "it.concurrent"}
_CLIENT_OBJECTS = {"axios", "http", "https", "ky", "api", "apiclient", "httpclient", "$http", "request", "fetcher", "client", "superagent"}
_STATIC_EXT = re.compile(r"\.(?:js|mjs|cjs|css|scss|less|png|jpe?g|gif|svg|webp|ico|woff2?|ttf|map|json|html?)(?:$|\?)", re.IGNORECASE)


def _quote_strip(text: str) -> str:
    value = text.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"', "`"}:
        return value[1:-1]
    return value


def _callee_text(node: Any, source: bytes) -> str:
    function = node.child_by_field_name("function")
    if function is None:
        named = [child for child in node.children if child.is_named]
        function = named[0] if named else None
    return node_text(function, source).strip() if function is not None else ""


def _argument_nodes(node: Any) -> list[Any]:
    args = node.child_by_field_name("arguments")
    if args is None:
        args = next((child for child in node.children if child.type == "arguments"), None)
    if args is None:
        return []
    return [child for child in args.children if child.is_named]


def _string_arg(args: list[Any], source: bytes, index: int = 0) -> str | None:
    if index >= len(args):
        return None
    value = string_value(args[index], source)
    if value is not None:
        return value
    raw = node_text(args[index], source).strip()
    if raw[:1] in {"'", '"', "`"}:
        return _quote_strip(raw)
    return None


def normalize_api_path(raw: str) -> str | None:
    value = _quote_strip(raw).strip()
    if not value or value.startswith(("#", "mailto:", "tel:", "data:", "javascript:")):
        return None
    if value.startswith(("http://", "https://")):
        value = urllib.parse.urlsplit(value).path or "/"
    if value.startswith(("${", "<%")):
        return None
    if not value.startswith("/"):
        value = "/" + value.lstrip("./")
    value = value.split("?", 1)[0].split("#", 1)[0]
    value = re.sub(r"\$\{[^}]*\}", ":param", value)
    if len(value) > 1:
        value = value.rstrip("/")
    if _STATIC_EXT.search(value):
        return None
    return value


def _handler_name(arg: Any, source: bytes) -> str:
    if arg is None:
        return "anonymous"
    if arg.type == "identifier":
        return node_text(arg, source).strip()
    if arg.type == "function_expression":
        name = arg.child_by_field_name("name")
        return node_text(name, source).strip() if name is not None else "anonymous"
    return "anonymous"


def _clean_next_route(inner: str) -> str:
    cleaned = re.sub(r"(?:^|/)(index|page|route)$", "", inner)
    cleaned = re.sub(r"\([^)]+\)/?", "", cleaned).strip("/")
    return "/" + re.sub(r"\[([^\]]+)\]", r":\1", cleaned) if cleaned else "/"


def _nextjs_routes(path: str) -> list[RouteInfo]:
    normalized = path.replace("\\", "/")
    match = re.search(r"(?:^|/)(?:src/)?(pages|app)/(.+?)\.(?:jsx?|tsx?)$", normalized)
    if not match:
        return []
    root, inner = match.group(1), match.group(2)
    if any(segment.startswith("_") for segment in inner.split("/")) or inner.endswith((".test", ".spec")):
        return []
    handler = path.rsplit("/", 1)[-1]
    if root == "pages":
        method = "*" if inner.startswith("api/") else "GET"
        return [RouteInfo(method=method, path=_clean_next_route(inner), handler=handler, framework="nextjs", line=1)]
    # App Router: only page.* and route.* files are routes; other files are components/layouts.
    if inner == "page" or inner.endswith("/page"):
        return [RouteInfo(method="GET", path=_clean_next_route(inner), handler=handler, framework="nextjs", line=1)]
    if inner == "route" or inner.endswith("/route"):
        return [RouteInfo(method="*", path=_clean_next_route(inner), handler=handler, framework="nextjs", line=1)]
    return []


def _nestjs_routes(text: str) -> list[RouteInfo]:
    prefix_match = re.search(r"@Controller\(\s*(?:['\"`]([^'\"`]*)['\"`])?", text)
    prefix = (prefix_match.group(1) if prefix_match and prefix_match.group(1) else "").strip("/")
    routes: list[RouteInfo] = []
    pattern = re.compile(
        r"@(Get|Post|Put|Patch|Delete|All)\(\s*(?:['\"`]([^'\"`]*)['\"`])?[^)]*\)\s*"
        r"(?:@[\w]+\([^)]*\)\s*)*(?:public\s+|private\s+|protected\s+|static\s+|async\s+)*(\w+)\s*\(",
    )
    for match in pattern.finditer(text):
        sub = (match.group(2) or "").strip("/")
        full = "/" + "/".join(part for part in (prefix, sub) if part)
        method = "*" if match.group(1) == "All" else match.group(1).upper()
        routes.append(RouteInfo(method=method, path=full, handler=match.group(3), framework="nestjs", line=text.count("\n", 0, match.start()) + 1))
    return routes


class JsTsAnalyzer:
    engine = "tree-sitter" if TREE_SITTER_AVAILABLE else "regex"

    def _fallback(self, text: str, path: str) -> FileAnalysis:
        analysis = RegexJsTsAnalyzer().analyze(text, path)
        analysis.analyzer = "regex"
        return analysis

    def analyze(self, text: str, path: str) -> FileAnalysis:
        language = "typescript" if path.endswith((".ts", ".tsx", ".mts", ".cts")) else "javascript"
        if not TREE_SITTER_AVAILABLE:
            return self._fallback(text, path)
        grammar = "tsx" if path.endswith(".tsx") else ("typescript" if language == "typescript" else "javascript")
        try:
            tree, source = parse(grammar, text)
        except Exception:
            return self._fallback(text, path)

        analysis = FileAnalysis(path=path, language=language, size=len(text.encode("utf-8")), analyzer="tree-sitter")
        root = tree.root_node
        if root.has_error:
            analysis.parse_error = "Tree-sitter reported syntax errors; extraction is partial"
        symbols: list[SymbolInfo] = []
        defined: set[tuple[str, int]] = set()
        exports: set[str] = set()
        seen_imports: set[tuple[str, int, str]] = set()
        routes: list[RouteInfo] = []

        def add_symbol(name: str, kind: str, line: int, **data: Any) -> None:
            name = name.strip()
            if not name or (name, line) in defined:
                return
            defined.add((name, line))
            symbols.append(SymbolInfo(name=name, kind=kind, line=line, **data))

        def add_import(raw: str, names: list[str], line: int, kind: str) -> None:
            key = (raw, line, kind)
            if raw and key not in seen_imports:
                seen_imports.add(key)
                analysis.imports.append(ImportRef(raw=raw, names=names, line=line, kind=kind))

        def add_api_call(method: str, raw_path: str | None, line: int, client: str) -> None:
            if raw_path is None:
                return
            normalized = normalize_api_path(raw_path)
            if normalized:
                analysis.api_calls.append(ApiCallInfo(method=(method or "GET").upper(), path=normalized, line=line, client=client))

        nodes = iter_nodes(root)

        for node in nodes:
            kind = node.type

            if kind == "import_statement":
                source_node = node.child_by_field_name("source")
                if source_node is None:
                    source_node = next((child for child in node.children if child.type == "string"), None)
                raw = string_value(source_node, source) if source_node is not None else None
                if raw is None:
                    continue
                names: list[str] = []
                for part in iter_nodes(node):
                    if part.type == "import_specifier":
                        raw_part = node_text(part, source).strip()
                        pieces = [piece.strip() for piece in raw_part.split(" as ") if piece.strip()]
                        if pieces:
                            names.append(pieces[-1])
                    elif part.type == "namespace_import":
                        pieces = [piece.strip() for piece in node_text(part, source).split(" as ") if piece.strip()]
                        if len(pieces) > 1:
                            names.append(pieces[1].split()[0])
                    elif part.type == "identifier" and part.parent is not None and part.parent.type == "import_clause":
                        names.append(node_text(part, source).strip())
                add_import(raw, names, line_of(node), "import")

            elif kind == "export_statement":
                source_node = node.child_by_field_name("source")
                if source_node is None:
                    source_node = next((child for child in node.children if child.type == "string"), None)
                if source_node is not None:
                    raw = string_value(source_node, source)
                    if raw:
                        add_import(raw, [], line_of(node), "reexport")
                for descendant in iter_nodes(node):
                    if descendant.type == "export_specifier":
                        pieces = [piece.strip() for piece in node_text(descendant, source).split(" as ") if piece.strip()]
                        if pieces:
                            exports.add(pieces[-1])
                    elif descendant.type == "namespace_export":
                        raw_ns = node_text(descendant, source)
                        pieces = [piece.strip() for piece in raw_ns.split(" as ") if piece.strip()]
                        if len(pieces) > 1:
                            exports.add(pieces[-1])
                # Exported declarations: names are collected below when declarations are visited,
                # and linked here so `export function helper(){}` registers `helper`.
                for child in node.children:
                    if child.type == "export_clause":
                        continue
                    if child.type in {
                        "function_declaration", "generator_function_declaration", "class_declaration", "abstract_class_declaration",
                        "interface_declaration", "type_alias_declaration", "enum_declaration", "lexical_declaration", "variable_declaration",
                    }:
                        for sub in iter_nodes(child):
                            if sub.type in {"function_declaration", "generator_function_declaration", "class_declaration", "abstract_class_declaration", "interface_declaration", "type_alias_declaration", "enum_declaration"}:
                                name_node = sub.child_by_field_name("name") or next((c for c in sub.children if c.type in {"identifier", "type_identifier"}), None)
                                if name_node is not None:
                                    exports.add(node_text(name_node, source).strip())
                                    break
                            elif sub.type == "variable_declarator":
                                name_node = sub.child_by_field_name("name")
                                if name_node is not None and name_node.type == "identifier":
                                    exports.add(node_text(name_node, source).strip())
                    elif child.type == "identifier":
                        exports.add(node_text(child, source).strip())

            elif kind == "call_expression":
                callee = _callee_text(node, source)
                args = _argument_nodes(node)
                line = line_of(node)
                if callee in {"require", "import"} and args:
                    raw = _string_arg(args, source, 0)
                    if raw:
                        add_import(raw, [], line, "require" if callee == "require" else "dynamic")
                    continue
                if callee in _TEST_FUNCTIONS and args:
                    title = _string_arg(args, source, 0)
                    if title is not None:
                        add_symbol(f"test: {title[:80]}", "test", line)
                    continue

                function_node = node.child_by_field_name("function")
                if function_node is not None and function_node.type == "member_expression":
                    prop_node = function_node.child_by_field_name("property")
                    obj_node = function_node.child_by_field_name("object")
                    prop = node_text(prop_node, source).strip() if prop_node is not None else ""
                    obj = node_text(obj_node, source).strip() if obj_node is not None else ""
                    first_path = _string_arg(args, source, 0)

                    # Express-style route registration (handler argument required; API clients may use the same object name)
                    is_route_registration = (
                        obj in {"app", "router", "server", "api"}
                        and prop in _EXPRESS_METHODS
                        and bool(first_path)
                        and len(args) >= 2
                        and args[1].type in {"identifier", "function_expression", "arrow_function", "member_expression", "call_expression"}
                    )
                    if is_route_registration:
                        handler = "anonymous"
                        second = args[1]
                        if second.type == "identifier":
                            handler = node_text(second, source).strip()
                        elif second.type == "function_expression":
                            name_node = second.child_by_field_name("name")
                            handler = node_text(name_node, source).strip() if name_node is not None else "anonymous"
                        routes.append(RouteInfo(method="*" if prop == "all" else prop.upper(), path=_quote_strip(first_path), handler=handler, framework="express", line=line))
                        continue

                    # NestJS occasionally uses app.get too; otherwise detect frontend API clients
                    obj_last = obj.rsplit(".", 1)[-1].lower()
                    is_client = obj_last in _CLIENT_OBJECTS or any(token in obj_last for token in ("axios", "http", "api", "fetch", "client"))
                    if prop in _HTTP_METHODS and is_client:
                        add_api_call(prop.upper(), first_path, line, obj)
                    elif prop == "request" and is_client and args and args[0].type == "object":
                        raw_args = node_text(args[0], source)
                        url_match = re.search(r"url\s*:\s*(['\"`])(.+?)\1", raw_args)
                        method_match = re.search(r"method\s*:\s*['\"`]([A-Za-z]+)['\"`]", raw_args)
                        if url_match:
                            add_api_call(method_match.group(1) if method_match else "GET", url_match.group(2), line, obj)
                        elif len(args) >= 2:
                            add_api_call(method_match.group(1) if method_match else "GET", _string_arg(args, source, 0), line, obj)

                elif function_node is not None and function_node.type == "identifier":
                    name = node_text(function_node, source).strip()
                    if name in {"fetch", "$fetch", "request"} and args:
                        raw_args = node_text(args[1], source) if len(args) >= 2 else ""
                        method_match = re.search(r"method\s*:\s*['\"`]([A-Za-z]+)['\"`]", raw_args)
                        add_api_call(method_match.group(1) if method_match else "GET", _string_arg(args, source, 0), line, name)
                    elif name in {"axios", "ky"} and args:
                        if args[0].type == "object":
                            raw_args = node_text(args[0], source)
                            url_match = re.search(r"url\s*:\s*(['\"`])(.+?)\1", raw_args)
                            method_match = re.search(r"method\s*:\s*['\"`]([A-Za-z]+)['\"`]", raw_args)
                            if url_match:
                                add_api_call(method_match.group(1) if method_match else "GET", url_match.group(2), line, name)
                        else:
                            add_api_call("GET", _string_arg(args, source, 0), line, name)

            elif kind in {"function_declaration", "generator_function_declaration"}:
                name_node = node.child_by_field_name("name") or next((c for c in node.children if c.type == "identifier"), None)
                if name_node is not None:
                    name = node_text(name_node, source).strip()
                    upper = name[:1].isupper()
                    params = node.child_by_field_name("parameters")
                    add_symbol(name, "component" if upper else "function", line_of(node), signature=node_text(params, source)[:160] if params is not None else "")

            elif kind in {"class_declaration", "abstract_class_declaration"}:
                name_node = node.child_by_field_name("name") or next((c for c in node.children if c.type in {"identifier", "type_identifier"}), None)
                if name_node is None:
                    continue
                name = node_text(name_node, source).strip()
                heritage = next((c for c in node.children if c.type == "class_heritage"), None)
                bases: list[str] = []
                if heritage is not None:
                    heritage_text = node_text(heritage, source)
                    base_match = re.search(r"extends\s+([\w$.]+)", heritage_text)
                    if base_match:
                        bases.append(base_match.group(1))
                add_symbol(name, "class", line_of(node), bases=bases)
                body = next((c for c in node.children if c.type == "class_body"), None)
                if body is not None:
                    for member in body.children:
                        if member.type == "method_definition":
                            mname = member.child_by_field_name("name")
                            if mname is not None:
                                mtext = node_text(mname, source).strip()
                                if mtext and not mtext.startswith("#"):
                                    add_symbol(mtext, "method", line_of(member), data={"owner": name})
                        elif member.type in {"public_field_definition", "field_definition"}:
                            fname = member.child_by_field_name("name")
                            if fname is not None and fname.type in {"property_identifier", "identifier"}:
                                add_symbol(node_text(fname, source).strip(), "field", line_of(member), data={"owner": name})

            elif kind == "variable_declarator":
                name_node = node.child_by_field_name("name")
                if name_node is None or name_node.type != "identifier":
                    continue
                name = node_text(name_node, source).strip()
                value = node.child_by_field_name("value")
                if value is not None and value.type in {"arrow_function", "function_expression", "function", "generator_function"}:
                    upper = name[:1].isupper()
                    params = value.child_by_field_name("parameters")
                    add_symbol(name, "component" if upper else "function", line_of(node), signature=node_text(params, source)[:160] if params is not None else "")
                else:
                    add_symbol(name, "constant", line_of(node))

            elif kind == "interface_declaration":
                name_node = node.child_by_field_name("name") or next((c for c in node.children if c.type == "type_identifier"), None)
                if name_node is not None:
                    body = next((c for c in node.children if c.type in {"interface_body", "object_type"}), None)
                    fields: list[str] = []
                    if body is not None:
                        for member in iter_nodes(body):
                            if member.type in {"property_signature", "method_signature"}:
                                pname = member.child_by_field_name("name") or next((c for c in member.children if c.type in {"property_identifier", "identifier"}), None)
                                if pname is not None:
                                    fields.append(node_text(pname, source).strip())
                    add_symbol(node_text(name_node, source).strip(), "interface", line_of(node), data={"fields": fields})

            elif kind == "type_alias_declaration":
                name_node = node.child_by_field_name("name") or next((c for c in node.children if c.type == "type_identifier"), None)
                if name_node is not None:
                    add_symbol(node_text(name_node, source).strip(), "type", line_of(node))

            elif kind == "enum_declaration":
                name_node = node.child_by_field_name("name") or next((c for c in node.children if c.type == "identifier"), None)
                if name_node is not None:
                    add_symbol(node_text(name_node, source).strip(), "enum", line_of(node))

        # module.exports / exports.foo (CommonJS)
        for match in re.finditer(r"module\.exports\s*=\s*\{([^}]+)\}", text):
            for part in match.group(1).split(","):
                name = part.strip().split(":")[0].strip()
                if re.match(r"^[A-Za-z_$][\w$]*$", name):
                    exports.add(name)
        for match in re.finditer(r"(?m)^\s*exports\.([A-Za-z_$][\w$]*)\s*=", text):
            exports.add(match.group(1))

        # Next.js file-based routes + NestJS decorators
        routes.extend(_nextjs_routes(path))
        lowered = path.replace("\\", "/").lower()
        if lowered.endswith((".controller.ts", ".controller.js", ".controller.mts", ".controller.cts")):
            routes.extend(_nestjs_routes(text))

        analysis.symbols = symbols
        analysis.exports = sorted(exports)
        analysis.routes = routes
        analysis.analyzer = "tree-sitter"
        return analysis


__all__ = ["JsTsAnalyzer", "normalize_api_path"]
