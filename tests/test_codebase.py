"""Codebase intelligence tests: analyzers, incremental index, graph, architecture, impact, root cause."""

from __future__ import annotations

from pathlib import Path

from neuroforge.intelligence.analyzers.dart import DartAnalyzer
from neuroforge.intelligence.analyzers.js_ts import JsTsAnalyzer
from neuroforge.intelligence.analyzers.python_ast import PythonAnalyzer
from neuroforge.intelligence.architecture import ArchitectureDetector
from neuroforge.intelligence.codebase import CodebaseIndex
from neuroforge.intelligence.graph import DependencyGraph
from neuroforge.intelligence.impact import ImpactAnalyzer
from neuroforge.intelligence.root_cause import RootCauseAnalyzer, correlate_frames, parse_traceback


def _index(root: Path, state: Path) -> CodebaseIndex:
    index = CodebaseIndex(root, state_dir=state)
    index.build()
    return index


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# --------------------------------------------------------------------------- python analyzer
def test_python_analyzer_extracts_models_serializers_views_tests_and_routes(sample_django: Path) -> None:
    analyzer = PythonAnalyzer()
    models = analyzer.analyze((sample_django / "orders" / "models.py").read_text(encoding="utf-8"), "orders/models.py")
    model_by_name = {m.name: m for m in models.models}
    assert set(model_by_name) == {"Order", "OrderItem"}
    assert "customer_email" in model_by_name["Order"].fields
    assert model_by_name["Order"].fields["total_amount"].startswith("DecimalField")
    assert {"order", "product_name", "unit_price", "quantity"} <= set(model_by_name["OrderItem"].fields)

    serializers = analyzer.analyze((sample_django / "orders" / "serializers.py").read_text(encoding="utf-8"), "orders/serializers.py")
    kinds = {s.name: s.kind for s in serializers.symbols}
    assert kinds["OrderSerializer"] == "serializer"
    order_ser = [s for s in serializers.symbols if s.name == "OrderSerializer"][0]
    assert "customer_email" in order_ser.data["fields"] and "total_amount" in order_ser.data["fields"]

    views = analyzer.analyze((sample_django / "orders" / "views.py").read_text(encoding="utf-8"), "orders/views.py")
    assert any(s.name == "OrderViewSet" and "APIView" in " ".join(s.bases) for s in views.symbols)
    assert any(s.name == "OrderViewSet.post" and s.kind == "method" for s in views.symbols)
    raws = {i.raw for i in views.imports}
    assert {".models", ".serializers", ".services"} <= raws

    tests = analyzer.analyze((sample_django / "orders" / "tests" / "test_orders.py").read_text(encoding="utf-8"), "orders/tests/test_orders.py")
    assert [s.name.split(".")[-1] for s in tests.symbols if s.kind == "test"] == [
        "test_create_order_reserves_stock_and_creates_payment",
        "test_duplicate_callback_is_idempotent",
        "test_cancel_only_pending_order",
    ]

    urls = analyzer.analyze((sample_django / "orders" / "urls.py").read_text(encoding="utf-8"), "orders/urls.py")
    assert len(urls.routes) == 2
    assert {r.handler for r in urls.routes} == {"create_order_view", "OrderViewSet.as_view"}
    config_urls = analyzer.analyze((sample_django / "config" / "urls.py").read_text(encoding="utf-8"), "config/urls.py")
    assert {r.handler for r in config_urls.routes} == {"include:orders.urls", "include:payments.urls"}


def test_python_analyzer_handles_fastapi_flask_and_syntax_errors() -> None:
    analyzer = PythonAnalyzer()
    code = (
        "from fastapi import APIRouter\n"
        "router = APIRouter()\n"
        "@router.get('/items/{item_id}')\n"
        "def read_item(item_id: int):\n"
        "    return {}\n"
        "from flask import Flask\n"
        "app = Flask(__name__)\n"
        "@app.route('/orders', methods=['POST', 'PUT'])\n"
        "def upsert_order():\n"
        "    return 'ok'\n"
    )
    result = analyzer.analyze(code, "api.py")
    routes = {(r.method, r.path, r.handler, r.framework) for r in result.routes}
    assert ("GET", "/items/{item_id}", "read_item", "fastapi") in routes
    assert ("POST", "/orders", "upsert_order", "flask") in routes and ("PUT", "/orders", "upsert_order", "flask") in routes
    broken = analyzer.analyze("def broken(:\n  pass\n", "broken.py")
    assert broken.parse_error and "SyntaxError" in broken.parse_error


