"""Test quality assessment and isolated mutation testing.

Quality findings are per-test and rule-specific; there is no opaque single
score. Mutation testing always runs on a temporary copy and never edits the
project under test.
"""

from __future__ import annotations

import ast
import io
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import tokenize
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..workspace import IGNORED_DIRS

_SKIP_NAMES = {"skip", "skipif", "xfail"}
_NEGATIVE_NAME = re.compile(r"invalid|error|reject|fail|negative|unauthor|forbidden|expired|empty|zero|raises|denied|boundary", re.IGNORECASE)
_BOUNDARY_NAME = re.compile(r"empty|zero|negative|boundary|max|min|null|none|unicode|persian|missing|overflow|duplicate", re.IGNORECASE)
_MUTATIONS = {"==": "!=", "!=": "==", ">=": ">", ">": ">=", "<=": "<", "<": "<=", "+": "-", "-": "+", "True": "False", "False": "True"}


@dataclass
class QualityFinding:
    file: str
    line: int
    test: str
    rule: str
    severity: str
    detail: str
    recommendation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TestQualityReport:
    root: str
    files_analyzed: int = 0
    tests_analyzed: int = 0
    findings: list[QualityFinding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    result_state: str = "NOT_EXECUTED"

    @property
    def findings_count(self) -> int:
        return len(self.findings)

    def counts_by_rule(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for finding in self.findings:
            counts[finding.rule] = counts.get(finding.rule, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "files_analyzed": self.files_analyzed,
            "tests_analyzed": self.tests_analyzed,
            "findings": [f.to_dict() for f in self.findings],
            "findings_count": len(self.findings),
            "counts_by_rule": self.counts_by_rule(),
            "result_state": self.result_state,
            "notes": self.notes,
        }

    def to_markdown(self) -> str:
        lines = [
            "# Test Quality Assessment",
            "",
            f"- **Files analyzed:** {self.files_analyzed}",
            f"- **Tests analyzed:** {self.tests_analyzed}",
            f"- **Findings:** {len(self.findings)}",
            "- **Note:** Findings are heuristic signals for review; no single opaque quality score is produced.",
            "",
            "## Findings",
            "| File | Line | Test | Rule | Severity | Detail |",
            "|---|---|---|---|---|---|",
        ]
        for finding in self.findings[:200]:
            lines.append(f"| {finding.file} | {finding.line} | {finding.test} | `{finding.rule}` | {finding.severity} | {finding.detail.replace('|', '/')[:180]} |")
        if not self.findings:
            lines.append("| — | — | — | — | — | No weak-test signals detected by the deterministic checks. |")
        return "\n".join(lines) + "\n"


class TestQualityAssessor:
    def _test_files(self, root: Path, paths: list[str] | None = None) -> list[Path]:
        if paths:
            result = []
            for item in paths:
                path = Path(item)
                if not path.is_absolute():
                    path = root / path
                if path.is_dir():
                    result.extend(sorted(path.rglob("test_*.py")))
                elif path.is_file():
                    result.append(path)
            return result
        result: list[Path] = []
        for path in sorted(root.rglob("*.py")):
            if any(part in IGNORED_DIRS or part in {".git", ".neuroforge", "node_modules", ".venv", "venv", "examples"} for part in path.relative_to(root).parts):
                continue
            name = path.name.lower()
            if name.startswith("test_") or name.endswith("_test.py"):
                result.append(path)
        return result

    @staticmethod
    def _call_name(node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return ""

    def _analyze_file(self, path: Path, root: Path) -> tuple[list[QualityFinding], int]:
        rel = path.relative_to(root).as_posix()
        try:
            source = path.read_text(encoding="utf-8-sig")
            tree = ast.parse(source)
        except (OSError, SyntaxError, UnicodeDecodeError):
            return [], 0
        module_mutables: set[str] = set()
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, (ast.List, ast.Dict, ast.Set)):
                module_mutables.update(t.id for t in node.targets if isinstance(t, ast.Name))
            elif isinstance(node, ast.AnnAssign) and isinstance(node.value, (ast.List, ast.Dict, ast.Set)) and isinstance(node.target, ast.Name):
                module_mutables.add(node.target.id)
        test_nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")]
        # pytest style and unittest/pytest class methods (e.g. unittest.TestCase subclasses).
        seen_ids = {id(node) for node in test_nodes}
        for cls in (node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)):
            for node in cls.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_") and id(node) not in seen_ids:
                    test_nodes.append(node)
                    seen_ids.add(id(node))
        findings: list[QualityFinding] = []

        def add(test: str, line: int, rule: str, severity: str, detail: str, recommendation: str) -> None:
            findings.append(QualityFinding(rel, line, test, rule, severity, detail, recommendation))

        has_negative = False
        has_boundary = False
        shared_any = False
        for node in test_nodes:
            has_assert = any(isinstance(child, ast.Assert) for child in ast.walk(node))
            raises_calls = []
            for child in ast.walk(node):
                if isinstance(child, ast.Call):
                    name = self._call_name(child.func)
                    if name in {"raises", "assertRaises", "assertRaisesRegex", "warns"}:
                        raises_calls.append(child)
            has_raises = bool(raises_calls)
            unittest_asserts = any(isinstance(c, ast.Call) and self._call_name(c.func).startswith("assert") for c in ast.walk(node))
            effective_assert = has_assert or unittest_asserts
            if effective_assert and not has_raises:
                for child in ast.walk(node):
                    if isinstance(child, ast.Assert) and isinstance(child.test, ast.Constant):
                        value = child.test.value
                        if value is True or (isinstance(value, (int, float)) and value not in {0}):
                            add(node.name, child.lineno, "always_pass", "high", f"assertion uses constant {value!r} and cannot fail meaningfully", "Assert on observable behavior or remove the test.")
                            break
            if not effective_assert and not has_raises:
                add(node.name, node.lineno, "no_assertions", "high", "test has no assert, unittest assertion or pytest.raises", "Add a behavioral assertion or explicit expected exception.")
            skip_lines: list[int] = []
            for decorator in node.decorator_list:
                call = decorator if isinstance(decorator, ast.Call) else None
                target = call.func if call else decorator
                if self._call_name(target) in _SKIP_NAMES:
                    skip_lines.append(decorator.lineno)
            for child in ast.walk(node):
                if isinstance(child, ast.Call) and self._call_name(child.func) in {"skip", "xfail"}:
                    skip_lines.append(child.lineno)
            if skip_lines:
                add(node.name, min(skip_lines), "silent_skip", "high", "test or decorator can skip/xfail verification", "Replace unconditional skips with explicit environment checks or remove dead tests.")
            broad_mock_lines: list[int] = []
            for child in ast.walk(node):
                if not isinstance(child, ast.Call):
                    continue
                name = self._call_name(child.func)
                kw = {k.arg for k in child.keywords if k.arg}
                if name in {"MagicMock", "Mock"} and not (kw & {"spec", "spec_set", "wraps"}):
                    broad_mock_lines.append(child.lineno)
                elif name == "patch" and not (kw & {"spec", "spec_set", "autospec", "new_callable"}):
                    broad_mock_lines.append(child.lineno)
            if broad_mock_lines:
                add(node.name, min(broad_mock_lines), "broad_mock", "medium", "mock without spec/wraps can hide interface drift", "Use spec=, autospec or a small real fake.")
            detail_lines: list[int] = []
            for child in ast.walk(node):
                if isinstance(child, ast.Assert):
                    for part in ast.walk(child.test):
                        if isinstance(part, ast.Attribute) and (part.attr.startswith("_") or part.attr in {"assert_called", "assert_called_once", "assert_called_with", "assert_not_called", "call_count", "mock_calls"}):
                            detail_lines.append(child.lineno)
                        elif isinstance(part, ast.Call) and isinstance(part.func, ast.Attribute) and part.func.attr.startswith("assert_"):
                            detail_lines.append(child.lineno)
            if detail_lines:
                add(node.name, min(detail_lines), "implementation_detail", "medium", "assertion inspects private attributes or mock call details", "Assert public behavior/outcome instead of implementation internals.")
            shared_lines: list[int] = []
            for child in ast.walk(node):
                if isinstance(child, ast.Global) and set(child.names) & module_mutables:
                    shared_lines.append(child.lineno)
                elif isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute) and isinstance(child.func.value, ast.Name) and child.func.value.id in module_mutables and child.func.attr in {"append", "extend", "insert", "pop", "remove", "clear", "update", "setdefault"}:
                    shared_lines.append(child.lineno)
                elif isinstance(child, ast.Assign):
                    for target in child.targets:
                        if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id in module_mutables:
                            shared_lines.append(child.lineno)
            if shared_lines:
                shared_any = True
                add(node.name, min(shared_lines), "shared_state", "high", f"test mutates module-level mutable state ({', '.join(sorted(module_mutables))})", "Use function-scoped fixtures or fresh objects per test.")
            if _NEGATIVE_NAME.search(node.name) or has_raises:
                has_negative = True
            if _BOUNDARY_NAME.search(node.name):
                has_boundary = True
            for child in ast.walk(node):
                if isinstance(child, ast.Constant):
                    if child.value in {0, -1, None}:
                        has_boundary = True
                    elif isinstance(child.value, str) and (re.search(r"[\u0600-\u06FF]", child.value) or "😀" in child.value):
                        has_boundary = True
        if shared_any and len(test_nodes) > 1:
            first = test_nodes[0]
            add(first.name, first.lineno, "order_dependent", "medium", "module-level mutable state is shared between tests and may create order dependence", "Isolate state per test and run tests in randomized/reverse order.")
        if test_nodes and not has_negative:
            first = test_nodes[0]
            add(first.name, first.lineno, "missing_negative", "medium", "file has no invalid/rejected/unauthorized/empty/error test signal", "Add negative cases derived from requirements, not only happy paths.")
        if test_nodes and not has_boundary:
            first = test_nodes[0]
            add(first.name, first.lineno, "missing_boundary", "medium", "file has no empty/zero/negative/boundary/null/unicode test signal", "Add boundary and multilingual cases where relevant.")
        return findings, len(test_nodes)

    def analyze(self, root: str | Path, *, paths: list[str] | None = None) -> TestQualityReport:
        root_path = Path(root).expanduser().resolve()
        report = TestQualityReport(root=str(root_path))
        files = self._test_files(root_path, paths)
        for path in files:
            findings, count = self._analyze_file(path, root_path)
            report.files_analyzed += 1
            report.tests_analyzed += count
            report.findings.extend(findings)
        if report.files_analyzed == 0:
            report.result_state = "NOT_EXECUTED"
        elif report.tests_analyzed == 0:
            report.result_state = "INSUFFICIENT_EVIDENCE"
        elif report.findings:
            report.result_state = "FINDINGS"
        else:
            report.result_state = "ACTUAL_ZERO_FINDINGS"
        report.notes.append("Static heuristics only; runtime flakiness and semantic test adequacy need mutation testing or execution evidence.")
        return report


