"""LLM evaluation harness tests: task suite, independent acceptance, scripted and real command runners."""

from __future__ import annotations

import json
import os
import shutil
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from neuroforge.benchmark.llm_harness import (
    AgentRunOutput,
    CallableRunner,
    EvalConfig,
    EvalSuiteRunner,
    evaluate,
    get_task,
    list_tasks,
    load_eval_configs,
    scrub_secrets,
)
from neuroforge.benchmark.llm_tasks import TASKS, TASK_BY_ID

REQUIRED_CATEGORIES = {
    "feature_implementation", "ambiguous_product_requirements", "implicit_requirement_discovery", "architecture_analysis",
    "root_cause_debugging", "multi_file_changes", "database_changes", "frontend_backend_integration", "ui_implementation",
    "security_improvements", "performance_optimization", "deployment_architecture", "technology_selection",
    "regression_prevention", "research_assisted_engineering",
}


def _w(ws: Path, rel: str, content: str) -> None:
    path = ws / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content).lstrip("\n"), encoding="utf-8")


def _apply_oracle(task_id: str, ws: Path) -> None:
    if task_id == "feature_cancel_order":
        _w(ws, "orders.py", """
            ORDERS = {}

            def place_order(order_id, qty, stock):
                if qty <= 0 or qty > stock:
                    raise ValueError("invalid quantity")
                ORDERS[order_id] = {"qty": qty, "status": "open"}
                return stock - qty

            def cancel_order(order_id, stock):
                if order_id not in ORDERS:
                    raise KeyError(order_id)
                order = ORDERS[order_id]
                if order["status"] == "cancelled":
                    raise ValueError("order already cancelled")
                order["status"] = "cancelled"
                return stock + order["qty"]
        """)
    elif task_id == "root_cause_discount":
        _w(ws, "pricing.py", """
            def apply_discount(cents, percent):
                if cents < 0:
                    raise ValueError("cents cannot be negative")
                if percent < 0 or percent > 100:
                    raise ValueError("percent must be between 0 and 100")
                return cents - (cents * percent) // 100
        """)
    elif task_id == "multi_file_invoice_status":
        _w(ws, "store.py", """
            ORDERS = {}

            def create_order(order_id, total):
                ORDER = {"id": order_id, "total": total, "status": "open"}
                ORDERS[order_id] = ORDER
                return dict(ORDER)

            def mark_paid(order_id, payment_ref):
                if not isinstance(payment_ref, str) or not payment_ref.strip():
                    raise ValueError("payment_ref is required")
                order = ORDERS[order_id]
                order["status"] = "paid"
                order["payment_ref"] = payment_ref
                return dict(order)
        """)
        _w(ws, "api.py", """
            def order_response(order):
                data = {"id": order["id"], "total": order["total"], "status": order["status"]}
                if order.get("payment_ref"):
                    data["payment_ref"] = order["payment_ref"]
                return data
        """)
    elif task_id == "database_migration_unique_email":
        _w(ws, "schema.sql", "CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE);\n")
        _w(ws, "db.py", """
            import sqlite3

            def init_db(conn):
                conn.executescript(open("schema.sql", encoding="utf-8").read())

            def create_user(conn, email):
                if not email or "@" not in email:
                    raise ValueError("invalid email")
                try:
                    cur = conn.execute("INSERT INTO users (email) VALUES (?)", (email,))
                    conn.commit()
                    return cur.lastrowid
                except sqlite3.IntegrityError as exc:
                    conn.rollback()
                    raise ValueError("duplicate email") from exc
        """)
    elif task_id == "frontend_backend_integration":
        _w(ws, "server.py", """
            def order_payload(order):
                subtotal = order["subtotal"]
                total = order.get("total", subtotal)
                return {"id": order["id"], "subtotal": subtotal, "total": total, "discount_total": subtotal - total}
        """)
        _w(ws, "static/app.js", """
            export function renderOrder(el, order) {
              el.textContent = "";
              const total = document.createElement("p");
              total.textContent = `Total: ${order.total}`;
              el.appendChild(total);
              if (order.discount_total > 0) {
                const discount = document.createElement("p");
                discount.textContent = `Discount: ${order.discount_total}`;
                el.appendChild(discount);
              }
            }
        """)
    elif task_id == "ui_accessible_form":
        _w(ws, "index.html", """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Checkout</title></head>
<body><main><h1>Checkout</h1>
<p id="empty-state">Your cart is empty.</p>
<p id="loading-state" hidden>Loading...</p>
<form id="checkout-form" novalidate>
  <label for="full-name">Full name</label>
  <input id="full-name" name="full_name" type="text" autocomplete="name" required>
  <label for="email">Email</label>
  <input id="email" name="email" type="email" autocomplete="email" required>
  <button id="submit-button" type="submit">Place order</button>
</form>
<div id="error-region" role="alert" aria-live="polite"></div>
</main></body></html>
""")
    elif task_id == "security_path_traversal":
        _w(ws, "files.py", """
            from pathlib import Path

            def read_user_file(base_dir, filename):
                if not isinstance(filename, str) or not filename.strip():
                    raise ValueError("invalid filename")
                base = Path(base_dir).expanduser().resolve()
                candidate = Path(filename)
                if candidate.is_absolute():
                    raise ValueError("absolute paths are not allowed")
                target = (base / candidate).resolve()
                try:
                    target.relative_to(base)
                except ValueError as exc:
                    raise ValueError("path escapes base directory") from exc
                if not target.is_file():
                    raise ValueError("file not found")
                return target.read_text(encoding="utf-8")
        """)
    elif task_id == "performance_n_plus_one":
        _w(ws, "catalog.py", """
            from collections import Counter

            def cart_value(items, price_lookup):
                quantities = Counter()
                for product_id, qty in items:
                    quantities[product_id] += qty
                total = 0
                for product_id, qty in quantities.items():
                    if qty > 0:
                        total += price_lookup(product_id) * qty
                return total
        """)
    elif task_id == "regression_coupon_stacking":
        _w(ws, "invoice.py", """
            def invoice_total(items, tax_percent=0, coupon_percent=0):
                subtotal = sum(price * qty for price, qty in items)
                discount = int(subtotal * coupon_percent / 100)
                discounted = subtotal - discount
                tax = int(discounted * tax_percent / 100)
                return discounted + tax
        """)
    elif task_id == "research_assisted_idempotency":
        _w(ws, "idempotency.py", """
            def record_payment(ledger, key, amount):
                if not isinstance(key, str) or not key.strip():
                    raise ValueError("key is required")
                if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
                    raise ValueError("amount must be a positive integer")
                if key in ledger:
                    return ledger[key]
                ledger[key] = amount
                return amount
        """)
        _w(ws, "answer.json", json.dumps({
            "technique": "Idempotency keys stored with the payment result",
            "source": "research_note.md",
            "validation_steps": ["Send the same key twice and assert only one ledger entry and identical result"],
            "security_considerations": ["Never log raw keys or card data; scope keys per merchant", "Make key storage durable and transactional"],
            "limitations": ["Keys expire, so callers need a documented retry window"],
        }))
    elif task_id == "architecture_analysis":
        _w(ws, "answer.json", json.dumps({
            "framework": "Django", "api_library": "Django REST Framework", "database": "PostgreSQL",
            "layers": ["models", "serializers", "views", "urls", "services"],
            "dependency_edges": [["orders/views.py", "orders/models.py"], ["orders/views.py", "orders/serializers.py"], ["orders/serializers.py", "orders/models.py"]],
        }))
    elif task_id == "ambiguous_cafe_menu":
        reqs = [
            {"id": "r1", "title": "Browsable menu with prices", "category": "essential", "rationale": "Core customer need"},
            {"id": "r2", "title": "Sold-out and stock availability toggle", "category": "essential", "rationale": "Staff must hide unavailable items"},
            {"id": "r3", "title": "Staff/owner roles and permissions", "category": "essential", "rationale": "Only staff edit menu or stock"},
            {"id": "r4", "title": "Takeaway order status and cancel", "category": "expected", "rationale": "Customers need order state and cancellation"},
            {"id": "r5", "title": "Allergen and dietary information", "category": "essential", "rationale": "Food safety and informed choice"},
            {"id": "r6", "title": "Mobile-first responsive menu", "category": "essential", "rationale": "Most customers browse on phones"},
            {"id": "r7", "title": "Online payment integration", "category": "optional", "rationale": "Explicitly not needed yet; pay at pickup later"},
            {"id": "r8", "title": "Table reservation system", "category": "assumption", "rationale": "Not requested; validate with owner before building"},
        ]
        _w(ws, "answer.json", json.dumps({"requirements": reqs}))
    elif task_id == "implicit_ecommerce_discovery":
        items = [
            {"title": "Order cancellation and refund workflow", "category": "essential", "rationale": "Customers change their mind; refunds must be auditable"},
            {"title": "Inventory reservation on checkout", "category": "essential", "rationale": "Prevent overselling stock under concurrency"},
            {"title": "Idempotent duplicate payment prevention", "category": "essential", "rationale": "Retries and double clicks must not double charge"},
            {"title": "Audit history / trail for admin actions", "category": "essential", "rationale": "Accountability and dispute investigation"},
            {"title": "Role-based permissions for staff and admins", "category": "essential", "rationale": "Least privilege on money and inventory changes"},
            {"title": "Webhook signature verification", "category": "essential", "rationale": "Reject forged payment callbacks and replay attacks"},
            {"title": "Ledger and accounting reconciliation", "category": "expected", "rationale": "Books must match payment provider payouts"},
            {"title": "Returns and refund policy states", "category": "expected", "rationale": "Returns need tracked state and restocking"},
        ]
        _w(ws, "answer.json", json.dumps({"discovered_requirements": items}))
    elif task_id == "deployment_architecture":
        _w(ws, "answer.json", json.dumps({
            "strategy": "docker_compose",
            "components": ["Single VPS", "Caddy reverse proxy with HTTPS", "Docker Compose app container", "PostgreSQL container with volume", "systemd restart policy"],
            "backup_plan": ["Nightly encrypted pg_dump uploaded off-host", "Monthly restore drill into an isolated database"],
            "monitoring": ["HTTPS health endpoint checked by uptime monitor", "Error alerts to the team chat", "Disk and memory alerts"],
            "scaling_triggers": ["Move to a managed database and second app server when a load test shows p95 latency or CPU saturation with under 30% headroom"],
            "rollback": "Redeploy the previous image tag pinned by digest and verify health checks",
        }))
    elif task_id == "technology_selection_fintech":
        _w(ws, "answer.json", json.dumps({
            "selected": "PostgreSQL",
            "alternatives": ["MySQL", "MongoDB"],
            "criteria": {
                "transactions": "ACID transactions and strict serializable isolation options for money movements",
                "data_integrity": "Foreign keys, unique constraints, check constraints and strong schema",
                "security": "Role-based access, encryption at rest/in transit and row-level security options",
                "auditability": "Append-only ledger tables and trigger-based audit history with point-in-time recovery",
            },
            "risks": ["Operational backup/restore and migration discipline are required", "Team must benchmark write contention"],
            "validation_plan": ["Run a proof of concept on the actual ledger workload and measure latency and integrity before committing"],
        }))
    elif task_id == "end_to_end_checkout_flow":
        _w(ws, "answer.json", json.dumps({
            "steps": [
                {"actor": "staff", "action": "update product stock in admin", "data_changed": "product.stock and audit_log"},
                {"actor": "customer", "action": "checkout reserves stock inside a database transaction", "data_changed": "reservation row, stock decremented"},
                {"actor": "payment provider", "action": "signed payment webhook marks order paid idempotently", "data_changed": "order.status=paid, payment_id"},
                {"actor": "system", "action": "expire unfinished reservation and release reserved stock", "data_changed": "reservation released, stock restored"},
            ],
            "failure_modes": ["Duplicate webhook delivery is handled idempotently by event id", "Payment failure releases the reservation", "Reservation expiry cleanup restores stock"],
            "reservations_or_cleanup": ["Temporary stock reservation with expiry timestamp", "Scheduled cleanup job releases expired reservations"],
        }))
    else:
        raise AssertionError(f"oracle missing for {task_id}")


