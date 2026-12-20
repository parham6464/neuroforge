"""Interactive Engineering Harness: durable questions, answers, state and resume."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from ..core.models import utc_now
from .decision import InteractiveDecisionEngine
from .events import HarnessEventBus
from .ledger import DecisionLedger
from .models import InteractionState, InteractionStateMachine, InteractionType
from .questions import QuestionGenerationEngine, _norm
from .transport import HeadlessInteractionTransport, InteractionTransport


class InteractiveHarness:
    def __init__(
        self,
        project_root: str | Path,
        *,
        state_dir: str | Path | None = None,
        transport: InteractionTransport | None = None,
        decision_engine: InteractiveDecisionEngine | None = None,
        question_engine: QuestionGenerationEngine | None = None,
    ) -> None:
        self.root = Path(project_root).expanduser().resolve()
        self.state_dir = Path(state_dir) if state_dir else self.root / ".neuroforge"
        self.harness_root = self.state_dir / "harness"
        self.transport = transport or HeadlessInteractionTransport()
        self.decision_engine = decision_engine or InteractiveDecisionEngine()
        self.question_engine = question_engine or QuestionGenerationEngine()
        self._ledgers: dict[str, DecisionLedger] = {}
        self._buses: dict[str, HarnessEventBus] = {}

    # ------------------------------------------------------------------ persistence helpers
    def ledger(self, mission_id: str) -> DecisionLedger:
        if mission_id not in self._ledgers:
            self._ledgers[mission_id] = DecisionLedger(self.harness_root, mission_id)
        return self._ledgers[mission_id]

    def bus(self, mission_id: str) -> HarnessEventBus:
        if mission_id not in self._buses:
            self._buses[mission_id] = HarnessEventBus(self.harness_root, mission_id)
        return self._buses[mission_id]

    def _interaction_path(self, mission_id: str) -> Path:
        return self.harness_root / mission_id / "interaction.json"

    def _default_interaction(self, mission_id: str) -> dict[str, Any]:
        return {
            "mission_id": mission_id,
            "state": InteractionState.RUNNING,
            "state_history": [],
            "objective": "",
            "assumptions": [],
            "safety_restrictions": [
                "Production deploy, Git push, destructive operations, financial transactions, real messages, secret changes, privileged installs and major upgrades require explicit authorization.",
                "Clarification answers never authorize restricted operations.",
            ],
            "retries": 0,
            "completed_tasks": [],
            "pending_tasks": [],
            "evidence": [],
            "updated_at": utc_now(),
        }

    def _load_interaction(self, mission_id: str) -> dict[str, Any]:
        path = self._interaction_path(mission_id)
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    base = self._default_interaction(mission_id)
                    base.update(data)
                    return base
            except (OSError, ValueError):
                pass
        return self._default_interaction(mission_id)

    def _save_interaction(self, mission_id: str, data: dict[str, Any]) -> None:
        path = self._interaction_path(mission_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        data["updated_at"] = utc_now()
        payload = json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n"
        fd, temp = tempfile.mkstemp(prefix=".nf-interaction-", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)

    def _transition(self, mission_id: str, target: str) -> dict[str, Any]:
        data = self._load_interaction(mission_id)
        current = data.get("state", InteractionState.RUNNING)
        if current == target:
            return data
        machine = InteractionStateMachine(current)
        try:
            machine.transition(target)
            data["state"] = target
            data["state_history"] = [*data.get("state_history", []), *machine.history]
        except ValueError:
            # Keep the state machine valid; callers set preconditions before transitions.
            if current in {InteractionState.NEEDS_CLARIFICATION, InteractionState.NEEDS_HUMAN_DECISION, InteractionState.NEEDS_APPROVAL} and target == InteractionState.WAITING_FOR_USER:
                data["state"] = target
                data["state_history"] = [*data.get("state_history", []), {"from": current, "to": target}]
        self._save_interaction(mission_id, data)
        return data

    def set_context(self, mission_id: str, *, objective: str | None = None, completed_tasks: list[str] | None = None, pending_tasks: list[str] | None = None, evidence: list[str] | None = None, retries: int | None = None, safety_restrictions: list[str] | None = None) -> dict[str, Any]:
        data = self._load_interaction(mission_id)
        if objective is not None:
            data["objective"] = objective
        if completed_tasks is not None:
            data["completed_tasks"] = list(completed_tasks)
        if pending_tasks is not None:
            data["pending_tasks"] = list(pending_tasks)
        if evidence is not None:
            data["evidence"] = [*data.get("evidence", []), *[e for e in evidence if e not in data.get("evidence", [])]]
        if retries is not None:
            data["retries"] = int(retries)
        if safety_restrictions is not None:
            data["safety_restrictions"] = list(dict.fromkeys([*data.get("safety_restrictions", []), *safety_restrictions]))
        self._save_interaction(mission_id, data)
        return data

    # ------------------------------------------------------------------ question flow
    def create_question(self, mission_id: str, question: dict[str, Any], *, task_id: str = "") -> dict[str, Any]:
        ledger = self.ledger(mission_id)
        normalized = _norm(str(question.get("question") or ""))
        ambiguity = str(question.get("ambiguity") or question.get("id") or "")
        existing_open = next(
            (q for q in ledger.pending_questions() if q.get("id") == question.get("id") or (normalized and _norm(str(q.get("question") or "")) == normalized) or (ambiguity and str(q.get("ambiguity") or "") == ambiguity)),
            None,
        )
        if existing_open is not None:
            return existing_open
        qtype = str(question.get("type") or InteractionType.CLARIFICATION)
        if qtype not in InteractionType.ALL:
            qtype = InteractionType.CLARIFICATION
        created = ledger.create_question(
            qtype=qtype,
            question=str(question.get("question") or ""),
            why_it_matters=str(question.get("why_it_matters") or question.get("why") or ""),
            options=list(question.get("options") or []),
            recommended_option=str(question.get("recommended_option") or ""),
            evidence=[str(e) for e in question.get("evidence") or []],
            required=bool(question.get("required", True)),
            safe_default=str(question.get("safe_default") or ""),
            task_id=str(question.get("task_id") or task_id),
            ambiguity=ambiguity,
            files=[str(f) for f in question.get("files") or []],
            qid=str(question.get("id")) if question.get("id") else None,
            operation=str(question.get("operation") or ""),
        )
        bus = self.bus(mission_id)
        bus.emit("QUESTION_CREATED", {"question_id": created["id"], "type": created["type"], "required": created["required"]}, correlation_id=created.get("correlation_id"))
        bus.emit("QUESTION_PRESENTED", {"question_id": created["id"]}, correlation_id=created.get("correlation_id"))
        target = InteractionState.NEEDS_APPROVAL if created["type"] == InteractionType.AUTHORIZATION else InteractionState.NEEDS_CLARIFICATION if created["type"] == InteractionType.CLARIFICATION else InteractionState.NEEDS_HUMAN_DECISION
        data = self._load_interaction(mission_id)
        if not data.get("objective"):
            data["objective"] = f"Resolve decision: {created['question']}"
        current = data.get("state", InteractionState.RUNNING)
        if current in {InteractionState.RUNNING, InteractionState.WAITING_FOR_USER, InteractionState.RESUMING_EXECUTION, InteractionState.NEEDS_CLARIFICATION, InteractionState.NEEDS_HUMAN_DECISION, InteractionState.NEEDS_APPROVAL}:
            machine = InteractionStateMachine(current)
            if machine.can_transition(target):
                machine.transition(target)
                data["state"] = target
                data["state_history"] = [*data.get("state_history", []), *machine.history]
                self._save_interaction(mission_id, data)
        return created

    def ask(self, mission_id: str, question: dict[str, Any], *, transport: InteractionTransport | None = None) -> dict[str, Any]:
        created = self.create_question(mission_id, question)
        if created.get("status") == "answered":
            return created
        active_transport = transport or self.transport
        self._transition(mission_id, InteractionState.WAITING_FOR_USER)
        answer = None
        if active_transport.can_ask:
            try:
                answer = active_transport.ask_question(created)
            except Exception:
                answer = None
        if answer is not None and str(answer).strip():
            return self.submit_answer(mission_id, created["id"], str(answer), source="USER_CLARIFIED")
        data = self._load_interaction(mission_id)
        if data.get("state") != InteractionState.WAITING_FOR_USER:
            data["state"] = InteractionState.WAITING_FOR_USER
            self._save_interaction(mission_id, data)
        return {**created, "status": "waiting", "transport": active_transport.name, "transport_can_ask": active_transport.can_ask, "limitation": active_transport.describe_limitation() if not active_transport.can_ask else ""}

    def submit_answer(self, mission_id: str, question_id: str, answer: str, *, source: str = "USER_CLARIFIED") -> dict[str, Any]:
        ledger = self.ledger(mission_id)
        question = ledger.get_question(question_id)
        if question is None:
            raise KeyError(f"unknown question: {question_id}")
        answered = ledger.answer_question(question_id, answer, source=source)
        bus = self.bus(mission_id)
        bus.emit("ANSWER_RECEIVED", {"question_id": question_id, "source": source, "answer": answered.get("answer")}, correlation_id=answered.get("correlation_id"))
        bus.emit("DECISION_RECORDED", {"question_id": question_id, "decision_id": answered.get("decision_id"), "source": source}, correlation_id=answered.get("correlation_id"))
        data = self._load_interaction(mission_id)
        if data.get("state") in {InteractionState.NEEDS_CLARIFICATION, InteractionState.NEEDS_HUMAN_DECISION, InteractionState.NEEDS_APPROVAL, InteractionState.RUNNING, InteractionState.RESUMING_EXECUTION}:
            machine = InteractionStateMachine(data["state"])
            if machine.can_transition(InteractionState.WAITING_FOR_USER):
                machine.transition(InteractionState.WAITING_FOR_USER)
                data["state"] = InteractionState.WAITING_FOR_USER
                data["state_history"] = [*data.get("state_history", []), *machine.history]
        if data.get("state") == InteractionState.WAITING_FOR_USER:
            machine = InteractionStateMachine(data["state"])
            machine.transition(InteractionState.ANSWER_RECEIVED)
            machine.transition(InteractionState.DECISION_RESOLVED)
            data["state"] = InteractionState.DECISION_RESOLVED
            data["state_history"] = [*data.get("state_history", []), *machine.history]
        # Invalidate assumptions related to the answered domain.
        keywords: list[str] = []
        qid = question_id.lower()
        if qid.startswith("market.") or "country" in qid or "market" in qid:
            keywords = ["market", "country", "currency", "payment", "locale", "language"]
        elif qid.startswith("licens"):
            keywords = ["licens", "subscription", "perpetual"]
        elif qid.startswith("trading"):
            keywords = ["trading", "live", "paper", "simulation"]
        if keywords:
            invalidated = ledger.invalidate_assumptions(reason=f"answered question {question_id}: {answered.get('answer')}", evidence=[f"answer:{question_id}"], keywords=keywords)
            for item in invalidated:
                bus.emit("ASSUMPTION_INVALIDATED", {"decision_id": item["id"], "reason": item.get("invalidation_reason", "")}, correlation_id=answered.get("correlation_id"))
        self._save_interaction(mission_id, data)
        return answered

    def request_approval(self, mission_id: str, *, operation: str, description: str, evidence: list[str] | None = None, transport: InteractionTransport | None = None) -> dict[str, Any]:
        question = {
            "id": f"auth.{operation}",
            "type": InteractionType.AUTHORIZATION,
            "question": f"Do you explicitly authorize {description}?",
            "why_it_matters": "This operation is sensitive, externally visible or hard to reverse and requires explicit authorization.",
            "options": [{"label": "approve", "consequences": f"Allow only this scoped operation: {operation}"}, {"label": "deny", "consequences": "Do not perform the operation"}],
            "recommended_option": "deny",
            "evidence": list(evidence or []),
            "required": True,
            "operation": operation,
        }
        return self.ask(mission_id, question, transport=transport)

    def pending(self, mission_id: str) -> list[dict[str, Any]]:
        return self.ledger(mission_id).pending_questions()

    def is_authorized(self, mission_id: str, operation: str) -> bool:
        return self.ledger(mission_id).is_authorized(operation)

    def resume_context(self, mission_id: str) -> dict[str, Any]:
        data = self._load_interaction(mission_id)
        ledger = self.ledger(mission_id)
        decisions = ledger.decisions()
        return {
            "mission_id": mission_id,
            "objective": data.get("objective", ""),
            "interaction_state": data.get("state", InteractionState.RUNNING),
            "pending_questions": ledger.pending_questions(),
            "questions": ledger.questions(),
            "decisions": decisions,
            "assumptions": [d for d in decisions if d.get("decision_type") == "assumption" and d.get("status") == "active"],
            "evidence": data.get("evidence", []),
            "approval_status": {"authorizations": len([d for d in decisions if d.get("decision_type") == InteractionType.AUTHORIZATION]), "deploy.production": ledger.is_authorized("deploy.production")},
            "retries": data.get("retries", 0),
            "safety_restrictions": data.get("safety_restrictions", []),
            "completed_tasks": data.get("completed_tasks", []),
            "pending_tasks": data.get("pending_tasks", []),
            "state_history": data.get("state_history", []),
        }

    def snapshot(self, mission_id: str) -> dict[str, Any]:
        data = self._load_interaction(mission_id)
        ledger = self.ledger(mission_id)
        return {
            "state": data.get("state", InteractionState.RUNNING),
            "pending_questions": ledger.pending_questions(),
            "active_assumptions": [d for d in ledger.decisions() if d.get("decision_type") == "assumption" and d.get("status") == "active"],
            "decision_count": len(ledger.decisions()),
            "state_history": data.get("state_history", []),
            "transport": self.transport.name,
            "transport_can_ask": self.transport.can_ask,
        }

    def events(self, mission_id: str) -> list[dict[str, Any]]:
        return self.bus(mission_id).events()


__all__ = ["InteractiveHarness"]
