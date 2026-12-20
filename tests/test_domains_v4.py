"""Universal business & specialized software engineering intelligence tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from neuroforge.domains import DomainTechnologyIntelligence


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    "prompt_text, expected_domains, expected_blueprints",
    [
        ("Build me a desktop application with offline licensing.", {"desktop_software", "software_licensing"}, {"Desktop Licensing", "Desktop Application"}),
        ("Create a WordPress theme for this website.", {"wordpress_cms"}, {"WordPress Theme"}),
        ("Build an Android browser using GeckoView.", {"android_mobile", "specialized_technology"}, {"GeckoView Android"}),
        ("Build a trading bot with backtesting and paper trading.", {"trading_automation"}, {"Trading Bot"}),
        ("Build an AI image processing desktop app with license activation.", {"ai_ml", "computer_vision", "desktop_software", "software_licensing"}, {"AI Application", "Computer Vision", "Desktop Licensing"}),
        ("Build a forum with subscription billing.", {"advanced_web", "saas_subscription"}, {"Forum Platform", "SaaS"}),
    ],
)
def test_specialized_requests_activate_domains_blueprints_and_architecture(prompt_text: str, expected_domains: set[str], expected_blueprints: set[str]) -> None:
    report = DomainTechnologyIntelligence().analyze(prompt_text)
    domain_ids = {item["id"] for item in report.domains}
    blueprint_names = {item["name"] for item in report.blueprints}
    assert expected_domains <= domain_ids, domain_ids
    assert expected_blueprints <= blueprint_names, blueprint_names
    assert report.architecture["decision"] and report.architecture["options"] and report.architecture["adr"]
    assert report.required_capabilities
    assert report.testing_strategy
    assert report.evidence


def test_desktop_licensing_architecture_separates_server_keys_and_offline_signed_validation() -> None:
    report = DomainTechnologyIntelligence().analyze("Create a Windows desktop app with online and offline license activation and subscriptions.")
    arch = report.architecture
    components = " ".join(arch["components"]).lower()
    assert "license server" in components and "client sdk" in components and "offline" in components
    assert any("private" in item.lower() and "server" in item.lower() for item in report.security_requirements)
    assert any("private" in item.lower() and "client" in item.lower() for item in report.security_requirements)
    assert any("grace" in item.lower() or "revocation" in item.lower() for item in arch["components"] + report.acceptance_criteria)
    assert not report.unsupported_claims


def test_trading_bot_defaults_to_simulation_and_never_auto_enables_live_trading() -> None:
    report = DomainTechnologyIntelligence().analyze("Build an automated crypto trading bot connected to exchange APIs.")
    text = " ".join(report.architecture["components"] + report.security_requirements + report.acceptance_criteria + report.safety_boundaries).lower()
    assert "backtest" in text and "paper" in text
    assert "live" in text and "approval" in text
    assert report.safety_boundaries and any("financial" in item.lower() or "live trading" in item.lower() for item in report.safety_boundaries)
    assert report.questions and any(q.get("id") == "trading.execution_mode" for q in report.questions)
    question = next(q for q in report.questions if q.get("id") == "trading.execution_mode")
    assert question.get("recommended_option") and question.get("reason") and question.get("options")


def test_wordpress_theme_is_detected_from_repository_evidence_and_edits_preserve_customizations() -> None:
    root = Path(__file__).parent / "_tmp_domains"
    import tempfile

    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        _write(root / "wp-content" / "themes" / "shop" / "style.css", "/*\nTheme Name: Shop Custom\nVersion: 1.2.0\n*/\nbody { color: #111; }\n")
        _write(root / "wp-content" / "themes" / "shop" / "functions.php", "<?php\nadd_action('wp_enqueue_scripts', function () { wp_enqueue_style('shop', get_stylesheet_uri()); });\n")
        _write(root / "wp-content" / "themes" / "shop" / "theme.json", "{\"version\": 2}\n")
        report = DomainTechnologyIntelligence().analyze("Improve this website and make it faster.", root=root)
        assert "wordpress_cms" in {d["id"] for d in report.domains}
        assert "WordPress Theme" in {b["name"] for b in report.blueprints}
        evidence = " ".join(report.evidence).lower()
        assert "style.css" in evidence and "theme.json" in evidence and "functions.php" in evidence
        assert any("customization" in item.lower() or "preserve" in item.lower() for item in report.architecture["risks"] + report.acceptance_criteria)
        assert any("nonce" in item.lower() and "capability" in item.lower() for item in report.security_requirements)
        assert report.technology_assessments
        assert any("php" in item.lower() or "wp-cli" in item.lower() for item in report.required_capabilities)


def test_geckoview_is_recognized_with_docs_but_not_claimed_execution_validated() -> None:
    report = DomainTechnologyIntelligence().analyze("Build an Android app using GeckoView and native JavaScript bridge.")
    assessment = next(item for item in report.technology_assessments if "geckoview" in item["name"].lower())
    assert "geckoview" in assessment["name"].lower()
    assert assessment["documentation_url"].startswith("https://")
    assert assessment["maturity"] in {"recognized", "documentation_available", "parsed"}
    assert assessment["prototype_validated"] is False and assessment["execution_validated"] is False
    assert assessment["requires_poc"] is True
    assert any("geckoview" in q.get("id", "").lower() or "geckoview" in q.get("question", "").lower() for q in report.questions)
    assert any("not" in item.lower() and ("validated" in item.lower() or "available" in item.lower()) for item in report.limitations)


def test_composed_domain_report_is_traceable_and_marks_missing_information_not_requirements() -> None:
    report = DomainTechnologyIntelligence().analyze("Build a WordPress plugin with an AI support assistant and subscription billing.")
    assert {"wordpress_cms", "ai_ml", "saas_subscription"} <= {d["id"] for d in report.domains}
    assert len(report.blueprints) >= 3
    data = report.to_dict()
    assert "requirements" in data and all(item.get("classification") in {"EXPLICIT_REQUIREMENT", "IMPLIED_REQUIREMENT", "STANDARD_EXPECTATION", "OPTIONAL_FEATURE", "HYPOTHESIS", "UNVERIFIED_ASSUMPTION"} for item in data["requirements"])
    assert data["questions"] and data["architecture"]["adr"]["title"]
    assert "overall_score" not in data
    assert "Domain & Specialized Engineering" in report.to_markdown()
