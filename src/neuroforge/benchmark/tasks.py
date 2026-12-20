"""Built-in benchmark cases on the sample Django fixture.

Configs:
* ``naive`` — the literal, no-tool baseline: only the file named in the task, no stack analysis, no product knowledge.
* ``neuroforge`` — the deterministic NeuroForge engines on the same fixture and task.
"""

from __future__ import annotations

from pathlib import Path

from ..core.models import RequirementCategory
from ..intelligence.architecture import ArchitectureDetector
from ..intelligence.codebase import CodebaseIndex
from ..intelligence.impact import ImpactAnalyzer
from ..product.requirements import ProductIntelligence
from .harness import BenchmarkCase, prf

IMPACT_CHANGED_FILE = "payments/services.py"
IMPACT_EXPECTED = {
    "payments/views.py",
    "payments/urls.py",
    "config/urls.py",
    "orders/services.py",
    "orders/views.py",
    "orders/urls.py",
    "orders/tests/test_orders.py",
}

PRODUCT_REQUEST = "Build an online store admin panel for orders, products and payments."
PRODUCT_EXPECTED_CRITICAL = {
    "ec.payment_failure_recovery",
    "ec.duplicate_payment_prevention",
    "ec.inventory_integrity",
    "ec.order_audit_history",
    "ec.admin_permissions",
    "fin.double_entry_ledger",
    "fin.idempotent_operations",
    "fin.webhook_signature",
}

ARCH_EXPECTED = {"Django", "Django REST Framework", "PostgreSQL"}


def _fixture(repo_root: Path) -> Path:
    fixture = repo_root / "examples" / "sample_django"
    if not fixture.exists():
        raise FileNotFoundError(f"sample fixture missing: {fixture}")
    return fixture


def evaluate_impact(config: str, repo_root: Path) -> dict[str, float]:
    fixture = _fixture(repo_root)
    if config == "naive":
        found: set[str] = set()  # only looks at the changed file; reports no dependents
    elif config == "neuroforge":
        index = CodebaseIndex(fixture, state_dir=repo_root / ".neuroforge" / "bench" / "sample_django_index")
        try:
            index.build()
            report = ImpactAnalyzer(index).analyze([IMPACT_CHANGED_FILE], depth=4)
            found = set(report.direct_dependents) | set(report.transitive_dependents)
        finally:
            index.close()
    else:
        raise ValueError(f"unknown config: {config}")
    tp = len(found & IMPACT_EXPECTED)
    fp = len(found - IMPACT_EXPECTED)
    fn = len(IMPACT_EXPECTED - found)
    return prf(tp, fp, fn)


def evaluate_product(config: str, repo_root: Path) -> dict[str, float]:
    del repo_root
    if config == "naive":
        found: set[str] = set()
    elif config == "neuroforge":
        blueprint = ProductIntelligence().analyze(PRODUCT_REQUEST, set())
        found = {
            req.id
            for req in blueprint.requirements
            if req.category in {RequirementCategory.ESSENTIAL, RequirementCategory.EXPECTED}
        }
    else:
        raise ValueError(f"unknown config: {config}")
    tp = len(found & PRODUCT_EXPECTED_CRITICAL)
    fp = len(found - PRODUCT_EXPECTED_CRITICAL)
    fn = len(PRODUCT_EXPECTED_CRITICAL - found)
    metrics = prf(tp, fp, fn)
    metrics["critical_requirement_recall"] = round(tp / len(PRODUCT_EXPECTED_CRITICAL), 4)
    return metrics


def evaluate_architecture(config: str, repo_root: Path) -> dict[str, float]:
    fixture = _fixture(repo_root)
    if config == "naive":
        found: set[str] = set()
    elif config == "neuroforge":
        index = CodebaseIndex(fixture, state_dir=repo_root / ".neuroforge" / "bench" / "sample_django_index")
        try:
            index.build()
            profile = ArchitectureDetector().detect(index)
            found = set(profile.stack_technologies())
        finally:
            index.close()
    else:
        raise ValueError(f"unknown config: {config}")
    tp = len(found & ARCH_EXPECTED)
    fp = len(found - ARCH_EXPECTED)
    fn = len(ARCH_EXPECTED - found)
    return prf(tp, fp, fn)


def builtin_cases() -> list[BenchmarkCase]:
    return [
        BenchmarkCase(
            id="impact_analysis",
            title="Find dependents of a payment-service change",
            description="Ground truth is the hand-verified dependent set in examples/sample_django for payments/services.py.",
            evaluator=evaluate_impact,
        ),
        BenchmarkCase(
            id="implicit_requirements",
            title="Discover implicit requirements for an online-store admin panel",
            description="Narrow expected set = 8 critical payment/inventory/audit requirements. Extra valid requirements count as false positives in precision; see critical_requirement_recall.",
            evaluator=evaluate_product,
        ),
        BenchmarkCase(
            id="architecture_detection",
            title="Detect the real stack of the sample Django project",
            description="Expected: Django, Django REST Framework, PostgreSQL from imports and manifest.",
            evaluator=evaluate_architecture,
        ),
    ]
