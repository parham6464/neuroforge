"""Quality gate: only evidence decides whether work may be called complete."""

from __future__ import annotations

from collections.abc import Iterable

from ..core.models import Evidence, Finding, GateCheck, GateResult, TestStatus


def _is_lint(evidence: Evidence) -> bool:
    return evidence.details.get("role") == "lint" or evidence.name.lower().startswith("lint:")


class QualityGate:
    """Aggregates evidence and findings into PASS / FAIL / INCOMPLETE.

    * PASS   — every required check has positive evidence.
    * FAIL   — a required check has negative evidence (failed test, blocker finding).
    * INCOMPLETE — required evidence is missing or blocked; not a pass.
    """

    def evaluate(
        self,
        evidence: Iterable[Evidence],
        findings: Iterable[Finding] = (),
        *,
        require_tests: bool = True,
        require_browser: bool = False,
        require_database: bool = False,
        require_static: bool = False,
    ) -> GateResult:
        evidence_list = list(evidence)
        findings_list = list(findings)
        checks: list[GateCheck] = []

        failed_evidence = [ev for ev in evidence_list if ev.status == TestStatus.FAILED]
        checks.append(
            GateCheck(
                name="no failing evidence",
                status=TestStatus.FAILED if failed_evidence else TestStatus.PASSED,
                reason=", ".join(f"{ev.name} ({ev.actual})" for ev in failed_evidence[:6]) if failed_evidence else "all recorded evidence is non-failing",
            )
        )

        test_evidence = [ev for ev in evidence_list if ev.kind in {"command", "db", "api", "browser", "e2e"} and not _is_lint(ev)]
        passed_tests = [ev for ev in test_evidence if ev.status == TestStatus.PASSED]
        if passed_tests:
            checks.append(GateCheck(name="tests executed and passed", status=TestStatus.PASSED, reason=f"{len(passed_tests)} passed evidence item(s): {', '.join(ev.name for ev in passed_tests[:4])}"))
        elif any(ev.status == TestStatus.FAILED for ev in test_evidence):
            checks.append(GateCheck(name="tests executed and passed", status=TestStatus.FAILED, reason="test evidence exists but at least one check failed"))
        elif require_tests:
            checks.append(GateCheck(name="tests executed and passed", status=TestStatus.NOT_RUN, reason="no executed test evidence was supplied"))
        else:
            checks.append(GateCheck(name="tests executed and passed", status=TestStatus.NOT_APPLICABLE, reason="not required for this evaluation", required=False))

        def kind_check(kind: str, label: str, required: bool) -> None:
            items = [ev for ev in evidence_list if ev.kind == kind]
            if any(ev.status == TestStatus.PASSED for ev in items) and not any(ev.status == TestStatus.FAILED for ev in items):
                checks.append(GateCheck(name=label, status=TestStatus.PASSED, reason=f"{len(items)} {kind} evidence item(s) passed"))
            elif any(ev.status == TestStatus.FAILED for ev in items):
                checks.append(GateCheck(name=label, status=TestStatus.FAILED, reason=f"one or more {kind} checks failed"))
            elif any(ev.status == TestStatus.BLOCKED for ev in items):
                checks.append(GateCheck(name=label, status=TestStatus.BLOCKED if required else TestStatus.NOT_RUN, reason=f"{kind} check was blocked: {items[0].actual[:160]}", required=required))
            elif required:
                checks.append(GateCheck(name=label, status=TestStatus.NOT_RUN, reason=f"no {kind} evidence was executed"))
            else:
                checks.append(GateCheck(name=label, status=TestStatus.NOT_APPLICABLE, reason="not required for this task", required=False))

        kind_check("db", "real database verification", require_database)
        kind_check("browser", "real browser verification", require_browser)
        kind_check("static", "static/security scan", require_static)

        blocking = [f for f in findings_list if f.blocks_completion]
        critical = [f for f in findings_list if f.severity in {"critical", "high"} and not f.blocks_completion]
        if blocking:
            checks.append(
                GateCheck(
                    name="no blocking findings",
                    status=TestStatus.FAILED,
                    reason="; ".join(f"{f.title} ({f.file or 'n/a'}:{f.line or '-'})" for f in blocking[:5]),
                )
            )
        elif critical:
            checks.append(
                GateCheck(
                    name="no blocking findings",
                    status=TestStatus.FAILED,
                    reason="high/critical findings present: " + "; ".join(f.title for f in critical[:5]),
                )
            )
        else:
            checks.append(GateCheck(name="no blocking findings", status=TestStatus.PASSED, reason=f"{len(findings_list)} finding(s), none critical/high"))

        required_statuses = [check.status for check in checks if check.required]
        if any(status == TestStatus.FAILED for status in required_statuses):
            status, summary = "FAIL", "one or more required checks failed"
        elif any(status in {TestStatus.NOT_RUN, TestStatus.BLOCKED, TestStatus.SKIPPED} for status in required_statuses):
            missing = [c.name for c in checks if c.required and c.status in {TestStatus.NOT_RUN, TestStatus.BLOCKED, TestStatus.SKIPPED}]
            status, summary = "INCOMPLETE", "missing required evidence: " + ", ".join(missing)
        else:
            status, summary = "PASS", "all required checks passed with executed evidence"
        return GateResult(status=status, checks=checks, summary=summary)

    @staticmethod
    def render(result: GateResult) -> str:
        lines = [f"## Quality Gate — {result.status}", "", result.summary, "", "| Check | Required | Result | Detail |", "|---|---|---|---|"]
        for check in result.checks:
            req = "yes" if check.required else "no"
            lines.append(f"| {check.name} | {req} | `{check.status.value}` | {check.reason.replace('|', '/')} |")
        return "\n".join(lines) + "\n"
