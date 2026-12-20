"""Security investigation workflow distinguishing confirmed observations from potential findings."""

from __future__ import annotations

import re
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ..core.models import Finding
from ..errors import PermissionDenied
from ..workspace import IGNORED_DIRS, read_text_safe
from .security import SecurityHeaders, SecurityScanner


@dataclass
class SecurityFinding:
    rule: str
    severity: str
    confirmation: str  # confirmed | potential
    file: str | None
    line: int | None
    detail: str
    evidence: list[str] = field(default_factory=list)
    remediation: str = ""
    exploitability: str = "requires review of reachable trust boundary"
    source: str = "static"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SecurityReport:
    root: str
    findings: list[SecurityFinding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    scope: list[str] = field(default_factory=list)
    runtime_evidence: list[dict[str, Any]] = field(default_factory=list)

    @property
    def confirmed(self) -> int:
        return sum(1 for finding in self.findings if finding.confirmation == "confirmed")

    @property
    def potential(self) -> int:
        return sum(1 for finding in self.findings if finding.confirmation == "potential")

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "findings": [finding.to_dict() for finding in self.findings],
            "notes": self.notes,
            "scope": self.scope,
            "runtime_evidence": self.runtime_evidence,
            "confirmed": self.confirmed,
            "potential": self.potential,
        }

    def to_markdown(self) -> str:
        lines = [
            "# Security Investigation",
            "",
            f"- **Root:** `{self.root}`",
            f"- **Confirmed observations:** {self.confirmed}",
            f"- **Potential findings needing review:** {self.potential}",
            f"- **Scope:** {', '.join(self.scope) or 'static scan only'}",
            "",
            "| Confirmation | Rule | Severity | Location | Detail | Evidence | Remediation |",
            "|---|---|---|---|---|---|---|",
        ]
        for finding in self.findings:
            loc = f"{finding.file}:{finding.line}" if finding.file and finding.line else (finding.file or "—")
            lines.append(
                f"| `{finding.confirmation}` | `{finding.rule}` | {finding.severity} | {loc} | {finding.detail.replace('|', '/')[:150]} | {'; '.join(finding.evidence)[:160].replace('|', '/')} | {finding.remediation.replace('|', '/')[:150]} |"
            )
        if not self.findings:
            lines.append("| — | — | — | — | No findings from these checks; this is not proof of absence. | — | — |")
        if self.notes:
            lines += ["", "## Notes and boundaries", *[f"- {note}" for note in self.notes]]
        return "\n".join(lines) + "\n"


