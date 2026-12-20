"""Interactive decision engine: investigate before asking, ask only for real human decisions."""

from __future__ import annotations

from .models import InteractionType, UncertaintyAssessment, UncertaintyDecision

_CATEGORY_QUESTION_TYPE = {
    "business_rule": InteractionType.BUSINESS_DECISION,
    "architecture": InteractionType.ARCHITECTURE_DECISION,
    "product": InteractionType.PRODUCT_DECISION,
    "debugging": InteractionType.DEBUGGING_DECISION,
    "ui_ux": InteractionType.UI_UX_DECISION,
    "repair": InteractionType.REPAIR_DECISION,
    "review": InteractionType.REVIEW_FEEDBACK,
    "clarification": InteractionType.CLARIFICATION,
    "authorization": InteractionType.AUTHORIZATION,
}


class InteractiveDecisionEngine:
    def evaluate(
        self,
        assessment: UncertaintyAssessment,
        *,
        category: str = "business_rule",
        can_investigate: bool = False,
        safe_default: str | None = None,
        reversible: bool | None = None,
        impact: float | None = None,
    ) -> UncertaintyDecision:
        a = assessment
        rev = a.reversibility if reversible is None else reversible
        imp = a.change_impact if impact is None else impact
        dims = a.to_dict()
        if category == "authorization" or (a.security_risk >= 0.8 and imp >= 0.8 and rev <= 0.2):
            return UncertaintyDecision("authorize", True, InteractionType.AUTHORIZATION, "Sensitive/irreversible operation requires explicit authorization; clarification cannot authorize it.", "", 0.95, dims)
        if can_investigate and a.evidence_completeness < 0.6:
            return UncertaintyDecision("investigate", False, None, "Uncertainty can be reduced by repository, tool or experiment evidence before involving the developer.", "", 0.8, dims)
        ambiguity = a.requirement_ambiguity
        if category == "business_rule":
            ambiguity = max(ambiguity, 1.0 - a.business_rule_confidence)
        elif category == "architecture":
            ambiguity = max(ambiguity, 1.0 - a.architectural_decision_confidence)
        elif category == "debugging":
            ambiguity = max(ambiguity, 1.0 - a.root_cause_confidence)
        high_impact = imp >= 0.65 or a.expected_cost_of_incorrect_decision >= 0.65 or rev <= 0.3
        if high_impact and ambiguity >= 0.5:
            return UncertaintyDecision("ask_human", True, _CATEGORY_QUESTION_TYPE.get(category, InteractionType.CLARIFICATION), "High-impact or hard-to-reverse decision has unresolved ambiguity that repository evidence cannot settle.", "", 0.8, dims)
        if safe_default and (not high_impact or rev >= 0.6):
            return UncertaintyDecision("proceed_with_assumption", False, None, "Low/medium-impact reversible decision has a documented safe default; proceed without interrupting the developer.", safe_default, 0.7, dims)
        if ambiguity >= 0.8:
            return UncertaintyDecision("ask_human", True, _CATEGORY_QUESTION_TYPE.get(category, InteractionType.CLARIFICATION), "Requirement ambiguity is too high to proceed safely without guessing.", "", 0.7, dims)
        return UncertaintyDecision("proceed", False, None, "Evidence is sufficient for this decision; proceed without asking.", "", 0.75, dims)


__all__ = ["InteractiveDecisionEngine"]
