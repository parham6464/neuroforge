"""Controlled adaptive capability acquisition engine.

A capability is acquired through a persisted 12-stage lifecycle. POCs are
created in an isolated temporary directory, validated in a subprocess, security
reviewed with AST checks, explicitly approved, installed atomically under
``.neuroforge/capabilities/installed`` and only then registered/activated.
Failed attempts clean up and never leave partial installed or registry state.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from ..core.models import new_id, utc_now
from ..universal.discovery import discover_inventory
from ..workspace import IGNORED_DIRS, safe_slug
from .catalog import CapabilityCatalog
from .models import (
    ACQUISITION_STAGES,
    AcquisitionRun,
    CapabilityAlternative,
    CapabilityGap,
    CapabilityGapCategory,
    CapabilityLifecycle,
    CapabilityPoc,
    CapabilityRecord,
    CapabilityStatus,
)
from .registry import CapabilityRegistry


class CapabilityUnavailable(RuntimeError):
    """Raised when a requested capability is not active, missing or tampered with."""


_DANGEROUS_CALLS = {"eval", "exec", "compile", "__import__", "open", "input", "breakpoint"}
_DANGEROUS_TEXT = re.compile(r"\b(?:subprocess|socket|urllib|requests|ctypes|pickle|os\.system|os\.popen|eval\s*\(|exec\s*\(|__import__\s*\()")


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".nf-cap-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class CapabilityAcquisitionEngine:
    def __init__(self, project_root: str | Path, *, state_dir: str | Path | None = None, catalog: CapabilityCatalog | None = None) -> None:
        self.root = Path(project_root).expanduser().resolve()
        self.state_dir = Path(state_dir) if state_dir else self.root / ".neuroforge"
        self.capabilities_dir = self.state_dir / "capabilities"
        self.registry = CapabilityRegistry(self.state_dir)
        self.catalog = catalog or CapabilityCatalog()

    @property
    def acquisitions_dir(self) -> Path:
        return self.capabilities_dir / "acquisitions"

    @property
    def installed_root(self) -> Path:
        return self.capabilities_dir / "installed"

    @property
    def backups_dir(self) -> Path:
        return self.capabilities_dir / "backups"

    # ------------------------------------------------------------------ discovery
    def detect_gaps(self, *, request: str = "", inventory: Any = None, max_files: int = 5000) -> list[CapabilityGap]:
        gaps: list[CapabilityGap] = []
        lowered = (request or "").lower()
        seen_ext: dict[str, list[str]] = {"toml": [], "yaml": []}
        scanned = 0
        for current, dirs, names in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and d not in {".git", ".neuroforge", "node_modules", ".venv", "venv", "dist", "build", "target", "vendor"})
            for name in sorted(names):
                scanned += 1
                if scanned > max_files:
                    break
                suffix = Path(name).suffix.lower()
                if suffix == ".toml" and len(seen_ext["toml"]) < 5:
                    seen_ext["toml"].append((Path(current) / name).relative_to(self.root).as_posix())
                elif suffix in {".yaml", ".yml"} and len(seen_ext["yaml"]) < 5:
                    seen_ext["yaml"].append((Path(current) / name).relative_to(self.root).as_posix())
            if scanned > max_files:
                break
        for ext, gid, title, kind in (
            ("toml", "parser.toml", "Parse and validate TOML configuration files", "parser"),
            ("yaml", "parser.yaml", "Parse YAML safely with safe_load", "parser"),
        ):
            if (seen_ext[ext] or ext in lowered) and self.registry.find_active(gid) is None:
                evidence = [f"{len(seen_ext[ext])} {ext.upper()} file(s) observed", *[f"file: {p}" for p in seen_ext[ext][:3]]]
                if ext in lowered:
                    evidence.append(f"request mentions {ext.upper()}")
                gaps.append(
                    CapabilityGap(
                        gap_id=gid,
                        category=CapabilityGapCategory.MISSING_PARSER,
                        description=f"No active {ext.upper()} parser capability is registered; {title.lower()}.",
                        capability_kind=kind,
                        target=ext,
                        evidence=evidence,
                        source="project_scan",
                        metadata={"detected_files": seen_ext[ext]},
                    )
                )
        inv = inventory
        if inv is None:
            try:
                inv = discover_inventory(self.root)
            except Exception:
                inv = None
        if inv is not None:
            for tool in getattr(inv, "tools", []) or []:
                if not getattr(tool, "available", False) and getattr(tool, "required", False):
                    gid = f"runtime.{safe_slug(getattr(tool, 'name', 'tool'), 50)}"
                    if any(g.gap_id == gid for g in gaps):
                        continue
                    gaps.append(
                        CapabilityGap(
                            gap_id=gid,
                            category=CapabilityGapCategory.MISSING_RUNTIME,
                            description=f"Required native tool '{getattr(tool, 'name', 'tool')}' is not available in this environment.",
                            capability_kind="runtime",
                            target=str(getattr(tool, "name", "tool")),
                            evidence=[f"tool {getattr(tool, 'name', 'tool')} unavailable from {getattr(tool, 'source', 'discovery')}"],
                            source="inventory",
                            required_approval=True,
                            metadata={"tool": getattr(tool, "name", "tool"), "notes": getattr(tool, "notes", "")},
                        )
                    )
        return gaps

    # ------------------------------------------------------------------ persistence
    def _save_run(self, run: AcquisitionRun) -> Path:
        self.acquisitions_dir.mkdir(parents=True, exist_ok=True)
        path = self.acquisitions_dir / f"{run.acquisition_id}.json"
        _atomic_write(path, json.dumps(run.to_dict(), indent=2, ensure_ascii=False) + "\n")
        return path

    def load_acquisition(self, acquisition_id: str) -> AcquisitionRun:
        path = self.acquisitions_dir / f"{safe_slug(acquisition_id, 80)}.json"
        if not path.is_file():
            raise KeyError(f"unknown acquisition: {acquisition_id}")
        return AcquisitionRun.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def list_acquisitions(self) -> list[dict[str, Any]]:
        if not self.acquisitions_dir.is_dir():
            return []
        rows = []
        for path in sorted(self.acquisitions_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                rows.append({"acquisition_id": data.get("acquisition_id"), "gap_id": (data.get("gap") or {}).get("gap_id"), "status": data.get("status"), "summary": data.get("summary"), "updated_at": data.get("updated_at")})
            except (OSError, ValueError):
                continue
        return rows

    # ------------------------------------------------------------------ security/conformance
    @staticmethod
    def _security_review(source: str, allowed_imports: list[str]) -> dict[str, Any]:
        findings: list[str] = []
        checks: list[str] = []
        allowed = {item.split(".", 1)[0] for item in allowed_imports}
        try:
            tree = ast.parse(source)
            checks.append("AST parse passed")
        except SyntaxError as exc:
            return {"approved": False, "checks": ["AST parse failed"], "findings": [f"syntax error: {exc}"], "reviewer": "deterministic AST security reviewer"}
        imports: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.extend(alias.name.split(".", 1)[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.append((node.module or "").split(".", 1)[0])
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _DANGEROUS_CALLS:
                findings.append(f"forbidden call: {node.func.id}() at line {node.lineno}")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"system", "popen", "spawn", "execv", "eval", "exec"}:
                findings.append(f"forbidden process/dynamic call: .{node.func.attr}() at line {node.lineno}")
        disallowed = sorted({item for item in imports if item not in allowed})
        if disallowed:
            findings.append(f"imports outside allowlist: {', '.join(disallowed)}")
        checks.append(f"import allowlist enforced: {sorted(allowed)}")
        for lineno, line in enumerate(source.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#") or stripped.startswith('"""') or stripped.startswith("'''"):
                continue
            if _DANGEROUS_TEXT.search(line):
                findings.append(f"dangerous token at line {lineno}")
        checks.append("no network, subprocess, filesystem or dynamic-execution tokens")
        return {"approved": not findings, "checks": checks, "findings": findings, "reviewer": "deterministic AST security reviewer", "allowed_imports": sorted(allowed)}

    @staticmethod
    def _run_conformance(poc: CapabilityPoc, workdir: Path) -> dict[str, Any]:
        _atomic_write(workdir / "adapter.py", poc.adapter_source)
        _atomic_write(workdir / "conformance_test.py", poc.conformance_source)
        for rel, content in poc.fixture_files.items():
            _atomic_write(workdir / rel, content)
        env = os.environ.copy()
        env.update({"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"})
        try:
            completed = subprocess.run(
                [sys.executable, "conformance_test.py"],
                cwd=str(workdir),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                env=env,
                shell=False,
            )
            passed = completed.returncode == 0
            output = ((completed.stdout or "") + "\n" + (completed.stderr or "")).strip()
            return {"passed": passed, "exit_code": completed.returncode, "output_tail": output[-1500:], "command": "python conformance_test.py (isolated temp dir)", "duration_ms": None}
        except (OSError, subprocess.SubprocessError) as exc:
            return {"passed": False, "exit_code": -1, "output_tail": f"{type(exc).__name__}: {exc}", "command": "python conformance_test.py (isolated temp dir)", "error": str(exc)}

    # ------------------------------------------------------------------ acquisition
    def _plan_for_tool_gap(self, gap: CapabilityGap) -> dict[str, Any]:
        tool = gap.target or gap.metadata.get("tool") or gap.gap_id
        return {
            "tool": tool,
            "executed": False,
            "requires_approval": True,
            "steps": [
                f"Confirm '{tool}' is actually required for the requested verification and no equivalent local version exists.",
                f"Review the official {tool} installation documentation for this operating system and supported versions.",
                "Present the exact install command, source, version and environment changes for explicit user approval.",
                "Only after approval, install with a safe package manager or official installer (never curl-pipe-shell).",
                f"Verify the installed '{tool}' version and run an isolated native conformance probe before claiming L4 support.",
            ],
            "alternative_verification": "If installation is unavailable or declined, report the runtime check BLOCKED and offer static/alternative checks without calling them runtime tests.",
            "approval_boundary": "NeuroForge does not automatically install privileged tools or modify the environment.",
        }

    def acquire(
        self,
        gap: CapabilityGap,
        *,
        approve: bool = False,
        activate: bool = True,
        poc: CapabilityPoc | None = None,
        version: str = "1.0.0",
    ) -> AcquisitionRun:
        run = AcquisitionRun(gap=gap, version=version)
        run.add_stage(CapabilityLifecycle.CAPABILITY_GAP_DETECTED, "passed", evidence=gap.evidence or [gap.description], details={"source": gap.source})
        self._save_run(run)

        # 2. Classification
        run.add_stage(CapabilityLifecycle.GAP_CLASSIFIED, "passed", evidence=[f"category={gap.category}", f"kind={gap.capability_kind or 'unknown'}"], details={"category": gap.category, "required_approval": gap.required_approval})
        self._save_run(run)

        # 3. Alternatives
        alternatives = self.catalog.alternatives_for(gap)
        run.alternatives = [alt.to_dict() for alt in alternatives]
        run.add_stage(CapabilityLifecycle.ALTERNATIVES_DISCOVERED, "passed" if alternatives else "failed", evidence=[f"{alt.name} [{alt.strategy}]" for alt in alternatives], details={"count": len(alternatives)})
        self._save_run(run)

        # Privileged/external tool gaps never auto-install; produce an approval plan only.
        if gap.category in {CapabilityGapCategory.MISSING_RUNTIME, CapabilityGapCategory.MISSING_COMPILER, CapabilityGapCategory.MISSING_OS_TOOL, CapabilityGapCategory.MISSING_EXTERNAL_SERVICE}:
            plan = self._plan_for_tool_gap(gap)
            run.installation_plan = plan
            run.add_stage(CapabilityLifecycle.SOURCES_VALIDATED, "passed", evidence=["official installation documentation must be reviewed before any environment change", "offline catalog only; no remote script executed"])
            run.add_stage(CapabilityLifecycle.IMPLEMENTATION_DESIGNED, "blocked_requires_approval", evidence=[f"installation plan prepared for {plan['tool']}"], details={"plan": plan})
            run.status = "requires_approval"
            run.summary = f"Installation plan prepared for {plan['tool']}; privileged environment change was not executed and requires explicit approval."
            self._save_run(run)
            return run

        # 4. Sources validated (offline provenance catalog; no untrusted execution).
        trusted = [alt for alt in alternatives if alt.trusted and alt.source]
        run.add_stage(
            CapabilityLifecycle.SOURCES_VALIDATED,
            "passed" if trusted else "failed",
            evidence=[f"{alt.name}: source={alt.source}; license={alt.license}; maintenance={alt.maintenance}" for alt in trusted],
            details={"validation_mode": "offline trusted catalog; network not required"},
        )
        if not trusted:
            run.status = "no_alternative"
            run.summary = "No trusted alternative source could be validated; no changes were made."
            self._save_run(run)
            return run

        selected = next((alt for alt in trusted if alt.selected), trusted[0])
        selected_poc = poc or self.catalog.poc_for(gap, selected)
        design = {
            "strategy": selected_poc.metadata.get("strategy", selected.strategy) if selected_poc else selected.strategy,
            "alternative": selected.name,
            "source": selected.source,
            "license": selected.license,
            "adapter_contract": "execute(action: str, payload: dict) -> {'ok': bool, 'data': any, 'diagnostics': list[str]}",
            "required_dependencies": list(selected_poc.metadata.get("dependencies", [])) if selected_poc else [],
            "installation_requirements": list(selected_poc.metadata.get("installation_requirements", [])) if selected_poc else [],
            "permissions": list(selected_poc.metadata.get("permissions", ["read.project"])) if selected_poc else ["read.project"],
            "security_classification": selected_poc.metadata.get("security_classification", "low") if selected_poc else "medium",
            "known_limitations": list(selected_poc.metadata.get("limitations", ["No POC implementation is registered for this gap."])) if selected_poc else ["No POC implementation is registered for this gap."],
            "approval_required_for_install": False,
        }
        run.implementation_design = design
        run.add_stage(CapabilityLifecycle.IMPLEMENTATION_DESIGNED, "passed" if selected_poc else "no_poc", evidence=[f"strategy={design['strategy']}", f"dependencies={design['required_dependencies']}", f"permissions={design['permissions']}"], details=design)
        self._save_run(run)
        if selected_poc is None:
            run.status = "no_alternative"
            run.summary = "A proposal exists, but no trusted isolated POC builder is available for this gap; capability was not registered."
            self._save_run(run)
            return run

        # 6. Isolated POC (temp dir outside the project tree).
        workdir = Path(tempfile.mkdtemp(prefix="nf-capability-poc-"))
        run.add_stage(CapabilityLifecycle.ISOLATED_POC_CREATED, "passed", evidence=["POC created in an isolated temporary directory", f"fixture_files={sorted(selected_poc.fixture_files)}"], details={"isolated": True})
        self._save_run(run)
        snapshot: dict[str, Any] | None = None
        installed_dir: Path | None = None
        try:
            # 7. Conformance in a real subprocess.
            conformance = self._run_conformance(selected_poc, workdir)
            run.conformance = conformance
            run.add_stage(
                CapabilityLifecycle.CONFORMANCE_TESTS_EXECUTED,
                "passed" if conformance["passed"] else "failed",
                evidence=[conformance["command"], f"exit_code={conformance['exit_code']}", conformance["output_tail"][-400:]],
                details={"passed": conformance["passed"]},
            )
            self._save_run(run)
            if not conformance["passed"]:
                run.status = "conformance_failed"
                run.summary = "Isolated conformance tests failed; POC discarded and nothing registered or installed."
                self._save_run(run)
                return run

            # 8. Security review of generated adapter.
            allowed_imports = list(selected_poc.metadata.get("allowed_imports", []))
            security = self._security_review(selected_poc.adapter_source, allowed_imports)
            run.security_review = security
            run.add_stage(
                CapabilityLifecycle.SECURITY_REVIEWED,
                "passed" if security["approved"] else "failed",
                evidence=security["checks"] + security["findings"],
                details={"approved": security["approved"]},
            )
            self._save_run(run)
            if not security["approved"]:
                run.status = "security_rejected"
                run.summary = "Security review rejected the generated adapter; POC discarded and nothing registered."
                self._save_run(run)
                return run

            # 9. Explicit approval gate.
            if not approve:
                run.add_stage(CapabilityLifecycle.CAPABILITY_APPROVED, "awaiting_approval", evidence=["all isolated checks passed; installation waits for explicit approve=True"])
                run.status = "awaiting_approval"
                run.summary = "POC passed conformance and security review; awaiting explicit approval before installation/registration."
                self._save_run(run)
                return run
            run.add_stage(CapabilityLifecycle.CAPABILITY_APPROVED, "passed", evidence=["explicit approve=True supplied by caller"])

            # 10. Atomic installation + registration with registry snapshot for rollback.
            snapshot = self.registry.snapshot()
            backup_path = self.backups_dir / f"{run.acquisition_id}.json"
            _atomic_write(backup_path, json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n")
            run.backup_file = str(backup_path)
            installed_dir = (self.installed_root / gap.gap_id / version).resolve()
            installed_dir.relative_to(self.installed_root.resolve())
            installed_dir.mkdir(parents=True, exist_ok=True)
            adapter_path = installed_dir / "adapter.py"
            _atomic_write(adapter_path, selected_poc.adapter_source)
            adapter_sha = _sha256_file(adapter_path)
            metadata_path = installed_dir / "metadata.json"
            _atomic_write(metadata_path, json.dumps({"capability_id": gap.gap_id, "version": version, "acquisition_id": run.acquisition_id, "gap": gap.to_dict(), "design": design, "conformance": conformance, "security_review": security}, indent=2, ensure_ascii=False) + "\n")
            rel_files = [adapter_path.relative_to(self.capabilities_dir).as_posix(), metadata_path.relative_to(self.capabilities_dir).as_posix()]
            run.installed_files = rel_files
            maturity_level = int(selected_poc.metadata.get("maturity_level", 2))
            maturity = {
                "level": maturity_level,
                "label": selected_poc.metadata.get("maturity_label", f"L{maturity_level}"),
                "status": selected_poc.metadata.get("maturity_status", "SUPPORTED"),
                "evidence": ["isolated conformance subprocess passed", "security review approved", "adapter executed in isolation"],
                "tested_at": utc_now(),
            }
            record = CapabilityRecord(
                capability_id=gap.gap_id,
                version=version,
                title=selected.name,
                description=gap.description,
                category=gap.capability_kind or "capability",
                languages=[gap.target] if gap.target else [],
                frameworks=[],
                supported_versions=dict(selected_poc.metadata.get("supported_versions", {})),
                adapter_implementation=adapter_path.relative_to(self.capabilities_dir).as_posix(),
                dependencies=list(design["required_dependencies"]),
                installation_requirements=list(design["installation_requirements"]),
                permissions=list(design["permissions"]),
                security_classification=str(design["security_classification"]),
                known_limitations=list(design["known_limitations"]),
                conformance=conformance,
                evidence_refs=[run.acquisition_id, "docs/evidence/polyglot_conformance.json"],
                maturity_level=maturity_level,
                maturity=maturity,
                status=CapabilityStatus.PROPOSED.value,
                compatibility_status="compatible_pending_activation",
                installed_files=rel_files,
                adapter_sha256=adapter_sha,
                acquisition_id=run.acquisition_id,
                source="acquired",
                alternatives=[alt.to_dict() for alt in alternatives],
            )
            self.registry.register(record)
            run.add_stage(CapabilityLifecycle.CAPABILITY_REGISTERED, "passed", evidence=[f"registered {gap.gap_id}@{version}", f"adapter_sha256={adapter_sha}"], details={"installed_files": rel_files})

            # 11. Maturity reassessed only from executed evidence.
            verified = self.registry.mark_verified(
                gap.gap_id,
                version,
                conformance=conformance,
                security_review=security,
                maturity_level=maturity_level,
                evidence_refs=[run.acquisition_id, f"acquisition:{run.acquisition_id}", "isolated-conformance-subprocess"],
                adapter_sha256=adapter_sha,
                installed_files=rel_files,
                limitations=list(design["known_limitations"]),
                maturity=maturity,
            )
            run.add_stage(CapabilityLifecycle.MATURITY_REASSESSED, "passed", evidence=[f"official level L{maturity_level} {maturity['label']} [{maturity['status']}]", "based on passed isolated conformance, not declaration"], details=maturity)

            # 12. Monitoring + activation.
            if activate:
                final_record = self.registry.activate(gap.gap_id, version)
                run.status = "active"
            else:
                final_record = self.registry.get(gap.gap_id, version) or verified
                run.status = "verified"
            run.registry_record = final_record.to_dict()
            run.add_stage(CapabilityLifecycle.CAPABILITY_MONITORED, "passed", evidence=[f"status={final_record.status}", "monitoring: re-run conformance on version/environment changes; disable/rollback on failure"], details={"last_verification": final_record.last_verification, "failure_count": len(final_record.failure_history)})
            run.summary = f"Acquired {gap.gap_id}@{version}: conformance passed, security approved, registered and {final_record.status.lower()}."
            self._save_run(run)
            return run
        except Exception as exc:
            # Roll back any partially installed files/registry changes; never leave unsafe partial state.
            if snapshot is not None:
                try:
                    self.registry.restore(snapshot)
                except Exception:
                    pass
            if installed_dir is not None and installed_dir.exists():
                shutil.rmtree(installed_dir, ignore_errors=True)
            run.status = "failed"
            run.summary = f"Acquisition failed and was rolled back: {type(exc).__name__}: {exc}"
            run.add_stage(CapabilityLifecycle.CAPABILITY_REGISTERED, "failed", evidence=[run.summary])
            self._save_run(run)
            return run
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    # ------------------------------------------------------------------ reuse and rollback
    def execute(self, capability_id: str, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        record = self.registry.find_active(capability_id)
        if record is None:
            raise CapabilityUnavailable(f"no active capability registered for {capability_id}")
        adapter_path = (self.capabilities_dir / record.adapter_implementation).resolve()
        try:
            adapter_path.relative_to(self.capabilities_dir.resolve())
        except ValueError as exc:
            raise CapabilityUnavailable("installed adapter path escapes capability state directory") from exc
        if not adapter_path.is_file():
            raise CapabilityUnavailable(f"installed adapter file is missing for {capability_id}")
        if record.adapter_sha256 and _sha256_file(adapter_path) != record.adapter_sha256:
            raise CapabilityUnavailable(f"installed adapter hash mismatch for {capability_id}; rollback/disable recommended")
        module_name = f"neuroforge_acquired_{safe_slug(capability_id, 40)}_{safe_slug(record.version, 20)}"
        spec = importlib.util.spec_from_file_location(module_name, adapter_path)
        if spec is None or spec.loader is None:
            raise CapabilityUnavailable(f"cannot load adapter for {capability_id}")
        try:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            entry = getattr(module, "execute", None)
            if not callable(entry):
                raise CapabilityUnavailable(f"adapter for {capability_id} has no execute(action, payload) entry point")
            result = entry(action, dict(payload or {}))
            if not isinstance(result, dict) or "ok" not in result:
                raise CapabilityUnavailable(f"adapter for {capability_id} returned an invalid result contract")
            return result
        except CapabilityUnavailable:
            raise
        except Exception as exc:
            return {"ok": False, "data": None, "diagnostics": [f"adapter execution error: {type(exc).__name__}: {exc}"]}

    def rollback(self, acquisition_id: str) -> dict[str, Any]:
        run = self.load_acquisition(acquisition_id)
        if run.status == "rolled_back":
            return {"rolled_back": True, "acquisition_id": acquisition_id, "already_rolled_back": True, "removed_files": []}
        record = self.registry.get(run.gap.gap_id, run.version)
        removed: list[str] = []
        if record is not None:
            for rel in record.installed_files:
                target = (self.capabilities_dir / rel).resolve()
                try:
                    target.relative_to(self.installed_root.resolve())
                except ValueError:
                    continue
                if target.is_file():
                    target.unlink()
                    removed.append(rel)
            cap_dir = (self.installed_root / run.gap.gap_id / run.version).resolve()
            try:
                cap_dir.relative_to(self.installed_root.resolve())
                if cap_dir.is_dir():
                    shutil.rmtree(cap_dir, ignore_errors=True)
            except ValueError:
                pass
            disabled = self.registry.disable(run.gap.gap_id, run.version, reason=f"rolled back acquisition {acquisition_id}")
            disabled = self.registry._update(run.gap.gap_id, run.version, installed_files=[], adapter_sha256="", compatibility_status="rolled_back")
            run.registry_record = disabled.to_dict()
        run.installed_files = []
        run.status = "rolled_back"
        run.summary = f"Rolled back acquisition {acquisition_id}; installed files removed and capability disabled."
        self._save_run(run)
        return {"rolled_back": True, "acquisition_id": acquisition_id, "capability_id": run.gap.gap_id, "version": run.version, "removed_files": removed, "registry_status": "DISABLED"}


__all__ = ["CapabilityAcquisitionEngine", "CapabilityUnavailable"]
