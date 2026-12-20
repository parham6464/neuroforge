"""Business logic for the demo cafe store, backed by a real SQLite database.

The example deliberately contains transactional stock handling, idempotent
order creation and an append-only order event log so NeuroForge's browser,
API and database checks exercise meaningful behaviour.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    price INTEGER NOT NULL CHECK (price >= 0),
    stock INTEGER NOT NULL CHECK (stock >= 0)
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price INTEGER NOT NULL,
    total INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'cancelled')),
    idempotency_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS order_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_order_events_order ON order_events(order_id);
"""

SEED_PRODUCTS: list[tuple[str, str, int, int]] = [
    ("قهوه اسپرسو تک‌خاستگاه", "دانه‌های تازه‌رست برزیلی با نت‌های شکلات تلخ و فندق", 250_000, 12),
    ("قهوه ترک", "آسیاب ریز و مخصوص قهوه ترک، بسته ۲۵۰ گرمی", 180_000, 20),
    ("چای ماسالا", "چای سیاه با ادویه‌های هندی و شیر خشک", 120_000, 15),
    ("کیک هویج و گردو", "برش دست‌ساز با خامه پنیری و گردوی تازه", 95_000, 8),
]

_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_PHONE_RE = re.compile(r"^09\d{9}$")


class StoreError(Exception):
    status = 400
    code = "store_error"


class ValidationError(StoreError):
    status = 400
    code = "validation_error"


class NotFoundError(StoreError):
    status = 404
    code = "not_found"


class ForbiddenError(StoreError):
    status = 403
    code = "forbidden"


class ConflictError(StoreError):
    status = 409
    code = "conflict"