# --------------------------------------------------------------------------- JS / TS / Dart
def test_js_ts_analyzer_imports_symbols_routes_and_exports() -> None:
    code = """
import React, { useState } from 'react';
import { createOrder } from '../orders/services';
const fs = require('fs');
export { helper as renamed };

export function helper() { return 1; }
export const CheckoutPage = ({ items }) => {
  const [busy, setBusy] = useState(false);
  return null;
};
export default class OrderStore extends BaseStore {}
const router = express.Router();
app.get('/api/orders', listOrders);
router.post('/api/orders', async function createOrderHandler(req, res) {});
router.delete('/api/orders/:id', (req, res) => {});
test('shows total', () => {});
"""
    result = JsTsAnalyzer().analyze(code, "frontend/checkout.tsx")
    raws = {i.raw for i in result.imports}
    assert {"react", "../orders/services", "fs"} <= raws
    symbols = {s.name: s.kind for s in result.symbols}
    assert symbols["CheckoutPage"] == "component"
    assert symbols["helper"] == "function"
    assert symbols["OrderStore"] == "class"
    assert symbols["helper"] == "function"
    assert any(s.kind == "test" and s.name == "test: shows total" for s in result.symbols)
    assert {"helper", "CheckoutPage", "renamed"} <= set(result.exports)
    routes = {(r.method, r.path, r.handler, r.framework) for r in result.routes}
    assert ("GET", "/api/orders", "listOrders", "express") in routes
    assert ("POST", "/api/orders", "createOrderHandler", "express") in routes
    assert ("DELETE", "/api/orders/:id", "anonymous", "express") in routes


def test_nextjs_file_based_routes_are_inferred() -> None:
    analyzer = JsTsAnalyzer()
    api = analyzer.analyze("export default async function handler(req, res) { return res.json({ ok: true }); }", "pages/api/orders/[id].ts")
    assert any(r.path == "/api/orders/:id" and r.framework == "nextjs" and r.method == "*" for r in api.routes)
    page = analyzer.analyze("export default function Page() { return null; }", "app/products/[slug]/page.tsx")
    assert any(r.path == "/products/:slug" and r.framework == "nextjs" and r.method == "GET" for r in page.routes)


def test_dart_analyzer_extracts_models_functions_tests_and_routes() -> None:
    code = """
import 'dart:async';
import 'package:flutter/material.dart';
import 'package:my_app/models/cart.dart';
class OrderModel {
  final int id;
  final String title;
  final double total;
  OrderModel.fromJson(Map<String, dynamic> json) {}
  Map<String, dynamic> toJson() => {};
}
Future<OrderModel> loadOrder(int id) async { return OrderModel.fromJson({}); }
void main() { runApp(App()); }
test('order total is positive', () {});
final routes = {'/cart': (context) => CartPage(), '/orders': (context) => OrdersPage()};
"""
    result = DartAnalyzer().analyze(code, "lib/order_model.dart")
    assert {i.raw for i in result.imports} >= {"dart:async", "package:flutter/material.dart", "package:my_app/models/cart.dart"}
    model = [m for m in result.models if m.name == "OrderModel"][0]
    assert model.fields["total"] == "double" and model.fields["id"] == "int"
    symbols = {s.name: s.kind for s in result.symbols}
    assert symbols["OrderModel"] == "model" and symbols["loadOrder"] == "function"
    assert any(r.path == "/cart" and r.framework == "flutter" for r in result.routes)


# --------------------------------------------------------------------------- incremental index
def test_incremental_index_parses_only_changed_files(copy_sample_django: Path, tmp_path: Path) -> None:
    state = tmp_path / "idx"
    index = CodebaseIndex(copy_sample_django, state_dir=state)
    first = index.build()
    assert first.changed == first.total > 0 and first.unchanged == 0 and first.parse_errors == 0
    assert set(first.languages) >= {"python"}
    second = index.build()
    assert second.changed == 0 and second.unchanged == second.total == first.total
    target = copy_sample_django / "orders" / "services.py"
    target.write_text(target.read_text(encoding="utf-8") + "\n# touched\n", encoding="utf-8")
    third = index.build()
    assert third.changed == 1 and third.unchanged == third.total - 1
    (copy_sample_django / "payments" / "views.py").unlink()
    fourth = index.build()
    assert fourth.removed == 1 and fourth.total == third.total - 1
    assert index.analysis_for("payments/views.py") is None
    assert index.analysis_for("orders/services.py") is not None
    assert index.is_built() and index.meta("built_at")
    index.close()


