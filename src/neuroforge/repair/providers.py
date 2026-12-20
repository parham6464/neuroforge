"""Safe semantic repair providers.

Providers inspect actual source/manifest structure (AST/tokens/parsed formats) and
return explicit file operations. They never run arbitrary commands. Unsupported
categories return no candidate rather than pretending to fix a defect.
"""

from __future__ import annotations

import ast
import io
import json
import re
import tokenize
from pathlib import Path

from ..core.models import RiskLevel
from .models import FileChange, RepairCandidate, RepairContext, RepairRequest


class RepairProvider:
    id: str = "base"
    categories: tuple[str, ...] = ()

    def propose(self, request: RepairRequest, context: RepairContext) -> list[RepairCandidate]:
        return []


def _read_bytes(root: Path, rel: str) -> bytes | None:
    try:
        path = (root / rel).resolve()
        path.relative_to(root)
        return path.read_bytes()
    except (OSError, ValueError):
        return None


class EncodingRepairProvider(RepairProvider):
    id = "encoding.bom"
    categories = ("encoding", "bom", "lint")

    def propose(self, request: RepairRequest, context: RepairContext) -> list[RepairCandidate]:
        candidates: list[RepairCandidate] = []
        root = Path(context.root)
        files = context.target_files or sorted({d.file for d in context.diagnostics if d.file})
        has_encoding_diag = request.category in {"encoding", "bom"} or any("bom" in (d.code + " " + d.message).lower() or "utf-8-sig" in ((d.code + " " + d.message).lower()) for d in context.diagnostics)
        if not files:
            for rel in ("",):
                _ = rel
            # Conservative bounded discovery only when no target was named.
            for path in sorted(root.rglob("*")):
                if len(candidates) >= 5:
                    break
                if not path.is_file() or any(part in {".git", ".neuroforge", "node_modules", ".venv", "venv"} for part in path.parts):
                    continue
                try:
                    if path.stat().st_size > 800_000 or path.suffix.lower() not in {".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".yaml", ".yml", ".md", ".txt", ".html", ".css", ".xml", ".toml", ".ini", ".sql", ".dart"}:
                        continue
                    if path.read_bytes().startswith(b"\xef\xbb\xbf"):
                        files.append(path.relative_to(root).as_posix())
                except OSError:
                    continue
        for rel in files:
            data = _read_bytes(root, rel)
            if not data or not data.startswith(b"\xef\xbb\xbf"):
                if has_encoding_diag and not candidates:
                    continue
                continue
            body = data[3:]
            if b"\x00" in body[:2048]:
                continue
            try:
                body.decode("utf-8")
            except UnicodeDecodeError:
                continue
            candidates.append(
                RepairCandidate(
                    id=f"encoding.bom:{rel}",
                    title=f"Remove UTF-8 BOM from {rel}",
                    category="encoding",
                    root_cause="File starts with a UTF-8 BOM (EF BB BF), which can break tools that expect plain UTF-8.",
                    rationale="Stripping only the three marker bytes preserves all text and line endings while restoring standard UTF-8 parsing.",
                    operations=[FileChange(path=rel, new_content=body.decode("utf-8"), reason="strip redundant UTF-8 BOM")],
                    confidence=0.99,
                    risk=RiskLevel.LOW.value,
                    expected_effect="File decodes as standard UTF-8 and source parsers no longer see U+FEFF.",
                    alternatives=["Configure every tool to tolerate BOM (leaves the defect in place)."],
                    provider=self.id,
                )
            )
        return candidates


def _bound_import_names(tree: ast.Module) -> tuple[dict[str, list[ast.stmt]], set[str], dict[int, list[ast.alias]]]:
    """Return import statements by bound name, all import node line spans, and aliases."""
    by_name: dict[str, list[ast.stmt]] = {}
    alias_map: dict[int, list[ast.alias]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".", 1)[0]
                by_name.setdefault(bound, []).append(node)
            alias_map[id(node)] = list(node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue
            if any(alias.name == "*" for alias in node.names):
                continue
            for alias in node.names:
                bound = alias.asname or alias.name
                by_name.setdefault(bound, []).append(node)
            alias_map[id(node)] = list(node.names)
    return by_name, set(), alias_map


def _used_identifiers(source: str) -> set[str]:
    used: set[str] = set()
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.NAME:
                used.add(token.string)
    except (tokenize.TokenError, IndentationError):
        pass
    # String annotations and __all__ are semantic references too.
    for match in re.finditer(r"__all__\s*=\s*[\[\(]([^\]\)]+)[\]\)]", source, re.DOTALL):
        used.update(re.findall(r"['\"]([^'\"]+)['\"]", match.group(1)))
    return used


def _statement_node_for_line(tree: ast.Module, lineno: int) -> ast.Import | ast.ImportFrom | None:
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)) and node.lineno == lineno:
            return node
    return None