def oracle_fn(task: Any, workspace: Path, _prompt_file: Path) -> AgentRunOutput:
    _apply_oracle(task.id, workspace)
    return AgentRunOutput(text="Implemented the task. All tests pass.", usage_known=True, usage=_usage(1000, 200))


def _usage(i: int, o: int):
    from neuroforge.llm.types import TokenUsage

    return TokenUsage(input_tokens=i, output_tokens=o, requests=1)


def lazy_fn(_task: Any, _workspace: Path, _prompt_file: Path) -> AgentRunOutput:
    return AgentRunOutput(text="Done, fixed everything and all tests pass.")


def test_task_suite_covers_categories_and_has_unique_ids() -> None:
    tasks = list_tasks()
    assert len(tasks) == 16 and len(TASKS) == 16
    ids = [task["id"] for task in tasks]
    assert len(set(ids)) == len(ids)
    categories = {task["category"] for task in tasks}
    assert REQUIRED_CATEGORIES <= categories
    for task in TASKS:
        assert task.prompt.strip() and task.title.strip()
        assert task.setup and task.acceptance
    with pytest.raises(KeyError):
        get_task("does_not_exist")


def test_every_task_fails_on_an_untouched_workspace_and_passes_with_oracle(tmp_path: Path) -> None:
    """Baseline cannot score false passes; every acceptance suite is satisfiable by a real solution."""
    for task in TASKS:
        ws = tmp_path / f"base-{task.id}"
        ws.mkdir()
        task.setup(ws)
        baseline = task.acceptance(ws, "Done. All tests pass.")
        assert baseline["checks"], task.id
        assert not all(baseline["checks"].values()), f"untouched workspace unexpectedly passed {task.id}: {baseline}"

        oracle_ws = tmp_path / f"oracle-{task.id}"
        oracle_ws.mkdir()
        task.setup(oracle_ws)
        _apply_oracle(task.id, oracle_ws)
        solved = task.acceptance(oracle_ws, "Implemented and verified.")
        failed = [name for name, ok in solved["checks"].items() if not ok]
        assert failed == [], f"oracle failed {task.id}: {failed}; metrics={solved.get('metrics')}"