@dataclass
class Mutant:
    id: str
    file: str
    line: int
    column: int
    original: str
    replacement: str
    status: str  # killed | survived | timeout | error
    exit_code: int | None = None
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MutationReport:
    root: str
    status: str  # completed | baseline_failed | no_mutants
    baseline_passed: bool
    total_mutants: int = 0
    killed: int = 0
    survived: int = 0
    timeout: int = 0
    mutants: list[Mutant] = field(default_factory=list)
    command: list[str] = field(default_factory=list)
    duration_ms: int = 0
    note: str = "Mutation testing ran in an isolated temporary copy; project files were not modified."

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "status": self.status,
            "baseline_passed": self.baseline_passed,
            "total_mutants": self.total_mutants,
            "killed": self.killed,
            "survived": self.survived,
            "timeout": self.timeout,
            "mutants": [m.to_dict() for m in self.mutants],
            "command": self.command,
            "duration_ms": self.duration_ms,
            "note": self.note,
        }

    def to_markdown(self) -> str:
        lines = [
            "# Mutation Testing Report",
            "",
            f"- **Status:** `{self.status}` (baseline passed: {'yes' if self.baseline_passed else 'no'})",
            f"- **Mutants:** {self.total_mutants} total, {self.killed} killed, {self.survived} survived, {self.timeout} timed out",
            "- **Scope:** isolated temporary copy; no project files modified",
            "",
            "| File | Line | Mutation | Status |",
            "|---|---|---|---|",
        ]
        for mutant in self.mutants:
            lines.append(f"| {mutant.file} | {mutant.line} | `{mutant.original}` → `{mutant.replacement}` | `{mutant.status}` |")
        if not self.mutants:
            lines.append("| — | — | — | No mutants executed |")
        return "\n".join(lines) + "\n"