class InsufficientStock(StoreError):
    status = 409
    code = "insufficient_stock"


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def connect(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db(db_path: str | Path, *, seed: bool = True) -> None:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        if seed and conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.executemany(
                    "INSERT INTO products (name, description, price, stock) VALUES (?, ?, ?, ?)", SEED_PRODUCTS
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
    finally:
        conn.close()


def _product_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {"id": row["id"], "name": row["name"], "description": row["description"], "price": row["price"], "stock": row["stock"]}


def list_products(db_path: str | Path) -> list[dict[str, Any]]:
    conn = connect(db_path)
    try:
        return [_product_dict(row) for row in conn.execute("SELECT * FROM products ORDER BY id")]
    finally:
        conn.close()


def _fetch_order(conn: sqlite3.Connection, order_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise NotFoundError("سفارش پیدا نشد")
    events = [
        {"event_type": e["event_type"], "actor": e["actor"], "detail": e["detail"], "created_at": e["created_at"]}
        for e in conn.execute("SELECT event_type, actor, detail, created_at FROM order_events WHERE order_id = ? ORDER BY id", (order_id,))
    ]
    product = conn.execute("SELECT name FROM products WHERE id = ?", (row["product_id"],)).fetchone()
    return {
        "id": row["id"],
        "customer_name": row["customer_name"],
        "phone": row["phone"],
        "product_id": row["product_id"],
        "product_name": product["name"] if product else "",
        "quantity": row["quantity"],
        "unit_price": row["unit_price"],
        "total": row["total"],
        "status": row["status"],
        "created_at": row["created_at"],
        "events": events,
    }


def _clean_text(value: Any, field_fa: str) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field_fa} باید متن باشد")
    value = value.strip()
    if not (2 <= len(value) <= 80):
        raise ValidationError(f"{field_fa} باید بین ۲ تا ۸۰ نویسه باشد")
    if any(ord(ch) < 32 for ch in value):
        raise ValidationError(f"{field_fa} شامل نویسه غیرمجاز است")
    return value


def _positive_int(value: Any, field_fa: str, *, minimum: int = 1, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field_fa} باید عدد صحیح باشد")
    if value < minimum:
        raise ValidationError(f"{field_fa} باید حداقل {minimum} باشد")
    if maximum is not None and value > maximum:
        raise ValidationError(f"{field_fa} نباید بیشتر از {maximum} باشد")
    return value


def validate_order_input(*, customer_name: Any, phone: Any, product_id: Any, quantity: Any, idempotency_key: Any) -> dict[str, Any]:
    name = _clean_text(customer_name, "نام مشتری")
    if not isinstance(phone, str):
        raise ValidationError("شماره موبایل باید متن باشد")
    phone_digits = phone.strip().translate(_PERSIAN_DIGITS)
    if not _PHONE_RE.fullmatch(phone_digits):
        raise ValidationError("شماره موبایل باید با ۰۹ شروع شود و ۱۱ رقم باشد")
    pid = _positive_int(product_id, "شناسه محصول", minimum=1)
    qty = _positive_int(quantity, "تعداد", minimum=1, maximum=10)
    if not isinstance(idempotency_key, str) or not _IDEMPOTENCY_RE.fullmatch(idempotency_key):
        raise ValidationError("کلید یکتای سفارش معتبر نیست")
    return {"customer_name": name, "phone": phone_digits, "product_id": pid, "quantity": qty, "idempotency_key": idempotency_key}


def create_order(db_path: str | Path, *, customer_name: Any, phone: Any, product_id: Any, quantity: Any, idempotency_key: Any) -> tuple[dict[str, Any], bool]:
    """Create an order atomically; a replayed idempotency key returns the original order."""
    data = validate_order_input(
        customer_name=customer_name, phone=phone, product_id=product_id, quantity=quantity, idempotency_key=idempotency_key
    )
    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            existing = conn.execute("SELECT * FROM orders WHERE idempotency_key = ?", (data["idempotency_key"],)).fetchone()
            if existing is not None:
                same = (
                    existing["customer_name"] == data["customer_name"]
                    and existing["phone"] == data["phone"]
                    and existing["product_id"] == data["product_id"]
                    and existing["quantity"] == data["quantity"]
                )
                if not same:
                    raise ConflictError("این کلید قبلاً برای سفارش دیگری استفاده شده است")
                order = _fetch_order(conn, existing["id"])
                conn.execute("COMMIT")
                return order, False
            product = conn.execute("SELECT * FROM products WHERE id = ?", (data["product_id"],)).fetchone()
            if product is None:
                raise NotFoundError("محصول انتخاب‌شده وجود ندارد")
            if data["quantity"] > product["stock"]:
                raise InsufficientStock(f"از این محصول فقط {product['stock']} عدد باقی مانده است")
            now = _now()
            total = int(product["price"]) * data["quantity"]
            cursor = conn.execute(
                "INSERT INTO orders (customer_name, phone, product_id, quantity, unit_price, total, status, idempotency_key, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
                (data["customer_name"], data["phone"], data["product_id"], data["quantity"], product["price"], total, data["idempotency_key"], now),
            )
            order_id = int(cursor.lastrowid)
            updated = conn.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?", (data["quantity"], data["product_id"], data["quantity"])
            )
            if updated.rowcount != 1:
                raise InsufficientStock("موجودی هم‌زمان تغییر کرد؛ لطفاً دوباره تلاش کنید")
            conn.execute(
                "INSERT INTO order_events (order_id, event_type, actor, detail, created_at) VALUES (?, 'created', 'customer', ?, ?)",
                (order_id, f"quantity={data['quantity']}", now),
            )
            order = _fetch_order(conn, order_id)
            conn.execute("COMMIT")
            return order, True
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def get_order(db_path: str | Path, order_id: int, *, phone: str) -> dict[str, Any]:
    conn = connect(db_path)
    try:
        order = _fetch_order(conn, order_id)
        if order["phone"] != phone.strip().translate(_PERSIAN_DIGITS):
            raise ForbiddenError("این سفارش به این شماره موبایل تعلق ندارد")
        return order
    finally:
        conn.close()


def cancel_order(db_path: str | Path, order_id: int, *, phone: Any) -> tuple[dict[str, Any], bool]:
    if not isinstance(phone, str) or not _PHONE_RE.fullmatch(phone.strip().translate(_PERSIAN_DIGITS)):
        raise ValidationError("شماره موبایل معتبر نیست")
    phone_digits = phone.strip().translate(_PERSIAN_DIGITS)
    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            order = _fetch_order(conn, int(order_id))
            if order["phone"] != phone_digits:
                raise ForbiddenError("این سفارش به این شماره موبایل تعلق ندارد")
            if order["status"] == "cancelled":
                conn.execute("COMMIT")
                return order, False
            now = _now()
            conn.execute("UPDATE orders SET status = 'cancelled' WHERE id = ? AND status = 'pending'", (order["id"],))
            conn.execute("UPDATE products SET stock = stock + ? WHERE id = ?", (order["quantity"], order["product_id"]))
            conn.execute(
                "INSERT INTO order_events (order_id, event_type, actor, detail, created_at) VALUES (?, 'cancelled', 'customer', 'stock released', ?)",
                (order["id"], now),
            )
            updated = _fetch_order(conn, order["id"])
            conn.execute("COMMIT")
            return updated, True
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
