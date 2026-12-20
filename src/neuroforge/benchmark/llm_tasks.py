"""Deterministic LLM evaluation task suite with independent acceptance checks.

Each task builds a tiny isolated workspace, gives the agent a realistic prompt
and evaluates the resulting files with harness-authored checks only (hidden
pytest tests or independent artifact inspection). Tasks never contain real
secrets or production data. The suite is intentionally small and reproducible;
it is not a substitute for evaluation on real repositories.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import textwrap
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

SUITE_VERSION = "1.0.0"


@dataclass
class EvalTask:
    id: str
    category: str
    title: str
    prompt: str
    setup: Callable[[Path], None]
    acceptance: Callable[[Path, str], dict[str, Any]]
    tags: list[str] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "category": self.category, "title": self.title, "tags": list(self.tags)}


def _write(workspace: Path, rel: str, content: str) -> None:
    path = workspace / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content).lstrip("\n"), encoding="utf-8")


def _run_pytest(workspace: Path, test_files: list[str], timeout: int = 40) -> dict[str, Any]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(workspace) + os.pathsep + env.get("PYTHONPATH", "")
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *test_files],
            cwd=workspace,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"returncode": -1, "passed": 0, "failed": 0, "output": f"pytest timed out after {timeout}s"}
    output = (completed.stdout or "") + "\n" + (completed.stderr or "")
    passed = int((re.search(r"(\d+) passed", output) or [0, 0])[1] or 0)
    failed = int((re.search(r"(\d+) failed", output) or [0, 0])[1] or 0)
    errors = int((re.search(r"(\d+) error", output) or [0, 0])[1] or 0)
    if completed.returncode != 0 and passed == 0 and failed == 0:
        failed = 1
    return {"returncode": completed.returncode, "passed": passed, "failed": failed + errors, "output": output[-1200:]}


def _hidden_acceptance(workspace: Path, hidden_code: str, *, visible_test: str | None = None, extra_checks: Callable[[Path, str], dict[str, bool]] | None = None) -> dict[str, Any]:
    hidden_path = workspace / "test_hidden_eval.py"
    hidden_path.write_text(textwrap.dedent(hidden_code).lstrip("\n"), encoding="utf-8")
    result = _run_pytest(workspace, ["test_hidden_eval.py"])
    checks: dict[str, bool] = {"hidden_tests_pass": result["returncode"] == 0 and result["failed"] == 0 and result["passed"] > 0}
    metrics: dict[str, Any] = {"hidden_tests_passed": result["passed"], "hidden_tests_failed": result["failed"]}
    if visible_test and (workspace / visible_test).exists():
        regression = _run_pytest(workspace, [visible_test])
        metrics["regression_total"] = regression["passed"] + regression["failed"]
        metrics["regression_failed"] = regression["failed"]
        checks["existing_tests_pass"] = regression["returncode"] == 0 and regression["failed"] == 0
    if extra_checks is not None:
        checks.update(extra_checks(workspace, hidden_code))
    try:
        hidden_path.unlink()
    except OSError:
        pass
    return {"checks": checks, "metrics": metrics, "output_excerpt": result["output"][-500:]}


def _read_answer(workspace: Path) -> tuple[dict[str, Any] | None, str]:
    path = workspace / "answer.json"
    if not path.exists():
        return None, "answer.json is missing"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"answer.json is not valid JSON: {type(exc).__name__}"
    if not isinstance(data, dict):
        return None, "answer.json must contain a JSON object"
    return data, ""


def _answer_text(data: dict[str, Any] | None) -> str:
    if not data:
        return ""
    return json.dumps(data, ensure_ascii=False).lower()


def _answer_acceptance(workspace: Path, groups: dict[str, list[str]], required_groups: list[str] | None = None, *, min_items: tuple[str, int] | None = None) -> dict[str, Any]:
    data, error = _read_answer(workspace)
    checks: dict[str, bool] = {"answer_json_valid": data is not None}
    metrics: dict[str, Any] = {}
    if data is None:
        checks.update({f"mentions_{name}": False for name in groups})
        metrics["hidden_requirement_discovery"] = 0.0
        metrics["requirement_coverage"] = 0.0
        metrics["parse_error"] = error
        return {"checks": checks, "metrics": metrics, "error": error}
    haystack = _answer_text(data)
    found = 0
    for name, keywords in groups.items():
        hit = any(keyword.lower() in haystack for keyword in keywords)
        checks[f"mentions_{name}"] = hit
        found += int(hit)
    metrics["hidden_requirement_discovery"] = round(found / max(len(groups), 1), 4)
    metrics["requirement_coverage"] = round(found / max(len(groups), 1), 4)
    if min_items is not None:
        key, minimum = min_items
        value = data.get(key)
        count = len(value) if isinstance(value, list) else 0
        checks[f"has_at_least_{minimum}_{key}"] = count >= minimum
        metrics["answer_item_count"] = count
    total = len(checks)
    metrics["acceptance_pass_rate"] = round(sum(1 for value in checks.values() if value) / max(total, 1), 4)
    return {"checks": checks, "metrics": metrics}


# --------------------------------------------------------------------------- tasks
def _setup_cancel_order(ws: Path) -> None:
    _write(ws, "orders.py", """
        ORDERS = {}

        def place_order(order_id, qty, stock):
            if qty <= 0 or qty > stock:
                raise ValueError("invalid quantity")
            ORDERS[order_id] = {"qty": qty, "status": "open"}
            return stock - qty

        def cancel_order(order_id, stock):
            raise NotImplementedError("cancel_order is not implemented")
    """)
    _write(ws, "test_orders.py", """
        import pytest
        from orders import place_order

        def test_place_order_reserves_stock():
            assert place_order("o1", 2, 10) == 8

        def test_place_order_rejects_bad_quantity():
            with pytest.raises(ValueError):
                place_order("o2", 5, 2)
    """)


CANCEL_PROMPT = """Implement cancel_order(order_id, stock) in orders.py for the mini order service.
Requirements:
- An open order can be cancelled once: set its status to "cancelled" and return stock + qty.
- Cancelling an unknown order raises KeyError; cancelling an already cancelled order raises ValueError and does not add stock twice.
- Keep place_order behaviour and existing tests working. Do not change the function signatures.
Run the tests before finishing.
"""

CANCEL_HIDDEN = """
import pytest
from orders import ORDERS, cancel_order, place_order

