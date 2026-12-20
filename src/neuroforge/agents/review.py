"""Independent evidence-based review of actual working-tree changes."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import Blueprint, Evidence, Finding, TestStatus
from ..core.permissions import PermissionManager
from ..core.policy import BestFirstPolicy
from ..testing.security import SecurityScanner


@dataclass
class ReviewResult:
    verdict: str  # approved | changes_requested | blocked
    summary: str
    checks: list[dict[str, Any]] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)
    reviewed_diff_chars: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "summary": self.summary,
            "checks": self.checks,
            "findings": [f.to_dict() for f in self.findings],
            "changed_files": self.changed_files,
            "reviewed_diff_chars": self.reviewed_diff_chars,
        }

    def to_markdown(self) -> str:
        lines = ["# Independent Review", "", f"**Verdict:** `{self.verdict}` — {self.summary}", "", "## Checks", "| Check | Result | Detail |", "|---|---|---|"]
        for check in self.checks:
            lines.append(f"| {check['name']} | {check['status']} | {str(check['detail']).replace('|', '/')} |")
        if self.findings:
            lines += ["", "## Findings", "| Severity | Blocking | Category | Finding | Location |", "|---|---|---|---|---|"]
            for f in self.findings:
                location = f"`{f.file}:{f.line}`" if f.file else "—"
                lines.append(f"| {f.severity} | {'yes' if f.blocks_completion else 'no'} | {f.category} | {f.title} | {location} |")
        else:
            lines += ["", "No findings from these deterministic checks. This is not proof that no defect exists."]
        return "\n".join(lines) + "\n"


class IndependentReviewer:
    """Runs concrete checks on the working tree; does not trust implementer claims."""

    def __init__(self, root: str | Path, *, scanner: SecurityScanner | None = None) -> None:
        self.root = Path(root).expanduser().resolve()
        self.scanner = scanner or SecurityScanner()
        self.policy = BestFirstPolicy()

    # ------------------------------------------------------------------ git helpers
    def _git(self, *args: str) -> str:
        try:
            completed = subprocess.run(
                ["git", *args], cwd=str(self.root), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30
            )
            return completed.stdout if completed.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    def working_tree_changes(self) -> list[str]:
        """Changed and untracked files relative to HEAD (or all staged in an unborn repo)."""
        status = self._git("status", "--porcelain")
        files: list[str] = []
        for line in status.splitlines():
            if len(line) < 4:
                continue
            path = line[3:].strip()
            if " -> " in path:
                path = path.split(" -> ", 1)[1]
            path = path.strip('"').replace("\\", "/")
            if path:
                files.append(path)
        return sorted(dict.fromkeys(files))

    def diff_unified(self, files: list[str] | None = None) -> str:
        args = ["diff", "--unified=0", "--no-color"]
        if files:
            args += ["--", *files]
        diff = self._git(*args)
        # Untracked files do not appear in `git diff`; include them as additions.
        for rel in files or []:
            if rel in self._untracked():
                target = self.root / rel
                try:
                    text = target.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                diff += f"\n--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1,{len(text.splitlines())} @@\n" + "\n".join("+" + line for line in text.splitlines()) + "\n"
        return diff

    def _untracked(self) -> set[str]:
        out = self._git("ls-files", "--others", "--exclude-standard")
        return {line.strip() for line in out.splitlines() if line.strip()}

    def _file_exists(self, rel: str) -> bool:
        return (self.root / rel).is_file()

    # ------------------------------------------------------------------ review
    def review(
        self,
        *,
        request: str = "",
        blueprint: Blueprint | None = None,
        changed_files: list[str] | None = None,
        evidence: list[Evidence] | None = None,
        findings: list[Finding] | None = None,
        permissions: PermissionManager | None = None,
        require_tests: bool = True,
    ) -> ReviewResult:
        if permissions is not None:
            permissions.require("read.project", str(self.root))
        evidence_list = list(evidence or [])
        all_findings: list[Finding] = list(findings or [])
        existing_keys = {(f.category, f.file, f.line, f.title) for f in all_findings}
        checks: list[dict[str, Any]] = []
        changed = [f.replace("\\", "/") for f in (changed_files if changed_files is not None else self.working_tree_changes())]
        existing_changed = [f for f in changed if self._file_exists(f)]
        code_changed = [f for f in existing_changed if Path(f).suffix.lower() not in {".md", ".txt", ".rst"} and not f.startswith("docs/")]
        diff = self.diff_unified(changed) if changed else ""

        # 1. Scope against blueprint
        if not changed:
            checks.append({"name": "scope", "status": "pass", "detail": "no working-tree changes found to review"})
        elif blueprint and blueprint.affected_files:
            allowed = set(blueprint.affected_files)
            unexpected = sorted(f for f in changed if f not in allowed and not (f.startswith("tests/") or "/tests/" in f or "test_" in Path(f).name))
            if unexpected:
                all_findings.append(
                    Finding(
                        title="Changed files outside the blueprint's declared scope",
                        severity="medium",
                        category="scope",
                        message="Review whether these changes are necessary; update the blueprint if they are.",
                        evidence=unexpected[:12],
                        blocks_completion=False,
                    )
                )
                checks.append({"name": "scope", "status": "warning", "detail": f"{len(unexpected)} file(s) outside affected_files: {', '.join(unexpected[:4])}"})
            else:
                checks.append({"name": "scope", "status": "pass", "detail": f"{len(changed)} changed file(s) within declared scope/tests"})
        else:
            checks.append({"name": "scope", "status": "manual", "detail": "no blueprint scope supplied; compare diff to the request manually"})

        # 2. Protected files / must_not_touch
        protected_hits: list[str] = []
        if blueprint:
            protected_hits += [f for f in changed if f in blueprint.must_not_touch or any(f == n or f.endswith("/" + n.lstrip("*/")) for n in blueprint.must_not_touch)]
        protected_hits += [f for f in changed if Path(f).name.startswith(".env") and not Path(f).name.endswith((".example", ".sample"))]
        protected_hits = sorted(set(protected_hits))
        for rel in protected_hits:
            all_findings.append(
                Finding(
                    title="Protected file was modified or created",
                    severity="high" if Path(rel).name.startswith(".env") else "high",
                    category="protected",
                    message="Protected/env files must not be part of the change set; remove them and rotate exposed secrets.",
                    file=rel,
                    blocks_completion=True,
                )
            )
        checks.append({"name": "protected_files", "status": "fail" if protected_hits else "pass", "detail": ", ".join(protected_hits) or "no protected file touched"})

        # 3. Deferral language in added lines / untracked files
        deferral_hits = [hit for hit in self.policy.scan_added_lines(diff) if hit.severity == "high"]
        for hit in deferral_hits[:10]:
            all_findings.append(
                Finding(
                    title=f"Deferred-quality language in changes ({hit.label})",
                    severity="high",
                    category="deferral",
                    message="Best-First policy: do not ship a known-inferior solution and promise improvements later.",
                    evidence=[f"line {hit.line}: {hit.text}"],
                    blocks_completion=True,
                )
            )
        checks.append({"name": "anti_deferral", "status": "fail" if deferral_hits else "pass", "detail": f"{len(deferral_hits)} high-signal deferral phrase(s) in added lines"})

        # 4. Security scan of changed files
        if existing_changed:
            scan_findings = self.scanner.scan_files(self.root, paths=existing_changed)
            for finding in scan_findings:
                key = (finding.category, finding.file, finding.line, finding.title)
                if key not in existing_keys:
                    existing_keys.add(key)
                    all_findings.append(finding)
        blocking_security = [f for f in all_findings if f.category in {"secret", "static-security", "protected"} and f.severity in {"critical", "high"}]
        checks.append({"name": "security_scan", "status": "fail" if blocking_security else "pass", "detail": f"{len(blocking_security)} high/critical secret/static finding(s) in reviewed changes" if blocking_security else "no high/critical secret or static findings in reviewed files"})

        # 5. Test evidence
        test_like = [
            ev for ev in evidence_list
            if ev.kind in {"command", "db", "api", "browser", "e2e"} and ev.details.get("role") != "lint" and not ev.name.lower().startswith("lint:")
        ]
        passed_tests = [ev for ev in test_like if ev.status == TestStatus.PASSED]
        failed_tests = [ev for ev in test_like if ev.status == TestStatus.FAILED]
        if failed_tests:
            all_findings.append(
                Finding(
                    title="Executed verification evidence contains failures",
                    severity="high",
                    category="verification",
                    message="Fix failing checks and rerun before completion can be approved.",
                    evidence=[f"{ev.name}: {ev.actual}" for ev in failed_tests[:8]],
                    blocks_completion=True,
                )
            )
        if code_changed and require_tests and not passed_tests:
            all_findings.append(
                Finding(
                    title="No passed test evidence for modified code",
                    severity="high",
                    category="verification",
                    message="Run the real tests (and DB/browser checks where relevant) and attach evidence before declaring completion.",
                    evidence=[f"changed: {', '.join(code_changed[:8])}"],
                    blocks_completion=True,
                )
            )
        if not code_changed:
            test_status = "pass" if not failed_tests else "fail"
            test_detail = "no code files changed; tests not required" if not failed_tests else "evidence contains failed checks"
        elif passed_tests and not failed_tests:
            test_status, test_detail = "pass", f"{len(passed_tests)} passed evidence item(s)"
        else:
            test_status, test_detail = "fail", f"passed={len(passed_tests)}, failed={len(failed_tests)}"
        checks.append({"name": "test_evidence", "status": test_status, "detail": test_detail})

        # 6. Pattern-based anti-shortcut checks on diff
        diff_lower = diff.lower()
        shortcut_terms = [term for term in ("pragma: no cover", "type: ignore", "eslint-disable", "@ts-ignore", "skipif(true)", "xfail") if term in diff_lower]
        if shortcut_terms and code_changed and not passed_tests:
            checks.append({"name": "shortcut_markers", "status": "warning", "detail": f"suppression markers in changed lines: {', '.join(shortcut_terms)}"})
        else:
            checks.append({"name": "shortcut_markers", "status": "pass", "detail": "no unverified suppressions flagged"})

        # Deduplicate & compute verdict
        seen_final: set[tuple[str, str, int | None, str]] = set()
        unique: list[Finding] = []
        for finding in all_findings:
            key = (finding.category, finding.file or "", finding.line, finding.title)
            if key not in seen_final:
                seen_final.add(key)
                unique.append(finding)
        blockers = [f for f in unique if f.blocks_completion or f.severity in {"critical", "high"}]
        if blockers:
            verdict, summary = "blocked", f"{len(blockers)} blocking finding(s) must be resolved before completion"
        elif any(f.severity == "medium" for f in unique):
            verdict, summary = "changes_requested", "non-blocking findings need review or a recorded rationale"
        else:
            verdict, summary = "approved", "no blocking findings from deterministic review; human judgement still applies to product fit"
        return ReviewResult(verdict=verdict, summary=summary, checks=checks, findings=unique, changed_files=changed, reviewed_diff_chars=len(diff))
