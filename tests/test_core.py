"""Core tests: modes, permissions, Best-First policy, config and context budget."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from neuroforge.core.config import NeuroForgeConfig, ProviderConfig, load_config, write_default_config
from neuroforge.core.context import ContextManager
from neuroforge.core.models import Blueprint, ExecutionMode, PlanStep, RiskLevel
from neuroforge.core.modes import classify_intent, normalize_text
from neuroforge.core.permissions import PermissionManager
from neuroforge.core.policy import BestFirstPolicy, DeferralHit, WorkCategory, classify_work
from neuroforge.errors import ConfigError, PermissionDenied, PermissionRequired


# --------------------------------------------------------------------------- intent
@pytest.mark.parametrize(
    "text, expected",
    [
        ("یه گزارش کامل از وضعیت پروژه بده و هیچ فایلی رو تغییر نده", ExecutionMode.REPORT),
        ("فقط گزارش بده", ExecutionMode.REPORT),
        ("وضعیت پروژه رو بررسی کن و گزارش بده", ExecutionMode.REPORT),
        ("چرا بعد از پرداخت خطای 500 می‌گیریم؟", ExecutionMode.DEBUG),
        ("سیستم پرداخت مشکل دارد درستش کن", ExecutionMode.DEBUG),
        ("کل سیستم سفارش‌گیری رو بررسی و کامل کن", ExecutionMode.FULL_ENGINEERING),
        ("یه قابلیت جدید به API اضافه کن", ExecutionMode.FULL_ENGINEERING),
        ("صفحه ورود رو بازطراحی کن", ExecutionMode.FULL_ENGINEERING),
        ("Only report the current architecture; do not modify any files.", ExecutionMode.REPORT),
        ("Why does checkout return HTTP 500 after payment?", ExecutionMode.DEBUG),
        ("The webhook fails when the signature is missing; fix it.", ExecutionMode.DEBUG),
        ("Review and complete the entire ordering system.", ExecutionMode.FULL_ENGINEERING),
        ("Add rate limiting to the login endpoint.", ExecutionMode.FULL_ENGINEERING),
        ("Add error handling and validation to the orders API.", ExecutionMode.FULL_ENGINEERING),
        ("Review the architecture and give me a report.", ExecutionMode.REPORT),
    ],
)
def test_intent_detection_persian_and_english(text: str, expected: ExecutionMode) -> None:
    decision = classify_intent(text)
    assert decision.mode == expected, decision
    assert decision.signals, "classification must be explainable via signals"
    assert 0.0 < decision.confidence <= 1.0


@pytest.mark.parametrize("alias", ["report", "debug", "full", "full_engineering", "FULL-ENGINEERING"])
def test_explicit_mode_is_authoritative(alias: str) -> None:
    decision = classify_intent("Why does this crash?", explicit=alias)
    assert decision.explicit is True
    assert decision.confidence == 1.0
    assert decision.signals == [f"explicit:{alias.strip().lower().replace('-', '_').replace(' ', '_')}"]


def test_unknown_explicit_mode_is_rejected() -> None:
    with pytest.raises(ValueError):
        classify_intent("do something", explicit="normal")


def test_normal_mode_does_not_exist() -> None:
    assert {mode.value for mode in ExecutionMode} == {"report", "debug", "full_engineering"}


def test_language_model_cannot_dispatch_normal_mode() -> None:
    decision = classify_intent("fix a tiny typo in the readme")
    assert decision.mode is ExecutionMode.FULL_ENGINEERING
    assert "Normal" not in decision.reason


def test_persian_normalisation_handles_digits_and_zwnj() -> None:
    assert normalize_text("۰۹۱۲\u200c۳۴۵") == "0912 345"
    assert normalize_text("مشكلي نيست") == normalize_text("مشکلی نیست")


# --------------------------------------------------------------------------- permissions
def test_default_policy_allows_ordinary_local_work() -> None:
    pm = PermissionManager(allow_local_writes=True, allow_network=False)
    for action in ("read.project", "write.memory", "write.source", "run.tests", "test.database", "browser.local"):
        assert pm.evaluate(action).allowed, action


def test_network_is_blocked_unless_enabled() -> None:
    blocked = PermissionManager()
    assert blocked.evaluate("network.read").allowed is False
    assert blocked.evaluate("network.research").requires_approval is False
    allowed = PermissionManager(allow_network=True)
    assert allowed.evaluate("network.read").allowed is True


def test_report_mode_is_read_only_for_project_and_commands() -> None:
    pm = PermissionManager(read_only=True)
    assert pm.evaluate("write.memory").allowed is True  # NeuroForge's own state only
    for action in ("write.source", "run.tests", "run.local_command", "test.database", "browser.local"):
        decision = pm.evaluate(action)
        assert decision.allowed is False and decision.requires_approval is False and "read-only" in decision.reason


def test_high_risk_actions_need_approval_grant_or_approver() -> None:
    pm = PermissionManager()
    with pytest.raises(PermissionRequired) as exc:
        pm.require("delete.files", "src/")
    assert exc.value.risk == "high"
    pm.grant("delete.files")
    assert pm.require("delete.files", "src/").allowed is True

    seen: list[str] = []
    approving = PermissionManager(approver=lambda decision: bool(seen.append(decision.action) or True))
    assert approving.require("git.push", "origin/main").allowed is True
    assert seen == ["git.push"]

    refusing = PermissionManager(approver=lambda decision: False)
    with pytest.raises(PermissionRequired):
        refusing.require("external.financial", "checkout")
    deploy = refusing.evaluate("deploy.production", "prod")
    assert deploy.risk is RiskLevel.CRITICAL and deploy.allowed is False and deploy.requires_approval is True


def test_critical_actions_are_never_auto_allowed() -> None:
    pm = PermissionManager(allow_local_writes=True, allow_network=True)
    for action in ("db.production", "deploy.production", "external.financial", "security.intrusive_test"):
        decision = pm.evaluate(action)
        assert decision.allowed is False and decision.requires_approval is True


def test_disabled_local_writes_and_unknown_actions() -> None:
    pm = PermissionManager(allow_local_writes=False)
    with pytest.raises(PermissionDenied):
        pm.require("write.source", "app.py")
    unknown = pm.evaluate("something.new", "x")
    assert unknown.allowed is False and unknown.requires_approval is True
    with pytest.raises(ValueError):
        pm.grant("not.a.real.action")


# --------------------------------------------------------------------------- best-first policy
def test_deferral_scanner_detects_english_deferred_quality() -> None:
    policy = BestFirstPolicy()
    text = "def most_common_case():\n    pass  # We can improve this later.\n"
    hits = policy.scan_text(text)
    assert any(hit.severity == "high" and hit.line == 2 for hit in hits), hits


def test_deferral_scanner_detects_persian_and_todo() -> None:
    policy = BestFirstPolicy()
    high = policy.scan_text("return basic_value  # " + "بعداً بهترش می‌کنیم")
    assert any(hit.severity == "high" for hit in high)
    todo = policy.scan_text("x = 1  # TODO: add validation")
    assert [hit.severity for hit in todo] == ["medium"]
    assert policy.scan_text("This complete implementation handles all cases.") == []


def test_deferral_scanner_ignores_removed_lines_and_tracks_new_line_numbers() -> None:
    policy = BestFirstPolicy()
    diff = "\n".join(
        [
            "--- a/app.py",
            "+++ b/app.py",
            "@@ -10,2 +10,3 @@",
            " context",
            "-old = 'for now this simple version'",
            "+x = 1",
            "+# We can improve this later",
        ]
    )
    hits = policy.scan_added_lines(diff)
    assert len(hits) == 1
    assert isinstance(hits[0], DeferralHit)
    assert hits[0].line == 12
    assert "app.py" in hits[0].label


def test_scope_policy_classifies_work_categories() -> None:
    essential = classify_work("Prevent duplicate payment", essential=True)
    assert essential.category is WorkCategory.A_ESSENTIAL_COMPLETION and essential.action == "implement_now"
    improvement = classify_work("Add idempotency to refunds", aligned=True)
    assert improvement.category is WorkCategory.B_HIGH_VALUE_IMPROVEMENT and improvement.action == "implement_if_feasible"
    speculative = classify_work("Build a mobile app for another market", aligned=False)
    assert speculative.category is WorkCategory.D_SPECULATIVE and speculative.action == "record_idea"


def test_anti_shortcut_review_reports_gaps() -> None:
    policy = BestFirstPolicy()
    gaps = policy.anti_shortcut_review(has_tests=False, security_clean=False, changed_files=["app.py"])
    assert len(gaps) == 2
    assert policy.anti_shortcut_review(has_tests=True, security_clean=True, changed_files=["app.py"]) == []


# --------------------------------------------------------------------------- config
def test_default_config_is_safe_and_unknown_keys_are_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NEUROFORGE_ALLOW_NETWORK", raising=False)
    monkeypatch.setenv("NEUROFORGE_HOME", str(tmp_path / "home"))
    path = write_default_config(tmp_path)
    assert path.exists()
    config = load_config(tmp_path)
    assert isinstance(config, NeuroForgeConfig)
    assert config.allow_network is False
    assert config.allow_local_writes is True
    assert config.provider.enabled is False and isinstance(config.provider, ProviderConfig)
    assert config.research_dir == (tmp_path / "home" / "research").resolve()
    assert "api_key" not in json.dumps(config.to_public_dict()).replace("api_key_env", "")
    # writing again without force does not overwrite user edits
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    write_default_config(tmp_path)
    assert path.read_text(encoding="utf-8").endswith("\n\n")
    (tmp_path / ".neuroforge" / "config.json").write_text('{"unknown_setting": true}', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(tmp_path)


def test_env_can_enable_network_and_global_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".neuroforge").mkdir()
    (tmp_path / ".neuroforge" / "config.json").write_text('{"allow_network": false}', encoding="utf-8")
    monkeypatch.setenv("NEUROFORGE_ALLOW_NETWORK", "yes")
    monkeypatch.setenv("NEUROFORGE_HOME", str(tmp_path / "global"))
    config = load_config(tmp_path)
    assert config.allow_network is True
    assert config.global_home == (tmp_path / "global").resolve()
    config.ensure_state_dirs()
    assert config.memory_dir.is_dir() and (config.memory_dir / "decisions").is_dir()


# --------------------------------------------------------------------------- context budget
def _sample_blueprint() -> Blueprint:
    return Blueprint(
        request="Add cancel order to the store",
        goal="Add cancel order to the store",
        mode=ExecutionMode.FULL_ENGINEERING,
        current_state="A sample project",
        steps=[PlanStep(1, "Implement", "Do the work " * 60, files=["orders/services.py"], tests=["pytest"], done_when="gate passes")],
        affected_files=["orders/services.py"],
        risks=["A risk " * 40],
    )


def test_context_pack_is_prioritised_and_bounded() -> None:
    blueprint = _sample_blueprint()
    knowledge = [
        type("Hit", (), {"citation": lambda self: "Source — Publisher (https://example.test)", "heading": "Section", "text": "Knowledge text " * 200})()
        for _ in range(4)
    ]
    memory = [{"category": "decisions", "id": f"adr-{i:04d}", "title": f"Decision {i}", "excerpt": "excerpt " * 50} for i in range(6)]
    tiny = ContextManager(max_chars=900).build(
        request=blueprint.request, blueprint=blueprint, product=None, knowledge_hits=knowledge, memory_hits=memory
    )
    assert tiny.sections[0].name == "task"
    assert tiny.sections[1].name == "blueprint"
    assert "memory" not in [s.name for s in tiny.sections] or tiny.sections[-1].truncated
    assert tiny.dropped, "low-priority sections must be dropped under a tight budget"
    assert tiny.total_chars <= 900
    assert "task" not in tiny.dropped
    rendered = tiny.render()
    assert "Add cancel order to the store" in rendered
    assert rendered.count("<!-- section:") == len(tiny.sections)

    large = ContextManager(max_chars=40000).build(
        request=blueprint.request, blueprint=blueprint, product=None, knowledge_hits=knowledge, memory_hits=memory
    )
    assert "project_memory" in [s.name for s in large.sections]
    assert large.dropped == []
    assert large.total_chars > tiny.total_chars


def test_context_requires_sane_budget() -> None:
    with pytest.raises(ValueError):
        ContextManager(max_chars=100)