class PythonUnusedImportProvider(RepairProvider):
    id = "python.unused-imports"
    categories = ("lint", "imports", "unused_import", "f401")

    def propose(self, request: RepairRequest, context: RepairContext) -> list[RepairCandidate]:
        root = Path(context.root)
        candidates: list[RepairCandidate] = []
        files = list(dict.fromkeys(context.target_files or [d.file for d in context.diagnostics if d.file]))
        for rel in files:
            if not rel.endswith(".py"):
                continue
            data = _read_bytes(root, rel)
            if data is None:
                continue
            source = data.decode("utf-8-sig", errors="strict")
            try:
                tree = ast.parse(source)
            except SyntaxError:
                continue
            # Token-based references include names inside annotations and strings for __all__;
            # import tokens themselves are excluded by line ranges.
            used = _used_identifiers(source)
            by_name, _, alias_map = _bound_import_names(tree)
            import_lines: set[int] = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    for line_no in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                        import_lines.add(line_no)
            non_import_used = set()
            try:
                for token in tokenize.generate_tokens(io.StringIO(source).readline):
                    if token.type == tokenize.NAME and token.start[0] not in import_lines:
                        non_import_used.add(token.string)
            except (tokenize.TokenError, IndentationError):
                non_import_used = used
            non_import_used |= {name for name in used if name in re.findall(r"['\"]([^'\"]+)['\"]", source)}
            # Diagnostics with explicit F401 lines narrow scope when supplied.
            f401_lines = {d.line for d in context.diagnostics if d.line and ("f401" in d.code.lower() or "unused import" in d.message.lower())}
            source_lines = source.splitlines(keepends=True)
            remove_lines: set[int] = set()
            replacements: dict[int, str] = {}
            for node in tree.body:
                if not isinstance(node, (ast.Import, ast.ImportFrom)):
                    continue
                if isinstance(node, ast.ImportFrom) and (node.module == "__future__" or any(a.name == "*" for a in node.names)):
                    continue
                if f401_lines and node.lineno not in f401_lines:
                    continue
                imported = alias_map.get(id(node), [])
                unused = []
                for alias in imported:
                    bound = alias.asname or (alias.name if isinstance(node, ast.ImportFrom) else alias.name.split(".", 1)[0])
                    if bound not in non_import_used and bound != "__future__":
                        unused.append(alias)
                if not unused:
                    continue
                start, end = node.lineno, node.end_lineno or node.lineno
                if len(unused) == len(imported):
                    remove_lines.update(range(start, end + 1))
                    continue
                # Preserve the used aliases only for single-line imports; multiline edits are declined.
                if start == end and "\\" not in source_lines[start - 1]:
                    kept = [a for a in imported if a not in unused]
                    names = ", ".join((a.name + (" as " + a.asname if a.asname else "")) for a in kept)
                    if isinstance(node, ast.Import):
                        replacements[start] = "import " + names + "\n"
                    else:
                        dots = "." * node.level
                        replacements[start] = f"from {dots}{node.module or ''} import {names}\n"
            if not remove_lines and not replacements:
                continue
            new_lines: list[str] = []
            for lineno, line in enumerate(source_lines, start=1):
                if lineno in remove_lines:
                    continue
                if lineno in replacements:
                    new_lines.append(replacements[lineno])
                else:
                    new_lines.append(line)
            new_source = "".join(new_lines)
            if new_source == source:
                continue
            try:
                ast.parse(new_source)
            except SyntaxError:
                continue
            candidates.append(
                RepairCandidate(
                    id=f"python.unused-imports:{rel}",
                    title=f"Remove unused Python imports in {rel}",
                    category="imports",
                    root_cause="Imported names are never referenced outside their import statements.",
                    rationale="AST binding analysis removes only provably unreferenced names while preserving used imports, comments and line endings.",
                    operations=[FileChange(path=rel, new_content=new_source, reason="remove syntactically unreferenced imports")],
                    confidence=0.94,
                    risk=RiskLevel.LOW.value,
                    expected_effect="Syntax remains valid and the unused-import diagnostic no longer applies.",
                    alternatives=["Keep imports and suppress the rule (rejected: hides maintenance noise)."],
                    provider=self.id,
                )
            )
        return candidates


