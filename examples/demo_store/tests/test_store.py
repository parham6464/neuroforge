"""Business-logic tests for the demo cafe store (real SQLite files)."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from examples.demo_store import store_service as svc


@pytest.fixture()
def db(tmp_path: Path) -> str:
    path = tmp_path / "store.sqlite"
    svc.init_db(path)
    return str(path)


def _order(db: str, key: str = "key-00000001", **overrides):
    payload = {"customer_name": "سارا محمدی", "phone": "09123456789", "product_id": 1, "quantity": 2, "idempotency_key": key}
    payload.update(overrides)
    return svc.create_order(db, **payload)


def test_seed_products_are_available(db: str) -> None:
    products = svc.list_products(db)
    assert len(products) == 4
    assert all(p["stock"] > 0 for p in products)


def test_create_order_persists_and_decrements_stock(db: str) -> None:
    before = {p["id"]: p["stock"] for p in svc.list_products(db)}
    order, created = _order(db)
    assert created is True
    assert order["status"] == "pending"
    assert order["total"] == order["unit_price"] * 2
    assert order["product_name"] == "قهوه اسپرسو تک‌خاستگاه"
    assert [e["event_type"] for e in order["events"]] == ["created"]
    after = {p["id"]: p["stock"] for p in svc.list_products(db)}
    assert after[1] == before[1] - 2
    assert svc.get_order(db, order["id"], phone="09123456789")["id"] == order["id"]


def test_idempotent_replay_returns_same_order_without_second_deduction(db: str) -> None:
    stock_before = svc.list_products(db)[0]["stock"]
    first, created_first = _order(db, key="key-replay-001")
    second, created_second = _order(db, key="key-replay-001")
    assert (created_first, created_second) == (True, False)
    assert first["id"] == second["id"]
    assert svc.list_products(db)[0]["stock"] == stock_before - 2


def test_same_key_with_different_payload_is_a_conflict(db: str) -> None:
    _order(db, key="key-conflict-01")
    with pytest.raises(svc.ConflictError):
        _order(db, key="key-conflict-01", quantity=1)


def test_insufficient_stock_leaves_no_partial_order(db: str) -> None:
    stock_before = svc.list_products(db)[3]["stock"]
    with pytest.raises(svc.InsufficientStock):
        _order(db, key="key-too-many-01", product_id=4, quantity=10)
    conn = svc.connect(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0
        assert conn.execute("SELECT stock FROM products WHERE id = 4").fetchone()[0] == stock_before
    finally:
        conn.close()


@pytest.mark.parametrize(
    "overrides",
    [
        {"phone": "12345"},
        {"phone": "0912345678"},
        {"customer_name": "x"},
        {"customer_name": "x" * 81},
        {"product_id": 0},
        {"product_id": True},
        {"quantity": 0},
        {"quantity": 11},
        {"quantity": "2"},
        {"idempotency_key": "short"},
        {"idempotency_key": "bad key with spaces"},
    ],
)
def test_invalid_input_is_rejected_before_writing(db: str, overrides: dict) -> None:
    with pytest.raises(svc.ValidationError):
        _order(db, key="key-invalid-001", **overrides)
    conn = svc.connect(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0
    finally:
        conn.close()


def test_persian_digits_in_phone_are_accepted(db: str) -> None:
    order, _ = _order(db, key="key-persian-01", phone="۰۹۱۲۳۴۵۶۷۸۹")
    assert order["phone"] == "09123456789"
    assert svc.get_order(db, order["id"], phone="۰۹۱۲۳۴۵۶۷۸۹")["id"] == order["id"]


def test_concurrent_orders_never_oversell(db: str) -> None:
    conn = svc.connect(db)
    try:
        conn.execute("UPDATE products SET stock = 1 WHERE id = 2")
    finally:
        conn.close()
    outcomes: list[str] = []
    lock = threading.Lock()
    barrier = threading.Barrier(5)

    def worker(index: int) -> None:
        barrier.wait()
        try:
            _order(db, key=f"key-concurrent-{index}", product_id=2, quantity=1)
            result = "ok"
        except svc.InsufficientStock:
            result = "sold_out"
        with lock:
            outcomes.append(result)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("ok") == 1
    assert outcomes.count("sold_out") == 4
    conn = svc.connect(db)
    try:
        assert conn.execute("SELECT stock FROM products WHERE id = 2").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 1
    finally:
        conn.close()


def test_cancel_restores_stock_and_is_idempotent(db: str) -> None:
    stock_before = svc.list_products(db)[0]["stock"]
    order, _ = _order(db, key="key-cancel-0001")
    cancelled, changed = svc.cancel_order(db, order["id"], phone="09123456789")
    assert changed is True
    assert cancelled["status"] == "cancelled"
    assert [e["event_type"] for e in cancelled["events"]] == ["created", "cancelled"]
    assert svc.list_products(db)[0]["stock"] == stock_before
    again, changed_again = svc.cancel_order(db, order["id"], phone="09123456789")
    assert changed_again is False
    assert again["status"] == "cancelled"
    assert svc.list_products(db)[0]["stock"] == stock_before
    assert [e["event_type"] for e in again["events"]] == ["created", "cancelled"]


def test_order_lookup_and_cancel_require_matching_phone(db: str) -> None:
    order, _ = _order(db, key="key-owner-00001")
    with pytest.raises(svc.ForbiddenError):
        svc.get_order(db, order["id"], phone="09999999999")
    with pytest.raises(svc.ForbiddenError):
        svc.cancel_order(db, order["id"], phone="09999999999")
    assert svc.get_order(db, order["id"], phone="09123456789")["status"] == "pending"
