"""File/symbol dependency graph built from resolved imports."""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from .analyzers import FileAnalysis


class DependencyGraph:
    def __init__(self, analyses: dict[str, FileAnalysis], edges: list[tuple[str, str, str]] | None = None) -> None:
        self.analyses = analyses
        self.adjacency: dict[str, set[str]] = defaultdict(set)
        self.reverse: dict[str, set[str]] = defaultdict(set)
        if edges is None:
            for rel, analysis in analyses.items():
                for imp in analysis.imports:
                    if imp.resolved and imp.resolved != rel:
                        self.add_edge(rel, imp.resolved)
        else:
            for src, dst, _kind in edges:
                if src != dst:
                    self.add_edge(src, dst)

    @classmethod
    def from_index(cls, index: Any) -> DependencyGraph:
        return cls(index.load_analyses(), index.edges())

    def add_edge(self, src: str, dst: str) -> None:
        self.adjacency[src].add(dst)
        self.reverse[dst].add(src)

    def dependencies(self, file: str, *, transitive: bool = False, depth: int = 1) -> set[str] | dict[str, int]:
        if transitive:
            return self.transitive(file, reverse=False, depth=depth)
        return set(self.adjacency.get(file, set()))

    def dependents(self, file: str, *, transitive: bool = False, depth: int = 1) -> set[str] | dict[str, int]:
        if transitive:
            return self.transitive(file, reverse=True, depth=depth)
        return set(self.reverse.get(file, set()))

    def transitive(self, start: str, *, reverse: bool = False, depth: int = 3) -> dict[str, int]:
        """Breadth-first traversal returning ``{node: distance}`` excluding the start."""
        graph = self.reverse if reverse else self.adjacency
        seen: dict[str, int] = {}
        queue: deque[tuple[str, int]] = deque([(start, 0)])
        while queue:
            node, dist = queue.popleft()
            if dist >= depth:
                continue
            for neighbour in sorted(graph.get(node, set())):
                if neighbour == start or neighbour in seen:
                    continue
                seen[neighbour] = dist + 1
                queue.append((neighbour, dist + 1))
        return seen

    def symbol_files(self, symbol: str) -> set[str]:
        needle = symbol.lower()
        found: set[str] = set()
        for rel, analysis in self.analyses.items():
            for sym in analysis.symbols:
                short = sym.name.lower().rsplit(".", 1)[-1]
                if short == needle or sym.name.lower() == needle:
                    found.add(rel)
        return found

    def symbols_in(self, file: str) -> list[dict[str, Any]]:
        analysis = self.analyses.get(file)
        if not analysis:
            return []
        return [{"kind": s.kind, "name": s.name, "line": s.line} for s in analysis.symbols]

    def external_dependencies(self) -> dict[str, list[str]]:
        """Unresolved import roots per language, as a rough external-dependency view."""
        external: dict[str, set[str]] = defaultdict(set)
        for analysis in self.analyses.values():
            for imp in analysis.imports:
                if imp.resolved or not imp.raw or imp.raw.startswith("."):
                    continue
                raw = imp.raw
                if analysis.language == "python":
                    root = raw.lstrip(".").split(".")[0]
                elif analysis.language in {"javascript", "typescript"}:
                    parts = raw.split("/")
                    root = "/".join(parts[:2]) if raw.startswith("@") and len(parts) >= 2 else parts[0]
                elif analysis.language == "dart":
                    root = raw
                else:
                    root = raw.split("/")[0]
                if root and root not in {"", "package"}:
                    external[analysis.language].add(root)
        return {lang: sorted(names) for lang, names in external.items()}

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": sorted(self.analyses),
            "edges": sorted(
                ({"from": src, "to": dst} for src in self.adjacency for dst in self.adjacency[src]),
                key=lambda edge: (edge["from"], edge["to"]),
            ),
            "external": self.external_dependencies(),
        }

    def to_mermaid(self, max_nodes: int = 40) -> str:
        nodes = sorted(self.analyses)[:max_nodes]
        node_set = set(nodes)
        lines = ["flowchart LR"]
        ids = {name: f"n{i}" for i, name in enumerate(nodes)}
        for name, node_id in ids.items():
            label = name.replace('"', "'")
            lines.append(f'  {node_id}["{label}"]')
        for src in nodes:
            for dst in sorted(self.adjacency.get(src, set())):
                if dst in node_set:
                    lines.append(f"  {ids[src]} --> {ids[dst]}")
        if len(self.analyses) > max_nodes:
            lines.append(f"  %% truncated: showing {max_nodes} of {len(self.analyses)} files")
        return "\n".join(lines)
