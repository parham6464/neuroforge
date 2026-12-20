"""Trend/frontier, game engineering and Human Perception & Experience Intelligence."""

from __future__ import annotations

from typing import Any

_TRENDS: dict[str, dict[str, Any]] = {
    "web": {"keywords": ["web", "website", "frontend", "seo", "react", "next", "astro", "blog", "forum", "parallax"], "items": ["Performance budgets/Core Web Vitals and privacy-aware analytics", "Server components/streaming and progressive enhancement where justified", "Accessible design systems and reduced-motion support", "Structured data and international SEO with verified hreflang"], "sources": ["https://web.dev/articles/vitals", "https://developers.google.com/search/docs"], "deprecated_risks": ["Heavy client bundles and scroll-jacking", "Cookie/tracking patterns without consent review"]},
    "ai": {"keywords": ["ai", "machine learning", "llm", "rag", "computer vision", "model", "هوش مصنوعی", "یادگیری ماشین", "پردازش تصویر"], "items": ["Evaluation-driven model choice and provider-neutral routing", "Small/local models and ONNX/edge inference where adequate", "RAG with provenance, retrieval evaluation and prompt-injection defenses", "Cost/latency/drift monitoring"], "sources": ["https://onnxruntime.ai/docs/", "https://docs.pytorch.org/"], "deprecated_risks": ["Fine-tuning before a baseline", "Unverified model outputs treated as facts"]},
    "games": {"keywords": ["game", "godot", "unity", "unreal", "gdscript", "game asset", "بازی", "بازی سازی", "گیم"], "items": ["Modular kits and asset-store reuse with license checks", "PBR/lighting/LOD/occlusion pipelines tuned to target hardware", "Data-driven gameplay and automated smoke tests", "Short-form/horror pacing, audio spatialization and playtesting"], "sources": ["https://docs.godotengine.org/", "https://dev.epicgames.com/documentation/", "https://docs.unity3d.com/"], "deprecated_risks": ["Unoptimized high-poly assets on low-end targets", "Asset licenses without commercial-use verification"]},
    "android": {"keywords": ["android", "geckoview", "kotlin", "apk", "اندروید"], "items": ["Baseline Profiles/startup and memory measurement", "Embedded engine selection validated by isolated device/emulator POC", "Least-privilege permissions and safe JS/native bridges"], "sources": ["https://developer.android.com/", "https://mozilla.github.io/geckoview/"], "deprecated_risks": ["Assuming WebView and GeckoView APIs are interchangeable", "Unvalidated NDK/native dependencies"]},
    "desktop": {"keywords": ["desktop", "windows", "pyside", "qt", "tauri", "electron", ".net", "دسکتاپ", "کامپیوتر"], "items": ["Signed updates and staged rollout/rollback", "OS-keychain secret storage", "Measured startup/memory and crash diagnostics"], "sources": ["https://doc.qt.io/qtforpython-6/", "https://v2.tauri.app/"], "deprecated_risks": ["Embedding signing secrets in clients", "Unsigned auto-updates"]},
    "ecommerce": {"keywords": ["store", "ecommerce", "checkout", "payment", "marketplace", "فروشگاه", "پرداخت", "درگاه"], "items": ["Market-specific payment eligibility and local methods", "Checkout UX, trust signals and accessibility", "Inventory/idempotency/reconciliation invariants", "Privacy-compliant analytics and local SEO"], "sources": ["https://stripe.com/docs", "https://web.dev/articles/vitals"], "deprecated_risks": ["Assuming one global gateway is available everywhere", "Trusting client-side totals"]},
    "security": {"keywords": ["security", "vulnerability", "auth", "xss", "csrf", "امنیت", "آسیب پذیری"], "items": ["Authorization/tenant-isolation negative tests", "Supply-chain provenance and SBOM/advisory monitoring", "Passkeys/MFA and least-privilege tokens where appropriate", "Safe secret management and rotation"], "sources": ["https://owasp.org/www-project-application-security-verification-standard/", "https://cheatsheetseries.owasp.org/"], "deprecated_risks": ["Static-only security claims without reachability review", "Secrets in client bundles or logs"]},
    "design": {"keywords": ["design", "ui", "ux", "brand", "طراحی", "رابط کاربری", "تجربه کاربری"], "items": ["Evidence-based hierarchy, spacing, typography and contrast", "Accessible design tokens and motion preferences", "Trust, loading/error/empty states and content clarity"], "sources": ["https://www.w3.org/WAI/WCAG22/quickref/", "https://www.nngroup.com/"], "deprecated_risks": ["Decorative redesign without usability evidence", "Low-contrast secondary text and unlabeled controls"]},
}


