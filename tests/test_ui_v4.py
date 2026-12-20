"""v0.4 real browser/UI engineering, forms, journeys and transactional UI repair tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from neuroforge.errors import PermissionDenied
from neuroforge.repair import RepairEngine

playwright_api = pytest.importorskip("playwright.sync_api")

from neuroforge.ui import (  # noqa: E402
    BrowserEngineeringEngine,
    UIRepairService,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _site(root: Path, *, extra_css: str = "", broken_image: bool = True) -> str:
    image = '<img src="missing-image.png" alt="Missing fixture image">\n' if broken_image else ""
    _write(
        root / "style.css",
        ".hero { width: 900px; height: 24px; background: #eeeeee; }\n"
        "body { margin: 0; font-family: sans-serif; }\n" + extra_css,
    )
    _write(
        root / "index.html",
        """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>UI Fixture</title><link rel="stylesheet" href="style.css"></head>
<body>
<h1>Demo Shop</h1>
""" + image + """<div class="hero">Responsive hero</div>
<form id="signup">
  <label for="name">Name</label><input id="name" name="name" required>
  <label for="email">Email</label><input id="email" name="email" type="email" required>
  <button type="submit">Send</button>
</form>
<div id="result" role="status" aria-live="polite"></div>
<div id="error" role="alert"></div>
<script>
document.getElementById('signup').addEventListener('submit', function (event) {
  event.preventDefault();
  var form = event.target;
  document.getElementById('error').textContent = '';
  if (!form.checkValidity()) {
    document.getElementById('error').textContent = 'Invalid input';
    return;
  }
  document.getElementById('result').textContent = 'Thanks ' + form.name.value + ' <' + form.email.value + '>';
  localStorage.setItem('submitted_email', form.email.value);
});
</script>
</body></html>
""",
    )
    return (root / "index.html").resolve().as_uri()


def test_real_browser_ui_audit_journey_forms_and_authorization_guard(tmp_path: Path) -> None:
    url = _site(tmp_path, broken_image=True)
    engine = BrowserEngineeringEngine()
    with pytest.raises(PermissionDenied):
        engine.audit("https://example.com/", authorized=False)

    shots = tmp_path / ".neuroforge" / "ui_shots"
    audit = engine.audit(url, viewports=(("mobile-390", 390, 844), ("desktop-1440", 1440, 900)), screenshot_dir=shots)
    assert audit.status == "failed"
    assert audit.issues
    rules = {issue.rule for issue in audit.issues}
    assert "overflow" in rules and "broken-image" in rules
    assert any(issue.viewport == "mobile-390" for issue in audit.issues if issue.rule == "overflow")
    assert len(audit.screenshots) == 2 and all(Path(p).is_file() for p in audit.screenshots)
    assert audit.to_dict()["status"] == "failed"

    forms = engine.discover_forms(url)
    assert len(forms) == 1
    fields = {field["name"]: field for field in forms[0]["fields"]}
    assert fields["name"]["required"] is True and fields["email"]["type"] == "email"
    assert fields["email"]["label"] == "Email"

    journey_dir = tmp_path / "journey"
    _site(journey_dir, broken_image=False)
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    import threading

    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *args):  # noqa: D401
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(journey_dir)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        journey_url = f"http://127.0.0.1:{server.server_address[1]}/index.html"
        journey = engine.run_journey(
            journey_url,
            [
                {"action": "fill", "selector": "#name", "value": "Parham"},
                {"action": "fill", "selector": "#email", "value": "parham@example.com"},
                {"action": "click", "selector": "button[type=submit]"},
                {"action": "expect_text", "selector": "#result", "text": "Thanks Parham"},
                {"action": "screenshot", "name": "confirmed"},
            ],
            screenshot_dir=shots,
        )
        assert journey.passed is True
        assert all(step["status"] == "passed" for step in journey.steps)
        assert journey.screenshots and Path(journey.screenshots[-1]).is_file()
        assert journey.storage.get("origins")
        assert any("submitted_email" in str(item) for item in journey.storage.get("origins", []))

        form_report = engine.test_forms(journey_url, max_cases=12)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    names = {case["name"] for case in form_report["cases"]}
    assert {"valid", "empty", "invalid_email", "invalid_phone", "negative_number", "boundary_maxlength", "unicode", "malformed", "duplicate", "rapid_click"} <= names
    by_name = {case["name"]: case for case in form_report["cases"]}
    assert by_name["valid"]["outcome"] == "accepted"
    assert "Thanks" in by_name["valid"]["result_text"]
    assert by_name["empty"]["outcome"] in {"rejected", "validation_blocked"}
    assert by_name["invalid_email"]["outcome"] in {"rejected", "validation_blocked"}
    assert by_name["unicode"]["outcome"] == "accepted"
    assert all(not case["page_errors"] for case in form_report["cases"])
    assert form_report["authorized_target"] is True and form_report["isolated_context"] is True


def test_ui_overflow_defect_is_detected_repaired_transactionally_and_verified_with_screenshots(tmp_path: Path) -> None:
    url = _site(tmp_path, broken_image=False)
    engine = BrowserEngineeringEngine()
    before = engine.audit(url, viewports=(("mobile-390", 390, 844), ("desktop-1440", 1440, 900)))
    assert before.status == "failed" and any(i.rule == "overflow" for i in before.issues)

    service = UIRepairService(tmp_path)
    result = service.repair_overflow(url, viewports=(("mobile-390", 390, 844), ("small-320", 320, 640), ("desktop-1440", 1440, 900)))
    data = result.to_dict()
    assert data["verified"] is True, data
    assert data["repair"]["status"] == "repaired"
    assert data["repair"]["changed_files"] == ["style.css"]
    assert data["before"]["status"] == "failed" and data["after"]["status"] == "passed"
    css = (tmp_path / "style.css").read_text(encoding="utf-8")
    assert "width: 900px" not in css and "max-width: 100%" in css
    assert data["before_screenshots"] and data["after_screenshots"]
    assert all(Path(p).is_file() for p in data["before_screenshots"] + data["after_screenshots"])
    assert data["before_screenshots"] != data["after_screenshots"]
    assert data["viewport_comparison"]["mobile-390"]["overflow_before"] is True
    assert data["viewport_comparison"]["mobile-390"]["overflow_after"] is False
    assert data["repair"]["investigation"]["root_cause_status"] == "confirmed"
    # Independent re-audit after repair confirms the defect is really gone.
    after = engine.audit(url, viewports=(("mobile-390", 390, 844), ("desktop-1440", 1440, 900)))
    assert not any(i.rule == "overflow" for i in after.issues)


def test_failed_ui_repair_rolls_back_exact_css_when_post_repair_browser_check_still_fails(tmp_path: Path) -> None:
    # An inline !important min-width keeps the overflow after CSS repair, so the post-repair browser check must fail.
    url = _site(tmp_path, extra_css="", broken_image=False)
    html = (tmp_path / "index.html").read_text(encoding="utf-8").replace("</head>", '<style>.hero { min-width: 950px !important; }</style></head>')
    _write(tmp_path / "index.html", html)
    original = (tmp_path / "style.css").read_bytes()
    service = UIRepairService(tmp_path)
    result = service.repair_overflow(url, viewports=(("mobile-390", 390, 844),), max_attempts=1)
    data = result.to_dict()
    assert data["verified"] is False
    assert data["repair"]["status"] == "validation_failed"
    assert (tmp_path / "style.css").read_bytes() == original
    assert data["after"] and data["after"]["status"] == "failed"
    assert data["repair"]["rollback_restored"] is True
