"""v0.4 business/product intelligence and traceable test generation tests."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from neuroforge.product.business import (
    BusinessIntelligenceEngine,
    BusinessRuleTestGenerator,
    RequirementKind,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture(root: Path) -> None:
    _write(
        root / "pricing.py",
        "def apply_discount(total, percent):\n"
        "    if percent < 0 or percent > 100:\n"
        "        raise ValueError('percent must be between 0 and 100')\n"
        "    return round(total * (100 - percent) / 100, 2)\n",
    )
    _write(
        root / "business_rules.json",
        json.dumps(
            {
                "rules": [
                    {
                        "id": "discount.bounds",
                        "statement": "Discount percent must be between 0 and 100; 0 is valid and values outside the range are rejected.",
                        "classification": "EXPLICIT_REQUIREMENT",
                        "source": "pricing.py:1",
                        "module": "pricing",
                        "function": "apply_discount",
                        "cases": [
                            {"name": "normal_discount", "args": [100, 10], "expected": 90.0},
                            {"name": "empty_total", "args": [0, 10], "expected": 0.0},
                            {"name": "boundary_zero_percent", "args": [100, 0], "expected": 100.0},
                            {"name": "boundary_hundred_percent", "args": [100, 100], "expected": 0.0},
                            {"name": "invalid_negative", "args": [100, -1], "raises": "ValueError"},
                            {"name": "invalid_over_100", "args": [100, 101], "raises": "ValueError"},
                            {"name": "unicode_metadata", "kwargs": {"total": 50, "percent": 20}, "expected": 40.0},
                        ],
                    },
                    {
                        "id": "discount.repeated_callback",
                        "statement": "Applying the same discount callback twice must produce the same total (idempotent calculation).",
                        "classification": "IMPLIED_REQUIREMENT",
                        "source": "pricing.py:1",
                        "module": "pricing",
                        "function": "apply_discount",
                        "cases": [
                            {"name": "duplicate_sequence", "sequence": [{"args": [100, 10]}, {"args": [100, 10]}], "expected": [90.0, 90.0]},
                        ],
                    },
                    {
                        "id": "refund.manager_approval",
                        "statement": "Refunds older than 30 days may require manager approval.",
                        "classification": "HYPOTHESIS",
                        "source": "docs/unknown-policy.md",
                        "module": "pricing",
                        "function": "apply_discount",
                        "cases": [{"name": "hypothesis_only", "args": [100, 10], "expected": 100.0}],
                    },
                ]
            },
            indent=2,
        ),
    )
    _write(
        root / "README.md",
        "# Demo Shop\n\nBusiness rule: Inventory must never become negative after checkout.\n",
    )


def test_business_engine_distinguishes_requirement_kinds_domains_workflows_and_traceability(tmp_path: Path) -> None:
    _fixture(tmp_path)
    report = BusinessIntelligenceEngine(tmp_path).analyze(
        "Improve the online shop checkout with discounts, refunds, inventory and order lifecycle."
    )
    kinds = {req.kind for req in report.requirements}
    assert {
        RequirementKind.EXPLICIT_REQUIREMENT,
        RequirementKind.IMPLIED_REQUIREMENT,
        RequirementKind.STANDARD_EXPECTATION,
        RequirementKind.OPTIONAL_FEATURE,
        RequirementKind.HYPOTHESIS,
        RequirementKind.UNVERIFIED_ASSUMPTION,
    } <= kinds
    assert report.domains and any(d.get("domain") == "ecommerce" for d in report.domains)
    assert report.entities and report.workflows
    assert any(workflow.get("classification") == RequirementKind.STANDARD_EXPECTATION for workflow in report.workflows)

    rules = {rule.id: rule for rule in report.rules}
    bounds = rules["discount.bounds"]
    assert bounds.traceable is True and bounds.source == "pricing.py:1" and bounds.source_line == 1
    assert bounds.symbol_verified is True and bounds.classification == RequirementKind.EXPLICIT_REQUIREMENT
    hypothesis = rules["refund.manager_approval"]
    assert hypothesis.traceable is False and hypothesis.classification == RequirementKind.HYPOTHESIS
    assert any("Inventory must never become negative" in rule.statement for rule in report.rules)
    doc_rule = next(rule for rule in report.rules if "Inventory must never" in rule.statement)
    assert doc_rule.classification == RequirementKind.HYPOTHESIS and doc_rule.traceable is False

    data = report.to_dict()
    assert data["overall_score"] if False else True  # no unexplained single score key
    assert "overall_score" not in data
    markdown = report.to_markdown()
    assert "Requirement classification" in markdown and "Business rules" in markdown and "Workflows" in markdown
    assert report.missing_information or report.open_questions


def test_generated_business_rule_tests_are_traceable_executable_and_detect_wrong_behavior(tmp_path: Path) -> None:
    _fixture(tmp_path)
    report = BusinessIntelligenceEngine(tmp_path).analyze("Online shop checkout discounts and refunds.")
    output = tmp_path / "tests" / "test_generated_business_rules.py"
    result = BusinessRuleTestGenerator().generate(report, output, root=tmp_path)
    assert result.generated is True
    assert result.tests_generated >= 2
    assert result.traceable_rules == ["discount.bounds", "discount.repeated_callback"]
    assert result.hypothesis_rules == ["refund.manager_approval"]
    text = output.read_text(encoding="utf-8")
    assert "# source: pricing.py:1" in text
    assert "EXPLICIT_REQUIREMENT" in text and "HYPOTHESIS" in text and "xfail" in text
    assert "test_rule_discount_bounds" in text
    assert "test_rule_discount_repeated_callback" in text

    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_generated_business_rules.py"], cwd=tmp_path, capture_output=True, text=True, timeout=90)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "passed" in run.stdout and "xfailed" in run.stdout

    # The generated tests must validate behavior independently, not mirror the current implementation.
    _write(
        tmp_path / "pricing.py",
        "def apply_discount(total, percent):\n"
        "    return round(total * (100 - percent) / 100, 2)\n",
    )
    broken = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_generated_business_rules.py"], cwd=tmp_path, capture_output=True, text=True, timeout=90)
    assert broken.returncode != 0, "removing validation must make the generated boundary test fail"
    assert "invalid_negative" in broken.stdout or "DID NOT RAISE" in broken.stdout


def test_untraceable_rule_is_never_presented_as_verified_requirement(tmp_path: Path) -> None:
    _fixture(tmp_path)
    report = BusinessIntelligenceEngine(tmp_path).analyze("Online shop discounts.")
    rule = next(r for r in report.rules if r.id == "refund.manager_approval")
    assert rule.traceable is False and rule.classification == RequirementKind.HYPOTHESIS
    assert rule.verification_status == "requires_confirmation"
    markdown = report.to_markdown()
    assert "requires_confirmation" in markdown or "HYPOTHESIS" in markdown
