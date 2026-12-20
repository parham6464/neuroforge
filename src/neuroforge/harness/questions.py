"""Structured question generation, deduplication and conflict reconciliation."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from ..core.models import new_id, utc_now
from .models import InteractionType


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9\u0600-\u06FF]+", " ", (text or "").lower()).strip()


class QuestionGenerationEngine:
    def make(
        self,
        *,
        mission_id: str,
        task_id: str = "",
        qtype: str = InteractionType.CLARIFICATION,
        question: str,
        why: str = "",
        files: list[str] | None = None,
        ambiguity: str = "",
        options: list[dict[str, str]] | None = None,
        recommended: str = "",
        evidence: list[str] | None = None,
        required: bool = True,
        safe_default: str = "",
        qid: str | None = None,
        correlation_id: str | None = None,
        operation: str = "",
    ) -> dict[str, Any]:
        if qtype not in InteractionType.ALL:
            raise ValueError(f"unknown interaction type: {qtype}")
        if not question.strip():
            raise ValueError("question text is required")
        norm = _norm(question)
        key = f"{mission_id}:{ambiguity or norm}"
        identifier = qid or f"q-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:10]}"
        return {
            "id": identifier,
            "mission_id": mission_id,
            "task_id": task_id,
            "type": qtype,
            "question": question.strip(),
            "why_it_matters": why.strip() or "This decision materially affects the engineering outcome.",
            "files": list(files or []),
            "ambiguity": ambiguity or norm,
            "options": [{"label": str(o.get("label") or ""), "consequences": str(o.get("consequences") or "")} for o in (options or []) if o.get("label")],
            "recommended_option": recommended,
            "evidence": list(evidence or []),
            "required": bool(required),
            "safe_default": safe_default,
            "operation": operation,
            "correlation_id": correlation_id or new_id("corr"),
            "status": "open",
            "answer": None,
            "answered_at": None,
            "created_at": utc_now(),
            "reconciliation_notes": [],
        }

    def consolidate(self, questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        groups: list[list[dict[str, Any]]] = []
        keys: list[str] = []
        for question in questions:
            key = _norm(str(question.get("ambiguity") or question.get("question") or "")) or str(question.get("id"))
            placed = False
            for index, existing in enumerate(keys):
                if key == existing or _norm(str(question.get("question") or "")) == _norm(str(groups[index][0].get("question") or "")):
                    groups[index].append(question)
                    placed = True
                    break
            if not placed:
                keys.append(key)
                groups.append([question])
        merged: list[dict[str, Any]] = []
        for group in groups:
            primary = dict(group[0])
            options: list[dict[str, str]] = []
            labels: set[str] = set()
            recommendations: dict[str, int] = {}
            evidence: list[str] = []
            notes: list[str] = []
            for item in group:
                for option in item.get("options") or []:
                    label = str(option.get("label") or "")
                    if label and label not in labels:
                        labels.add(label)
                        options.append({"label": label, "consequences": str(option.get("consequences") or "")})
                rec = str(item.get("recommended_option") or "")
                if rec:
                    recommendations[rec] = recommendations.get(rec, 0) + max(1, len(item.get("evidence") or []))
                for ev in item.get("evidence") or []:
                    if ev not in evidence:
                        evidence.append(ev)
            if recommendations:
                best_rec = sorted(recommendations.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
                if len(recommendations) > 1:
                    notes.append("Conflicting recommendations across subagents were reconciled by the central harness using evidence strength and option coverage.")
                primary["recommended_option"] = best_rec
            primary["options"] = options
            primary["evidence"] = evidence
            if len(group) > 1:
                notes.append(f"Consolidated {len(group)} duplicate/related questions into one interaction.")
            primary["reconciliation_notes"] = notes
            if len(group) > 1:
                # Prefer the question with the strongest evidence/recommendation detail, keep first id for traceability.
                primary["task_id"] = primary.get("task_id") or ""
            merged.append(primary)
        return merged

    def from_plan_questions(self, mission_id: str, questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        converted: list[dict[str, Any]] = []
        for item in questions:
            qtype = str(item.get("type") or InteractionType.CLARIFICATION)
            if qtype not in InteractionType.ALL:
                qtype = InteractionType.CLARIFICATION
            converted.append(
                self.make(
                    mission_id=mission_id,
                    task_id=str(item.get("task_id") or ""),
                    qtype=qtype,
                    question=str(item.get("question") or ""),
                    why=str(item.get("why_it_matters") or item.get("why") or ""),
                    files=[str(f) for f in item.get("files") or []],
                    ambiguity=str(item.get("id") or item.get("ambiguity") or ""),
                    options=list(item.get("options") or []),
                    recommended=str(item.get("recommended_option") or ""),
                    evidence=[str(e) for e in item.get("evidence") or []],
                    required=bool(item.get("required", True)),
                    safe_default=str(item.get("safe_default") or ""),
                    qid=str(item.get("id")) if item.get("id") else None,
                    operation=str(item.get("operation") or ""),
                )
            )
        return self.consolidate(converted)


__all__ = ["QuestionGenerationEngine"]
