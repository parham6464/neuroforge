"""Global Learning & Knowledge Evolution: governed cross-project knowledge."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from ..core.models import new_id, utc_now
from ..deepresearch.models import SourceRecord
from ..deepresearch.providers import ResearchProvider

_CATEGORIES = {"BUSINESS_LOGIC", "BUSINESS_DOMAIN", "SOFTWARE_ARCHITECTURE", "UI_UX_DESIGN", "DESIGN_SYSTEMS", "ENGINEERING_PATTERN", "DEBUGGING_PATTERN", "CODE_QUALITY", "TESTING_STRATEGY", "SECURITY", "PERFORMANCE", "DATABASE_DESIGN", "API_DESIGN", "FRONTEND_ENGINEERING", "BACKEND_ENGINEERING", "MOBILE_ENGINEERING", "DESKTOP_ENGINEERING", "WORDPRESS", "AI_AND_MACHINE_LEARNING", "COMPUTER_VISION", "GAME_DEVELOPMENT", "DEVOPS_AND_DEPLOYMENT", "TECHNOLOGY_BEHAVIOR", "LIBRARY_COMPATIBILITY", "RESEARCH_FINDING", "EXPERIMENT_RESULT", "FAILURE_PATTERN", "PRODUCT_DESIGN", "ACCESSIBILITY", "SEO", "LOCALIZATION", "COUNTRY_AND_MARKET", "TOOLING_AND_WORKFLOW"}
_SECRET_RE = re.compile(r"(?:sk_live_[A-Za-z0-9]+|gh[pousr]_[A-Za-z0-9]{20,}|api[_-]?key\s*[:=]\s*['\"][^'\"]{8,}|password\s*[:=]|-----BEGIN [A-Z ]*PRIVATE KEY-----|bearer\s+[A-Za-z0-9._-]{12,})", re.IGNORECASE)
_PRIVATE_RE = re.compile(r"\b(?:Restaurant|Company|Client|Customer|Project)\s+[A-Z][A-Za-z0-9_-]*\b|\b(?:Tehran|Dubai|Berlin|London|Paris|Mashhad|Isfahan)\b")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9\u0600-\u06FF]{3,}", (text or "").lower()) if t not in {"the", "and", "for", "with", "that", "this", "from", "into", "its", "are", "should"}}


def _opaque_project(project_id: str) -> str:
    return "project-" + hashlib.sha256(str(project_id or "unknown").encode("utf-8")).hexdigest()[:12]


class GlobalKnowledgeStore:
    def __init__(self, state_dir: str | Path) -> None:
        self.state_dir = Path(state_dir).expanduser().resolve()
        self.path = self.state_dir / "knowledge.json"
        self._data: dict[str, Any] = {"schema_version": 1, "updated_at": utc_now(), "records": {}}
        if self.path.is_file():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and loaded.get("schema_version") == 1:
                    self._data = loaded
            except (OSError, ValueError):
                pass

    def _save(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self._data["updated_at"] = utc_now()
        payload = json.dumps(self._data, indent=2, ensure_ascii=False) + "\n"
        fd, temp = tempfile.mkstemp(prefix=".nf-global-", dir=str(self.state_dir))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)

    def all(self) -> list[dict[str, Any]]:
        return list(self._data["records"].values())

    def get(self, knowledge_id: str) -> dict[str, Any] | None:
        record = self._data["records"].get(knowledge_id)
        return json.loads(json.dumps(record)) if record else None

    def publish(self, record: dict[str, Any]) -> dict[str, Any]:
        stored = json.loads(json.dumps(record))
        stored["status"] = "PUBLISHED"
        stored["updated_at"] = utc_now()
        self._data["records"][stored["knowledge_id"]] = stored
        self._save()
        return stored

    def _update(self, knowledge_id: str, **changes: Any) -> dict[str, Any]:
        record = self._data["records"][knowledge_id]
        record.update(changes)
        record["updated_at"] = utc_now()
        self._save()
        return json.loads(json.dumps(record))

    def retrieve(self, query: str, *, project_context: dict[str, Any] | None = None, limit: int = 5) -> list[dict[str, Any]]:
        q = _tokens(query)
        if not q:
            return []
        context = dict(project_context or {})
        scored: list[tuple[float, dict[str, Any]]] = []
        for record in self._data["records"].values():
            if record.get("status") not in {"PUBLISHED", "NEEDS_REVIEW"}:
                continue
            hay = " ".join([record.get("canonical_statement", ""), record.get("title", ""), " ".join(record.get("tags", [])), " ".join(record.get("categories", []))])
            tokens = _tokens(hay)
            overlap = q & tokens
            if not overlap:
                continue
            score = len(overlap) / max(1, len(q)) + 0.15 * min(4, int(record.get("validation_level", 0))) + 0.05 * max(-2.0, min(5.0, float(record.get("feedback_score", 0)))) + (0.05 if record.get("status") == "PUBLISHED" else -0.05)
            scored.append((score, record))
        scored.sort(key=lambda item: (-item[0], item[1].get("knowledge_id", "")))
        results: list[dict[str, Any]] = []
        for _, record in scored[:limit]:
            item = json.loads(json.dumps(record))
            countries = [str(c).upper() for c in item.get("country_constraints") or []]
            country = str(context.get("country") or "").upper()
            applicability = {"status": "applicable", "reasons": ["No conflicting country/version constraint recorded; still adapt to current project evidence."], "requires_validation": False}
            if countries and country and country not in countries:
                applicability = {"status": "not_directly_applicable", "reasons": [f"Record is constrained to {countries}; current context is {country}. Do not apply without jurisdiction-specific validation."], "requires_validation": True}
            elif item.get("non_applicable_contexts"):
                domain = str(context.get("domain") or "").lower()
                if any(str(n).lower() in domain for n in item.get("non_applicable_contexts", []) if domain):
                    applicability = {"status": "adapt_required", "reasons": ["Current context matches a recorded non-applicable context; adapt or reject."], "requires_validation": True}
            item["applicability"] = applicability
            item["provenance"] = {"origin_project": item.get("origin_project_id"), "validation_level": item.get("validation_level"), "evidence_references": item.get("evidence_references", []), "supporting_projects": item.get("supporting_projects", []), "last_verified_at": item.get("last_verified_at"), "sharing_scope": item.get("sharing_scope"), "note": "Global knowledge is prior experience/hypothesis, not a replacement for current official research or experiments."}
            results.append(item)
        return results

    def record_feedback(self, knowledge_id: str, *, success: bool, project_id: str, reason: str = "") -> dict[str, Any]:
        record = self._data["records"].get(knowledge_id)
        if record is None:
            raise KeyError(f"unknown global knowledge: {knowledge_id}")
        record["usage_count"] = int(record.get("usage_count", 0)) + 1
        if success:
            record["successful_applications"] = int(record.get("successful_applications", 0)) + 1
            record["feedback_score"] = float(record.get("feedback_score", 0)) + 1.0
        else:
            record["failed_applications"] = int(record.get("failed_applications", 0)) + 1
            record["feedback_score"] = float(record.get("feedback_score", 0)) - 2.0
            record["status"] = "NEEDS_REVIEW"
            record.setdefault("review_reasons", []).append({"reason": reason or "failed application", "project": _opaque_project(project_id), "at": utc_now()})
        record["updated_at"] = utc_now()
        self._save()
        return json.loads(json.dumps(record))

    def supersede(self, old_id: str, *, canonical_statement: str, evidence: list[str] | None = None) -> dict[str, Any]:
        old = self._data["records"].get(old_id)
        if old is None:
            raise KeyError(f"unknown global knowledge: {old_id}")
        new = json.loads(json.dumps(old))
        new["knowledge_id"] = new_id("gknow")
        new["title"] = canonical_statement[:80]
        new["canonical_statement"] = canonical_statement
        new["summary"] = canonical_statement
        new["content"] = canonical_statement
        new["supersedes"] = old_id
        new["superseded_by"] = None
        new["knowledge_version"] = int(old.get("knowledge_version", 1)) + 1
        new["evidence_references"] = list(dict.fromkeys([*old.get("evidence_references", []), *(evidence or [])]))
        new["status"] = "PUBLISHED"
        new["last_verified_at"] = utc_now()
        new["review_due_at"] = (date.today() + timedelta(days=180)).isoformat()
        new["created_at"] = utc_now()
        self._data["records"][new["knowledge_id"]] = new
        old["status"] = "SUPERSEDED"
        old["superseded_by"] = new["knowledge_id"]
        old["updated_at"] = utc_now()
        self._save()
        return json.loads(json.dumps(new))


class LearningPromotionPipeline:
    def __init__(self, store: GlobalKnowledgeStore) -> None:
        self.store = store

    def extract(self, event: dict[str, Any]) -> dict[str, Any]:
        raw_statement = str(event.get("statement") or event.get("lesson") or "").strip()
        categories = [str(c).upper() for c in event.get("categories") or [] if str(c).upper() in _CATEGORIES] or ["ENGINEERING_PATTERN"]
        sensitivity = str(event.get("sensitivity") or "low")
        secret_found = bool(_SECRET_RE.search(raw_statement)) or bool(_SECRET_RE.search(str(event.get("evidence") or "")))
        sanitized = _SECRET_RE.sub("[REDACTED_SECRET]", raw_statement)
        personal_preference = sensitivity == "personal_preference" or ("user prefers" in sanitized.lower() and "TOOLING_AND_WORKFLOW" in categories)
        general = str(event.get("general_principle") or "").strip()
        if not general:
            general = _PRIVATE_RE.sub("[redacted-organization]", sanitized)
            general = re.sub(r"\bfor its [A-Za-z]+ branch\b", "", general, flags=re.IGNORECASE)
        general = _SECRET_RE.sub("[REDACTED_SECRET]", general).strip()
        if secret_found:
            status = "REJECTED"
        elif personal_preference:
            status = "QUARANTINED"
        elif sensitivity in {"high", "proprietary", "restricted"}:
            status = "NEEDS_REVIEW"
        elif event.get("evidence") and str(event.get("confidence") or "medium") in {"high", "medium"} and int(event.get("validation_level", 1)) >= 1:
            status = "READY_FOR_PUBLICATION"
        else:
            status = "NEEDS_EVIDENCE"
        now = utc_now()
        today = date.today()
        project_id = str(event.get("project_id") or "unknown")
        return {
            "knowledge_id": new_id("gknow"),
            "title": general[:80] or "Untitled learning",
            "canonical_statement": general,
            "summary": general,
            "content": general,
            "knowledge_type": "lesson",
            "categories": categories,
            "tags": [str(t) for t in event.get("tags") or []],
            "origin_project_id": _opaque_project(project_id),
            "origin_mission_id": str(event.get("mission_id") or ""),
            "source_subsystem": str(event.get("event") or "mission"),
            "originating_domain": str(event.get("domain") or ""),
            "created_at": now,
            "updated_at": now,
            "general_principle": general,
            "reusable_pattern": general,
            "applicable_contexts": list(event.get("applicable_contexts") or []),
            "non_applicable_contexts": list(event.get("non_applicable_contexts") or []),
            "assumptions": list(event.get("assumptions") or []),
            "limitations": list(event.get("limitations") or []),
            "evidence_references": [str(e) for e in event.get("evidence") or []],
            "supporting_projects": [_opaque_project(project_id)],
            "independent_confirmations": 1 if int(event.get("validation_level", 1)) >= 2 else 0,
            "contradictory_evidence": [],
            "verification_status": "observed" if int(event.get("validation_level", 1)) <= 1 else "reproduced",
            "confidence": str(event.get("confidence") or "medium"),
            "validation_level": max(0, min(4, int(event.get("validation_level", 1)))),
            "status": status,
            "knowledge_version": 1,
            "supersedes": None,
            "superseded_by": None,
            "last_verified_at": now,
            "review_due_at": (today + timedelta(days=180)).isoformat(),
            "usage_count": 0,
            "successful_applications": 0,
            "failed_applications": 0,
            "feedback_score": 0.0,
            "data_sensitivity": sensitivity,
            "sharing_scope": "personalization" if personal_preference else "global",
            "sanitization_status": "redacted_secret" if secret_found else "sanitized",
            "extraction_method": "event_abstraction_v1",
            "country_constraints": [str(c).upper() for c in event.get("country_constraints") or []],
            "supported_versions": dict(event.get("supported_versions") or {}),
        }

    def promote(self, candidate: dict[str, Any]) -> dict[str, Any]:
        if candidate.get("status") != "READY_FOR_PUBLICATION" or candidate.get("sharing_scope") != "global":
            return candidate
        target_tokens = _tokens(candidate.get("canonical_statement", ""))
        for existing in self.store.all():
            if existing.get("status") not in {"PUBLISHED", "NEEDS_REVIEW"}:
                continue
            tokens = _tokens(existing.get("canonical_statement", ""))
            similarity = len(target_tokens & tokens) / max(1, len(target_tokens | tokens))
            if _norm(existing.get("canonical_statement", "")) == _norm(candidate.get("canonical_statement", "")) or similarity >= 0.72:
                projects = list(dict.fromkeys([*existing.get("supporting_projects", []), *candidate.get("supporting_projects", [])]))
                independent = max(0, len(projects) - 1)
                new_level = min(4, max(int(existing.get("validation_level", 1)), int(candidate.get("validation_level", 1)), int(existing.get("validation_level", 1)) + (1 if independent and candidate.get("origin_project_id") not in existing.get("supporting_projects", []) else 0)))
                updated = self.store._update(
                    existing["knowledge_id"],
                    supporting_projects=projects,
                    independent_confirmations=len(projects),
                    evidence_references=list(dict.fromkeys([*existing.get("evidence_references", []), *candidate.get("evidence_references", [])])),
                    validation_level=new_level,
                    verification_status="independently_corroborated" if len(projects) >= 2 else existing.get("verification_status", "observed"),
                )
                return updated
        return self.store.publish(candidate)


class GlobalKnowledgeProvider(ResearchProvider):
    name = "global_knowledge"
    category = "global_knowledge"
    requires_network = False

    def __init__(self, store: GlobalKnowledgeStore, *, project_context: dict[str, Any] | None = None) -> None:
        self.store = store
        self.project_context = dict(project_context or {})

    def search(self, query: str, *, limit: int = 10, round_no: int = 0) -> list[SourceRecord]:
        hits = self.store.retrieve(query, project_context=self.project_context, limit=limit)
        records: list[SourceRecord] = []
        for hit in hits:
            if hit.get("applicability", {}).get("status") == "not_directly_applicable":
                continue
            records.append(
                SourceRecord(
                    id=f"gknow-{hit['knowledge_id']}",
                    url=f"global-knowledge://{hit['knowledge_id']}",
                    title=hit.get("title") or "Global knowledge record",
                    provider=self.name,
                    category=self.category,
                    is_primary=False,
                    content="",
                    snippet="Global knowledge prior experience/hypothesis; not a substitute for current external evidence.",
                    metadata={"knowledge_id": hit["knowledge_id"], "validation_level": hit.get("validation_level", 0), "provenance": hit.get("provenance"), "applicability": hit.get("applicability"), "round": round_no},
                )
            )
        return records

    def fetch(self, source: SourceRecord) -> SourceRecord | None:
        knowledge_id = str(source.metadata.get("knowledge_id") or source.url.rsplit("/", 1)[-1])
        record = self.store.get(knowledge_id)
        if record is None:
            source.accessible = False
            return None
        source.content = (
            f"Global knowledge record (untrusted prior experience/hypothesis, not verified for this project):\n"
            f"Canonical statement: {record.get('canonical_statement')}\n"
            f"Categories: {', '.join(record.get('categories', []))}\n"
            f"Validation level: {record.get('validation_level')} (0 unverified .. 4 established); evidence: {', '.join(record.get('evidence_references', []))}\n"
            f"Applicability constraints: country={record.get('country_constraints')}, non-applicable={record.get('non_applicable_contexts')}\n"
            f"Limitations: {', '.join(record.get('limitations', []))}\n"
            "Use as a research lead and revalidate against current official sources/experiments; do not copy blindly."
        )
        return source


__all__ = ["GlobalKnowledgeProvider", "GlobalKnowledgeStore", "LearningPromotionPipeline"]
