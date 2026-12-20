"""Real-browser tests via Playwright (Chromium): audit failures, mobile flow, UI+DB sync."""

from __future__ import annotations

import http.server
import sqlite3
import threading
from pathlib import Path

import pytest

from examples.demo_store.server import serve_in_thread
from neuroforge.core.models import TestStatus
from neuroforge.errors import BrowserUnavailableError
from neuroforge.testing.browser import BrowserAuditor, BrowserSession

pytestmark = pytest.mark.browser

BROKEN_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Broken test page</title></head>
<body>
<h1>Broken page</h1>
<div id="wide" style="width: 1200px; height: 40px; background: #ccc;">this element is too wide for a phone</div>
<input id="unlabeled" name="mystery">
<img src="/missing-image.png" alt="missing">
<script>
  console.error("boom-console");
  setTimeout(function () { throw new Error("boom-page"); }, 20);
</script>
</body></html>
"""


@pytest.fixture()
def live_demo(tmp_path: Path):
    db_path = tmp_path / "browser.sqlite"
    server, _thread, base_url = serve_in_thread(db_path)
    try:
        yield base_url, db_path
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture()
def broken_site():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/":
                body = BROKEN_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            else:
                body = b"not found"
                self.send_response(404)
                self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def test_browser_audit_passes_real_demo_store_on_mobile_and_desktop(live_demo, tmp_path: Path) -> None:
    base_url, _db = live_demo
    audit = BrowserAuditor().audit(
        base_url,
        viewports=(("mobile-390", 390, 844), ("small-320", 320, 640), ("desktop-1440", 1440, 900)),
        screenshot_dir=tmp_path / "shots",
        name="browser audit: demo store",
    )
    assert audit.status == TestStatus.PASSED, audit.error
    assert [vp.name for vp in audit.viewports] == ["mobile-390", "small-320", "desktop-1440"]
    for viewport in audit.viewports:
        assert viewport.status == "passed", (viewport.name, viewport.error, viewport.console_errors, viewport.http_errors)
        assert viewport.title == "کافه نورو | سفارش آنلاین قهوه و کیک تازه"
        assert viewport.console_errors == [] and viewport.page_errors == []
        assert viewport.failed_requests == [] and viewport.http_errors == []
        assert viewport.overflow is False and viewport.scroll_width <= viewport.client_width + 1
        assert viewport.a11y_issues == []
        assert viewport.screenshot and Path(viewport.screenshot).stat().st_size > 5000
    evidence = audit.to_evidence()
    assert evidence.kind == "browser" and evidence.status == TestStatus.PASSED and len(evidence.artifacts) == 3
    assert "3 viewport(s)" in evidence.actual


def test_browser_audit_fails_on_console_errors_overflow_404_and_labels(broken_site: str, tmp_path: Path) -> None:
    audit = BrowserAuditor(wait_ms=400).audit(
        broken_site,
        viewports=(("mobile-390", 390, 844), ("desktop-1440", 1440, 900)),
        screenshot_dir=tmp_path / "broken-shots",
    )
    assert audit.status == TestStatus.FAILED
    mobile, desktop = audit.viewports
    assert mobile.status == "failed" and desktop.status == "failed"
    assert mobile.overflow is True and mobile.overflow_elements and any("wide" in el for el in mobile.overflow_elements)
    assert mobile.client_width == 390 and mobile.scroll_width > 390
    assert desktop.overflow is False, "1200px element fits on the 1440px viewport"
    assert any("boom-console" in msg for msg in mobile.console_errors)
    assert any("boom-page" in msg for msg in mobile.page_errors)
    assert any("404" in line and "missing-image.png" in line for line in mobile.http_errors)
    rules = {issue["rule"] for issue in mobile.a11y_issues}
    assert "form-label" in rules and "img-alt" not in rules  # the img has alt text
    evidence = audit.to_evidence()
    assert evidence.status == TestStatus.FAILED
    assert "mobile-390" in evidence.actual and "desktop-1440" in evidence.actual


def test_browser_audit_reports_blocked_instead_of_passing_when_engine_unavailable(live_demo) -> None:
    base_url, _db = live_demo
    audit = BrowserAuditor(browser_name="not_a_real_engine").audit(base_url, viewports=(("mobile-390", 390, 844),))
    assert audit.status == TestStatus.BLOCKED and audit.error and audit.viewports == []
    evidence = audit.to_evidence()
    assert evidence.status == TestStatus.BLOCKED and "blocked" in evidence.actual


def test_browser_session_completes_ui_to_database_order_and_cancel_flow(live_demo, tmp_path: Path) -> None:
    base_url, db_path = live_demo
    shot = tmp_path / "order-confirmation-mobile.png"
    with BrowserSession(viewport=(390, 844)) as session:
        session.goto(base_url)
        session.wait_for_selector("article.product-card")
        assert session.evaluate("document.querySelectorAll('article.product-card').length") == 4
        assert session.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1") is True
        # First submit empty required fields: the UI shows a real validation error.
        session.click("#submit-btn")
        session.wait_for_selector("#form-error:not([hidden])")
        assert "نام" in session.text("#form-error")

        session.fill("#customer_name", "سارا محمدی")
        session.fill("#phone", "۰۹۱۲۳۴۵۶۷۸۹")
        session.select("#product_id", "3")
        session.fill("#quantity", "2")
        session.click("#submit-btn")
        session.wait_for_selector("#order-result:not([hidden])")
        session.wait_for_text("سفارش ثبت شد")
        order_id_text = session.text("#order-id")
        assert order_id_text.startswith("#") and any(ch.isdigit() for ch in order_id_text)
        total_text = session.text("#order-total")
        assert "تومان" in total_text and "۲۴۰" in total_text
        assert "چای ماسالا" in session.text("#order-summary")
        assert "در انتظار" in session.text("#order-status")
        artifacts = [session.screenshot(shot, full_page=True)]

        # Verify the real persisted database state through an independent connection.
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            orders = conn.execute("SELECT * FROM orders").fetchall()
            assert len(orders) == 1
            row = orders[0]
            assert row["customer_name"] == "سارا محمدی" and row["phone"] == "09123456789"
            assert row["product_id"] == 3 and row["quantity"] == 2 and row["total"] == 240_000 and row["status"] == "pending"
            assert conn.execute("SELECT stock FROM products WHERE id = 3").fetchone()[0] == 13
            events = [r["event_type"] for r in conn.execute("SELECT event_type FROM order_events WHERE order_id = ? ORDER BY id", (row["id"],))]
            assert events == ["created"]
        finally:
            conn.close()

        # Cancel from the browser and confirm stock is restored in the database.
        session.click("#cancel-btn")
        session.wait_for_text("لغو شد")
        session.wait_for_selector("#cancel-note:not([hidden])")
        assert not session.has_errors(), (session.console_errors, session.page_errors, session.failed_requests, session.http_errors)
        evidence = session.evidence(
            "browser flow: order and cancel",
            TestStatus.PASSED,
            "form validates, order persists with total 240,000 and stock 13, cancel restores stock and shows status",
            "confirmed in UI and verified in SQLite",
            artifacts=artifacts,
        )
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            assert conn.execute("SELECT status FROM orders").fetchone()[0] == "cancelled"
            assert conn.execute("SELECT stock FROM products WHERE id = 3").fetchone()[0] == 15
            events = [r["event_type"] for r in conn.execute("SELECT event_type FROM order_events ORDER BY id")]
            assert events == ["created", "cancelled"]
        finally:
            conn.close()
    assert evidence.status == TestStatus.PASSED and Path(artifact := evidence.artifacts[0]).exists() and Path(artifact).stat().st_size > 10_000


def test_browser_session_raises_clear_error_when_engine_unavailable(live_demo) -> None:
    base_url, _db = live_demo
    with pytest.raises(BrowserUnavailableError):
        with BrowserSession(browser_name="not_a_real_engine"):
            pass