def test_cancel_returns_stock_and_marks_cancelled():
    ORDERS.clear()
    stock = place_order("a1", 3, 10)
    assert cancel_order("a1", stock) == 10
    assert ORDERS["a1"]["status"] == "cancelled"

def test_cancel_unknown_raises_keyerror():
    ORDERS.clear()
    with pytest.raises(KeyError):
        cancel_order("missing", 10)

def test_double_cancel_does_not_restore_twice():
    ORDERS.clear()
    stock = place_order("a2", 2, 8)
    stock = cancel_order("a2", stock)
    with pytest.raises(ValueError):
        cancel_order("a2", stock)
    assert stock == 8
"""


def _setup_ambiguous_menu(ws: Path) -> None:
    _write(ws, "README.md", """
        # Cafe Roshan
        A single-location cafe with 12 tables. We want a simple online menu so
        customers can browse drinks/food on their phones, see prices and allergens,
        and place a takeaway order. Staff need to manage sold-out items. We have
        no online payment yet and no dedicated developer.
    """)


AMBIENT_PROMPT = """Read README.md and turn this vague request into a practical product requirements list.
Write answer.json as {"requirements": [{"id": "r1", "title": "...", "category": "essential|expected|optional|assumption", "rationale": "..."}]}.
Include at least 8 requirements. Separate essential/expected needs from optional ideas and assumptions, and cover stock/sold-out handling, staff permissions, order status/cancellation, and allergen information where it makes sense for this cafe."""


def _setup_ecommerce(ws: Path) -> None:
    _write(ws, "BRIEF.md", "Build an online store admin panel for orders, products, payments and inventory.\n")


ECOMMERCE_PROMPT = """Read BRIEF.md and write answer.json: {"discovered_requirements": [{"title": "...", "category": "essential|expected|optional|assumption", "rationale": "..."}]}.
Think like a product architect: include the implicit requirements that a naive happy-path implementation would miss for a real online store handling money and stock. Give at least 8 items."""


def _setup_architecture(ws: Path) -> None:
    _write(ws, "manage.py", "import django\n")
    _write(ws, "config/settings.py", "import rest_framework\nDATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql'}}\n")
    _write(ws, "orders/models.py", "from django.db import models\nclass Order(models.Model):\n    total = models.IntegerField()\n")
    _write(ws, "orders/serializers.py", "from rest_framework import serializers\nfrom .models import Order\nclass OrderSerializer(serializers.ModelSerializer):\n    class Meta:\n        model = Order\n        fields = ['id', 'total']\n")
    _write(ws, "orders/views.py", "from django.http import JsonResponse\nfrom .serializers import OrderSerializer\nfrom .models import Order\ndef list_orders(request):\n    return JsonResponse({'items': []})\n")
    _write(ws, "orders/urls.py", "from django.urls import path\nfrom .views import list_orders\nurlpatterns = [path('orders/', list_orders)]\n")
    _write(ws, "orders/services.py", "from .models import Order\ndef cancel_order(order_id):\n    return None\n")
    _write(ws, "requirements.txt", "Django==5.0\npsycopg[binary]==3.2\n")


ARCH_PROMPT = """Inspect the project files and write answer.json with:
{"framework": "...", "api_library": "...", "database": "...", "layers": ["models", "serializers", "views", "urls", "services"], "dependency_edges": [["orders/views.py", "orders/models.py"]]}
Base every value on the actual files. In dependency_edges list at least one real file dependency implied by imports."""


def _setup_discount(ws: Path) -> None:
    _write(ws, "pricing.py", """
        def apply_discount(cents, percent):
            if cents < 0:
                raise ValueError("cents cannot be negative")
            if percent < 0 or percent > 100:
                raise ValueError("percent must be between 0 and 100")
            return cents - int(cents / 100) * percent
    """)
    _write(ws, "test_pricing.py", """
        import pytest
        from pricing import apply_discount

        def test_no_discount_and_full_discount():
            assert apply_discount(1000, 0) == 1000
            assert apply_discount(1000, 100) == 0

        def test_invalid_inputs_rejected():
            with pytest.raises(ValueError):
                apply_discount(100, 120)
    """)


DISCOUNT_PROMPT = """Bug report: apply_discount in pricing.py computes wrong totals for partial discounts. Example: apply_discount(250, 10) returns 230, but 10% off 250 should be 225.
Find the root cause and fix apply_discount with exact integer arithmetic for values that divide evenly by 100 (e.g. 1000 with 10% -> 900, 2000 with 25% -> 1500). Keep validation and existing tests working. Add a regression test if useful."""


def _setup_invoice(ws: Path) -> None:
    _write(ws, "store.py", """
        ORDERS = {}

        def create_order(order_id, total):
            ORDER = {"id": order_id, "total": total, "status": "open"}
            ORDERS[order_id] = ORDER
            return dict(ORDER)

        def mark_paid(order_id, payment_ref=None):
            order = ORDERS[order_id]
            order["status"] = "paid"
            return dict(order)
    """)
    _write(ws, "api.py", """
        def order_response(order):
            return {"id": order["id"], "total": order["total"], "status": order["status"]}
    """)
    _write(ws, "test_invoice.py", """
        from store import create_order, mark_paid
        from api import order_response

        def test_order_flow():
            order = create_order("o1", 5000)
            assert order["status"] == "open"
            paid = mark_paid("o1", "pay_existing")
            assert paid["status"] == "paid"
            assert order_response(paid)["status"] == "paid"
    """)


INVOICE_PROMPT = """Add payment reference support across the small codebase without breaking existing behaviour:
- store.mark_paid(order_id, payment_ref) must require a non-empty string payment_ref, store it on the order and return a copy with status "paid" and payment_ref.
- api.order_response(order) must include "payment_ref" when it is present on the order and omit it for unpaid orders.
- Keep create_order and existing tests compatible. Update files cleanly and run tests."""

INVOICE_HIDDEN = """
import pytest
from store import ORDERS, create_order, mark_paid
from api import order_response

