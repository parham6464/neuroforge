"""HTTP-level tests for the demo store server (real socket, real SQLite)."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from examples.demo_store.server import serve_in_thread


@pytest.fixture()
def live_server(tmp_path: Path):
    server, _thread, base_url = serve_in_thread(tmp_path / "http.sqlite")
    try:
        yield base_url
    finally:
        server.shutdown()
        server.server_close()


def _call(url: str, method: str = "GET", payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_health_products_and_html_have_security_headers(live_server: str) -> None:
    request = urllib.request.Request(live_server + "/healthz")
    with urllib.request.urlopen(request, timeout=10) as response:
        assert response.status == 200
        assert json.loads(response.read())["status"] == "ok"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    status, body = _call(live_server + "/api/products")
    assert status == 200 and len(body["products"]) == 4
    with urllib.request.urlopen(live_server + "/", timeout=10) as response:
        html = response.read().decode("utf-8")
        assert 'dir="rtl"' in html and "/static/app.js" in html


def test_create_replay_and_cancel_over_http(live_server: str) -> None:
    payload = {"customer_name": "علی رضایی", "phone": "09121112233", "product_id": 3, "quantity": 1, "idempotency_key": "key-http-000001"}
    status, body = _call(live_server + "/api/orders", "POST", payload)
    assert status == 201 and body["created"] is True
    order_id = body["order"]["id"]
    replay_status, replay = _call(live_server + "/api/orders", "POST", payload)
    assert replay_status == 200 and replay["order"]["id"] == order_id and replay["created"] is False
    lookup_status, looked_up = _call(f"{live_server}/api/orders/{order_id}?phone=09121112233")
    assert lookup_status == 200 and looked_up["order"]["total"] == 120_000
    wrong_phone_status, _ = _call(f"{live_server}/api/orders/{order_id}?phone=09999999999")
    assert wrong_phone_status == 403
    cancel_status, cancelled = _call(f"{live_server}/api/orders/{order_id}/cancel", "POST", {"phone": "09121112233"})
    assert cancel_status == 200 and cancelled["order"]["status"] == "cancelled" and cancelled["changed"] is True


def test_invalid_payloads_are_rejected_without_server_errors(live_server: str) -> None:
    bad_payloads = [
        {},
        {"customer_name": "علی", "phone": "123", "product_id": 1, "quantity": 1, "idempotency_key": "key-http-000002"},
        {"customer_name": "علی", "phone": "09121112233", "product_id": 999, "quantity": 1, "idempotency_key": "key-http-000003"},
        {"customer_name": "علی", "phone": "09121112233", "product_id": 1, "quantity": 99, "idempotency_key": "key-http-000004"},
        {"customer_name": "علی", "phone": "09121112233", "product_id": "1", "quantity": 1, "idempotency_key": "key-http-000005"},
    ]
    for payload in bad_payloads:
        status, body = _call(live_server + "/api/orders", "POST", payload)
        assert 400 <= status < 500, (payload, status, body)
        assert "error" in body
