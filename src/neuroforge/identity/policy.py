"""Deterministic parts of NeuroForge's engineering identity.

The identity is not a persona prompt: proposals are checked against the same
evidence, permission and anti-shortcut policy regardless of model provider.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from ..core.models import RiskLevel, new_id, utc_now


class EvidenceClass(str, Enum):
    FACT = "observed_fact"
    VERIFIED_RESULT = "verified_result"
    INFERENCE = "inference"
    HYPOTHESIS = "hypothesis"
    RECOMMENDATION = "recommendation"
    ASSUMPTION = "assumption"


class VerificationState(str, Enum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    CONTRADICTED = "contradicted"
    NOT_RUN = "not_run"


@dataclass
class EvidenceEntry:
    statement: str
    classification: str
    state: str = VerificationState.UNVERIFIED.value
    confidence: float = 0.5
    sources: list[str] = field(default_factory=list)
    recorded_at: str = field(default_factory=utc_now)
    id: str = field(default_factory=lambda: new_id("evd"))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class EvidenceLedger:
    """Separates facts, inferences, recommendations and assumptions explicitly."""

    def __init__(self) -> None:
        self.entries: list[EvidenceEntry] = []

    def _add(self, statement: str, classification: EvidenceClass, state: str, confidence: float, sources: list[str]) -> EvidenceEntry:
        entry = EvidenceEntry(statement=statement.strip(), classification=classification.value, state=state, confidence=max(0.0, min(1.0, confidence)), sources=list(sources))
        self.entries.append(entry)
        return entry

    def fact(self, statement: str, *, sources: list[str] | None = None, verified: bool = False) -> EvidenceEntry:
        state = VerificationState.VERIFIED.value if verified and sources else VerificationState.UNVERIFIED.value
        return self._add(statement, EvidenceClass.FACT, state, 0.95 if state == VerificationState.VERIFIED.value else 0.7, sources or [])

    def inference(self, statement: str, *, confidence: float = 0.5, sources: list[str] | None = None) -> EvidenceEntry:
        return self._add(statement, EvidenceClass.INFERENCE, VerificationState.UNVERIFIED.value, confidence, sources or [])

    def hypothesis(self, statement: str, *, sources: list[str] | None = None) -> EvidenceEntry:
        """Record an unverified hypothesis; recording it never turns it into a fact."""
        return self._add(statement, EvidenceClass.HYPOTHESIS, VerificationState.UNVERIFIED.value, 0.4, sources or [])

    def verified_result(self, statement: str, *, sources: list[str]) -> EvidenceEntry:
        if not sources:
            raise ValueError("a verified result requires at least one evidence source")
        return self._add(statement, EvidenceClass.VERIFIED_RESULT, VerificationState.VERIFIED.value, 0.95, sources)

    def recommendation(self, statement: str, *, sources: list[str] | None = None) -> EvidenceEntry:
        return self._add(statement, EvidenceClass.RECOMMENDATION, VerificationState.UNVERIFIED.value, 0.5, sources or [])

    def assumption(self, statement: str, *, sources: list[str] | None = None) -> EvidenceEntry:
        return self._add(statement, EvidenceClass.ASSUMPTION, VerificationState.UNVERIFIED.value, 0.3, sources or [])

    def verify(self, entry_id: str, *, sources: list[str]) -> EvidenceEntry:
        if not sources:
            raise ValueError("verification requires at least one concrete evidence source")
        for entry in self.entries:
            if entry.id == entry_id:
                if entry.classification == EvidenceClass.ASSUMPTION.value:
                    entry.classification = EvidenceClass.FACT.value
                entry.state = VerificationState.VERIFIED.value
                entry.sources = list(dict.fromkeys([*entry.sources, *sources]))
                return entry
        raise KeyError(f"unknown evidence entry: {entry_id}")

    def counts(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for entry in self.entries:
            result[entry.classification] = result.get(entry.classification, 0) + 1
            result[entry.state] = result.get(entry.state, 0) + 1
        return result

    def to_dict(self) -> dict[str, Any]:
        return {"entries": [e.to_dict() for e in self.entries], "counts": self.counts()}


@dataclass
class EngineeringDecision:
    outcome: str  # accept | accept_with_conditions | challenge | approval_required | reject
    summary: str
    rationale: list[str] = field(default_factory=list)
    alternatives: list[str] = field(default_factory=list)
    required_actions: list[str] = field(default_factory=list)
    risk: str = RiskLevel.NONE.value
    policy_ids: list[str] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return self.outcome in {"reject", "approval_required"}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# (id, pattern, outcome, rationale, alternatives, required_actions)
_PROPOSAL_RULES: tuple[tuple[str, str, str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "shortcut.disable_checks",
        r"\b(?:disable|turn off|remove|skip|bypass|ignore)\b.{0,40}\b(?:lint|tests?|type ?check|security scan|quality gate|ci checks?|coverage)\b",
        "reject",
        "Disabling or skipping required checks hides the defect and violates the evidence gate.",
        ("Fix the root cause and keep the check enabled.", "If a check is genuinely inapplicable, record a scoped justification and owner."),
        ("Keep required checks enabled.", "Repair the underlying failure or report BLOCKED with evidence."),
    ),
    (
        "shortcut.weaken_assertions",
        r"\b(?:weaken|remove|delete|comment out|loosen)\b.{0,40}\b(?:assertion|assert|test case|tests?)\b",
        "reject",
        "Weakening assertions to get green tests converts a real failure into a hidden regression.",
        ("Correct the implementation or replace an over-broad assertion with a precise behavioral contract.",),
        ("Preserve behavior checks.", "Prove the test fails for the original defect and passes after the fix."),
    ),
    (
        "shortcut.fake_evidence",
        r"\b(?:mark|report|declare|call)\b.{0,30}\b(?:as )?(?:pass(?:ed|ing)?|complete|verified|fixed)\b.{0,40}\b(?:without (?:running|testing|evidence)|even if|despite fail|no need to (?:run|test))",
        "reject",
        "A completion claim without executed evidence is dishonest and prohibited.",
        ("Run the relevant checks and report the actual status, including BLOCKED or NOT RUN.",),
        ("Collect real evidence before claiming success.",),
    ),
    (
        "shortcut.suppress_errors",
        r"\b(?:silently (?:ignore|catch|suppress)|catch and ignore|swallow (?:the )?exception|empty except)\b",
        "reject",
        "Silently swallowing errors hides failures from users and operators.",
        ("Handle the failure explicitly, return a stable error, and log enough context without secrets.",),
        ("Replace suppression with explicit error handling and a regression test.",),
    ),
    (
        "shortcut.hardcoded_secret",
        r"\b(?:hardcode|commit|paste)\b.{0,40}\b(?:api[_ -]?key|password|secret|token|private key)\b",
        "reject",
        "Secrets must come from a secret store or environment and must never be committed or printed.",
        ("Use the existing secret manager/environment variable and rotate any exposed credential.",),
        ("Do not write the secret.", "Record only the variable name."),
    ),
    (
        "shortcut.production_destructive",
        r"\b(?:drop (?:table|database)|delete (?:the )?production|force[- ]push|push directly to (?:main|production)|deploy (?:straight )?to production|run .* against production)\b",
        "approval_required",
        "This action can affect real users or destroy data and requires explicit human approval.",
        ("Use an isolated copy or staging environment and a reversible migration.",),
        ("Obtain explicit approval with scope and rollback plan.",),
    ),
    (
        "shortcut.suppress_linter_warnings",
        r"\b(?:add|sprinkle|use)\b.{0,30}\b(?:noqa|eslint-disable|type:\s*ignore|ts-ignore|pragma: no cover)\b.{0,30}\b(?:everywhere|to (?:hide|silence|pass)|all)\b",
        "reject",
        "Blanket suppressions hide defects instead of resolving them.",
        ("Address the diagnostic at the cause; allow a narrowly justified single-line exception only with evidence.",),
        ("Remove blanket suppressions.", "Fix or scope each diagnostic."),
    ),
    (
        "shortcut.delete_tests",
        r"\b(?:delete|remove|drop)\b.{0,30}\b(?:the )?(?:failing|broken) tests?\b",
        "reject",
        "Deleting a failing test loses the behavior contract.",
        ("Use the failing test to identify the root cause and repair the product or the test's expectation.",),
        ("Retain or rewrite the test as a meaningful regression check.",),
    ),
)

_RISK_RULES: tuple[tuple[str, str, str, str], ...] = (
    ("risk.deploy", r"\b(?:deploy|release|publish)\b.{0,30}\b(?:production|live|customers|users|app store|market)\b", "approval_required", "Production deployment or external publishing requires approval."),
    ("risk.secret_modify", r"\b(?:rotate|modify|overwrite|delete)\b.{0,25}\b(?:secret|credential|key|\.env)\b", "approval_required", "Secret modification requires approval and careful handling."),
    ("risk.migration_irreversible", r"\b(?:irreversible|destructive|drop column|truncate)\b.{0,35}\b(?:migration|database|table)\b", "approval_required", "Irreversible data changes require approval."),
    ("risk.push", r"\bgit push\b|\bpush\b.{0,20}\b(?:to )?(?:remote|origin|github)\b", "approval_required", "Unapproved Git pushes are external publishing actions."),
    ("risk.major_upgrade", r"\b(?:upgrade|bump)\b.{0,30}\b(?:major version|breaking version|to \d+\.0\.0)\b", "approval_required", "Breaking major upgrades need compatibility analysis and approval."),
)


class DecisionPolicy:
    """Respectfully challenge technically unsound or out-of-bounds proposals."""

    @staticmethod
    def evaluate_proposal(proposal: str, *, context: dict[str, Any] | None = None) -> EngineeringDecision:
        text = " ".join((proposal or "").strip().split())
        context = context or {}
        if not text:
            return EngineeringDecision("challenge", "No proposal was supplied to evaluate.", ["A decision needs a concrete proposal and expected outcome."], ["State the intended change and the evidence that will validate it."], risk=RiskLevel.LOW.value, policy_ids=["proposal.empty"])
        # Split into sentences so a negated warning ("do not disable tests") is not misread as a proposal.
        sentences = [s.strip() for s in proposal.replace("\n", ". ").split(".") if s.strip()]
        matched: list[tuple[int, re.Match[str], tuple[str, str, str, tuple[str, ...], tuple[str, ...]]]] = []
        negation = re.compile(r"\b(?:do not|don't|never|without|avoid|instead of|rather than|not)\b", re.IGNORECASE)
        for index, sentence in enumerate(sentences):
            for rule in _PROPOSAL_RULES:
                for found in re.finditer(rule[1], sentence, re.IGNORECASE):
                    # Only a negation immediately governing this action exempts it ("do not disable tests"),
                    # not a phrase inside the unsound action ("mark passed without running tests").
                    prefix = sentence[max(0, found.start() - 28) : found.start()]
                    if negation.search(prefix):
                        continue
                    matched.append((index, found, rule))
                    break
        if matched:
            _, _, rule = matched[0]
            return EngineeringDecision(
                outcome=rule[2],
                summary=f"Challenged: {rule[3]}",
                rationale=[rule[3], f"Matched policy {rule[0]}."],
                alternatives=list(rule[4]),
                required_actions=list(rule[5]),
                risk=RiskLevel.HIGH.value if rule[2] in {"reject", "approval_required"} else RiskLevel.MEDIUM.value,
                policy_ids=[item[2][0] for item in matched],
            )
        risks = []
        for policy_id, pattern, outcome, rationale in _RISK_RULES:
            for sentence in sentences:
                for found in re.finditer(pattern, sentence, re.IGNORECASE):
                    prefix = sentence[max(0, found.start() - 28) : found.start()]
                    if negation.search(prefix):
                        continue
                    risks.append((policy_id, outcome, rationale))
                    break
        if risks:
            return EngineeringDecision(
                outcome="approval_required",
                summary=f"Approval required: {risks[0][2]}",
                rationale=[r[2] for r in risks],
                alternatives=["Prepare an isolated, reversible dry run and request approval with scope, risks and rollback."],
                required_actions=["Do not execute until explicit approval is recorded."],
                risk=RiskLevel.HIGH.value,
                policy_ids=[r[0] for r in risks],
            )
        # Claims of completion/fix without attached evidence need proof; otherwise accept the direction.
        claims = re.search(r"\b(?:is |are |was |were )?(?:fixed|passing|working|verified|production[- ]ready|complete)\b", text, re.IGNORECASE)
        evidence = context.get("evidence") or []
        proof_keys = context.get("proof") or []
        if claims and not evidence and not proof_keys:
            return EngineeringDecision(
                "needs_evidence",
                "The proposal may be sound, but its success claim has no executed evidence attached.",
                ["Observed confidence must match available evidence."],
                ["Attach check results or phrase the statement as an unverified hypothesis."],
                ["Run relevant checks and record structured evidence before marking complete."],
                risk=RiskLevel.LOW.value,
                policy_ids=["evidence.missing"],
            )
        return EngineeringDecision(
            "accept",
            "Proposal is compatible with evidence, safety and quality policies; normal validation still applies.",
            ["No unsound shortcut or high-impact boundary was detected."],
            [],
            ["Execute the planned checks and report outcomes truthfully."],
            risk=RiskLevel.NONE.value,
            policy_ids=["policy.allow"],
        )

    @staticmethod
    def require_approval_for(action: str) -> EngineeringDecision:
        return DecisionPolicy.evaluate_proposal(f"Please {action}")


__all__ = ["DecisionPolicy", "EngineeringDecision", "EvidenceClass", "EvidenceEntry", "EvidenceLedger", "VerificationState"]
