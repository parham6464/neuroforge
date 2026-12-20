"""Evidence-driven root-cause bookkeeping and traceback correlation.

This module does not ask a model for private chain-of-thought. It records
hypotheses, tests and evidence explicitly so a debugger can be audited.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from ..core.models import Hypothesis
from .codebase import CodebaseIndex
from .graph import DependencyGraph


@dataclass
class TraceFrame:
    file: str
    line: int | None
    function: str = ""
    raw: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_traceback(text: str) -> list[TraceFrame]:
    """Extract frames from Python and JavaScript stack traces."""
    frames: list[TraceFrame] = []
    for m in re.finditer(r'File "([^"]+)", line (\d+)(?:, in ([\w<>.]+))?', text):
        frames.append(TraceFrame(file=m.group(1), line=int(m.group(2)), function=m.group(3) or "", raw=m.group(0)))
    for m in re.finditer(r"^\s*at\s+(?:([\w$.<>]+)\s+\()?([^\s()]+):(\d+):(\d+)\)?", text, flags=re.MULTILINE):
        function, file, line = m.group(1) or "", m.group(2), int(m.group(3))
        if not file.startswith(("node:", "internal/", "<anonymous>")):
            frames.append(TraceFrame(file=file, line=line, function=function, raw=m.group(0).strip()))
    return frames


@dataclass
class RootCauseReport:
    hypotheses: list[dict[str, Any]] = field(default_factory=list)
    supported: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)
    open: list[str] = field(default_factory=list)
    next_step: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RootCauseAnalyzer:
    """Small finite-state tracker for hypotheses and their evidence."""

    def __init__(self) -> None:
        self.hypotheses: list[Hypothesis] = []

    def add_hypothesis(self, statement: str, test: str) -> Hypothesis:
        if not statement.strip() or not test.strip():
            raise ValueError("a hypothesis needs both a statement and a falsifiable test")
        hypothesis = Hypothesis(statement=statement.strip(), test=test.strip())
        self.hypotheses.append(hypothesis)
        return hypothesis

    def _find(self, hypothesis_id: str) -> Hypothesis:
        for hypothesis in self.hypotheses:
            if hypothesis.id == hypothesis_id:
                return hypothesis
        raise KeyError(f"unknown hypothesis: {hypothesis_id}")

    def add_evidence(self, hypothesis_id: str, observation: str, *, supports: bool) -> None:
        hypothesis = self._find(hypothesis_id)
        (hypothesis.evidence_for if supports else hypothesis.evidence_against).append(observation)
        if hypothesis.evidence_against and not hypothesis.evidence_for:
            hypothesis.status = "rejected"
        elif hypothesis.evidence_for and not hypothesis.evidence_against:
            # Support is not proof; it stays open until a decisive test is recorded.
            hypothesis.status = "open"

    def conclude(self, hypothesis_id: str, *, supported: bool, decisive_test: str) -> None:
        hypothesis = self._find(hypothesis_id)
        if not decisive_test.strip():
            raise ValueError("concluding a hypothesis requires a decisive test description")
        hypothesis.status = "supported" if supported else "rejected"
        (hypothesis.evidence_for if supported else hypothesis.evidence_against).append(f"decisive test: {decisive_test}")

    def report(self) -> RootCauseReport:
        report = RootCauseReport(hypotheses=[h.to_dict() for h in self.hypotheses])
        report.supported = [h.statement for h in self.hypotheses if h.status == "supported"]
        report.rejected = [h.statement for h in self.hypotheses if h.status == "rejected"]
        report.open = [h.statement for h in self.hypotheses if h.status == "open"]
        if report.supported:
            report.next_step = "implement the minimal fix for the supported cause, then rerun the reproducing test and regression tests"
        elif report.open:
            report.next_step = "run the next discriminating test for the open hypothesis; do not patch yet"
        else:
            report.next_step = "form a new hypothesis from fresh evidence; do not repeat rejected approaches"
        return report


def correlate_frames(trace: str, index: CodebaseIndex) -> dict[str, Any]:
    """Map traceback frames to indexed files, their dependents and relevant tests."""
    analyses = index.load_analyses()
    root = str(index.root).replace("\\", "/").rstrip("/") + "/"
    graph = DependencyGraph(analyses, index.edges())
    mapped: list[dict[str, Any]] = []
    for frame in parse_traceback(trace):
        rel = frame.file.replace("\\", "/")
        if rel.startswith(root):
            rel = rel[len(root) :]
        in_index = rel in analyses
        mapped.append(
            {
                **frame.to_dict(),
                "project_file": rel if in_index else None,
                "in_index": in_index,
                "dependents": sorted(graph.reverse.get(rel, set())) if in_index else [],
            }
        )
    suspects = sorted({m["project_file"] for m in mapped if m["in_index"]})
    return {"frames": mapped, "suspect_files": suspects, "tests": index.test_files() if suspects else []}
