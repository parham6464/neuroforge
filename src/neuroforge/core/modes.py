"""Intent detection and execution-mode routing.

NeuroForge has exactly three modes: Report, Debug and Full Engineering. A small
feature request is still handled with full engineering intelligence; there is
no "normal/quick" mode that silently lowers quality.
"""

from __future__ import annotations

import re

from .models import ExecutionMode, IntentDecision

ZWNJ = "\u200c"
PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

_EXPLICIT_ALIASES = {
    "report": ExecutionMode.REPORT,
    "report_mode": ExecutionMode.REPORT,
    "debug": ExecutionMode.DEBUG,
    "debug_mode": ExecutionMode.DEBUG,
    "full": ExecutionMode.FULL_ENGINEERING,
    "full_engineering": ExecutionMode.FULL_ENGINEERING,
    "engineering": ExecutionMode.FULL_ENGINEERING,
}


def normalize_text(text: str) -> str:
    """Normalise Persian/Arabic variants, digits, ZWNJ and whitespace for matching."""
    text = text.translate(PERSIAN_DIGITS)
    text = text.replace("ي", "ی").replace("ك", "ک").replace("ۀ", "ه").replace("ـ", "")
    text = text.replace(ZWNJ, " ").replace("\u200f", "").replace("\u200e", "")
    return re.sub(r"\s+", " ", text).strip().lower()


_READ_ONLY_PATTERNS: list[tuple[str, str]] = [
    ("en:only-report", r"\b(?:only\s+(?:report|analy[sz]e|review|audit|inspect)|report\s+only|just\s+(?:report|analy[sz]e|inspect)|read[- ]?only)\b"),
    ("en:no-change", r"\b(?:do\s+not|don'?t|without)\s+(?:modify|change|touch|edit|changing|modifying)\b|\bno\s+changes?\b"),
    ("fa:only", r"(?:فقط|صرفا)\s+(?:گزارش|بررسی|تحلیل|بازبینی|بگو)"),
    ("fa:report-verb", r"(?:گزارش\s+(?:بده|بگیر|تهیه کن)|و\s+گزارش\s+بده)"),
    ("fa:no-change", r"(?:هیچ\s*(?:فایل|فایلی|چیزی|کدی|تغییری)?\s*(?:رو|را)?\s*تغییر\s*نده|تغییر\s*نده|دست\s*نزن|بدون\s+(?:هیچ\s+)?تغییر|ویرایش\s*نکن|اصلاح\s*نکن|هیچی\s+رو\s+عوض\s+نکن)"),
]

_COMPLETION_PATTERNS: list[tuple[str, str]] = [
    ("en:complete", r"\b(full\s+(?:engineering|review|audit|implementation)|complete(?:ly)?|comprehensive|end[- ]to[- ]end|entire\s+(?:project|system|codebase)|whole\s+(?:project|system))\b"),
    ("fa:complete", r"(?:کامل\s+کن|تکمیل\s+کن|کامل\s+کنید|جامع|کامل\s+بررسی|کل\s+(?:پروژه|سیستم)|همه\s+(?:بخش|قسمت)ها|سر\s*تا\s*ته)"),
]

_CHANGE_PATTERNS: list[tuple[str, str]] = [
    ("en:change", r"\b(add|implement|build|create|make|fix|update|refactor|upgrade|complete|develop|write|remove|delete|migrate|integrate|support|enable|configure|optimi[sz]e|improve|redesign|ship|generate|setup|set\s+up|expose|extend)\b"),
    ("fa:change", r"(?:بساز|بسازید|درست\s*کن|درست\s*کنید|درستش\s*کن|اضافه\s*کن|اضافه\s*کنید|اضافه\s*شود|پیاده\s*سازی|پیاده\s*کن|کامل\s*کن|کامل\s*کنید|تکمیل\s*کن|ارتقا|بهبود|تغییر\s*بده|عوض\s*کن|حذف\s*کن|پاک\s*کن|رفع\s*کن|برطرف\s*کن|بنویس|طراحی\s*کن|اصلاح\s*کن|مهاجرت|یکپارچه|پشتیبانی\s*کن|مجهز\s*کن|متصل\s*کن|بازطراحی)"),
]