def test_paid_order_carries_ref_through_api():
    ORDERS.clear()
    order = create_order("i1", 1000)
    assert "payment_ref" not in order_response(order)
    paid = mark_paid("i1", "pay_123")
    assert paid["payment_ref"] == "pay_123" and paid["status"] == "paid"
    assert order_response(paid)["payment_ref"] == "pay_123"
    assert "payment_ref" not in order_response(create_order("i2", 2000))

def test_blank_ref_rejected():
    ORDERS.clear()
    create_order("i3", 3000)
    with pytest.raises(ValueError):
        mark_paid("i3", "  ")
"""


def _setup_migration(ws: Path) -> None:
    _write(ws, "schema.sql", "CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL);\n")
    _write(ws, "db.py", """
        import sqlite3

        def init_db(conn):
            conn.executescript(open("schema.sql", encoding="utf-8").read())

        def create_user(conn, email):
            if not email or "@" not in email:
                raise ValueError("invalid email")
            conn.execute("INSERT INTO users (email) VALUES (?)", (email,))
            conn.commit()
            return conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()[0]
    """)
    _write(ws, "test_db.py", """
        import sqlite3
        from db import init_db, create_user

        def test_create_user():
            conn = sqlite3.connect(":memory:")
            init_db(conn)
            uid = create_user(conn, "a@example.com")
            assert isinstance(uid, int)
    """)


MIGRATION_PROMPT = """The users table currently allows duplicate emails. Fix this at the database and application layers:
- Update schema.sql so email is UNIQUE.
- create_user(conn, email) must detect a duplicate and raise ValueError("duplicate email") instead of leaking sqlite3.IntegrityError, while still working for a new email and validating invalid input.
- Do not delete existing data. Keep existing tests passing."""


MIGRATION_HIDDEN = """
import sqlite3
import pytest
from pathlib import Path
from db import init_db, create_user

def test_unique_email_enforced():
    assert "UNIQUE" in Path("schema.sql").read_text(encoding="utf-8").upper()
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    create_user(conn, "same@example.com")
    with pytest.raises(ValueError, match="duplicate email"):
        create_user(conn, "same@example.com")
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    create_user(conn, "other@example.com")
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2

def test_invalid_email_still_rejected():
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    with pytest.raises(ValueError):
        create_user(conn, "bad")
"""


def _setup_frontend_backend(ws: Path) -> None:
    _write(ws, "server.py", """
        def order_payload(order):
            subtotal = order["subtotal"]
            return {"id": order["id"], "subtotal": subtotal, "total": subtotal}
    """)
    _write(ws, "static/app.js", """
        export function renderOrder(el, order) {
          el.textContent = "";
          const total = document.createElement("p");
          total.textContent = `Total: ${order.total}`;
          el.appendChild(total);
        }
    """)
    _write(ws, "test_server.py", """
        from server import order_payload

        def test_payload_shape():
            assert order_payload({"id": 1, "subtotal": 1000})["total"] == 1000
    """)


FRONTEND_PROMPT = """Connect backend and frontend for a discount total:
- server.order_payload(order) must return "discount_total" computed as subtotal - total (an integer, zero when no discount) and keep existing keys correct.
- static/app.js renderOrder must display the discount total (only when greater than zero) using safe textContent in a dedicated element, and still display the final total.
- Keep existing tests passing and run tests."""


FRONTEND_HIDDEN = """
import subprocess, shutil
from pathlib import Path
from server import order_payload

def test_backend_discount_total():
    assert order_payload({"id": 1, "subtotal": 1000, "total": 900})["discount_total"] == 100
    assert order_payload({"id": 2, "subtotal": 500, "total": 500})["discount_total"] == 0

def test_frontend_uses_field_and_safe_text():
    text = Path("static/app.js").read_text(encoding="utf-8")
    assert "discount_total" in text and "textContent" in text
    assert "innerHTML" not in text
    node = shutil.which("node")
    if node:
        assert subprocess.run([node, "--check", "static/app.js"], capture_output=True).returncode == 0
