"""Static security and secret scanning plus response-header checks.

These are conservative heuristics, not a substitute for a full SAST/DAST tool.
Every finding includes file/line evidence and can be suppressed by adding
``nf: allow`` (or ``nosec``) on the same line.
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import Finding
from ..workspace import IGNORED_DIRS

_SUPPRESS = re.compile(r"nf:\s*allow|nosec", re.IGNORECASE)
_PLACEHOLDER = re.compile(
    r"example|changeme|change_me|placeholder|dummy|sample|your[_-]|<[^>]+>|\$\{|\{\{|os\.environ|os\.getenv|process\.env|getenv|secrets\.|env\(|none|test",
    re.IGNORECASE,
)

_SECRET_RULES: list[tuple[str, str, str, str]] = [
    ("secret.private-key", "critical", r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----", "private key material committed in source"),
    ("secret.aws-access-key", "critical", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", "AWS access key id"),
    ("secret.github-token", "critical", r"\bgh[pousr]_[A-Za-z0-9]{36,}\b", "GitHub personal access token"),
    ("secret.slack-token", "high", r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b", "Slack token"),
    ("secret.stripe-live-key", "critical", r"\bsk_live_[A-Za-z0-9]{16,}\b", "Stripe live secret key"),
    ("secret.generic-assignment", "high", r"(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|client[_-]?secret)\b\s*[:=]\s*[\"'][^\"'\n]{12,}[\"']", "hard-coded credential-like value"),
]

_STATIC_RULES: list[tuple[str, str, str, re.Pattern[str], str]] = [
    ("static.unsafe-yaml-load", "high", "py", re.compile(r"\byaml\.load\s*\((?![^\n]*Loader\s*=)"), "yaml.load without a safe Loader can execute arbitrary objects; use yaml.safe_load"),
    ("static.sql-string-format", "medium", "py", re.compile(r"(?:\.execute|cursor\.execute)\s*\(\s*(?:f[\"']|[\"'][^\"'\n]*[\"']\s*(?:%|\+))"), "SQL query built with string formatting; use parameterized queries"),
    ("static.subprocess-shell", "medium", "py", re.compile(r"\bsubprocess\.[A-Za-z_]+\([^\n]*shell\s*=\s*True"), "subprocess with shell=True; pass an argument list instead"),
    ("static.eval-exec", "medium", "py", re.compile(r"(?<![\w.])(?:eval|exec)\s*\("), "dynamic code execution; verify input is trusted or remove"),
    ("static.pickle-load", "medium", "py", re.compile(r"\b(?:pickle|cPickle|dill)\.loads?\s*\("), "pickle can execute code when loading untrusted data"),
    ("static.django-debug-true", "high", "py", re.compile(r"^\s*DEBUG\s*=\s*True\b"), "Django DEBUG=True exposes stack traces and settings; keep it False in production"),
    ("static.django-wildcard-hosts", "high", "py", re.compile(r"ALLOWED_HOSTS\s*=\s*\[[^\]]*[\"']\*[\"']"), "wildcard ALLOWED_HOSTS enables Host-header attacks"),
    ("static.js-innerhtml", "medium", "js", re.compile(r"\.innerHTML\s*\+?=(?!=)"), "innerHTML assignment can introduce XSS; prefer textContent"),
    ("static.js-dangerous-html", "medium", "js", re.compile(r"\bdangerouslySetInnerHTML\b"), "raw HTML injection in React requires a sanitizer and justification"),
    ("static.js-document-write", "low", "js", re.compile(r"\bdocument\.write\s*\("), "document.write can break pages and enable XSS"),
]

_SCAN_EXTS = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".dart", ".sh", ".bash", ".html", ".htm", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".env"}
_SKIP_EXT = {".md", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf", ".sqlite", ".db", ".lock"}


@dataclass
class HeaderAssessment:
    present: list[str] = field(default_factory=list)
    missing: list[dict[str, str]] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SecretScanner:
    def scan_text(self, text: str, path: str = "<memory>") -> list[Finding]:
        findings: list[Finding] = []
        for lineno, line in enumerate(text.splitlines(), start=1):
            if _SUPPRESS.search(line):
                continue
            for rule_id, severity, pattern, message in _SECRET_RULES:
                match = re.search(pattern, line)
                if not match:
                    continue
                if rule_id == "secret.generic-assignment" and _PLACEHOLDER.search(line):
                    continue
                findings.append(
                    Finding(
                        title=message,
                        severity=severity,
                        category="secret",
                        message=f"{message} ({rule_id}); rotate the credential and remove it from history if real.",
                        file=path,
                        line=lineno,
                        evidence=[f"{path}:{lineno}: {rule_id}"],
                        blocks_completion=severity in {"critical", "high"},
                    )
                )
        return findings


class StaticSecurityScanner:
    def scan_text(self, text: str, path: str = "<memory>") -> list[Finding]:
        ext = Path(path).suffix.lower()
        kind = "js" if ext in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"} else "py" if ext == ".py" else ""
        if not kind:
            return []
        findings: list[Finding] = []
        for lineno, line in enumerate(text.splitlines(), start=1):
            if _SUPPRESS.search(line):
                continue
            stripped = line.strip()
            if stripped.startswith(("#", "//", "*", "/*")):
                continue
            for rule_id, severity, rule_kind, pattern, message in _STATIC_RULES:
                if rule_kind != kind:
                    continue
                if pattern.search(line):
                    findings.append(
                        Finding(
                            title=message,
                            severity=severity,
                            category="static-security",
                            message=f"{message} ({rule_id})",
                            file=path,
                            line=lineno,
                            evidence=[f"{path}:{lineno}: {stripped[:200]}"],
                            blocks_completion=False,
                        )
                    )
        return findings


class SecurityScanner:
    def __init__(self, max_file_bytes: int = 800_000) -> None:
        self.secrets = SecretScanner()
        self.static = StaticSecurityScanner()
        self.max_file_bytes = max_file_bytes

    def scan_text(self, text: str, path: str = "<memory>") -> list[Finding]:
        seen: set[tuple[str, int, str]] = set()
        findings: list[Finding] = []
        for finding in self.secrets.scan_text(text, path) + self.static.scan_text(text, path):
            key = (finding.category, finding.line or 0, finding.title)
            if key not in seen:
                seen.add(key)
                findings.append(finding)
        return findings

    def _should_scan(self, path: Path) -> bool:
        name = path.name.lower()
        suffix = path.suffix.lower()
        if suffix in _SKIP_EXT:
            return False
        if suffix in _SCAN_EXTS or name.startswith(".env") or name in {"settings.py"}:
            return True
        return False

    def scan_file(self, path: str | Path, display_path: str | None = None) -> list[Finding]:
        file = Path(path)
        try:
            if not file.is_file() or file.stat().st_size > self.max_file_bytes:
                return []
        except OSError:
            return []
        if not self._should_scan(file):
            return []
        text = file.read_text(encoding="utf-8", errors="replace")
        return self.scan_text(text, display_path or file.as_posix())

    def scan_files(self, root: str | Path, paths: list[str] | None = None, *, skip_dirs: set[str] | None = None) -> list[Finding]:
        root_path = Path(root).expanduser().resolve()
        skip = set(skip_dirs or set()) | IGNORED_DIRS | {"tests", "test", "__tests__", "fixtures", "examples"}
        targets: list[tuple[Path, str]] = []
        if paths is not None:
            for item in paths:
                candidate = Path(item)
                full = candidate if candidate.is_absolute() else root_path / candidate
                if full.is_file():
                    targets.append((full, item.replace("\\", "/")))
                elif full.is_dir():
                    for dirpath, dirnames, filenames in os.walk(full):
                        dirnames[:] = [d for d in dirnames if d not in skip]
                        for name in filenames:
                            file = Path(dirpath) / name
                            targets.append((file, file.relative_to(root_path).as_posix()))
        else:
            for dirpath, dirnames, filenames in os.walk(root_path):
                dirnames[:] = sorted(d for d in dirnames if d not in skip)
                for name in sorted(filenames):
                    file = Path(dirpath) / name
                    targets.append((file, file.relative_to(root_path).as_posix()))
        findings: list[Finding] = []
        for file, display in targets:
            findings.extend(self.scan_file(file, display))
        return findings


class SecurityHeaders:
    """Checks presence of common protective response headers (best-practice baseline)."""

    def assess(self, headers: dict[str, str], *, https: bool = True) -> HeaderAssessment:
        lowered = {k.lower(): (v or "") for k, v in headers.items()}
        assessment = HeaderAssessment()
        checks = [
            ("content-security-policy", "Content-Security-Policy limits script injection impact", "medium"),
            ("x-content-type-options", "X-Content-Type-Options: nosniff stops MIME sniffing", "low"),
            ("referrer-policy", "Referrer-Policy prevents leaking URLs to third parties", "low"),
        ]
        for name, why, severity in checks:
            value = lowered.get(name, "").strip()
            if value and (name != "x-content-type-options" or "nosniff" in value.lower()):
                assessment.present.append(name)
            else:
                assessment.missing.append({"header": name, "why": why, "severity": severity})
                assessment.findings.append(
                    {
                        "title": f"Missing or weak {name} header",
                        "severity": severity,
                        "category": "headers",
                        "message": why,
                        "evidence": [f"{name}: {value or '<absent>'}"],
                    }
                )
        frame_ok = "frame-ancestors" in lowered.get("content-security-policy", "").lower() or "x-frame-options" in lowered
        if frame_ok:
            assessment.present.append("frame-ancestors/x-frame-options")
        else:
            assessment.missing.append({"header": "X-Frame-Options or CSP frame-ancestors", "why": "clickjacking protection", "severity": "medium"})
            assessment.findings.append(
                {"title": "No clickjacking protection header", "severity": "medium", "category": "headers", "message": "add X-Frame-Options or CSP frame-ancestors", "evidence": []}
            )
        if https:
            hsts = lowered.get("strict-transport-security", "")
            if hsts and "max-age=" in hsts.lower():
                assessment.present.append("strict-transport-security")
            else:
                assessment.missing.append({"header": "Strict-Transport-Security", "why": "forces HTTPS on future visits", "severity": "low"})
        return assessment
