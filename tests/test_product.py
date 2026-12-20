"""Product intelligence tests: domain packs, implicit requirements, lifecycles, coverage."""

from __future__ import annotations

import json

import pytest

from neuroforge.core.models import RequirementCategory
from neuroforge.product import (
    CompletenessReview,
    DomainDetector,
    LifecycleEngine,
    ProductIntelligence,
    load_packs,
)


def test_all_domain_packs_are_valid_and_rich() -> None:
    packs = load_packs()
    assert len(packs) == 10
    ids = {p.id for p in packs}
    assert {"ecommerce", "cafe_restaurant", "payments_fintech", "saas_subscription", "booking_reservation", "crm", "lms_education", "logistics_delivery", "healthcare_clinic", "social_community"} == ids
    all_req_ids: set[str] = set()
    for pack in packs:
        assert pack.title and pack.title_fa and pack.keywords and pack.keywords_fa
        assert len(pack.roles) >= 4 and len(pack.requirements) >= 6, pack.id
        assert pack.journeys and pack.lifecycles and pack.edge_cases and pack.security and pack.testing
        ids_for_pack: set[str] = set()
        for req in pack.requirements:
            rid = req["id"]
            assert rid not in ids_for_pack and rid not in all_req_ids, rid
            assert req["category"] in {c.value for c in RequirementCategory}, rid
            assert req.get("title") and req.get("rationale") and req.get("risk_if_missing") and req.get("signals"), rid
            ids_for_pack.add(rid)
        all_req_ids |= ids_for_pack
        categories = {r["category"] for r in pack.requirements}
        assert "essential" in categories and len(categories) >= 2, pack.id
        for lifecycle in pack.lifecycles:
            states = set(lifecycle["states"])
            assert len(states) >= 4 and lifecycle.get("failure_handling"), (pack.id, lifecycle.get("name"))
            for transition in lifecycle["transitions"]:
                assert transition["from"] in states and transition["to"] in states, (pack.id, transition)
                assert transition.get("actors") and transition.get("condition")


@pytest.mark.parametrize(
    "request_text, expected_domain",
    [
        ("می‌خوام یه پنل مدیریت فروشگاه اینترنتی با سبد خرید بسازم", "ecommerce"),
        ("برای کافه‌ام یک منوی دیجیتال با سفارش QR می‌خوام", "cafe_restaurant"),
        ("یک کیف پول با درگاه پرداخت و دفتر تراکنش بساز", "payments_fintech"),
        ("پنل اشتراک ماهانه ساس با پلن و تمدید خودکار بساز", "saas_subscription"),
        ("سیستم رزرو نوبت برای سالن آرایشگاه می‌خوام", "booking_reservation"),
        ("CRM مدیریت مشتریان و پیگیری سرنخ فروش", "crm"),
        ("پلتفرم آموزشی با دوره، آزمون و گواهی پایان دوره", "lms_education"),
        ("سیستم ارسال با پیک و رهگیری مرسوله برای انبار", "logistics_delivery"),
        ("نرم‌افزار مطب و پرونده پزشکی برای کلینیک", "healthcare_clinic"),
        ("شبکه اجتماعی با پست، کامنت و گزارش تخلف", "social_community"),
        ("Build a SaaS subscription billing portal with plans and trials", "saas_subscription"),
        ("Create a clinic appointment booking system", "booking_reservation"),
        ("Build an online marketplace with listings, chat and comments", "social_community"),
    ],
)
def test_bilingual_domain_detection(request_text: str, expected_domain: str) -> None:
    detections = DomainDetector().detect(request_text, set())
    assert detections, request_text
    assert expected_domain in {d.domain for d in detections[:2]}, (request_text, [(d.domain, d.score) for d in detections])
    assert detections[0].confidence in {"high", "medium"}


def test_persian_store_request_discovers_implicit_essentials() -> None:
    blueprint = ProductIntelligence().analyze("می‌خوام یه پنل مدیریت فروشگاه اینترنتی بسازم")
    assert blueprint.domains[0].domain == "ecommerce" and blueprint.domain_confident is True
    by_id = {r.id: r for r in blueprint.requirements}
    duplicate = by_id["ec.duplicate_payment_prevention"]
    assert duplicate.discovered is True and duplicate.category is RequirementCategory.ESSENTIAL
    assert duplicate.risk_if_missing and duplicate.rationale
    essential_ids = {r.id for r in blueprint.essential}
    assert {"ec.payment_failure_recovery", "ec.duplicate_payment_prevention", "ec.inventory_integrity", "ec.order_audit_history", "ec.admin_permissions"} <= essential_ids
    assert any(r.id == "ec.refund_return" and r.discovered for r in blueprint.expected)
    # anti-overengineering: optional and assumptions are classified separately
    assert any(r.category is RequirementCategory.OPTIONAL for r in blueprint.requirements)
    assert "customer" in blueprint.roles and "store_admin" in blueprint.roles
    md = blueprint.to_markdown()
    assert "# Product Requirements Blueprint" in md and "ec.duplicate_payment_prevention" in md or "Prevent duplicate payment" in md
    assert "Edge cases" in md and "User journeys" in md and "Lifecycles" in md
    assert len(blueprint.lifecycles) >= 2 and len(blueprint.edge_cases) >= 4
    assert len(blueprint.open_questions) >= 1


