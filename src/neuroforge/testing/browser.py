"""Real browser checks with Playwright: console/network errors, overflow, a11y basics, screenshots.

When Playwright or a browser binary is unavailable the audit is reported as
BLOCKED with the reason. It is never reported as passed.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import Evidence, TestStatus, utc_now
from ..errors import BrowserUnavailableError
from ..workspace import safe_slug

DEFAULT_VIEWPORTS: tuple[tuple[str, int, int], ...] = (
    ("desktop-1440", 1440, 900),
    ("laptop-1024", 1024, 768),
    ("tablet-768", 768, 1024),
    ("mobile-390", 390, 844),
    ("small-320", 320, 640),
)

_OVERFLOW_JS = """
() => {
  const doc = document.documentElement;
  const vw = doc.clientWidth;
  const overflow = doc.scrollWidth > vw + 1;
  const offenders = [];
  if (overflow) {
    for (const el of document.querySelectorAll('body *')) {
      const r = el.getBoundingClientRect();
      const st = getComputedStyle(el);
      if (st.position === 'fixed' || r.width <= 0 || r.height <= 0) continue;
      if (r.right > vw + 1 || r.left < -1) {
        const cls = typeof el.className === 'string' ? '.' + el.className.trim().split(/\\s+/).slice(0, 2).join('.') : '';
        offenders.push((el.tagName || '').toLowerCase() + (el.id ? '#' + el.id : '') + cls + ' [' + Math.round(r.left) + '..' + Math.round(r.right) + ']');
        if (offenders.length >= 5) break;
      }
    }
  }
  return {overflow, scrollWidth: doc.scrollWidth, clientWidth: vw, offenders};
}
"""

_A11Y_JS = """
() => {
  const issues = [];
  for (const el of document.querySelectorAll('input, select, textarea')) {
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (['hidden', 'submit', 'button', 'reset'].includes(type)) continue;
    const id = el.id;
    const labelled = (id && document.querySelector('label[for="' + CSS.escape(id) + '"]')) || el.closest('label') || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby');
    if (!labelled) issues.push({rule: 'form-label', detail: (el.getAttribute('name') || id || el.tagName).slice(0, 80)});
  }
  for (const img of document.querySelectorAll('img')) {
    if (!img.hasAttribute('alt')) issues.push({rule: 'img-alt', detail: (img.getAttribute('src') || '').slice(0, 80)});
  }
  for (const el of document.querySelectorAll('button, a[href]')) {
    const text = (el.textContent || '').trim();
    if (!text && !el.getAttribute('aria-label') && !el.getAttribute('title')) {
      issues.push({rule: 'accessible-name', detail: (el.outerHTML || '').slice(0, 100)});
    }
  }
  return issues.slice(0, 25);
}
"""


def launch_browser(playwright: Any, browser_name: str = "chromium", *, headless: bool = True, executable_path: str | None = None) -> Any:
    """Launch the requested engine; for Chromium fall back to installed Chrome/Edge if needed."""
    browser_type = getattr(playwright, browser_name)
    attempts: list[dict[str, Any]] = []
    if executable_path:
        attempts.append({"executable_path": executable_path})
    attempts.append({})
    if browser_name == "chromium":
        attempts.extend([{"channel": "chrome"}, {"channel": "msedge"}])
    errors: list[str] = []
    for options in attempts:
        try:
            return browser_type.launch(headless=headless, **options)
        except Exception as exc:  # try the next launch strategy
            errors.append(f"{options or 'bundled'}: {str(exc).splitlines()[0][:180]}")
    raise RuntimeError("no browser could be launched (" + " | ".join(errors) + ")")


@dataclass
class ViewportAudit:
    name: str
    width: int
    height: int
    url: str = ""
    title: str = ""
    console_errors: list[str] = field(default_factory=list)
    page_errors: list[str] = field(default_factory=list)
    failed_requests: list[str] = field(default_factory=list)
    http_errors: list[str] = field(default_factory=list)
    overflow: bool = False
    scroll_width: int = 0
    client_width: int = 0
    overflow_elements: list[str] = field(default_factory=list)
    a11y_issues: list[dict[str, str]] = field(default_factory=list)
    screenshot: str | None = None
    status: str = "passed"
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BrowserAudit:
    url: str
    status: TestStatus
    name: str = "browser audit"
    viewports: list[ViewportAudit] = field(default_factory=list)
    error: str | None = None
    started_at: str = field(default_factory=utc_now)
    duration_ms: int = 0

    @property
    def artifacts(self) -> list[str]:
        return [vp.screenshot for vp in self.viewports if vp.screenshot]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "url": self.url,
            "status": self.status.value,
            "error": self.error,
            "started_at": self.started_at,
            "duration_ms": self.duration_ms,
            "viewports": [vp.to_dict() for vp in self.viewports],
            "artifacts": self.artifacts,
        }

    def to_evidence(self) -> Evidence:
        failed = [vp.name for vp in self.viewports if vp.status != "passed"]
        if self.status == TestStatus.PASSED:
            actual = f"{len(self.viewports)} viewport(s) checked: no console/page errors, failed requests or horizontal overflow"
        elif self.status == TestStatus.BLOCKED:
            actual = f"browser audit blocked: {self.error}"
        else:
            actual = f"failed viewports: {', '.join(failed) or 'unknown'}; {self.error or ''}".strip()
        return Evidence(
            kind="browser",
            name=self.name,
            status=self.status,
            expected="no console/page errors, no failed requests/HTTP>=400, no horizontal overflow at every viewport",
            actual=actual,
            input_data={"url": self.url},
            details={"audit": self.to_dict()},
            artifacts=self.artifacts,
            duration_ms=self.duration_ms,
            started_at=self.started_at,
        )


class BrowserAuditor:
    def __init__(
        self,
        *,
        headless: bool = True,
        browser_name: str = "chromium",
        timeout_ms: int = 15000,
        wait_ms: int = 250,
        executable_path: str | None = None,
    ) -> None:
        self.headless = headless
        self.browser_name = browser_name
        self.timeout_ms = timeout_ms
        self.wait_ms = wait_ms
        self.executable_path = executable_path

    def audit(
        self,
        url: str,
        *,
        viewports: tuple[tuple[str, int, int], ...] | list[tuple[str, int, int]] = DEFAULT_VIEWPORTS,
        screenshot_dir: str | Path | None = None,
        name: str = "browser audit",
        wait_for_selector: str | None = None,
    ) -> BrowserAudit:
        started = time.perf_counter()
        started_at = utc_now()
        audit = BrowserAudit(url=url, status=TestStatus.BLOCKED, name=name, started_at=started_at)
        if screenshot_dir:
            Path(screenshot_dir).mkdir(parents=True, exist_ok=True)
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
        except Exception as exc:  # pragma: no cover - depends on optional dependency
            audit.error = f"playwright is not installed: {type(exc).__name__}"
            audit.duration_ms = int((time.perf_counter() - started) * 1000)
            return audit
        try:
            with sync_playwright() as playwright:
                browser = launch_browser(playwright, self.browser_name, headless=self.headless, executable_path=self.executable_path)
                try:
                    for vp_name, width, height in viewports:
                        audit.viewports.append(
                            self._audit_viewport(browser, url, vp_name, width, height, screenshot_dir, wait_for_selector)
                        )
                finally:
                    browser.close()
        except Exception as exc:  # browser binary missing, launch failure, crashed context
            audit.error = f"{type(exc).__name__}: {str(exc)[:300]}"
            if not audit.viewports:
                audit.status = TestStatus.BLOCKED
                audit.duration_ms = int((time.perf_counter() - started) * 1000)
                return audit
        audit.status = TestStatus.PASSED if audit.viewports and all(vp.status == "passed" for vp in audit.viewports) else TestStatus.FAILED
        audit.duration_ms = int((time.perf_counter() - started) * 1000)
        return audit

    def _audit_viewport(
        self,
        browser: Any,
        url: str,
        vp_name: str,
        width: int,
        height: int,
        screenshot_dir: str | Path | None,
        wait_for_selector: str | None,
    ) -> ViewportAudit:
        viewport = ViewportAudit(name=vp_name, width=width, height=height)
        context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
        try:
            page = context.new_page()
            page.on("console", lambda msg: viewport.console_errors.append(msg.text[:300]) if msg.type == "error" else None)
            page.on("pageerror", lambda exc: viewport.page_errors.append(str(exc)[:300]))
            page.on("requestfailed", lambda req: viewport.failed_requests.append(f"{req.method} {req.url} {req.failure}"[:300]))
            page.on(
                "response",
                lambda res: viewport.http_errors.append(f"{res.status} {res.request.method} {res.url}"[:300])
                if res.status >= 400 and "favicon" not in res.url
                else None,
            )
            page.goto(url, wait_until="load", timeout=self.timeout_ms)
            if wait_for_selector:
                page.wait_for_selector(wait_for_selector, timeout=self.timeout_ms)
            page.wait_for_timeout(self.wait_ms)
            viewport.url = page.url
            viewport.title = page.title()
            metrics = page.evaluate(_OVERFLOW_JS)
            viewport.overflow = bool(metrics.get("overflow"))
            viewport.scroll_width = int(metrics.get("scrollWidth", 0))
            viewport.client_width = int(metrics.get("clientWidth", 0))
            viewport.overflow_elements = list(metrics.get("offenders", []))
            viewport.a11y_issues = list(page.evaluate(_A11Y_JS))
            if screenshot_dir:
                shot = Path(screenshot_dir) / f"{safe_slug(vp_name, 40)}.png"
                page.screenshot(path=str(shot), full_page=True)
                viewport.screenshot = str(shot)
            failed = bool(
                viewport.console_errors or viewport.page_errors or viewport.failed_requests or viewport.http_errors or viewport.overflow
            )
            viewport.status = "failed" if failed else "passed"
        except Exception as exc:
            viewport.status = "failed"
            viewport.error = f"{type(exc).__name__}: {str(exc)[:300]}"
        finally:
            context.close()
        return viewport


class BrowserSession:
    """Imperative browser session for scripted user flows (with evidence helpers)."""

    def __init__(
        self,
        *,
        headless: bool = True,
        viewport: tuple[int, int] = (1280, 800),
        browser_name: str = "chromium",
        timeout_ms: int = 15000,
    ) -> None:
        self.headless = headless
        self.viewport = viewport
        self.browser_name = browser_name
        self.timeout_ms = timeout_ms
        self._pw: Any = None
        self._browser: Any = None
        self.context: Any = None
        self.page: Any = None
        self.console_errors: list[str] = []
        self.page_errors: list[str] = []
        self.failed_requests: list[str] = []
        self.http_errors: list[str] = []

    def __enter__(self) -> BrowserSession:
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
        except Exception as exc:  # pragma: no cover
            raise BrowserUnavailableError(f"playwright is not installed: {type(exc).__name__}") from exc
        self._pw = sync_playwright().start()
        try:
            self._browser = launch_browser(self._pw, self.browser_name, headless=self.headless)
            self.context = self._browser.new_context(viewport={"width": self.viewport[0], "height": self.viewport[1]})
            self.page = self.context.new_page()
            self.page.set_default_timeout(self.timeout_ms)
            self.page.on("console", lambda msg: self.console_errors.append(msg.text[:300]) if msg.type == "error" else None)
            self.page.on("pageerror", lambda exc: self.page_errors.append(str(exc)[:300]))
            self.page.on("requestfailed", lambda req: self.failed_requests.append(f"{req.method} {req.url} {req.failure}"[:300]))
            self.page.on(
                "response",
                lambda res: self.http_errors.append(f"{res.status} {res.request.method} {res.url}"[:300])
                if res.status >= 400 and "favicon" not in res.url
                else None,
            )
        except Exception as exc:
            self.close()
            raise BrowserUnavailableError(f"browser launch failed: {type(exc).__name__}: {str(exc)[:200]}") from exc
        return self

    def goto(self, url: str, *, wait_until: str = "load") -> None:
        self.page.goto(url, wait_until=wait_until, timeout=self.timeout_ms)

    def fill(self, selector: str, value: str) -> None:
        self.page.fill(selector, value)

    def select(self, selector: str, value: str) -> None:
        self.page.select_option(selector, value)

    def click(self, selector: str) -> None:
        self.page.click(selector)

    def text(self, selector: str) -> str:
        return (self.page.text_content(selector) or "").strip()

    def wait_for_selector(self, selector: str, *, state: str = "visible", timeout: int | None = None) -> None:
        self.page.wait_for_selector(selector, state=state, timeout=timeout or self.timeout_ms)

    def wait_for_text(self, text: str, *, timeout: int | None = None) -> None:
        self.page.get_by_text(text, exact=False).first.wait_for(state="visible", timeout=timeout or self.timeout_ms)

    def wait_ms(self, ms: int) -> None:
        self.page.wait_for_timeout(ms)

    def evaluate(self, expression: str) -> Any:
        return self.page.evaluate(expression)

    def screenshot(self, path: str | Path, *, full_page: bool = True) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(target), full_page=full_page)
        return str(target)

    def has_errors(self) -> bool:
        return bool(self.console_errors or self.page_errors or self.failed_requests or self.http_errors)

    def evidence(self, name: str, status: TestStatus, expected: str, actual: str, *, artifacts: list[str] | None = None) -> Evidence:
        return Evidence(
            kind="browser",
            name=name,
            status=status,
            expected=expected,
            actual=actual,
            details={
                "url": self.page.url if self.page is not None else "",
                "console_errors": self.console_errors,
                "page_errors": self.page_errors,
                "failed_requests": self.failed_requests,
                "http_errors": self.http_errors,
            },
            artifacts=artifacts or [],
        )

    def close(self) -> None:
        for closer in (
            lambda: self.context.close() if self.context is not None else None,
            lambda: self._browser.close() if self._browser is not None else None,
            lambda: self._pw.stop() if self._pw is not None else None,
        ):
            try:
                closer()
            except Exception:
                pass
        self.context = self._browser = self._pw = self.page = None

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.close()
        return False