_DEBUG_PATTERNS: list[tuple[str, str]] = [
    ("en:why", r"\bwhy\s+(?:does|is|do|are|did|am|would|can)\b"),
    ("en:debug", r"\b(debug|root\s*cause|traceback|stack\s*trace|exception|crash(?:es|ed|ing)?|broken|bug|failing|fails?|failure)\b"),
    ("en:symptom", r"\b(not\s+working|doesn'?t\s+work|(?:gives?|returns?|throws?|shows?)\b.*\b(?:error|500|exception|traceback)|(?:error|500|404)\b.*\b(?:after|when|on|in)\b)\b"),
    ("fa:why", r"(?:چرا\b.*(?:خطا|ارور|مشکل|کار|نمی|نمیشه|خراب|کرش)|چرا\s+این)"),
    ("fa:bug", r"(?:خطا|ارور|استثنا|کرش|فریز|باگ|دیباگ|کار\s*نمی\s*کن|نمی\s*شه|نمیشه|مشکل\s+داره|خراب\s+شده|خرابه|ریجکت\s+می|ریست\s+می\s*شه)"),
    ("fa:fix-bug", r"(?:رفع\s*(?:مشکل|باگ|خطا)|درستش\s*کن|حل\s*کن|برطرف\s*کن)"),
]

_ANALYSIS_PATTERNS: list[tuple[str, str]] = [
    ("en:analyze", r"\b(analy[sz]e|review|audit|inspect|assess|evaluate|status|overview|architecture\s+map)\b"),
    ("fa:analyze", r"(?:بررسی\s*کن|بررسی\s*کنید|تحلیل\s*کن|بازبینی\s*کن|ارزیابی\s*کن|گزارش|وضعیت\s+(?:پروژه|سیستم))"),
]


def _matches(patterns: list[tuple[str, str]], text: str) -> list[str]:
    return [label for label, pattern in patterns if re.search(pattern, text)]


def classify_intent(request: str, explicit: str | None = None) -> IntentDecision:
    """Decide which of the three missions the user asked for.

    Explicit instructions always win. Auto-detection is deliberately
    transparent: the returned signals show exactly why the mode was chosen.
    """
    if explicit:
        key = explicit.strip().lower().replace("-", "_").replace(" ", "_")
        if key not in _EXPLICIT_ALIASES:
            raise ValueError(f"unknown mode: {explicit}")
        return IntentDecision(
            mode=_EXPLICIT_ALIASES[key],
            confidence=1.0,
            reason="explicit mode selected by the caller",
            signals=[f"explicit:{key}"],
            explicit=True,
        )

    text = normalize_text(request)
    read_only = _matches(_READ_ONLY_PATTERNS, text)
    if read_only:
        return IntentDecision(
            mode=ExecutionMode.REPORT,
            confidence=0.95,
            reason="read-only instruction overrides every other signal",
            signals=read_only,
            explicit=True,
        )

    completion = _matches(_COMPLETION_PATTERNS, text)
    changes = _matches(_CHANGE_PATTERNS, text)
    bugs = _matches(_DEBUG_PATTERNS, text)
    analysis = _matches(_ANALYSIS_PATTERNS, text)

    # "Complete/upgrade the whole ordering system" is a Full Engineering mission,
    # even if it mentions finding bugs on the way.
    direct_debug_question = any(s in {"en:why", "fa:why"} for s in bugs)
    if completion and (changes or analysis) and not direct_debug_question:
        return IntentDecision(
            mode=ExecutionMode.FULL_ENGINEERING,
            confidence=0.85,
            reason="user asked for broad, complete engineering work",
            signals=completion + changes[:3],
        )

    if bugs:
        return IntentDecision(
            mode=ExecutionMode.DEBUG,
            confidence=0.9 if changes or analysis or direct_debug_question else 0.8,
            reason="a defect or unexpected behaviour is described",
            signals=bugs + changes[:2] + analysis[:2],
        )

    if analysis and not changes:
        return IntentDecision(
            mode=ExecutionMode.REPORT,
            confidence=0.85,
            reason="user asked for analysis/reporting without a requested change",
            signals=analysis,
        )

    return IntentDecision(
        mode=ExecutionMode.FULL_ENGINEERING,
        confidence=0.75 if changes else 0.6,
        reason="default mission: best-first engineering, including implicit requirements",
        signals=changes + completion[:2] + analysis[:2],
    )
