"""v0.4 general repair strategy tests: missing imports, multi-file signatures, cross-layer contracts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

from neuroforge.repair import (
    CrossLayerContractStrategy,
    PythonKeywordArgumentStrategy,
    PythonMissingImportStrategy,
    RepairContext,
    RepairEngine,
    RepairRequest,
    default_repair_strategies,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_default_strategies_include_legacy_four_plus_new_capabilities() -> None:
    strategies = default_repair_strategies()
    ids = {s.metadata.id for s in strategies}
    assert len(strategies) >= 8
    assert {"encoding.bom", "python.unused-imports", "dependency.safe-pin", "format.json"} <= ids
    assert {"python.missing-import", "python.keyword-signature", "api.cross-layer-contract", "ui.responsive-overflow"} <= ids
    for strategy in strategies:
        meta = strategy.metadata
        assert meta.categories and meta.languages and meta.risk and meta.validation_requirements
        assert meta.rollback and meta.limitations and meta.required_evidence
        assert meta.permissions


def test_missing_stdlib_import_is_repaired_with_reproduction_evidence(tmp_path: Path) -> None:
    _write(tmp_path / "app.py", "def parse_total():\n    return sum(json.loads('[1, 2]'))\n")
    _write(tmp_path / "test_app.py", "from app import parse_total\n\ndef test_parse_total():\n    assert parse_total() == 3\n")
    repro = [sys.executable, "-m", "pytest", "-q", "test_app.py"]
    request = RepairRequest(
        category="undefined_name",
        description="Fix NameError: name 'json' is not defined in app.parse_total.",
        defect_id="missing-json",
        target_files=["app.py"],
        output_excerpt="NameError: name 'json' is not defined",
        metadata={"reproduction_command": repro},
    )
    result = RepairEngine(tmp_path).repair(request, targeted_checks=[repro])
    assert result.status == "repaired"
    assert result.changed_files == ["app.py"]
    text = (tmp_path / "app.py").read_text(encoding="utf-8")
    assert text.startswith("import json\n")
    assert "def parse_total" in text
    assert result.investigation and result.investigation["reproduced"] is True
    assert result.investigation["root_cause_status"] == "confirmed"
    assert subprocess.run(repro, cwd=tmp_path).returncode == 0


def test_missing_import_strategy_declines_unknown_symbols_and_existing_imports(tmp_path: Path) -> None:
    _write(tmp_path / "app.py", "def f():\n    return mystery_helper()\n")
    strategy = PythonMissingImportStrategy()
    ctx = RepairContext(root=str(tmp_path), target_files=["app.py"])
    req = RepairRequest(category="undefined_name", description="NameError", output_excerpt="NameError: name 'mystery_helper' is not defined")
    assert strategy.propose(req, ctx) == []
    _write(tmp_path / "app2.py", "import json\n\ndef f():\n    return json.dumps({})\n")
    req2 = RepairRequest(category="undefined_name", description="NameError", target_files=["app2.py"], output_excerpt="NameError: name 'json' is not defined")
    assert strategy.propose(req2, RepairContext(root=str(tmp_path), target_files=["app2.py"])) == []


def test_multi_file_keyword_signature_mismatch_is_reproduced_fixed_and_regression_tested(tmp_path: Path) -> None:
    _write(tmp_path / "pricing.py", "def calculate_total(items, discount=0.0):\n    return round(sum(items) - discount, 2)\n")
    _write(
        tmp_path / "orders.py",
        "from pricing import calculate_total\n\ndef create_order(items, discount_percent):\n    return {'total': calculate_total(items, discount_percent=discount_percent)}\n",
    )
    _write(
        tmp_path / "cart.py",
        "from pricing import calculate_total\nfrom orders import create_order\n\ndef checkout(items, discount_percent):\n    direct = calculate_total(items, discount_percent=discount_percent)\n    order = create_order(items, discount_percent)\n    return {'direct': direct, 'order': order['total']}\n",
    )
    _write(
        tmp_path / "test_checkout.py",
        "from cart import checkout\n\ndef test_checkout_applies_discount():\n    assert checkout([100, 50], 25) == {'direct': 125.0, 'order': 125.0}\n",
    )
    repro = [sys.executable, "-m", "pytest", "-q", "test_checkout.py"]
    before = subprocess.run(repro, cwd=tmp_path, capture_output=True, text=True)
    assert before.returncode != 0 and "discount_percent" in (before.stdout + before.stderr)

    request = RepairRequest(
        category="type_error",
        description="Fix the TypeError caused by stale discount_percent keyword arguments.",
        defect_id="signature-001",
        target_files=["pricing.py", "orders.py", "cart.py"],
        output_excerpt=before.stdout + "\n" + before.stderr,
        metadata={"reproduction_command": repro},
    )
    result = RepairEngine(tmp_path).repair(request, targeted_checks=[repro], broader_checks=[[sys.executable, "-m", "py_compile", "pricing.py", "orders.py", "cart.py"]])
    assert result.status == "repaired", result.to_dict()
    assert result.changed_files == ["cart.py", "orders.py"]
    assert "discount_percent=discount_percent" not in (tmp_path / "cart.py").read_text(encoding="utf-8")
    assert "discount=discount_percent" in (tmp_path / "orders.py").read_text(encoding="utf-8")
    assert "def calculate_total(items, discount=0.0)" in (tmp_path / "pricing.py").read_text(encoding="utf-8")
    assert subprocess.run(repro, cwd=tmp_path).returncode == 0
    assert result.candidate and result.candidate["metadata"]["call_sites"] >= 2
    assert result.investigation and result.investigation["root_cause_status"] == "confirmed"


def test_keyword_strategy_requires_explicit_evidence_and_verification_commands(tmp_path: Path) -> None:
    _write(tmp_path / "pricing.py", "def total(items, discount=0.0):\n    return sum(items) - discount\n")
    _write(tmp_path / "cart.py", "from pricing import total\n\ndef run():\n    return total([1], discount_percent=1)\n")
    strategy = PythonKeywordArgumentStrategy()
    no_evidence = RepairRequest(category="type_error", description="Fix TypeError", target_files=["cart.py"])
    assert strategy.propose(no_evidence, RepairContext(root=str(tmp_path), target_files=["cart.py"])) == []
    request = RepairRequest(category="type_error", description="Fix TypeError", target_files=["cart.py"], output_excerpt="TypeError: total() got an unexpected keyword argument 'discount_percent'")
    candidate = strategy.propose(request, RepairContext(root=str(tmp_path), target_files=["cart.py"]))[0]
    assert candidate.requires_verification_commands is True
    failed = RepairEngine(tmp_path).repair(request)
    assert failed.status == "validation_failed"
    assert "discount_percent=1" in (tmp_path / "cart.py").read_text(encoding="utf-8")


def test_cross_layer_contract_repair_aligns_backend_and_frontend_and_passes_real_http_node_check(tmp_path: Path) -> None:
    _write(
        tmp_path / "contract.json",
        json.dumps({"endpoints": {"/api/order": {"response": {"order_id": "string", "total": "integer"}}}}, indent=2),
    )
    _write(
        tmp_path / "backend" / "app.py",
        textwrap.dedent(
            """
            from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
            import json

            def order_payload(order_id: str, total_cents: int) -> dict:
                return {"order_id": order_id, "total_cents": total_cents}

            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    body = json.dumps(order_payload("A1", 500)).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                def log_message(self, *args):
                    return

            def serve(port=0):
                return ThreadingHTTPServer(("127.0.0.1", port), Handler)
            """
        ).strip()
        + "\n",
    )
    _write(tmp_path / "backend" / "__init__.py", "")
    _write(
        tmp_path / "frontend" / "client.js",
        "export function formatOrder(data) {\n  if (data.total_cents === undefined) throw new Error('missing total');\n  return `${data.order_id}: ${data.total_cents}`;\n}\n",
    )
    _write(
        tmp_path / "test_cross_layer.py",
        textwrap.dedent(
            """
            import json, subprocess, threading
            from backend.app import serve

            def test_frontend_consumes_contract_response():
                server = serve(0)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    port = server.server_address[1]
                    script = (
                        "import('./frontend/client.js').then(async m => {"
                        "const r = await fetch('http://127.0.0.1:%d/api/order');"
                        "const d = await r.json();"
                        "if (!('total' in d)) throw new Error('contract field total missing');"
                        "if (m.formatOrder(d) !== 'A1: 500') throw new Error('bad render: ' + m.formatOrder(d));"
                        "})"
                    ) % port
                    done = subprocess.run(['node', '--input-type=module', '-e', script], cwd='.', capture_output=True, text=True, timeout=30)
                    assert done.returncode == 0, done.stdout + done.stderr
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=5)
            """
        ).strip()
        + "\n",
    )
    node = "node" + (".exe" if os.name == "nt" else "")
    repro = [sys.executable, "-m", "pytest", "-q", "test_cross_layer.py"]
    before = subprocess.run(repro, cwd=tmp_path, capture_output=True, text=True)
    assert before.returncode != 0, "fixture must reproduce the cross-layer contract mismatch first"

    strategy = CrossLayerContractStrategy()
    candidate = strategy.propose(RepairRequest(category="api_contract", description="Align API contract across backend and frontend."), RepairContext(root=str(tmp_path)))[0]
    assert {op.path for op in candidate.operations} == {"backend/app.py", "frontend/client.js"}
    assert candidate.requires_verification_commands is True

    result = RepairEngine(tmp_path).repair(
        RepairRequest(category="api_contract", description="Align API contract across backend and frontend.", defect_id="contract-001", metadata={"reproduction_command": repro}),
        targeted_checks=[repro],
    )
    assert result.status == "repaired", result.to_dict()
    assert set(result.changed_files) == {"backend/app.py", "frontend/client.js"}
    assert '"total": total_cents' in (tmp_path / "backend" / "app.py").read_text(encoding="utf-8")
    assert "data.total" in (tmp_path / "frontend" / "client.js").read_text(encoding="utf-8")
    assert "total_cents" not in (tmp_path / "frontend" / "client.js").read_text(encoding="utf-8")
    assert subprocess.run(repro, cwd=tmp_path).returncode == 0
    assert node  # runtime was exercised by the integration test above
