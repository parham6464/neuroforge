"""Change-impact analysis over the real dependency graph."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .codebase import CodebaseIndex
from .graph import DependencyGraph


@dataclass
class ImpactReport:
    changed_files: list[str] = field(default_factory=list)
    changed_symbols: list[str] = field(default_factory=list)
    seed_files: list[str] = field(default_factory=list)
    direct_dependents: list[str] = field(default_factory=list)
    transitive_dependents: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    affected_routes: list[dict[str, Any]] = field(default_factory=list)
    affected_models: list[dict[str, Any]] = field(default_factory=list)
    affected_tests: list[str] = field(default_factory=list)
    migration_required: bool | None = None
    risk: str = "low"
    risk_reasons: list[str] = field(default_factory=list)
    unknowns: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            "# Impact Analysis",
            "",
            f"**Risk:** `{self.risk}`  •  **Migration required:** `{self.migration_required}`",
            "",
            "## Changed / seeded files",
            *([f"- `{f}`" for f in self.seed_files] or ["_none_"]),
        ]
        if self.changed_symbols:
            lines += ["", "## Changed symbols", *[f"- `{s}`" for s in self.changed_symbols]]
        lines += ["", "## Direct dependents (import this code)", *([f"- `{f}`" for f in self.direct_dependents] or ["_none found_"])]
        if self.transitive_dependents:
            lines += ["", "## Indirect dependents", *[f"- `{f}`" for f in self.transitive_dependents]]
        if self.affected_routes:
            lines += ["", "## Affected HTTP routes / API contract"]
            lines += [f"- `{r['method']} {r['path']}` ({r.get('framework', '')}) in `{r['file']}`" for r in self.affected_routes]
        if self.affected_models:
            lines += ["", "## Affected data models", *[f"- `{m['name']}` in `{m['file']}`" for m in self.affected_models]]
        if self.affected_tests:
            lines += ["", "## Tests to execute", *[f"- `{t}`" for t in self.affected_tests]]
        if self.risk_reasons:
            lines += ["", "## Why this risk level", *[f"- {r}" for r in self.risk_reasons]]
        if self.unknowns:
            lines += ["", "## Unknowns", *[f"- {u}" for u in self.unknowns]]
        return "\n".join(lines) + "\n"


class ImpactAnalyzer:
    def __init__(self, index: CodebaseIndex) -> None:
        self.index = index
        self.graph = DependencyGraph.from_index(index)

    def analyze(
        self,
        changed_files: list[str] | tuple[str, ...] = (),
        changed_symbols: list[str] | tuple[str, ...] = (),
        *,
        depth: int = 3,
    ) -> ImpactReport:
        report = ImpactReport(changed_files=[f.replace("\\", "/") for f in changed_files], changed_symbols=list(changed_symbols))
        analyses = self.index.load_analyses()
        seeds: set[str] = set()
        for item in changed_files:
            rel = item.replace("\\", "/").lstrip("./")
            if "::" in rel:
                file_part, symbol_part = rel.split("::", 1)
                seeds.add(file_part)
                changed_symbols = list(changed_symbols) + [symbol_part]
            if rel in analyses:
                seeds.add(rel)
            else:
                report.unknowns.append(f"file is not in the index (new or ignored?): {rel}")
        for symbol in dict.fromkeys(changed_symbols):
            files = self.graph.symbol_files(symbol)
            if files:
                seeds.update(files)
            else:
                report.unknowns.append(f"symbol not found in index: {symbol}")

        report.seed_files = sorted(seeds)
        all_dependents: dict[str, int] = {}
        for seed in seeds:
            for node, dist in self.graph.transitive(seed, reverse=True, depth=depth).items():
                if node not in seeds:
                    all_dependents[node] = min(dist, all_dependents.get(node, dist))
        report.direct_dependents = sorted(node for node, dist in all_dependents.items() if dist == 1)
        report.transitive_dependents = sorted(node for node, dist in all_dependents.items() if dist > 1)
        deps: set[str] = set()
        for seed in seeds:
            deps.update(self.graph.adjacency.get(seed, set()))
        report.dependencies = sorted(deps - seeds)

        affected = seeds | set(all_dependents)
        symbol_short = {s.rsplit(".", 1)[-1].lower() for s in changed_symbols}
        routes = []
        for route in self.index.routes():
            handler_short = route["handler"].rsplit(".", 1)[-1].lower()
            if route["file"] in affected or handler_short in symbol_short:
                routes.append(route)
        report.affected_routes = routes
        report.affected_models = [
            {"name": m["name"], "file": m["file"], "fields": list(m.get("fields", {}))} for m in self.index.models() if m["file"] in affected
        ]
        tests = []
        for test_file in self.index.test_files():
            if test_file in affected:
                tests.append(test_file)
                continue
            # Symbol-level overlap for tests that mock/patch by name.
            analysis = analyses.get(test_file)
            if analysis and any(any(short in s.name.lower() for s in analysis.symbols) for short in symbol_short if len(short) > 3):
                tests.append(test_file)
        report.affected_tests = sorted(set(tests))

        changed_models = [m for m in self.index.models() if m["file"] in seeds]
        if changed_models:
            report.migration_required = True
        elif seeds and all(seeds):
            report.migration_required = False
        if report.unknowns and not seeds:
            report.migration_required = None

        reasons: list[str] = []
        score = 0
        if report.affected_routes:
            score += 2
            reasons.append(f"{len(report.affected_routes)} HTTP route(s)/API boundary(ies) are affected")
        if changed_models or report.affected_models:
            score += 2
            reasons.append(f"{len(report.affected_models)} data model(s) and their serializers/views are in the blast radius")
        if report.direct_dependents:
            score += 1
            reasons.append(f"{len(report.direct_dependents)} file(s) import the changed code directly")
        if len(all_dependents) >= 6:
            score += 1
            reasons.append(f"{len(all_dependents)} files depend on it transitively")
        if any(s.rsplit(".", 1)[-1] in {"User", "Order", "Payment", "Invoice", "Account"} for s in changed_symbols):
            score += 1
            reasons.append("a core domain symbol is being changed")
        if report.unknowns and not seeds:
            reasons.append("no indexed seed file was found, so the blast radius is unknown")
            report.risk = "unknown"
        elif score >= 3:
            report.risk = "high"
        elif score >= 1:
            report.risk = "medium"
        else:
            report.risk = "low"
            reasons.append("no internal dependents were found in the indexed codebase")
        report.risk_reasons = reasons
        return report
