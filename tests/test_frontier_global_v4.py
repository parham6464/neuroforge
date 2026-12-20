"""v0.4 frontier/trend/game/HPEI and global learning tests."""

from __future__ import annotations

from pathlib import Path

from neuroforge.frontier import FrontierIntelligence, GameEngineeringIntelligence, HPEIEngine
from neuroforge.knowledge.global_knowledge import (
    GlobalKnowledgeProvider,
    GlobalKnowledgeStore,
    LearningPromotionPipeline,
)


def test_frontier_game_and_hpei_are_structured_truthful_and_freshness_aware() -> None:
    frontier = FrontierIntelligence()
    report = frontier.analyze("Build a short realistic 3D horror game with ready assets and current rendering techniques.")
    assert report["domains"] and any("game" in d.lower() for d in report["domains"])
    assert report["trends"] and all("revalidate" in t.get("freshness_note", "").lower() or "verify" in t.get("freshness_note", "").lower() for t in report["trends"])
    game = GameEngineeringIntelligence().plan("short realistic 3D horror game with limited budget")
    assert game["genre"] == "horror"
    assert game["engine_options"] and any("godot" in e["name"].lower() for e in game["engine_options"])
    assert game["asset_strategy"] and any("license" in a.lower() for a in game["asset_checks"])
    assert any("poly haven" in s["name"].lower() for s in game["asset_sources"])
    assert game["realism_techniques"] and game["budget_tricks"]
    assert any("do not" in n.lower() or "verify" in n.lower() for n in game["notes"])

    hpei = HPEIEngine()
    insufficient = hpei.evaluate(intent="make this page more professional", evidence={})
    assert insufficient["status"] == "insufficient_evidence" and insufficient["beyond_sufficiency"]["verdict"] == "not_evaluated"
    evaluated = hpei.evaluate(
        intent="این صفحه را خیلی حرفه‌ای‌تر کن",
        evidence={
            "ui_audit": {"status": "passed", "issues": [{"rule": "low-contrast", "severity": "medium", "detail": "secondary text contrast ratio=3.1"}], "viewports": [{"name": "mobile-390", "overflow": False}]},
            "page_metrics": {"headings": 0, "primary_ctas": 0, "body_words": 35, "trust_signals": 0, "empty_states_defined": False},
        },
    )
    assert evaluated["status"] == "evaluated"
    assert evaluated["intent"]["dimensions"]
    assert evaluated["beyond_sufficiency"]["technically_sufficient"] is True
    assert evaluated["beyond_sufficiency"]["verdict"] in {"needs_refinement", "below_experience_bar"}
    assert evaluated["gaps"] and any("hierarchy" in g["dimension"] or "trust" in g["dimension"] or "contrast" in g["issue"].lower() for g in evaluated["gaps"])
    assert evaluated["gaps"][0]["evidence"] and evaluated["recommended_actions"]
    assert "does not claim" in " ".join(evaluated["boundaries"]).lower() or "not human feelings" in " ".join(evaluated["boundaries"]).lower()


