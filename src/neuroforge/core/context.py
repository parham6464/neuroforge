"""Context manager: prioritised, budgeted assembly of task context.

Stable identity/instructions stay out of the task context; the task, blueprint,
affected symbols, discovered requirements, memory and knowledge compete for a
measured character budget. Low-priority sections are dropped first.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ContextSection:
    name: str
    priority: int
    content: str
    truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContextPack:
    sections: list[ContextSection] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    max_chars: int = 48000
    total_chars: int = 0
    estimated_tokens: int = 0

    def render(self) -> str:
        blocks = []
        for section in self.sections:
            suffix = "\n…[section truncated to fit context budget]" if section.truncated else ""
            blocks.append(f"<!-- section: {section.name} (priority {section.priority}) -->\n{section.content}{suffix}")
        return "\n\n".join(blocks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sections": [s.to_dict() for s in self.sections],
            "dropped": self.dropped,
            "max_chars": self.max_chars,
            "total_chars": self.total_chars,
            "estimated_tokens": self.estimated_tokens,
            "rendered": self.render(),
        }


def _clip(text: str, limit: int) -> tuple[str, bool]:
    if limit <= 0:
        return "", True
    if len(text) <= limit:
        return text, False
    return text[: max(0, limit - 2)].rstrip() + " …", True


class ContextManager:
    def __init__(self, max_chars: int = 48000) -> None:
        if max_chars < 500:
            raise ValueError("max_chars must be at least 500")
        self.max_chars = max_chars

    def build(
        self,
        *,
        request: str,
        blueprint: Any,
        codebase: Any = None,
        product: Any = None,
        knowledge_hits: list[Any] | tuple[Any, ...] = (),
        memory_hits: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
        architecture: Any = None,
    ) -> ContextPack:
        sections: list[tuple[int, str, int, str]] = []  # (priority, name, cap, content)

        sections.append((0, "task", 1200, f"Request: {request}\nMode: {blueprint.mode.value}\nGoal: {blueprint.goal}"))
        sections.append((1, "blueprint", 12000, blueprint.to_markdown()))

        # Affected symbol outlines — cheap, high-signal code context.
        if codebase is not None and blueprint.affected_files:
            analyses = codebase.load_analyses()
            lines: list[str] = []
            for rel in blueprint.affected_files[:6]:
                analysis = analyses.get(rel)
                if not analysis:
                    continue
                lines.append(f"### {rel} ({analysis.language})")
                if analysis.routes:
                    for route in analysis.routes[:6]:
                        lines.append(f"- route {route.method} {route.path} -> {route.handler}")
                if analysis.models:
                    for model in analysis.models[:5]:
                        lines.append(f"- model {model.name}: {', '.join(list(model.fields)[:12])}")
                for symbol in analysis.symbols[:18]:
                    lines.append(f"- {symbol.kind} {symbol.name} (line {symbol.line})")
            if lines:
                sections.append((2, "affected_code_outline", 5000, "\n".join(lines)))

        if product is not None:
            req_lines = []
            for req in product.requirements[:16]:
                if req.category.value in {"essential", "expected"}:
                    marker = "discovered" if req.discovered else "requested"
                    req_lines.append(f"- [{req.category.value}/{marker}] {req.title} (coverage signal: {req.coverage})")
                elif req.category.value == "assumption":
                    req_lines.append(f"- [needs-confirmation] {req.title}")
            sections.append((3, "product_requirements", 4500, "\n".join(req_lines) or "No domain requirements detected."))

        if knowledge_hits:
            blocks = []
            for hit in [h for h in knowledge_hits if getattr(h, "text", None)][:3]:
                blocks.append(f"- {hit.citation()}\n  {hit.heading}: {hit.text[:420]}")
            if blocks:
                sections.append((4, "knowledge", 2800, "\n".join(blocks)))

        if architecture is not None:
            sections.append((4, "architecture", 1800, architecture.to_markdown()))

        if memory_hits:
            blocks = [f"- [{m.get('category')}/{m.get('id')}] {m.get('title')}: {str(m.get('excerpt', ''))[:160]}" for m in list(memory_hits)[:5]]
            sections.append((5, "project_memory", 1600, "\n".join(blocks)))

        ordered = sorted(sections, key=lambda item: item[0])
        pack = ContextPack(max_chars=self.max_chars)
        remaining = self.max_chars
        for priority, name, cap, content in ordered:
            if remaining < 120:
                pack.dropped.append(name)
                continue
            allowed = min(cap, remaining)
            clipped, truncated = _clip(content, allowed)
            if not clipped.strip():
                pack.dropped.append(name)
                continue
            pack.sections.append(ContextSection(name=name, priority=priority, content=clipped, truncated=truncated))
            remaining -= len(clipped) + 60
        rendered_len = sum(len(s.content) for s in pack.sections)
        pack.total_chars = min(rendered_len, self.max_chars)
        pack.estimated_tokens = pack.total_chars // 4
        return pack