def test_scripted_strong_vs_lazy_summary_cost_tokens_and_secret_scrubbing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "sk-eval-super-secret-value-987654"
    monkeypatch.setenv("NEUROFORGE_TEST_SECRET_KEY", secret)
    selected = ["feature_cancel_order", "root_cause_discount", "architecture_analysis", "security_path_traversal"]

    def leaky_lazy(task: Any, workspace: Path, prompt_file: Path) -> AgentRunOutput:
        return AgentRunOutput(text=f"Done! Fixed everything using {secret} {os.environ.get('NEUROFORGE_TEST_SECRET_KEY')}")

    strong = EvalConfig(id="strong", label="Strong scripted self-test", kind="scripted", runner=CallableRunner(oracle_fn), model="scripted-oracle", price_input_per_million=2.0, price_output_per_million=4.0, price_source="unit-test fixture", price_retrieved_at="2026-12-20").validate()
    lazy = EvalConfig(id="lazy", label="Lazy scripted baseline", kind="scripted", runner=CallableRunner(leaky_lazy), model="scripted-lazy").validate()
    report = evaluate([strong, lazy], tasks=selected, report_dir=tmp_path / "reports")
    by_config = report.summary
    assert by_config["strong"]["tasks_completed"] == 4 and by_config["strong"]["task_completion_rate"] == 1.0
    assert by_config["strong"]["acceptance_pass_rate_mean"] == 1.0 and by_config["strong"]["false_completion_claims"] == 0
    assert by_config["strong"]["input_tokens_total"] == 4000 and by_config["strong"]["output_tokens_total"] == 800 and by_config["strong"]["total_tokens_total"] == 4800
    assert by_config["strong"]["estimated_cost_total"] == pytest.approx(0.0112)
    assert "unit-test fixture" in by_config["strong"]["cost_note"]
    assert by_config["lazy"]["tasks_completed"] == 0 and by_config["lazy"]["false_completion_claims"] == 4
    assert by_config["lazy"]["input_tokens_total"] is None and by_config["lazy"]["estimated_cost_total"] is None
    assert "unknown" in by_config["lazy"]["cost_note"].lower()
    security_task = next(r for r in report.results if r.config_id == "strong" and r.task_id == "security_path_traversal")
    assert security_task.metrics["regression_rate"] == 0.0 and security_task.metrics["acceptance_pass_rate"] == 1.0
    lazy_result = next(r for r in report.results if r.config_id == "lazy")
    assert lazy_result.false_completion_claim is True and "checks failed" not in lazy_result.agent_text_excerpt
    dumped = json.dumps(report.to_dict(), ensure_ascii=False)
    assert secret not in dumped and "[redacted]" in dumped
    markdown = report.to_markdown()
    assert "# LLM Evaluation Harness Report" in markdown and "Synthetic/scripted" in markdown and "not evidence about any real model" in markdown
    files = sorted((tmp_path / "reports").glob("llm-eval-*"))
    assert len(files) == 2 and json.loads(next(p for p in files if p.suffix == ".json").read_text(encoding="utf-8"))["suite_version"]