class FrontierIntelligence:
    def analyze(self, request: str, *, as_of: str | None = None) -> dict[str, Any]:
        lower = (request or "").lower()
        domains: list[str] = []
        trends: list[dict[str, Any]] = []
        for domain, profile in _TRENDS.items():
            if any(keyword.lower() in lower for keyword in profile["keywords"]):
                domains.append(domain)
                for item in profile["items"]:
                    trends.append({"domain": domain, "trend": item, "sources": profile["sources"], "freshness_note": "Trend catalog is a discovery lead; revalidate against current official sources and local market evidence before adoption.", "checked_as_of": as_of or "catalog_not_live_verified"})
        report: dict[str, Any] = {"domains": domains, "trends": trends, "notes": ["Trend intelligence never overrides current project requirements, licensing or evidence; verify freshness before adopting."], "live_research_executed": False}
        if "games" in domains or any(word in lower for word in ("game", "بازی")):
            report["game_plan"] = GameEngineeringIntelligence().plan(request)
        return report


class GameEngineeringIntelligence:
    ASSET_SOURCES = [
        {"name": "Poly Haven", "url": "https://polyhaven.com/", "typical_license": "CC0 (verify each asset)", "fit": "HDRIs, PBR textures, models"},
        {"name": "Kenney", "url": "https://kenney.nl/assets", "typical_license": "CC0 (verify pack)", "fit": "stylized/prototype assets, audio"},
        {"name": "Quaternius", "url": "https://quaternius.com/", "typical_license": "CC0 (verify pack)", "fit": "low-poly models/animations"},
        {"name": "Fab / Unreal Marketplace", "url": "https://www.fab.com/", "typical_license": "per-asset/commercial terms", "fit": "Unreal/Unity realistic kits"},
        {"name": "Freesound", "url": "https://freesound.org/", "typical_license": "CC0/CC-BY/per-asset", "fit": "SFX and ambience"},
    ]

    def plan(self, request: str) -> dict[str, Any]:
        lower = (request or "").lower()
        genre = "horror" if any(w in lower for w in ("horror", "ترسناک", "ترس")) else "action" if "action" in lower else "general"
        realistic = any(w in lower for w in ("realistic", "واقع گرایانه", "واقع‌گرایانه", "3d", "سه بعدی"))
        low_budget = any(w in lower for w in ("limited budget", "low budget", "بودجه محدود", "ارزان", "short", "کوتاه"))
        engines = [
            {"name": "Godot 4", "fit": "Open-source, lightweight, GDScript/C#; strong for short stylized/horror prototypes and low-budget teams", "trade_offs": "Smaller AAA asset/plugin ecosystem than Unreal; verify console/platform needs."},
            {"name": "Unreal Engine 5", "fit": "High-end realistic rendering (Lumen/Nanite) when hardware and team experience support it", "trade_offs": "Larger builds/hardware requirements; not automatically best for short/low-budget games."},
            {"name": "Unity 6", "fit": "Broad asset ecosystem and cross-platform tooling", "trade_offs": "License/terms and package choices must be verified for current use."},
        ]
        if low_budget and genre == "horror":
            engines[0]["recommended"] = True
        else:
            engines[0]["recommended"] = True
        return {
            "genre": genre,
            "realistic_target": realistic,
            "budget_constrained": low_budget,
            "engine_options": engines,
            "architecture": ["Data-driven gameplay loop", "Modular level/asset kits", "Event/audio manager", "Save/settings system", "Automated smoke test + performance budget"],
            "realism_techniques": ["Physically based materials (PBR) with calibrated roughness/metalness", "Baked/real-time GI and lighting balance for target GPU", "LODs, occlusion culling and texture streaming", "Post-processing restrained for readability", "Audio ambience/spatialization and lighting contrast for horror pacing"],
            "budget_tricks": ["Reuse modular kits and kitbash instead of modeling every prop", "Use CC0/permissive assets after license verification", "Bake lighting where dynamic GI is too expensive", "Procedural variation and sound-driven tension over expensive cinematics", "Scope to one tight vertical slice and playtest early"],
            "asset_sources": list(self.ASSET_SOURCES),
            "asset_strategy": [
                "Reuse verified CC0/permissive modular kits before commissioning custom models.",
                "Record source URL, license snapshot and engine compatibility per asset; prefer glTF/FBX interchange.",
                "Reserve custom work for hero assets that define the horror identity; validate total texture/triangle/audio budget on target hardware.",
            ],
            "asset_checks": ["Verify commercial-use license and attribution requirements per asset", "Check engine/version compatibility and import format (glTF/FBX/texture compression)", "Check triangle/texture/audio budgets against target hardware", "Record source URL, license snapshot and author; do not auto-download untrusted packs"],
            "notes": ["Do not build every model from scratch when suitable licensed assets fit.", "Do not download or integrate assets automatically; verify licenses and scan files first.", "Trend/game guidance is a starting point; validate engine/asset choices in a small POC and measure on target hardware."],
        }


