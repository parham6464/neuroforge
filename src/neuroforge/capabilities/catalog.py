"""Trusted capability alternatives and isolated proof-of-concept builders.

Research is offline by default: the catalog records official documentation
URLs, licenses, maintenance and compatibility, but never installs packages or
executes fetched code. Network research is opt-in through existing research
providers, not required for these built-in alternatives.
"""

from __future__ import annotations

from .models import CapabilityAlternative, CapabilityGap, CapabilityPoc

_TOML_ADAPTER = '''# ruff: noqa
"""Acquired parser.toml adapter: stdlib tomllib only, no I/O or network."""
import datetime
import tomllib


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    return value


def execute(action, payload):
    if action != "parse":
        return {"ok": False, "data": None, "diagnostics": [f"unsupported action: {action}"]}
    text = (payload or {}).get("text")
    if not isinstance(text, str):
        return {"ok": False, "data": None, "diagnostics": ["payload.text must be a string"]}
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        return {"ok": False, "data": None, "diagnostics": [f"invalid TOML: {exc}"]}
    return {"ok": True, "data": _jsonable(data), "diagnostics": []}
'''

_TOML_CONFORMANCE = '''import importlib.util
import pathlib

spec = importlib.util.spec_from_file_location("adapter", pathlib.Path(__file__).with_name("adapter.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

valid = mod.execute("parse", {"text": "[project]\\nname = 'demo'\\n[tool.demo]\\nenabled = true\\ncount = 2\\n"})
assert valid["ok"] is True, valid
assert valid["data"]["project"]["name"] == "demo"
assert valid["data"]["tool"]["demo"]["enabled"] is True
assert valid["data"]["tool"]["demo"]["count"] == 2

invalid = mod.execute("parse", {"text": "[project\\nname = 'broken'\\n"})
assert invalid["ok"] is False and invalid["diagnostics"], invalid
assert "toml" in invalid["diagnostics"][0].lower() or "line" in invalid["diagnostics"][0].lower()

missing = mod.execute("parse", {})
assert missing["ok"] is False and missing["diagnostics"]

unsupported = mod.execute("compile", {"text": "x = 1"})
assert unsupported["ok"] is False
'''

_YAML_ADAPTER = '''# ruff: noqa
"""Acquired parser.yaml adapter: safe_load only, no object construction."""
import datetime
import yaml


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    return value


def execute(action, payload):
    if action != "parse":
        return {"ok": False, "data": None, "diagnostics": [f"unsupported action: {action}"]}
    text = (payload or {}).get("text")
    if not isinstance(text, str):
        return {"ok": False, "data": None, "diagnostics": ["payload.text must be a string"]}
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return {"ok": False, "data": None, "diagnostics": [f"invalid YAML: {exc}"]}
    return {"ok": True, "data": _jsonable(data), "diagnostics": []}
'''

_YAML_CONFORMANCE = '''import importlib.util
import pathlib

spec = importlib.util.spec_from_file_location("adapter", pathlib.Path(__file__).with_name("adapter.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

valid = mod.execute("parse", {"text": "service:\\n  name: demo\\n  ports: [80, 443]\\n"})
assert valid["ok"] is True, valid
assert valid["data"]["service"]["name"] == "demo"
assert valid["data"]["service"]["ports"] == [80, 443]

invalid = mod.execute("parse", {"text": "service: [unclosed\\n"})
assert invalid["ok"] is False and invalid["diagnostics"], invalid

unsafe = mod.execute("parse", {"text": "x: !!python/object/apply:os.system ['echo unsafe']\\n"})
assert unsafe["ok"] is False and unsafe["diagnostics"], unsafe
'''


