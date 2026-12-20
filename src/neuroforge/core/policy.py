"""Best-First Engineering policy and anti-deferral checks.

Rule: implement the best justified production-quality solution for the current
task. Do not postpone an obvious, feasible improvement behind "we can improve
this later". Genuinely speculative ideas are recorded instead of forced.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

# Explicit deferral phrases are high-signal: they usually mean the agent is
# intentionally shipping a known-inferior implementation.
_DEFERRAL_SIGNALS: list[tuple[str, str, str]] = [
    ("high", r"improve\s+(?:this|it|that)?\s*later|(?:we|i)\s+can\s+(?:improve|fix|add|do|handle)[^.\n]{0,60}\blater\b", "deferred improvement"),
    ("high", r"\bfor\s+now\b[^.\n]{0,80}(?:simple|basic|temporary|enough|skip|without)|(?:simple|basic|temporary)[^.\n]{0,80}\bfor\s+now\b", "temporary solution"),
    ("high", r"\bfuture\s+(?:phase|iteration)\b|\bin\s+a\s+(?:later|future)\s+(?:phase|iteration|version)\b", "deferred to future phase"),
    ("high", r"\bquick\s+(?:and\s+dirty|hack|workaround)\b|\btemporary\s+(?:workaround|solution|fix)\b", "temporary workaround"),
    ("high", r"(?:بعدا|بعداً)[^.\n]{0,40}(?:بهترش|درستش|کاملش|اضافه|اوکی|حل)\s*(?:می\s*کنیم|می‌کنیم)?|فعلا\s+(?:همین\s+)?کافیه|برای\s+فعلا\s+(?:ساده|همین)|موقت(?:ی)?\s+(?:است|باشه|کافیه)|در\s+فاز\s+بعد|نسخه\s+بعدی\s+(?:اضافه|درست)", "تعویق به آینده"),
    ("medium", r"\bTODO\b|\bFIXME\b|\bXXX\b", "todo marker"),
]


class WorkCategory(str, Enum):
    A_ESSENTIAL_COMPLETION = "A_essential_completion"
    B_HIGH_VALUE_IMPROVEMENT = "B_high_value_improvement"
    C_INDEPENDENT_CAPABILITY = "C_independent_capability"
    D_SPECULATIVE = "D_speculative"


@dataclass
class DeferralHit:
    line: int
    severity: str
    label: str
    text: str


@dataclass
class ScopeDecision:
    title: str
    category: WorkCategory
    action: str  # implement_now | implement_if_feasible | record_idea
    reason: str


def classify_work(title: str, description: str = "", *, aligned: bool = True, essential: bool = False) -> ScopeDecision:
    """Apply the Autonomous Expansion Decision Policy."""
    if essential:
        return ScopeDecision(title, WorkCategory.A_ESSENTIAL_COMPLETION, "implement_now", "required for correctness, security or product integrity")
    if aligned:
        return ScopeDecision(title, WorkCategory.B_HIGH_VALUE_IMPROVEMENT, "implement_if_feasible", "materially improves the product and fits its vision")
    return ScopeDecision(title, WorkCategory.D_SPECULATIVE, "record_idea", "alignment with the product vision is not established")


class BestFirstPolicy:
    def scan_text(self, text: str, *, include_medium: bool = True) -> list[DeferralHit]:
        hits: list[DeferralHit] = []
        for number, line in enumerate(text.splitlines(), start=1):
            for severity, pattern, label in _DEFERRAL_SIGNALS:
                if severity == "medium" and not include_medium:
                    continue
                if re.search(pattern, line, flags=re.IGNORECASE):
                    hits.append(DeferralHit(line=number, severity=severity, label=label, text=line.strip()[:240]))
        return hits

    def scan_added_lines(self, diff_text: str) -> list[DeferralHit]:
        """Scan only added lines in a unified diff, keeping real target line numbers."""
        hits: list[DeferralHit] = []
        current_file = ""
        new_line = 0
        for raw in diff_text.splitlines():
            if raw.startswith("+++ b/"):
                current_file = raw[6:]
                continue
            match = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)", raw)
            if match:
                new_line = int(match.group(1))
                continue
            if raw.startswith("+") and not raw.startswith("+++"):
                line_text = raw[1:]
                for severity, pattern, label in _DEFERRAL_SIGNALS:
                    if re.search(pattern, line_text, flags=re.IGNORECASE):
                        hits.append(
                            DeferralHit(line=new_line, severity=severity, label=f"{label} in {current_file or 'diff'}", text=line_text.strip()[:240])
                        )
                new_line += 1
            elif raw.startswith("-") and not raw.startswith("---"):
                continue
            elif not raw.startswith("\\"):
                new_line += 1
        return hits

    def anti_shortcut_review(self, *, has_tests: bool | None, security_clean: bool | None, changed_files: list[str]) -> list[str]:
        """Return concrete gaps; an empty list is not proof of quality on its own."""
        gaps: list[str] = []
        if changed_files and has_tests is False:
            gaps.append("source files changed without any executed test evidence")
        if security_clean is False:
            gaps.append("open high/critical security findings")
        return gaps