class SecurityInvestigator:
    _CONFIG_RULES: list[tuple[str, str, str, re.Pattern[str], str, str]] = [
        ("django_debug_true", "high", "confirmed", re.compile(r"^\s*DEBUG\s*=\s*True\b", re.MULTILINE), "DEBUG=True exposes stack traces and settings", "Set DEBUG=False via environment-specific production settings."),
        ("wildcard_allowed_hosts", "high", "confirmed", re.compile(r"ALLOWED_HOSTS\s*=\s*\[[^\]]*['\"]\*['\"]"), "wildcard ALLOWED_HOSTS enables Host-header attacks", "List explicit production hostnames."),
        ("cors_wildcard", "high", "confirmed", re.compile(r"\bCORS_(?:ALLOW_ALL_ORIGINS|ORIGIN_ALLOW_ALL)\s*=\s*True\b"), "wildcard CORS permits any website to call the API", "Restrict allowed origins to trusted frontends and review credentialed requests."),
        ("csrf_exempt", "high", "potential", re.compile(r"^\s*@csrf_exempt\b", re.MULTILINE), "endpoint is exempted from CSRF protection", "Keep CSRF protection for cookie/session-authenticated routes; use verified signatures/tokens for webhooks."),
        ("debug_run_true", "high", "potential", re.compile(r"\.run\([^\n]*debug\s*=\s*True"), "web server started in debug mode", "Disable debug mode in deployed environments."),
    ]
    _ROUTE_RE = re.compile(r"^\s*@\w+(?:\.\w+)*\.(?:route|get|post|put|patch|delete)\((?P<args>[^\n]*)\)", re.MULTILINE)
    _AUTH_MARKERS = re.compile(r"login_required|permission_required|jwt_required|auth_required|requires_auth|IsAuthenticated|current_user")
    _MUTATION_RE = re.compile(r"\.delete\(|\.save\(|\.create\(|\.update\(|\bDELETE\b|\bDROP\b|\bTRUNCATE\b|delete_all")

    def __init__(self, root: str | Path, *, scanner: SecurityScanner | None = None) -> None:
        self.root = Path(root).expanduser().resolve()
        self.scanner = scanner or SecurityScanner()

    @staticmethod
    def _slug(text: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:60] or "finding"

    def _static_findings(self) -> list[SecurityFinding]:
        results: list[SecurityFinding] = []
        for finding in self.scanner.scan_files(self.root):
            confirmation = "confirmed" if finding.category == "secret" else "potential"
            results.append(
                SecurityFinding(
                    rule=self._slug(finding.category + "_" + finding.title),
                    severity=finding.severity,
                    confirmation=confirmation,
                    file=finding.file,
                    line=finding.line,
                    detail=finding.title,
                    evidence=list(finding.evidence) or [finding.message],
                    remediation=finding.message,
                    exploitability="credential exposure is directly exploitable if real" if finding.category == "secret" else "static pattern; confirm reachability and input control",
                    source="static_scanner",
                )
            )
        for path in sorted(self.root.rglob("*.py")):
            rel = path.relative_to(self.root).as_posix()
            parts = set(Path(rel).parts)
            if parts & (IGNORED_DIRS | {".git", ".neuroforge", "node_modules", ".venv", "venv", "tests", "test", "examples", "__pycache__"}):
                continue
            source = read_text_safe(path) or ""
            for rule, severity, confirmation, pattern, detail, remediation in self._CONFIG_RULES:
                for match in pattern.finditer(source):
                    line = source[: match.start()].count("\n") + 1
                    results.append(
                        SecurityFinding(
                            rule=rule,
                            severity=severity,
                            confirmation=confirmation,
                            file=rel,
                            line=line,
                            detail=detail,
                            evidence=[f"{rel}:{line}: {match.group(0).strip()[:160]}"],
                            remediation=remediation,
                            exploitability="directly observable in effective source/configuration" if confirmation == "confirmed" else "potential; verify runtime configuration and exposure",
                            source="configuration_scan",
                        )
                    )
            for match in self._ROUTE_RE.finditer(source):
                line = source[: match.start()].count("\n") + 1
                tail = source[match.start(): match.start() + 900]
                lines = tail.splitlines()
                decorator_window = "\n".join(lines[:6])
                if self._AUTH_MARKERS.search(decorator_window):
                    continue
                if self._MUTATION_RE.search(tail[:650]):
                    results.append(
                        SecurityFinding(
                            rule="potential_missing_auth",
                            severity="high",
                            confirmation="potential",
                            file=rel,
                            line=line,
                            detail="state-changing route appears to lack an authentication/authorization guard near its definition",
                            evidence=[f"{rel}:{line}: {lines[0].strip()[:140]}", "no auth marker in the nearby decorator/signature window; mutation-like operation in handler"],
                            remediation="Verify server-side role/object authorization and add a negative test for anonymous and insufficient-role callers.",
                            exploitability="potential; framework defaults or middleware may still enforce access control",
                            source="authorization_heuristic",
                        )
                    )
        return results

    def _header_findings(self, url: str, authorized: bool, headers: dict[str, str] | None) -> tuple[list[SecurityFinding], dict[str, Any]]:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        local = parsed.scheme == "file" or host in {"localhost", "127.0.0.1", "::1"}
        if headers is None:
            if not local and not authorized:
                raise PermissionDenied("runtime security checks of non-local targets require explicit authorization for an isolated environment you own")
            request = urllib.request.Request(url, method="GET", headers={"User-Agent": "NeuroForge-SecurityInvestigator/0.4"})
            with urllib.request.urlopen(request, timeout=8) as response:
                headers = {key: value for key, value in response.headers.items()}
                status = getattr(response, "status", 200)
            runtime = {"url": url, "status": status, "headers": headers, "authorized": bool(local or authorized)}
        else:
            runtime = {"url": url, "status": None, "headers": headers, "authorized": True}
        assessment = SecurityHeaders().assess(headers, https=url.startswith("https"))
        findings: list[SecurityFinding] = []
        for missing in assessment.missing:
            header = missing.get("header", "security-header")
            rule = "missing_security_header"
            findings.append(
                SecurityFinding(
                    rule=rule,
                    severity=missing.get("severity", "medium"),
                    confirmation="confirmed",
                    file=url,
                    line=None,
                    detail=f"missing or weak {header}: {missing.get('why', '')}",
                    evidence=[f"{header}: <absent or weak> in observed HTTP response from {url}"],
                    remediation=f"Configure the {header} header at the application/reverse-proxy layer and retest the live response.",
                    exploitability="directly observed response header; impact depends on the deployed application",
                    source="runtime_headers",
                )
            )
        return findings, runtime

    def investigate(self, *, url: str | None = None, authorized: bool = False, headers: dict[str, str] | None = None) -> SecurityReport:
        report = SecurityReport(root=str(self.root))
        report.scope.append("static secret/configuration/authorization heuristics")
        report.findings.extend(self._static_findings())
        if url:
            try:
                header_findings, runtime = self._header_findings(url, authorized, headers)
                report.findings.extend(header_findings)
                report.runtime_evidence.append(runtime)
                report.scope.append(f"runtime HTTP response headers: {url}")
            except PermissionDenied:
                raise
            except Exception as exc:
                report.notes.append(f"Runtime header check could not complete for {url}: {type(exc).__name__}: {str(exc)[:160]}")
        report.notes.append("Static heuristics are potential findings until reachability and authorization are verified; only directly observed configuration/secrets/headers are marked confirmed.")
        report.notes.append("Security testing was limited to the local project and explicitly supplied isolated/authorized targets; no destructive or external exploitation was attempted.")
        report.notes.append("Dependency vulnerability lookup, authenticated penetration tests and framework-specific audits were not run unless separately executed with evidence.")
        return report


__all__ = ["SecurityFinding", "SecurityInvestigator", "SecurityReport"]