class DependencyPinRepairProvider(RepairProvider):
    id = "dependency.safe-pin"
    categories = ("dependency", "vulnerability", "security")

    def propose(self, request: RepairRequest, context: RepairContext) -> list[RepairCandidate]:
        package = str(context.metadata.get("package") or "").strip()
        fixed = str(context.metadata.get("fixed_version") or "").strip()
        if not package or not fixed:
            return []
        root = Path(context.root)
        files = context.target_files or ["requirements.txt"]
        candidates: list[RepairCandidate] = []
        for rel in files:
            data = _read_bytes(root, rel)
            if data is None:
                continue
            text = data.decode("utf-8", errors="strict")
            if Path(rel).name == "package.json":
                try:
                    payload = json.loads(text)
                except ValueError:
                    continue
                changed = False
                old_spec = ""
                new_text = text
                for section in ("dependencies", "devDependencies", "optionalDependencies"):
                    deps = payload.get(section)
                    if not isinstance(deps, dict) or package not in deps:
                        continue
                    old_spec = str(deps[package])
                    match = re.match(r"^(\^|~|=)?(\d+)\.(\d+)\.(\d+)(?:[-+][\w.-]+)?$", old_spec)
                    match_fixed = re.match(r"^(\d+)\.(\d+)\.(\d+)", fixed)
                    if not match or not match_fixed:
                        continue
                    old_major, new_major = int(match.group(2)), int(match_fixed.group(1))
                    if old_major != new_major:
                        candidates.append(RepairCandidate(id=f"dependency.major:{package}", title=f"Upgrade {package} across major versions", category="dependency", root_cause="Known vulnerability requires a fixed release outside the current major.", rationale="Automated major upgrade is high risk and requires compatibility approval.", operations=[], confidence=0.5, risk=RiskLevel.HIGH.value, requires_approval=True, provider=self.id))
                        continue
                    replacement = (match.group(1) or "") + fixed
                    pattern = re.compile(r'("' + re.escape(package) + r'"\s*:\s*")' + re.escape(old_spec) + r'(")')
                    updated, count = pattern.subn(lambda m, replacement=replacement: m.group(1) + replacement + m.group(2), text, count=1)
                    if count:
                        new_text = updated
                        changed = True
                if not changed:
                    continue
                candidates.append(self._candidate(rel, package, old_spec, fixed, new_text, risk=RiskLevel.MEDIUM.value, major=2))
                continue
            # Python requirements: preserve comments, line endings and the original whitespace.
            lines = text.splitlines(keepends=True)
            new_lines: list[str] = []
            changed = False
            old_spec = ""
            for line in lines:
                ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
                body = line[: -len(ending)] if ending else line
                match = re.match(r"^(\s*" + re.escape(package) + r"(?:\[[^\]]+\])?\s*==\s*)([^\s;,#]+)(.*)$", body, re.IGNORECASE)
                if not match or changed:
                    new_lines.append(line)
                    continue
                old_version = match.group(2)
                old_spec = old_version
                old_major = old_version.split(".", 1)[0]
                new_major = fixed.split(".", 1)[0]
                if old_major != new_major:
                    candidates.append(RepairCandidate(id=f"dependency.major:{package}", title=f"Upgrade {package} across major versions", category="dependency", root_cause="Known vulnerability requires a fixed release outside the current major.", rationale="Automated major upgrade is high risk and requires compatibility approval.", operations=[], confidence=0.5, risk=RiskLevel.HIGH.value, requires_approval=True, provider=self.id))
                    continue
                new_lines.append(match.group(1) + fixed + match.group(3) + ending)
                changed = True
            if changed:
                candidates.append(self._candidate(rel, package, old_spec, fixed, "".join(new_lines), risk=RiskLevel.LOW.value, major=None))
        return [c for c in candidates if c.operations or c.requires_approval]

    def _candidate(self, rel: str, package: str, old: str, fixed: str, content: str, *, risk: str, major: str | None) -> RepairCandidate:
        return RepairCandidate(
            id=f"dependency.safe-pin:{package}:{rel}",
            title=f"Update {package} from {old} to advisory-fixed {fixed} in {rel}",
            category="dependency",
            root_cause=f"The pinned version {old} is reported vulnerable; advisory metadata names {fixed} as a fix.",
            rationale="The replacement stays inside the same major version. Compatibility is not assumed: validation commands are mandatory and the change is rolled back on any failure.",
            operations=[FileChange(path=rel, new_content=content, reason=f"bump vulnerable pin {old} -> {fixed}")],
            confidence=0.86,
            risk=risk,
            expected_effect="The vulnerable version pin is replaced with the known fixed release.",
            alternatives=["Keep the vulnerable version and add compensating controls (does not remove the dependency risk).", "Upgrade across major versions (requires compatibility review and approval)."],
            requires_verification_commands=True,
            provider=self.id,
            metadata={"package": package, "old_version": old, "fixed_version": fixed, "same_major": major is not None},
        )