def test_index_skips_ignored_directories_and_neuroforgeignore(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    _write(project, "app/main.py", "def run():\n    return 1\n")
    _write(project, ".venv/lib/site.py", "def hidden(): pass\n")
    _write(project, "node_modules/pkg/index.js", "export const x = 1;\n")
    _write(project, "generated/ignored.py", "def ignored(): pass\n")
    _write(project, ".neuroforgeignore", "generated/\n")
    index = _index(project, tmp_path / "idx")
    assert sorted(index.load_analyses()) == ["app/main.py"]
    assert "hidden" not in index.codebase_terms()


# --------------------------------------------------------------------------- graph & impact
def test_dependency_graph_resolves_internal_imports_and_includes(sample_django: Path, tmp_path: Path) -> None:
    index = _index(sample_django, tmp_path / "idx")
    graph = DependencyGraph.from_index(index)
    edges = {(s, d) for s, deps in graph.adjacency.items() for d in deps}
    assert ("orders/views.py", "orders/services.py") in edges
    assert ("orders/services.py", "payments/services.py") in edges
    assert ("orders/urls.py", "orders/views.py") in edges
    assert ("config/urls.py", "orders/urls.py") in edges  # resolved from Django include()
    assert ("config/urls.py", "payments/urls.py") in edges
    assert "orders/views.py" in graph.reverse["orders/services.py"]
    assert "config/urls.py" in graph.transitive("payments/services.py", reverse=True, depth=4)
    external = graph.external_dependencies()
    assert {"django", "rest_framework"} <= set(external["python"])
    mermaid = graph.to_mermaid()
    assert mermaid.startswith("flowchart LR") and "orders/views.py" in mermaid
    graph_dict = graph.to_dict()
    assert len(graph_dict["nodes"]) == len(index.load_analyses()) and graph_dict["edges"]


def test_architecture_detection_on_sample_django(sample_django: Path, tmp_path: Path) -> None:
    index = _index(sample_django, tmp_path / "idx")
    profile = ArchitectureDetector().detect(index)
    assert profile.primary_language == "python"
    assert {"Django", "Django REST Framework", "PostgreSQL"} <= set(profile.stack_technologies())
    assert "Django" in profile.architecture_style
    assert any("manage.py" in e for e in profile.evidence)
    assert any("Django REST Framework imported" in e for e in profile.evidence)
    assert "django" in profile.stack_tags() and "postgresql" in profile.stack_tags()
    markdown = profile.to_markdown()
    assert "# Architecture Map" in markdown and "PostgreSQL" in markdown


def test_architecture_detection_flutter_and_nextjs(tmp_path: Path) -> None:
    project = tmp_path / "app"
    _write(project, "pubspec.yaml", "name: my_app\ndependencies:\n  flutter:\n    sdk: flutter\n  dio: ^5.0.0\n  sqflite: ^2.0.0\n")
    _write(project, "lib/main.dart", "import 'package:flutter/material.dart';\nimport 'package:my_app/screens/cart.dart';\nvoid main() {}\n")
    _write(project, "frontend/package.json", '{"dependencies": {"next": "15.0.0", "react": "19.0.0", "pg": "8.0.0"}}')
    _write(project, "frontend/app/page.tsx", "import { db } from './db';\nexport default function Page() { return null; }\n")
    _write(project, "frontend/app/db.ts", "import { Pool } from 'pg';\nexport const db = new Pool();\n")
    _write(project, "Dockerfile", "FROM python:3.13-slim\n")
    _write(project, "docker-compose.yml", "services:\n  web:\n    build: .\n")
    index = _index(project, tmp_path / "idx")
    profile = ArchitectureDetector().detect(index)
    assert "Flutter" in profile.mobile
    assert {"Next.js", "React"} <= set(profile.frontend)
    assert "PostgreSQL" in profile.databases
    assert {"Docker", "Docker Compose"} <= set(profile.infrastructure)
    assert profile.architecture_style in {"Next.js full-stack web application", "Flutter mobile client with a Django backend API"}  # first branch depends on backend detection
    assert any("pubspec.yaml" in e for e in profile.evidence)


def test_impact_analysis_returns_hand_verified_blast_radius(sample_django: Path, tmp_path: Path) -> None:
    index = _index(sample_django, tmp_path / "idx")
    report = ImpactAnalyzer(index).analyze(["payments/services.py"])
    assert set(report.direct_dependents) == {"orders/services.py", "orders/tests/test_orders.py", "payments/views.py"}
    assert set(report.transitive_dependents) == {"config/urls.py", "orders/urls.py", "orders/views.py", "payments/urls.py"}
    assert report.risk == "high"
    assert report.affected_tests == ["orders/tests/test_orders.py"]
    assert report.migration_required is False
    assert any(r["framework"] == "django" and r["file"] == "payments/urls.py" for r in report.affected_routes)
    assert any("HTTP route" in reason for reason in report.risk_reasons)
    assert "## Direct dependents" in report.to_markdown()


def test_impact_by_symbol_marks_migration_and_unknowns(sample_django: Path, tmp_path: Path) -> None:
    index = _index(sample_django, tmp_path / "idx")
    analyzer = ImpactAnalyzer(index)
    report = analyzer.analyze([], ["Order"])
    assert report.seed_files == ["orders/models.py"]
    assert "orders/serializers.py" in report.direct_dependents
    assert report.migration_required is True
    assert any(m["name"] == "Order" for m in report.affected_models)
    unknown = analyzer.analyze(["does/not/exist.py"], ["NoSuchSymbol"])
    assert unknown.risk == "unknown" and len(unknown.unknowns) == 2 and unknown.seed_files == []
    inline = analyzer.analyze(["payments/services.py::refund_payment"])
    assert "payments/services.py" in inline.seed_files


def test_search_symbols_relevant_files_and_terms(sample_django: Path, tmp_path: Path) -> None:
    index = _index(sample_django, tmp_path / "idx")
    hits = index.find_symbols("create_order")
    assert any(h["file"] == "orders/services.py" and h["kind"] == "function" for h in hits)
    assert any(h["file"] == "orders/views.py" for h in index.find_symbols("OrderViewSet"))
    relevant = index.relevant_files("order payment callback")
    assert "orders/services.py" in relevant or "payments/services.py" in relevant
    search_paths = {h["file"] for h in index.search("payment refund")}
    assert "payments/services.py" in search_paths
    terms = index.codebase_terms()
    assert {"refund", "payment", "order", "idempotency"} <= terms
    overview = index.overview()
    assert overview["route_count"] == 5 and overview["model_count"] == 3
    assert overview["test_files"] == ["orders/tests/test_orders.py"]


# --------------------------------------------------------------------------- root cause
def test_root_cause_hypothesis_lifecycle_and_evidence() -> None:
    analyzer = RootCauseAnalyzer()
    h1 = analyzer.add_hypothesis("Webhook marks payment paid before signature check", "Send a request with an invalid signature")
    h2 = analyzer.add_hypothesis("Database connection pool is exhausted", "Check active connections during the failing request")
    analyzer.add_evidence(h2.id, "Only 3 of 100 database connections are open during the failure", supports=False)
    assert h2.status == "rejected"
    analyzer.add_evidence(h1.id, "Failing request succeeds when signature is valid", supports=True)
    assert h1.status == "open", "supporting evidence alone must not mark a hypothesis confirmed"
    analyzer.conclude(h1.id, supported=True, decisive_test="Invalid-signature request now returns 403 before any database write")
    report = analyzer.report()
    assert report.supported == [h1.statement] and report.rejected == [h2.statement]
    assert "supported cause" in report.next_step
    assert report.to_dict()["open"] == []
    try:
        analyzer.add_hypothesis("", "test")
        raise AssertionError("empty hypothesis should fail")
    except ValueError:
        pass
    try:
        analyzer.conclude(h1.id, supported=True, decisive_test="  ")
        raise AssertionError("empty decisive test should fail")
    except ValueError:
        pass
    try:
        analyzer.add_evidence("hyp-missing", "x", supports=True)
        raise AssertionError("unknown hypothesis should fail")
    except KeyError:
        pass


def test_traceback_parsing_and_frame_correlation(sample_django: Path, tmp_path: Path) -> None:
    trace = f"""Traceback (most recent call last):
  File "{sample_django / 'payments' / 'services.py'}", line 24, in verify_payment_callback
    payment = Payment.objects.select_for_update().get(gateway_ref=gateway_ref)
  File "{sample_django / 'orders' / 'views.py'}", line 15, in post
    order = create_order(...)
ValueError: payment does not match the order

    at verifyPaymentCallback ({sample_django}/payments/services.py:24:11)
    at processTicksAndRejections (node:internal/process/task_queues:95:5)
"""
    frames = parse_traceback(trace)
    assert len(frames) == 3
    assert frames[0].line == 24 and frames[0].function == "verify_payment_callback"
    assert frames[-1].file.endswith("payments/services.py") and frames[-1].line == 24
    index = _index(sample_django, tmp_path / "idx")
    correlated = correlate_frames(trace, index)
    assert correlated["suspect_files"] == sorted(["payments/services.py", "orders/views.py"])
    first = correlated["frames"][0]
    assert first["in_index"] is True
    assert "orders/services.py" in first["dependents"]
    assert "orders/tests/test_orders.py" in correlated["tests"]
