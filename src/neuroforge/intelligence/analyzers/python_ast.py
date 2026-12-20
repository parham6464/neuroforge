"""Deep Python analysis using the standard-library AST.

Extracts symbols, imports, Django/FastAPI/Flask routes, Django models and
serializers, and test functions. No project code is imported or executed.
"""

from __future__ import annotations

import ast
from typing import Any

from .base import FileAnalysis, ImportRef, ModelInfo, RouteInfo, SymbolInfo

_PREFIXES = ("django.", "flask.", "fastapi.")


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        left = _dotted(node.value)
        return f"{left}.{node.attr}" if left else node.attr
    if isinstance(node, ast.Call):
        return _dotted(node.func)
    return ""


def _short(name: str) -> str:
    return name.rsplit(".", 1)[-1] if name else ""


def _const_str(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = []
    all_args = list(node.args.posonlyargs) + list(node.args.args)
    defaults = [None] * (len(all_args) - len(node.args.defaults)) + list(node.args.defaults)
    for arg, default in zip(all_args, defaults):
        piece = arg.arg
        if arg.annotation is not None:
            piece += f": {ast.unparse(arg.annotation)}"
        if default is not None:
            piece += f" = {ast.unparse(default)}"
        args.append(piece)
    if node.args.vararg:
        args.append("*" + node.args.vararg.arg)
    for arg, default in zip(node.args.kwonlyargs, node.args.kw_defaults):
        piece = arg.arg
        if default is not None:
            piece += f" = {ast.unparse(default)}"
        args.append(piece)
    if node.args.kwarg:
        args.append("**" + node.args.kwarg.arg)
    returns = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    return f"({', '.join(args)}){returns}"


def _decorators(node: ast.AST) -> list[str]:
    return [ast.unparse(d) for d in getattr(node, "decorator_list", [])]


def _group_routes(room: Any) -> list[RouteInfo]:
    routes: list[RouteInfo] = []
    for fn in [n for n in getattr(room, "body", []) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        for dec in fn.decorator_list:
            if not isinstance(dec, ast.Call):
                continue
            func_name = _dotted(dec.func)
            short = _short(func_name)
            path = _const_str(dec.args[0]) if dec.args else None
            if path is None:
                for kw in dec.keywords:
                    if kw.arg == "rule":
                        path = _const_str(kw.value)
            if path is None:
                continue
            line = getattr(dec, "lineno", fn.lineno)
            if short in {"get", "post", "put", "patch", "delete", "head", "options"} and (
                func_name.startswith(("app.", "router.", "bp.", "blueprint.")) or short == "route"
            ):
                routes.append(RouteInfo(method=short.upper(), path=path, handler=fn.name, framework="fastapi", line=line))
            elif short == "route":
                methods = ["GET"]
                for kw in dec.keywords:
                    if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                        methods = [(_const_str(e) or "GET").upper() for e in kw.value.elts] or ["GET"]
                for method in methods:
                    routes.append(RouteInfo(method=method, path=path, handler=fn.name, framework="flask", line=line))
            elif short == "api_route":
                methods = ["GET"]
                for kw in dec.keywords:
                    if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                        methods = [(_const_str(e) or "GET").upper() for e in kw.value.elts] or ["GET"]
                for method in methods:
                    routes.append(RouteInfo(method=method, path=path, handler=fn.name, framework="fastapi", line=line))
    return routes


def _django_urlpatterns(tree: ast.Module) -> list[RouteInfo]:
    routes: list[RouteInfo] = []
    for node in tree.body:
        targets = []
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            targets = [node.target.id]
        if "urlpatterns" not in targets:
            continue
        value = node.value
        elements = value.elts if isinstance(value, (ast.List, ast.Tuple)) else []
        for el in elements:
            if not isinstance(el, ast.Call):
                continue
            fname = _short(_dotted(el.func))
            if fname not in {"path", "re_path", "url"}:
                continue
            route_path = _const_str(el.args[0]) if el.args else None
            if route_path is None:
                continue
            handler = ""
            if len(el.args) > 1:
                second = el.args[1]
                if isinstance(second, ast.Call) and _short(_dotted(second.func)) == "include":
                    inner = _const_str(second.args[0]) if second.args else None
                    if inner:
                        handler = f"include:{inner}"
                        routes.append(RouteInfo(method="*", path=route_path, handler=handler, framework="django", line=el.lineno))
                        continue
                handler = _dotted(second)
            if handler:
                routes.append(RouteInfo(method="*", path=route_path, handler=handler, framework="django", line=el.lineno))
    return routes


class PythonAnalyzer:
    language = "python"

    def analyze(self, text: str, path: str) -> FileAnalysis:
        analysis = FileAnalysis(path=path, language="python", size=len(text.encode("utf-8")))
        try:
            tree = ast.parse(text, filename=path)
        except (SyntaxError, ValueError) as exc:
            analysis.parse_error = f"{type(exc).__name__}: {exc}"
            return analysis
        analysis.doc = (ast.get_docstring(tree) or "")[:500]
        is_test_file = "/tests/" in f"/{path}" or path.rsplit("/", 1)[-1].startswith("test_") or path.endswith("_test.py")

        # ----- imports
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    analysis.imports.append(ImportRef(raw=alias.name, names=[alias.asname or alias.name.split(".")[0]], line=node.lineno, kind="import"))
            elif isinstance(node, ast.ImportFrom):
                raw = "." * node.level + (node.module or "")
                names = [a.name for a in node.names]
                if not names and node.module:
                    names = [node.module.split(".")[-1]]
                kind = "from"
                analysis.imports.append(ImportRef(raw=raw, names=names, line=node.lineno, kind=kind))

        # ----- classes, models, serializers
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            bases = [_dotted(b) for b in node.bases]
            base_shorts = [_short(b) for b in bases]
            fields: dict[str, str] = {}
            meta_fields: list[str] = []
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    fields[stmt.target.id] = ast.unparse(stmt.annotation)
                elif isinstance(stmt, ast.Assign):
                    for target in stmt.targets:
                        if isinstance(target, ast.Name) and target.id not in {"objects", "Meta", "DoesNotExist", "MultipleObjectsReturned"}:
                            value = stmt.value
                            if isinstance(value, ast.Call):
                                fields[target.id] = _short(_dotted(value.func)) or "Call"
                            elif isinstance(value, (ast.Constant, ast.List, ast.Tuple)):
                                snippet = ast.unparse(value)
                                if target.id == "fields" and isinstance(value, (ast.List, ast.Tuple)):
                                    meta_fields = [_const_str(e) or "" for e in value.elts if _const_str(e)]
                                fields[target.id] = snippet[:80]
                elif isinstance(stmt, ast.ClassDef) and stmt.name == "Meta":
                    for meta_stmt in stmt.body:
                        if isinstance(meta_stmt, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "fields" for t in meta_stmt.targets):
                            if isinstance(meta_stmt.value, (ast.List, ast.Tuple)):
                                meta_fields = [_const_str(e) or "" for e in meta_stmt.value.elts if _const_str(e)]
            is_model = any(b == "Model" or b.endswith("models.Model") or b.endswith(".Model") for b in bases) or "models.Model" in " ".join(bases)
            is_serializer = any("Serializer" in s for s in base_shorts)
            is_view = any(s.endswith(("View", "ViewSet", "APIView")) for s in base_shorts)
            kind = "model" if is_model else "serializer" if is_serializer else "view" if is_view else "class"
            data: dict[str, Any] = {}
            if is_model:
                model_fields = {k: v for k, v in fields.items() if k not in {"__tablename__", "__table_args__"} and not k.startswith("__")}
                analysis.models.append(ModelInfo(name=node.name, fields=model_fields, bases=bases, line=node.lineno))
                data["fields"] = list(model_fields)
            if is_serializer:
                data["fields"] = meta_fields or [k for k in fields if not k.startswith("_")]
            analysis.symbols.append(
                SymbolInfo(
                    name=node.name,
                    kind=kind,
                    line=node.lineno,
                    signature=f"class {node.name}({', '.join(base_shorts)})",
                    bases=bases,
                    decorators=_decorators(node),
                    doc=(ast.get_docstring(node) or "")[:300],
                    data=data,
                )
            )
            for stmt in node.body:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if stmt.name.startswith("__") and stmt.name.endswith("__"):
                        continue
                    analysis.symbols.append(
                        SymbolInfo(
                            name=f"{node.name}.{stmt.name}",
                            kind="test" if is_test_file and stmt.name.startswith("test_") else "method",
                            line=stmt.lineno,
                            signature=_signature(stmt),
                            decorators=_decorators(stmt),
                            doc=(ast.get_docstring(stmt) or "")[:200],
                            data={"owner": node.name},
                        )
                    )

        # ----- top-level functions and constants
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if is_test_file and node.name.startswith("test_"):
                    kind = "test"
                elif any(_short(d) in {"route", "get", "post", "put", "patch", "delete"} for d in _decorators(node)) and any(
                    _dotted(d.func).startswith(("app.", "router.", "bp.")) for d in node.decorator_list if isinstance(d, ast.Call)
                ):
                    kind = "route_handler"
                else:
                    kind = "function"
                analysis.symbols.append(
                    SymbolInfo(
                        name=node.name,
                        kind=kind,
                        line=node.lineno,
                        signature=_signature(node),
                        decorators=_decorators(node),
                        doc=(ast.get_docstring(node) or "")[:300],
                    )
                )
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id.isupper() and len(target.id) > 2:
                        analysis.symbols.append(
                            SymbolInfo(name=target.id, kind="constant", line=node.lineno, signature=ast.unparse(node)[:120])
                        )

        # ----- routes
        analysis.routes.extend(_django_urlpatterns(tree))
        analysis.routes.extend(_group_routes(tree))

        # ----- lightweight role annotations for URL modules
        if path.endswith("urls.py"):
            for sym in analysis.symbols:
                if sym.kind == "function" and not sym.decorators:
                    sym.data["maybe_view"] = True
        return analysis
