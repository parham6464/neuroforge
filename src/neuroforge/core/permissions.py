"""Risk-based permission policy.

Ordinary local work is allowed; destructive, production, external and financial
actions need an explicit grant. Report mode is read-only for the project itself
(it may still write NeuroForge's own trace/memory files under ``.neuroforge``).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass

from ..errors import PermissionDenied, PermissionRequired
from .models import RiskLevel

ACTION_RISKS: dict[str, RiskLevel] = {
    "read.project": RiskLevel.NONE,
    "write.memory": RiskLevel.LOW,
    "run.tests": RiskLevel.LOW,
    "browser.local": RiskLevel.LOW,
    "run.local_command": RiskLevel.MEDIUM,
    "test.database": RiskLevel.MEDIUM,
    "write.source": RiskLevel.MEDIUM,
    "git.commit": RiskLevel.MEDIUM,
    "network.read": RiskLevel.MEDIUM,
    "network.research": RiskLevel.MEDIUM,
    "delete.files": RiskLevel.HIGH,
    "git.push": RiskLevel.HIGH,
    "security.intrusive_test": RiskLevel.HIGH,
    "db.production": RiskLevel.CRITICAL,
    "deploy.production": RiskLevel.CRITICAL,
    "external.financial": RiskLevel.CRITICAL,
}

READ_ONLY_ALLOWED = {"read.project", "write.memory", "network.read", "network.research"}
APPROVAL_REQUIRED = {RiskLevel.HIGH, RiskLevel.CRITICAL}


@dataclass
class PermissionDecision:
    action: str
    target: str
    risk: RiskLevel
    allowed: bool
    requires_approval: bool = False
    reason: str = ""

    def to_dict(self) -> dict:
        data = asdict(self)
        data["risk"] = self.risk.value
        return data


class PermissionManager:
    def __init__(
        self,
        *,
        allow_local_writes: bool = True,
        allow_network: bool = False,
        read_only: bool = False,
        grants: Iterable[str] = (),
        approver: Callable[[PermissionDecision], bool] | None = None,
    ) -> None:
        self.allow_local_writes = allow_local_writes
        self.allow_network = allow_network
        self.read_only = read_only
        self.grants = set(grants)
        self.approver = approver
        self.history: list[PermissionDecision] = []

    def evaluate(self, action: str, target: str = "") -> PermissionDecision:
        if action not in ACTION_RISKS:
            decision = PermissionDecision(action, target, RiskLevel.HIGH, False, True, "unknown action defaults to approval")
            self.history.append(decision)
            return decision
        risk = ACTION_RISKS[action]
        if self.read_only and action not in READ_ONLY_ALLOWED:
            decision = PermissionDecision(action, target, risk, False, False, "blocked: run is read-only (Report Mode)")
            self.history.append(decision)
            return decision
        if action in {"network.read", "network.research"} and not self.allow_network:
            decision = PermissionDecision(action, target, risk, False, False, "blocked: network access is disabled")
            self.history.append(decision)
            return decision
        if action in {"write.source", "run.tests", "run.local_command", "test.database", "browser.local", "git.commit"}:
            if not self.allow_local_writes:
                decision = PermissionDecision(action, target, risk, False, False, "blocked: local writes/commands are disabled")
                self.history.append(decision)
                return decision
        if risk in APPROVAL_REQUIRED and action not in self.grants:
            if self.approver is not None:
                pending = PermissionDecision(action, target, risk, False, True, "waiting for human approval")
                if self.approver(pending):
                    decision = PermissionDecision(action, target, risk, True, True, "approved by human")
                    self.history.append(decision)
                    return decision
            decision = PermissionDecision(action, target, risk, False, True, "approval required for high-impact action")
            self.history.append(decision)
            return decision
        decision = PermissionDecision(action, target, risk, True, False, "allowed by policy")
        self.history.append(decision)
        return decision

    def require(self, action: str, target: str = "") -> PermissionDecision:
        decision = self.evaluate(action, target)
        if decision.allowed:
            return decision
        if decision.requires_approval:
            raise PermissionRequired(action, target, decision.risk.value, decision.reason)
        raise PermissionDenied(f"{action} on {target}: {decision.reason}")

    def grant(self, action: str) -> None:
        if action not in ACTION_RISKS:
            raise ValueError(f"unknown action: {action}")
        self.grants.add(action)