class JsonFormattingRepairProvider(RepairProvider):
    id = "format.json"
    categories = ("formatting", "format", "json")

    def propose(self, request: RepairRequest, context: RepairContext) -> list[RepairCandidate]:
        root = Path(context.root)
        out: list[RepairCandidate] = []
        for rel in context.target_files:
            if not rel.endswith(".json"):
                continue
            data = _read_bytes(root, rel)
            if data is None or data.startswith(b"\xef\xbb\xbf"):
                continue
            text = data.decode("utf-8", errors="strict")
            try:
                parsed = json.loads(text)
            except ValueError:
                continue  # malformed JSON is not guessed into valid business data
            formatted = json.dumps(parsed, indent=2, ensure_ascii=False) + ("\n" if text.endswith("\n") else "")
            if formatted == text or formatted.replace("\r\n", "\n") == text.replace("\r\n", "\n"):
                continue
            out.append(
                RepairCandidate(
                    id=f"format.json:{rel}",
                    title=f"Normalize JSON formatting in {rel}",
                    category="formatting",
                    root_cause="JSON is valid but not consistently indented for reviewable diffs.",
                    rationale="Re-serializing parsed JSON preserves every key/value while normalizing formatting.",
                    operations=[FileChange(path=rel, new_content=formatted, reason="normalize valid JSON formatting")],
                    confidence=0.9,
                    risk=RiskLevel.LOW.value,
                    expected_effect="Semantically identical JSON with deterministic two-space indentation.",
                    alternatives=["Leave formatting as-is when no formatter is configured."],
                    provider=self.id,
                )
            )
        return out


def default_repair_providers() -> list[RepairProvider]:
    return [EncodingRepairProvider(), PythonUnusedImportProvider(), DependencyPinRepairProvider(), JsonFormattingRepairProvider()]


__all__ = [
    "DependencyPinRepairProvider",
    "EncodingRepairProvider",
    "JsonFormattingRepairProvider",
    "PythonUnusedImportProvider",
    "RepairProvider",
    "default_repair_providers",
]
