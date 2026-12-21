"""Dependency inventory and OSV.dev vulnerability lookup.

Offline scanning only lists manifests. Vulnerability claims are made only from a
successful online OSV batch response for pinned versions; unpinned ranges and
failed lookups are reported as unknown, never clean.
"""

from __future__ import annotations

import json
import re
import time
import tomllib
import urllib.error
import urllib.request
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ..core.models import Finding

OSV_BATCH_URL = "https://api.osv.dev/v1/querybatch"
_UA = "NeuroForge/0.2 (+https://github.com/parham6464/neuroforge)"
_EXACT = re.compile(r"^\s*(?:===?)?\s*([0-9][A-Za-z0-9.+!-]*)\s*$")


@dataclass
class Dependency:
    ecosystem: str  # PyPI | npm | Pub
    name: str
    version: str | None
    spec: str
    manifest: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def pinned(self) -> bool:
        return bool(self.version)

    def osv_query(self) -> dict[str, Any] | None:
        if not self.version:
            return None
        return {"package": {"name": self.name, "ecosystem": self.ecosystem}, "version": self.version}


@dataclass
class DependencyReport:
    root: str
    scanned_at: str
    online: bool
    service_status: str  # not_run | ok | partial | failed
    message: str = ""
    total_dependencies: int = 0
    pinned_dependencies: int = 0
    unpinned_dependencies: int = 0
    ecosystems: dict[str, int] = field(default_factory=dict)
    manifests: list[str] = field(default_factory=list)
    queried: list[dict[str, Any]] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    unresolved_references: list[str] = field(default_factory=list)
    reference_edges: list[str] = field(default_factory=list)
    result_state: str = "NOT_EXECUTED"

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "scanned_at": self.scanned_at,
            "online": self.online,
            "service_status": self.service_status,
            "message": self.message,
            "total_dependencies": self.total_dependencies,
            "pinned_dependencies": self.pinned_dependencies,
            "unpinned_dependencies": self.unpinned_dependencies,
            "ecosystems": self.ecosystems,
            "manifests": self.manifests,
            "unresolved_references": self.unresolved_references,
            "reference_edges": self.reference_edges,
            "result_state": self.result_state,
            "queried": self.queried,
            "findings": [finding.to_dict() for finding in self.findings],
            "notes": self.notes,
        }


def _version_from_spec(spec: str) -> str | None:
    value = spec.strip()
    if value.startswith("==") and "," not in value and "*" not in value:
        value = value[2:]
        match = _EXACT.match(value)
        return match.group(1) if match else None
    if re.match(r"^[0-9][A-Za-z0-9.+!-]*$", value):
        return value
    return None


def _clean_requirement(line: str) -> str:
    return line.split("#", 1)[0].strip()


_REQUIREMENT_INCLUDE = re.compile(r"^\s*(-r|--requirement|-c|--constraint)(?:\s+|=)(.+?)\s*$", re.IGNORECASE)


@dataclass
class _RequirementsInventory:
    dependencies: list[Dependency] = field(default_factory=list)
    constraints: dict[str, str] = field(default_factory=dict)
    manifests: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    edges: list[str] = field(default_factory=list)


