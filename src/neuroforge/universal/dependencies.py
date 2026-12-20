"""Polyglot dependency intelligence: recursive manifests, constraints, locks and installed versions.

Parsers are conservative: malformed manifests become structured notes instead of crashing
discovery. Range conflicts that need a full resolver are explicitly reported as unverified.
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ..workspace import IGNORED_DIRS


@dataclass
class DependencyRecord:
    ecosystem: str
    name: str
    spec: str
    manifest: str
    kind: str = "declared"  # declared | constraint | lock | transitive
    scope: str = "runtime"  # runtime | dev | optional | build | unknown
    exact_version: str | None = None
    installed_version: str | None = None
    dependency_path: list[str] = field(default_factory=list)
    parent: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DependencyConflict:
    ecosystem: str
    name: str
    reason: str
    values: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DependencyIntelReport:
    root: str
    dependencies: list[DependencyRecord] = field(default_factory=list)
    manifests: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    conflicts: list[DependencyConflict] = field(default_factory=list)
    cycles: list[list[str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    invalid_manifests: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "total": len(self.dependencies),
            "ecosystems": {eco: sum(1 for d in self.dependencies if d.ecosystem == eco) for eco in sorted({d.ecosystem for d in self.dependencies})},
            "manifests": self.manifests,
            "constraints": self.constraints,
            "dependencies": [d.to_dict() for d in self.dependencies],
            "conflicts": [c.to_dict() for c in self.conflicts],
            "cycles": self.cycles,
            "notes": self.notes,
            "invalid_manifests": self.invalid_manifests,
        }


_EXACT_VERSION = re.compile(r"^(?:===?)?\s*([0-9][A-Za-z0-9.+!_-]*)$")
_REQ_NAME = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]+\])?\s*(.*)$")


def exact_version(spec: str, *, ecosystem: str = "PyPI") -> str | None:
    value = spec.strip()
    if ecosystem == "PyPI":
        if value.startswith("==="):
            value = value[3:].strip()
        elif value.startswith("==") and "," not in value and "*" not in value:
            value = value[2:].strip()
        else:
            return None
    elif ecosystem == "npm":
        value = value.lstrip("=~^")
        if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][\w.-]+)?", value):
            return None
        return value
    elif ecosystem == "Pub":
        if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][\w.-]+)?", value):
            return None
        return value
    match = _EXACT_VERSION.match(value)
    return match.group(1) if match else None


def _norm_pypi(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _norm_ecosystem(name: str, ecosystem: str) -> str:
    return _norm_pypi(name) if ecosystem == "PyPI" else name.strip()


def _python_installed(name: str) -> str | None:
    try:
        from importlib import metadata

        return metadata.version(name)
    except Exception:
        return None


def _node_installed(root: Path, name: str) -> str | None:
    path = root / "node_modules" / name / "package.json"
    try:
        return str(json.loads(path.read_text(encoding="utf-8")).get("version") or "") or None
    except (OSError, ValueError, AttributeError):
        return None


def _dart_installed(root: Path, name: str) -> str | None:
    path = root / ".dart_tool" / "package_config.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        for package in data.get("packages", []):
            if package.get("name") == name:
                root_uri = str(package.get("rootUri") or "")
                version = None
                pubspec = Path(root_uri.replace("file://", "")) / "pubspec.yaml"
                if not pubspec.is_absolute():
                    pubspec = path.parent / pubspec
                text = pubspec.read_text(encoding="utf-8")
                match = re.search(r"^version:\s*([^\s#]+)", text, re.MULTILINE)
                version = match.group(1).strip("'\"") if match else None
                return version
    except (OSError, ValueError, AttributeError):
        pass
    return None


def _installed(root: Path, ecosystem: str, name: str) -> str | None:
    if ecosystem == "PyPI":
        return _python_installed(name)
    if ecosystem == "npm":
        return _node_installed(root, name)
    if ecosystem == "Pub":
        return _dart_installed(root, name)
    return None


def _parse_python_requirements(
    root: Path, manifest: Path, report: DependencyIntelReport, *, seen: set[Path], stack: list[Path], kind: str, scope: str = "runtime", chain: list[str] | None = None
) -> None:
    chain = list(chain or [])
    resolved = manifest.resolve()
    if resolved in stack:
        start = stack.index(resolved)
        report.cycles.append([p.relative_to(root).as_posix() for p in [*stack[start:], resolved]])
        return
    if resolved in seen:
        return
    seen.add(resolved)
    rel = manifest.relative_to(root).as_posix()
    dependency_path = [*chain, rel]
    if rel not in report.manifests:
        report.manifests.append(rel)
    try:
        raw_lines = manifest.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    stack = [*stack, resolved]
    for raw in raw_lines:
        line = raw.split(" #", 1)[0].split("\t#", 1)[0].strip()
        if not line or line.startswith("#"):
            continue
        include = re.match(r"^(?:-r|--requirement)\s*(?:=)?\s*(.+)$", line)
        constraint = re.match(r"^(?:-c|--constraint)\s*(?:=)?\s*(.+)$", line)
        if include or constraint:
            target_raw = (include or constraint).group(1).strip().strip("'\"")
            target = (manifest.parent / target_raw).resolve()
            try:
                target.relative_to(root)
            except ValueError:
                report.notes.append(f"{rel}: nested manifest leaves project root: {target_raw}")
                continue
            if not target.is_file():
                report.notes.append(f"{rel}: included manifest not found: {target_raw}")
                continue
            is_constraint = constraint is not None
            if is_constraint and target.relative_to(root).as_posix() not in report.constraints:
                report.constraints.append(target.relative_to(root).as_posix())
            _parse_python_requirements(
                root,
                target,
                report,
                seen=seen,
                stack=stack,
                kind="constraint" if is_constraint or kind == "constraint" else "declared",
                scope="constraint" if is_constraint or kind == "constraint" else scope,
                chain=dependency_path,
            )
            continue
        if line.startswith("-"):
            continue
        if ";" in line:
            line = line.split(";", 1)[0].strip()
        editable = line.startswith(("-e ", "--editable "))
        if editable:
            line = line.split(" ", 1)[1].strip
        if line.startswith(("git+", "http:", "https:", "file:")):
            report.notes.append(f"{rel}: external/editable dependency not resolved offline: {line[:100]}")
            continue
        match = _REQ_NAME.match(line)
        if not match:
            report.notes.append(f"{rel}: unrecognised requirement line: {line[:100]}")
            continue
        name = _norm_pypi(match.group(1))
        spec = match.group(3).split("--", 1)[0].strip() or "*"
        exact = exact_version(spec, ecosystem="PyPI") if spec != "*" else None
        report.dependencies.append(
            DependencyRecord(
                ecosystem="PyPI",
                name=name,
                spec=spec,
                manifest=rel,
                kind=kind,
                scope=scope,
                exact_version=exact,
                installed_version=_installed(root, "PyPI", name),
                dependency_path=dependency_path,
                parent=chain[-1] if chain else None,
            )
        )


def _parse_pyproject(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    project = data.get("project", {}) if isinstance(data, dict) else {}
    sections: list[tuple[list[Any], str]] = [
        (list(project.get("dependencies", []) or []), "runtime"),
    ]
    for group, values in (project.get("optional-dependencies", {}) or {}).items():
        sections.append((list(values or []), "dev" if "dev" in str(group).lower() or "test" in str(group).lower() else "optional"))
    for lines, scope in sections:
        for raw in lines:
            line = str(raw).split(";", 1)[0].strip()
            match = _REQ_NAME.match(line)
            if not match:
                continue
            name = _norm_pypi(match.group(1))
            spec = match.group(3).strip() or "*"
            report.dependencies.append(
                DependencyRecord("PyPI", name, spec, rel, scope=scope, exact_version=exact_version(spec, ecosystem="PyPI"), installed_version=_installed(root, "PyPI", name))
            )
    poetry = (data.get("tool", {}) or {}).get("poetry", {}) if isinstance(data, dict) else {}
    if isinstance(poetry, dict):
        for section, scope in (("dependencies", "runtime"), ("dev-dependencies", "dev"), ("group", "dev")):
            values = poetry.get(section, {}) if section != "group" else {}
            if section == "dependencies":
                values = {k: v for k, v in (values or {}).items() if k.lower() != "python"}
            for name, raw in (values or {}).items():
                spec = raw if isinstance(raw, str) else str(raw.get("version", "*")) if isinstance(raw, dict) else str(raw)
                norm = _norm_pypi(str(name))
                report.dependencies.append(
                    DependencyRecord("PyPI", norm, spec, rel, scope=scope, exact_version=exact_version(spec, ecosystem="PyPI"), installed_version=_installed(root, "PyPI", norm))
                )


def _parse_package_json(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        text = path.read_text(encoding="utf-8-sig")
        data = json.loads(text)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    for section, scope in (("dependencies", "runtime"), ("devDependencies", "dev"), ("peerDependencies", "optional"), ("optionalDependencies", "optional")):
        values = data.get(section, {}) if isinstance(data, dict) else {}
        if not isinstance(values, dict):
            continue
        for name, raw in values.items():
            spec = str(raw).strip()
            report.dependencies.append(
                DependencyRecord("npm", str(name), spec, rel, scope=scope, exact_version=exact_version(spec, ecosystem="npm"), installed_version=_installed(root, "npm", str(name)))
            )


def _parse_package_lock(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    packages = data.get("packages", {}) if isinstance(data, dict) else {}
    if isinstance(packages, dict) and packages:
        for key, meta in packages.items():
            if not key or not isinstance(meta, dict) or meta.get("link"):
                continue
            name = str(meta.get("name") or key.split("node_modules/")[-1])
            version = meta.get("version")
            if version:
                parent = rel if "/node_modules/" not in key else key.lstrip("./").split("/node_modules/")[0] or None
                report.dependencies.append(
                    DependencyRecord("npm", name, str(version), rel, kind="lock", scope="unknown", exact_version=str(version), parent=None, dependency_path=[rel] if parent is None else [rel, parent])
                )
    else:
        for name, meta in (data.get("dependencies", {}) or {}).items() if isinstance(data, dict) else []:
            if isinstance(meta, dict) and meta.get("version"):
                report.dependencies.append(DependencyRecord("npm", str(name), str(meta["version"]), rel, kind="lock", scope="unknown", exact_version=str(meta["version"])))


def _parse_pubspec(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
        if not isinstance(data, dict):
            raise ValueError("pubspec root must be a mapping")
    except (OSError, yaml.YAMLError, ValueError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    for section, scope in (("dependencies", "runtime"), ("dev_dependencies", "dev"), ("dependency_overrides", "optional")):
        values = data.get(section, {}) or {}
        if not isinstance(values, dict):
            continue
        for name, raw in values.items():
            if str(name) in {"flutter", "sdk", "flutter_test", "flutter_lints"} and (isinstance(raw, dict) and "sdk" in raw or str(name) in {"sdk", "flutter"}):
                continue
            if isinstance(raw, dict):
                spec = str(raw.get("version") or raw.get("git") or raw.get("path") or "*")
            else:
                spec = str(raw)
            report.dependencies.append(
                DependencyRecord("Pub", str(name), spec, rel, scope=scope, exact_version=exact_version(spec, ecosystem="Pub"), installed_version=_installed(root, "Pub", str(name)))
            )


def _parse_pubspec_lock(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
    except (OSError, yaml.YAMLError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    for name, meta in (data.get("packages", {}) or {}).items():
        if not isinstance(meta, dict):
            continue
        version = meta.get("version")
        if version:
            report.dependencies.append(DependencyRecord("Pub", str(name), str(version), rel, kind="lock", scope=str(meta.get("dependency") or "unknown"), exact_version=str(version)))


def _parse_yarn_lock(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    for match in re.finditer(r"^\"?(@?[^@\s\"',]+)@[^:]+:\s*\n\s+version:?\s+\"?([^\"\s]+)", text, re.MULTILINE):
        report.dependencies.append(DependencyRecord("npm", match.group(1), match.group(2), rel, kind="lock", scope="unknown", exact_version=match.group(2)))


def _parse_pnpm_lock(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
        packages = data.get("packages", {}) if isinstance(data, dict) else {}
        for key, _meta in (packages or {}).items():
            # /name@1.2.3 or /@scope/name@1.2.3
            raw = str(key).lstrip("/")
            if "(" in raw:
                raw = raw.split("(", 1)[0]
            name, _, version = raw.rpartition("@")
            if not name or not version or not name.strip("/"):
                continue
            report.dependencies.append(DependencyRecord("npm", name.lstrip("/"), version, rel, kind="lock", scope="unknown", exact_version=version))
        if isinstance(data, dict):
            report.manifests.append(rel)
    except (OSError, yaml.YAMLError, UnicodeDecodeError, AttributeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})


def _parse_lock_toml(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    ecosystem = "PyPI" if path.name == "poetry.lock" else "crates.io" if path.name == "uv.lock" else "Cargo"
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    if path.name == "uv.lock":
        ecosystem = "PyPI"
    for item in data.get("package", []) if isinstance(data, dict) else []:
        if not isinstance(item, dict) or not item.get("name") or not item.get("version"):
            continue
        report.dependencies.append(DependencyRecord(ecosystem, str(item["name"]), str(item["version"]), rel, kind="lock", scope="unknown", exact_version=str(item["version"])))


def _parse_go_mod(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    in_block = False
    for line in text.splitlines():
        stripped = line.split("//", 1)[0].strip()
        if stripped.startswith("require ("):
            in_block = True
            continue
        if in_block and stripped == ")":
            in_block = False
            continue
        if stripped.startswith("require ") and "(" not in stripped:
            stripped = stripped[len("require ") :].strip()
        elif not in_block:
            continue
        parts = stripped.split()
        if len(parts) >= 2:
            report.dependencies.append(DependencyRecord("Go", parts[0], parts[1], rel, exact_version=parts[1].lstrip("v") or None))


def _parse_cargo_manifest(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    for section, scope in (("dependencies", "runtime"), ("dev-dependencies", "dev"), ("build-dependencies", "build")):
        for name, raw in (data.get(section, {}) or {}).items():
            spec = raw if isinstance(raw, str) else str(raw.get("version", "*")) if isinstance(raw, dict) else str(raw)
            report.dependencies.append(DependencyRecord("crates.io", str(name), spec, rel, scope=scope, exact_version=exact_version(spec, ecosystem="npm")))


def _parse_composer(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    for section, scope in (("require", "runtime"), ("require-dev", "dev")):
        for name, raw in (data.get(section, {}) or {}).items():
            if str(name).lower() == "php":
                continue
            spec = str(raw).strip()
            report.dependencies.append(DependencyRecord("Packagist", str(name), spec, rel, scope=scope, exact_version=spec.lstrip("v^~") if re.fullmatch(r"v?\d+\.\d+\.\d+", spec) else None))


def _parse_ruby_gemfile(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    for match in re.finditer(r"^\s*gem\s+['\"]([^'\"]+)['\"](?:\s*,\s*['\"]([^'\"]+)['\"])?", text, re.MULTILINE):
        spec = match.group(2) or "*"
        report.dependencies.append(DependencyRecord("RubyGems", match.group(1), spec, rel, exact_version=exact_version(spec.lstrip("~>"), ecosystem="npm")))


def _parse_xml_deps(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        import xml.etree.ElementTree as ET

        tree = ET.parse(path)
        root_el = tree.getroot()
    except Exception as exc:
        report.invalid_manifests.append({"manifest": rel, "error": f"{type(exc).__name__}: {exc}"})
        return
    report.manifests.append(rel)
    if path.name == "pom.xml":
        for dep in root_el.iter():
            if dep.tag.split("}")[-1] != "dependency":
                continue
            values = {child.tag.split("}")[-1]: (child.text or "").strip() for child in dep}
            if values.get("groupId") and values.get("artifactId"):
                name = f"{values['groupId']}:{values['artifactId']}"
                spec = values.get("version", "*")
                report.dependencies.append(DependencyRecord("Maven", name, spec, rel, scope="dev" if values.get("scope") == "test" else "runtime", exact_version=exact_version(spec, ecosystem="npm")))
    else:
        for dep in root_el.iter():
            if dep.tag.split("}")[-1] == "PackageReference" and dep.attrib.get("Include"):
                spec = dep.attrib.get("Version") or next((child.attrib.get("Version") for child in dep if child.attrib.get("Version")), "*")
                report.dependencies.append(DependencyRecord("NuGet", dep.attrib["Include"], spec, rel, exact_version=exact_version(spec, ecosystem="npm")))


def _parse_gradle(root: Path, path: Path, report: DependencyIntelReport) -> None:
    rel = path.relative_to(root).as_posix()
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        report.invalid_manifests.append({"manifest": rel, "error": str(exc)})
        return
    report.manifests.append(rel)
    for match in re.finditer(r"\b(implementation|api|testImplementation|androidTestImplementation|compileOnly)\s*\(?\s*['\"]([^:'\"]+):([^:'\"]+):([^'\")]+)['\"]", text):
        report.dependencies.append(DependencyRecord("Maven", f"{match.group(2)}:{match.group(3)}", match.group(4), rel, scope="dev" if "test" in match.group(1).lower() else "runtime", exact_version=match.group(4) if re.fullmatch(r"\d[\w.-]*", match.group(4)) else None))


def inventory_dependencies(root: str | Path) -> DependencyIntelReport:
    """Discover declared, constraint and lock dependencies across supported ecosystems."""
    root_path = Path(root).expanduser().resolve()
    if not root_path.is_dir():
        raise FileNotFoundError(f"project root does not exist: {root_path}")
    report = DependencyIntelReport(root=str(root_path))
    seen_req: set[Path] = set()
    manifests: list[Path] = []
    for current, dirs, files in os.walk(root_path):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and d not in {"node_modules", "target", ".dart_tool", ".gradle"})
        base = Path(current)
        for name in sorted(files):
            lower = name.lower()
            if lower.endswith((".txt", ".in")) and (lower.startswith("requirements") or lower.startswith("constraints") or "requirements" in base.name.lower() or "constraints" in base.name.lower()):
                manifests.append(base / name)
            elif lower in {"pyproject.toml", "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "pubspec.yaml", "pubspec.lock", "poetry.lock", "uv.lock", "go.mod", "cargo.toml", "cargo.lock", "composer.json", "gemfile", "pom.xml", "build.gradle", "build.gradle.kts"} or lower.endswith((".csproj", ".fsproj")):
                manifests.append(base / name)
    # Process shallow manifests first so included files inherit the real dependency chain.
    ordered_manifests = sorted(set(manifests), key=lambda p: (len(p.relative_to(root_path).parts), p.relative_to(root_path).as_posix().lower()))
    for path in ordered_manifests:
        lower = path.name.lower()
        rel = path.relative_to(root_path).as_posix()
        try:
            if lower.endswith((".txt", ".in")):
                is_constraint = "constraints" in lower or "constraint" in path.parent.name.lower()
                if is_constraint and rel not in report.constraints:
                    report.constraints.append(rel)
                _parse_python_requirements(root_path, path, report, seen=seen_req, stack=[], kind="constraint" if is_constraint else "declared", scope="constraint" if is_constraint else "runtime")
            elif lower == "pyproject.toml":
                _parse_pyproject(root_path, path, report)
            elif lower == "package.json":
                _parse_package_json(root_path, path, report)
            elif lower == "package-lock.json":
                _parse_package_lock(root_path, path, report)
            elif lower == "pnpm-lock.yaml":
                _parse_pnpm_lock(root_path, path, report)
            elif lower == "yarn.lock":
                _parse_yarn_lock(root_path, path, report)
            elif lower == "pubspec.yaml":
                _parse_pubspec(root_path, path, report)
            elif lower == "pubspec.lock":
                _parse_pubspec_lock(root_path, path, report)
            elif lower in {"poetry.lock", "uv.lock", "cargo.lock"}:
                _parse_lock_toml(root_path, path, report)
            elif lower == "go.mod":
                _parse_go_mod(root_path, path, report)
            elif lower == "cargo.toml":
                _parse_cargo_manifest(root_path, path, report)
            elif lower == "composer.json":
                _parse_composer(root_path, path, report)
            elif lower == "gemfile":
                _parse_ruby_gemfile(root_path, path, report)
            elif lower in {"pom.xml"} or lower.endswith((".csproj", ".fsproj")):
                _parse_xml_deps(root_path, path, report)
            elif lower in {"build.gradle", "build.gradle.kts"}:
                _parse_gradle(root_path, path, report)
        except Exception as exc:  # malformed ecosystems stay isolated
            report.invalid_manifests.append({"manifest": rel, "error": f"{type(exc).__name__}: {exc}"})
    # Deduplicate identical records (same manifest/name/spec/kind/scope).
    unique: dict[tuple[Any, ...], DependencyRecord] = {}
    for dep in report.dependencies:
        key = (dep.ecosystem, dep.name, dep.manifest, dep.spec, dep.kind, dep.scope)
        unique.setdefault(key, dep)
    report.dependencies = sorted(unique.values(), key=lambda d: (d.ecosystem, d.name, d.manifest, d.kind))
    report.manifests = sorted(set(report.manifests))
    report.constraints = sorted(set(report.constraints))

    # Exact-pin conflicts and constraint contradictions (full range solving is not claimed).
    by_pkg: dict[tuple[str, str], list[DependencyRecord]] = {}
    for dep in report.dependencies:
        if dep.exact_version and dep.kind in {"declared", "constraint"}:
            by_pkg.setdefault((dep.ecosystem, dep.name), []).append(dep)
    for (ecosystem, name), records in by_pkg.items():
        versions = sorted({r.exact_version for r in records if r.exact_version})
        kinds = {r.kind for r in records}
        if len(versions) > 1 and ("constraint" in kinds or len({r.scope for r in records}) == 1):
            report.conflicts.append(
                DependencyConflict(
                    ecosystem,
                    name,
                    "conflicting exact constraints/declarations" if "constraint" in kinds else "conflicting exact declarations for the same scope",
                    [{"manifest": r.manifest, "spec": r.spec, "kind": r.kind, "scope": r.scope} for r in records],
                )
            )
    # Installed version differs from exact declaration: report as note, not automatically a conflict (lock can be stale).
    mismatches = []
    for dep in report.dependencies:
        if dep.kind == "declared" and dep.exact_version and dep.installed_version and dep.installed_version != dep.exact_version:
            mismatches.append(f"{dep.ecosystem}:{dep.name} declared {dep.exact_version} but installed {dep.installed_version} ({dep.manifest})")
    if mismatches:
        report.notes.extend(mismatches[:20])
    if report.dependencies and not report.constraints:
        report.notes.append("No constraints file was referenced; declared ranges are not resolved transitively offline.")
    return report


__all__ = ["DependencyConflict", "DependencyIntelReport", "DependencyRecord", "exact_version", "inventory_dependencies"]
