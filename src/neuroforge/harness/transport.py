"""Provider-independent interaction transports (CLI, scripted, headless)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


class InteractionTransport:
    name = "base"
    can_ask: bool = False

    def ask_question(self, question: dict[str, Any]) -> str | None:
        return None

    def describe_limitation(self) -> str:
        return "This transport cannot collect interactive answers; pending questions are persisted for a later supported channel."


class HeadlessInteractionTransport(InteractionTransport):
    name = "headless"
    can_ask = False

    def describe_limitation(self) -> str:
        return "Headless/CI transport cannot ask a human; questions are persisted as pending and never auto-answered."


class ScriptedInteractionTransport(InteractionTransport):
    name = "scripted"
    can_ask = True

    def __init__(self, answers: dict[str, str] | None = None) -> None:
        self.answers = dict(answers or {})

    def ask_question(self, question: dict[str, Any]) -> str | None:
        return self.answers.get(str(question.get("id")))


class CLIInteractionTransport(InteractionTransport):
    name = "cli"
    can_ask = True

    def __init__(self, *, input_fn: Callable[[str], str] = input, output_fn: Callable[[str], None] = print) -> None:
        self.input_fn = input_fn
        self.output_fn = output_fn

    def ask_question(self, question: dict[str, Any]) -> str | None:
        lines = ["", f"[{question.get('type', 'clarification')}] {question.get('question')}", f"Why: {question.get('why_it_matters', '')}"]
        options = question.get("options") or []
        for index, option in enumerate(options, start=1):
            lines.append(f"  {index}. {option.get('label')} — {option.get('consequences', '')}")
        if question.get("recommended_option"):
            lines.append(f"Recommended: {question.get('recommended_option')}")
        lines.append("Your answer (option number/label or free text): ")
        prompt = "\n".join(lines)
        for _ in range(5):
            raw = str(self.input_fn(prompt)).strip()
            if not raw:
                continue
            if options:
                if raw.isdigit() and 1 <= int(raw) <= len(options):
                    return str(options[int(raw) - 1].get("label"))
                for option in options:
                    if str(option.get("label", "")).strip().lower() == raw.lower():
                        return str(option.get("label"))
                if question.get("type") == "authorization":
                    continue
                return raw
            return raw
        return None


__all__ = ["CLIInteractionTransport", "HeadlessInteractionTransport", "InteractionTransport", "ScriptedInteractionTransport"]