def _collect_python_requirements(root_path: Path) -> _RequirementsInventory:
    """Follow nested -r/--requirement and -c/--constraint references within the project root.

    Constraint files are traversed and recorded (and their pins extracted) but they do not
    inflate the direct dependency inventory: a constraint only bounds a requirement.
    """
    result = _RequirementsInventory()
    seeds: list[tuple[Path, bool]] = [(path, False) for path in sorted(root_path.glob("requirements*.txt"))]
    req_dir = root_path / "requirements"
    if req_dir.is_dir():
        seeds.extend((path, False) for path in sorted(req_dir.glob("*.txt")))
    queue: deque[tuple[Path, bool]] = deque(seeds)
    visited: set[tuple[Path, bool]] = set()
    while queue:
        raw_manifest, is_constraint = queue.popleft()
        manifest = raw_manifest.resolve()
        try:
            manifest.relative_to(root_path)
        except ValueError:
            result.unresolved.append(f"{manifest} (outside project root)")
            continue
        state_key = (manifest, is_constraint)
        if state_key in visited or not manifest.is_file():
            continue
        visited.add(state_key)
        rel = manifest.relative_to(root_path).as_posix()
        if rel not in result.manifests:
            result.manifests.append(rel)
        try:
            lines = manifest.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError as exc:
            result.unresolved.append(f"{rel} (unreadable: {type(exc).__name__})")
            continue
        for raw in lines:
            line = _clean_requirement(raw)
            if not line:
                continue
            include = _REQUIREMENT_INCLUDE.match(line)
            if include:
                directive = include.group(1).lower()
                target = include.group(2).strip().strip('"').strip("'")
                if not target or target.startswith(("http://", "https://", "git+", "file:")):
                    continue
                resolved = (manifest.parent / target).resolve()
                try:
                    target_rel = resolved.relative_to(root_path).as_posix()
                except ValueError:
                    result.unresolved.append(f"{rel} -> {target} (outside project root)")
                    continue
                if not resolved.is_file():
                    result.unresolved.append(f"{rel} -> {target_rel} (missing)")
                    continue
                result.edges.append(f"{rel} -> {target_rel}")
                next_constraint = is_constraint or directive in {"-c", "--constraint"}
                if (resolved, next_constraint) not in visited:
                    queue.append((resolved, next_constraint))
                continue
            if line.startswith(("-", "git+", "http:", "https:", "file:")):
                continue
            # Strip environment markers for version extraction; keep the raw spec in evidence.
            requirement_part = line.split(";", 1)[0].strip()
            match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]+\])?\s*(.*)$", requirement_part)
            if not match:
                continue
            name = match.group(1).lower().replace("_", "-")
            spec = match.group(3).strip()
            if is_constraint:
                result.constraints[name] = spec or "*"
                continue
            version = _version_from_spec(spec) if spec.startswith("==") else None
            result.dependencies.append(Dependency("PyPI", name, version, spec or "*", rel))
    result.manifests = sorted(set(result.manifests))
    return result


def inventory(root: str | Path, *, return_requirements: bool = False) -> Any:
    root_path = Path(root).expanduser().resolve()
    found: list[Dependency] = []
    if not root_path.is_dir():
        raise FileNotFoundError(f"project root does not exist: {root_path}")

    # ---- Python requirements files, including nested -r/--requirement and -c/constraint references.
    requirements_inventory = _collect_python_requirements(root_path)
    found.extend(requirements_inventory.dependencies)

    # ---- pyproject.toml
    pyproject = root_path / "pyproject.toml"
    if pyproject.is_file():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            project = data.get("project", {}) if isinstance(data, dict) else {}
            for line in project.get("dependencies", []) or []:
                match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]+\])?\s*(.*)$", str(line).strip())
                if not match:
                    continue
                name = match.group(1).lower().replace("_", "-")
                spec = match.group(3).strip()
                version = _version_from_spec(spec) if spec.startswith("==") else None
                found.append(Dependency("PyPI", name, version, spec or "*", "pyproject.toml"))
        except (OSError, tomllib.TOMLDecodeError):
            pass

    # ---- package-lock.json / package.json
    lock = root_path / "package-lock.json"
    seen_npm: set[str] = set()
    if lock.is_file():
        try:
            data = json.loads(lock.read_text(encoding="utf-8"))
            packages = data.get("packages", {}) if isinstance(data, dict) else {}
            if isinstance(packages, dict) and packages:
                for key, meta in packages.items():
                    if not key or not isinstance(meta, dict) or meta.get("link"):
                        continue
                    name = meta.get("name") or key.split("node_modules/")[-1]
                    version = meta.get("version")
                    if name and version:
                        found.append(Dependency("npm", str(name), str(version), f"lock:{version}", "package-lock.json"))
                        seen_npm.add(str(name))
            else:
                deps = data.get("dependencies", {}) if isinstance(data, dict) else {}
                for name, meta in (deps.items() if isinstance(deps, dict) else []):
                    if isinstance(meta, dict) and meta.get("version"):
                        found.append(Dependency("npm", str(name), str(meta["version"]), f"lock:{meta['version']}", "package-lock.json"))
                        seen_npm.add(str(name))
        except (OSError, json.JSONDecodeError):
            pass
    pkg = root_path / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
            for section in ("dependencies", "devDependencies", "optionalDependencies"):
                deps = data.get(section, {}) if isinstance(data, dict) else {}
                for name, raw_spec in (deps.items() if isinstance(deps, dict) else []):
                    if name in seen_npm:
                        continue
                    spec = str(raw_spec).strip()
                    version = spec if re.match(r"^\d+\.\d+\.\d+(?:[-+][\w.-]+)?$", spec) else None
                    found.append(Dependency("npm", str(name), version, spec, "package.json"))
        except (OSError, json.JSONDecodeError):
            pass

    # ---- pubspec.yaml
    pubspec = root_path / "pubspec.yaml"
    if pubspec.is_file():
        try:
            data = yaml.safe_load(pubspec.read_text(encoding="utf-8")) or {}
            for section in ("dependencies", "dev_dependencies"):
                deps = data.get(section, {}) if isinstance(data, dict) else {}
                if not isinstance(deps, dict):
                    continue
                for name, spec in deps.items():
                    if str(name) == "flutter" or name == "sdk":
                        continue
                    spec_text = str(spec) if not isinstance(spec, dict) else str(spec.get("version", ""))
                    if not spec_text:
                        continue
                    match = re.search(r"\b(\d+\.\d+\.\d+(?:[-+][\w.-]+)?)\b", spec_text)
                    exact = spec_text.strip() == (match.group(1) if match else "")
                    found.append(Dependency("Pub", str(name), match.group(1) if (match and exact) else None, spec_text, "pubspec.yaml"))
        except (OSError, yaml.YAMLError):
            pass

    unique: dict[tuple[str, str, str | None, str], Dependency] = {}
    for item in found:
        key = (item.ecosystem, item.name, item.version, item.spec)
        if key not in unique:
            unique[key] = item
    deps = sorted(unique.values(), key=lambda d: (d.ecosystem, d.name, d.version or "", d.manifest))
    if return_requirements:
        return deps, requirements_inventory
    return deps


