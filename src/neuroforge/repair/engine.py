"""Transactional repair lifecycle: snapshot -> apply -> validate -> review -> keep/rollback."""

from __future__ import annotations

import ast
import difflib
import fnmatch
import hashlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import Evidence, Finding, RiskLevel, TestStatus, new_id
from ..core.permissions import PermissionManager
from ..debugging import RootCauseEngine
from ..identity.policy import DecisionPolicy
from ..testing.runner import CommandTestRunner
from ..testing.security import SecretScanner
from ..universal.discovery import discover_inventory
from .models import FileChange, RepairCandidate, RepairContext, RepairRequest
from .providers import RepairProvider
from .strategies import LegacyProviderStrategy, RepairStrategy, default_repair_strategies


@dataclass
class RepairAttempt:
    candidate_id: str
    title: str
    applied: bool
    static_checks: list[dict[str, Any]] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)
    review: dict[str, Any] | None = None
    rolled_back: bool = False
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RepairResult:
    status: str  # repaired | proposed | no_candidate | unsupported | requires_approval | rejected_by_policy | validation_failed | blocked
    summary: str
    request: RepairRequest
    candidate: dict[str, Any] | None = None
    alternatives: list[dict[str, Any]] = field(default_factory=list)
    attempts: list[RepairAttempt] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    review: dict[str, Any] | None = None
    rollback_restored: bool | None = None
    policy: dict[str, Any] | None = None
    investigation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "summary": self.summary,
            "request": self.request.to_dict(),
            "candidate": self.candidate,
            "alternatives": self.alternatives,
            "attempts": [a.to_dict() for a in self.attempts],
            "changed_files": self.changed_files,
            "evidence": self.evidence,
            "review": self.review,
            "rollback_restored": self.rollback_restored,
            "policy": self.policy,
            "investigation": self.investigation,
        }


def review_repair_diff(before: dict[str, bytes], after: dict[str, bytes], *, request: RepairRequest, allowed_files: set[str]) -> dict[str, Any]:
    """Independent deterministic review of actual repair bytes (not provider claims)."""
    checks: list[dict[str, Any]] = []
    findings: list[Finding] = []
    changed = sorted(path for path in after if before.get(path) != after.get(path))
    unexpected = sorted(set(changed) - allowed_files)
    checks.append({"name": "scope", "status": "fail" if unexpected else "pass", "detail": ", ".join(unexpected) if unexpected else "only declared operation targets changed"})
    if unexpected:
        findings.append(Finding("Repair changed undeclared files", "critical", "repair_scope", "Every change must be declared by the selected repair candidate.", file=unexpected[0], blocks_completion=True))
    diff_chunks: list[str] = []
    added_text: list[str] = []
    removed_tests: list[str] = []
    for path in changed:
        old = before.get(path, b"").decode("utf-8", errors="replace").splitlines(keepends=True)
        new = after.get(path, b"").decode("utf-8", errors="replace").splitlines(keepends=True)
        chunks = list(difflib.unified_diff(old, new, fromfile=f"a/{path}", tofile=f"b/{path}", n=2))
        diff_chunks.extend(chunks)
        for line in chunks:
            if line.startswith("+") and not line.startswith("+++"):
                added_text.append(line[1:])
            if line.startswith("-") and not line.startswith("---") and ("assert " in line or "assert(" in line or "expect(" in line):
                removed_tests.append(f"{path}: {line[1:].strip()[:120]}")
    diff_text = "".join(diff_chunks)
    # Shortcut markers in added lines are rejected for autonomous repairs.
    shortcut_hits: list[str] = []
    for line in added_text:
        lowered = line.lower()
        for marker in ("noqa", "type: ignore", "eslint-disable", "@ts-ignore", "pragma: no cover", "skipif(true)", "xfail", "# nosec"):
            if marker in lowered:
                shortcut_hits.append(line.strip()[:140])
    checks.append({"name": "anti_shortcut", "status": "fail" if shortcut_hits else "pass", "detail": "; ".join(shortcut_hits[:4]) if shortcut_hits else "no suppression/shortcut markers added"})
    for hit in shortcut_hits[:4]:
        findings.append(Finding("Suppression marker introduced by repair", "high", "repair_shortcut", hit, blocks_completion=True))
    checks.append({"name": "assertion_integrity", "status": "fail" if removed_tests else "pass", "detail": "; ".join(removed_tests[:4]) if removed_tests else "no assertions removed"})
    for hit in removed_tests[:4]:
        findings.append(Finding("Assertion removed by repair", "high", "repair_assertion", hit, blocks_completion=True))
    secret_findings: list[Finding] = []
    scanner = SecretScanner()
    for path in changed:
        new_text = after[path].decode("utf-8", errors="replace")
        added = "\n".join(line for line in new_text.splitlines() if any(line in added_text for _ in [0])) if added_text else ""
        # Scan only added lines to avoid blaming pre-existing content.
        for index, line in enumerate(added_text, start=1):
            for result in scanner.scan_text(line, f"{path}#added-{index}"):
                if result.category in {"secret", "secret.private-key"}:
                    secret_findings.append(result)
        _ = added
    checks.append({"name": "added_secrets", "status": "fail" if secret_findings else "pass", "detail": f"{len(secret_findings)} secret-like added line(s)" if secret_findings else "no secrets detected in added lines"})
    for finding in secret_findings[:4]:
        finding.blocks_completion = True
        finding.severity = "critical"
        findings.append(finding)
    blocking = [f for f in findings if f.blocks_completion]
    verdict = "blocked" if blocking else "approved"
    return {"verdict": verdict, "findings": [f.to_dict() for f in findings], "checks": checks, "changed_files": changed, "diff_preview": diff_text[:6000], "diff_chars": len(diff_text)}