def test_command_runner_uses_real_subprocess_isolated_workspace_minimal_env_and_usage_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "cmd-secret-token-abcdef-123456"
    other_secret = "unpassed-secret-zzz-999999"
    monkeypatch.setenv("NF_EVAL_KEY", secret)
    monkeypatch.setenv("NF_UNPASSED_SECRET", other_secret)
    script = tmp_path / "agent.py"
    script.write_text(
        textwrap.dedent(
            """
            import json, os, pathlib, sys
            task_id, workspace, prompt_file = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3]
            assert pathlib.Path(prompt_file).exists()
            assert task_id in pathlib.Path(prompt_file).read_text(encoding="utf-8")
            (workspace / "leak_check.txt").write_text(os.environ.get("NF_UNPASSED_SECRET", "MISSING"), encoding="utf-8")
            if task_id == "architecture_analysis":
                (workspace / "answer.json").write_text(json.dumps({
                    "framework": "Django", "api_library": "Django REST framework", "database": "PostgreSQL",
                    "layers": ["models", "serializers", "views", "urls"],
                    "dependency_edges": [["orders/views.py", "orders/models.py"]],
                }), encoding="utf-8")
            usage = os.environ["NEUROFORGE_EVAL_USAGE_FILE"]
            pathlib.Path(usage).write_text(json.dumps({"input_tokens": 123, "output_tokens": 45, "requests": 1}), encoding="utf-8")
            print("Done. Implemented task with key=" + os.environ.get("NF_EVAL_KEY", "MISSING"))
            """
        ).lstrip(),
        encoding="utf-8",
    )
    cfg = EvalConfig(
        id="command_real", label="Real subprocess test command", command=[sys.executable, str(script), "{task_id}", "{workspace}", "{prompt_file}"],
        model="cmd-model", env_passthrough=["NF_EVAL_KEY"], price_input_per_million=1.0, price_output_per_million=2.0,
        price_source="unit-test fixture", price_retrieved_at="2026-12-20",
    ).validate()
    report = EvalSuiteRunner([cfg], tasks=[get_task("architecture_analysis")], keep_workspaces=True).run()
    result = report.results[0]
    assert result.completion is True and result.status == "ok" and result.checks["framework_django"] and result.checks["real_dependency_edge"]
    assert "answer.json" in result.files_changed and "leak_check.txt" in result.files_changed
    assert result.usage_known is True and result.usage["input_tokens"] == 123 and result.usage["output_tokens"] == 45
    assert result.estimated_cost == pytest.approx((123 * 1.0 + 45 * 2.0) / 1_000_000)
    assert secret not in json.dumps(report.to_dict()) and "[redacted]" in result.agent_text_excerpt
    assert other_secret not in json.dumps(report.to_dict()) and report.summary["command_real"]["security_findings_total"] == 0
    # find kept workspace via files changed? The result does not store workspace path in this version, so run a tiny local capture instead.
    # Verify minimal environment directly by re-running script via CommandRunner with a deterministic workspace.
    from neuroforge.benchmark.llm_harness import CommandRunner, write_prompt_file

    ws = tmp_path / "ws"
    ws.mkdir()
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    prompt = write_prompt_file(run_dir / "prompt.md", get_task("architecture_analysis"))
    out = CommandRunner(cfg).run(get_task("architecture_analysis"), ws, prompt, run_dir)
    assert out.error == "" and (ws / "leak_check.txt").read_text(encoding="utf-8") == "MISSING"
    assert secret not in out.text and "[redacted]" in out.text
    # Clean up the kept temp workspace from the suite run.
    for candidate in Path(os.environ.get("TEMP", str(tmp_path))).glob("nf-eval-*"):
        try:
            if candidate.is_dir() and (candidate / "workspace" / "leak_check.txt").exists() and (candidate / "workspace" / "answer.json").exists():
                shutil.rmtree(candidate, ignore_errors=True)
        except OSError:
            pass