class CapabilityCatalog:
    """Deterministic, offline catalog of trusted alternatives and POCs."""

    def alternatives_for(self, gap: CapabilityGap) -> list[CapabilityAlternative]:
        target = (gap.target or gap.gap_id).lower()
        if "toml" in gap.gap_id.lower() or target == "toml" or "toml" in gap.description.lower():
            return [
                CapabilityAlternative(
                    name="Python standard library tomllib",
                    strategy="reuse_native_tool",
                    source="https://docs.python.org/3/library/tomllib.html",
                    license="PSF-2.0",
                    maintenance="Python core standard library (maintained with Python 3.11+)",
                    compatibility="Python >= 3.11; read-only TOML 1.0 parsing; no third-party install",
                    security_notes="stdlib parser, no eval, no external I/O; adapter imports only datetime and tomllib",
                    trusted=True,
                    selected=True,
                    rationale="Official zero-dependency parser already available in the project's supported Python range.",
                ),
                CapabilityAlternative(
                    name="Third-party tomli package",
                    strategy="integrate_library",
                    source="https://pypi.org/project/tomli/",
                    license="MIT",
                    maintenance="Maintained community backport for older Python versions",
                    compatibility="Adds a dependency; unnecessary on Python >= 3.11",
                    security_notes="Would require dependency and license review before installation",
                    trusted=True,
                    selected=False,
                    rationale="Useful only if Python < 3.11 support becomes required.",
                ),
            ]
        if "yaml" in gap.gap_id.lower() or target == "yaml" or "yaml" in gap.description.lower():
            return [
                CapabilityAlternative(
                    name="PyYAML safe_load",
                    strategy="integrate_library",
                    source="https://pyyaml.org/wiki/PyYAMLDocumentation",
                    license="MIT",
                    maintenance="Existing project dependency; maintained",
                    compatibility="Already declared as NeuroForge dependency; safe_load avoids arbitrary object construction",
                    security_notes="Only yaml.safe_load is allowed; unsafe loaders are rejected by security review",
                    trusted=True,
                    selected=True,
                    rationale="Reuses the existing dependency in safe mode without installation.",
                ),
            ]
        return [
            CapabilityAlternative(
                name="Existing universal adapters and native tools",
                strategy="compose_adapters",
                source="local:neuroforge.universal.registry",
                license="MIT (NeuroForge)",
                maintenance="Built-in adapters maintained in this repository",
                compatibility="Depends on detected language/framework and available native toolchain",
                security_notes="No installation performed; capability remains unverified until a POC passes",
                trusted=True,
                selected=False,
                rationale="Default composition path; no synthetic adapter is invented without a trusted implementation.",
            )
        ]

    def poc_for(self, gap: CapabilityGap, alternative: CapabilityAlternative) -> CapabilityPoc | None:
        gid = gap.gap_id.lower()
        if gid == "parser.toml" and alternative.selected:
            return CapabilityPoc(
                adapter_source=_TOML_ADAPTER,
                conformance_source=_TOML_CONFORMANCE,
                fixture_files={"sample.toml": "[project]\nname = 'demo'\n"},
                metadata={
                    "strategy": "reuse_native_tool+build_internal_adapter",
                    "allowed_imports": ["datetime", "tomllib"],
                    "dependencies": [],
                    "installation_requirements": [],
                    "permissions": ["read.project"],
                    "security_classification": "low",
                    "maturity_level": 2,
                    "maturity_label": "L2 Parsing",
                    "maturity_status": "SUPPORTED",
                    "limitations": ["Read-only TOML 1.0 parsing; no TOML writing or schema validation."],
                    "supported_versions": {"python": ">=3.11", "toml": "1.0"},
                },
            )
        if gid == "parser.yaml" and alternative.selected:
            return CapabilityPoc(
                adapter_source=_YAML_ADAPTER,
                conformance_source=_YAML_CONFORMANCE,
                fixture_files={"sample.yaml": "service:\n  name: demo\n"},
                metadata={
                    "strategy": "integrate_library+build_internal_adapter",
                    "allowed_imports": ["datetime", "yaml"],
                    "dependencies": ["pyyaml>=6.0"],
                    "installation_requirements": [],
                    "permissions": ["read.project"],
                    "security_classification": "low",
                    "maturity_level": 2,
                    "maturity_label": "L2 Parsing",
                    "maturity_status": "SUPPORTED",
                    "limitations": ["Safe YAML parsing only; unsafe tags and arbitrary Python objects are rejected."],
                    "supported_versions": {"python": ">=3.11", "yaml": "safe_load"},
                },
            )
        return None


__all__ = ["CapabilityCatalog"]
