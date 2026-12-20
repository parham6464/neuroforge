"""Structured, evidence-driven investigation before repair.

The engine forms ranked, falsifiable hypotheses from diagnostics, tracebacks,
source structure and an optional reproduction command. A root cause is only
marked ``confirmed`` after a real pre-repair reproduction failed and post-repair
validation passed; otherwise it stays ``suspected``.
"""

from __future__ import annotations

import ast
import difflib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from ..core.models import TestStatus
from ..testing.runner import CommandTestRunner
from ..workspace import IGNORED_DIRS, safe_slug
from .models import Hypothesis, RootCauseReport

_STDLIB_NAMES = {
    "json", "os", "sys", "re", "math", "time", "random", "hashlib", "base64", "csv", "io", "sqlite3",
    "tempfile", "shutil", "subprocess", "pathlib", "datetime", "collections", "itertools", "functools",
    "dataclasses", "typing", "decimal", "statistics", "uuid", "logging", "unittest", "html", "urllib",
    "http", "email", "socket", "threading", "asyncio", "inspect", "importlib", "textwrap", "string",
    "secrets", "copy", "enum", "abc", "contextlib", "warnings", "xml", "tomllib",
}
_SYMBOL_IMPORTS = {
    "Path": "pathlib", "Decimal": "decimal", "dataclass": "dataclasses", "field": "dataclasses",
    "Counter": "collections", "defaultdict": "collections", "deque": "collections", "partial": "functools",
    "reduce": "functools", "deepcopy": "copy",
}

_PY_FRAME = re.compile(r'File "(?P<file>[^"]+)", line (?P<line>\d+), in (?P<func>[^\n]+)')
_JS_FRAME = re.compile(r"at\s+(?:async\s+)?(?:[\w$.<>]+\s+)?\(?(?P<file>[^\s()]+\.(?:[cm]?[jt]sx?)):(?P<line>\d+):(?P<col>\d+)\)?")


def _normalize_rel(raw: str, root: Path) -> str:
    text = raw.strip().replace("\\", "/")
    if not text or text.startswith(("node:", "http://", "https://", "<")):
        return ""
    candidate = Path(text)
    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(root).as_posix()
        except (OSError, ValueError):
            return text
    try:
        return (root / candidate).resolve().relative_to(root).as_posix()
    except (OSError, ValueError):
        return text.lstrip("./")


