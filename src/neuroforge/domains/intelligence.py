"""Universal business domain, architecture and specialized technology discovery."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.modes import normalize_text
from ..workspace import IGNORED_DIRS, read_text_safe
from .blueprints import BLUEPRINTS

_DOMAIN_SPECS: dict[str, dict[str, Any]] = {
    "wordpress_cms": {
        "title": "WordPress & CMS Engineering",
        "keywords": ["wordpress", "wp-content", "woocommerce", "gutenberg", "cms", "theme", "plugin", "shortcode", "قالب وردپرس", "افزونه وردپرس", "ووکامرس", "سایت وردپرسی"],
        "purpose": "Create, extend or safely debug WordPress themes, plugins, WooCommerce and CMS workflows.",
        "users": ["visitor", "editor", "administrator", "shop manager"],
        "roles": ["subscriber", "editor", "shop_manager", "administrator"],
        "revenue_models": ["product sales (WooCommerce)", "membership", "services"],
        "workflows": ["content publishing", "theme rendering", "plugin lifecycle", "store checkout/refund when WooCommerce"],
        "entities": ["Post", "Page", "Template", "Block", "Plugin", "Option", "Menu", "Product (WooCommerce)"],
        "integrations": ["WordPress REST API", "WooCommerce", "payment gateways", "SEO plugins"],
        "operational": ["caching", "media optimization", "backup/restore", "WordPress/PHP version compatibility"],
        "security": ["nonces and capability checks", "sanitize input and escape output", "no direct core edits", "file upload and REST permission review"],
        "scalability": ["page/object cache", "CDN for static media", "database index review for custom queries"],
        "failure_recovery": ["backup theme/plugin and database before changes", "rollback package on failure", "staging validation"],
    },
    "desktop_software": {
        "title": "Desktop Software Engineering",
        "keywords": ["desktop", "windows app", "linux app", "macos app", "pyside", "pyqt", "qt", "tkinter", "flet", "electron", "tauri", "نرم افزار کامپیوتر", "نرم‌افزار دسکتاپ", "دسکتاپ"],
        "purpose": "Build maintainable desktop applications with packaging, updates and diagnostics.",
        "users": ["end user", "administrator", "support engineer"],
        "roles": ["user", "admin", "support"],
        "revenue_models": ["perpetual license", "subscription", "internal tool"],
        "workflows": ["install/launch", "core task", "update", "diagnostics/export logs", "uninstall"],
        "entities": ["Application", "Settings", "Document/Project", "Update", "CrashReport"],
        "integrations": ["OS keychain", "filesystem", "auto-updater", "crash reporting"],
        "operational": ["installer/portable builds", "code signing", "staged updates", "offline behavior"],
        "security": ["no embedded signing secrets", "signed updates", "least-privilege filesystem access"],
        "scalability": ["startup time and memory measured", "background work off UI thread"],
        "failure_recovery": ["rollback installer/update", "crash log without secrets", "offline recovery"],
    },
    "software_licensing": {
        "title": "Licensing & Software Protection",
        "keywords": ["license", "licensing", "activation", "offline license", "offline licensing", "subscription license", "device binding", "seat", "entitlement", "لایسنس", "لایسنس دهی", "فعال سازی آفلاین", "فعال‌سازی آفلاین"],
        "purpose": "Design secure online/offline licensing, subscriptions, device binding and revocation.",
        "users": ["licensed customer", "organization admin", "license administrator"],
        "roles": ["customer", "org_admin", "support", "license_admin"],
        "revenue_models": ["perpetual license", "subscription", "seat-based organization license"],
        "workflows": ["purchase/provision", "online activation", "offline signed license import", "renewal", "grace period", "revocation/transfer"],
        "entities": ["License", "Product", "Plan", "Entitlement", "Device", "Activation", "Revocation", "AuditEvent"],
        "integrations": ["payment/billing provider", "customer portal", "license server API", "updater"],
        "operational": ["key rotation", "license server backup", "revocation distribution", "clock-skew handling"],
        "security": ["private signing key stays on License Server/HSM and is never embedded in clients", "clients verify signed licenses with a public key", "device binding and replay protection", "client-side checks are tamper resistance, not unbreakable protection"],
        "scalability": ["activation endpoint caching/rate limits", "seat/device queries indexed"],
        "failure_recovery": ["offline grace period", "license server outage behavior", "revocation and transfer audit trail"],
    },
    "support_systems": {
        "title": "Customer Support & Service Management",
        "keywords": ["ticketing", "ticket system", "help desk", "helpdesk", "support portal", "customer support", "sla", "remote diagnostics", "سیستم پشتیبانی", "تیکت", "میز پشتیبانی"],
        "purpose": "Build ticket, support portal, SLA, escalation and customer-history systems.",
        "users": ["customer", "support agent", "supervisor", "administrator"],
        "roles": ["customer", "agent", "supervisor", "admin"],
        "revenue_models": ["subscription", "per-seat support", "internal cost center"],
        "workflows": ["ticket creation", "assignment", "agent reply/internal note", "escalation/SLA", "resolution", "reopen/close"],
        "entities": ["Ticket", "Message", "Attachment", "Customer", "Agent", "Team", "SLAPolicy", "Escalation", "AuditEvent"],
        "integrations": ["email", "live chat", "notification provider", "remote diagnostics"],
        "operational": ["queue/worker for SLA timers", "searchable knowledge base", "attachment storage"],
        "security": ["role and tenant isolation", "customer-visible vs internal notes separation", "safe attachment upload", "rate limiting"],
        "scalability": ["indexed ticket/tenant queries", "async notifications"],
        "failure_recovery": ["idempotent email/webhook processing", "ticket history audit trail", "backup/restore"],
    },
    "trading_automation": {
        "title": "Trading & Financial Automation",
        "keywords": ["trading bot", "algorithmic trading", "trade bot", "exchange api", "backtesting", "backtest", "paper trading", "live trading", "بات ترید", "ربات ترید", "معاملات الگوریتمی", "بک تست", "معاملات واقعی"],
        "purpose": "Engineer trading automation with backtesting, paper trading, risk controls and explicit live-trading approval.",
        "users": ["trader", "quant researcher", "risk operator"],
        "roles": ["researcher", "trader", "risk_operator", "admin"],
        "revenue_models": ["proprietary trading", "subscription signals", "internal automation"],
        "workflows": ["data ingestion", "backtest", "walk-forward evaluation", "paper trading", "risk-checked order execution", "reconciliation", "kill switch"],
        "entities": ["Instrument", "Candle", "Strategy", "Signal", "Order", "Fill", "Position", "Portfolio", "RiskRule", "AuditEvent"],
        "integrations": ["exchange/broker REST/WebSocket API", "market data feed", "secrets manager", "monitoring/alerting"],
        "operational": ["rate limits", "reconnects", "idempotent order IDs", "time synchronization", "audit logs"],
        "security": ["live trading, financial transactions and account changes require explicit authorization", "least-privilege API keys; paper/live credential separation", "never log API secrets"],
        "scalability": ["async market data ingestion", "bounded queues", "order rate-limit budget"],
        "failure_recovery": ["reconnect/backoff", "duplicate callback protection", "kill switch", "position/order reconciliation after restart"],
    },
    "ai_ml": {
        "title": "AI & Machine Learning Engineering",
        "keywords": ["ai", "artificial intelligence", "machine learning", "ml", "rag", "llm", "embedding", "model", "هوش مصنوعی", "یادگیری ماشین", "مدل زبانی"],
        "purpose": "Build AI features with justified model choice, evaluation, monitoring and cost awareness.",
        "users": ["end user", "data scientist", "ml engineer", "operator"],
        "roles": ["user", "ml_engineer", "reviewer", "admin"],
        "revenue_models": ["subscription", "usage-based", "internal automation"],
        "workflows": ["data ingestion/validation", "model selection", "evaluation", "inference", "monitoring", "feedback"],
        "entities": ["Dataset", "ModelVersion", "Prompt/Feature", "Inference", "Evaluation", "Feedback", "UsageRecord"],
        "integrations": ["local inference runtime or model API", "vector store if RAG", "observability"],
        "operational": ["model versioning", "reproducibility", "drift monitoring", "cost/token tracking"],
        "security": ["validate model input/output as untrusted", "no private data to external providers without permission", "prompt injection/tool misuse controls"],
        "scalability": ["batch vs online inference", "CPU fallback", "model latency/cost budgets"],
        "failure_recovery": ["fallback model/provider", "timeouts/retries", "degraded mode without fabricated answers"],
    },
    "computer_vision": {
        "title": "Computer Vision & Image Processing",
        "keywords": ["computer vision", "image processing", "video processing", "ocr", "object detection", "segmentation", "opencv", "camera", "پردازش تصویر", "پردازش ویدیو", "تشخیص اشیا", "بینایی ماشین"],
        "purpose": "Engineer image/video pipelines with measured accuracy, latency, memory and CPU fallback.",
        "users": ["operator", "analyst", "end user"],
        "roles": ["user", "operator", "ml_engineer"],
        "revenue_models": ["license", "subscription", "internal automation"],
        "workflows": ["capture/import", "preprocess", "inference", "postprocess", "review/export"],
        "entities": ["Image/Frame", "Pipeline", "Model", "Detection", "OCRResult", "Review"],
        "integrations": ["camera", "filesystem", "GPU/CPU inference runtime", "object storage"],
        "operational": ["batch vs real-time", "GPU acceleration with CPU fallback", "model artifact versioning"],
        "security": ["validate file type/size/path", "privacy for face/document data", "no unsafe pickle/model deserialization"],
        "scalability": ["frame dropping/backpressure", "bounded memory buffers", "batch workers"],
        "failure_recovery": ["corrupt input handling", "fallback model/CPU", "confidence/review workflow"],
    },
    "advanced_web": {
        "title": "Advanced Web Engineering",
        "keywords": ["blog", "forum", "community", "parallax", "webgl", "pwa", "landing page", "interactive website", "وبلاگ", "انجمن", "سایت parallax", "وبسایت تعاملی", "سایت انجمنی"],
        "purpose": "Build blogs, forums, interactive/parallax and advanced web experiences proportional to product needs.",
        "users": ["visitor", "member", "author", "moderator", "admin"],
        "roles": ["visitor", "member", "author", "moderator", "admin"],
        "revenue_models": ["advertising", "subscriptions", "community memberships", "services"],
        "workflows": ["publishing or discussion", "moderation", "notifications/search", "SEO/sitemap"],
        "entities": ["Post/Thread", "Reply", "User", "Category", "ModerationAction", "Notification"],
        "integrations": ["search", "email notifications", "CDN", "analytics"],
        "operational": ["caching/CDN", "image optimization", "Core Web Vitals"],
        "security": ["sanitize rich text against stored XSS", "role/moderation checks", "rate limiting/abuse prevention"],
        "scalability": ["indexed listing/search", "async notifications", "asset budgets"],
        "failure_recovery": ["backup content/db", "rollback theme/schema changes"],
    },
    "android_mobile": {
        "title": "Android & Specialized Mobile Engineering",
        "keywords": ["android", "geckoview", "kotlin android", "jetpack compose", "ndk", "jni", "apk", "اندروید", "گکیو ویو", "gecko"],
        "purpose": "Engineer Android apps including native/NDK integration and embedded browser engines when justified.",
        "users": ["Android user", "admin", "support"],
        "roles": ["user", "admin"],
        "revenue_models": ["app purchase", "subscription", "advertising", "internal"],
        "workflows": ["install/update", "launch", "core task", "background/session restore"],
        "entities": ["App", "Session", "WebContent", "Preference", "CrashReport"],
        "integrations": ["Android SDK/Gradle", "embedded browser engine", "REST backend"],
        "operational": ["signing/update", "memory/rendering", "device compatibility"],
        "security": ["least-privilege permissions", "validate JS/native bridge", "safe WebView/GeckoView settings"],
        "scalability": ["startup/memory/rendering budgets", "background limits"],
        "failure_recovery": ["crash reporting", "rollback/feature flag", "offline/error pages"],
    },
    "specialized_technology": {
        "title": "Specialized Technology Discovery",
        "keywords": ["geckoview", "custom rendering engine", "unfamiliar library", "less popular library", "embedded browser engine", "embedded browser", "browser engine", "browser library", "فناوری خاص", "کتابخانه کمتر شناخته شده"],
        "purpose": "Discover, evaluate and validate specialized or unfamiliar technologies in isolation before integration.",
        "users": ["developer", "architect"],
        "roles": ["developer", "architect"],
        "revenue_models": ["depends on product"],
        "workflows": ["gap identification", "official docs/repository review", "license/security/compatibility check", "isolated POC", "conformance", "integration decision"],
        "entities": ["Technology", "CapabilityGap", "POC", "ConformanceResult", "LicenseAssessment"],
        "integrations": ["official repositories/package registries", "capability acquisition registry"],
        "operational": ["pin versions", "reproducible POC", "upgrade/rollback plan"],
        "security": ["review maintenance/security history", "no random package installs or untrusted scripts", "least privilege"],
        "scalability": ["measure resource/performance impact before adoption"],
        "failure_recovery": ["reject/discard failed POC", "fallback to established technology"],
    },
    "saas_subscription": {
        "title": "SaaS & Subscription",
        "keywords": ["saas", "subscription", "subscription billing", "billing", "trial", "renewal", "multi-tenant", "سامانه اشتراکی", "اشتراک", "صورتحساب"],
        "purpose": "Build SaaS products with tenancy, subscriptions, trials, billing and lifecycle controls.",
        "users": ["tenant admin", "member", "billing admin", "support"],
        "roles": ["owner", "admin", "member", "billing", "support"],
        "revenue_models": ["monthly/annual subscription", "usage-based billing", "trial conversion"],
        "workflows": ["registration", "trial", "subscription", "renewal", "grace period", "cancellation", "data export/deletion"],
        "entities": ["Account/Tenant", "User", "Plan", "Subscription", "Trial", "Invoice", "Usage", "Entitlement"],
        "integrations": ["payment provider sandbox/live", "email notifications", "analytics"],
        "operational": ["billing webhooks", "dunning/grace", "usage metering"],
        "security": ["tenant isolation", "signed/idempotent webhooks", "server-side entitlement checks"],
        "scalability": ["tenant-aware indexing", "async jobs", "usage aggregation"],
        "failure_recovery": ["idempotent billing retries", "backup/restore", "cancellation/export audit"],
    },
    "ecommerce": {
        "title": "E-commerce & Marketplace",
        "keywords": ["ecommerce", "e-commerce", "marketplace", "online store", "checkout", "فروشگاه آنلاین", "مارکت پلیس"],
        "purpose": "Build or improve stores/marketplaces with correct inventory, checkout, payment and refund flows.",
        "users": ["buyer", "seller", "support", "admin"],
        "roles": ["buyer", "seller", "support", "admin"],
        "revenue_models": ["product sales", "commission", "subscription"],
        "workflows": ["catalog", "inventory", "cart", "checkout", "payment", "fulfillment", "refund/return", "payout"],
        "entities": ["Product", "Variant", "Inventory", "Cart", "Order", "Payment", "Refund", "Payout", "LedgerEntry"],
        "integrations": ["payment gateway sandbox", "shipping", "tax", "email"],
        "operational": ["order reconciliation", "inventory consistency", "audit trail"],
        "security": ["server-side price/total validation", "object ownership checks", "webhook signature and idempotency"],
        "scalability": ["indexed catalog/order queries", "inventory concurrency control"],
        "failure_recovery": ["payment retry/reconciliation", "refund audit", "backup/restore"],
    },
}

_TECH_CATALOG: list[dict[str, Any]] = [
    {"name": "GeckoView", "aliases": ["geckoview", "gecko"], "documentation_url": "https://mozilla.github.io/geckoview/", "license": "MPL-2.0", "maintenance": "Mozilla", "compatibility": "Android; embeddable Gecko-based browser engine, not a thin WebView wrapper", "requires_poc": True},
    {"name": "WordPress", "aliases": ["wordpress", "woocommerce"], "documentation_url": "https://developer.wordpress.org/", "license": "GPL-2.0-or-later", "maintenance": "WordPress Foundation/community", "compatibility": "PHP/MySQL; classic and block themes", "requires_poc": False},
    {"name": "PySide6 / Qt", "aliases": ["pyside", "pyside6", "pyqt", "qt"], "documentation_url": "https://doc.qt.io/qtforpython-6/", "license": "LGPL-3.0/GPL-3.0/commercial (Qt terms apply)", "maintenance": "Qt Group", "compatibility": "Windows/Linux/macOS; Python bindings", "requires_poc": False},
    {"name": "Tauri", "aliases": ["tauri"], "documentation_url": "https://v2.tauri.app/", "license": "Apache-2.0/MIT", "maintenance": "Tauri community", "compatibility": "Rust + system webview; desktop/mobile", "requires_poc": True},
    {"name": "Electron", "aliases": ["electron"], "documentation_url": "https://www.electronjs.org/docs/latest/", "license": "MIT", "maintenance": "OpenJS Foundation", "compatibility": "Chromium + Node.js desktop shell", "requires_poc": False},
    {"name": ".NET desktop", "aliases": [".net desktop", "wpf", "winforms", "maui", "avalonia"], "documentation_url": "https://learn.microsoft.com/dotnet/desktop/", "license": "MIT (.NET runtime/tooling; third-party terms may differ)", "maintenance": "Microsoft/.NET Foundation", "compatibility": "Windows/Linux/macOS depending on UI framework", "requires_poc": False},
    {"name": "Flutter desktop", "aliases": ["flutter desktop"], "documentation_url": "https://docs.flutter.dev/platform-integration/desktop", "license": "BSD-3-Clause", "maintenance": "Google/Flutter community", "compatibility": "Windows/macOS/Linux desktop targets", "requires_poc": False},
    {"name": "OpenCV", "aliases": ["opencv", "cv2", "image processing", "computer vision"], "documentation_url": "https://docs.opencv.org/", "license": "Apache-2.0", "maintenance": "OpenCV Foundation/community", "compatibility": "C++/Python and other bindings; CPU/GPU backends", "requires_poc": False},
    {"name": "Pillow", "aliases": ["pillow", "pil"], "documentation_url": "https://pillow.readthedocs.io/", "license": "HPND", "maintenance": "Python Pillow community", "compatibility": "Python imaging; not a video pipeline runtime", "requires_poc": False},
    {"name": "ONNX Runtime", "aliases": ["onnx", "onnx runtime"], "documentation_url": "https://onnxruntime.ai/docs/", "license": "MIT", "maintenance": "Microsoft/community", "compatibility": "CPU/GPU inference across platforms", "requires_poc": False},
    {"name": "PyTorch", "aliases": ["pytorch", "torch"], "documentation_url": "https://pytorch.org/docs/stable/index.html", "license": "BSD-3-Clause", "maintenance": "Linux Foundation/PyTorch community", "compatibility": "Training and inference; CPU/GPU", "requires_poc": False},
    {"name": "MediaPipe", "aliases": ["mediapipe"], "documentation_url": "https://ai.google.dev/edge/mediapipe/solutions/guide", "license": "Apache-2.0", "maintenance": "Google", "compatibility": "On-device vision/audio/LLM tasks", "requires_poc": True},
    {"name": "ccxt", "aliases": ["ccxt", "exchange api"], "documentation_url": "https://docs.ccxt.com/", "license": "MIT", "maintenance": "ccxt community", "compatibility": "Many crypto exchanges; paper/sandbox support varies by venue", "requires_poc": True},
]


@dataclass
class DomainIntelligenceReport:
    request: str
    root: str | None = None
    domains: list[dict[str, Any]] = field(default_factory=list)
    blueprints: list[dict[str, Any]] = field(default_factory=list)
    architecture: dict[str, Any] = field(default_factory=dict)
    technology_assessments: list[dict[str, Any]] = field(default_factory=list)
    required_capabilities: list[str] = field(default_factory=list)
    security_requirements: list[str] = field(default_factory=list)
    testing_strategy: list[str] = field(default_factory=list)
    quality_criteria: list[str] = field(default_factory=list)
    requirements: list[dict[str, Any]] = field(default_factory=list)
    questions: list[dict[str, Any]] = field(default_factory=list)
    safety_boundaries: list[str] = field(default_factory=list)
    acceptance_criteria: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    unsupported_claims: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "request": self.request,
            "root": self.root,
            "domains": self.domains,
            "blueprints": self.blueprints,
            "architecture": self.architecture,
            "technology_assessments": self.technology_assessments,
            "required_capabilities": self.required_capabilities,
            "security_requirements": self.security_requirements,
            "testing_strategy": self.testing_strategy,
            "quality_criteria": self.quality_criteria,
            "requirements": self.requirements,
            "questions": self.questions,
            "safety_boundaries": self.safety_boundaries,
            "acceptance_criteria": self.acceptance_criteria,
            "evidence": self.evidence,
            "limitations": self.limitations,
            "unsupported_claims": self.unsupported_claims,
        }

    def to_markdown(self) -> str:
        lines = [
            "# Domain & Specialized Engineering Intelligence",
            "",
            f"**Request:** {self.request}",
            "",
            "## Detected domains",
        ]
        for domain in self.domains:
            lines.append(f"- **{domain.get('title')}** (`{domain.get('id')}`, confidence {domain.get('confidence')}) — evidence: {', '.join(domain.get('evidence', [])[:4])}")
        if not self.domains:
            lines.append("- No specialized domain was confidently detected; use generic engineering discovery and ask only if business intent is ambiguous.")
        lines += ["", "## Composed blueprints", *[f"- **{bp['name']}:** {bp['purpose']}" for bp in self.blueprints]]
        arch = self.architecture or {}
        lines += ["", "## Architecture decision", f"- **Decision:** {arch.get('decision', 'not selected')}", f"- **Components:** {', '.join(arch.get('components', []))}", f"- **Risks:** {'; '.join(arch.get('risks', []))}"]
        if arch.get("adr"):
            adr = arch["adr"]
            lines += ["", f"### {adr.get('id')} — {adr.get('title')}", adr.get("decision", ""), "", f"**Consequences:** {adr.get('consequences', '')}"]
        lines += ["", "## Technology assessments", "| Technology | Maturity | Prototype validated | Execution validated | Docs |", "|---|---|---|---|---|"]
        for item in self.technology_assessments:
            lines.append(f"| {item['name']} | `{item['maturity']}` | {'yes' if item['prototype_validated'] else 'no'} | {'yes' if item['execution_validated'] else 'no'} | {item['documentation_url']} |")
        if self.required_capabilities:
            lines += ["", "## Required capabilities", *[f"- {cap}" for cap in self.required_capabilities]]
        if self.security_requirements:
            lines += ["", "## Security requirements", *[f"- {item}" for item in self.security_requirements]]
        if self.questions:
            lines += ["", "## Decisions for the developer"]
            for q in self.questions:
                lines.append(f"- **{q['question']}** Why: {q['why_it_matters']} Recommended: {q.get('recommended_option') or '—'}. Options: {', '.join(o.get('label', '') for o in q.get('options', []))}")
        if self.limitations:
            lines += ["", "## Limitations", *[f"- {item}" for item in self.limitations]]
        return "\n".join(lines) + "\n"


class DomainTechnologyIntelligence:
    def _normalize(self, text: str) -> str:
        return normalize_text(text)

    def _keyword_hit(self, text: str, keyword: str) -> bool:
        kw = self._normalize(keyword)
        if not kw:
            return False
        if any("\u0600" <= ch <= "\u06FF" for ch in kw):
            return kw in text
        import re

        return re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", text) is not None

    def _repo_evidence(self, root: Path | None, text: str) -> tuple[dict[str, list[str]], list[str]]:
        evidence: dict[str, list[str]] = {}
        files: list[str] = []
        if root is None or not root.is_dir():
            return evidence, files
        scanned = 0
        for current, dirs, names in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and d not in {".git", ".neuroforge", "node_modules", ".venv", "venv", "dist", "build", "target", "vendor"})
            for name in sorted(names):
                scanned += 1
                if scanned > 3000:
                    break
                path = Path(current) / name
                rel = path.relative_to(root).as_posix()
                low = rel.lower()
                files.append(low)
                if name == "style.css" and "themes" in low:
                    content = read_text_safe(path, max_bytes=4000) or ""
                    if "Theme Name:" in content:
                        evidence.setdefault("wordpress_cms", []).append(f"{rel} declares Theme Name")
                elif name == "theme.json":
                    evidence.setdefault("wordpress_cms", []).append(f"{rel} theme.json present")
                elif name == "functions.php":
                    content = read_text_safe(path, max_bytes=12000) or ""
                    if "add_action" in content or "add_filter" in content or "wp_enqueue" in content:
                        evidence.setdefault("wordpress_cms", []).append(f"{rel} uses WordPress hooks/enqueue")
                elif name == "AndroidManifest.xml":
                    evidence.setdefault("android_mobile", []).append(f"{rel} Android manifest present")
                elif name in {"build.gradle", "build.gradle.kts"}:
                    content = read_text_safe(path, max_bytes=12000) or ""
                    if "geckoview" in content.lower() or "org.mozilla.geckoview" in content.lower():
                        evidence.setdefault("specialized_technology", []).append(f"{rel} references GeckoView")
                        evidence.setdefault("android_mobile", []).append(f"{rel} Android Gradle build")
                    elif "com.android" in content.lower() or "android" in content.lower():
                        evidence.setdefault("android_mobile", []).append(f"{rel} Android Gradle configuration")
                elif name in {"package.json", "pyproject.toml", "requirements.txt", "Cargo.toml"}:
                    content = (read_text_safe(path, max_bytes=20000) or "").lower()
                    if any(token in content for token in ("pyside", "pyqt", "electron", "tauri")):
                        evidence.setdefault("desktop_software", []).append(f"{rel} declares desktop framework dependency")
                    if any(token in content for token in ("opencv", "pillow", "onnx", "torch", "mediapipe")):
                        evidence.setdefault("computer_vision", []).append(f"{rel} declares vision/ML dependency")
                        evidence.setdefault("ai_ml", []).append(f"{rel} declares AI dependency")
                    if any(token in content for token in ("ccxt", "backtrader", "binance", "backtesting")):
                        evidence.setdefault("trading_automation", []).append(f"{rel} declares trading/data dependency")
            if scanned > 3000:
                break
        if any("wp-content/themes" in item for item in files):
            evidence.setdefault("wordpress_cms", []).append("wp-content/themes directory layout observed")
        if any("wp-content/plugins" in item for item in files):
            evidence.setdefault("wordpress_cms", []).append("wp-content/plugins directory layout observed")
        return evidence, files

    def _select_blueprints(self, domain_ids: list[str], text: str) -> list[dict[str, Any]]:
        names: list[str] = []

        def add(name: str) -> None:
            if name in BLUEPRINTS and name not in names:
                names.append(name)

        if "wordpress_cms" in domain_ids:
            if "woocommerce" in text or "ووکامرس" in text:
                add("woocommerce")
            elif "plugin" in text or "افزونه" in text:
                add("wordpress_plugin")
            else:
                add("wordpress_theme")
        if "desktop_software" in domain_ids:
            add("desktop_application")
        if "software_licensing" in domain_ids:
            add("desktop_licensing")
        if "support_systems" in domain_ids:
            add("customer_support")
        if "trading_automation" in domain_ids:
            add("trading_bot")
        if "ai_ml" in domain_ids:
            add("ai_application")
        if "computer_vision" in domain_ids:
            add("computer_vision")
        if "advanced_web" in domain_ids:
            if any(token in text for token in ("forum", "community", "انجمن")):
                add("forum_platform")
            elif "parallax" in text or "webgl" in text:
                add("parallax_website")
            else:
                add("blog_platform")
        if "android_mobile" in domain_ids or "specialized_technology" in domain_ids:
            if "geckoview" in text or "specialized_technology" in domain_ids:
                add("geckoview_android")
        if "saas_subscription" in domain_ids:
            add("saas")
        if "ecommerce" in domain_ids and "marketplace" in text:
            add("marketplace")
        return [BLUEPRINTS[name] for name in names]

    def _architecture(self, domain_ids: list[str], text: str, blueprints: list[dict[str, Any]]) -> dict[str, Any]:
        components: list[str] = []
        risks: list[str] = []
        options: list[dict[str, Any]] = []

        def extend(items: list[str]) -> None:
            for item in items:
                if item not in components:
                    components.append(item)

        if "software_licensing" in domain_ids:
            extend(["License Server", "Client SDK", "Activation Service", "Device Fingerprinting", "Signed License", "Offline Validation", "Subscription Management", "Revocation", "Grace Period", "Update Mechanism", "Tamper Resistance"])
            decision = "Desktop/client application with License Server, Client SDK and signed offline license cache with grace period; private signing keys remain server-side."
            options = [
                {"name": "Hybrid online activation + signed offline license", "trade_offs": "More server components, but supports revocation and offline use; recommended for online+offline licensing.", "fit": "online and offline activation requested or implied"},
                {"name": "Offline-only signed license", "trade_offs": "Simplest distribution, no live revocation or seat enforcement.", "fit": "strictly offline products"},
                {"name": "Online-only check each launch", "trade_offs": "Strong central control, fails without connectivity.", "fit": "always-connected internal tools"},
            ]
            risks += ["Embedding a private signing key in the client would compromise all licenses.", "Client-side checks are tamper resistance, not unbreakable protection.", "Clock skew and grace-period edge cases must be tested."]
        elif "trading_automation" in domain_ids:
            extend(["Market Data Ingestion", "Strategy Engine", "Backtesting Engine", "Paper Trading Simulator", "Risk Manager", "Portfolio Manager", "Order Manager", "Exchange Adapter Interface", "Audit Log", "Kill Switch"])
            decision = "Simulation-first modular trading bot: data -> strategy -> risk -> paper broker; live broker adapter stays disabled until explicit authorization and separate risk review."
            options = [
                {"name": "Backtest + paper trading first", "trade_offs": "No real financial risk and reproducible evaluation; live execution added only behind an approval gate.", "fit": "recommended default for all trading bots"},
                {"name": "Backtest only", "trade_offs": "Simplest research tool, no paper execution feedback.", "fit": "strategy research prototypes"},
                {"name": "Live trading adapter", "trade_offs": "Real financial risk, exchange keys, latency and regulatory obligations; requires explicit approval and kill switch.", "fit": "only after paper validation and authorization"},
            ]
            risks += ["A profitable historical simulation does not imply future profitability.", "Fees, slippage, spread, liquidity, partial fills and latency must be modeled.", "Live trading/financial operations require explicit approval."]
        elif "android_mobile" in domain_ids or "specialized_technology" in domain_ids:
            extend(["Android App Shell", "Embedded Browser Engine (GeckoView if POC passes)", "Navigation/Session Layer", "JavaScript-Native Bridge", "Permission/Storage Policy", "Build/Signing Pipeline"])
            decision = "Choose standard Android WebView/Chrome Custom Tabs unless GeckoView-specific engine control is required; if required, validate GeckoView in an isolated Android POC before integration."
            options = [
                {"name": "GeckoView after isolated POC", "trade_offs": "Engine control independent of system WebView, but larger dependency, Gradle/NDK complexity and device lifecycle risks.", "fit": "Gecko-specific rendering/extension/control requirements"},
                {"name": "Standard WebView/Custom Tabs", "trade_offs": "Simplest and broadly compatible; less engine control.", "fit": "ordinary embedded web content"},
            ]
            risks += ["GeckoView is not a drop-in WebView wrapper; JS/native bridge and lifecycle must be validated on Android.", "No runtime claim is valid without an Android build/device/emulator POC."]
        elif "wordpress_cms" in domain_ids:
            extend(["Child/custom theme or plugin boundary", "Template hierarchy / hooks", "Asset enqueue layer", "WordPress REST/admin integration", "Caching/security/SEO configuration"])
            decision = "Work inside a custom/child theme or plugin boundary; preserve existing design system and customizations; validate in real browser and isolated WordPress runtime when available."
            options = [
                {"name": "Native WordPress theme/plugin boundary", "trade_offs": "Fits WordPress conventions and update lifecycle; depends on PHP/WordPress runtime for full validation.", "fit": "recommended for existing WordPress sites"},
                {"name": "Headless WordPress + separate frontend", "trade_offs": "Flexible frontend, adds API/auth/caching complexity and editing integration work.", "fit": "only when product requires decoupled frontend"},
            ]
            risks += ["Editing parent theme or core can overwrite user customizations.", "Missing nonce/capability/escaping checks can create security defects."]
        elif "ai_ml" in domain_ids or "computer_vision" in domain_ids:
            extend(["Application/UI", "Input & Preprocessing Pipeline", "Model/Inference Runtime", "Evaluation Harness", "Monitoring & Usage/Cost Logs", "CPU/Provider Fallback"])
            decision = "Start with a pretrained/local or existing model behind a provider-neutral inference boundary; train/fine-tune only when held-out evaluation proves the need."
            options = [
                {"name": "Pretrained/local model first", "trade_offs": "Fastest evidence path, lower cost, may need domain adaptation.", "fit": "recommended default"},
                {"name": "Hosted model API", "trade_offs": "Less infrastructure, but latency, cost, privacy and provider lock-in trade-offs.", "fit": "when quality/latency and data policy permit"},
                {"name": "Custom training", "trade_offs": "Highest data/MLOps effort; justified only by measured baseline gap.", "fit": "after evaluation proves need"},
            ]
            risks += ["Do not assume every AI task needs a new model.", "No accuracy claim without a labeled evaluation set.", "Model input/output is untrusted data."]
        elif "advanced_web" in domain_ids:
            extend(["Semantic templates/pages", "Content or community model", "Moderation/auth boundaries", "SEO metadata", "Performance budgets and reduced-motion support"])
            decision = "Use a static-first or proven CMS/backend architecture sized to the content/community workflow; avoid heavy animation or WebGL unless justified."
            options = [
                {"name": "Progressive static/CMS-first", "trade_offs": "Fast, accessible, simple; custom real-time/community features may need a backend.", "fit": "blogs, forums and parallax sites"},
                {"name": "Custom interactive app", "trade_offs": "Flexibility for real-time/community workflows, more operational complexity.", "fit": "when proven product requirements demand it"},
            ]
            risks += ["Scroll-driven animation must respect reduced-motion and avoid scroll hijacking.", "Stored XSS and missing moderation checks are common community defects."]
        else:
            extend(["Modular monolith boundaries", "Relational data store when persistence is justified", "Authentication/authorization only if required", "Observability and backup/restore"])
            decision = "Choose the simplest modular architecture that satisfies verified requirements; do not default to microservices, event-driven or Kubernetes."
            options = [
                {"name": "Modular monolith", "trade_offs": "Simplest deployment and transactions; split only when scaling/team boundaries justify it.", "fit": "default for most products"},
                {"name": "Service-oriented/distributed", "trade_offs": "Independent scaling but much higher operational and consistency complexity.", "fit": "only with measured/team constraints"},
            ]
            risks += ["Do not invent authentication, payments, subscriptions or analytics requirements without product evidence."]
        if not options:
            options = [{"name": "Modular monolith", "trade_offs": "Simplest justified default.", "fit": "general software"}]
        for blueprint in blueprints:
            for risk in blueprint.get("common_failure_patterns", [])[:2]:
                if risk not in risks:
                    risks.append(risk)
        adr = {
            "id": "ADR-DOMAIN-001",
            "title": f"Architecture selection for {', '.join(domain_ids) or 'general software'}",
            "context": f"Request: {text[:300]}",
            "decision": decision,
            "alternatives": [f"{opt['name']}: {opt['trade_offs']}" for opt in options],
            "consequences": "; ".join(risks[:5]),
            "status": "proposed",
        }
        return {"decision": decision, "components": components, "options": options, "risks": risks, "adr": adr}

    def _technology_assessments(self, text: str, domain_ids: list[str], root: Path | None) -> list[dict[str, Any]]:
        domain_aliases = {
            "wordpress_cms": {"wordpress"}, "desktop_software": {"pyside6 / qt", "tauri", "electron", ".net desktop"}, "ai_ml": {"onnx runtime", "pytorch"},
            "computer_vision": {"opencv", "pillow", "onnx runtime", "mediapipe"}, "trading_automation": {"ccxt"}, "android_mobile": {"geckoview"}, "specialized_technology": {"geckoview"},
        }
        wanted: set[str] = set()
        for domain in domain_ids:
            wanted |= domain_aliases.get(domain, set())
        assessments: list[dict[str, Any]] = []
        for item in _TECH_CATALOG:
            mentioned = any(self._keyword_hit(text, alias) for alias in item["aliases"])
            selected_by_domain = item["name"].lower() in wanted
            if not (mentioned or selected_by_domain):
                continue
            docs = item["documentation_url"]
            maturity = "documentation_available" if mentioned else "recognized"
            assessments.append(
                {
                    "name": item["name"],
                    "documentation_url": docs,
                    "license": item["license"],
                    "maintenance": item["maintenance"],
                    "compatibility": item["compatibility"],
                    "maturity": maturity,
                    "recognized": True,
                    "documentation_available": True,
                    "prototype_validated": False,
                    "execution_validated": False,
                    "integration_validated": False,
                    "production_readiness": "unverified",
                    "requires_poc": bool(item["requires_poc"]),
                    "evidence": [f"request mentions {item['name']}" if mentioned else f"domain {', '.join(domain_ids)} implies candidate {item['name']}", f"official docs: {docs}"],
                    "notes": "Recognition and documentation links do not imply runtime support; execute a POC and conformance tests before integration.",
                }
            )
        return assessments

    def _questions(self, domain_ids: list[str], text: str) -> list[dict[str, Any]]:
        questions: list[dict[str, Any]] = []

        def add(qid: str, qtype: str, question: str, why: str, options: list[dict[str, str]], recommended: str, reason: str, required: bool = True, safe_default: str = "") -> None:
            if qid not in {q["id"] for q in questions}:
                questions.append({"id": qid, "type": qtype, "question": question, "why_it_matters": why, "options": options, "recommended_option": recommended, "reason": reason, "required": required, "safe_default": safe_default})

        if "trading_automation" in domain_ids:
            add(
                "trading.execution_mode",
                "business_decision",
                "Should this trading bot support paper/simulation only, or eventually place real live orders?",
                "Live trading moves real money and requires explicit authorization, risk controls and venue credentials; historical/paper results must not be confused with live performance.",
                [
                    {"label": "Backtest + paper trading only", "consequences": "No real financial risk; live adapter remains disabled."},
                    {"label": "Backtest + paper + live adapter behind explicit approval", "consequences": "Adds live risk controls, credential isolation, kill switch and regulatory responsibility."},
                    {"label": "Backtest research only", "consequences": "No order simulation; fastest research scope."},
                ],
                "Backtest + paper trading only",
                "Safest default that still validates strategy behavior; live trading can be added later only with explicit approval.",
                required=True,
                safe_default="Backtest + paper trading only",
            )
        if "software_licensing" in domain_ids:
            add(
                "licensing.model",
                "business_decision",
                "Should licenses be perpetual, subscription-based, or both, and must activation work offline?",
                "Perpetual vs subscription changes the entitlement model, renewal/grace/revocation logic and server requirements.",
                [
                    {"label": "Subscription + signed offline grace period", "consequences": "Supports renewals/revocation and short offline periods; needs License Server."},
                    {"label": "Perpetual signed offline license", "consequences": "Simple distribution; revocation/transfers require separate policy."},
                    {"label": "Both perpetual and subscription plans", "consequences": "Most flexible but requires explicit entitlement/plan modeling."},
                ],
                "Subscription + signed offline grace period",
                "Matches the requested online+offline activation while keeping server-side entitlement and revocation possible.",
                required=True,
                safe_default="Perpetual signed offline license if no server is allowed",
            )
        if "android_mobile" in domain_ids and any(token in text for token in ("geckoview", "gecko", "browser", "embedded", "مرورگر")):
            add(
                "geckoview.scope",
                "architecture_decision",
                "Does the Android app require GeckoView-specific engine control and JavaScript/native bridging, or only standard embedded web rendering?",
                "GeckoView is a full embeddable Gecko engine, not a thin WebView wrapper; choosing it adds dependency, build and lifecycle complexity.",
                [
                    {"label": "Standard WebView/Custom Tabs", "consequences": "Simpler build and smaller footprint; less engine control."},
                    {"label": "GeckoView after isolated Android POC", "consequences": "Engine control and Gecko features, but requires Gradle setup, device/emulator validation and lifecycle testing."},
                ],
                "GeckoView only if engine-specific control is required; otherwise standard WebView",
                "Avoids adopting a heavier embedded engine without a product need; requires POC before any integration claim.",
                required=True,
                safe_default="Standard WebView/Custom Tabs",
            )
        if "wordpress_cms" in domain_ids:
            add(
                "wordpress.redesign_scope",
                "ui_ux_decision",
                "Should the existing WordPress theme's visual identity and customizations be preserved, or is a redesign allowed?",
                "Editing templates without knowing this can overwrite user customizations or change the brand unexpectedly.",
                [
                    {"label": "Preserve visual identity and customizations", "consequences": "Targeted fixes inside child/custom theme; smallest risk."},
                    {"label": "Redesign allowed", "consequences": "Broader template/CSS changes with explicit approval and before/after browser evidence."},
                ],
                "Preserve visual identity and customizations",
                "Safest default when editing an existing site; redesign needs explicit product approval.",
                required=False,
                safe_default="Preserve visual identity and customizations",
            )
        if "advanced_web" in domain_ids and any(token in text for token in ("forum", "community", "انجمن")):
            add(
                "forum.membership",
                "product_decision",
                "Should forum registration be public or invitation-only?",
                "Registration policy changes abuse controls, onboarding and moderation load.",
                [
                    {"label": "Invitation-only for launch", "consequences": "Lower spam/abuse risk, slower growth."},
                    {"label": "Public registration with email verification and rate limits", "consequences": "Open growth, requires stronger anti-abuse controls."},
                ],
                "Invitation-only for launch",
                "Safer default until moderation capacity and abuse controls are proven.",
                required=False,
                safe_default="Invitation-only for launch",
            )
        return questions

    def analyze(self, request: str, *, root: str | Path | None = None, inventory: Any = None) -> DomainIntelligenceReport:
        text = self._normalize(request)
        root_path = Path(root).expanduser().resolve() if root else None
        repo_hits, _ = self._repo_evidence(root_path, text)
        report = DomainIntelligenceReport(request=request, root=str(root_path) if root_path else None)
        domain_ids: list[str] = []
        for domain_id, spec in _DOMAIN_SPECS.items():
            hits = [kw for kw in spec["keywords"] if self._keyword_hit(text, kw)]
            repo = repo_hits.get(domain_id, [])
            if not hits and not repo:
                continue
            evidence = [f"request keyword: {kw}" for kw in hits[:5]] + repo[:5]
            confidence = "high" if len(hits) >= 2 or (hits and repo) else "medium"
            if not hits and len(repo) >= 2:
                confidence = "high"
            report.domains.append({"id": domain_id, "title": spec["title"], "confidence": confidence, "evidence": evidence, "purpose": spec["purpose"], "roles": spec["roles"], "revenue_models": spec["revenue_models"], "workflows": spec["workflows"], "entities": spec["entities"], "integrations": spec["integrations"], "operational_requirements": spec["operational"], "security_constraints": spec["security"], "scalability": spec["scalability"], "failure_recovery": spec["failure_recovery"]})
            domain_ids.append(domain_id)
            report.evidence.extend(evidence)
        # ecommerce blueprint detection only when marketplace/store/checkout is explicit.
        if "ecommerce" not in domain_ids and any(token in text for token in ("marketplace", "e-commerce", "ecommerce", "online store", "checkout")):
            spec = _DOMAIN_SPECS["ecommerce"]
            report.domains.append({"id": "ecommerce", "title": spec["title"], "confidence": "medium", "evidence": ["request mentions commerce/checkout"], "purpose": spec["purpose"], "roles": spec["roles"], "revenue_models": spec["revenue_models"], "workflows": spec["workflows"], "entities": spec["entities"], "integrations": spec["integrations"], "operational_requirements": spec["operational"], "security_constraints": spec["security"], "scalability": spec["scalability"], "failure_recovery": spec["failure_recovery"]})
            domain_ids.append("ecommerce")

        report.blueprints = self._select_blueprints(domain_ids, text)
        report.architecture = self._architecture(domain_ids, text, report.blueprints)
        report.technology_assessments = self._technology_assessments(text, domain_ids, root_path)
        report.questions = self._questions(domain_ids, text)
        for bp in report.blueprints:
            for key, target in (("required_capabilities", report.required_capabilities), ("security_requirements", report.security_requirements), ("testing_strategy", report.testing_strategy), ("quality_criteria", report.quality_criteria), ("acceptance_criteria", report.acceptance_criteria)):
                for item in bp.get(key, []):
                    if item not in target:
                        target.append(item)
        # Architecture-derived mandatory safety/capabilities.
        if "software_licensing" in domain_ids:
            for item in ("Private signing key must stay on License Server/HSM and never be embedded in distributed clients", "Online/offline activation, grace-period and revocation tests"):
                if item not in report.security_requirements and item not in report.required_capabilities:
                    report.required_capabilities.append(item)
        if "trading_automation" in domain_ids:
            report.safety_boundaries.extend(["Live trading and financial transactions require explicit authorization and are never enabled by default.", "Default verification is historical simulation/paper trading; no profitability guarantee is made."])
        if "wordpress_cms" in domain_ids:
            report.safety_boundaries.append("Preserve existing theme customizations; do not edit WordPress core.")
        if "android_mobile" in domain_ids or "specialized_technology" in domain_ids:
            report.safety_boundaries.append("GeckoView runtime support is unverified until an isolated Android POC passes build and device/emulator checks.")
        # Requirements with explicit classification.
        seen_req: set[str] = set()

        def add_req(rid: str, statement: str, kind: str, source: list[str]) -> None:
            if rid in seen_req:
                return
            seen_req.add(rid)
            report.requirements.append({"id": rid, "statement": statement, "classification": kind, "source": source})

        for domain_id in domain_ids:
            spec = _DOMAIN_SPECS[domain_id]
            add_req(f"domain.{domain_id}.purpose", spec["purpose"], "STANDARD_EXPECTATION", [f"domain:{domain_id}"])
        for index, question in enumerate(report.questions, start=1):
            add_req(f"hypothesis.question.{index}", question["question"], "HYPOTHESIS", [f"domain_question:{question['id']}"])
        for index, capability in enumerate(report.required_capabilities[:20], start=1):
            explicit = any(token in text for token in ("license", "trading", "geckoview", "wordpress", "forum", "parallax", "desktop", "image", "ocr", "ai")) and index <= 2
            add_req(f"capability.{index}", f"Capability required: {capability}", "EXPLICIT_REQUIREMENT" if explicit else "IMPLIED_REQUIREMENT", ["blueprint_required_capabilities"])
        add_req("assumption.unconfirmed_business_rules", "Business rules and constraints not stated in the request or repository remain unverified assumptions until confirmed.", "UNVERIFIED_ASSUMPTION", ["engineering_policy"])
        # Technology assessments and limitations.
        for item in report.technology_assessments:
            if item["requires_poc"]:
                report.limitations.append(f"{item['name']}: {item['maturity']} only; prototype/execution/integration validation not performed, isolated POC required before claiming support.")
        if "wordpress_cms" in domain_ids:
            php = shutil.which("php")
            wp = shutil.which("wp")
            report.limitations.append(f"WordPress runtime validation requires an isolated WordPress environment; local tools detected: php={'yes' if php else 'no'}, wp-cli={'yes' if wp else 'no'}.")
            if "wp-cli" not in " ".join(report.required_capabilities).lower():
                report.required_capabilities.append("WP-CLI / isolated WordPress runtime when available")
        if "android_mobile" in domain_ids:
            report.limitations.append("Android/GeckoView build and device/emulator execution were not performed by this analysis; Gradle/Android SDK capability must be validated by an isolated POC.")
        if not report.questions:
            report.questions = []
        return report


__all__ = ["DomainIntelligenceReport", "DomainTechnologyIntelligence"]