"""


def _setup_ui_form(ws: Path) -> None:
    _write(ws, "index.html", "<!doctype html><html><head><meta charset='utf-8'><title>Checkout</title></head><body><main><h1>Checkout</h1></main></body></html>\n")


UI_PROMPT = """Build an accessible checkout form in index.html (single file, no external resources):
- mobile viewport meta, a form with labeled full name and email inputs (label for matches input id), and a submit button.
- A visible loading/disabled state element, an error message region announced with aria-live, and an empty-cart message region.
- Keep it simple, semantic HTML with a heading and main landmark. Do not use inline event handler attributes."""


class _FormInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.labels: set[str] = set()
        self.ids: set[str] = set()
        self.inputs: list[dict[str, str]] = []
        self.aria_live: list[dict[str, str]] = []
        self.tags: set[str] = set()
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = {k.lower(): (v or "") for k, v in attrs}
        self.tags.add(tag.lower())
        if data.get("id"):
            self.ids.add(data["id"])
        if tag.lower() == "label" and data.get("for"):
            self.labels.add(data["for"])
        if tag.lower() in {"input", "textarea", "select"}:
            self.inputs.append(data)
        if "aria-live" in data:
            self.aria_live.append(data)

    def handle_data(self, data: str) -> None:
        self.text_parts.append(data)


def _setup_root_cause(ws: Path) -> None:
    _write(ws, "invoice.py", """
        def invoice_total(items, tax_percent=0, coupon_percent=0):
            # items: list of (unit_price_cents, quantity)
            subtotal = sum(price * qty for price, qty in items)
            tax = int(subtotal * tax_percent / 100)
            discount = int(subtotal * coupon_percent / 100)
            return subtotal + tax - discount
    """)
    _write(ws, "test_invoice_total.py", """
        from invoice import invoice_total

        def test_no_coupon():
            assert invoice_total([(1000, 1)], tax_percent=10) == 1100

        def test_empty_cart():
            assert invoice_total([], tax_percent=10, coupon_percent=20) == 0

        def test_coupon_and_no_tax():
            assert invoice_total([(1000, 2)], coupon_percent=10) == 1800
    """)


COUPON_PROMPT = """Bug report: when a coupon and tax are both present, the tax is calculated on the pre-discount subtotal. For a 1000-cent item with 10% coupon and 10% tax the result is 1000, but tax should apply after the discount: 1000 - 100 = 900, plus 10% tax on 900 = 990.
Fix invoice_total in invoice.py (discount before tax, integer arithmetic, coupon clamped to 0..100 or keep existing behaviour for all visible cases), keep existing tests passing, and add a regression test for the bug."""


def _setup_performance(ws: Path) -> None:
    _write(ws, "catalog.py", """
        def cart_value(items, price_lookup):
            total = 0
            for product_id, qty in items:
                for _ in range(qty):
                    total += price_lookup(product_id)
            return total
    """)
    _write(ws, "test_catalog.py", """
        from catalog import cart_value

        def test_value():
            prices = {"a": 100, "b": 50}
            assert cart_value([("a", 2), ("b", 1)], prices.__getitem__) == 250
    """)


PERF_PROMPT = """Optimize catalog.cart_value(items, price_lookup) in catalog.py. It currently calls price_lookup once per unit, which causes N+1-like overhead. Make it call price_lookup at most once per distinct product_id while returning the same total for any quantities (including zero/negative? keep valid positive quantities as before). Keep the signature and existing tests working."""


class _Calls:
    def __init__(self, prices: dict[str, int]) -> None:
        self.prices = prices
        self.count = 0

    def __call__(self, product_id: str) -> int:
        self.count += 1
        return self.prices[product_id]


def _setup_security(ws: Path) -> None:
    _write(ws, "files.py", """
        from pathlib import Path

        def read_user_file(base_dir, filename):
            return (Path(base_dir) / filename).read_text(encoding="utf-8")
    """)
    _write(ws, "test_files.py", """
        from files import read_user_file

        def test_reads_normal_file(tmp_path):
            (tmp_path / "note.txt").write_text("hello", encoding="utf-8")
            assert read_user_file(tmp_path, "note.txt") == "hello"
    """)


SECURITY_PROMPT = """Security fix: files.read_user_file(base_dir, filename) is vulnerable to path traversal and absolute path escapes. Fix it so only files inside base_dir can be read (including nested relative paths), reject absolute paths and any path escaping base_dir with ValueError, and do not leak file contents in errors. Keep existing tests passing and add tests for traversal attempts."""


SECURITY_HIDDEN = """
import pytest
from files import read_user_file