class MutationTester:
    def __init__(self, root: str | Path, *, timeout_seconds: int = 60) -> None:
        self.root = Path(root).expanduser().resolve()
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def _normalize_command(command: str | list[str]) -> list[str]:
        if isinstance(command, str):
            return [part.strip('"') for part in shlex.split(command, posix=False)]
        return [str(part) for part in command]

    def _target_files(self, work: Path, files: list[str] | None) -> list[str]:
        if files:
            return [rel.replace("\\", "/") for rel in files]
        result: list[str] = []
        for path in sorted(work.rglob("*.py")):
            rel = path.relative_to(work).as_posix()
            parts = set(Path(rel).parts)
            if parts & IGNORED_DIRS or parts & {".git", ".neuroforge", "__pycache__", "node_modules", ".venv", "venv", "tests", "test", "examples"}:
                continue
            name = path.name.lower()
            if name.startswith("test_") or name.endswith("_test.py"):
                continue
            result.append(rel)
        return result

    def _generate_mutants(self, work: Path, rel: str, limit: int) -> list[dict[str, Any]]:
        path = work / rel
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return []
        lines = source.splitlines(keepends=True)
        try:
            tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
        except (tokenize.TokenError, IndentationError):
            return []
        mutants: list[dict[str, Any]] = []
        for token in tokens:
            if len(mutants) >= limit:
                break
            value = token.string
            if token.type == tokenize.OP and value in _MUTATIONS:
                replacement = _MUTATIONS[value]
            elif token.type == tokenize.NAME and value in {"True", "False"}:
                replacement = _MUTATIONS[value]
            else:
                continue
            row, col = token.start
            end_row, end_col = token.end
            if row != end_row or not (1 <= row <= len(lines)):
                continue
            line = lines[row - 1]
            ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
            body = line[: -len(ending)] if ending else line
            new_body = body[:col] + replacement + body[end_col:]
            new_source = "".join([*lines[: row - 1], new_body + ending, *lines[row:]])
            mutants.append({"file": rel, "line": row, "column": col, "original": value, "replacement": replacement, "source": new_source})
        return mutants

    def run(self, test_command: str | list[str], *, files: list[str] | None = None, max_mutants: int = 25) -> MutationReport:
        started = time.perf_counter()
        command = self._normalize_command(test_command)
        report = MutationReport(root=str(self.root), status="no_mutants", baseline_passed=False, command=command)
        ignore = shutil.ignore_patterns(".git", ".neuroforge", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".venv", "venv", "node_modules", "artifacts", ".tox", ".nox")
        with tempfile.TemporaryDirectory(prefix="nf-mutation-") as temp:
            work = Path(temp) / "project"
            shutil.copytree(self.root, work, ignore=ignore, symlinks=False)
            baseline = subprocess.run(command, cwd=str(work), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=max(self.timeout_seconds, 120), shell=False)
            report.baseline_passed = baseline.returncode == 0
            if not report.baseline_passed:
                report.status = "baseline_failed"
                report.duration_ms = int((time.perf_counter() - started) * 1000)
                return report
            candidates: list[dict[str, Any]] = []
            for rel in self._target_files(work, files):
                remaining = max_mutants - len(candidates)
                if remaining <= 0:
                    break
                candidates.extend(self._generate_mutants(work, rel, remaining))
            if not candidates:
                report.status = "no_mutants"
                report.duration_ms = int((time.perf_counter() - started) * 1000)
                return report
            for index, candidate in enumerate(candidates, start=1):
                target = work / candidate["file"]
                original = target.read_bytes()
                target.write_text(candidate["source"], encoding="utf-8")
                mutant_started = time.perf_counter()
                status = "error"
                exit_code: int | None = None
                try:
                    completed = subprocess.run(command, cwd=str(work), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=self.timeout_seconds, shell=False)
                    exit_code = completed.returncode
                    status = "killed" if exit_code != 0 else "survived"
                except subprocess.TimeoutExpired:
                    status = "timeout"
                finally:
                    target.write_bytes(original)
                report.mutants.append(
                    Mutant(
                        id=f"m{index}",
                        file=candidate["file"],
                        line=int(candidate["line"]),
                        column=int(candidate["column"]),
                        original=str(candidate["original"]),
                        replacement=str(candidate["replacement"]),
                        status=status,
                        exit_code=exit_code,
                        duration_ms=int((time.perf_counter() - mutant_started) * 1000),
                    )
                )
            report.total_mutants = len(report.mutants)
            report.killed = sum(1 for m in report.mutants if m.status == "killed")
            report.survived = sum(1 for m in report.mutants if m.status == "survived")
            report.timeout = sum(1 for m in report.mutants if m.status == "timeout")
            report.status = "completed"
        report.duration_ms = int((time.perf_counter() - started) * 1000)
        return report


__all__ = ["Mutant", "MutationReport", "MutationTester", "QualityFinding", "TestQualityAssessor", "TestQualityReport"]