def test_combined_request_detects_two_domains_and_deduplicates() -> None:
    blueprint = ProductIntelligence().analyze("Build an online store admin panel for orders, products and payments.")
    domain_ids = [d.domain for d in blueprint.domains]
    assert "ecommerce" in domain_ids and "payments_fintech" in domain_ids and len(domain_ids) == 2
    ids = [r.id for r in blueprint.requirements]
    assert len(ids) == len(set(ids))
    assert "fin.double_entry_ledger" in ids and "ec.duplicate_payment_prevention" in ids
    assert "universal.access_control" in ids
    for req in blueprint.requirements:
        if req.category is RequirementCategory.ESSENTIAL and req.domain == "universal":
            assert req.id.startswith("universal.")


def test_mentioned_requirements_are_marked_in_persian_cafe_request() -> None:
    blueprint = ProductIntelligence().analyze("برای کافه‌ام یک منوی دیجیتال با سفارش QR می‌خوام")
    assert blueprint.domains[0].domain == "cafe_restaurant"
    by_id = {r.id: r for r in blueprint.requirements}
    qr = by_id["cr.table_qr_menu"]
    assert qr.category is RequirementCategory.OPTIONAL and qr.mentioned_in_request is True and qr.discovered is False
    lifecycle = by_id["cr.order_lifecycle"]
    assert lifecycle.mentioned_in_request is False and lifecycle.discovered is True
    assert any("customer" in blueprint.roles for _ in [0])


def test_healthcare_assumptions_need_confirmation() -> None:
    blueprint = ProductIntelligence().analyze("نرم‌افزار مطب و پرونده پزشکی برای کلینیک")
    assumptions = blueprint.assumptions
    assert assumptions and any(r.id == "health.breach_and_retention" for r in assumptions)
    assert all(r.requires_confirmation for r in assumptions)
    assert any("breach" in q.lower() or "retention" in q.lower() or "پایگاه" in q for q in blueprint.open_questions)
    assert "health.audit_trail" in {r.id for r in blueprint.essential}


def test_unknown_request_is_not_guessed_and_asks_questions() -> None:
    blueprint = ProductIntelligence().analyze("zxqv plmr twkg")
    assert blueprint.domains == [] and blueprint.domain_confident is False
    assert blueprint.open_questions
    assert {r.id for r in blueprint.essential} >= {"universal.access_control", "universal.input_validation"}
    assert "No domain was confidently detected" in blueprint.to_markdown()


def test_codebase_terms_drive_signal_based_coverage_review() -> None:
    product = ProductIntelligence()
    blueprint = product.analyze("Build an online store admin panel for orders, products and payments.")
    terms = {"refund", "stock", "inventory", "audit", "permission", "role", "validate", "payment", "idempotency"}
    review = CompletenessReview().review(blueprint, terms)
    assert 0 < review.coverage_percent < 100
    assert review.total_assessed == review.covered + len(review.missing_essential) + len(review.missing_expected)
    by_id = {r.id: r for r in blueprint.requirements}
    assert by_id["ec.refund_return"].coverage == "covered" and by_id["ec.refund_return"].signal_matches
    assert by_id["ec.payment_failure_recovery"].coverage == "covered"
    assert by_id["ec.inventory_integrity"].coverage == "covered"
    assert any(g["id"] == "fin.double_entry_ledger" for g in review.missing_expected + review.missing_essential)
    markdown = review.to_markdown()
    assert "Product Completeness Review" in markdown and "Signal-based" in markdown
    assert "## Missing essential requirements" in markdown
    # optional / assumption requirements stay unknown instead of being called missing
    assert by_id["fin.kyc_aml"].coverage == "unknown"


def test_lifecycle_engine_enforces_states_transitions_and_actors() -> None:
    engine = LifecycleEngine()
    allowed = engine.check("ecommerce", "order", "pending", "confirmed", actor="customer")
    assert allowed.allowed is True and allowed.side_effects and "reserve_stock" in allowed.side_effects
    assert "customer" in allowed.actors
    forbidden = engine.check("ecommerce", "order", "pending", "shipped")
    assert forbidden.allowed is False and "no rule" in forbidden.reason
    reverse = engine.check("ecommerce", "order", "delivered", "pending")
    assert reverse.allowed is False
    unknown_state = engine.check("ecommerce", "order", "pending", "teleported")
    assert unknown_state.allowed is False and "unknown state" in unknown_state.reason
    actor_checked = engine.check("payments_fintech", "payment_intent", "processing", "succeeded", actor="customer")
    assert actor_checked.allowed is False and "not allowed" in actor_checked.reason
    system_ok = engine.check("payments_fintech", "payment_intent", "processing", "succeeded", actor="gateway_callback")
    assert system_ok.allowed is True and "post_ledger_entries" in system_ok.side_effects
    with pytest.raises(KeyError):
        engine.check("ecommerce", "no-such-lifecycle", "a", "b")
    invalid = engine.invalid_transitions("ecommerce", "order", "delivered")
    assert "pending" in invalid and "delivered" not in invalid
    assert len(engine.lifecycles("ecommerce")) == 2


def test_blueprint_is_json_serialisable() -> None:
    blueprint = ProductIntelligence().analyze("CRM for our sales team")
    payload = blueprint.to_dict()
    text = json.dumps(payload, ensure_ascii=False)
    assert "universal.access_control" in text and payload["domains"]
    assert set(payload) >= {"requirements", "lifecycles", "journeys", "open_questions", "references"}
