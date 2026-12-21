"""RESULT_CONSISTENCY_AND_COVERAGE_REVIEW: suspicious/incomplete tool result reminders."""

from __future__ import annotations

import ast
import os
import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

RESULT_CONSISTENCY_AND_COVERAGE_REVIEW = "RESULT_CONSISTENCY_AND_COVERAGE_REVIEW"


class ResultState(str, Enum):
    NOT_DETECTED = "NOT_DETECTED"
    NOT_SUPPORTED = "NOT_SUPPORTED"
    NOT_EXECUTED = "NOT_EXECUTED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    ACTUAL_ZERO_FINDINGS = "ACTUAL_ZERO_FINDINGS"


@dataclass
class ConsistencyFinding:
    rule: str
    severity: str
    message: str
    why_it_matters: str
    evidence: list[str] = field(default_factory=list)
    recommended_action: str = ""
    result_state: str = ResultState.INSUFFICIENT_EVIDENCE.value
    category: str = "assistance_reminder"
    advisory: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [f"- **{self.message}** (`{self.rule}`, {self.result_state})"]
        if self.why_it_matters:
            lines.append(f"  - Why it matters: {self.why_it_matters}")
        if self.recommended_action:
            lines.append(f"  - Suggested independent check: {self.recommended_action}")
        if self.evidence:
            lines.append(f"  - Evidence: {', '.join(self.evidence[:5])}")
        return "\n".join(lines)


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "to_dict"):
        return dict(value.to_dict())
    return dict(vars(value))


_INCLUDE_RE = re.compile(r"^\s*(?:-r|--requirement|-c|--constraint)(?:\s+|=)(.+?)\s*$", re.IGNORECASE)


def _requirements_includes(root: Path) -> list[str]:
    """Find nested requirements references for consistency checks (not a parser replacement)."""
    includes: list[str] = []
    manifests = sorted(root.glob("requirements*.txt")) + sorted((root / "requirements").glob("*.txt")) if (root / "requirements").is_dir() else sorted(root.glob("requirements*.txt"))
    seen: set[Path] = set()
    for manifest in manifests:
        manifest = manifest.resolve()
        if manifest in seen or not manifest.is_file() or root.resolve() not in manifest.parents and manifest != root.resolve():
            continue
        # Only root-level manifests and requirements/ directory manifests are scanned here.
        rel_parts = manifest.relative_to(root.resolve()).parts
        if len(rel_parts) > 2 or (len(rel_parts) == 2 and rel_parts[0] != "requirements"):
            continue
        seen.add(manifest)
        try:
            lines = manifest.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            cleaned = line.split("#", 1)[0].strip()
            match = _INCLUDE_RE.match(cleaned)
            if not match:
                continue
            target = match.group(1).strip().strip('"').strip("'")
            if target and not target.startswith(("http://", "https://", "git+", "file:")):
                includes.append(f"{manifest.relative_to(root.resolve()).as_posix()} -> {target}")
    return includes


def _count_test_definitions(root: Path) -> int:
    """Count test methods/functions including unittest class methods using AST."""
    count = 0
    for path in sorted(root.rglob("*.py")):
        parts = set(path.relative_to(root).parts)
        if parts & {".git", ".neuroforge", ".venv", "venv", "node_modules", "examples", "__pycache__"}:
            continue
        name = path.name.lower()
        if not (name.startswith("test_") or name.endswith("_test.py") or "tests" in parts):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig", errors="replace"))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                count += 1
    return count


def _settings_files(root: Path) -> list[Path]:
    found: list[Path] = []
    for path in sorted(root.rglob("*.py")):
        parts = set(path.relative_to(root).parts)
        if parts & {".git", ".neuroforge", ".venv", "venv", "node_modules", "tests", "test", "__pycache__", "examples"}:
            continue
        rel = path.relative_to(root).as_posix()
        if path.name in {"settings.py", "settings_prod.py", "production.py"} or rel.endswith("settings/base.py") or rel.endswith("settings/production.py"):
            found.append(path)
    return found