def _matches_protected(rel: str, patterns: list[str]) -> bool:
    path = Path(rel)
    name = path.name
    parts = {part.lower() for part in path.parts}
    if ".git" in parts or ".neuroforge" in parts:
        return True
    if name.startswith(".env") and not name.endswith((".example", ".sample")):
        return True
    if "migrations" in parts and name.endswith(".py") and name[:1].isdigit():
        return True
    for pattern in patterns:
        pat = pattern.replace("\\", "/").lstrip("./")
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(rel, pat.replace("**/", "")):
            return True
    return False


class RepairEngine:
    def __init__(
        self,
        project_root: str | Path,
        *,
        providers: list[RepairProvider] | None = None,
        strategies: list[RepairStrategy] | None = None,
        runner: CommandTestRunner | None = None,
        permissions: PermissionManager | None = None,
        state_dir: str | Path | None = None,
        max_attempts: int = 3,
        protected_patterns: list[str] | None = None,
    ) -> None:
        self.root = Path(project_root).expanduser().resolve()
        if not self.root.is_dir():
            raise FileNotFoundError(f"project root does not exist: {self.root}")
        if strategies is not None:
            self.providers = list(strategies)
        elif providers is not None:
            self.providers = [item if isinstance(item, RepairStrategy) else LegacyProviderStrategy(item) for item in providers]
        else:
            self.providers = default_repair_strategies()
        self.runner = runner or CommandTestRunner(default_timeout=300)
        self.permissions = permissions or PermissionManager(allow_local_writes=True)
        self.state_dir = Path(state_dir) if state_dir else self.root / ".neuroforge"
        self.backups_dir = self.state_dir / "repair_backups"
        self.max_attempts = max(1, max_attempts)
        # Policy and trusted configuration are never silently editable by a repair.
        default_protected = [
            ".env", ".env.*", "**/*.pem", "**/*.key", "**/migrations/0*.py",
            "src/neuroforge/core/permissions.py", "src/neuroforge/identity/policy.py",
            "src/neuroforge/core/modes.py", ".neuroforge/config.json",
        ]
        self.protected_patterns = list(dict.fromkeys([*default_protected, *(protected_patterns or [])]))

    def _prepare_context(self, request: RepairRequest) -> RepairContext:
        targets = list(dict.fromkeys([d.file for d in request.diagnostics if d.file] + [f for f in request.target_files if f]))
        metadata = dict(request.metadata)
        if not targets and request.category in {"encoding", "bom"}:
            try:
                inventory = discover_inventory(self.root)
                # The provider performs the bounded BOM scan itself when target_files is empty.
                metadata.setdefault("inventory_languages", [lang.language for lang in inventory.languages])
            except Exception:
                pass
        return RepairContext(root=str(self.root), target_files=targets, diagnostics=list(request.diagnostics), metadata=metadata)

    def propose(self, request: RepairRequest) -> list[RepairCandidate]:
        self.permissions.require("read.project", str(self.root))
        context = self._prepare_context(request)
        candidates: list[RepairCandidate] = []
        for provider in self.providers:
            try:
                # Providers only see defects in the categories they explicitly own.
                if provider.categories and request.category not in provider.categories:
                    continue
                candidates.extend(provider.propose(request, context))
            except Exception:
                # One broken provider must not hide safe proposals from others.
                continue
        # Deduplicate by content effect + path.
        unique: dict[tuple[Any, ...], RepairCandidate] = {}
        for candidate in candidates:
            key = (candidate.id, tuple((op.path, hashlib.sha256(op.new_content.encode("utf-8")).hexdigest()) for op in candidate.operations))
            unique.setdefault(key, candidate)
        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        return sorted(unique.values(), key=lambda c: (c.requires_approval, -c.confidence, risk_order.get(c.risk, 4), c.id))

    def _validate_paths(self, candidate: RepairCandidate, request: RepairRequest) -> list[str]:
        errors: list[str] = []
        patterns = [*self.protected_patterns, *request.protected_files]
        if not candidate.operations:
            errors.append("candidate has no file operations")
        for op in candidate.operations:
            rel = op.path.replace("\\", "/")
            try:
                target = (self.root / rel).resolve()
                target.relative_to(self.root)
            except (ValueError, OSError):
                errors.append(f"path leaves project root: {rel}")
                continue
            if _matches_protected(rel, patterns):
                errors.append(f"protected path cannot be modified: {rel}")
                continue
            if target.is_symlink():
                errors.append(f"symlink target refused: {rel}")
                continue
            if not target.is_file():
                errors.append(f"target file does not exist or is not a regular file: {rel}")
                continue
        return errors

    def _apply(self, operations: list[FileChange]) -> dict[str, bytes]:
        for op in operations:
            target = (self.root / op.path).resolve()
            target.relative_to(self.root)
            data = op.new_content.encode(op.encoding)
            # Preserve original POSIX-ish path key normalized.
            mode = target.stat().st_mode if target.exists() else 0o644
            fd, temp_name = tempfile.mkstemp(prefix=".nf-repair-", dir=str(target.parent))
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp_name, target)
                try:
                    os.chmod(target, mode)
                except OSError:
                    pass
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
        return {op.path.replace("\\", "/"): (self.root / op.path).read_bytes() for op in operations}

    def _restore(self, snapshot: dict[str, bytes]) -> bool:
        ok = True
        for rel, data in snapshot.items():
            try:
                target = self.root / rel
                target.write_bytes(data)
            except OSError:
                ok = False
        return ok

    def _static_checks(self, after: dict[str, bytes]) -> list[dict[str, Any]]:
        checks: list[dict[str, Any]] = []
        for rel, data in after.items():
            suffix = Path(rel).suffix.lower()
            if suffix == ".py":
                try:
                    ast.parse(data.decode("utf-8"))
                    checks.append({"name": f"static: Python AST parse {rel}", "status": "passed", "detail": "valid UTF-8 Python syntax"})
                except (SyntaxError, UnicodeDecodeError) as exc:
                    checks.append({"name": f"static: Python AST parse {rel}", "status": "failed", "detail": f"{type(exc).__name__}: {exc}"})
            elif suffix == ".json":
                try:
                    json.loads(data.decode("utf-8"))
                    checks.append({"name": f"static: JSON parse {rel}", "status": "passed", "detail": "valid UTF-8 JSON"})
                except (ValueError, UnicodeDecodeError) as exc:
                    checks.append({"name": f"static: JSON parse {rel}", "status": "failed", "detail": f"{type(exc).__name__}: {exc}"})
            elif data.startswith(b"\xef\xbb\xbf"):
                checks.append({"name": f"static: no BOM {rel}", "status": "failed", "detail": "UTF-8 BOM still present"})
            else:
                try:
                    data.decode("utf-8")
                    checks.append({"name": f"static: UTF-8 decode {rel}", "status": "passed", "detail": "valid UTF-8 without BOM"})
                except UnicodeDecodeError as exc:
                    checks.append({"name": f"static: UTF-8 decode {rel}", "status": "failed", "detail": str(exc)})
        return checks

    def _normalize_commands(self, checks: str | list[str] | list[list[str]] | None) -> list[str | list[str]]:
        if not checks:
            return []
        if isinstance(checks, str):
            return [checks]
        return list(checks)

    def _run_commands(self, commands: list[str | list[str]], *, role: str) -> tuple[list[Evidence], bool]:
        results: list[Evidence] = []
        for command in commands:
            ev = self.runner.run(command, cwd=self.root, name=f"repair {role}: " + " ".join((command if isinstance(command, list) else [str(command)])[:4]))
            ev.details["role"] = role
            results.append(ev)
            if ev.status != TestStatus.PASSED:
                return results, False
        return results, True

    def repair(
        self,
        request: RepairRequest,
        *,
        targeted_checks: str | list[str] | list[list[str]] | None = None,
        broader_checks: str | list[str] | list[list[str]] | None = None,
        apply: bool = True,
        max_attempts: int | None = None,
    ) -> RepairResult:
        policy = DecisionPolicy.evaluate_proposal(request.description)
        investigation_engine = RootCauseEngine(self.root, state_dir=self.state_dir, runner=self.runner)
        investigation = investigation_engine.investigate(
            request.defect_id or new_id("defect"),
            request.description,
            diagnostics=request.diagnostics,
            target_files=request.target_files,
            output_excerpt=str(request.metadata.get("output_excerpt") or request.output_excerpt),
            logs=request.metadata.get("logs"),
            reproduction_command=request.metadata.get("reproduction_command"),
            metadata=dict(request.metadata),
        )
        investigation_dict = investigation.to_dict()
        if policy.outcome == "reject":
            return RepairResult("rejected_by_policy", policy.summary, request, policy=policy.to_dict(), investigation=investigation_dict)
        if policy.outcome == "approval_required":
            return RepairResult("requires_approval", policy.summary, request, policy=policy.to_dict(), investigation=investigation_dict)
        proposals = self.propose(request)
        if not proposals:
            return RepairResult("unsupported", "No safe, context-aware repair strategy can handle this defect; no changes were made.", request, policy=policy.to_dict(), investigation=investigation_dict)
        if not apply:
            top = proposals[0]
            return RepairResult(
                "proposed" if not top.requires_approval else "requires_approval",
                f"Proposed {top.title}; nothing was modified.",
                request,
                candidate=top.to_dict(),
                alternatives=[p.to_dict() for p in proposals[1:]],
                policy=policy.to_dict(),
                investigation=investigation_dict,
            )
        self.permissions.require("write.source", str(self.root))
        attempts: list[RepairAttempt] = []
        total_limit = max(1, min(max_attempts or self.max_attempts, 10))
        for candidate in proposals:
            if len(attempts) >= total_limit:
                break
            if candidate.requires_approval or candidate.risk in {RiskLevel.HIGH.value, RiskLevel.CRITICAL.value}:
                attempts.append(RepairAttempt(candidate.id, candidate.title, applied=False, error="requires explicit approval"))
                continue
            attempt = RepairAttempt(candidate.id, candidate.title, applied=False)
            path_errors = self._validate_paths(candidate, request)
            if path_errors:
                attempt.error = "; ".join(path_errors)
                attempts.append(attempt)
                continue
            snapshot = {op.path.replace("\\", "/"): (self.root / op.path).read_bytes() for op in candidate.operations}
            backup_dir = self.backups_dir / new_id("attempt")
            try:
                for rel, data in snapshot.items():
                    # Non-source suffix keeps backups invisible to native linters/test collectors.
                    bak = backup_dir / (rel + ".nfbackup")
                    bak.parent.mkdir(parents=True, exist_ok=True)
                    bak.write_bytes(data)
            except OSError:
                pass
            selected = candidate
            after: dict[str, bytes] = {}
            try:
                after = self._apply(selected.operations)
                attempt.applied = True
            except Exception as exc:
                attempt.error = f"apply failed: {type(exc).__name__}: {exc}"
                self._restore(snapshot)
                attempt.rolled_back = True
                attempts.append(attempt)
                continue
            # Static checks
            static = self._static_checks(after)
            attempt.static_checks = static
            static_ok = all(item["status"] == "passed" for item in static)
            target_cmds = self._normalize_commands(targeted_checks)
            broad_cmds = self._normalize_commands(broader_checks)
            all_evidence: list[Evidence] = []
            commands_ok = True
            if static_ok:
                if selected.requires_verification_commands and not target_cmds and not broad_cmds:
                    commands_ok = False
                    attempt.error = "provider requires verification commands for compatibility; none were supplied"
                else:
                    if target_cmds:
                        evs, commands_ok = self._run_commands(target_cmds, role="targeted")
                        all_evidence.extend(evs)
                    if commands_ok and broad_cmds:
                        evs, commands_ok = self._run_commands(broad_cmds, role="tests")
                        all_evidence.extend(evs)
            attempt.checks = [ev.to_dict() for ev in all_evidence]
            before_for_review = dict(snapshot)
            review = review_repair_diff(before_for_review, after, request=request, allowed_files=set(snapshot))
            attempt.review = review
            passed = static_ok and commands_ok and review["verdict"] == "approved"
            if passed:
                attempts.append(attempt)
                changed = sorted(rel for rel in after if snapshot.get(rel) != after[rel])
                evidence = [item for item in static if True] + [ev.to_dict() for ev in all_evidence]
                confirmed = investigation_engine.confirm(
                    investigation,
                    validation_evidence=[ev.actual for ev in all_evidence] + ["independent diff review approved"],
                    passed=True,
                )
                return RepairResult(
                    "repaired",
                    f"Applied: {selected.title}. {len(changed)} file(s) changed; validation and independent diff review approved.",
                    request,
                    candidate=selected.to_dict(),
                    alternatives=[p.to_dict() for p in proposals if p.id != selected.id],
                    attempts=attempts,
                    changed_files=changed,
                    evidence=evidence,
                    review=review,
                    policy=policy.to_dict(),
                    investigation=confirmed.to_dict(),
                )
            # Roll back on any failed static/command/review.
            restored = self._restore(snapshot)
            attempt.rolled_back = True
            if not attempt.error:
                failed_static = [item["name"] for item in static if item["status"] != "passed"]
                failed_cmds = [ev.name for ev in all_evidence if ev.status != TestStatus.PASSED]
                reasons = failed_static + failed_cmds + ([] if review["verdict"] == "approved" else [f"review={review['verdict']}"])
                attempt.error = "; ".join(reasons) or "validation did not pass"
            attempt.review = {**review, "rollback_restored": restored}
            attempts.append(attempt)
        all_rolled_back = all(a.rolled_back for a in attempts if a.applied)
        status = "validation_failed" if any(a.applied for a in attempts) else ("requires_approval" if proposals and all(p.requires_approval for p in proposals) else "blocked")
        summary = "All candidates failed validation or review and were rolled back." if any(a.applied for a in attempts) else "No candidate could be safely applied; review the attempt errors."
        return RepairResult(status, summary, request, candidate=None, alternatives=[p.to_dict() for p in proposals], attempts=attempts, rollback_restored=all_rolled_back if attempts else None, policy=policy.to_dict(), investigation=investigation.to_dict())


__all__ = ["RepairAttempt", "RepairEngine", "RepairResult", "review_repair_diff"]
