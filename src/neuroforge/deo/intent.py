"""Provider-neutral, context-aware intent understanding for Deep Engineering."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import ExecutionMode
from ..core.modes import classify_intent, normalize_text


class IntentType:
    QUESTION_EXPLANATION = "question_explanation"
    CODE_INVESTIGATION = "code_investigation"
    BUG_DIAGNOSIS = "bug_diagnosis"
    DEEP_DEBUGGING = "deep_debugging"
    AUTONOMOUS_REPAIR = "autonomous_repair"
    FEATURE_IMPLEMENTATION = "feature_implementation"
    ARCHITECTURE_IMPROVEMENT = "architecture_improvement"
    REFACTORING = "refactoring"
    SECURITY_ASSESSMENT = "security_assessment"
    PERFORMANCE_ENGINEERING = "performance_engineering"
    BROWSER_UI_INVESTIGATION = "browser_ui_investigation"
    FULL_PROJECT_ENGINEERING = "full_project_engineering"
    PROJECT_QUALITY_ASSESSMENT = "project_quality_assessment"
    CONTINUOUS_IMPROVEMENT = "continuous_improvement"
    RESEARCH_DISCOVERY = "research_discovery"
    ALL = (
        QUESTION_EXPLANATION, CODE_INVESTIGATION, BUG_DIAGNOSIS, DEEP_DEBUGGING, AUTONOMOUS_REPAIR, FEATURE_IMPLEMENTATION,
        ARCHITECTURE_IMPROVEMENT, REFACTORING, SECURITY_ASSESSMENT, PERFORMANCE_ENGINEERING, BROWSER_UI_INVESTIGATION,
        FULL_PROJECT_ENGINEERING, PROJECT_QUALITY_ASSESSMENT, CONTINUOUS_IMPROVEMENT, RESEARCH_DISCOVERY,
    )


@dataclass
class IntentAnalysis:
    primary_intent: str
    confidence: float
    mode: str
    profile: str
    requested_outcome: str
    secondary_intents: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    missing_information: list[str] = field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: str = ""
    risk: str = "low"
    permissions: list[str] = field(default_factory=list)
    approval_requirements: list[str] = field(default_factory=list)
    context_used: dict[str, Any] = field(default_factory=dict)
    explicit_mode: bool = False
    read_only: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class IntentAnalyzer:
    def __init__(self, project_root: str | Path | None = None) -> None:
        self.root = Path(project_root).expanduser().resolve() if project_root else None

    def analyze(self, request: str, *, mode: str | None = None, context: dict[str, Any] | None = None, inventory: Any = None) -> IntentAnalysis:
        text = normalize_text(request)
        signals: list[str] = []
        context = dict(context or {})
        intent = classify_intent(request, mode)
        mode_value = intent.mode.value
        explicit = mode is not None
        signals.extend(intent.signals or [])

        def has(pattern: str) -> bool:
            return re.search(pattern, text, re.IGNORECASE) is not None

        change_signal = has(r"\b(?:fix|repair|build|create|implement|add|update|refactor|upgrade|improve|make|remove|delete|migrate|configure|optimize|optimi[sz]e|redesign|ship|generate|complete)\b|(?:بساز|درست|رفع|تعمیر|اضافه|پیاده|بهبود|ارتقا|کامل|تغییر|حذف|اصلاح|بازطراحی)")
        question_signal = has(r"^\s*(?:what|why|how|explain|describe|tell me)\b|^\s*(?:چرا|چیه|چیست|توضیح|چطور|چه)")
        if has(r"\b(?:only report|report only|do not modify|don't modify|without changing|read[- ]?only|no changes)\b|(?:فقط گزارش|تغییر نده|دست نزن|بدون تغییر)"):
            signals.append("scope:read_only")
        if question_signal:
            signals.append("language:question")
        if change_signal:
            signals.append("language:change")

        # Ordered classification combines lexical, consequence and repository-context signals.
        if has(r"\b(?:research|find the best|best library|best architecture|compare all alternatives|compare alternatives|benchmark|evaluate alternatives|landscape|technology selection|which library|which framework)\b|(?:تحقیق|بهترین کتابخانه|بهترین معماری|مقایسه گزینه|بررسی گزینه)"):
            primary = IntentType.RESEARCH_DISCOVERY
            confidence = 0.88
        elif has(r"\b(?:security|vulnerab|xss|csrf|ssrf|injection|authorization|authentication|permission bypass|tenant isolation|امنیت|آسیب پذیری|نفوذ)\b"):
            primary = IntentType.SECURITY_ASSESSMENT
            confidence = 0.84
        elif has(r"\b(?:performance|slow|latency|n\+1|bottleneck|optimi[sz]e|speed up|memory leak|کندی|کند|بهینه|عملکرد)\b|(?:چرا.*کند)"):
            primary = IntentType.PERFORMANCE_ENGINEERING
            confidence = 0.84
        elif has(r"\b(?:browser|ui|ux|responsive|overflow|accessibility|layout|console error|form submission|مرورگر|رابط کاربری|ریسپانسیو|دسترسی پذیری)\b"):
            primary = IntentType.BROWSER_UI_INVESTIGATION
            confidence = 0.82
        elif has(r"\b(?:production[- ]ready|quality assessment|project health|evaluate the project|assess the project|project audit|code audit|آماده تولید|ارزیابی پروژه|کیفیت پروژه)\b"):
            primary = IntentType.PROJECT_QUALITY_ASSESSMENT
            confidence = 0.86
        elif has(r"\b(?:continuously|continuous improvement|periodically improve|ongoing improvement|به طور مستمر|بهبود مستمر)\b"):
            primary = IntentType.CONTINUOUS_IMPROVEMENT
            confidence = 0.85
        elif has(r"\b(?:deep debug|intermittent|flaky|race condition|deadlock|memory leak|heisenbug)\b|(?:چرا.*(?:خطا|مشکل|کرش|خراب)|دیباگ عمیق)"):
            primary = IntentType.DEEP_DEBUGGING
            confidence = 0.86
        elif has(r"\b(?:fix|repair|resolve|bug|crash|broken|failing|failure|error|defect|رفع|تعمیر|باگ|خطا|خراب|درستش)\b"):
            if has(r"\b(?:autonomously|without asking|just repair|auto[- ]?fix)\b"):
                primary = IntentType.AUTONOMOUS_REPAIR
            else:
                primary = IntentType.BUG_DIAGNOSIS
            confidence = 0.86
        elif has(r"\b(?:refactor|clean ?up|restructure|rename module|بازآرایی|بازنویسی ساختار)\b"):
            primary = IntentType.REFACTORING
            confidence = 0.82
        elif has(r"\b(?:architecture|architectural|scalab|modular|monolith|microservice|معماری)\b"):
            primary = IntentType.ARCHITECTURE_IMPROVEMENT
            confidence = 0.8
        elif has(r"\b(?:build|create|implement|add|develop|make .* feature|make .* page|generate|بساز|ایجاد|پیاده سازی|اضافه کن)\b"):
            primary = IntentType.FEATURE_IMPLEMENTATION
            confidence = 0.8
        elif has(r"\b(?:complete|full|whole project|everything|end[- ]to[- ]end|make sure everything works|improve this project|enhance|upgrade|کامل|همه|کل پروژه|بهبود)\b"):
            primary = IntentType.FULL_PROJECT_ENGINEERING
            confidence = 0.78
        elif has(r"\b(?:inspect|review|analy[sz]e|audit|assess|status|overview|architecture map|بررسی|تحلیل|گزارش|وضعیت)\b"):
            primary = IntentType.CODE_INVESTIGATION
            confidence = 0.82
        elif question_signal:
            primary = IntentType.QUESTION_EXPLANATION
            confidence = 0.82
        else:
            primary = IntentType.FULL_PROJECT_ENGINEERING if change_signal else IntentType.QUESTION_EXPLANATION
            confidence = 0.6

        # Context can refine ambiguous requests without overriding explicit scope.
        if inventory is not None:
            context["primary_language"] = getattr(inventory, "primary_language", None)
            context["is_polyglot"] = getattr(inventory, "is_polyglot", None)
            context["frameworks"] = [getattr(f, "name", str(f)) for f in getattr(inventory, "frameworks", [])]
        if context.get("failing_tests") and primary == IntentType.QUESTION_EXPLANATION:
            primary = IntentType.BUG_DIAGNOSIS
            confidence = max(confidence, 0.72)
            signals.append("context:failing_tests")
        if context.get("answers"):
            signals.append("context:user_answers_present")

        # Preserve the three-mode architecture; pure questions/research never silently become edits.
        if not explicit and mode_value == ExecutionMode.FULL_ENGINEERING.value and primary in {IntentType.QUESTION_EXPLANATION, IntentType.RESEARCH_DISCOVERY, IntentType.PROJECT_QUALITY_ASSESSMENT} and not change_signal:
            mode_value = ExecutionMode.REPORT.value
            signals.append("mode:read_only_for_question_or_research")
        if not explicit and primary in {IntentType.QUESTION_EXPLANATION, IntentType.RESEARCH_DISCOVERY} and not change_signal:
            mode_value = ExecutionMode.REPORT.value
        if mode_value == ExecutionMode.REPORT.value:
            mode_value = ExecutionMode.REPORT.value

        profile = "report_only" if mode_value == "report" else ("diagnose" if mode_value == "debug" and not change_signal else "repair" if mode_value == "debug" else "continuous_improvement" if primary == IntentType.CONTINUOUS_IMPROVEMENT else "full_engineering")
        risk = "low"
        if primary in {IntentType.SECURITY_ASSESSMENT, IntentType.AUTONOMOUS_REPAIR, IntentType.FULL_PROJECT_ENGINEERING, IntentType.PROJECT_QUALITY_ASSESSMENT} or has(r"\b(?:production|deploy|payment|trading|live|database|migration|secret|پروداکشن|پرداخت|معاملات)\b"):
            risk = "medium" if primary not in {IntentType.SECURITY_ASSESSMENT, IntentType.AUTONOMOUS_REPAIR} else "high"
        permissions = ["read.project"] if mode_value == "report" else ["read.project", "run.tests", "write.memory", "write.source"]
        if mode_value != "report" and has(r"\b(?:browser|ui|frontend|web|store|checkout|مرورگر|فروشگاه)\b"):
            permissions.append("browser.local")
        approvals = []
        if has(r"\b(?:production deploy|deploy to production|git push|delete data|destructive|real payment|live trading|send sms|send email|major upgrade)\b|(?:دیپلوی|پوش|حذف داده|پرداخت واقعی|معاملات واقعی)"):
            approvals.append("Sensitive operations named in the request still require explicit authorization; clarification never grants it.")
        assumptions = [
            "Deep Engineering is the default invariant; irrelevant checks may be skipped only with an explicit reason in the plan/report.",
            "Conversation language is not treated as the business jurisdiction.",
        ]
        if not explicit:
            assumptions.append(f"Mode '{mode_value}' selected from request scope, repository context and explicit read-only/change signals.")
        return IntentAnalysis(
            primary_intent=primary,
            confidence=confidence,
            mode=mode_value,
            profile=profile,
            requested_outcome=request.strip()[:500],
            secondary_intents=[],
            signals=list(dict.fromkeys(signals)),
            assumptions=assumptions,
            risk=risk,
            permissions=permissions,
            approval_requirements=approvals,
            context_used=context,
            explicit_mode=explicit,
            read_only=mode_value == "report",
        )


__all__ = ["IntentAnalysis", "IntentAnalyzer", "IntentType"]