class HPEIEngine:
    """Human Perception & Experience Intelligence: heuristic perception models, not claimed feelings."""

    _INTENT_DIMENSIONS = {
        "professional": ["visual_hierarchy", "consistency", "trust_credibility", "content_clarity", "accessibility_perception"],
        "حرفه": ["visual_hierarchy", "consistency", "trust_credibility", "content_clarity", "accessibility_perception"],
        "better": ["visual_hierarchy", "content_depth", "state_feedback", "delightful_details"],
        "بهتر": ["visual_hierarchy", "content_depth", "state_feedback", "delightful_details"],
        "simple": ["clarity_of_action", "cognitive_load", "consistency"],
        "fast": ["perceived_speed", "state_feedback"],
        "delight": ["delightful_details", "emotional_resonance", "authenticity"],
    }

    def evaluate(self, *, intent: str, evidence: dict[str, Any], domain: str = "web") -> dict[str, Any]:
        lower = (intent or "").lower()
        dimensions: list[str] = []
        for key, values in self._INTENT_DIMENSIONS.items():
            if key in lower:
                for value in values:
                    if value not in dimensions:
                        dimensions.append(value)
        if not dimensions:
            dimensions = ["visual_hierarchy", "content_clarity", "usability"]
        boundaries = ["HPEI uses explicit perception heuristics and observable evidence; it does not claim human feelings or replace user testing.", "Perceptual judgments are hypotheses requiring user/browser evidence and should not be used to stereotype audiences."]
        if not evidence:
            return {"status": "insufficient_evidence", "intent": {"raw": intent, "dimensions": dimensions}, "gaps": [], "recommended_actions": [], "beyond_sufficiency": {"technically_sufficient": None, "verdict": "not_evaluated", "level": "unknown", "reason": "No rendered or behavioral evidence was supplied."}, "boundaries": boundaries, "confidence": "low"}
        audit = evidence.get("ui_audit") or {}
        metrics = evidence.get("page_metrics") or {}
        gaps: list[dict[str, Any]] = []

        def add(dimension: str, issue: str, evidence_text: str, action: str, severity: str = "medium") -> None:
            gaps.append({"dimension": dimension, "issue": issue, "evidence": evidence_text, "severity": severity, "recommended_action": action})

        issues = audit.get("issues") or []
        if audit.get("status") == "failed":
            for issue in issues[:6]:
                rule = str(issue.get("rule") or "ui_issue")
                add("accessibility_perception" if rule in {"low-contrast", "form-label", "accessible-name"} else "usability", f"Rendered UI issue: {rule}", str(issue.get("detail") or rule), f"Fix {rule} and re-run the exact browser viewport scenario.")
        if metrics.get("headings", 1) == 0:
            add("visual_hierarchy", "No heading hierarchy was detected to guide scanning.", "page_metrics.headings=0", "Establish one clear H1 and a scannable H2/H3 hierarchy; verify in mobile/desktop screenshots.")
        if metrics.get("primary_ctas", 1) == 0:
            add("clarity_of_action", "No primary call-to-action was identified.", "page_metrics.primary_ctas=0", "Make the primary next action visually and semantically unmistakable.")
        if metrics.get("trust_signals", 1) == 0:
            add("trust_credibility", "No trust/credibility signals (contact, policy, proof, security cues) were observed.", "page_metrics.trust_signals=0", "Add truthful trust signals appropriate to the business; avoid fake badges/testimonials.")
        if int(metrics.get("body_words", 100)) < 50:
            add("content_depth", "Content is too thin to establish value or answer visitor questions.", f"page_metrics.body_words={metrics.get('body_words')}", "Clarify value proposition, proof and next step in plain user language.")
        if metrics.get("empty_states_defined") is False:
            add("state_feedback", "Empty/loading/error states were not evidenced.", "page_metrics.empty_states_defined=false", "Design and verify empty, loading, validation-error and success states.")
        if metrics.get("brand_consistency", 1.0) < 0.7:
            add("consistency", "Visual/brand consistency signals are weak.", "page_metrics.brand_consistency<0.7", "Align spacing, type scale and component states to existing design language.")
        if not gaps and audit.get("status") == "passed":
            add("delightful_details", "Technically passing, but no evidence of distinctive polish or human-centered refinement was supplied.", "no perceptual refinement evidence in audit/page_metrics", "Run a focused human review of hierarchy, microcopy, motion and trust; compare against a reference, not stereotypes.", "low")
        technically_sufficient = audit.get("status") == "passed" and not any(str(i.get("severity")) in {"high", "critical"} for i in issues)
        high_or_medium = [g for g in gaps if g["severity"] in {"high", "medium"}]
        if not technically_sufficient:
            verdict, level = "below_experience_bar", "needs_work"
        elif high_or_medium:
            verdict, level = "needs_refinement", "technically_sufficient_but_not_yet_polished"
        else:
            verdict, level = "acceptable_with_limited_evidence", "good_candidate_pending_human_review"
        return {
            "status": "evaluated",
            "domain": domain,
            "intent": {"raw": intent, "dimensions": dimensions},
            "gaps": gaps,
            "recommended_actions": list(dict.fromkeys(g["recommended_action"] for g in gaps))[:8],
            "beyond_sufficiency": {"technically_sufficient": technically_sufficient, "verdict": verdict, "level": level, "reason": "Correctness and passing checks are separated from perceptual quality; gaps are evidence-based heuristics."},
            "boundaries": boundaries,
            "confidence": "medium" if evidence else "low",
        }


__all__ = ["FrontierIntelligence", "GameEngineeringIntelligence", "HPEIEngine"]