def test_global_learning_separates_project_global_and_preferences_with_privacy_and_promotion(tmp_path: Path) -> None:
    store = GlobalKnowledgeStore(tmp_path / ".neuroforge" / "global")
    pipeline = LearningPromotionPipeline(store)
    secret_candidate = pipeline.extract({"event": "REPAIR_APPLIED", "project_id": "proj-a", "mission_id": "m1", "statement": "Use explicit policy for commission. api_key = '" + "sk_live_" + "1234567890abcdef1234567890" + "'", "categories": ["BUSINESS_LOGIC"], "evidence": ["test"], "confidence": "high"})
    assert secret_candidate["status"] in {"NEEDS_SANITIZATION", "REJECTED", "QUARANTINED"}
    assert "sk_live_" not in str(secret_candidate)
    pref = pipeline.extract({"event": "USER_FEEDBACK_RECEIVED", "project_id": "proj-a", "mission_id": "m1", "statement": "User prefers short Persian answers with bullet lists.", "categories": ["TOOLING_AND_WORKFLOW"], "evidence": ["user feedback"], "confidence": "high", "sensitivity": "personal_preference"})
    assert pref["sharing_scope"] == "personalization" and pref["status"] != "PUBLISHED"

    candidate = pipeline.extract({
        "event": "DECISION_ACCEPTED", "project_id": "restaurant-x", "mission_id": "m2",
        "statement": "Restaurant X should calculate loyalty commission separately from order lifecycle and payment settlement for its Tehran branch.",
        "general_principle": "Model commission and settlement as explicit business policies separated from order lifecycle.",
        "categories": ["BUSINESS_LOGIC", "SOFTWARE_ARCHITECTURE"], "tags": ["loyalty", "commission", "settlement", "restaurant"],
        "evidence": ["pricing test", "order settlement test"], "confidence": "high", "validation_level": 2,
        "applicable_contexts": ["restaurant", "loyalty"], "non_applicable_contexts": ["countries without this loyalty rule"], "country_constraints": ["IR"],
        "limitations": ["Verify jurisdiction-specific tax/settlement rules."],
    })
    published = pipeline.promote(candidate)
    assert published["status"] == "PUBLISHED" and published["validation_level"] >= 2
    assert "Restaurant X" not in published["canonical_statement"] and "Tehran" not in published["canonical_statement"]
    assert published["origin_project_id"] != "restaurant-x"  # opaque provenance, no private project name exposed
    # Duplicate detection consolidates without losing history.
    dup = pipeline.extract({"event": "DECISION_ACCEPTED", "project_id": "proj-b", "mission_id": "m3", "statement": "Model commission and settlement as explicit business policies separated from order lifecycle.", "categories": ["BUSINESS_LOGIC"], "evidence": ["independent project"], "confidence": "high", "validation_level": 3})
    promoted_dup = pipeline.promote(dup)
    assert promoted_dup["knowledge_id"] == published["knowledge_id"]
    assert promoted_dup["validation_level"] >= 3 and len(promoted_dup["evidence_references"]) >= 2
    # Restart persistence + provenance + applicability filtering.
    reloaded = GlobalKnowledgeStore(tmp_path / ".neuroforge" / "global")
    hits = reloaded.retrieve("loyalty commission settlement restaurant", project_context={"country": "IR", "domain": "restaurant"})
    assert hits and hits[0]["knowledge_id"] == published["knowledge_id"]
    assert hits[0]["applicability"]["status"] in {"applicable", "adapt_required"}
    assert hits[0]["provenance"] and hits[0]["provenance"]["validation_level"] >= 3
    wrong_country = reloaded.retrieve("loyalty commission settlement restaurant", project_context={"country": "DE", "domain": "restaurant"})
    assert not wrong_country or wrong_country[0]["applicability"]["status"] == "not_directly_applicable"
    irrelevant = reloaded.retrieve("kubernetes ingress tls certificate rotation", project_context={"country": "IR"})
    assert irrelevant == []
    # Feedback and superseding preserve history.
    reloaded.record_feedback(published["knowledge_id"], success=True, project_id="proj-b")
    reloaded.record_feedback(published["knowledge_id"], success=False, project_id="proj-c", reason="commission rule differed by country")
    old = reloaded.get(published["knowledge_id"])
    assert old["usage_count"] >= 2 and old["failed_applications"] >= 1 and old["status"] in {"PUBLISHED", "NEEDS_REVIEW"}
    newer = reloaded.supersede(published["knowledge_id"], canonical_statement="Model commission, tax and settlement as separate explicit policies with jurisdiction validation.", evidence=["newer architecture evidence"])
    assert newer["supersedes"] == published["knowledge_id"] and newer["status"] == "PUBLISHED"
    old_after = reloaded.get(published["knowledge_id"])
    assert old_after["status"] == "SUPERSEDED" and old_after["superseded_by"] == newer["knowledge_id"]


def test_global_knowledge_integrates_as_research_source_without_replacing_external_evidence(tmp_path: Path) -> None:
    store = GlobalKnowledgeStore(tmp_path / ".neuroforge" / "global")
    pipeline = LearningPromotionPipeline(store)
    rec = pipeline.promote(pipeline.extract({"event": "EXPERIMENT_COMPLETED", "project_id": "p1", "mission_id": "m", "statement": "Connection pooling must be benchmarked against real database concurrency before tuning pool size.", "categories": ["PERFORMANCE", "DATABASE_DESIGN"], "tags": ["connection pool", "database", "performance"], "evidence": ["benchmark experiment"], "confidence": "high", "validation_level": 2}))
    provider = GlobalKnowledgeProvider(store)
    sources = provider.search("database connection pool performance benchmark", limit=5, round_no=0)
    assert len(sources) == 1
    src = sources[0]
    assert src.category == "global_knowledge" and src.is_primary is False
    assert "global knowledge" in src.snippet.lower() or "prior experience" in src.snippet.lower()
    assert src.metadata["knowledge_id"] == rec["knowledge_id"] and src.metadata["validation_level"] >= 2
    fetched = provider.fetch(src)
    assert fetched and "experiment" in fetched.content.lower() and "untrusted" in fetched.content.lower() or "hypothesis" in fetched.content.lower()
