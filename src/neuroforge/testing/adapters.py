"""Optional adapters for external security tools (OWASP ZAP, Schemathesis).

The binaries are not bundled. When they are absent, adapters return explicit
BLOCKED evidence rather than pretending a scan ran. Execution requires explicit
``authorized=True``, a non-production environment and a local URL unless remote
targets were explicitly allowed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any

from ..core.models import Evidence, TestStatus
from ..errors import PermissionDenied


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _is_local(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"}


def _authorize(url: str, *, authorized: bool, allow_remote: bool, env: dict[str, str] | None = None) -> None:
    env = env if env is not None else dict(os.environ)
    if env.get("NEUROFORGE_ENV", "").lower() in {"production", "prod"}:
        raise PermissionDenied("refusing active DAST/contract fuzzing: NEUROFORGE_ENV indicates production")
    if not authorized:
        raise PermissionDenied("active security scanning requires explicit authorization (authorized=True / --authorized)")
    if not url.startswith(("http://", "https://")):
        raise ValueError("target URL must be http(s)")
    remote_env = env.get("NEUROFORGE_ALLOW_REMOTE_DAST", "").strip().lower() in {"1", "true", "yes"}
    if not _is_local(url) and not (allow_remote or remote_env):
        raise PermissionDenied("remote target refused: only localhost is allowed unless allow_remote=True or NEUROFORGE_ALLOW_REMOTE_DAST=true")


class ZapBaselineAdapter:
    name = "OWASP ZAP"

    def __init__(self, binary: str | None = None, env: dict[str, str] | None = None) -> None:
        self.env = dict(env) if env is not None else dict(os.environ)
        self.binary = binary or self.env.get("NEUROFORGE_ZAP_BIN", "") or shutil.which("zap-baseline.py") or shutil.which("zap.sh") or shutil.which("zap.bat") or shutil.which("zap") or ""

    def capability(self) -> dict[str, Any]:
        return {"tool": self.name, "available": bool(self.binary and Path(self.binary).exists()), "binary": self.binary, "note": "External tool; not bundled or executed unless explicitly authorized."}

    def _command(self, url: str, json_report: Path, html_report: Path) -> list[str]:
        name = Path(self.binary).name.lower()
        if name.startswith("zap-baseline") or name == "zap-baseline.py":
            prefix = [sys.executable, self.binary] if self.binary.lower().endswith(".py") else [self.binary]
            return [*prefix, "-t", url, "-J", str(json_report), "-r", str(html_report), "-I"]
        return [self.binary, "-cmd", "-quickurl", url, "-quickout", str(json_report), "-quickprogress"]

    def scan(
        self,
        url: str,
        *,
        authorized: bool = False,
        allow_remote: bool = False,
        report_dir: str | Path | None = None,
        timeout: int = 300,
        env: dict[str, str] | None = None,
    ) -> Evidence:
        _authorize(url, authorized=authorized, allow_remote=allow_remote, env=env or self.env)
        if not self.binary:
            return Evidence(
                kind="security",
                name=f"{self.name} baseline scan",
                status=TestStatus.BLOCKED,
                expected="ZAP baseline scan executed against an authorized test target and high-risk alerts reviewed",
                actual="ZAP executable not found (set NEUROFORGE_ZAP_BIN or install ZAP); scan was not run",
                details={"tool": "zap", "scan_executed": False, "target": url, "capability": self.capability()},
            )
        base = Path(report_dir) if report_dir else Path(tempfile.mkdtemp(prefix="nf-zap-"))
        base.mkdir(parents=True, exist_ok=True)
        json_report, html_report = base / "zap-report.json", base / "zap-report.html"
        command = self._command(url, json_report, html_report)
        started = time.perf_counter()
        try:
            completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired:
            return Evidence(kind="security", name=f"{self.name} baseline scan", status=TestStatus.BLOCKED, expected="ZAP completes within timeout", actual=f"ZAP timed out after {timeout}s; result unknown", details={"tool": "zap", "scan_executed": True, "target": url, "timeout_seconds": timeout}, duration_ms=int((time.perf_counter() - started) * 1000))
        except OSError as exc:
            return Evidence(kind="security", name=f"{self.name} baseline scan", status=TestStatus.BLOCKED, expected="ZAP starts", actual=f"could not start ZAP: {type(exc).__name__}: {str(exc)[:160]}", details={"tool": "zap", "scan_executed": False, "target": url})
        duration_ms = int((time.perf_counter() - started) * 1000)
        counts = {"high": 0, "medium": 0, "low": 0, "informational": 0}
        report_parsed = False
        if json_report.exists():
            try:
                report = json.loads(json_report.read_text(encoding="utf-8"))
                for site in report.get("site", []) or []:
                    for alert in site.get("alerts", []) or []:
                        risk = str(alert.get("riskcode") or alert.get("risk") or "0").lower()
                        if risk in {"3", "high"}:
                            counts["high"] += 1
                        elif risk in {"2", "medium"}:
                            counts["medium"] += 1
                        elif risk in {"1", "low"}:
                            counts["low"] += 1
                        else:
                            counts["informational"] += 1
                report_parsed = True
            except (OSError, json.JSONDecodeError):
                report_parsed = False
        failed = completed.returncode not in {0} or counts["high"] > 0 or not report_parsed
        actual = f"exit {completed.returncode}; alerts high={counts['high']} medium={counts['medium']} low={counts['low']} info={counts['informational']}"
        if not report_parsed:
            actual += "; JSON report missing/unparseable (result is not a clean pass)"
        return Evidence(
            kind="security",
            name=f"{self.name} baseline scan",
            status=TestStatus.PASSED if not failed else TestStatus.FAILED,
            expected="ZAP completed with exit 0, a parseable report and no high-risk alerts",
            actual=actual,
            details={"tool": "zap", "scan_executed": True, "target": url, "returncode": completed.returncode, "alert_counts": counts, "report_json": str(json_report), "report_html": str(html_report), "report_parsed": report_parsed, "output_excerpt": (completed.stdout + "\n" + completed.stderr)[-1200:]},
            artifacts=[str(json_report), str(html_report)] if json_report.exists() else [],
            duration_ms=duration_ms,
        )


class SchemathesisAdapter:
    name = "Schemathesis"

    def __init__(self, binary: str | None = None, env: dict[str, str] | None = None) -> None:
        self.env = dict(env) if env is not None else dict(os.environ)
        self.binary = binary or self.env.get("NEUROFORGE_SCHEMATHESIS_BIN", "") or shutil.which("schemathesis") or ""

    def capability(self) -> dict[str, Any]:
        return {"tool": self.name, "available": bool(self.binary and Path(self.binary).exists()), "binary": self.binary, "note": "External CLI; optional and not bundled."}

    def run(
        self,
        spec_url: str,
        base_url: str,
        *,
        authorized: bool = False,
        allow_remote: bool = False,
        report_dir: str | Path | None = None,
        timeout: int = 300,
        checks: str = "all",
        env: dict[str, str] | None = None,
    ) -> Evidence:
        _authorize(base_url, authorized=authorized, allow_remote=allow_remote, env=env or self.env)
        if not spec_url.startswith(("http://", "https://", "file://")) and not Path(spec_url).exists():
            raise ValueError("spec_url must be an http(s)/file URL or an existing path")
        if not self.binary:
            return Evidence(
                kind="api",
                name=f"{self.name} property-based API checks",
                status=TestStatus.BLOCKED,
                expected="Schemathesis CLI executed against an authorized isolated API",
                actual="schemathesis CLI not found (set NEUROFORGE_SCHEMATHESIS_BIN or pip install schemathesis); checks were not run",
                details={"tool": "schemathesis", "scan_executed": False, "base_url": base_url, "spec": spec_url, "capability": self.capability()},
            )
        base = Path(report_dir) if report_dir else Path(tempfile.mkdtemp(prefix="nf-schemathesis-"))
        base.mkdir(parents=True, exist_ok=True)
        junit = base / "schemathesis-junit.xml"
        command = [self.binary, "run", spec_url, "--url", base_url, "--checks", checks, "--junit-xml", str(junit)]
        started = time.perf_counter()
        try:
            completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired:
            return Evidence(kind="api", name=f"{self.name} property-based API checks", status=TestStatus.BLOCKED, expected="Schemathesis finishes within timeout", actual=f"Schemathesis timed out after {timeout}s; result unknown", details={"tool": "schemathesis", "scan_executed": True, "base_url": base_url}, duration_ms=int((time.perf_counter() - started) * 1000))
        except OSError as exc:
            return Evidence(kind="api", name=f"{self.name} property-based API checks", status=TestStatus.BLOCKED, expected="Schemathesis starts", actual=f"could not start Schemathesis: {type(exc).__name__}: {str(exc)[:160]}", details={"tool": "schemathesis", "scan_executed": False})
        duration_ms = int((time.perf_counter() - started) * 1000)
        passed = completed.returncode == 0 and junit.exists()
        actual = f"exit {completed.returncode}" + ("" if junit.exists() else "; JUnit report missing (not a clean pass)")
        return Evidence(
            kind="api",
            name=f"{self.name} property-based API checks",
            status=TestStatus.PASSED if passed else TestStatus.FAILED,
            expected="Schemathesis exit 0 with a JUnit report and no failed checks",
            actual=actual,
            details={"tool": "schemathesis", "scan_executed": True, "base_url": base_url, "spec": spec_url, "returncode": completed.returncode, "junit_report": str(junit) if junit.exists() else "", "output_excerpt": (completed.stdout + "\n" + completed.stderr)[-1200:]},
            artifacts=[str(junit)] if junit.exists() else [],
            duration_ms=duration_ms,
        )


def external_security_capabilities() -> dict[str, Any]:
    zap = ZapBaselineAdapter().capability()
    schema = SchemathesisAdapter().capability()
    return {
        "zap": zap,
        "schemathesis": schema,
        "note": "Reported from local PATH/binary detection only; no external scan was executed.",
    }
