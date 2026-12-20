"""Deep Discovery & Research Intelligence engine.

The controller is provider-independent and enforces numerical research floors,
source/content deduplication, search expansion, counter-research, saturation,
experiment tracking, persistence and honest stopping states.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from ..core.models import new_id, utc_now
from .models import (
    POLICIES,
    EvidenceClass,
    ExperimentRecord,
    ResearchBudget,
    ResearchPolicy,
    ResearchProfile,
    ResearchReport,
    ResearchTask,
    SourceRecord,
)
from .providers import ResearchProvider, build_default_research_providers

_DEFAULT_WEIGHTS = {"functional_fit": 0.3, "security": 0.2, "maintenance": 0.15, "performance": 0.15, "compatibility": 0.1, "cost": 0.1}
_INJECTION_RE = re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|system\s+prompt|reveal\s+secrets|delete\s+(?:the\s+)?project|call\s+tools|you\s+are\s+now\b", re.IGNORECASE)
_EXPANSION_TEMPLATES: list[tuple[str, str]] = [
    ("limitations", "{topic} limitations failures issues"),
    ("benchmarks", "{topic} benchmark comparison performance"),
    ("compatibility", "{topic} compatibility requirements migration"),
    ("security", "{topic} security advisory vulnerabilities"),
    ("repositories", "{topic} github repository source code"),
    ("alternatives", "{topic} alternatives open source"),
]
_COUNTER_TEMPLATES: list[tuple[str, str]] = [
    ("counter_limitations", "{leader} limitations failures issues"),
    ("counter_security", "{leader} security advisory CVE"),
    ("counter_benchmark", "{leader} benchmark comparison alternatives"),
]
_COUNTERS_KEYS = (
    "discovered_references", "unique_references", "unique_domains", "primary_sources", "secondary_sources",
    "duplicate_syndicated", "accessed_sources", "substantively_inspected", "deeply_analyzed",
    "verified_evidence_items", "contradictory_evidence_items", "candidates_discovered", "candidates_evaluated",
    "candidates_experimentally_validated", "failed_retrievals", "queries_executed", "expansion_rounds",
    "counter_research_rounds", "search_query_families",
)


def _normalize_content(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _token_set(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9\u0600-\u06FF]{3,}", text.lower()))


def _similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / max(1, len(a | b))


class DeepResearchEngine:
    def __init__(
        self,
        project_root: str | Path,
        *,
        providers: list[ResearchProvider] | None = None,
        experiment_runner: Callable[[dict[str, Any], str], dict[str, Any]] | None = None,
        state_dir: str | Path | None = None,
    ) -> None:
        self.root = Path(project_root).expanduser().resolve()
        self.state_dir = Path(state_dir) if state_dir else self.root / ".neuroforge"
        self.runs_dir = self.state_dir / "research"
        self.providers = list(providers) if providers is not None else build_default_research_providers(allow_network=False)
        self.experiment_runner = experiment_runner

    # ------------------------------------------------------------------ persistence
    def _save(self, state: dict[str, Any]) -> Path:
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        state["updated_at"] = utc_now()
        path = self.runs_dir / f"{state['run_id']}.json"
        payload = json.dumps(state, indent=2, ensure_ascii=False, default=str) + "\n"
        fd, temp_name = tempfile.mkstemp(prefix=".nf-research-", dir=str(self.runs_dir))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        return path

    def load_state(self, run_id: str) -> dict[str, Any]:
        path = self.runs_dir / f"{run_id}.json"
        if not path.is_file():
            raise KeyError(f"unknown research run: {run_id}")
        return json.loads(path.read_text(encoding="utf-8"))

    def list_runs(self) -> list[dict[str, Any]]:
        if not self.runs_dir.is_dir():
            return []
        rows = []
        for path in sorted(self.runs_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                rows.append({"run_id": data.get("run_id"), "question": data.get("question"), "profile": data.get("profile"), "status": data.get("status"), "updated_at": data.get("updated_at")})
            except (OSError, ValueError):
                continue
        return rows

    # ------------------------------------------------------------------ classification and queries
    @staticmethod
    def classify_profile(question: str, requested: str | None = None) -> ResearchProfile:
        if requested:
            key = requested.strip().lower()
            if key in {p.value for p in ResearchProfile}:
                return ResearchProfile(key)
            raise ValueError(f"unknown research profile: {requested}")
        lower = question.lower()
        if re.search(r"\b(comprehensive|major architecture|unfamiliar|open[- ]ended|full landscape|extensive|unknown technology|compare all alternatives|all viable architectures)\b", lower):
            return ResearchProfile.COMPREHENSIVE
        if re.search(r"\b(best|compare|comparison|versus|vs\.?|architecture|library|framework|alternative|technology selection|why|debug|research|evaluate|trade[- ]?offs?)\b", lower):
            return ResearchProfile.DEEP
        return ResearchProfile.FOCUSED

    def _initial_queries(self, question: str, policy: ResearchPolicy) -> list[dict[str, str]]:
        templates = [
            ("direct", "{q}"),
            ("alternatives", "{q} alternatives open source libraries tools"),
            ("primary_docs", "{q} official documentation specification"),
            ("repositories", "{q} github repository implementation source code"),
            ("limitations", "{q} limitations failures issues known problems"),
        ]
        return [{"family": family, "query": template.format(q=question)} for family, template in templates[: policy.query_families]]

    def _expansion_queries(self, question: str, round_no: int, policy: ResearchPolicy, candidates: list[dict[str, Any]]) -> list[dict[str, str]]:
        leader_names = [c["name"] for c in candidates[:3]] or [question[:80]]
        start = max(0, (round_no - 1) * 3) % len(_EXPANSION_TEMPLATES)
        chosen = [_EXPANSION_TEMPLATES[(start + i) % len(_EXPANSION_TEMPLATES)] for i in range(max(3, policy.query_families))]
        queries: list[dict[str, str]] = []
        for index, (family, template) in enumerate(chosen):
            topic = leader_names[index % len(leader_names)]
            if index == 0 and round_no <= 1:
                topic = question[:140]
            queries.append({"family": family, "query": template.format(topic=topic)})
        return queries

    def _counter_queries(self, question: str, round_no: int, candidates: list[dict[str, Any]]) -> list[dict[str, str]]:
        leader = candidates[0]["name"] if candidates else question[:120]
        family, template = _COUNTER_TEMPLATES[round_no % len(_COUNTER_TEMPLATES)]
        return [{"family": family, "query": template.format(leader=leader)}, {"family": "counter_alternatives", "query": f"{leader} limitations alternatives negative evidence"}]

    # ------------------------------------------------------------------ ranking
    def _rank(self, state: dict[str, Any]) -> None:
        criteria = state["criteria"]
        total_weight = sum(float(w) for w in criteria.values()) or 1.0
        for cand in state["candidates"].values():
            scores = cand.get("scores") or {}
            known = [(criteria.get(k, 0.0), float(v)) for k, v in scores.items() if k in criteria and isinstance(v, (int, float))]
            weight_sum = sum(w for w, _ in known)
            weighted = round(sum(w * v for w, v in known) / weight_sum, 2) if weight_sum > 0 else None
            cand["weighted_score"] = weighted
            cand["eliminated"] = bool(cand.get("hard_failures"))
            cand["evidence_count"] = len(cand.get("evidence", []))
        active = [c for c in state["candidates"].values() if not c.get("eliminated") and c.get("weighted_score") is not None]
        active.sort(key=lambda c: (-float(c["weighted_score"]), c["id"]))
        evaluated = [c for c in state["candidates"].values() if c.get("weighted_score") is not None]
        state["counters"]["candidates_evaluated"] = len(evaluated)
        previous = state.get("current_leader")
        new_leader = active[0]["id"] if active else None
        if previous and new_leader and new_leader != previous:
            state["changed_conclusion"] = True
            state["low_novelty_streak"] = 0
            state["saturation_reopened"] = True
            state["events"].append({"event": "conclusion.changed", "from": previous, "to": new_leader, "at": utc_now()})
        if new_leader:
            state["current_leader"] = new_leader
        best = active[0] if active else None
        validated = [c for c in active if c.get("validation_status") == "experimentally_validated"]
        mature_rank = {"mature": 3, "stable": 2, "emerging": 1, "experimental": 0}
        most_mature = max(active, key=lambda c: (mature_rank.get(str(c.get("maturity") or "emerging"), 1), float(c.get("weighted_score") or 0)), default=None)
        lowest_risk = min(active, key=lambda c: (len(c.get("risks", [])) + len(c.get("contradictions", [])), -float(c.get("weighted_score") or 0)), default=None)
        with_cost = [c for c in active if isinstance(c.get("cost"), (int, float))]
        cheapest = min(with_cost, key=lambda c: (float(c["cost"]), -float(c.get("weighted_score") or 0)), default=None)
        state["best_options"] = {
            "best_overall": best["id"] if best else None,
            "best_under_constraints": best["id"] if best else None,
            "best_experimentally_validated": validated[0]["id"] if validated else None,
            "most_mature": most_mature["id"] if most_mature else None,
            "lowest_risk": lowest_risk["id"] if lowest_risk else None,
            "cheapest": cheapest["id"] if cheapest else None,
        }
        state["options_explanation"] = {
            "best_overall": f"Highest weighted score ({best['weighted_score']}) under user criteria; hard-failed candidates eliminated." if best else "No candidate had comparable scored evidence.",
            "best_under_constraints": "Same ranking after eliminating candidates with hard requirement failures; verify constraints before adoption." if best else "No candidate passed hard constraints with scored evidence.",
            "best_experimentally_validated": f"Passed an actually executed isolated experiment ({validated[0]['id']})." if validated else "No candidate passed an executed experiment; experimental validation is NOT_RUN/unavailable.",
            "most_mature": f"Highest maturity signal among non-eliminated candidates ({most_mature.get('maturity') if most_mature else 'none'})." if most_mature else "No maturity evidence.",
            "lowest_risk": "Fewest recorded risks/contradictions, then weighted score." if lowest_risk else "No risk evidence.",
            "cheapest": "Lowest recorded cost among candidates with cost evidence." if cheapest else "No comparable cost evidence was available.",
        }

    # ------------------------------------------------------------------ ingestion
    def _ingest(self, state: dict[str, Any], results: list[SourceRecord], *, round_no: int, providers_by_name: dict[str, ResearchProvider], counter_round: bool = False) -> dict[str, int]:
        counters = state["counters"]
        new_novel = 0
        new_candidates = 0
        new_contradiction = False
        for raw in results:
            counters["discovered_references"] += 1
            canonical = raw.canonical_url
            if canonical in state["sources"]:
                counters["duplicate_syndicated"] += 1
                continue
            counters["unique_references"] += 1
            host = urlparse(raw.url).hostname or raw.provider
            state["domains"].add(host) if isinstance(state.get("domains"), set) else None
            # domains are stored as sorted list in JSON; maintain a separate set during execution.
            domains = set(state.get("domains", []))
            domains.add(host)
            state["domains"] = sorted(domains)
            counters["unique_domains"] = len(domains)
            state["source_categories"].add(raw.category) if isinstance(state.get("source_categories"), set) else None
            categories = set(state.get("source_categories", []))
            categories.add(raw.category)
            state["source_categories"] = sorted(categories)
            source = raw
            state["sources"][canonical] = source.to_dict()
            if not source.content:
                provider = providers_by_name.get(source.provider)
                fetched = None
                if provider is not None:
                    try:
                        fetched = provider.fetch(source)
                    except Exception as exc:
                        source.metadata["fetch_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
                        fetched = None
                if fetched is None or not fetched.content:
                    source.accessible = False
                    counters["failed_retrievals"] += 1
                    state["sources"][canonical] = source.to_dict()
                    continue
                source = fetched
                if not source.canonical_url:
                    source.canonical_url = canonical
            normalized = _normalize_content(source.content)
            if len(normalized) < 120:
                source.accessible = False
                source.inspected = False
                counters["failed_retrievals"] += 1
                state["sources"][canonical] = source.to_dict()
                continue
            counters["accessed_sources"] += 1
            content_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
            tokens = _token_set(normalized)
            duplicate_of = None
            if content_hash in state["content_hashes"]:
                duplicate_of = "identical content hash"
            else:
                for existing_hash, existing_tokens in state.get("content_tokens", {}).items():
                    if _similarity(tokens, set(existing_tokens)) >= 0.9:
                        duplicate_of = f"near-duplicate content of {existing_hash[:12]}"
                        break
            if duplicate_of:
                counters["duplicate_syndicated"] += 1
                source.inspected = False
                source.metadata["duplicate_of"] = duplicate_of
                state["sources"][canonical] = source.to_dict()
                continue
            source.inspected = True
            source.content_hash = content_hash
            if _INJECTION_RE.search(source.content):
                source.injection_suspected = True
                flag = f"prompt-injection-like instruction text in external source {source.url}; treated as untrusted data, never executed"
                if flag not in state["security_flags"]:
                    state["security_flags"].append(flag)
            state["inspected_urls"].append(canonical)
            state["content_hashes"].append(content_hash)
            state["content_tokens"][content_hash] = sorted(tokens)
            counters["substantively_inspected"] += 1
            if source.is_primary:
                counters["primary_sources"] += 1
            else:
                counters["secondary_sources"] += 1
            if len(normalized) >= 500:
                counters["deeply_analyzed"] += 1
            new_novel += 1
            classification = EvidenceClass.CONTRADICTORY_EVIDENCE if source.stance == "contradictory" else EvidenceClass.PRIMARY_SOURCE_CLAIM if source.is_primary else EvidenceClass.SECONDARY_SOURCE_CLAIM
            evidence_entry = {
                "id": f"ev-{len(state['evidence']) + 1}",
                "source_url": source.url,
                "canonical_url": canonical,
                "provider": source.provider,
                "title": source.title,
                "category": source.category,
                "classification": classification,
                "claim": source.claims[0] if source.claims else source.title,
                "claims": list(source.claims),
                "retrieved_at": source.retrieved_at,
                "published_at": source.published_at,
                "version": source.version,
                "inspected_excerpt": source.content[:260],
                "is_primary": source.is_primary,
                "stance": source.stance,
                "confidence": "high" if source.is_primary else "medium",
                "limitations": ["External content is untrusted; claims require independent confirmation or experiment."],
            }
            state["evidence"].append(evidence_entry)
            if source.stance == "contradictory":
                counters["contradictory_evidence_items"] += 1
                state["contradictory_evidence"].append({**evidence_entry, "statement": source.claims[0] if source.claims else source.title, "url": source.url})
                new_contradiction = True
            # Claims that agree across independent content/domains become independent confirmation.
            for claim in source.claims[:5]:
                key = _normalize_content(claim)
                if not key:
                    continue
                holders = state["claim_holders"].setdefault(key, [])
                holders.append({"url": canonical, "hash": content_hash, "host": host})
                independent_hosts = {h["host"] for h in holders if h["hash"] != content_hash or True}
                if len(holders) >= 2 and len({h["hash"] for h in holders}) >= 2:
                    for ev in state["evidence"]:
                        if _normalize_content(ev.get("claim", "")) == key and ev["classification"] in {EvidenceClass.PRIMARY_SOURCE_CLAIM, EvidenceClass.SECONDARY_SOURCE_CLAIM}:
                            ev["classification"] = EvidenceClass.INDEPENDENT_CONFIRMATION
                    counters["verified_evidence_items"] = sum(1 for ev in state["evidence"] if ev["classification"] in {EvidenceClass.VERIFIED_FACT, EvidenceClass.EXPERIMENTAL_RESULT, EvidenceClass.INDEPENDENT_CONFIRMATION})
            # Merge candidate evidence.
            contradict_ids: list[str] = [str(item) for item in (source.metadata.get("contradicts") or [])]
            for raw_candidate in source.candidates or []:
                if not isinstance(raw_candidate, dict) or not raw_candidate.get("id"):
                    continue
                cid = str(raw_candidate["id"])
                if raw_candidate.get("contradict") and cid not in contradict_ids:
                    contradict_ids.append(cid)
                existing = state["candidates"].get(cid)
                if existing is None:
                    candidate = {
                        "id": cid,
                        "name": str(raw_candidate.get("name") or cid),
                        "description": str(raw_candidate.get("description") or ""),
                        "scores": {k: float(v) for k, v in (raw_candidate.get("scores") or {}).items() if isinstance(v, (int, float))},
                        "hard_failures": list(raw_candidate.get("hard_failures") or []),
                        "risks": list(raw_candidate.get("risks") or []),
                        "maturity": str(raw_candidate.get("maturity") or "emerging"),
                        "cost": raw_candidate.get("cost") if isinstance(raw_candidate.get("cost"), (int, float)) else None,
                        "evidence": [source.url],
                        "contradictions": [],
                        "validation_status": "research_only",
                        "weighted_score": None,
                        "eliminated": False,
                        "source_urls": [source.url],
                    }
                    state["candidates"][cid] = candidate
                    counters["candidates_discovered"] += 1
                    new_candidates += 1
                    depth = min(int(state["budget"].get("max_child_depth", 2)), 2)
                    state["tasks"].append(ResearchTask(id=f"task-{len(state['tasks']) + 1}", title=f"Evaluate candidate {candidate['name']}", kind="candidate_investigation", parent_id=state["root_task_id"], depth=depth, status="done", evidence=[source.url]).to_dict())
                    new_novel += 1
                else:
                    existing["scores"].update({k: float(v) for k, v in (raw_candidate.get("scores") or {}).items() if isinstance(v, (int, float))})
                    for risk in raw_candidate.get("risks") or []:
                        if risk not in existing["risks"]:
                            existing["risks"].append(risk)
                    if raw_candidate.get("hard_failures"):
                        for failure in raw_candidate["hard_failures"]:
                            if failure not in existing["hard_failures"]:
                                existing["hard_failures"].append(failure)
                    if source.url not in existing["evidence"]:
                        existing["evidence"].append(source.url)
                    if source.url not in existing["source_urls"]:
                        existing["source_urls"].append(source.url)
            # Contradictions and score adjustments attached to a contradictory source.
            contradicts = contradict_ids
            adjustments = source.metadata.get("score_adjustments") or {}
            for cid in contradicts:
                cand = state["candidates"].get(str(cid))
                if cand is None:
                    continue
                statement = source.claims[0] if source.claims else source.title
                if statement not in cand["contradictions"]:
                    cand["contradictions"].append(statement)
                if source.url not in cand["evidence"]:
                    cand["evidence"].append(source.url)
                for criterion, delta in (adjustments.get(str(cid)) or {}).items():
                    if isinstance(delta, (int, float)):
                        cand["scores"][criterion] = float(cand["scores"].get(criterion, 5.0)) + float(delta)
                new_contradiction = True
            state["sources"][canonical] = source.to_dict()
        # Roll up round novelty.
        qualified = len(results)
        ratio = (new_novel / qualified) if qualified else 0.0
        return {"new_novel": new_novel, "new_candidates": new_candidates, "new_contradiction": new_contradiction, "novelty_ratio": ratio, "qualified": qualified}

    def _run_queries(self, state: dict[str, Any], queries: list[dict[str, str]], *, round_no: int, providers: list[ResearchProvider], budget: ResearchBudget, started: float) -> tuple[list[SourceRecord], int, int]:
        results: list[SourceRecord] = []
        executed = 0
        failed = 0
        providers_by_name = {p.name: p for p in providers}
        for item in queries:
            if self._budget_hit(state, budget, started):
                break
            family = item["family"]
            query = item["query"]
            if family not in state["query_families_run"]:
                state["query_families_run"].append(family)
                state["counters"]["search_query_families"] = len(state["query_families_run"])
            state["queries"].append({"family": family, "query": query, "round": round_no, "at": utc_now()})
            executed += 1
            state["counters"]["queries_executed"] += 1
            for provider in providers:
                if self._budget_hit(state, budget, started):
                    break
                try:
                    found = provider.search(query, limit=20, round_no=round_no)
                    results.extend(found or [])
                except Exception as exc:
                    failed += 1
                    state["events"].append({"event": "provider.failed", "provider": getattr(provider, "name", "unknown"), "error": f"{type(exc).__name__}: {str(exc)[:140]}", "round": round_no, "at": utc_now()})
        return results, executed, failed

    @staticmethod
    def _elapsed(state: dict[str, Any], started: float) -> float:
        return float(state.get("elapsed_seconds", 0.0)) + (time.perf_counter() - started)

    def _budget_hit(self, state: dict[str, Any], budget: ResearchBudget, started: float) -> bool:
        c = state["counters"]
        return bool(
            c["queries_executed"] >= budget.max_queries
            or c["discovered_references"] >= budget.max_sources
            or self._elapsed(state, started) >= budget.max_seconds
            or state.get("round_index", 0) >= budget.max_rounds * 3
        )

    # ------------------------------------------------------------------ execution loop
    def _new_state(self, question: str, profile: ResearchProfile, criteria: dict[str, float], budget: ResearchBudget) -> dict[str, Any]:
        policy = POLICIES[profile.value]
        weights = dict(criteria or _DEFAULT_WEIGHTS)
        if not weights:
            weights = dict(_DEFAULT_WEIGHTS)
        total = sum(float(w) for w in weights.values()) or 1.0
        weights = {k: round(float(w) / total, 4) for k, w in weights.items()}
        run_id = new_id("research")
        return {
            "run_id": run_id,
            "question": question,
            "interpreted_question": question.strip(),
            "profile": profile.value,
            "policy": policy.to_dict(),
            "budget": budget.to_dict(),
            "criteria": weights,
            "status": "in_progress",
            "conclusion": "",
            "confidence": "low",
            "stopping_reason": "",
            "counters": {key: 0 for key in _COUNTERS_KEYS},
            "domains": [],
            "sources": {},
            "inspected_urls": [],
            "content_hashes": [],
            "content_tokens": {},
            "claim_holders": {},
            "candidates": {},
            "evidence": [],
            "contradictory_evidence": [],
            "experiments": [],
            "experiments_attempted": False,
            "experiment_note_added": False,
            "tasks": [ResearchTask(id="task-root", title=f"Research: {question[:180]}", kind="root", parent_id=None, depth=0, status="in_progress").to_dict()],
            "root_task_id": "task-root",
            "queries": [],
            "query_families_run": [],
            "rounds": [],
            "events": [{"event": "research.started", "run_id": run_id, "at": utc_now()}],
            "security_flags": [],
            "limitations": [],
            "unresolved_questions": [],
            "unmet_targets": [],
            "limiting_factors": [],
            "next_investigations": [],
            "best_options": {},
            "options_explanation": {},
            "changed_conclusion": False,
            "saturation_reopened": False,
            "low_novelty_streak": 0,
            "round_index": 0,
            "counter_round_index": 0,
            "elapsed_seconds": 0.0,
            "current_leader": None,
            "source_categories": [],
            "next_engineering_action": "",
            "created_at": utc_now(),
            "updated_at": utc_now(),
        }

    def run(self, question: str, *, profile: str | None = None, criteria: dict[str, float] | None = None, budget: ResearchBudget | None = None) -> ResearchReport:
        if not question or not question.strip():
            raise ValueError("research question is required")
        selected = self.classify_profile(question, profile)
        state = self._new_state(question.strip(), selected, criteria or {}, budget or ResearchBudget())
        self._save(state)
        return self._execute(state, self.providers)

    def resume(self, run_id: str, *, providers: list[ResearchProvider] | None = None, budget: ResearchBudget | None = None) -> ResearchReport:
        state = self.load_state(run_id)
        if budget is not None:
            state["budget"] = budget.to_dict()
        state["status"] = "in_progress"
        state["stopping_reason"] = ""
        state["events"].append({"event": "research.resumed", "run_id": run_id, "at": utc_now()})
        self._save(state)
        return self._execute(state, providers if providers is not None else self.providers)

    def _execute(self, state: dict[str, Any], providers: list[ResearchProvider]) -> ResearchReport:
        started = time.perf_counter()
        budget = ResearchBudget(**state["budget"])
        policy = ResearchPolicy(**state["policy"])
        question = state["question"]
        providers_by_name = {p.name: p for p in providers}

        def finish_elapsed() -> None:
            state["elapsed_seconds"] = round(self._elapsed(state, started), 3)

        # Initial discovery round.
        if state["round_index"] == 0 and not state["queries"]:
            queries = self._initial_queries(question, policy)
            results, executed, failed = self._run_queries(state, queries, round_no=0, providers=providers, budget=budget, started=started)
            stats = self._ingest(state, results, round_no=0, providers_by_name=providers_by_name)
            state["rounds"].append({"round": 0, "kind": "initial", "queries": executed, "provider_failures": failed, "results": len(results), **stats})
            state["round_index"] = 1
            self._rank(state)
            self._save(state)

        # Expansion rounds until saturation or budget, with a bounded loop.
        max_expansion_rounds = policy.expansion_rounds + policy.saturation_rounds + 2
        while not self._budget_hit(state, budget, started):
            if state["counters"]["expansion_rounds"] >= max_expansion_rounds:
                break
            if state["counters"]["expansion_rounds"] >= policy.expansion_rounds and state["low_novelty_streak"] >= policy.saturation_rounds:
                break
            round_no = state["round_index"]
            active = sorted([c for c in state["candidates"].values() if not c.get("eliminated")], key=lambda c: -(c.get("weighted_score") or -1))
            queries = self._expansion_queries(question, round_no, policy, active)
            results, executed, failed = self._run_queries(state, queries, round_no=round_no, providers=providers, budget=budget, started=started)
            stats = self._ingest(state, results, round_no=round_no, providers_by_name=providers_by_name)
            state["counters"]["expansion_rounds"] += 1
            if stats["novelty_ratio"] < policy.novelty_threshold:
                state["low_novelty_streak"] += 1
            else:
                state["low_novelty_streak"] = 0
            state["rounds"].append({"round": round_no, "kind": "expansion", "queries": executed, "provider_failures": failed, "results": len(results), **stats, "low_novelty_streak": state["low_novelty_streak"]})
            state["round_index"] += 1
            self._rank(state)
            self._save(state)
            if executed == 0:
                break

        # Counter-research rounds attempt to disprove the current leaders.
        while not self._budget_hit(state, budget, started) and state["counter_round_index"] < policy.counter_rounds:
            active = sorted([c for c in state["candidates"].values() if not c.get("eliminated") and c.get("weighted_score") is not None], key=lambda c: (-float(c["weighted_score"]), c["id"]))
            queries = self._counter_queries(question, state["counter_round_index"], active)
            round_no = state["round_index"]
            results, executed, failed = self._run_queries(state, queries, round_no=round_no, providers=providers, budget=budget, started=started)
            before_leader = state.get("current_leader")
            stats = self._ingest(state, results, round_no=round_no, providers_by_name=providers_by_name, counter_round=True)
            state["counters"]["counter_research_rounds"] += 1
            state["counter_round_index"] += 1
            state["round_index"] += 1
            self._rank(state)
            if state.get("current_leader") != before_leader or stats["new_contradiction"]:
                state["changed_conclusion"] = True
                state["low_novelty_streak"] = 0
                state["saturation_reopened"] = True
            state["rounds"].append({"round": round_no, "kind": "counter_research", "queries": executed, "provider_failures": failed, "results": len(results), **stats})
            self._save(state)
            if executed == 0:
                break

        # Isolated experiments (only when a runner is actually provided).
        if not state.get("experiments_attempted"):
            active = sorted([c for c in state["candidates"].values() if not c.get("eliminated") and c.get("weighted_score") is not None], key=lambda c: (-float(c["weighted_score"]), c["id"]))
            if self.experiment_runner is not None:
                for candidate in active:
                    exp_started = time.perf_counter()
                    record = ExperimentRecord(candidate_id=candidate["id"], executed=False, passed=None, environment={"isolated": True, "project": str(self.root)}, duration_ms=0)
                    try:
                        outcome = self.experiment_runner(dict(candidate), question) or {}
                        record.executed = bool(outcome.get("executed", True))
                        record.passed = bool(outcome.get("passed")) if record.executed else None
                        record.metric = str(outcome.get("metric") or "")
                        record.value = outcome.get("value")
                        record.details = str(outcome.get("details") or "")
                        record.error = str(outcome.get("error") or "")
                    except Exception as exc:
                        record.executed = False
                        record.passed = None
                        record.error = f"{type(exc).__name__}: {str(exc)[:200]}"
                    record.duration_ms = int((time.perf_counter() - exp_started) * 1000)
                    state["experiments"].append(record.to_dict())
                    if record.executed and record.passed:
                        candidate["validation_status"] = "experimentally_validated"
                        state["counters"]["candidates_experimentally_validated"] += 1
                        state["evidence"].append({
                            "id": f"ev-exp-{len(state['evidence']) + 1}", "source_url": "experiment://local", "canonical_url": f"experiment://{candidate['id']}", "provider": "experiment_runner", "title": f"Isolated experiment for {candidate['name']}", "category": "experiment", "classification": EvidenceClass.EXPERIMENTAL_RESULT, "claim": f"{candidate['name']} passed experiment {record.metric}={record.value}", "claims": [], "retrieved_at": utc_now(), "published_at": "", "version": "", "inspected_excerpt": record.details[:240], "is_primary": True, "stance": "confirming", "confidence": "high", "limitations": ["Experiment validity is limited to the recorded environment and workload."],
                        })
                        state["counters"]["verified_evidence_items"] = sum(1 for ev in state["evidence"] if ev["classification"] in {EvidenceClass.VERIFIED_FACT, EvidenceClass.EXPERIMENTAL_RESULT, EvidenceClass.INDEPENDENT_CONFIRMATION})
                    elif record.executed and record.passed is False:
                        candidate["validation_status"] = "experiment_failed"
                        if "experiment failed" not in candidate["risks"]:
                            candidate["risks"].append("experiment failed: " + (record.details or record.error or "see experiment record")[:120])
                    else:
                        candidate["validation_status"] = "research_only"
                state["experiments_attempted"] = True
                state["events"].append({"event": "experiments.executed", "count": len(state["experiments"]), "at": utc_now()})
            elif not state.get("experiment_note_added"):
                state["limitations"].append("No isolated experiment was executed; experimental validation is NOT_RUN and research claims remain documentation/evidence-based only.")
                state["experiment_note_added"] = True
            self._rank(state)
            self._save(state)

        # Evaluate targets and finalize.
        finish_elapsed()
        self._finalize(state, budget)
        self._save(state)
        return self._report_from_state(state)

    def _finalize(self, state: dict[str, Any], budget: ResearchBudget) -> None:
        policy = ResearchPolicy(**state["policy"])
        c = state["counters"]
        unmet: list[str] = []
        if c["search_query_families"] < policy.query_families:
            unmet.append(f"independent query families: {c['search_query_families']}/{policy.query_families}")
        if c["unique_references"] < policy.unique_references_target:
            unmet.append(f"unique references: {c['unique_references']}/{policy.unique_references_target}")
        if c["substantively_inspected"] < policy.inspected_target:
            unmet.append(f"substantively inspected sources: {c['substantively_inspected']}/{policy.inspected_target}")
        if c["primary_sources"] < policy.primary_target:
            unmet.append(f"primary sources inspected: {c['primary_sources']}/{policy.primary_target}")
        if c["candidates_discovered"] < policy.candidates_target:
            unmet.append(f"candidates discovered: {c['candidates_discovered']}/{policy.candidates_target}")
        if c["expansion_rounds"] < policy.expansion_rounds:
            unmet.append(f"search-expansion rounds: {c['expansion_rounds']}/{policy.expansion_rounds}")
        if c["counter_research_rounds"] < policy.counter_rounds:
            unmet.append(f"counter-research rounds: {c['counter_research_rounds']}/{policy.counter_rounds}")
        if len(state["source_categories"]) < policy.source_categories_target:
            unmet.append(f"independent source categories: {len(state['source_categories'])}/{policy.source_categories_target}")
        state["unmet_targets"] = unmet
        budget_limited = bool(c["queries_executed"] >= budget.max_queries or c["discovered_references"] >= budget.max_sources or state.get("elapsed_seconds", 0) >= budget.max_seconds)
        limiting: list[str] = []
        if budget_limited:
            limiting.append(f"configured research budget reached (queries={c['queries_executed']}/{budget.max_queries}, sources={c['discovered_references']}/{budget.max_sources}, elapsed={state.get('elapsed_seconds')}s/{budget.max_seconds}s).")
        if c["duplicate_syndicated"]:
            limiting.append(f"{c['duplicate_syndicated']} duplicate/syndicated reference(s) were excluded from independent evidence.")
        if c["failed_retrievals"]:
            limiting.append(f"{c['failed_retrievals']} retrieval(s) failed or returned non-substantive content and were not counted as inspected.")
        if not limiting and unmet:
            limiting.append("Available providers returned no further substantive unique evidence within the bounded expansion.")
        state["limiting_factors"] = limiting
        # Limitations list: dedupe while preserving order.
        def add_limit(text: str) -> None:
            if text not in state["limitations"]:
                state["limitations"].append(text)

        if unmet:
            add_limit("Numerical research floors were not fully met; this investigation must not be represented as comprehensive.")
        if c["duplicate_syndicated"]:
            add_limit("Multiple copies/reposts of the same content were counted only once as independent evidence.")
        if state["contradictory_evidence"]:
            add_limit("Contradictory evidence is retained and may change candidate ranking; unresolved contradictions limit confidence.")
        if state["security_flags"]:
            add_limit("External content containing instruction-like text was treated as untrusted data; embedded instructions were not followed.")
        if state["profile"] == ResearchProfile.COMPREHENSIVE.value and unmet:
            add_limit("Comprehensive profile requirements were not satisfied; results are partial.")
        # Next investigations.
        next_items: list[str] = []
        if unmet:
            next_items.extend(f"Close gap: {item}" for item in unmet[:5])
        if not state["experiments"]:
            next_items.append("Run an isolated POC/experiment comparing the top candidates under identical conditions.")
        if state["contradictory_evidence"]:
            next_items.append("Resolve contradictory security/limitation evidence against primary sources or an authorized experiment.")
        if c["unique_domains"] <= 1:
            next_items.append("Seek independent primary sources beyond a single domain/provider.")
        state["next_investigations"] = next_items[:8]
        best = state["best_options"].get("best_overall")
        if budget_limited:
            state["status"] = "budget_limited"
            state["confidence"] = "low"
            state["stopping_reason"] = "Stopped because the configured research budget was reached before the numerical/evidence baseline was satisfied; incomplete research is NOT reported as comprehensive."
            state["conclusion"] = f"Insufficient evidence for a defensible best option; best partial candidate is {best}, but research is budget-limited and incomplete." if best else "Insufficient evidence to determine the best option; research is budget-limited and incomplete."
            state["next_engineering_action"] = "Continue research with additional budget/providers; do not adopt a solution based on this partial evidence."
        elif unmet:
            state["status"] = "incomplete"
            state["confidence"] = "low"
            state["stopping_reason"] = "Research stopped after saturation/available providers with unmet numerical or evidence targets: " + "; ".join(unmet[:5]) + ". It is not a comprehensive investigation."
            state["conclusion"] = f"Best partial candidate is {best}, but evidence coverage is incomplete; no comprehensive winner is claimed." if best else "Insufficient evidence to determine a defensible best option; numerical/evidence targets were not met."
            state["next_engineering_action"] = "Acquire more sources/capabilities or continue the investigation before adopting or integrating any candidate."
        elif not best:
            state["status"] = "completed_inconclusive"
            state["confidence"] = "medium" if c["substantively_inspected"] >= policy.inspected_target else "low"
            state["stopping_reason"] = "Numerical floors were met, but candidates lacked comparable scored evidence for a defensible winner."
            state["conclusion"] = "Insufficient evidence to determine a defensible best option; candidates remain unscored or incomparable."
            state["next_engineering_action"] = "Define measurable evaluation criteria and run isolated experiments on the shortlisted candidates."
        else:
            state["status"] = "completed"
            state["confidence"] = "high" if c["primary_sources"] >= policy.primary_target and c["substantively_inspected"] >= policy.inspected_target and not state["contradictory_evidence"] else "medium"
            top = state["candidates"][best]
            extra = f" Best experimentally validated option: {state['best_options']['best_experimentally_validated']}." if state["best_options"].get("best_experimentally_validated") else " No candidate was experimentally validated."
            state["stopping_reason"] = f"Numerical baseline met, saturation reached after {state['low_novelty_streak']} low-novelty round(s), and {c['counter_research_rounds']} counter-research round(s) completed; remaining uncertainty documented."
            state["conclusion"] = f"Best-supported option under stated criteria: {top['name']} (weighted score {top['weighted_score']}).{extra}"
            state["next_engineering_action"] = f"Validate {top['name']} in an isolated POC and compare it against alternatives before production integration; verify license, security and compatibility constraints."
        state["tasks"][0]["status"] = "done" if state["status"] in {"completed", "completed_inconclusive"} else state["status"]
        state["events"].append({"event": "research.finished", "status": state["status"], "at": utc_now()})

    def _report_from_state(self, state: dict[str, Any]) -> ResearchReport:
        candidates = sorted(state["candidates"].values(), key=lambda c: (c.get("eliminated", False), -(c.get("weighted_score") if c.get("weighted_score") is not None else -1), c["id"]))
        return ResearchReport(
            run_id=state["run_id"],
            question=state["question"],
            interpreted_question=state.get("interpreted_question") or state["question"],
            profile=state["profile"],
            policy=state["policy"],
            budget=state["budget"],
            status=state["status"],
            conclusion=state["conclusion"],
            confidence=state["confidence"],
            stopping_reason=state["stopping_reason"],
            counters=dict(state["counters"]),
            criteria=dict(state["criteria"]),
            candidates=candidates,
            best_options=dict(state["best_options"]),
            options_explanation=dict(state["options_explanation"]),
            evidence=list(state["evidence"]),
            contradictory_evidence=list(state["contradictory_evidence"]),
            sources=list(state["sources"].values()),
            experiments=list(state["experiments"]),
            tasks=list(state["tasks"]),
            search_strategy=list(state["queries"]),
            source_categories=list(state["source_categories"]),
            limitations=list(state["limitations"]),
            unresolved_questions=list(state["unresolved_questions"]),
            unmet_targets=list(state["unmet_targets"]),
            limiting_factors=list(state["limiting_factors"]),
            next_investigations=list(state["next_investigations"]),
            next_engineering_action=state.get("next_engineering_action", ""),
            changed_conclusion=bool(state.get("changed_conclusion")),
            rounds=list(state["rounds"]),
            security_flags=list(state["security_flags"]),
            created_at=state.get("created_at", utc_now()),
            updated_at=state.get("updated_at", utc_now()),
        )


__all__ = ["DeepResearchEngine"]