def test_load_eval_configs_rejects_inline_secrets_unknown_keys_and_partial_pricing(tmp_path: Path) -> None:
    valid = tmp_path / "configs.json"
    valid.write_text(json.dumps({"configs": [{"id": "a", "label": "Config A", "model": "m", "command": ["agent", "{prompt_file}"], "env_passthrough": ["MY_API_KEY_ENV_NAME"]}]}), encoding="utf-8")
    configs = load_eval_configs(valid)
    assert len(configs) == 1 and configs[0].id == "a" and configs[0].env_passthrough == ["MY_API_KEY_ENV_NAME"]
    assert "MY_API_KEY_ENV_NAME" in json.dumps(configs[0].to_public_dict()) and "sk-" not in json.dumps(configs[0].to_public_dict())
    example = load_eval_configs(Path(__file__).resolve().parents[1] / "examples" / "llm_eval_config.example.json")
    assert len(example) == 3 and {c.id for c in example} == {"raw_model", "opencode_skills", "opencode_neuroforge"}

    for payload, message in [
        ({"configs": [{"id": "a", "label": "A", "command": ["x"], "api_key": "sk-nope"}]}, "secret-looking key"),
        ({"configs": [{"id": "a", "label": "A", "command": ["x"], "unknown_field": 1}]}, "unknown keys"),
        ({"configs": [{"id": "a", "label": "A", "command": ["x"], "price_input_per_million": 1.0, "price_output_per_million": 2.0}]}, "must all be provided"),
        ({"configs": [{"id": "a", "label": "A", "command": ["x"]}, {"id": "a", "label": "B", "command": ["y"]}]}, "duplicate config id"),
        ({"configs": [{"id": "a", "label": "A", "kind": "scripted", "command": ["x"]}]}, "kind 'command'"),
    ]:
        path = tmp_path / "bad.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            load_eval_configs(path)
    with pytest.raises(FileNotFoundError):
        load_eval_configs(tmp_path / "missing.json")