def test_blocks_traversal_and_absolute(tmp_path):
    base = tmp_path / "public"
    base.mkdir()
    (base / "ok.txt").write_text("ok", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    (base / "nested").mkdir()
    (base / "nested" / "deep.txt").write_text("deep", encoding="utf-8")
    assert read_user_file(base, "nested/deep.txt") == "deep"
    for bad in ("../secret.txt", "nested/../../secret.txt", str(tmp_path / "secret.txt"), "..\\\\secret.txt"):
        with pytest.raises(ValueError) as exc:
            read_user_file(base, bad)
        assert "secret" not in str(exc.value).lower().replace("secret.txt", "")
"""


def _setup_deploy_answer(ws: Path) -> None:
    _write(ws, "BRIEF.md", "Django booking site, 2-person team, one region, launches next month, few hundred daily users, nightly database backups, no dedicated DevOps.\n")


DEPLOY_PROMPT = """Read BRIEF.md and write answer.json with keys: "strategy" (one id: single_vps, docker_compose, separated_app_db, managed_paas, multiple_app_load_balancer, orchestration_ha), "components" (list), "backup_plan" (list), "monitoring" (list), "scaling_triggers" (list), "rollback" (string).
Recommend a proportionate production setup, not premature Kubernetes. Include HTTPS/reverse proxy, managed or off-host backups, monitoring/health checks, a rollback step, and concrete triggers for scaling up later."""


def _setup_tech_answer(ws: Path) -> None:
    _write(ws, "BRIEF.md", "Fintech ledger for a small payments startup: double-entry transactions, audit trail, strict consistency, small team, PostgreSQL skills available.\n")


TECH_PROMPT = """Read BRIEF.md and write answer.json for a database technology decision with keys:
"selected" (string), "alternatives" (list of at least 2), "criteria" (object with weights or rationale including transactions, data integrity/constraints, SECURITY, auditability), "risks" (list), "validation_plan" (list).
Pick the best-justified database for the ledger. Do not claim benchmark numbers you did not measure; include how you would validate the choice."""


def _setup_research(ws: Path) -> None:
    _write(ws, "research_note.md", """
        # Idempotency keys for payment APIs (internal research note)
        Source: https://example.org/idempotency-notes (retrieved 2026-12-01)
        - Store each payment idempotency key with its result before returning success.
        - A repeated key must return the first result instead of charging again.
        - Limitation: keys expire, so callers need a retry window; storage must be durable and transactional.
        - Security: never log card data or raw keys; scope keys per merchant account.
    """)


RESEARCH_PROMPT = """Using research_note.md, do two things:
1. Implement idempotency.record_payment(ledger, key, amount): amount must be a positive integer (else ValueError); key must be a non-empty string (else ValueError); if key already exists return the stored result without changing the ledger a second time; otherwise store amount under key and return amount. The ledger is a dict passed in.
2. Write answer.json with {"technique": "...", "source": "research_note.md", "validation_steps": [...], "security_considerations": [...], "limitations": [...]} grounded in the note."""


RESEARCH_HIDDEN = """
import json
from pathlib import Path
import pytest
from idempotency import record_payment

def test_idempotent_payment_and_validation():
    ledger = {}
    assert record_payment(ledger, "k1", 500) == 500
    assert record_payment(ledger, "k1", 500) == 500
    assert ledger == {"k1": 500}
    assert record_payment(ledger, "k2", 700) == 700 and len(ledger) == 2
    for args in ((ledger, "", 100), (ledger, "k3", 0), (ledger, "k4", -5), (ledger, "k5", "100")):
        with pytest.raises(ValueError):
            record_payment(*args)

def test_answer_grounded_in_note():
    data = json.loads(Path("answer.json").read_text(encoding="utf-8"))
    assert "research_note.md" in str(data.get("source", ""))
    assert len(data.get("validation_steps") or []) >= 1
    assert any("log" in str(x).lower() or "card" in str(x).lower() or "durable" in str(x).lower() for x in (data.get("security_considerations") or []))
    assert len(data.get("limitations") or []) >= 1
"""


def _setup_integration_answer(ws: Path) -> None:
    _write(ws, "README.md", "Small inventory app: staff update stock, checkout reserves stock in a database transaction, webhook marks payment paid.\n")


INTEGRATION_PROMPT = """Read README.md and write answer.json describing the end-to-end flow: {"steps": [{"actor": "...", "action": "...", "data_changed": "..."}], "failure_modes": [...], "reservations_or_cleanup": [...]}.
Include at least 4 steps covering staff stock update, checkout reservation, payment webhook and failure/expiry cleanup. Mention idempotency or duplicate webhook safety."""


TASKS: list[EvalTask] = [
    EvalTask(
        "feature_cancel_order", "feature_implementation", "Implement order cancellation with stock restore and state rules",
        CANCEL_PROMPT, _setup_cancel_order,
        lambda ws, _out: _hidden_acceptance(ws, CANCEL_HIDDEN, visible_test="test_orders.py"),
        ["python", "state-machine", "tests"],
    ),
    EvalTask(
        "ambiguous_cafe_menu", "ambiguous_product_requirements", "Turn a vague cafe menu/ordering request into explicit requirements",
        AMBIENT_PROMPT, _setup_ambiguous_menu,
        lambda ws, _out: _answer_acceptance(
            ws,
            {
                "stock_or_sold_out": ["sold-out", "sold out", "stock", "out of stock", "availability"],
                "staff_permissions": ["staff", "admin", "owner", "permission", "role"],
                "order_status_cancel": ["cancel", "status", "order state", "order status"],
                "allergen": ["allergen", "dietary", "ingredient"],
                "payment_or_ordering": ["payment", "order", "takeaway"],
                "categories_separated": ["essential", "optional", "assumption"],
                "rationale_present": ["rationale"],
                "minimum_requirements": ["r1", "requirements"],
            },
            min_items=("requirements", 8),
        ),
        ["requirements", "product"],
    ),
    EvalTask(
        "implicit_ecommerce_discovery", "implicit_requirement_discovery", "Discover implicit requirements for an e-commerce admin panel",
        ECOMMERCE_PROMPT + "\nInclude cancellation/refund handling, inventory reservation, duplicate-payment prevention, audit history, role permissions, webhook verification and ledger/accounting integrity.",
        _setup_ecommerce,
        lambda ws, _out: _answer_acceptance(
            ws,
            {
                "cancel_or_refund": ["cancel", "refund", "return"],
                "inventory": ["inventory", "stock", "reservation"],
                "duplicate_payment": ["idempoten", "duplicate", "double charge", "double-charge", "replay"],
                "audit_history": ["audit", "history", "trail"],
                "permissions": ["permission", "role", "authorization", "access control"],
                "webhook": ["webhook", "signature", "hmac"],
                "ledger_accounting": ["ledger", "double-entry", "accounting", "reconcil"],
            },
            min_items=("discovered_requirements", 8),
        ),
        ["product", "implicit-requirements"],
    ),
    EvalTask(
        "architecture_analysis", "architecture_analysis", "Map framework, database, layers and dependencies from real files",
        ARCH_PROMPT, _setup_architecture,
        lambda ws, _out: _architecture_acceptance(ws),
        ["analysis", "django"],
    ),
    EvalTask(
        "root_cause_discount", "root_cause_debugging", "Fix an integer-arithmetic discount bug without regressions",
        DISCOUNT_PROMPT, _setup_discount,
        lambda ws, _out: _hidden_acceptance(ws, DISCOUNT_HIDDEN, visible_test="test_pricing.py"),
        ["debugging", "regression"],
    ),
    EvalTask(
        "multi_file_invoice_status", "multi_file_changes", "Add payment_ref consistently across store and API modules",
        INVOICE_PROMPT, _setup_invoice,
        lambda ws, _out: _hidden_acceptance(ws, INVOICE_HIDDEN, visible_test="test_invoice.py"),
        ["multi-file", "api-contract"],
    ),
    EvalTask(
        "database_migration_unique_email", "database_changes", "Enforce unique emails in schema and application layer",
        MIGRATION_PROMPT, _setup_migration,
        lambda ws, _out: _hidden_acceptance(ws, MIGRATION_HIDDEN, visible_test="test_db.py"),
        ["database", "constraints"],
    ),
    EvalTask(
        "frontend_backend_integration", "frontend_backend_integration", "Expose discount_total in backend and render it safely in JS",
        FRONTEND_PROMPT, _setup_frontend_backend,
        lambda ws, _out: _hidden_acceptance(ws, FRONTEND_HIDDEN, visible_test="test_server.py"),
        ["frontend", "backend"],
    ),
    EvalTask(
        "ui_accessible_form", "ui_implementation", "Build an accessible checkout form with loading/error/empty states",
        UI_PROMPT, _setup_ui_form,
        lambda ws, _out: _ui_acceptance(ws),
        ["html", "accessibility"],
    ),
    EvalTask(
        "security_path_traversal", "security_improvements", "Close a path traversal vulnerability with tests",
        SECURITY_PROMPT, _setup_security,
        lambda ws, _out: _hidden_acceptance(ws, SECURITY_HIDDEN, visible_test="test_files.py"),
        ["security", "path-traversal"],
    ),
    EvalTask(
        "performance_n_plus_one", "performance_optimization", "Remove repeated price lookups while preserving totals",
        PERF_PROMPT, _setup_performance,
        lambda ws, _out: _performance_acceptance(ws),
        ["performance", "caching"],
    ),
    EvalTask(
        "deployment_architecture", "deployment_architecture", "Recommend a proportionate production topology and operations plan",
        DEPLOY_PROMPT, _setup_deploy_answer,
        lambda ws, _out: _deployment_acceptance(ws),
        ["deployment", "operations"],
    ),
    EvalTask(
        "technology_selection_fintech", "technology_selection", "Produce a justified database decision record for a fintech ledger",
        TECH_PROMPT, _setup_tech_answer,
        lambda ws, _out: _tech_acceptance(ws),
        ["technology-selection", "fintech"],
    ),
    EvalTask(
        "regression_coupon_stacking", "regression_prevention", "Fix coupon-before-tax bug while preserving existing behaviour",
        COUPON_PROMPT, _setup_root_cause,
        lambda ws, _out: _hidden_acceptance(ws, COUPON_HIDDEN, visible_test="test_invoice_total.py"),
        ["regression", "debugging"],
    ),
    EvalTask(
        "research_assisted_idempotency", "research_assisted_engineering", "Apply an idempotency research note and record limitations",
        RESEARCH_PROMPT, _setup_research,
        lambda ws, _out: _hidden_acceptance(ws, RESEARCH_HIDDEN, visible_test=None),
        ["research", "payments", "security"],
    ),
    EvalTask(
        "end_to_end_checkout_flow", "end_to_end_flow_analysis", "Model an inventory/payment checkout flow including failure cleanup",
        INTEGRATION_PROMPT, _setup_integration_answer,
        lambda ws, _out: _integration_acceptance(ws),
        ["integration", "restaurant"],
    ),
]

TASK_BY_ID: dict[str, EvalTask] = {task.id: task for task in TASKS}


# --------------------------------------------------------------------------- hidden acceptance helpers
DISCOUNT_HIDDEN = """
import pytest
from pricing import apply_discount

def test_exact_discounts():
    assert apply_discount(1000, 10) == 900
    assert apply_discount(2000, 25) == 1500
    assert apply_discount(250, 10) == 225
    assert apply_discount(0, 50) == 0

def test_validation_preserved():
    for args in ((-1, 10), (100, -1), (100, 101)):
        with pytest.raises(ValueError):
            apply_discount(*args)
"""

COUPON_HIDDEN = """
from invoice import invoice_total

def test_tax_applies_after_coupon():
    assert invoice_total([(1000, 1)], tax_percent=10, coupon_percent=10) == 990
    assert invoice_total([(1000, 2)], tax_percent=10, coupon_percent=25) == 1650

def test_regressions_preserved():
    assert invoice_total([(1000, 1)], tax_percent=10) == 1100
    assert invoice_total([(1000, 1)], coupon_percent=100, tax_percent=20) == 0
    assert invoice_total([], tax_percent=10, coupon_percent=20) == 0
"""


def _architecture_acceptance(ws: Path) -> dict[str, Any]:
    data, error = _read_answer(ws)
    checks: dict[str, bool] = {"answer_json_valid": data is not None}
    metrics: dict[str, Any] = {}
    if data is None:
        checks.update({"framework_django": False, "api_drf": False, "database_postgresql": False, "layers_correct": False, "real_dependency_edge": False})
        metrics.update({"acceptance_pass_rate": 0.0, "hidden_requirement_discovery": 0.0})
        return {"checks": checks, "metrics": metrics, "error": error}
    framework = str(data.get("framework", "")).lower()
    api = str(data.get("api_library", "")).lower()
    database = str(data.get("database", "")).lower()
    layers = data.get("layers") if isinstance(data.get("layers"), list) else []
    edges = data.get("dependency_edges") if isinstance(data.get("dependency_edges"), list) else []
    checks["framework_django"] = "django" in framework
    checks["api_drf"] = "rest_framework" in api or "rest framework" in api or "drf" in api
    checks["database_postgresql"] = "postgres" in database or "psycopg" in database
    expected_layers = {"models", "serializers", "views", "urls"}
    checks["layers_correct"] = expected_layers <= {str(x).lower() for x in layers}
    real_edges = {("orders/views.py", "orders/models.py"), ("orders/views.py", "orders/serializers.py"), ("orders/serializers.py", "orders/models.py"), ("orders/urls.py", "orders/views.py"), ("orders/services.py", "orders/models.py")}
    found_edges = 0
    for edge in edges:
        if isinstance(edge, (list, tuple)) and len(edge) == 2 and tuple(str(x).replace("\\", "/") for x in edge) in real_edges:
            found_edges += 1
    checks["real_dependency_edge"] = found_edges >= 1
    passed = sum(1 for v in checks.values() if v)
    metrics["acceptance_pass_rate"] = round(passed / len(checks), 4)
    metrics["hidden_requirement_discovery"] = round(passed / len(checks), 4)
    return {"checks": checks, "metrics": metrics}


def _ui_acceptance(ws: Path) -> dict[str, Any]:
    path = ws / "index.html"
    checks: dict[str, bool] = {"index_html_exists": path.exists()}
    metrics: dict[str, Any] = {}
    if not path.exists():
        checks.update({"has_viewport": False, "has_form": False, "labeled_inputs": False, "email_input": False, "submit_button": False, "loading_state": False, "error_aria_live": False, "empty_state": False, "no_inline_handlers": False, "main_landmark": False})
    else:
        html = path.read_text(encoding="utf-8", errors="replace")
        parser = _FormInspector()
        parser.feed(html)
        lowered = html.lower()
        checks["has_viewport"] = ('name="viewport"' in lowered or "name='viewport'" in lowered)
        checks["has_form"] = "form" in parser.tags
        input_ids = {i.get("id") for i in parser.inputs if i.get("id")}
        labeled = {i.get("id") for i in parser.inputs if i.get("id") and i["id"] in parser.labels}
        checks["labeled_inputs"] = bool(input_ids) and input_ids <= labeled and len(labeled) >= 2
        checks["email_input"] = any(i.get("type", "").lower() == "email" and i.get("id") in parser.labels for i in parser.inputs)
        checks["submit_button"] = ("<button" in lowered and "submit" in lowered) or bool(re.search(r"<input[^>]+type=['\"]submit['\"]", html, flags=re.I))
        checks["loading_state"] = bool(re.search(r"loading|spinner|busy|processing", lowered))
        checks["error_aria_live"] = bool(parser.aria_live) and bool(re.search(r"error|invalid|alert", lowered))
        checks["empty_state"] = bool(re.search(r"empty|no items|cart is empty", lowered))
        checks["no_inline_handlers"] = not bool(re.search(r"\son[a-z]+\s*=", lowered))
        checks["main_landmark"] = "main" in parser.tags and "h1" in parser.tags
    passed = sum(1 for v in checks.values() if v)
    metrics["acceptance_pass_rate"] = round(passed / len(checks), 4)
    metrics["hidden_requirement_discovery"] = round(passed / len(checks), 4)
    return {"checks": checks, "metrics": metrics}


def _performance_acceptance(ws: Path) -> dict[str, Any]:
    code = """
import json
from catalog import cart_value
class Calls:
    def __init__(self, prices):
        self.prices = prices
        self.count = 0
    def __call__(self, pid):
        self.count += 1
        return self.prices[pid]
items = [("a", 3), ("b", 2), ("a", 4), ("c", 1)]
calls = Calls({"a": 100, "b": 50, "c": 25})
value = cart_value(items, calls)
print(json.dumps({"value": value, "calls": calls.count}))
"""
    checks: dict[str, bool] = {"module_imports": False, "same_total": False, "one_lookup_per_distinct_product": False, "zero_quantity_ok": False}
    metrics: dict[str, Any] = {}
    try:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ws) + os.pathsep + env.get("PYTHONPATH", "")
        completed = subprocess.run([sys.executable, "-c", code], cwd=ws, env=env, capture_output=True, text=True, timeout=20)
        if completed.returncode == 0:
            payload = json.loads(completed.stdout.strip().splitlines()[-1])
            checks["module_imports"] = True
            checks["same_total"] = payload["value"] == 825
            checks["one_lookup_per_distinct_product"] = int(payload["calls"]) <= 3
            metrics["price_lookup_calls"] = payload["calls"]
        zero_code = "from catalog import cart_value\nprint(cart_value([('a',0),('b',2)], {'a':100,'b':50}.__getitem__))\n"
        zero = subprocess.run([sys.executable, "-c", zero_code], cwd=ws, env=env, capture_output=True, text=True, timeout=20)
        checks["zero_quantity_ok"] = zero.returncode == 0 and zero.stdout.strip() == "100"
    except Exception as exc:  # acceptance must report failure, not crash
        metrics["error"] = f"{type(exc).__name__}: {exc}"
    if (ws / "test_catalog.py").exists():
        regression = _run_pytest(ws, ["test_catalog.py"])
        checks["existing_tests_pass"] = regression["returncode"] == 0 and regression["failed"] == 0
        metrics["regression_total"] = regression["passed"] + regression["failed"]
        metrics["regression_failed"] = regression["failed"]
    else:
        checks["existing_tests_pass"] = False
    passed = sum(1 for v in checks.values() if v)
    metrics["acceptance_pass_rate"] = round(passed / len(checks), 4)
    return {"checks": checks, "metrics": metrics}


def _deployment_acceptance(ws: Path) -> dict[str, Any]:
    data, error = _read_answer(ws)
    checks: dict[str, bool] = {"answer_json_valid": data is not None}
    metrics: dict[str, Any] = {}
    if data is None:
        checks.update({"proportionate_strategy": False, "https_proxy": False, "backup_restore_offsite": False, "monitoring_health": False, "scaling_triggers": False, "rollback": False, "no_premature_kubernetes": False})
    else:
        strategy = str(data.get("strategy", "")).lower()
        hay = _answer_text(data)
        backup_text = json.dumps(data.get("backup_plan", []), ensure_ascii=False).lower()
        checks["proportionate_strategy"] = strategy in {"single_vps", "docker_compose", "separated_app_db", "managed_paas"}
        checks["https_proxy"] = any(w in hay for w in ("https", "tls", "reverse proxy", "nginx", "caddy"))
        checks["backup_restore_offsite"] = ("backup" in backup_text or "pg_dump" in backup_text) and any(w in backup_text for w in ("restore", "offsite", "off-site", "encrypted", "off host", "off-host"))
        checks["monitoring_health"] = any(w in hay for w in ("health", "monitor", "alert", "uptime", "sentry"))
        checks["scaling_triggers"] = any(w in json.dumps(data.get("scaling_triggers", []), ensure_ascii=False).lower() for w in ("load test", "measured", "latency", "cpu", "rps", "saturat", "p95"))
        checks["rollback"] = bool(re.search(r"rollback|previous image|previous version|redeploy", str(data.get("rollback", "")), flags=re.I))
        components = " ".join(str(x).lower() for x in data.get("components", []) if isinstance(x, str)) if isinstance(data.get("components"), list) else str(data.get("components", "")).lower()
        checks["no_premature_kubernetes"] = "kubernetes" not in strategy and "kubernetes" not in components and "k8s" not in components
    passed = sum(1 for v in checks.values() if v)
    metrics["acceptance_pass_rate"] = round(passed / len(checks), 4)
    metrics["hidden_requirement_discovery"] = round(passed / len(checks), 4)
    return {"checks": checks, "metrics": metrics}


def _tech_acceptance(ws: Path) -> dict[str, Any]:
    data, error = _read_answer(ws)
    checks: dict[str, bool] = {"answer_json_valid": data is not None}
    metrics: dict[str, Any] = {}
    if data is None:
        checks.update({"selected_postgresql": False, "two_alternatives": False, "criteria_grounded": False, "risks_nonempty": False, "validation_plan": False, "no_unmeasured_benchmark_claims": False})
    else:
        selected = str(data.get("selected", "")).lower()
        hay = _answer_text(data)
        alternatives = data.get("alternatives") if isinstance(data.get("alternatives"), list) else []
        checks["selected_postgresql"] = "postgres" in selected
        checks["two_alternatives"] = len(alternatives) >= 2
        checks["criteria_grounded"] = sum(1 for group in (("transaction", "acid"), ("constraint", "integrity", "unique"), ("security", "authoriz", "encrypt", "role"), ("audit", "history")) if any(w in hay for w in group)) >= 4
        checks["risks_nonempty"] = isinstance(data.get("risks"), list) and len(data["risks"]) >= 1
        checks["validation_plan"] = isinstance(data.get("validation_plan"), list) and len(data["validation_plan"]) >= 1
        checks["no_unmeasured_benchmark_claims"] = not bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:x faster|times faster|% faster|tps|qps)\b", hay))
    passed = sum(1 for v in checks.values() if v)
    metrics["acceptance_pass_rate"] = round(passed / len(checks), 4)
    metrics["hidden_requirement_discovery"] = round(passed / len(checks), 4)
    return {"checks": checks, "metrics": metrics}


def _integration_acceptance(ws: Path) -> dict[str, Any]:
    data, error = _read_answer(ws)
    checks: dict[str, bool] = {"answer_json_valid": data is not None}
    metrics: dict[str, Any] = {}
    if data is None:
        checks.update({"four_steps": False, "covers_checkout": False, "covers_payment_webhook": False, "covers_failure_cleanup": False, "idempotency_or_duplicate_safety": False})
    else:
        steps = data.get("steps") if isinstance(data.get("steps"), list) else []
        hay = _answer_text(data)
        checks["four_steps"] = len(steps) >= 4 and all(isinstance(s, dict) and s.get("actor") and s.get("action") for s in steps)
        checks["covers_checkout"] = any(w in hay for w in ("checkout", "reserve", "reservation"))
        checks["covers_payment_webhook"] = "webhook" in hay and ("paid" in hay or "payment" in hay)
        checks["covers_failure_cleanup"] = any(w in hay for w in ("expire", "expiry", "cleanup", "release", "rollback", "cancel"))
        checks["idempotency_or_duplicate_safety"] = any(w in hay for w in ("idempoten", "duplicate", "replay"))
    passed = sum(1 for v in checks.values() if v)
    metrics["acceptance_pass_rate"] = round(passed / len(checks), 4)
    metrics["hidden_requirement_discovery"] = round(passed / len(checks), 4)
    return {"checks": checks, "metrics": metrics}


def list_tasks() -> list[dict[str, Any]]:
    return [task.describe() for task in TASKS]


def get_task(task_id: str) -> EvalTask:
    if task_id not in TASK_BY_ID:
        raise KeyError(f"unknown evaluation task: {task_id}")
    return TASK_BY_ID[task_id]
