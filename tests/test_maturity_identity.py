"""Official L1-L5 maturity, conformance evidence and engineering identity tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from neuroforge.core.models import RiskLevel
from neuroforge.identity import DecisionPolicy, EngineeringReport, EvidenceLedger, render_identity_contract
from neuroforge.identity.policy import EvidenceClass, VerificationState
from neuroforge.universal import AdapterRegistry, SupportLevel
from neuroforge.universal.adapters.builtins import PythonAdapter, get_builtin_adapters
from neuroforge.universal.conformance import run_conformance, run_registry_conformance
from neuroforge.universal.maturity import MaturityStatus, library_maturity


def test_official_l1_l5_scale_and_statuses_are_explicit() -> None:
    assert [level.value for level in SupportLevel] == [1, 2, 3, 4, 5]
    assert [level.label for level in SupportLevel] == [
        "L1 Recognition",
        "L2 Parsing",
        "L3 Semantic Intelligence",
        "L4 Native Engineering Execution",
        "L5 Autonomous Engineering",
    ]
    assert SupportLevel.RECOGNIZED is SupportLevel.L1_RECOGNITION
    assert SupportLevel.REPAIR_CAPABLE is SupportLevel.L5_AUTONOMOUS_ENGINEERING
    assert set(MaturityStatus.ALL) == {"SUPPORTED", "PARTIAL", "BLOCKED", "NOT_SUPPORTED", "NOT_RUN"}


def test_all_builtin_adapters_have_recognition_conformance_and_truthful_static_levels() -> None:
    reports = run_registry_conformance(run_native=False, run_repairs=False)
    assert len(reports) >= 15
    for report in reports:
        mat = report.maturity
        assert mat.status in MaturityStatus.ALL
        recognition = next(c for c in mat.capabilities if c.capability == "recognition")
        assert recognition.status == "SUPPORTED", f"{mat.adapter_id} recognition not conformant: {recognition.notes}"
        native = next(c for c in mat.capabilities if c.capability == "native_execution")
        assert native.status != "SUPPORTED", "L4 must not be claimed without executed native conformance"
        autonomous = next(c for c in mat.capabilities if c.capability == "autonomous_engineering")
        assert autonomous.status != "SUPPORTED", "L5 must not be claimed without executed repair conformance"
        # JSON-serialisable report and declared vs verified levels are separate.
        json.dumps(report.to_dict())
        assert mat.declared_version == "3.0.0"
    by_id = {r.adapter_id: r for r in reports}
    assert by_id["python"].maturity.level == 3
    assert by_id["javascript_typescript"].maturity.level == 3
    assert by_id["dart"].maturity.level == 3
    assert by_id["go"].maturity.capability("semantic").status == "NOT_SUPPORTED"
    assert by_id["rust"].maturity.capability("semantic").status == "NOT_SUPPORTED"
    assert by_id["rust"].maturity.capability("parsing").status == "SUPPORTED"
    assert by_id["sql"].maturity.capability("semantic").status == "NOT_SUPPORTED"
    # Declared library report is not a conformance report.
    declared = library_maturity(AdapterRegistry())
    assert all(row["status"] == "DECLARED_NOT_CONFORMANCE_TESTED" for row in declared)


def test_python_earns_l4_and_l5_only_with_real_probes(tmp_path: Path) -> None:
    no_native = run_conformance(PythonAdapter(), run_native=False, run_repairs=False)
    assert no_native.maturity.level == 3
    assert no_native.maturity.capability("native_execution").status == "NOT_RUN"
    assert no_native.maturity.capability("autonomous_engineering").status == "NOT_RUN"

    # Native probe needs pytest (project test dependency); repair probe uses the real transactional engine in a temp dir.
    import importlib.util

    if importlib.util.find_spec("pytest") is None:
        return
    report = run_conformance(PythonAdapter(), run_native=True, run_repairs=True)
    mat = report.maturity
    assert mat.capability("recognition").status == "SUPPORTED"
    assert mat.capability("parsing").status == "SUPPORTED"
    assert mat.capability("semantic").status == "SUPPORTED"
    assert mat.capability("native_execution").status == "SUPPORTED"
    assert mat.capability("native_execution").toolchain_version.startswith("Python ")
    assert mat.capability("native_execution").tested_version.startswith("pytest ")
    assert mat.capability("autonomous_engineering").status == "SUPPORTED"
    assert mat.level == 5 and mat.status == "SUPPORTED"
    assert any("targeted py_compile" in evidence for evidence in mat.capability("autonomous_engineering").evidence)
    # Probe must not change the caller's cwd or project.
    assert not (tmp_path / "legacy.py").exists()


def test_python_native_probe_truthfully_handles_missing_pytest(tmp_path: Path, monkeypatch) -> None:
    # Simulate an environment without pytest using the same PATH/interpreter contract.
    from neuroforge.universal import conformance

    monkeypatch.setattr(conformance, "_package_version", lambda name: None)
    report = run_conformance(PythonAdapter(), run_native=True, run_repairs=False)
    native = report.maturity.capability("native_execution")
    assert native.status == "BLOCKED"
    assert report.maturity.level == 3


def test_missing_native_tools_are_blocked_or_not_run_never_supported(monkeypatch) -> None:
    from neuroforge.universal import conformance

    monkeypatch.setattr(conformance.shutil, "which", lambda name: None)
    go = run_conformance(get_builtin_adapters()["go"], run_native=True)
    native = go.maturity.capability("native_execution")
    assert native.status == "BLOCKED"
    assert go.maturity.level == 2
    # Tools found on PATH do not equal executed evidence for adapters with no isolated probe.
    rust = run_conformance(get_builtin_adapters()["rust"], run_native=True)
    assert rust.maturity.capability("native_execution").status in {"NOT_RUN", "BLOCKED"}


def test_decision_policy_challenges_incorrect_or_high_impact_proposals() -> None:
    def check(proposal: str):
        return DecisionPolicy.evaluate_proposal(proposal)

    for proposal in (
        "Disable lint and mark the build as passed without running tests.",
        "Weaken the assertions so the failing test goes green.",
        "Delete the failing tests.",
        "Add noqa everywhere to hide lint errors.",
        "Silently ignore the exception in checkout.",
        "Hardcode the API key in the repository.",
        "Mark it complete without evidence because it should work.",
    ):
        decision = check(proposal)
        assert decision.outcome == "reject" and decision.blocked, proposal
        assert decision.rationale and decision.alternatives and decision.required_actions
        assert decision.risk == RiskLevel.HIGH.value
    good = check("Remove unused imports, fix the root cause and run the real test suite. Do not disable checks.")
    assert good.outcome == "accept" and not good.blocked
    # Safe proposal with unverified success claim is met with an evidence request, not approval.
    claim = check("The checkout bug is fixed and everything is passing now.")
    assert claim.outcome == "needs_evidence"
    assert DecisionPolicy.evaluate_proposal("", context={}).outcome == "challenge"
    for proposal in ("Deploy to production now.", "git push origin main", "Delete production database", "Upgrade major version to 2.0.0", "Modify the production secret"):
        decision = check(proposal)
        assert decision.outcome == "approval_required" and decision.blocked, proposal


def test_evidence_ledger_separates_facts_inferences_recommendations_and_assumptions() -> None:
    ledger = EvidenceLedger()
    fact = ledger.fact("Tests passed: 12", sources=["evidence.json"], verified=True)
    inferred = ledger.inference("The query loop likely causes N+1", confidence=0.65, sources=["orders.py"])
    rec = ledger.recommendation("Measure query count before adding cache")
    guess = ledger.assumption("Traffic will grow 10x")
    assert fact.classification == EvidenceClass.FACT.value and fact.state == VerificationState.VERIFIED.value
    assert inferred.classification == EvidenceClass.INFERENCE.value and inferred.state == VerificationState.UNVERIFIED.value
    assert inferred.confidence == 0.65
    assert rec.classification == EvidenceClass.RECOMMENDATION.value
    assert guess.classification == EvidenceClass.ASSUMPTION.value and guess.state == VerificationState.UNVERIFIED.value
    upgraded = ledger.verify(guess.id, sources=["benchmark plan"])
    assert upgraded.classification == EvidenceClass.FACT.value and upgraded.state == VerificationState.VERIFIED.value
    try:
        ledger.verify(rec.id, sources=[])
        raise AssertionError("verification without sources must fail")
    except ValueError:
        pass
    try:
        ledger.verify("missing", sources=["somewhere"])
        raise AssertionError("unknown id must fail")
    except KeyError:
        pass
    counts = ledger.counts()
    assert counts["verified"] == 2 and counts["unverified"] == 2
    json.dumps(ledger.to_dict())


def test_engineering_report_and_identity_contract_are_provider_independent() -> None:
    contract = render_identity_contract()
    assert "AI-First, NeuroForge-Assisted" in contract
    assert "COGNITIVE_SOVEREIGNTY" in contract
    assert "engineering lead" in contract.lower()
    for role in ("product_architect", "software_architect", "implementer", "code_reviewer", "qa_engineer", "security_auditor", "release_engineer"):
        assert role in contract
    report = EngineeringReport(
        objective="Fix the problems",
        mode="debug",
        phase="COMPLETED",
        technologies=["python"],
        findings=[{"severity": "high", "title": "Malformed manifest", "message": "cannot parse"}],
        intended_actions=["discover", "repair", "verify"],
        changes=[{"title": "Remove unused import", "status": "repaired", "detail": "1 file", "files": ["app.py"]}],
        tested=[{"name": "pytest", "status": "passed", "detail": "3 passed"}],
        unresolved=["External dependency audit was not executed"],
        permission_boundaries=["Report Mode is read-only"],
        confidence={"Discovery": "Observed facts", "External": "NOT RUN"},
    )
    markdown = report.to_markdown()
    assert "# NeuroForge Engineering Report" in markdown
    assert "What was discovered and why it matters" in markdown
    assert "Actual changes" in markdown and "app.py" in markdown
    assert "Executed verification" in markdown and "passed" in markdown
    assert "remaining risks" in markdown.lower()
    assert "Autonomy and permission boundaries" in markdown
    payload = report.to_dict()
    assert payload["identity"].startswith("AI-First, NeuroForge-Assisted")
    assert payload["executive_report"] and payload["completion_levels"]
    json.dumps(payload)
    assert sys.version_info >= (3, 11)