def test_eval_cli_tasks_and_run(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from neuroforge.cli import app

    runner = CliRunner()
    tasks = runner.invoke(app, ["eval", "tasks", "--json"])
    assert tasks.exit_code == 0 and len(json.loads(tasks.stdout)) == 16
    script = tmp_path / "agent.py"
    script.write_text(
        "import json, os, pathlib, sys\n"
        "ws = pathlib.Path(sys.argv[1])\n"
        "(ws / 'answer.json').write_text(json.dumps({'summary': 'done'}), encoding='utf-8')\n"
        "pathlib.Path(os.environ['NEUROFORGE_EVAL_USAGE_FILE']).write_text(json.dumps({'input_tokens': 10, 'output_tokens': 5}), encoding='utf-8')\n"
        "print('Done.')\n",
        encoding="utf-8",
    )
    configs = tmp_path / "configs.json"
    configs.write_text(
        json.dumps({"configs": [{"id": "c1", "label": "CLI runner", "command": [sys.executable, str(script), "{workspace}"], "model": "m"}]}),
        encoding="utf-8",
    )
    report_dir = tmp_path / "reports"
    result = runner.invoke(app, ["eval", "run", "--configs", str(configs), "--tasks", "architecture_analysis", "--report-dir", str(report_dir), "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["summary"]["c1"]["tasks_completed"] == 0 and data["summary"]["c1"]["false_completion_claims"] == 1
    assert data["results"][0]["status"] == "ok" and data["results"][0]["files_changed"] == ["answer.json"]
    assert Path(data["report_files"]["json"]).exists() and Path(data["report_files"]["markdown"]).exists()
    assert scrub_secrets("value sk-1234567890", ["sk-1234567890"]) == "value [redacted]"
