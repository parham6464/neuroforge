"""Tree-sitter structural parsing and cross-language API contract tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from neuroforge.intelligence.analyzers.dart import DartAnalyzer
from neuroforge.intelligence.analyzers.js_ts import JsTsAnalyzer, normalize_api_path
from neuroforge.intelligence.codebase import CodebaseIndex


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_js_ts_uses_tree_sitter_and_extracts_structural_symbols_imports_routes_and_calls() -> None:
    pytest.importorskip("tree_sitter")
    code = """
import React, { useState as useLocalState } from 'react';
import * as apiClient from './api/client';
import type { Order } from './types';
const fs = require('fs');
export { helper as renamedHelper };
export * from './shared';
export * from './all';

export interface OrderRow {
  id: number;
  total: number;
}
export type OrderId = string;
export enum OrderStatus { Open, Paid }

export function helper<T>(value: T): T { return value; }
export const CheckoutPage = ({ items }: { items: OrderRow[] }) => {
  const [busy] = useLocalState(false);
  return null;
};
export default class OrderStore extends BaseStore {
  private total: number = 0;
  async cancelOrder(id: string) { return apiClient.post(`/api/orders/${id}/cancel`); }
  getTotal(): number { return this.total; }
}
const router = express.Router();
app.get('/api/orders', listOrders);
router.post('/api/orders/:id/cancel', async function cancelHandler(req, res) {});
router.delete('/api/orders/:id', (req, res) => {});
test('shows total', () => {});
"""
    result = JsTsAnalyzer().analyze(code, "frontend/checkout.tsx")
    assert result.analyzer == "tree-sitter" and result.parse_error is None
    assert {i.raw for i in result.imports} >= {"react", "./api/client", "./types", "fs", "./shared", "./all"}
    assert "useLocalState" in next(i.names for i in result.imports if i.raw == "react")
    symbols = {s.name: s for s in result.symbols}
    assert symbols["OrderRow"].kind == "interface" and symbols["OrderRow"].data["fields"] == ["id", "total"]
    assert symbols["OrderId"].kind == "type" and symbols["OrderStatus"].kind == "enum"
    assert symbols["helper"].kind == "function" and symbols["CheckoutPage"].kind == "component"
    assert symbols["OrderStore"].kind == "class" and symbols["OrderStore"].bases == ["BaseStore"]
    assert symbols["cancelOrder"].kind == "method" and symbols["cancelOrder"].data["owner"] == "OrderStore"
    assert symbols["getTotal"].kind == "method"
    assert symbols["total"].kind == "field"
    assert any(s.kind == "test" and s.name == "test: shows total" for s in result.symbols)
    assert {"CheckoutPage", "OrderStore", "helper", "renamedHelper"} <= set(result.exports)
    routes = {(r.method, r.path, r.handler, r.framework) for r in result.routes}
    assert ("GET", "/api/orders", "listOrders", "express") in routes
    assert ("POST", "/api/orders/:id/cancel", "cancelHandler", "express") in routes
    assert ("DELETE", "/api/orders/:id", "anonymous", "express") in routes
    calls = {(c.method, c.path, c.client) for c in result.api_calls}
    assert ("POST", "/api/orders/:param/cancel", "apiClient") in calls
    assert normalize_api_path("https://example.test/api/items/?page=2") == "/api/items"
    assert normalize_api_path("/assets/app.js") is None


def test_js_ts_nestjs_next_app_router_and_template_calls() -> None:
    pytest.importorskip("tree_sitter")
    analyzer = JsTsAnalyzer()
    nest = """
@Controller('orders')
export class OrdersController {
  @Get(':id')
  findOne(@Param('id') id: string) { return id; }

  @Post(':id/cancel')
  @HttpCode(200)
  async cancel(@Param('id') id: string) { return true; }
}
"""
    controller = analyzer.analyze(nest, "src/orders/orders.controller.ts")
    routes = {(r.method, r.path, r.handler, r.framework) for r in controller.routes}
    assert ("GET", "/orders/:id", "findOne", "nestjs") in routes
    assert ("POST", "/orders/:id/cancel", "cancel", "nestjs") in routes

    page = analyzer.analyze("export default function Page() { return null; }", "app/(shop)/products/[slug]/page.tsx")
    assert any(r.path == "/products/:slug" and r.method == "GET" and r.framework == "nextjs" for r in page.routes)
    layout = analyzer.analyze("export default function Layout({ children }) { return children; }", "app/(shop)/layout.tsx")
    assert layout.routes == []
    route = analyzer.analyze("export async function POST() { return Response.json({ ok: true }); }", "app/api/orders/route.ts")
    assert any(r.path == "/api/orders" and r.method == "*" and r.framework == "nextjs" for r in route.routes)

    calls = analyzer.analyze(
        """