def _env_debug_default_enabled(settings_text: str) -> bool:
    patterns = (
        r"(?:os\.environ\.get|os\.getenv)\(\s*['\"]DJANGO_DEBUG['\"]\s*,\s*['\"](?:1|true|yes)['\"]",
        r"(?:os\.environ\.get|os\.getenv)\(\s*['\"]DEBUG['\"]\s*,\s*['\"](?:1|true|yes)['\"]",
        r"(?:os\.environ\.get|os\.getenv)\(\s*['\"]DJANGO_DEBUG['\"]\s*\)\s*(?:or\s*)?['\"](?:1|true|yes)['\"]",
    )
    return any(re.search(pattern, settings_text, re.IGNORECASE) for pattern in patterns)


class ResultConsistencyReviewer:
    """Independent review of tool outputs: a zero/incomplete result is a lead, not proof."""

    def review_dependencies(self, root: str | Path, report: Any) -> list[ConsistencyFinding]:
        root_path = Path(root).expanduser().resolve()
        data = _as_dict(report)
        total = int(data.get("total_dependencies") or 0)
        unresolved = list(data.get("unresolved_references") or [])
        includes = _requirements_includes(root_path)
        findings: list[ConsistencyFinding] = []
        if total == 0:
            if includes:
                findings.append(
                    ConsistencyFinding(
                        rule="dependency_zero_with_references",
                        severity="medium",
                        message=f"Dependency scan reported zero dependencies, but requirement files contain {len(includes)} nested reference(s).",
                        why_it_matters="A zero count from a scanner that did not inspect referenced files is not evidence of absence; the project may still depend on vulnerable or outdated packages.",
                        evidence=includes[:8],
                        recommended_action="Do not conclude the project has no dependencies. Follow the -r requirements references recursively, inspect the referenced files and installed environment independently, and rerun the dependency scan.",
                        result_state=ResultState.NOT_DETECTED.value,
                    )
                )
            elif data.get("manifests") or any(root_path.glob("requirements*.txt")) or (root_path / "requirements").is_dir():
                findings.append(
                    ConsistencyFinding(
                        rule="dependency_zero_unverified",
                        severity="medium",
                        message="Dependency inventory returned zero even though dependency manifest files exist.",
                        why_it_matters="An empty inventory can mean unsupported syntax or missed manifests; it is NOT_DETECTED evidence, not proof that no dependencies exist.",
                        evidence=[str(item) for item in (data.get("manifests") or [])[:8]] or ["requirements files present on disk"],
                        recommended_action="Inspect the manifest files and installed environment with native tools, reconcile declared and installed packages, and treat the zero count as unverified.",
                        result_state=ResultState.NOT_DETECTED.value,
                    )
                )
            else:
                findings.append(
                    ConsistencyFinding(
                        rule="dependency_no_manifest_observed",
                        severity="low",
                        message="No dependency manifest was observed by the built-in scanner.",
                        why_it_matters="This is NOT_DETECTED, not proof of zero dependencies; other ecosystems or build files may declare dependencies.",
                        evidence=["no supported manifest observed"],
                        recommended_action="Check for other package managers, lockfiles or vendored dependencies with native tools before concluding anything about dependencies.",
                        result_state=ResultState.NOT_DETECTED.value,
                    )
                )
        if unresolved:
            findings.append(
                ConsistencyFinding(
                    rule="dependency_unresolved_references",
                    severity="medium",
                    message=f"Dependency scan could not resolve {len(unresolved)} referenced requirement file(s).",
                    why_it_matters="Unresolved references leave part of the dependency inventory unknown; vulnerability status for that part cannot be claimed.",
                    evidence=[str(item) for item in unresolved[:8]],
                    recommended_action="Open the referenced files directly, confirm whether they exist on disk or in another branch/environment, and record the missing evidence explicitly.",
                    result_state=ResultState.INSUFFICIENT_EVIDENCE.value,
                )
            )
        return findings

    def review_tests(self, root: str | Path, report: Any) -> list[ConsistencyFinding]:
        data = _as_dict(report)
        analyzed = int(data.get("tests_analyzed") or 0)
        files = int(data.get("files_analyzed") or 0)
        if analyzed > 0:
            return []
        root_path = Path(root).expanduser().resolve()
        definitions = _count_test_definitions(root_path)
        if definitions > 0:
            return [
                ConsistencyFinding(
                    rule="test_quality_zero_tests_despite_definitions",
                    severity="medium",
                    message=f"Test-quality scanner analyzed {files} file(s) but counted zero tests, while {definitions} test definition(s) exist in classes or functions.",
                    why_it_matters="Zero analyzed tests cannot justify a perfect test-quality score; the tool likely missed class-based tests such as unittest methods.",
                    evidence=[f"tests_analyzed={analyzed}", f"independent_ast_test_definitions={definitions}"],
                    recommended_action="Use class-aware test discovery (including methods inside test classes), recount the tests and do not treat a zero-test result as perfect quality.",
                    result_state=ResultState.INSUFFICIENT_EVIDENCE.value,
                )
            ]
        if files > 0:
            return [
                ConsistencyFinding(
                    rule="test_quality_no_test_methods_found",
                    severity="low",
                    message="No test methods were discovered in the analyzed test files.",
                    why_it_matters="This is NOT_DETECTED, not proof that the project has no tests; test methods may live elsewhere or use another framework.",
                    evidence=[f"files_analyzed={files}", "independent_ast_test_definitions=0"],
                    recommended_action="Inspect test locations and frameworks directly; if no tests exist, report that gap rather than assigning a perfect test-quality score.",
                    result_state=ResultState.NOT_DETECTED.value,
                )
            ]
        return [
            ConsistencyFinding(
                rule="test_quality_not_executed",
                severity="low",
                message="No test files were analyzed by the test-quality tool.",
                why_it_matters="The tool did not execute or analyze tests; quality is unknown.",
                evidence=["files_analyzed=0", "tests_analyzed=0"],
                recommended_action="Run the project's tests or inspect test files directly before drawing conclusions about test quality.",
                result_state=ResultState.NOT_EXECUTED.value,
            )
        ]

    def review_deployment(self, root: str | Path, report: Any, *, settings_text: str | None = None) -> list[ConsistencyFinding]:
        root_path = Path(root).expanduser().resolve()
        data = _as_dict(report)
        items = data.get("items") or []
        if not items:
            return []
        if settings_text is None:
            settings_text = "\n".join(path.read_text(encoding="utf-8-sig", errors="replace") for path in _settings_files(root_path))
        findings: list[ConsistencyFinding] = []
        for item in items:
            if not isinstance(item, dict) or item.get("status") != "pass":
                continue
            item_id = str(item.get("id") or "")
            if item_id == "debug_off" and _env_debug_default_enabled(settings_text):
                findings.append(
                    ConsistencyFinding(
                        rule="deployment_debug_unverified",
                        severity="medium",
                        message="Deployment review marked debug_off as pass, but DEBUG is environment-driven with an enabled default and effective production configuration was not verified.",
                        why_it_matters="A code hook that can disable DEBUG is not evidence that production actually runs with DEBUG disabled; exposed debug pages leak internals.",
                        evidence=["settings.py reads DEBUG/DJANGO_DEBUG from the environment with an enabled default", "no effective production configuration evidence"],
                        recommended_action="Verify DEBUG=False against the actual production environment or supply effective configuration evidence; until then mark the deployment check unknown, not pass.",
                        result_state=ResultState.INSUFFICIENT_EVIDENCE.value,
                    )
                )
            if item_id == "secure_cookie" and "DJANGO_SECURE_COOKIES" in settings_text and "SESSION_COOKIE_SECURE" in settings_text:
                findings.append(
                    ConsistencyFinding(
                        rule="deployment_cookie_unverified",
                        severity="medium",
                        message="Deployment review marked secure_cookie as pass based on a conditional environment hook.",
                        why_it_matters="Secure cookie flags depend on DJANGO_SECURE_COOKIES at runtime; without observing the effective configuration, sessions may traverse HTTP.",
                        evidence=["SESSION_COOKIE_SECURE/CSRF_COOKIE_SECURE are conditional on DJANGO_SECURE_COOKIES", "no effective runtime evidence"],
                        recommended_action="Confirm SESSION_COOKIE_SECURE and CSRF_COOKIE_SECURE are enabled in the effective production environment, or mark the readiness item unknown until verified.",
                        result_state=ResultState.INSUFFICIENT_EVIDENCE.value,
                    )
                )
            if item_id == "allowed_hosts" and (
                re.search(r"ALLOWED_HOSTS\s*=\s*.*(?:os\.environ|os\.getenv)", settings_text)
                or re.search(r"ALLOWED_HOSTS\s*=\s*\[[^\]]{0,600}?(?:os\.environ|os\.getenv)", settings_text)
            ):
                findings.append(
                    ConsistencyFinding(
                        rule="deployment_allowed_hosts_unverified",
                        severity="low",
                        message="Deployment review marked allowed_hosts as pass, but the effective host list comes from the environment and was not observed.",
                        why_it_matters="A repository default is not proof of the production allow-list; a wrong value can enable host-header abuse or block legitimate traffic.",
                        evidence=["ALLOWED_HOSTS is environment-driven", "no effective production configuration evidence"],
                        recommended_action="Inspect the effective ALLOWED_HOSTS value in production and confirm it contains only real hostnames.",
                        result_state=ResultState.INSUFFICIENT_EVIDENCE.value,
                    )
                )
        return findings

    def review_performance(self, report: Any) -> list[ConsistencyFinding]:
        data = _as_dict(report)
        findings = data.get("findings") or []
        if not findings:
            return []
        non_runtime: list[str] = []
        archives: list[str] = []
        misclassified_find: list[str] = []
        for item in findings:
            if not isinstance(item, dict):
                continue
            rel = str(item.get("file") or "").replace("\\", "/")
            rule = str(item.get("rule") or "")
            evidence = " ".join(str(part) for part in (item.get("evidence") or []))
            if any(f"/{part}/" in f"/{rel}" for part in ("migrations", "tmp")) or rel.startswith(("tmp/", "migrations/")):
                non_runtime.append(f"{rule}:{rel}")
            if rule == "large_asset" and rel.lower().endswith((".zip", ".tar", ".gz", ".tgz", ".rar", ".7z")):
                archives.append(rel)
            if rule == "n_plus_one" and re.search(r"\.find\(", evidence) and not re.search(r"(?:objects|query|session|collection|db)\.find", evidence, re.IGNORECASE):
                misclassified_find.append(rel)
        out: list[ConsistencyFinding] = []
        if non_runtime:
            out.append(
                ConsistencyFinding(
                    rule="performance_nonruntime_target",
                    severity="low",
                    message=f"Performance report includes {len(non_runtime)} finding(s) in migrations or temporary helper files.",
                    why_it_matters="Migrations run once and temporary scripts are not runtime hotspots; these false positives bury real performance leads.",
                    evidence=sorted(set(non_runtime))[:8],
                    recommended_action="Exclude migrations and temporary folders from runtime N+1 analysis and re-run on production code paths.",
                    result_state=ResultState.INSUFFICIENT_EVIDENCE.value,
                )
            )
        if archives:
            out.append(
                ConsistencyFinding(
                    rule="performance_archive_not_web_asset",
                    severity="low",
                    message="Performance report treats a source archive as a static web asset.",
                    why_it_matters="Repository archives are not served page assets; classifying them as large assets misleads optimization priorities.",
                    evidence=archives[:8],
                    recommended_action="Exclude .zip/.tar archives from static asset checks and inspect only files served to browsers.",
                    result_state=ResultState.INSUFFICIENT_EVIDENCE.value,
                )
            )
        if misclassified_find:
            out.append(
                ConsistencyFinding(
                    rule="performance_string_find_misclassified",
                    severity="low",
                    message="Performance report classifies string .find() calls as N+1 database queries.",
                    why_it_matters="Not every .find() is a database lookup; false positives reduce trust in performance findings.",
                    evidence=sorted(set(misclassified_find))[:8],
                    recommended_action="Verify the receiver is a database/queryset API before reporting N+1; treat string searches as non-leads.",
                    result_state=ResultState.INSUFFICIENT_EVIDENCE.value,
                )
            )
        return out

    def review_language(self, architecture: Any, root: str | Path | None = None) -> list[ConsistencyFinding]:
        data = _as_dict(architecture)
        primary = str(data.get("primary_language") or "").lower()
        if primary not in {"binary", "unknown", "text"}:
            return []
        evidence: list[str] = [f"primary_language={primary}"]
        if root is not None:
            root_path = Path(root).expanduser().resolve()
            code_ext = {".py": "python", ".js": "javascript", ".ts": "typescript", ".tsx": "typescript", ".go": "go", ".rs": "rust", ".dart": "dart", ".php": "php", ".java": "java", ".kt": "kotlin", ".cs": "csharp", ".rb": "ruby", ".swift": "swift", ".c": "c", ".cpp": "cpp"}
            counts: dict[str, int] = {}
            for path in root_path.rglob("*"):
                if not path.is_file() or path.suffix.lower() not in code_ext:
                    continue
                parts = set(path.relative_to(root_path).parts)
                if parts & {".git", ".neuroforge", ".venv", "venv", "node_modules", "vendor", "__pycache__"}:
                    continue
                language = code_ext[path.suffix.lower()]
                counts[language] = counts.get(language, 0) + 1
            if counts:
                top = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:4]
                evidence += [f"{lang}={count}" for lang, count in top]
            else:
                return []
        else:
            return []
        if len(evidence) <= 1:
            return []
        return [
            ConsistencyFinding(
                rule="language_misclassified",
                severity="medium",
                message=f"Architecture detector reported primary language '{primary}' even though real source files exist.",
                why_it_matters="Binary/asset files must not outvote source code; misclassification weakens stack detection, maturity and language-specific guidance.",
                evidence=evidence,
                recommended_action="Exclude binary and asset files from primary-language voting, prefer weighted source-code counts, and re-run architecture detection.",
                result_state=ResultState.INSUFFICIENT_EVIDENCE.value,
            )
        ]

    def review_generated_artifacts(self, root: str | Path, generated_paths: list[str] | None = None) -> list[ConsistencyFinding]:
        root_path = Path(root).expanduser().resolve()
        risky: list[str] = []
        for rel in generated_paths or []:
            path = (root_path / rel).resolve()
            try:
                contained = path.is_relative_to(root_path)
            except AttributeError:  # Python 3.8 fallback; project requires 3.11+
                contained = str(path).startswith(str(root_path) + os.sep)
            if not contained or path.suffix.lower() != ".py" or not path.is_file():
                continue
            if ".neuroforge" not in path.parts:
                continue
            try:
                head = "\n".join(path.read_text(encoding="utf-8-sig", errors="replace").splitlines()[:5])
            except OSError:
                continue
            if "# ruff: noqa" not in head:
                risky.append(rel)
        if not risky:
            return []
        return [
            ConsistencyFinding(
                rule="generated_artifact_lint_risk",
                severity="medium",
                message=f"{len(risky)} generated Python state file(s) lack lint suppression and may break project lint.",
                why_it_matters="Read-only inspection must not create generated configuration or adapter files that turn a project's linter red.",
                evidence=risky[:8],
                recommended_action="Do not install generated adapters during report-only work; keep generated state files out of source lint scope and include a file-level lint suppression in generated adapters.",
                result_state=ResultState.INSUFFICIENT_EVIDENCE.value,
            )
        ]

    def review_all(self, root: str | Path, **reports: Any) -> list[ConsistencyFinding]:
        root_path = Path(root).expanduser().resolve()
        findings: list[ConsistencyFinding] = []
        if reports.get("dependency_report") is not None:
            findings.extend(self.review_dependencies(root_path, reports["dependency_report"]))
        if reports.get("test_quality") is not None:
            findings.extend(self.review_tests(root_path, reports["test_quality"]))
        if reports.get("deployment") is not None:
            findings.extend(self.review_deployment(root_path, reports["deployment"]))
        if reports.get("performance") is not None:
            findings.extend(self.review_performance(reports["performance"]))
        if reports.get("architecture") is not None:
            findings.extend(self.review_language(reports["architecture"], root_path))
        if reports.get("generated_paths") is not None:
            findings.extend(self.review_generated_artifacts(root_path, list(reports["generated_paths"])))
        return findings


__all__ = [
    "RESULT_CONSISTENCY_AND_COVERAGE_REVIEW",
    "ConsistencyFinding",
    "ResultConsistencyReviewer",
    "ResultState",
]