def _severity_from_osv(vuln: dict[str, Any]) -> str:
    db = vuln.get("database_specific") if isinstance(vuln.get("database_specific"), dict) else {}
    label = str(db.get("severity") or "").strip().lower()
    mapping = {"critical": "critical", "high": "high", "moderate": "medium", "medium": "medium", "low": "low"}
    if label in mapping:
        return mapping[label]
    for item in vuln.get("severity") or []:
        if not isinstance(item, dict):
            continue
        score = item.get("score")
        if isinstance(score, (int, float)) and not isinstance(score, bool):
            value = float(score)
            return "critical" if value >= 9 else "high" if value >= 7 else "medium" if value >= 4 else "low"
    return "medium"


def _call_osv(payload: dict[str, Any], url: str, timeout: int) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": _UA},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read(5_000_000).decode("utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise ValueError("OSV response was not a JSON object")
    return data


class DependencyScanner:
    def __init__(self, *, timeout: int = 20, osv_url: str = OSV_BATCH_URL, batch_size: int = 100) -> None:
        self.timeout = timeout
        self.osv_url = osv_url
        self.batch_size = max(1, min(batch_size, 1000))

    def scan(self, root: str | Path, *, online: bool = False) -> DependencyReport:
        root_path = Path(root).expanduser().resolve()
        deps, req_inventory = inventory(root_path, return_requirements=True)
        manifests = sorted(set(req_inventory.manifests) | {d.manifest for d in deps})
        report = DependencyReport(
            root=str(root_path),
            scanned_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            online=online,
            service_status="not_run",
            total_dependencies=len(deps),
            pinned_dependencies=sum(1 for d in deps if d.pinned),
            unpinned_dependencies=sum(1 for d in deps if not d.pinned),
            ecosystems={},
            manifests=manifests,
            unresolved_references=list(req_inventory.unresolved),
            reference_edges=list(req_inventory.edges),
        )
        for dep in deps:
            report.ecosystems[dep.ecosystem] = report.ecosystems.get(dep.ecosystem, 0) + 1
        for unresolved in report.unresolved_references:
            report.notes.append(f"Unresolved requirements reference: {unresolved}. Coverage is incomplete; do not treat missing entries as absent.")
        if report.total_dependencies == 0:
            report.message = "No dependencies found after scanning supported manifests and following nested requirements references."
            report.notes.append("An empty inventory is not evidence that the project has no dependencies; inspect referenced files and installed environment independently.")
            report.result_state = "INSUFFICIENT_EVIDENCE" if (manifests or report.unresolved_references) else "NOT_DETECTED"
            return report
        if not online:
            report.service_status = "not_run"
            report.result_state = "NOT_EXECUTED"
            report.message = f"Resolved {report.total_dependencies} dependency entries from {len(manifests)} manifest(s); No vulnerability claim is made because online OSV lookup was not requested."
            report.notes.append("Re-run with online enabled to query OSV.dev for pinned versions; unpinned ranges are skipped and reported as unknown.")
            return report
        pinned = [d for d in deps if d.pinned]
        if not pinned:
            report.service_status = "ok"
            report.result_state = "NOT_DETECTED"
            report.message = "No exact-pinned dependencies were available to query; unpinned ranges are unknown, not clean."
            return report
        report.queried = [{"ecosystem": d.ecosystem, "name": d.name, "version": d.version} for d in pinned]
        failures: list[str] = []
        finding_keys: set[tuple[str, str, str]] = set()
        for offset in range(0, len(pinned), self.batch_size):
            batch = pinned[offset : offset + self.batch_size]
            payload = {"queries": [d.osv_query() for d in batch]}
            try:
                data = _call_osv(payload, self.osv_url, self.timeout)
            except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
                failures.append(f"{type(exc).__name__}: {str(exc)[:160]}")
                continue
            results = data.get("results")
            if not isinstance(results, list) or len(results) != len(batch):
                failures.append("OSV response shape mismatch (results length did not match queries)")
                continue
            for dep, item in zip(batch, results, strict=False):
                vulns = item.get("vulns", []) if isinstance(item, dict) else []
                for vuln in vulns if isinstance(vulns, list) else []:
                    if not isinstance(vuln, dict):
                        continue
                    vuln_id = str(vuln.get("id") or "OSV-unknown")
                    key = (dep.name, dep.version or "", vuln_id)
                    if key in finding_keys:
                        continue
                    finding_keys.add(key)
                    severity = _severity_from_osv(vuln)
                    summary = " ".join(str(vuln.get("summary") or vuln.get("details") or "OSV advisory").split())[:280]
                    aliases = ", ".join(str(a) for a in (vuln.get("aliases") or [])[:4])
                    refs = [str(r["url"]) for r in (vuln.get("references") or []) if isinstance(r, dict) and r.get("url")][:4]
                    evidence = [f"OSV:{vuln_id}", f"{dep.ecosystem}:{dep.name}=={dep.version} ({dep.manifest})"] + ([f"aliases: {aliases}"] if aliases else []) + refs
                    report.findings.append(
                        Finding(
                            title=f"Vulnerable dependency: {dep.name}=={dep.version} ({vuln_id})",
                            severity=severity,
                            category="dependency",
                            message=summary,
                            evidence=evidence,
                            file=dep.manifest,
                            blocks_completion=severity in {"critical", "high"},
                        )
                    )
        if failures and not report.findings:
            report.service_status = "failed"
            report.result_state = "INSUFFICIENT_EVIDENCE"
        elif failures:
            report.service_status = "partial"
            report.result_state = "INSUFFICIENT_EVIDENCE"
        else:
            report.service_status = "ok"
            report.result_state = "FINDINGS" if report.findings else "ACTUAL_ZERO_FINDINGS"
        if failures:
            report.message = "OSV lookup failed for at least one batch; vulnerability status is incomplete/unknown for those packages."
            report.notes.append("Lookup errors: " + "; ".join(failures[:3]))
        elif report.findings:
            report.message = f"OSV returned {len(report.findings)} advisory finding(s) for pinned dependencies."
        else:
            report.message = f"OSV returned no advisories for {len(pinned)} pinned dependenc{'y' if len(pinned) == 1 else 'ies'}; this is not proof of security."
        if report.unpinned_dependencies:
            report.notes.append(f"{report.unpinned_dependencies} dependency range(s) are unpinned and were not queried; resolve exact installed versions and re-run.")
        report.notes.append("OSV advisories depend on public database freshness; review each advisory and upgrade/patch with tests.")
        return report


def dependency_capability() -> dict[str, str]:
    return {"inventory": "built-in (requirements*.txt, pyproject.toml, package.json/package-lock.json, pubspec.yaml)", "vulnerability_source": "OSV.dev batch API (explicit online opt-in)", "offline": "inventory only; no vulnerability claim"}
