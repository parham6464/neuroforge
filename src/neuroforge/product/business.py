"""Business/product intelligence and traceable business-rule test generation.

This module separates explicit requirements, implied requirements, standard
expectations, optional features, hypotheses and unverified assumptions. Every
generated business test is traceable to project evidence or explicitly marked
as a hypothesis requiring confirmation.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

import yaml

from ..core.models import RequirementCategory, utc_now
from ..intelligence.codebase import CodebaseIndex
from ..workspace import IGNORED_DIRS, safe_slug
from .requirements import ProductIntelligence


def _rule_id(raw: str, fallback: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", raw.strip()).strip("-._")
    return (value or fallback)[:70]


class RequirementKind(str, Enum):
    EXPLICIT_REQUIREMENT = "EXPLICIT_REQUIREMENT"
    IMPLIED_REQUIREMENT = "IMPLIED_REQUIREMENT"
    STANDARD_EXPECTATION = "STANDARD_EXPECTATION"
    OPTIONAL_FEATURE = "OPTIONAL_FEATURE"
    HYPOTHESIS = "HYPOTHESIS"
    UNVERIFIED_ASSUMPTION = "UNVERIFIED_ASSUMPTION"


@dataclass
class ClassifiedRequirement:
    id: str
    statement: str
    kind: str
    source: list[str] = field(default_factory=list)
    rationale: str = ""
    confidence: str = "medium"
    coverage: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DomainEntity:
    name: str
    source: str
    fields: list[str] = field(default_factory=list)
    relationships: list[str] = field(default_factory=list)
    classification: str = RequirementKind.STANDARD_EXPECTATION.value

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class WorkflowModel:
    name: str
    domain: str
    states: list[str] = field(default_factory=list)
    transitions: list[dict[str, Any]] = field(default_factory=list)
    source: str = ""
    classification: str = RequirementKind.STANDARD_EXPECTATION.value

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)


@dataclass
class BusinessRule:
    id: str
    statement: str
    classification: str
    source: str = ""
    source_line: int | None = None
    module: str = ""
    function: str = ""
    cases: list[dict[str, Any]] = field(default_factory=list)
    traceable: bool = False
    symbol_verified: bool = False
    verification_status: str = "requires_confirmation"
    invariant_type: str = "behavior"
    rationale: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BusinessIntelligenceReport:
    root: str
    request: str
    generated_at: str = field(default_factory=utc_now)
    domains: list[dict[str, Any]] = field(default_factory=list)
    requirements: list[ClassifiedRequirement] = field(default_factory=list)
    entities: list[DomainEntity] = field(default_factory=list)
    workflows: list[WorkflowModel] = field(default_factory=list)
    rules: list[BusinessRule] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)
    missing_information: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "request": self.request,
            "generated_at": self.generated_at,
            "domains": self.domains,
            "requirements": [item.to_dict() for item in self.requirements],
            "entities": [item.to_dict() for item in self.entities],
            "workflows": [item.to_dict() for item in self.workflows],
            "rules": [item.to_dict() for item in self.rules],
            "open_questions": self.open_questions,
            "missing_information": self.missing_information,
            "evidence": self.evidence,
            "counts_by_kind": {kind.value: sum(1 for r in self.requirements if r.kind == kind.value) for kind in RequirementKind},
        }

    def to_markdown(self) -> str:
        lines = [
            "# Business & Product Intelligence Report",
            "",
            f"- **Root:** `{self.root}`",
            f"- **Request:** {self.request}",
            f"- **Detected domains:** {', '.join(d.get('domain', '') for d in self.domains) or 'none confidently detected'}",
            "",
            "## Requirement classification",
            "| Kind | Count |",
            "|---|---|",
        ]
        counts = {kind: sum(1 for r in self.requirements if r.kind == kind.value) for kind in RequirementKind}
        for kind in RequirementKind:
            lines.append(f"| `{kind.value}` | {counts[kind]} |")
        lines += ["", "### Requirements", "| Kind | Requirement | Source |", "|---|---|---|"]
        for req in self.requirements:
            lines.append(f"| `{req.kind}` | {req.statement.replace('|', '/')[:180]} | {', '.join(req.source).replace('|', '/')[:120] or '—'} |")
        lines += ["", "## Domain entities", "| Entity | Source | Fields | Classification |", "|---|---|---|---|"]
        for entity in self.entities:
            lines.append(f"| {entity.name} | {entity.source} | {', '.join(entity.fields)[:120] or '—'} | `{entity.classification}` |")
        lines += ["", "## Workflows", ""]
        if not self.workflows:
            lines.append("- No domain workflow was confidently inferred; confirm the product domain.")
        for workflow in self.workflows:
            lines.append(f"### {workflow.name} ({workflow.domain}) — `{workflow.classification}`")
            lines.append(f"- States: `{' → '.join(workflow.states)}`")
            for transition in workflow.transitions[:12]:
                lines.append(f"- `{transition.get('from')}` → `{transition.get('to')}` by {', '.join(transition.get('actors', [])) or 'unspecified actor'}")
        lines += ["", "## Business rules", "| Rule | Classification | Traceable | Verification | Source | Statement |", "|---|---|---|---|---|---|"]
        if not self.rules:
            lines.append("| — | — | — | — | — | No explicit business rules found in project evidence. |")
        for rule in self.rules:
            source = f"{rule.source}:{rule.source_line}" if rule.source_line else rule.source or "—"
            lines.append(f"| {rule.id} | `{rule.classification}` | {'yes' if rule.traceable else 'no'} | `{rule.verification_status}` | {source} | {rule.statement.replace('|', '/')[:180]} |")
        if self.open_questions:
            lines += ["", "## Open questions (not requirements)", *[f"- {question}" for question in self.open_questions]]
        if self.missing_information:
            lines += ["", "## Missing information", *[f"- {item}" for item in self.missing_information]]
        return "\n".join(lines) + "\n"


class BusinessIntelligenceEngine:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()

    def _load_rule_files(self) -> list[tuple[str, dict[str, Any]]]:
        candidates: list[Path] = []
        for name in ("business_rules.json", "business_rules.yaml", "business_rules.yml"):
            if (self.root / name).is_file():
                candidates.append(self.root / name)
        rules_dir = self.root / "rules"
        if rules_dir.is_dir():
            candidates.extend(sorted(p for p in rules_dir.iterdir() if p.suffix.lower() in {".json", ".yaml", ".yml"}))
        loaded: list[tuple[str, dict[str, Any]]] = []
        for path in candidates:
            rel = path.relative_to(self.root).as_posix()
            try:
                text = path.read_text(encoding="utf-8")
                data = json.loads(text) if path.suffix.lower() == ".json" else yaml.safe_load(text)
            except (OSError, ValueError, yaml.YAMLError):
                continue
            items = data.get("rules", []) if isinstance(data, dict) else data if isinstance(data, list) else []
            for item in items:
                if isinstance(item, dict):
                    loaded.append((rel, item))
        return loaded

    def _verify_source(self, source: str, function: str = "", module: str = "") -> tuple[bool, int | None, bool, str]:
        if not source:
            return False, None, False, "no source reference"
        raw_path, _, line_text = source.partition(":")
        rel = raw_path.replace("\\", "/").lstrip("./")
        path = (self.root / rel).resolve()
        try:
            path.relative_to(self.root)
        except ValueError:
            return False, None, False, "source path escapes project root"
        if not path.is_file():
            return False, None, False, f"source file not found: {rel}"
        source_line: int | None = None
        if line_text.strip().isdigit():
            source_line = int(line_text.strip())
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                if source_line < 1 or source_line > len(lines):
                    return False, source_line, False, f"source line {source_line} out of range in {rel}"
            except OSError:
                return False, source_line, False, f"cannot read source: {rel}"
        symbol_verified = True
        if function:
            module_rel = module.replace(".", "/") + ".py" if module else rel
            module_path = (self.root / module_rel).resolve()
            symbol_verified = False
            if module_path.is_file():
                try:
                    tree = ast.parse(module_path.read_text(encoding="utf-8-sig"))
                    symbol_verified = any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == function for node in ast.walk(tree))
                except (OSError, SyntaxError, UnicodeDecodeError):
                    symbol_verified = False
            if not symbol_verified:
                return True, source_line, False, f"symbol '{function}' not verified in {module_rel}"
        return True, source_line, symbol_verified, "source and symbol verified" if function else "source verified"

    def analyze(self, request: str = "") -> BusinessIntelligenceReport:
        report = BusinessIntelligenceReport(root=str(self.root), request=request)
        index = CodebaseIndex(self.root, state_dir=self.root / ".neuroforge")
        try:
            index.build(force=False)
            terms = index.codebase_terms()
            models = index.models()
        except Exception:
            terms = set()
            models = []
        blueprint = ProductIntelligence().analyze(request, terms)
        report.domains = [d.to_dict() for d in blueprint.domains]
        report.open_questions = list(blueprint.open_questions)

        for req in blueprint.requirements:
            if req.mentioned_in_request and req.category in {RequirementCategory.ESSENTIAL, RequirementCategory.EXPECTED}:
                kind = RequirementKind.EXPLICIT_REQUIREMENT
            elif req.category in {RequirementCategory.ESSENTIAL, RequirementCategory.EXPECTED}:
                kind = RequirementKind.IMPLIED_REQUIREMENT
            elif req.category == RequirementCategory.OPTIONAL:
                kind = RequirementKind.OPTIONAL_FEATURE
            else:
                kind = RequirementKind.UNVERIFIED_ASSUMPTION
            report.requirements.append(
                ClassifiedRequirement(
                    id=req.id,
                    statement=req.title,
                    kind=kind.value,
                    source=[f"domain_pack:{req.domain}"] if req.domain != "universal" else ["universal_product_expectation"],
                    rationale=req.rationale,
                    confidence="high" if req.mentioned_in_request else "medium",
                    coverage=req.coverage,
                )
            )
        # Unstated context is an assumption, never silently converted into a requirement.
        report.requirements.append(
            ClassifiedRequirement(
                id="assumption.unstated_business_context",
                statement="Business policies not stated in the request, docs or code remain assumptions until the product owner confirms them.",
                kind=RequirementKind.UNVERIFIED_ASSUMPTION.value,
                source=["product_intelligence:unstated_context"],
                rationale="Avoid inventing legal, financial or operational obligations.",
                confidence="low",
            )
        )
        for index_no, question in enumerate(blueprint.open_questions[:8], start=1):
            report.requirements.append(
                ClassifiedRequirement(
                    id=f"hypothesis.question.{index_no}",
                    statement=question,
                    kind=RequirementKind.HYPOTHESIS.value,
                    source=["product_intelligence:open_question"],
                    rationale="Requires product-owner confirmation before becoming a requirement.",
                    confidence="low",
                )
            )
        report.missing_information = list(blueprint.open_questions[:8])

        # Entities: observed models first, then domain-pack candidates as standard expectations.
        seen_entities: set[str] = set()
        for model in models[:40]:
            name = str(model.get("name") or model.get("class") or "").strip()
            if not name or name in seen_entities:
                continue
            seen_entities.add(name)
            fields = model.get("fields") if isinstance(model.get("fields"), list) else []
            report.entities.append(DomainEntity(name=name, source=str(model.get("file") or model.get("path") or "index"), fields=[str(f) for f in fields][:12], classification="OBSERVED_PROJECT_MODEL"))
        for entity in blueprint.entities:
            if entity in seen_entities:
                continue
            seen_entities.add(entity)
            report.entities.append(DomainEntity(name=entity, source=f"domain_pack:{blueprint.domains[0].domain}" if blueprint.domains else "domain_pack", classification=RequirementKind.STANDARD_EXPECTATION.value))

        # Workflows from confidently detected domain packs; these are standard expectations, not project proof.
        for lifecycle in blueprint.lifecycles:
            name = str(lifecycle.get("name") or "workflow")
            domain = str(lifecycle.get("domain") or "universal")
            workflow = WorkflowModel(
                name=name,
                domain=domain,
                states=[str(s) for s in lifecycle.get("states", [])],
                transitions=list(lifecycle.get("transitions", [])),
                source=f"domain_pack:{domain}:{name}",
                classification=RequirementKind.STANDARD_EXPECTATION.value,
            )
            report.workflows.append(workflow)
            report.requirements.append(
                ClassifiedRequirement(
                    id=f"workflow.{domain}.{name}",
                    statement=f"Standard {domain} lifecycle '{name}': {' -> '.join(workflow.states)}",
                    kind=RequirementKind.STANDARD_EXPECTATION.value,
                    source=[workflow.source],
                    rationale="Domain pack lifecycle; applicability must be confirmed against project evidence.",
                    confidence="medium",
                )
            )

        # Explicit project rules.
        seen_rule_ids: set[str] = set()
        for file_rel, item in self._load_rule_files():
            statement = str(item.get("statement") or item.get("rule") or "").strip()
            if not statement:
                continue
            rid = _rule_id(str(item.get("id") or f"rule-{len(report.rules) + 1}"), f"rule-{len(report.rules) + 1}")
            if rid in seen_rule_ids:
                rid = f"{rid}-{len(report.rules) + 1}"
            seen_rule_ids.add(rid)
            declared = str(item.get("classification") or "EXPLICIT_REQUIREMENT").upper()
            if declared not in {kind.value for kind in RequirementKind}:
                declared = RequirementKind.HYPOTHESIS.value
            source = str(item.get("source") or "").replace("\\", "/")
            module = str(item.get("module") or "")
            function = str(item.get("function") or "")
            source_ok, source_line, symbol_ok, note = self._verify_source(source, function=function, module=module)
            traceable = bool(source_ok and symbol_ok)
            classification = declared
            verification_status = "traceable_evidence"
            if classification == RequirementKind.HYPOTHESIS.value or not traceable:
                verification_status = "requires_confirmation"
                if declared == "EXPLICIT_REQUIREMENT" and not traceable:
                    classification = RequirementKind.HYPOTHESIS.value
            cases = item.get("cases") if isinstance(item.get("cases"), list) else []
            rule = BusinessRule(
                id=rid,
                statement=statement,
                classification=classification,
                source=source,
                source_line=source_line,
                module=module,
                function=function,
                cases=[case for case in cases if isinstance(case, dict)],
                traceable=traceable,
                symbol_verified=symbol_ok,
                verification_status=verification_status,
                invariant_type=str(item.get("invariant_type") or item.get("kind") or "behavior"),
                rationale=str(item.get("rationale") or note),
            )
            report.rules.append(rule)
            report.evidence.append(f"{file_rel}: {rid} — {note}")
            if classification in {RequirementKind.EXPLICIT_REQUIREMENT.value, RequirementKind.IMPLIED_REQUIREMENT.value}:
                report.requirements.append(
                    ClassifiedRequirement(
                        id=f"rule.{rid}",
                        statement=statement,
                        kind=classification,
                        source=[source or file_rel],
                        rationale=rule.rationale,
                        confidence="high" if traceable else "low",
                        coverage="covered" if traceable else "unknown",
                    )
                )

        # Business-rule prose in docs is a hypothesis, not a verified requirement.
        for doc_rel in ("README.md", *[p.relative_to(self.root).as_posix() for p in sorted((self.root / "docs").glob("*.md")) if (self.root / "docs").is_dir()][:20]):
            path = self.root / doc_rel
            if not path.is_file():
                continue
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for lineno, line in enumerate(lines, start=1):
                match = re.match(r"^\s*(?:[-*]\s*)?Business rule:\s*(.+?)\s*$", line, re.IGNORECASE)
                if not match:
                    continue
                statement = match.group(1)
                rid = _rule_id(f"doc.{Path(doc_rel).stem}.{lineno}", f"doc-rule-{lineno}")
                rule = BusinessRule(
                    id=rid,
                    statement=statement,
                    classification=RequirementKind.HYPOTHESIS.value,
                    source=doc_rel,
                    source_line=lineno,
                    traceable=False,
                    verification_status="requires_confirmation",
                    invariant_type="documented_prose",
                    rationale="Prose rule has no executable source/function binding and needs confirmation.",
                )
                report.rules.append(rule)
                report.requirements.append(
                    ClassifiedRequirement(
                        id=f"hypothesis.{rid}",
                        statement=statement,
                        kind=RequirementKind.HYPOTHESIS.value,
                        source=[f"{doc_rel}:{lineno}"],
                        rationale=rule.rationale,
                        confidence="low",
                    )
                )
        return report


@dataclass
class GenerationResult:
    generated: bool
    output_file: str
    tests_generated: int
    traceable_rules: list[str] = field(default_factory=list)
    hypothesis_rules: list[str] = field(default_factory=list)
    skipped_rules: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BusinessRuleTestGenerator:
    """Generate behavior tests from traceable rule evidence or explicit hypotheses."""

    def generate(self, report: BusinessIntelligenceReport, output_path: str | Path, *, root: str | Path | None = None) -> GenerationResult:
        root_path = Path(root or report.root).expanduser().resolve()
        target = Path(output_path)
        if not target.is_absolute():
            target = root_path / target
        target = target.resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            '"""Generated business-rule tests. Each test names its evidence source and classification."""',
            "",
            "import importlib",
            "import pytest",
            "",
        ]
        result = GenerationResult(generated=False, output_file=str(target), tests_generated=0)
        for rule in report.rules:
            if not rule.cases or not rule.module or not rule.function:
                result.skipped_rules.append(rule.id)
                result.notes.append(f"{rule.id}: no executable module/function/cases; skipped")
                continue
            if rule.classification in {RequirementKind.EXPLICIT_REQUIREMENT.value, RequirementKind.IMPLIED_REQUIREMENT.value, RequirementKind.STANDARD_EXPECTATION.value} and rule.traceable:
                is_hypothesis = False
            else:
                is_hypothesis = True
            func_name = "test_rule_" + re.sub(r"[^a-zA-Z0-9_]+", "_", rule.id).strip("_").lower()
            source_label = f"{rule.source}:{rule.source_line}" if rule.source_line else (rule.source or "no source")
            lines += [
                f"# rule: {rule.id}",
                f"# source: {source_label}",
                f"# classification: {rule.classification}",
                f"# verification: {'requires_confirmation (HYPOTHESIS)' if is_hypothesis else rule.verification_status}",
            ]
            if is_hypothesis:
                reason = rule.statement.replace('"', "'")[:140]
                lines.append(f'@pytest.mark.xfail(reason="HYPOTHESIS requires confirmation: {reason}", strict=False)')
            lines += [
                f"def {func_name}():",
                f"    fn = getattr(importlib.import_module({rule.module!r}), {rule.function!r})",
            ]
            for index, case in enumerate(rule.cases):
                cname = str(case.get("name") or f"case_{index + 1}")
                lines.append(f"    # case: {cname}")
                raises = case.get("raises")
                if raises:
                    lines += [
                        "    with pytest.raises(Exception) as exc_info:",
                        f"        fn(*{case.get('args', [])!r}, **{case.get('kwargs', {})!r})",
                        f"    assert type(exc_info.value).__name__ == {str(raises)!r} or isinstance(exc_info.value, {str(raises)!r}), f'expected {raises}, got {{type(exc_info.value).__name__}}'",
                    ]
                elif isinstance(case.get("sequence"), list):
                    calls = case["sequence"]
                    lines += [
                        f"    outputs = [fn(*call.get('args', []), **call.get('kwargs', {{}})) for call in {calls!r}]",
                        f"    assert outputs == {case.get('expected')!r}, f'{cname}: expected {case.get('expected')!r}, got {{outputs!r}}'",
                    ]
                else:
                    lines += [
                        f"    actual = fn(*{case.get('args', [])!r}, **{case.get('kwargs', {})!r})",
                        f"    assert actual == {case.get('expected')!r}, f'{cname}: expected {case.get('expected')!r}, got {{actual!r}}'",
                    ]
            lines.append("")
            result.tests_generated += 1
            if is_hypothesis:
                result.hypothesis_rules.append(rule.id)
            else:
                result.traceable_rules.append(rule.id)
        if result.tests_generated == 0:
            lines.append("# No executable rules with traceable cases were found; no tests generated.")
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        result.generated = result.tests_generated > 0
        return result


__all__ = [
    "BusinessIntelligenceEngine",
    "BusinessIntelligenceReport",
    "BusinessRule",
    "BusinessRuleTestGenerator",
    "ClassifiedRequirement",
    "DomainEntity",
    "GenerationResult",
    "RequirementKind",
    "WorkflowModel",
]
