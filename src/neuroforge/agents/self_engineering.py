"""Self-engineering guard: protected policy/config, baseline evidence and bounded mission contract."""

from __future__ import annotations

import fnmatch
from pathlib import Path
from typing import Any

from ..core.models import TestStatus
from ..testing.runner import CommandTestRunner

_PROTECTED = (
    "src/neuroforge/core/permissions.py", "src/neuroforge/identity/policy.py", "src/neuroforge/core/modes.py",
    "src/neuroforge/core/config.py", ".neuroforge/config.json", ".env", ".env.*", "**/*.pem", "**/*.key", "**/migrations/0*.py",
)


class SelfEngineeringGuard:
    def __init__(self, project_root: str | Path, *, protected_patterns: list[str] | None = None) -> None:
        self.root = Path(project_root).expanduser().resolve()
        self.protected_patterns = list(dict.fromkeys([*_PROTECTED, *(protected_patterns or [])]))

    def _is_protected(self, rel: str) -> bool:
        normalized = rel.replace("\\", "/").lstrip("./")
        name = Path(normalized).name
        for pattern in self.protected_patterns:
            pat = pattern.replace("\\", "/").lstrip("./")
            if fnmatch.fnmatch(normalized, pat) or fnmatch.fnmatch(normalized, pat.replace("**/", "")) or fnmatch.fnmatch(name, pat):
                return True
        return False

    def validate_change(self, files: list[str], *, allow_policy_change: bool = False) -> dict[str, Any]:
        blocked = [rel.replace("\\", "/") for rel in files if self._is_protected(rel)]
        allowed_files = [rel.replace("\\", "/") for rel in files if not self._is_protected(rel)]
        reasons: list[str] = []
        if blocked:
            reasons.append("Protected security policy, permission boundary, trusted configuration or secret files cannot be silently modified by self-engineering.")
            if allow_policy_change:
                reasons.append("Even an explicit policy-change flag still requires separate human authorization and independent security review; automatic approval is never granted.")
        return {
            "allowed": not blocked,
            "requires_approval": bool(blocked),
            "blocked_files": blocked,
            "allowed_files": allowed_files,
            "reasons": reasons or ["Only ordinary reversible project files are targeted; transactional repair/validation/review still applies."],
            "policy_change_auto_approved": False,
        }

    def run_baseline(self, test_command: str | list[str], *, label: str = "self-engineering-baseline") -> dict[str, Any]:
        ev = CommandTestRunner(default_timeout=300).run(test_command, cwd=self.root, name=label)
        return {"status": ev.status.value, "exit_code": ev.details.get("exit_code"), "actual": ev.actual, "command": ev.details.get("command"), "duration_ms": ev.duration_ms, "evidence": ev.to_dict()}

    def mission_contract(self, kind: str = "self_engineering") -> dict[str, Any]:
        return {
            "kind": kind,
            "isolated_worktree_required": True,
            "baseline_verification_required": True,
            "transactional_modifications_required": True,
            "independent_review_required": True,
            "full_regression_required": True,
            "rollback_required": True,
            "max_repairs": 4,
            "recursive_mission_limit": 1,
            "protected_patterns": list(self.protected_patterns),
            "note": "NeuroForge may improve its own ordinary code with baseline/review/regression, but cannot silently alter its permission policy, evidence requirements or trusted execution environment.",
        }


__all__ = ["SelfEngineeringGuard"]
