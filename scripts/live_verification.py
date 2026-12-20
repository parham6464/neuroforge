#!/usr/bin/env python
"""Live end-to-end verification of NeuroForge against the demo cafe store.

Produces docs/evidence/live_verification.json and curated screenshots under
docs/evidence/live/. Everything runs locally on 127.0.0.1 with disposable
SQLite files; no production data or external services are touched.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
for entry in (ROOT, SRC):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from examples.demo_store.server import serve_in_thread  # noqa: E402
from neuroforge.core.models import TestStatus  # noqa: E402
from neuroforge.deployment.capacity import CapacityInputs, CapacityPlanner  # noqa: E402
from neuroforge.errors import NeuroForgeError  # noqa: E402
from neuroforge.orchestrator import NeuroForge  # noqa: E402
from neuroforge.testing.api import ApiProbe, FieldSpec  # noqa: E402
from neuroforge.testing.browser import BrowserAuditor, BrowserSession  # noqa: E402
from neuroforge.testing.loadtest import LoadTester  # noqa: E402
from neuroforge.testing.testdata import TestDataManager  # noqa: E402

DEMO = ROOT / "examples" / "demo_store"
EVIDENCE_DIR = ROOT / "docs" / "evidence"
SHOT_DIR = EVIDENCE_DIR / "live"

TESTDATA_SCHEMA = """
CREATE TABLE customers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT UNIQUE);
CREATE TABLE orders (id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id INTEGER NOT NULL REFERENCES customers(id), total INTEGER NOT NULL);
"""


def main() -> int:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    if SHOT_DIR.exists():
        shutil.rmtree(SHOT_DIR)
    SHOT_DIR.mkdir(parents=True)
    work = Path(tempfile.mkdtemp(prefix="nf-live-"))
    started = time.perf_counter()
    report: dict = {
        "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "neuroforge_version": "0.1.0",
        "environment": {"os": os.name, "python": sys.version.split()[0], "workdir": "temporary isolated directory"},
        "steps": {},
    }
    server, _thread, base_url = serve_in_thread(work / "shop" / "demo.sqlite")
    report["steps"]["server"] = {"url": base_url, "database": "disposable SQLite file inside a temporary directory"}
    nf = NeuroForge(DEMO)
    rc = 0
    try:
        # 1. Codebase intelligence + plan on the demo store
        analysis = nf.analyze()
        report["steps"]["analyze"] = {
            "overview": {k: analysis["overview"][k] for k in ("file_count", "symbol_count", "route_count", "model_count", "test_file_count", "languages")},
            "stack": analysis["architecture"]["stack"],
            "style": analysis["architecture"]["architecture_style"],
            "routes": [(r["method"], r["path"], r["framework"]) for r in analysis["routes"][:6]],
        }
        plan = nf.plan("برای فروشگاه اینترنتی یک پنل مدیریت سفارش با پرداخت و لغو سفارش بساز")
        product = plan.sections["product"]
        discovered = [r for r in product["requirements"] if r["discovered"] and r["category"] in {"essential", "expected"}]
        report["steps"]["plan"] = {
            "mode": plan.mode.value,
            "domains": [d["domain"] for d in product["domains"]],
            "domain_confident": product["domain_confident"],
            "requirements_total": len(product["requirements"]),
            "discovered_essential_or_expected": len(discovered),
            "discovered_requirement_ids": [r["id"] for r in discovered],
            "gate_without_test_evidence": plan.gate.status if plan.gate else None,
            "blueprint_steps": [s.title for s in plan.blueprint.steps],
            "plan_file": plan.sections.get("plan_file"),
            "context_chars": plan.sections["context"]["total_chars"],
        }

        # 2. Real browser audits (Chromium: all five viewports; WebKit + Firefox: mobile smoke)
        shot_tmp = work / "shots"
        chromium = BrowserAuditor().audit(base_url, screenshot_dir=shot_tmp, name="Chromium audit: demo store")
        copied_shots: dict[str, str] = {}
        for viewport in chromium.viewports:
            if viewport.screenshot:
                target = SHOT_DIR / f"chromium-{viewport.name}.png"
                shutil.copy2(viewport.screenshot, target)
                copied_shots[viewport.name] = str(target.relative_to(ROOT)).replace("\\", "/")
        report["steps"]["browser_audit_chromium"] = {
            "status": chromium.status.value,
            "viewports": [
                {
                    "name": vp.name, "status": vp.status, "overflow": vp.overflow, "scroll_width": vp.scroll_width, "client_width": vp.client_width,
                    "console_errors": vp.console_errors, "page_errors": vp.page_errors, "failed_requests": vp.failed_requests, "http_errors": vp.http_errors,
                    "a11y_issues": vp.a11y_issues, "screenshot": copied_shots.get(vp.name), "bytes": Path(vp.screenshot).stat().st_size if vp.screenshot else 0,
                }
                for vp in chromium.viewports
            ],
            "duration_ms": chromium.duration_ms,
        }
        if chromium.status != TestStatus.PASSED:
            rc = 1
        report["steps"]["browser_audits_other_engines"] = {}
        for engine in ("webkit", "firefox"):
            audit = BrowserAuditor(browser_name=engine).audit(base_url, viewports=(("mobile-390", 390, 844),), name=f"{engine} mobile audit")
            entry = {"status": audit.status.value, "error": audit.error, "duration_ms": audit.duration_ms, "viewports": []}
            for vp in audit.viewports:
                shot_target = SHOT_DIR / f"{engine}-mobile-390.png"
                if vp.screenshot:
                    shutil.copy2(vp.screenshot, shot_target)
                entry["viewports"].append({"name": vp.name, "status": vp.status, "overflow": vp.overflow, "console_errors": len(vp.console_errors), "http_errors": len(vp.http_errors), "screenshot": str(shot_target.relative_to(ROOT)).replace("\\", "/") if vp.screenshot else None})
            report["steps"]["browser_audits_other_engines"][engine] = entry

        # 3. Real UI -> backend -> DB flow through the browser (mobile)
        flow_shot = SHOT_DIR / "order-confirmation-mobile-390.png"
        with BrowserSession(viewport=(390, 844)) as session:
            session.goto(base_url)
            session.wait_for_selector("article.product-card")
            cards = session.evaluate("document.querySelectorAll('article.product-card').length")
            session.fill("#customer_name", "سارا محمدی")
            session.fill("#phone", "۰۹۱۲۳۴۵۶۷۸۹")
            session.select("#product_id", "3")
            session.fill("#quantity", "2")
            session.click("#submit-btn")
            session.wait_for_selector("#order-result:not([hidden])")
            session.wait_for_text("سفارش ثبت شد")
            order_id_text = session.text("#order-id")
            total_text = session.text("#order-total")
            summary_text = session.text("#order-summary")
            status_before = session.text("#order-status")
            session.screenshot(flow_shot, full_page=True)
            db = work / "shop" / "demo.sqlite"

            def read_state() -> dict:
                conn = sqlite3.connect(str(db))
                conn.row_factory = sqlite3.Row
                try:
                    order = dict(conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 1").fetchone())
                    stock = conn.execute("SELECT stock FROM products WHERE id = 3").fetchone()[0]
                    events = [r[0] for r in conn.execute("SELECT event_type FROM order_events WHERE order_id = ? ORDER BY id", (order["id"],))]
                    return {"order": order, "stock": stock, "events": events}
                finally:
                    conn.close()

            after_submit = read_state()
            session.click("#cancel-btn")
            session.wait_for_text("لغو شد")
            session.wait_for_selector("#cancel-note:not([hidden])")
            status_after = session.text("#order-status")
            cancel_note = session.text("#cancel-note")
            after_cancel = read_state()
            ui_errors = {"console": session.console_errors, "page": session.page_errors, "failed": session.failed_requests, "http": session.http_errors}
        flow_ok = (
            1 == after_submit["order"]["id"]
            and after_submit["order"]["total"] == 240_000
            and after_submit["order"]["status"] == "pending"
            and after_submit["stock"] == 13
            and after_submit["events"] == ["created"]
            and after_cancel["order"]["status"] == "cancelled"
            and after_cancel["stock"] == 15
            and after_cancel["events"] == ["created", "cancelled"]
            and not any(ui_errors.values())
        )
        report["steps"]["browser_ui_to_database_flow"] = {
            "status": "passed" if flow_ok else "failed",
            "product_cards_rendered": cards,
            "ui": {"order_id_text": order_id_text, "total_text": total_text, "summary_text": summary_text, "status_before": status_before, "status_after_cancel": status_after, "cancel_note": cancel_note},
            "after_submit": after_submit,
            "after_cancel": after_cancel,
            "ui_errors": ui_errors,
            "screenshot": str(flow_shot.relative_to(ROOT)).replace("\\", "/"),
        }
        if not flow_ok:
            rc = 1

        # 4. Isolated TestDataManager lifecycle: real DB writes, verify through a new connection, guaranteed cleanup
        td_report: dict = {}
        try:
            with TestDataManager(work / "testdb", run_id="live-e2e-001", schema_sql=TESTDATA_SCHEMA) as db:
                customer_id = db.create("customers", {"name": "Ali", "email": "ali@example.test"})
                order_id = db.create("orders", {"customer_id": customer_id, "total": 500_000})
                verified, actual = db.verify_persisted("orders", order_id, {"total": 500_000})
                db.update("orders", order_id, {"total": 450_000})
                verified_update, actual_update = db.verify_persisted("orders", order_id, {"total": 450_000})
                td_report = {
                    "run_id": db.run_id,
                    "verified_after_insert": verified, "actual_after_insert": actual,
                    "verified_after_update": verified_update, "actual_after_update": actual_update,
                    "manifest_rows": len(json.loads(Path(db.manifest_path).read_text(encoding="utf-8"))["rows"]),
                    "db_path_before_cleanup": db.db_path.name, "db_path_after_cleanup": None,
                }
                raise RuntimeError("simulated test failure: cleanup must still run")
        except RuntimeError as exc:
            td_report["simulated_failure"] = str(exc)
        manifest_after = json.loads((work / "testdb" / "testdata-live-e2e-001.manifest.json").read_text(encoding="utf-8"))
        td_report["cleanup"] = manifest_after.get("cleanup", {})
        td_report["db_file_exists_after_cleanup"] = (work / "testdb" / "testdata-live-e2e-001.sqlite").exists()
        report["steps"]["test_data_manager"] = td_report
        if not (td_report.get("verified_after_insert") and td_report.get("verified_after_update") and not td_report["db_file_exists_after_cleanup"] and td_report["cleanup"].get("db_file_removed")):
            rc = 1

        # 5. Real API input-variation probes
        probe = ApiProbe()
        api_fields = [
            FieldSpec("customer_name", "string", min_length=2, max_length=80, unicode_ok=False),
            FieldSpec("phone", "string", format="phone", unicode_ok=False),
            FieldSpec("product_id", "integer", min=1),
            FieldSpec("quantity", "integer", min=1, max=10),
            FieldSpec("idempotency_key", "string", min_length=8, max_length=64, unicode_ok=False),
        ]
        api_evidence = probe.run_variations(base_url, "/api/orders", api_fields, timeout=10)
        api_failed = [{"name": e.name, "actual": e.actual} for e in api_evidence if e.status is not TestStatus.PASSED]
        report["steps"]["api_input_variations"] = {
            "endpoint": "POST /api/orders",
            "cases": len(api_evidence),
            "passed": len(api_evidence) - len(api_failed),
            "failed": api_failed,
            "sample_names": [e.name.split("api/orders ")[-1] for e in api_evidence[:12]],
            "valid_case_status": api_evidence[0].details.get("http_status"),
            "invalid_case_http_statuses": sorted({str(e.details.get("http_status")) for e in api_evidence if e.details.get("case_kind") != "valid"}),
        }
        if api_failed:
            rc = 1
        headers = probe.request("GET", base_url + "/").headers
        report["steps"]["security_headers"] = {k: headers.get(k) for k in ("Content-Security-Policy", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy")}

        # 6. Load test and measured capacity
        warm = probe.request("GET", base_url + "/api/products")
        load = LoadTester().run(base_url + "/api/products", concurrency=8, total_requests=80, timeout=10)
        capacity = CapacityPlanner().estimate(
            CapacityInputs(daily_active_users=5000, measured_rps=load.rps, measured_p95_ms=load.p95_ms, safety_margin=0.7, app_workers=4, db_max_connections=100)
        )
        report["steps"]["load_test"] = {
            "status": load.to_evidence().status.value, "url": load.url, "warmup_status": warm.status,
            "requests_completed": load.requests_completed, "duration_s": load.duration_s, "rps": load.rps,
            "p50_ms": load.p50_ms, "p95_ms": load.p95_ms, "p99_ms": load.p99_ms, "max_ms": load.max_ms,
            "status_counts": load.status_counts, "errors": load.errors,
            "note": "Loopback throughput on this machine for a stdlib demo server; not a production benchmark.",
            "capacity_from_measurement": {
                "confidence": capacity.confidence, "sustainable_rps": capacity.estimates["sustainable_rps"]["value"],
                "supported_dau_estimate": capacity.estimates.get("supported_dau_estimate", {}).get("value"),
                "validation_status": capacity.validation_status,
            },
        }

        # 7. neuroforge verify: real tests + real browser + static scan -> Quality Gate
        py = sys.executable
        verify_shots = work / "verify-shots"
        verification = nf.verify(
            test_command=[py, "-m", "pytest", "-v", "tests"],
            browser_url=base_url,
            screenshot_dir=str(verify_shots),
            static_scan=True,
            run_label="live-e2e-demo",
        )
        report["steps"]["verify_quality_gate"] = {
            "status": verification["status"],
            "gate": verification["gate"],
            "evidence_summary": [
                {"kind": e["kind"], "name": e["name"], "status": e["status"], "actual": e["actual"][:220]} for e in verification["evidence"]
            ],
            "findings": [{"title": f["title"], "severity": f["severity"], "category": f["category"], "file": f.get("file")} for f in verification["findings"] if f.get("severity") in {"critical", "high"} or f.get("category") == "accessibility"],
            "evidence_file": verification["evidence_file"],
        }
        if verification["status"] != "PASS":
            rc = 1

        # 8. Deterministic benchmark comparison (naive baseline vs NeuroForge)
        bench = nf.benchmark()
        report["steps"]["benchmark"] = {
            "methodology": bench["report"]["methodology"],
            "results": [
                {"case": r["case_id"], "config": r["config"], "metrics": {k: v for k, v in r["metrics"].items() if k in {"precision", "recall", "f1", "critical_requirement_recall"}}}
                for r in bench["report"]["results"]
            ],
        }

        # 9. Self-correction engine demonstration
        from neuroforge.agents.self_correct import SelfCorrectionEngine

        correction = SelfCorrectionEngine("fix stock race in demo store", max_attempts=3)
        d1 = correction.record_attempt(hypothesis="Browser caches old stock", action="add no-store header", outcome="test failed: stock still oversold")
        d2 = correction.record_attempt(hypothesis="Browser caches old stock", action="add no-store header", outcome="test failed again")
        d3 = correction.record_attempt(hypothesis="Read-modify-write races on stock", action="single atomic UPDATE with stock >= qty guard", outcome="concurrency test passed", succeeded=True)
        report["steps"]["self_correction"] = {"first": d1.to_dict(), "repeated_identical": d2.to_dict(), "resolved": d3.to_dict()}

        report["overall"] = "PASS" if rc == 0 else "FAIL"
        report["duration_ms"] = int((time.perf_counter() - started) * 1000)
        out_file = EVIDENCE_DIR / "live_verification.json"
        out_file.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        print(json.dumps({
            "overall": report["overall"],
            "plan_domains": report["steps"]["plan"]["domains"],
            "plan_discovered": report["steps"]["plan"]["discovered_essential_or_expected"],
            "browser_chromium": report["steps"]["browser_audit_chromium"]["status"],
            "browser_webkit": report["steps"]["browser_audits_other_engines"]["webkit"]["status"],
            "browser_firefox": report["steps"]["browser_audits_other_engines"]["firefox"]["status"],
            "browser_flow": report["steps"]["browser_ui_to_database_flow"]["status"],
            "api": f"{report['steps']['api_input_variations']['passed']}/{report['steps']['api_input_variations']['cases']}",
            "load_rps": report["steps"]["load_test"]["rps"],
            "gate": report["steps"]["verify_quality_gate"]["status"],
            "duration_ms": report["duration_ms"],
            "evidence": str(out_file),
        }, ensure_ascii=False))
    except (NeuroForgeError, OSError, ValueError, KeyError, RuntimeError) as exc:
        rc = 1
        report["error"] = f"{type(exc).__name__}: {exc}"
        print(json.dumps({"overall": "ERROR", "error": report["error"]}, ensure_ascii=False), file=sys.stderr)
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(work, ignore_errors=True)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