def _diag_dicts(diagnostics: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in diagnostics or []:
        if hasattr(item, "to_dict"):
            result.append(item.to_dict())
        elif isinstance(item, dict):
            result.append(dict(item))
    return result


def _find_python_definition(root: Path, files: list[str], func_name: str) -> tuple[str, list[str]] | None:
    candidates = list(files)
    if not candidates:
        for current, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in IGNORED_DIRS and d not in {".git", ".neuroforge", "node_modules", ".venv"}]
            for name in names:
                if name.endswith(".py"):
                    candidates.append((Path(current) / name).relative_to(root).as_posix())
            if len(candidates) >= 200:
                break
    for rel in candidates:
        if not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse((root / rel).read_text(encoding="utf-8-sig"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
                params = [a.arg for a in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]]
                return rel, params
    return None


def _closest_parameter(called: str, params: list[str]) -> str | None:
    best: tuple[float, str] | None = None
    for param in params:
        if param in {"self", "cls", "args", "kwargs"}:
            continue
        score = difflib.SequenceMatcher(None, called, param).ratio()
        prefix = len(os.path.commonprefix([called, param]))
        if prefix >= 4:
            score += 0.12
        if called.startswith(param) or param.startswith(called):
            score += 0.1
        if best is None or score > best[0]:
            best = (score, param)
    return best[1] if best and best[0] >= 0.45 else None


class RootCauseEngine:
    def __init__(self, root: str | Path, *, state_dir: str | Path | None = None, runner: CommandTestRunner | None = None) -> None:
        self.root = Path(root).expanduser().resolve()
        self.state_dir = Path(state_dir) if state_dir else self.root / ".neuroforge"
        self.runner = runner or CommandTestRunner(default_timeout=120)

    @property
    def investigations_dir(self) -> Path:
        return self.state_dir / "investigations"

    def save(self, report: RootCauseReport) -> Path:
        directory = self.investigations_dir
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{safe_slug(report.defect_id, 80)}.json"
        payload = json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n"
        fd, temp_name = tempfile.mkstemp(prefix=".nf-investigation-", dir=str(directory))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, target)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        return target

    def investigate(
        self,
        defect_id: str,
        description: str,
        *,
        diagnostics: Any = None,
        target_files: list[str] | None = None,
        output_excerpt: str = "",
        logs: list[str] | str | None = None,
        reproduction_command: str | list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> RootCauseReport:
        metadata = dict(metadata or {})
        diags = _diag_dicts(diagnostics)
        log_text = "\n".join(logs) if isinstance(logs, list) else (logs or "")
        text = "\n".join(part for part in [description, output_excerpt, log_text, *(str(d.get("message") or "") for d in diags)] if part)
        lowered = text.lower()
        report = RootCauseReport(defect_id=defect_id, description=description)
        report.evidence.append(f"defect description: {description[:240]}")

        # Files and execution path from diagnostics and stack traces.
        files: list[str] = []
        symbols: list[str] = []
        path: list[str] = []

        def add_file(raw: str) -> None:
            rel = _normalize_rel(raw, self.root)
            if rel and rel not in files and ((self.root / rel).exists() or raw):
                files.append(rel)

        for rel in target_files or []:
            add_file(rel)
        for diag in diags:
            if diag.get("file"):
                add_file(str(diag["file"]))
            if diag.get("message"):
                report.evidence.append(f"{diag.get('source', 'diagnostic')} {diag.get('code', '')}: {diag['message']}".strip())
        for match in _PY_FRAME.finditer(text):
            rel = _normalize_rel(match.group("file"), self.root)
            if rel:
                add_file(rel)
                symbol = match.group("func").strip()
                if symbol and symbol not in symbols:
                    symbols.append(symbol)
                frame = f"{rel}:{match.group('line')} in {symbol}"
                if frame not in path:
                    path.append(frame)
        for match in _JS_FRAME.finditer(text):
            rel = _normalize_rel(match.group("file"), self.root)
            if rel:
                add_file(rel)
                frame = f"{rel}:{match.group('line')}:{match.group('col')}"
                if frame not in path:
                    path.append(frame)
        if output_excerpt:
            report.evidence.append(f"observed output: {output_excerpt.strip()[:300]}")
        report.affected_files = files[:20]
        report.affected_symbols = symbols[:12]
        report.execution_path = path[:20]

        # Reproduction: a defect is reproduced only when the command really fails before repair.
        if reproduction_command:
            ev = self.runner.run(reproduction_command, cwd=self.root, name="root cause reproduction")
            report.reproduction = {
                "command": ev.details.get("command") or reproduction_command,
                "exit_code": ev.details.get("exit_code"),
                "status": ev.status.value,
                "actual": ev.actual,
                "duration_ms": ev.duration_ms,
                "output_tail": (ev.details.get("stdout_tail") or "")[-1200:] + (ev.details.get("stderr_tail") or "")[-800:],
            }
            report.reproduced = ev.status == TestStatus.FAILED
            report.evidence.append(
                f"reproduction {'failed as expected before repair' if report.reproduced else 'did not reproduce the defect'} (exit={ev.details.get('exit_code')})"
            )

        hypotheses: list[Hypothesis] = []
        reproduced_boost = 0.06 if report.reproduced else 0.0

        def add(category: str, statement: str, likelihood: float, evidence: list[str], *, assumptions: list[str] | None = None, test: str = "") -> None:
            value = min(0.98, likelihood + reproduced_boost)
            hypotheses.append(
                Hypothesis(
                    id=f"h-{len(hypotheses) + 1}",
                    category=category,
                    statement=statement,
                    likelihood=round(value, 2),
                    status="suspected" if report.reproduced else "supported",
                    evidence=[item for item in evidence if item][:8],
                    assumptions=list(assumptions or []),
                    discriminating_test=test,
                )
            )

        # 1. Stale keyword / signature mismatch.
        sig = re.search(r"(?:TypeError:\s*)?(?P<func>\w+)\(\)\s+got an unexpected keyword argument ['\"](?P<kw>[^'\"]+)['\"]", text)
        if sig:
            func_name, called_kw = sig.group("func"), sig.group("kw")
            definition = _find_python_definition(self.root, report.affected_files, func_name)
            ev = [f"runtime message names unexpected keyword '{called_kw}' for {func_name}()"]
            statement = f"Call sites pass stale keyword '{called_kw}' to {func_name}(), whose definition does not accept it."
            if definition:
                rel, params = definition
                candidate = _closest_parameter(called_kw, params)
                ev.append(f"definition {rel}: {func_name}({', '.join(params)})")
                if candidate:
                    statement = f"Call sites pass stale keyword '{called_kw}' to {func_name}(), but its definition in {rel} uses '{candidate}'."
                    ev.append(f"closest declared parameter is '{candidate}'")
            add("signature_mismatch", statement, 0.9, ev, test="Run the failing call; update all call sites and rerun the focused test.")
        elif "unexpected keyword argument" in lowered or "missing" in lowered and "required positional argument" in lowered:
            add("signature_mismatch", "A call does not match the callee's current parameter signature.", 0.78, ["TypeError mentions an argument/signature mismatch"])

        # 2. Undefined name / missing import.
        undef = re.search(r"name ['\"](?P<name>\w+)['\"] is not defined", text, re.IGNORECASE)
        if not undef:
            undef = re.search(r"undefined name [`'\"](?P<name>\w+)[`'\"]", text, re.IGNORECASE)
        if not undef:
            undef = re.search(r"ReferenceError:\s*(?P<name>\w+) is not defined", text)
        if undef:
            name = undef.group("name")
            ev = [f"runtime/lint reports undefined name '{name}'"]
            if name in _STDLIB_NAMES:
                statement = f"Name '{name}' is used without importing the Python standard-library module '{name}'."
                ev.append(f"'{name}' is a known standard-library module; import evidence is absent in the target file")
                add("undefined_name", statement, 0.9, ev, test=f"Reproduce the NameError, add the scoped import, rerun the focused test for '{name}'.")
            elif name in _SYMBOL_IMPORTS:
                add("undefined_name", f"Name '{name}' is used without importing it from '{_SYMBOL_IMPORTS[name]}'.", 0.88, [*ev, f"known stdlib symbol mapping: {_SYMBOL_IMPORTS[name]}"], test=f"Import {name} from {_SYMBOL_IMPORTS[name]} and rerun the focused test.")
            else:
                add("undefined_name", f"Name '{name}' is referenced without a visible definition or import.", 0.72, ev, assumptions=["The symbol may be defined dynamically or in an unexamined module."])

        # 3. Syntax errors.
        if any(code.startswith("E9") for code in [str(d.get("code") or "") for d in diags]) or re.search(r"\b(SyntaxError|IndentationError|TabError)\b", text):
            add("syntax_error", "The file cannot be parsed because its syntax or indentation is invalid.", 0.92, ["parser/linter syntax diagnostic observed"])
        elif "unexpected token" in lowered and any(Path(f).suffix.lower() in {".js", ".jsx", ".ts", ".tsx"} for f in report.affected_files):
            add("syntax_error", "JavaScript/TypeScript source has an invalid token or incomplete construct.", 0.84, ["runtime/build error mentions unexpected token"])

        # 4. Dependencies / environment.
        dep = re.search(r"(ModuleNotFoundError|ImportError|Cannot find module|No module named)[^\n]*", text)
        if dep:
            add("dependency_mismatch", f"A required module/package is missing or incompatible: {dep.group(0)[:160]}", 0.84, [dep.group(0)[:200]], assumptions=["The environment may differ from the project's declared dependencies."])

        # 5. Cross-layer API contract.
        contract_evidence = metadata.get("category") in {"api_contract", "cross_layer", "contract_mismatch", "frontend_backend"}
        if not contract_evidence and (self.root / "contract.json").is_file():
            contract_evidence = any(token in lowered for token in ("missing total", "missing field", "contract", "undefined", "cannot read properties"))
        if contract_evidence:
            ev = ["cross-layer contract mismatch evidence"]
            if (self.root / "contract.json").is_file():
                ev.append("project contains contract.json as a traceable API field source")
            add("api_contract", "Backend payload fields and frontend consumers disagree with the declared API contract.", 0.86, ev, test="Exercise the real HTTP endpoint with the frontend client and assert the contract fields.")

        # 6. Browser / responsive overflow.
        overflow_elements = metadata.get("overflow_elements") or []
        if overflow_elements or (metadata.get("category") in {"ui", "ui_overflow", "responsive", "layout"} and ("overflow" in lowered or "viewport" in lowered)):
            add("ui_overflow", "A responsive layout rule lets an element exceed the viewport width.", 0.9 if overflow_elements else 0.76, [*[str(x) for x in overflow_elements[:5]], "browser layout evidence"], test="Re-run the exact viewport browser audit and compare scrollWidth/clientWidth and screenshots.")

        # 7. Performance.
        if metadata.get("category") in {"performance", "n_plus_one", "slow_query"} or re.search(r"\b(n\+1|query count|slow query|latency regression|memory leak)\b", lowered):
            add("performance_bottleneck", "Observed performance evidence points to a measurable execution bottleneck (query count, latency or resource growth).", 0.76, ["performance signal in defect evidence"], assumptions=["No optimization is valid until a before/after measurement exists."])

        # 8. Security.
        if metadata.get("category") in {"security", "authorization", "authentication"} or re.search(r"\b(unauthori[sz]ed|forbidden|csrf|xss|injection|tenant isolation)\b", lowered):
            add("security_control", "A security control or trust boundary is missing or bypassed.", 0.74, ["security/authorization signal in defect evidence"], assumptions=["Static clues are potential until reproduced in an authorized isolated environment."])

        # 9. Assertion / business logic / generic runtime.
        if re.search(r"\bAssertionError\b|assertion failed|expected .{0,80} got|test failed", text, re.IGNORECASE):
            add("behavioral_assertion", "A behavioral assertion fails, so implementation behavior diverges from an expected outcome.", 0.72, ["failing assertion or test output"], assumptions=["Expected behavior must come from a traceable rule/test, not merely the current implementation."])
        elif re.search(r"\b(TypeError|ValueError|KeyError|AttributeError|RuntimeError|Exception|Traceback)\b", text):
            add("runtime_exception", "A runtime exception occurs on the observed execution path.", 0.68, ["exception/traceback text observed"], assumptions=["The exception is a symptom; the responsible line needs source inspection."])

        # Deduplicate by category keeping highest likelihood.
        by_category: dict[str, Hypothesis] = {}
        for hypothesis in hypotheses:
            existing = by_category.get(hypothesis.category)
            if existing is None or hypothesis.likelihood > existing.likelihood:
                by_category[hypothesis.category] = hypothesis
        ranked = sorted(by_category.values(), key=lambda h: (-h.likelihood, h.category))
        for index, hypothesis in enumerate(ranked, start=1):
            hypothesis.id = f"h-{index}"
        report.hypotheses = ranked
        report.primary_hypothesis = ranked[0] if ranked and ranked[0].likelihood >= 0.5 else None
        if report.primary_hypothesis is None:
            report.root_cause_status = "unknown"
        else:
            report.root_cause_status = "suspected"
        self.save(report)
        return report

    def confirm(self, report: RootCauseReport, *, validation_evidence: list[str], passed: bool) -> RootCauseReport:
        if passed and report.reproduced and report.primary_hypothesis is not None:
            report.primary_hypothesis.status = "confirmed"
            report.root_cause_status = "confirmed"
            report.confirmation_notes.append("Pre-repair reproduction failed and post-repair validation passed with the same targeted check.")
            report.confirmation_notes.extend(f"validation: {item}" for item in validation_evidence[:5])
        else:
            reasons = []
            if not report.reproduced:
                reasons.append("defect was not reproduced before repair, so causal confirmation is unavailable")
            if not passed:
                reasons.append("post-repair validation did not pass")
            if report.primary_hypothesis is None:
                reasons.append("no evidence-backed hypothesis exists")
            note = "; ".join(reasons) or "confirmation criteria were not met"
            report.confirmation_notes.append(f"Root cause remains suspected: {note}.")
            if report.primary_hypothesis is not None and report.primary_hypothesis.status == "confirmed":
                report.primary_hypothesis.status = "supported"
            if report.root_cause_status == "confirmed":
                report.root_cause_status = "suspected"
        self.save(report)
        return report


__all__ = ["RootCauseEngine"]
