"""Explicit business lifecycles: valid states, transitions, actors and side effects."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .domain import DomainPack, load_packs


@dataclass
class TransitionDecision:
    allowed: bool
    lifecycle: str
    current: str
    target: str
    reason: str
    actors: list[str] = field(default_factory=list)
    side_effects: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


class LifecycleEngine:
    """Checks whether a state transition is defined and who may perform it."""

    def __init__(self, packs: tuple[DomainPack, ...] | None = None) -> None:
        self.packs = packs or load_packs()
        self._index: dict[tuple[str, str], dict[str, Any]] = {}
        for pack in self.packs:
            for lifecycle in pack.lifecycles:
                self._index[(pack.id, lifecycle["name"])] = lifecycle

    def lifecycles(self, domain: str) -> list[dict[str, Any]]:
        return [lifecycle for (dom, _), lifecycle in self._index.items() if dom == domain]

    def check(self, domain: str, lifecycle: str, current: str, target: str, actor: str | None = None) -> TransitionDecision:
        definition = self._index.get((domain, lifecycle))
        if not definition:
            raise KeyError(f"unknown lifecycle: {domain}/{lifecycle}")
        states = definition.get("states", [])
        if current not in states or target not in states:
            return TransitionDecision(False, lifecycle, current, target, f"unknown state; valid states are {states}")
        for transition in definition.get("transitions", []):
            if transition.get("from") == current and transition.get("to") == target:
                actors = list(transition.get("actors", []))
                if actor and actors and actor not in actors:
                    return TransitionDecision(
                        False, lifecycle, current, target, f"actor '{actor}' is not allowed for this transition", actors, list(transition.get("side_effects", []))
                    )
                return TransitionDecision(
                    True, lifecycle, current, target, transition.get("condition", "allowed by lifecycle definition"), actors, list(transition.get("side_effects", []))
                )
        return TransitionDecision(False, lifecycle, current, target, f"no rule allows {current} -> {target}")

    def invalid_transitions(self, domain: str, lifecycle: str, current: str) -> list[str]:
        definition = self._index[(domain, lifecycle)]
        return [s for s in definition.get("states", []) if s != current and not self.check(domain, lifecycle, current, s).allowed]
