"""Real browser engineering: UI audit, journeys, form discovery/testing."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ..core.models import utc_now
from ..errors import PermissionDenied
from ..testing.browser import DEFAULT_VIEWPORTS, launch_browser
from ..workspace import safe_slug

_INSPECT_JS = r"""
() => {
  const doc = document.documentElement;
  const vw = doc.clientWidth;
  const offenders = [];
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (st.position === 'fixed' || r.width <= 0 || r.height <= 0) continue;
    if (r.right > vw + 1 || r.left < -1) {
      const cls = typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '';
      offenders.push((el.tagName || '').toLowerCase() + (el.id ? '#' + el.id : '') + cls + ' [' + Math.round(r.left) + '..' + Math.round(r.right) + ']');
      if (offenders.length >= 8) break;
    }
  }
  const broken = [];
  for (const img of document.querySelectorAll('img')) {
    if (img.complete && img.naturalWidth === 0) broken.push((img.getAttribute('src') || '').slice(0, 120));
  }
  const unlabeled = [];
  for (const el of document.querySelectorAll('input, select, textarea')) {
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (['hidden', 'submit', 'button', 'reset'].includes(type)) continue;
    const id = el.id;
    const labelled = (id && document.querySelector('label[for="' + CSS.escape(id) + '"]')) || el.closest('label') || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby');
    if (!labelled) unlabeled.push((el.getAttribute('name') || id || el.tagName || '').slice(0, 80));
  }
  const unnamed = [];
  for (const el of document.querySelectorAll('button, a[href]')) {
    const text = (el.textContent || '').trim();
    if (!text && !el.getAttribute('aria-label') && !el.getAttribute('title')) unnamed.push((el.outerHTML || '').slice(0, 100));
  }
  const tiny = [];
  for (const el of document.querySelectorAll('p, span, a, li, button, label, h1, h2, h3')) {
    const text = (el.textContent || '').trim();
    if (!text) continue;
    const size = parseFloat(getComputedStyle(el).fontSize || '16');
    if (size < 10) tiny.push((el.tagName || '').toLowerCase() + ': ' + Math.round(size * 10) / 10 + 'px');
    if (tiny.length >= 6) break;
  }
  function parseRgb(value) {
    const m = (value || '').match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const parts = m[1].split(',').map(x => parseFloat(x.trim()));
    if (parts.length > 3 && parts[3] === 0) return null;
    return parts.slice(0, 3);
  }
  function luminance(rgb) {
    const a = rgb.map(v => { v = v / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
    return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2];
  }
  function contrast(fg, bg) {
    const l1 = luminance(fg), l2 = luminance(bg);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  }
  const lowContrast = [];
  for (const el of document.querySelectorAll('p, span, a, li, button, label, h1, h2, h3, td, th')) {
    const direct = Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim());
    if (!direct) continue;
    const st = getComputedStyle(el);
    const fg = parseRgb(st.color);
    let bg = null, node = el;
    while (node && !bg) {
      bg = parseRgb(getComputedStyle(node).backgroundColor);
      node = node.parentElement;
    }
    if (!fg || !bg) continue;
    const ratio = contrast(fg, bg);
    const size = parseFloat(st.fontSize || '16');
    const bold = parseInt(st.fontWeight || '400', 10) >= 700;
    const threshold = (size >= 24 || (size >= 18.66 && bold)) ? 3.0 : 4.5;
    if (ratio + 0.05 < threshold) lowContrast.push(((el.textContent || '').trim().slice(0, 35)) + ' ratio=' + Math.round(ratio * 100) / 100);
    if (lowContrast.length >= 5) break;
  }
  return {
    overflow: doc.scrollWidth > vw + 1, scrollWidth: doc.scrollWidth, clientWidth: vw,
    offenders, broken_images: broken.slice(0, 10), unlabeled, unnamed: unnamed.slice(0, 10),
    tiny_text: tiny, low_contrast: lowContrast, forms: document.forms.length,
    headings: Array.from(document.querySelectorAll('h1,h2,h3,h4,h5,h6')).map(h => (h.tagName || '').toLowerCase() + ':' + (h.textContent || '').trim().slice(0, 60)),
  };
}
"""

_FORMS_JS = r"""
() => Array.from(document.forms).map((form, index) => {
  const fields = Array.from(form.querySelectorAll('input, select, textarea')).filter(el => !['hidden','submit','button','reset'].includes((el.getAttribute('type') || '').toLowerCase())).map(el => {
    const id = el.id;
    const labelEl = (id && document.querySelector('label[for="' + CSS.escape(id) + '"]')) || el.closest('label');
    return {
      name: el.getAttribute('name') || el.id || '', id: el.id || '', type: (el.getAttribute('type') || el.tagName.toLowerCase()),
      required: !!el.required, label: labelEl ? (labelEl.textContent || '').trim() : (el.getAttribute('aria-label') || ''),
      pattern: el.getAttribute('pattern') || '', min: el.getAttribute('min') || '', max: el.getAttribute('max') || '',
      maxlength: el.getAttribute('maxlength') ? parseInt(el.getAttribute('maxlength'), 10) : null,
      options: el.tagName.toLowerCase() === 'select' ? Array.from(el.options).map(o => o.value) : [],
    };
  });
  const button = form.querySelector('button[type=submit], input[type=submit], button');
  return {index, id: form.id || '', action: form.getAttribute('action') || '', method: (form.getAttribute('method') || 'get').toLowerCase(), fields, submit_selector: button ? (button.id ? '#' + button.id : 'form:nth-of-type(' + (index + 1) + ') button') : ''};
})
"""

_FEEDBACK_JS = r"""
() => {
  const form = document.forms[0];
  const resultEl = document.querySelector('[role=status], #result, .success, .result');
  const errorEl = document.querySelector('[role=alert], #error, .error, .invalid');
  const invalid = form ? Array.from(form.querySelectorAll(':invalid')).map(el => el.getAttribute('name') || el.id || el.tagName) : [];
  return {
    form_valid: form ? form.checkValidity() : null,
    validation_messages: invalid,
    result_text: resultEl ? (resultEl.textContent || '').trim().slice(0, 300) : '',
    error_text: errorEl ? (errorEl.textContent || '').trim().slice(0, 300) : '',
    url: location.href,
  };
}
"""


@dataclass
class UIIssue:
    rule: str
    severity: str
    detail: str
    viewport: str = ""
    selector: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class UIAuditResult:
    url: str
    status: str  # passed | failed | blocked
    issues: list[UIIssue] = field(default_factory=list)
    viewports: list[dict[str, Any]] = field(default_factory=list)
    screenshots: list[str] = field(default_factory=list)
    error: str | None = None
    duration_ms: int = 0
    started_at: str = field(default_factory=utc_now)
    authorized_target: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "status": self.status,
            "issues": [issue.to_dict() for issue in self.issues],
            "viewports": self.viewports,
            "screenshots": self.screenshots,
            "error": self.error,
            "duration_ms": self.duration_ms,
            "started_at": self.started_at,
            "authorized_target": self.authorized_target,
        }


@dataclass
class JourneyResult:
    url: str
    passed: bool
    steps: list[dict[str, Any]] = field(default_factory=list)
    screenshots: list[str] = field(default_factory=list)
    console_errors: list[str] = field(default_factory=list)
    page_errors: list[str] = field(default_factory=list)
    failed_requests: list[str] = field(default_factory=list)
    http_errors: list[str] = field(default_factory=list)
    final_url: str = ""
    storage: dict[str, Any] = field(default_factory=dict)
    accessibility_tree: Any = None
    duration_ms: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["passed"] = self.passed
        return data


class BrowserEngineeringEngine:
    def __init__(self, *, headless: bool = True, timeout_ms: int = 15000, wait_ms: int = 150) -> None:
        self.headless = headless
        self.timeout_ms = timeout_ms
        self.wait_ms = wait_ms

    @staticmethod
    def ensure_authorized(url: str, authorized: bool = False) -> bool:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        local = parsed.scheme == "file" or host in {"localhost", "127.0.0.1", "::1"}
        if not local and not authorized:
            raise PermissionDenied("browser testing of non-local targets requires explicit authorized=True for an isolated environment you own")
        return True

    @staticmethod
    def _launch_context(playwright: Any, *, width: int = 1280, height: int = 800, storage_state: dict[str, Any] | None = None) -> tuple[Any, Any, dict[str, list[str]]]:
        browser = launch_browser(playwright, "chromium", headless=True)
        options: dict[str, Any] = {"viewport": {"width": width, "height": height}, "device_scale_factor": 1}
        if storage_state:
            options["storage_state"] = storage_state
        context = browser.new_context(**options)
        page = context.new_page()
        events: dict[str, list[str]] = {"console": [], "page": [], "failed": [], "http": []}
        page.on("console", lambda msg: events["console"].append(msg.text[:300]) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: events["page"].append(str(exc)[:300]))
        page.on("requestfailed", lambda req: events["failed"].append(f"{req.method} {req.url} {req.failure}"[:300]))
        page.on("response", lambda res: events["http"].append(f"{res.status} {res.request.method} {res.url}"[:300]) if res.status >= 400 and "favicon" not in res.url else None)
        return browser, context, events

    def audit(
        self,
        url: str,
        *,
        viewports: tuple[tuple[str, int, int], ...] | list[tuple[str, int, int]] = DEFAULT_VIEWPORTS,
        screenshot_dir: str | Path | None = None,
        authorized: bool = False,
        screenshot_prefix: str = "",
    ) -> UIAuditResult:
        self.ensure_authorized(url, authorized)
        started = time.perf_counter()
        result = UIAuditResult(url=url, status="blocked", authorized_target=bool(authorized or urlparse(url).scheme == "file"))
        shot_dir = Path(screenshot_dir) if screenshot_dir else None
        if shot_dir:
            shot_dir.mkdir(parents=True, exist_ok=True)
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
        except Exception as exc:  # pragma: no cover
            result.error = f"playwright is not installed: {type(exc).__name__}"
            result.duration_ms = int((time.perf_counter() - started) * 1000)
            return result
        try:
            with sync_playwright() as playwright:
                browser, context, _ = self._launch_context(playwright)
                try:
                    for vp_name, width, height in viewports:
                        vp: dict[str, Any] = {"name": vp_name, "width": width, "height": height, "status": "passed", "error": None, "screenshot": None}
                        page = None
                        try:
                            page = context.new_page()
                            vp["console_errors"] = []
                            vp["page_errors"] = []
                            vp["failed_requests"] = []
                            vp["http_errors"] = []
                            page.set_viewport_size({"width": width, "height": height})
                            page.on("console", lambda msg, bucket=vp: bucket["console_errors"].append(msg.text[:300]) if msg.type == "error" else None)
                            page.on("pageerror", lambda exc, bucket=vp: bucket["page_errors"].append(str(exc)[:300]))
                            page.on("requestfailed", lambda req, bucket=vp: bucket["failed_requests"].append(f"{req.method} {req.url} {req.failure}"[:300]))
                            page.on("response", lambda res, bucket=vp: bucket["http_errors"].append(f"{res.status} {res.request.method} {res.url}"[:300]) if res.status >= 400 and "favicon" not in res.url else None)
                            page.goto(url, wait_until="load", timeout=self.timeout_ms)
                            page.wait_for_timeout(self.wait_ms)
                            metrics = page.evaluate(_INSPECT_JS)
                            vp.update(
                                {
                                    "url": page.url,
                                    "title": page.title(),
                                    "overflow": bool(metrics.get("overflow")),
                                    "scroll_width": int(metrics.get("scrollWidth", 0)),
                                    "client_width": int(metrics.get("clientWidth", 0)),
                                    "overflow_elements": list(metrics.get("offenders", [])),
                                    "broken_images": list(metrics.get("broken_images", [])),
                                    "unlabeled_fields": list(metrics.get("unlabeled", [])),
                                    "unnamed_controls": list(metrics.get("unnamed", [])),
                                    "tiny_text": list(metrics.get("tiny_text", [])),
                                    "low_contrast": list(metrics.get("low_contrast", [])),
                                    "forms": int(metrics.get("forms", 0)),
                                    "headings": list(metrics.get("headings", [])),
                                }
                            )
                            if shot_dir:
                                shot = shot_dir / f"{screenshot_prefix}{safe_slug(vp_name, 40)}.png"
                                page.screenshot(path=str(shot), full_page=True)
                                vp["screenshot"] = str(shot)
                                result.screenshots.append(str(shot))
                            if vp.get("console_errors"):
                                result.issues.append(UIIssue("console-error", "high", "; ".join(vp["console_errors"][:3]), vp_name))
                            if vp.get("page_errors"):
                                result.issues.append(UIIssue("page-error", "high", "; ".join(vp["page_errors"][:3]), vp_name))
                            if vp.get("failed_requests") or vp.get("http_errors"):
                                result.issues.append(UIIssue("network-error", "high", "; ".join((vp.get("failed_requests", []) + vp.get("http_errors", []))[:3]), vp_name))
                            if vp["overflow"]:
                                selector = ""
                                if vp["overflow_elements"]:
                                    token = vp["overflow_elements"][0].split(" [", 1)[0]
                                    import re
                                    m = re.search(r"#[A-Za-z_][\w-]*", token) or re.search(r"\.[A-Za-z_][\w-]*", token)
                                    selector = m.group(0) if m else ""
                                result.issues.append(UIIssue("overflow", "high", f"scrollWidth {vp['scroll_width']} > viewport {vp['client_width']}; offenders: {', '.join(vp['overflow_elements'][:4])}", vp_name, selector))
                            for src in vp["broken_images"]:
                                result.issues.append(UIIssue("broken-image", "medium", f"image failed to load: {src}", vp_name, f"img[src='{src}']"))
                            for field_name in vp["unlabeled_fields"]:
                                result.issues.append(UIIssue("form-label", "medium", f"input has no label or accessible name: {field_name}", vp_name))
                            for control in vp["unnamed_controls"]:
                                result.issues.append(UIIssue("accessible-name", "medium", f"interactive control has no accessible name: {control}", vp_name))
                            for item in vp["tiny_text"]:
                                result.issues.append(UIIssue("tiny-text", "low", f"very small text: {item}", vp_name))
                            for item in vp["low_contrast"]:
                                result.issues.append(UIIssue("low-contrast", "medium", f"insufficient color contrast: {item}", vp_name))
                            severe = vp.get("console_errors") or vp.get("page_errors") or vp.get("failed_requests") or vp.get("http_errors") or vp["overflow"] or vp["broken_images"] or vp["unlabeled_fields"] or vp["unnamed_controls"] or vp["low_contrast"]
                            vp["status"] = "failed" if severe else "passed"
                        except Exception as exc:
                            vp["status"] = "failed"
                            vp["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                            result.issues.append(UIIssue("viewport-error", "high", vp["error"], vp_name))
                        finally:
                            if page is not None:
                                try:
                                    page.close()
                                except Exception:
                                    pass
                        result.viewports.append(vp)
                finally:
                    try:
                        context.close()
                    except Exception:
                        pass
                    browser.close()
        except Exception as exc:
            result.error = f"{type(exc).__name__}: {str(exc)[:300]}"
            if not result.viewports:
                result.status = "blocked"
                result.duration_ms = int((time.perf_counter() - started) * 1000)
                return result
        result.status = "failed" if any(issue.severity in {"critical", "high", "medium"} for issue in result.issues) else "passed"
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        return result

    def discover_forms(self, url: str, *, authorized: bool = False) -> list[dict[str, Any]]:
        self.ensure_authorized(url, authorized)
        from playwright.sync_api import sync_playwright  # type: ignore

        with sync_playwright() as playwright:
            browser, context, _ = self._launch_context(playwright)
            try:
                page = context.new_page()
                page.goto(url, wait_until="load", timeout=self.timeout_ms)
                page.wait_for_timeout(self.wait_ms)
                return list(page.evaluate(_FORMS_JS) or [])
            finally:
                context.close()
                browser.close()

    def run_journey(
        self,
        url: str,
        steps: list[dict[str, Any]],
        *,
        viewport: tuple[int, int] = (1280, 800),
        screenshot_dir: str | Path | None = None,
        authorized: bool = False,
        storage_state: dict[str, Any] | None = None,
    ) -> JourneyResult:
        self.ensure_authorized(url, authorized)
        started = time.perf_counter()
        result = JourneyResult(url=url, passed=False)
        shot_dir = Path(screenshot_dir) if screenshot_dir else None
        if shot_dir:
            shot_dir.mkdir(parents=True, exist_ok=True)
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
        except Exception as exc:  # pragma: no cover
            result.error = f"playwright is not installed: {type(exc).__name__}"
            return result
        try:
            with sync_playwright() as playwright:
                browser, context, events = self._launch_context(playwright, width=viewport[0], height=viewport[1], storage_state=storage_state)
                try:
                    page = context.new_page()
                    page.set_default_timeout(self.timeout_ms)
                    page.on("console", lambda msg: events["console"].append(msg.text[:300]) if msg.type == "error" else None)
                    page.on("pageerror", lambda exc: events["page"].append(str(exc)[:300]))
                    page.on("requestfailed", lambda req: events["failed"].append(f"{req.method} {req.url} {req.failure}"[:300]))
                    page.on("response", lambda res: events["http"].append(f"{res.status} {res.request.method} {res.url}"[:300]) if res.status >= 400 and "favicon" not in res.url else None)
                    page.goto(url, wait_until="load", timeout=self.timeout_ms)
                    page.wait_for_timeout(self.wait_ms)
                    for index, step in enumerate(steps, start=1):
                        action = str(step.get("action") or "")
                        step_started = time.perf_counter()
                        entry: dict[str, Any] = {"index": index, "action": action, "status": "passed", "detail": "", "duration_ms": 0}
                        try:
                            if action == "goto":
                                page.goto(str(step.get("url") or url), wait_until=str(step.get("wait_until") or "load"), timeout=self.timeout_ms)
                            elif action == "fill":
                                page.fill(str(step["selector"]), str(step.get("value") or ""))
                            elif action == "click":
                                page.click(str(step["selector"]))
                            elif action == "press":
                                page.keyboard.press(str(step["value"]))
                            elif action == "select":
                                page.select_option(str(step["selector"]), str(step.get("value") or ""))
                            elif action == "check":
                                page.check(str(step["selector"]))
                            elif action == "upload":
                                page.set_input_files(str(step["selector"]), str(step["value"]))
                            elif action == "wait_for_selector":
                                page.wait_for_selector(str(step["selector"]), state=str(step.get("state") or "visible"))
                            elif action == "wait_for_text":
                                page.get_by_text(str(step["text"]), exact=False).first.wait_for()
                            elif action == "wait_ms":
                                page.wait_for_timeout(int(step.get("ms") or 100))
                            elif action == "expect_text":
                                page.wait_for_selector(str(step["selector"]))
                                actual = (page.text_content(str(step["selector"])) or "").strip()
                                expected = str(step.get("text") or "")
                                if expected not in actual:
                                    raise AssertionError(f"expected text {expected!r} in {actual!r}")
                                entry["detail"] = actual[:200]
                            elif action == "evaluate":
                                entry["detail"] = str(page.evaluate(str(step["expression"])))[:300]
                            elif action == "screenshot":
                                if shot_dir is None:
                                    raise ValueError("screenshot step requires screenshot_dir")
                                name = safe_slug(str(step.get("name") or f"step-{index}"), 50)
                                target = shot_dir / f"{name}.png"
                                page.screenshot(path=str(target), full_page=bool(step.get("full_page", True)))
                                result.screenshots.append(str(target))
                                entry["detail"] = str(target)
                            elif action == "storage":
                                entry["detail"] = "storage captured at journey end"
                            else:
                                raise ValueError(f"unsupported journey action: {action}")
                        except Exception as exc:
                            entry["status"] = "failed"
                            entry["detail"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                        entry["duration_ms"] = int((time.perf_counter() - step_started) * 1000)
                        result.steps.append(entry)
                    result.final_url = page.url
                    try:
                        result.storage = context.storage_state()
                    except Exception:
                        result.storage = {}
                    try:
                        accessibility = getattr(page, "accessibility", None)
                        result.accessibility_tree = accessibility.snapshot() if accessibility is not None else None
                    except Exception:
                        result.accessibility_tree = None
                finally:
                    result.console_errors = list(events["console"])
                    result.page_errors = list(events["page"])
                    result.failed_requests = list(events["failed"])
                    result.http_errors = list(events["http"])
                    try:
                        context.close()
                    except Exception:
                        pass
                    browser.close()
        except Exception as exc:
            result.error = f"{type(exc).__name__}: {str(exc)[:300]}"
        result.passed = bool(not result.error and result.steps and all(step["status"] == "passed" for step in result.steps) and not result.console_errors and not result.page_errors and not result.failed_requests and not result.http_errors)
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        return result

    def test_forms(
        self,
        url: str,
        *,
        valid_values: dict[str, str] | None = None,
        authorized: bool = False,
        max_cases: int = 12,
    ) -> dict[str, Any]:
        self.ensure_authorized(url, authorized)
        forms = self.discover_forms(url, authorized=authorized)
        if not forms:
            return {"url": url, "forms_found": 0, "cases": [], "authorized_target": True, "isolated_context": True, "notes": ["No forms found on page."]}
        form = forms[0]
        fields = form.get("fields", [])
        defaults: dict[str, str] = {}
        for field_info in fields:
            name = field_info.get("name") or ""
            if not name:
                continue
            kind = (field_info.get("type") or "text").lower()
            if kind == "email":
                defaults[name] = "test@example.com"
            elif kind in {"tel", "phone"}:
                defaults[name] = "+15551234567"
            elif kind == "number":
                defaults[name] = "2"
            elif kind == "url":
                defaults[name] = "https://example.com/"
            elif kind == "select":
                opts = [o for o in field_info.get("options", []) if o]
                defaults[name] = opts[0] if opts else ""
            else:
                defaults[name] = "Test User"
        defaults.update({str(k): str(v) for k, v in (valid_values or {}).items()})
        text_fields = [f["name"] for f in fields if (f.get("type") or "text").lower() in {"text", "textarea", "search", ""} and f.get("name")]
        email_fields = [f["name"] for f in fields if (f.get("type") or "").lower() == "email" and f.get("name")]
        phone_fields = [f["name"] for f in fields if (f.get("type") or "").lower() in {"tel", "phone"} and f.get("name")]
        number_fields = [f["name"] for f in fields if (f.get("type") or "").lower() == "number" and f.get("name")]
        maxlength_field = next((f for f in fields if f.get("maxlength") and f.get("name")), None)
        required_names = [f["name"] for f in fields if f.get("required") and f.get("name")]
        first_text = text_fields[0] if text_fields else (fields[0].get("name") if fields else "")
        cases: list[dict[str, Any]] = []

        def add_case(name: str, values: dict[str, str], *, omit: list[str] | None = None, clicks: int = 1) -> None:
            if len(cases) < max_cases:
                cases.append({"name": name, "values": dict(values), "omit": list(omit or []), "clicks": clicks})

        add_case("valid", defaults)
        add_case("empty", {k: "" for k in defaults})
        add_case("missing_required", defaults, omit=required_names)
        if email_fields:
            add_case("invalid_email", {**defaults, email_fields[0]: "not-an-email"})
        else:
            add_case("invalid_email", {**defaults, **({first_text: "not-an-email"} if first_text else {})})
        if phone_fields:
            add_case("invalid_phone", {**defaults, phone_fields[0]: "abc"})
        else:
            add_case("invalid_phone", {**defaults, **({first_text: "abc-phone"} if first_text else {})})
        if number_fields:
            add_case("negative_number", {**defaults, number_fields[0]: "-5"})
        else:
            add_case("negative_number", {**defaults, **({first_text: "-5"} if first_text else {})})
        if maxlength_field:
            add_case("boundary_maxlength", {**defaults, maxlength_field["name"]: "x" * int(maxlength_field["maxlength"])})
        else:
            add_case("boundary_maxlength", {**defaults, **({first_text: "x" * 255} if first_text else {})})
        add_case("unicode", {**defaults, **({first_text: "پارهام テスト 😀"} if first_text else {})})
        add_case("malformed", {**defaults, **({email_fields[0]: "a@@b.." } if email_fields else ({first_text: "<script>alert(1)</script>"} if first_text else {}))})
        add_case("duplicate", defaults, clicks=2)
        add_case("rapid_click", defaults, clicks=3)

        results: list[dict[str, Any]] = []
        from playwright.sync_api import sync_playwright  # type: ignore

        submit_selector = form.get("submit_selector") or "form button"
        with sync_playwright() as playwright:
            browser, base_context, _ = self._launch_context(playwright)
            try:
                base_context.close()
                for case in cases:
                    case_started = time.perf_counter()
                    context = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
                    page = context.new_page()
                    console: list[str] = []
                    page_errors: list[str] = []
                    page.on("console", lambda msg, bucket=console: bucket.append(msg.text[:300]) if msg.type == "error" else None)
                    page.on("pageerror", lambda exc, bucket=page_errors: bucket.append(str(exc)[:300]))
                    entry: dict[str, Any] = {"name": case["name"], "outcome": "error", "console_errors": console, "page_errors": page_errors, "validation_messages": [], "result_text": "", "error_text": ""}
                    try:
                        page.goto(url, wait_until="load", timeout=self.timeout_ms)
                        page.wait_for_timeout(self.wait_ms)
                        for field_info in fields:
                            name = field_info.get("name") or ""
                            if not name or name in case["omit"] or name not in case["values"]:
                                continue
                            selector = f'[name="{name}"]'
                            value = case["values"][name]
                            if (field_info.get("type") or "").lower() == "select":
                                page.select_option(selector, value)
                            else:
                                page.fill(selector, value)
                        for _ in range(max(1, int(case.get("clicks", 1)))):
                            page.click(submit_selector)
                        page.wait_for_timeout(250)
                        feedback = page.evaluate(_FEEDBACK_JS)
                        entry.update(feedback)
                        if page_errors or console:
                            entry["outcome"] = "error"
                        elif feedback.get("validation_messages") or (feedback.get("form_valid") is False and not feedback.get("error_text")):
                            entry["outcome"] = "validation_blocked"
                        elif feedback.get("error_text"):
                            entry["outcome"] = "rejected"
                        elif feedback.get("result_text"):
                            entry["outcome"] = "accepted"
                        else:
                            entry["outcome"] = "submitted_no_feedback"
                    except Exception as exc:
                        entry["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                    finally:
                        entry["duration_ms"] = int((time.perf_counter() - case_started) * 1000)
                        try:
                            context.close()
                        except Exception:
                            pass
                    results.append(entry)
            finally:
                browser.close()
        return {
            "url": url,
            "forms_found": len(forms),
            "form": form,
            "cases": results,
            "authorized_target": True,
            "isolated_context": True,
            "notes": ["Each case used a fresh browser context; no real payment/message endpoints were submitted.", "Validation is observational; production submissions require explicit authorization."],
        }


__all__ = ["BrowserEngineeringEngine", "JourneyResult", "UIAuditResult", "UIIssue"]
