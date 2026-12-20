"""Persistent decision ledger and question store for interactive missions."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from ..core.models import new_id, utc_now
from .models import InteractionType
from .questions import QuestionGenerationEngine

_DECISION_SOURCES = {"USER_EXPLICIT", "USER_CLARIFIED", "REPOSITORY_EVIDENCE", "TEST_EVIDENCE", "TOOL_EVIDENCE", "ENGINEERING_INFERENCE", "TEMPORARY_ASSUMPTION"}


class DecisionLedger:
    def __init__(self, state_dir: str | Path, mission_id: str) -> None:
        self.state_dir = Path(state_dir).expanduser().resolve()
        self.mission_id = mission_id
        self.directory = self.state_dir / mission_id
        self.path = self.directory / "decisions.json"
        self._data: dict[str, Any] = {"schema_version": 1, "mission_id": mission_id, "decisions": [], "questions": [], "authorizations": [], "updated_at": utc_now()}
        self._load()

    def _load(self) -> None:
        if self.path.is_file():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("schema_version") == 1:
                self._data = data

    def _save(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        self._data["updated_at"] = utc_now()
        payload = json.dumps(self._data, indent=2, ensure_ascii=False) + "\n"
        fd, temp = tempfile.mkstemp(prefix=".nf-decisions-", dir=str(self.directory))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)

    # ------------------------------------------------------------------ decisions
    def record_decision(
        self,
        *,
        decision_type: str,
        statement: str,
        source: str,
        evidence: list[str] | None = None,
        alternatives: list[str] | None = None,
        confidence: str = "medium",
        question_id: str | None = None,
        scope: str = "",
    ) -> dict[str, Any]:
        if source not in _DECISION_SOURCES:
            raise ValueError(f"unknown decision source: {source}")
        record = {
            "id": new_id("dec"),
            "mission_id": self.mission_id,
            "question_id": question_id,
            "decision_type": decision_type,
            "statement": statement.strip(),
            "source": source,
            "evidence": list(evidence or []),
            "alternatives": list(alternatives or []),
            "confidence": confidence,
            "scope": scope,
            "status": "active",
            "created_at": utc_now(),
            "invalidated_at": None,
            "invalidation_reason": "",
        }
        self._data["decisions"].append(record)
        self._save()
        return record

    def get_decision(self, decision_id: str) -> dict[str, Any] | None:
        return next((d for d in self._data["decisions"] if d["id"] == decision_id), None)

    def decisions(self) -> list[dict[str, Any]]:
        return list(self._data["decisions"])

    def invalidate_assumptions(self, *, reason: str, evidence: list[str] | None = None, keywords: list[str] | None = None) -> list[dict[str, Any]]:
        invalidated: list[dict[str, Any]] = []
        for decision in self._data["decisions"]:
            if decision.get("decision_type") != "assumption" or decision.get("status") != "active":
                continue
            if keywords and not any(word.lower() in decision.get("statement", "").lower() for word in keywords):
                continue
            decision["status"] = "invalidated"
            decision["invalidated_at"] = utc_now()
            decision["invalidation_reason"] = reason
            decision["invalidation_evidence"] = list(evidence or [])
            invalidated.append(decision)
        if invalidated:
            self._save()
        return invalidated

    # ------------------------------------------------------------------ questions
    def questions(self) -> list[dict[str, Any]]:
        return list(self._data["questions"])

    def pending_questions(self) -> list[dict[str, Any]]:
        return [q for q in self._data["questions"] if q.get("status") == "open"]

    def get_question(self, question_id: str) -> dict[str, Any] | None:
        return next((q for q in self._data["questions"] if q["id"] == question_id), None)

    def create_question(
        self,
        *,
        qtype: str = InteractionType.CLARIFICATION,
        question: str,
        why_it_matters: str = "",
        options: list[dict[str, str]] | None = None,
        recommended_option: str = "",
        evidence: list[str] | None = None,
        required: bool = True,
        safe_default: str = "",
        task_id: str = "",
        ambiguity: str = "",
        files: list[str] | None = None,
        qid: str | None = None,
        operation: str = "",
    ) -> dict[str, Any]:
        if qid:
            existing = self.get_question(qid)
            if existing is not None:
                return existing
        created = QuestionGenerationEngine().make(
            mission_id=self.mission_id, task_id=task_id, qtype=qtype, question=question, why=why_it_matters,
            files=files, ambiguity=ambiguity, options=options, recommended=recommended_option, evidence=evidence,
            required=required, safe_default=safe_default, qid=qid, operation=operation,
        )
        self._data["questions"].append(created)
        self._save()
        return created

    @staticmethod
    def _infer_operation(question: dict[str, Any]) -> str:
        if question.get("operation"):
            return str(question["operation"])
        text = f"{question.get('question', '')} {question.get('why_it_matters', '')}".lower()
        if "production" in text and "deploy" in text:
            return "deploy.production"
        if "git push" in text or "push to remote" in text:
            return "git.push"
        if "delete" in text or "destructive" in text:
            return "destructive.operation"
        return str(question.get("id") or "authorization")

    def answer_question(self, question_id: str, answer: str, *, source: str = "USER_CLARIFIED") -> dict[str, Any]:
        question = self.get_question(question_id)
        if question is None:
            raise KeyError(f"unknown question: {question_id}")
        if question.get("status") != "open":
            raise ValueError(f"question {question_id} is already {question.get('status')}")
        if source not in _DECISION_SOURCES:
            raise ValueError(f"unknown answer source: {source}")
        text = str(answer).strip()
        if not text:
            raise ValueError("answer cannot be empty")
        if question.get("type") == InteractionType.AUTHORIZATION:
            if source != "USER_EXPLICIT":
                raise ValueError("authorization requires USER_EXPLICIT source; clarification answers cannot authorize restricted operations")
            normalized = text.lower()
            if normalized not in {"approve", "deny"}:
                raise ValueError("authorization answer must be 'approve' or 'deny'")
            question["answer"] = normalized
            question["status"] = "answered"
            question["answered_at"] = utc_now()
            question["answer_source"] = source
            scope = self._infer_operation(question)
            self._data["authorizations"].append({"question_id": question_id, "operation": scope, "approved": normalized == "approve", "source": source, "at": utc_now(), "evidence": question.get("evidence", [])})
        else:
            question["answer"] = text
            question["status"] = "answered"
            question["answered_at"] = utc_now()
            question["answer_source"] = source
        decision = self.record_decision(
            decision_type=question.get("type", "clarification"),
            statement=f"{question.get('question')} -> {question.get('answer')}",
            source=source,
            evidence=list(question.get("evidence") or []) + [f"question:{question_id}"],
            alternatives=[opt.get("label", "") for opt in question.get("options", []) if opt.get("label") and opt.get("label") != question.get("answer")],
            question_id=question_id,
            scope=question.get("answer") if question.get("type") == InteractionType.AUTHORIZATION else "",
        )
        question["decision_id"] = decision["id"]
        self._save()
        return question

    def cancel_question(self, question_id: str, *, reason: str = "cancelled") -> dict[str, Any]:
        question = self.get_question(question_id)
        if question is None:
            raise KeyError(f"unknown question: {question_id}")
        if question.get("status") == "open":
            question["status"] = "cancelled"
            question["cancel_reason"] = reason
            question["cancelled_at"] = utc_now()
            self._save()
        return question

    def is_authorized(self, operation: str) -> bool:
        for entry in self._data["authorizations"]:
            if not entry.get("approved"):
                continue
            scope = str(entry.get("operation") or "").lower()
            wanted = operation.lower()
            if scope == wanted or wanted in scope or scope in wanted:
                return True
            if wanted == "deploy.production" and "deploy" in scope and "production" in scope:
                return True
        return False

    def snapshot(self) -> dict[str, Any]:
        return {"decisions": len(self._data["decisions"]), "pending_questions": len(self.pending_questions()), "authorizations": len(self._data["authorizations"]), "active_assumptions": sum(1 for d in self._data["decisions"] if d.get("decision_type") == "assumption" and d.get("status") == "active")}


__all__ = ["DecisionLedger"]