export async function load() {
  await fetch('/api/orders', { method: 'POST', body: '{}' });
  await axios.get('/api/products?page=1');
  await axios({ url: '/api/refunds', method: 'post' });
  await fetch(`/api/orders/${id}/items`);
  const img = '/static/logo.png';
}
""",
        "frontend/api.ts",
    )
    got = {(c.method, c.path) for c in calls.api_calls}
    assert ("POST", "/api/orders") in got and ("GET", "/api/products") in got
    assert ("POST", "/api/refunds") in got and ("GET", "/api/orders/:param/items") in got
    assert all(c.path != "/static/logo.png" for c in calls.api_calls)


def test_js_ts_handles_syntax_errors_without_crashing_and_regex_fallback_still_works() -> None:
    pytest.importorskip("tree_sitter")
    analyzer = JsTsAnalyzer()
    broken = analyzer.analyze("export function ok() { return 1; }\nconst x = (((", "frontend/broken.js")
    assert broken.parse_error and any(s.name == "ok" for s in broken.symbols)
    from neuroforge.intelligence.analyzers.js_ts_regex import RegexJsTsAnalyzer

    fallback = RegexJsTsAnalyzer().analyze("import x from './x';\nexport function a(){}\n", "a.js")
    assert fallback.analyzer == ""
    assert {i.raw for i in fallback.imports} == {"./x"} and any(s.name == "a" for s in fallback.symbols)


def test_dart_tree_sitter_structural_models_constructors_methods_routes_and_calls() -> None:
    pytest.importorskip("tree_sitter")
    code = """
import 'dart:async';
import 'package:flutter/material.dart' as mat;
import 'package:my_app/models/cart.dart';
import 'show_cart.dart';

class OrderModel extends BaseModel {
  final int id;
  final String title;
  late final double total;
  int retries = 0;
  OrderModel.fromJson(Map<String, dynamic> json) {}
  Map<String, dynamic> toJson() => {};
}

abstract class Repository { Future<void> load(); }
mixin CacheMixin {}
enum OrderStatus { open, closed }
extension StringX on String { int get len => length; }

Future<OrderModel> loadOrder(int id) async {
  http.get(Uri.parse('/api/orders/$id'));
  return OrderModel.fromJson({});
}
Future<void> send(OrderModel order) async { dio.post('/api/orders', data: {}); }
void main() { runApp(App()); }
test('order total is positive', () {});
final routes = {'/cart': (context) => CartPage(), '/orders': (context) => OrdersPage()};
final router = GoRouter(routes: [GoRoute(path: '/checkout', builder: (_, __) => CheckoutPage())]);
"""
    result = DartAnalyzer().analyze(code, "lib/order_model.dart")
    assert result.analyzer == "tree-sitter"
    assert {i.raw for i in result.imports} >= {"dart:async", "package:flutter/material.dart", "package:my_app/models/cart.dart", "show_cart.dart"}
    model = next(m for m in result.models if m.name == "OrderModel")
    assert model.fields == {"id": "int", "title": "String", "total": "double", "retries": "int"}
    assert model.bases == ["BaseModel"]
    symbols = {s.name: s for s in result.symbols}
    assert symbols["OrderModel"].kind == "model"
    assert symbols["OrderModel.fromJson"].kind == "constructor" and symbols["toJson"].kind == "method"
    assert symbols["Repository"].kind == "class" and symbols["CacheMixin"].kind == "mixin"
    assert symbols["OrderStatus"].kind == "enum" and symbols["StringX"].kind == "extension"
    assert symbols["loadOrder"].kind == "function" and symbols["main"].kind == "function"
    assert any(s.kind == "test" and s.name == "test: order total is positive" for s in result.symbols)
    route_paths = {r.path for r in result.routes if r.framework == "flutter"}
    assert {"/cart", "/orders", "/checkout"} <= route_paths
    calls = {(c.method, c.path) for c in result.api_calls}
    assert ("GET", "/api/orders/$id") in calls and ("POST", "/api/orders") in calls


def test_cross_language_api_contract_edges_and_ts_esm_resolution(tmp_path: Path) -> None:
    pytest.importorskip("tree_sitter")
    _write(tmp_path, "server/routes.js", "const express = require('express');\nconst router = express.Router();\nrouter.post('/api/orders/:id/cancel', cancelOrder);\nmodule.exports = router;\n")
    _write(
        tmp_path,
        "web/orders.tsx",
        "import { formatTotal } from './format.js';\nimport { api } from './client';\n"
        "export async function cancelOrder(id: string) { return api.post(`/api/orders/${id}/cancel`); }\n"
        "export function total(x: number) { return formatTotal(x); }\n",
    )
    _write(tmp_path, "web/format.ts", "export function formatTotal(x: number): string { return String(x); }\n")
    _write(tmp_path, "web/client.ts", "export const api = { post(path: string) { return fetch(path, { method: 'POST' }); } };\n")
    index = CodebaseIndex(tmp_path, state_dir=tmp_path / ".neuroforge")
    try:
        index.build()
        analyses = index.load_analyses()
        assert analyses["web/orders.tsx"].analyzer == "tree-sitter"
        resolved = {i.raw: i.resolved for i in analyses["web/orders.tsx"].imports}
        assert resolved["./format.js"] == "web/format.ts"
        assert any(edge == ("web/orders.tsx", "server/routes.js", "api_contract") for edge in index.api_contract_edges())
        assert any(c["path"] == "/api/orders/:param/cancel" and c["file"] == "web/orders.tsx" for c in index.api_calls())
        overview = index.overview()
        assert overview["api_call_count"] >= 1 and overview["api_contract_edge_count"] >= 1
        assert overview["symbol_engines"].get("tree-sitter", 0) >= 2

        from neuroforge.intelligence.impact import ImpactAnalyzer

        report = ImpactAnalyzer(index).analyze(["server/routes.js"], depth=2)
        assert "web/orders.tsx" in report.direct_dependents
        assert any("API boundary" in reason for reason in report.risk_reasons)
        rows = index._connect().execute("SELECT src, dst, kind FROM edges ORDER BY src, dst, kind").fetchall()
        assert any(src == "web/orders.tsx" and dst == "server/routes.js" and kind == "api_contract" for src, dst, kind in rows)
    finally:
        index.close()
