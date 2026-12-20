"""MCP stdio server tests using direct handler calls and a real subprocess pipe."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from neuroforge.mcp import TOOL_SCHEMAS, McpServer


def test_mcp_initialize_list_tools_notifications_and_errors(copy_sample_django: Path) -> None:
    server = McpServer(copy_sample_django, python=sys.executable)
    init = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}}})
    assert init and init["result"]["protocolVersion"] == "2025-06-18"
    assert init["result"]["serverInfo"]["name"] == "neuroforge" and "tools" in init["result"]["capabilities"]
    assert server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert server.handle_message({"jsonrpc": "2.0", "id": "p", "method": "ping"}) == {"jsonrpc": "2.0", "id": "p", "result": {}}
    listed = server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    expected_tools = {"plan", "analyze", "impact", "verify", "memory_search", "record_decision", "tech_recommend", "research_latest", "inspect", "repair", "improve", "resume", "mission_status", "maturity"}
    assert listed and {t["name"] for t in listed["result"]["tools"]} == expected_tools
    assert set(TOOL_SCHEMAS) == {t["name"] for t in listed["result"]["tools"]}
    for tool in listed["result"]["tools"]:
        assert tool["inputSchema"]["type"] == "object" and tool["description"]
    assert server.handle_message({"jsonrpc": "2.0", "id": 3, "method": "unknown/method"})["error"]["code"] == -32601
    assert server.handle_message({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"arguments": {}}})["error"]["code"] == -32602
    assert server.handle_message({"jsonrpc": "2.0", "id": 5, "method": "nope"})["error"]["code"] == -32601
    bad = server.handle_message({"jsonrpc": "1.0", "id": 6, "method": "ping"})
    assert bad["error"]["code"] == -32600


def test_mcp_tool_calls_validate_arguments_and_invoke_real_cli(copy_sample_django: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("NEUROFORGE_HOME", str(home))
    server = McpServer(copy_sample_django, python=sys.executable)

    def call(tool_id: int, name: str, arguments: dict) -> dict:
        response = server.handle_message({"jsonrpc": "2.0", "id": tool_id, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        assert response is not None and "result" in response
        return response["result"]

    invalid = call(1, "plan", {})
    assert invalid["isError"] is True and "Invalid arguments" in invalid["content"][0]["text"]
    unknown = call(2, "does_not_exist", {})
    assert unknown["isError"] is True and "Unknown tool" in unknown["content"][0]["text"]
    extra = call(3, "analyze", {"unexpected": 1})
    assert extra["isError"] is True

    analyzed = call(4, "analyze", {})
    assert analyzed["isError"] is False
    data = json.loads(analyzed["content"][0]["text"])
    assert data["overview"]["file_count"] >= 8 and "Django" in data["architecture"]["stack"]

    report = call(5, "plan", {"request": "Only report the architecture; do not modify any files."})
    assert report["isError"] is False
    plan = json.loads(report["content"][0]["text"])
    assert plan["mode"] == "report" and plan["blueprint"]["mode"] == "report"
    assert plan["gate"] is None and plan["sections"]["context"]["total_chars"] <= 48000

    impact = call(6, "impact", {"files": ["payments/services.py"], "depth": 3})
    assert impact["isError"] is False and "payments/views.py" in impact["content"][0]["text"]

    decision = call(7, "record_decision", {"title": "Use MCP test", "decision": "Expose the same CLI tools over stdio JSON-RPC."})
    assert decision["isError"] is False
    expected_adr = copy_sample_django / ".neuroforge" / "memory" / "decisions" / "adr-0001.json"
    assert expected_adr.exists()
    memory = call(8, "memory_search", {"query": "MCP"})
    assert memory["isError"] is False and len(json.loads(memory["content"][0]["text"])) >= 1

    tech = call(9, "tech_recommend", {"layer": "database", "product": "fintech"})
    assert tech["isError"] is False and "PostgreSQL" in tech["content"][0]["text"]
    research = call(10, "research_latest", {"limit": 3})
    assert research["isError"] is False and isinstance(json.loads(research["content"][0]["text"]), list)
    verify = call(11, "verify", {"test_cmd": f'"{sys.executable}" -c "print(1)"', "label": "mcp-test"})
    assert verify["isError"] is False
    gate = json.loads(verify["content"][0]["text"])
    assert gate["status"] == "PASS" and Path(gate["evidence_file"]).exists()

    inspected = call(12, "inspect", {})
    assert inspected["isError"] is False
    mission_payload = json.loads(inspected["content"][0]["text"])
    assert mission_payload["mission"]["mode"] == "report" and mission_payload["mission"]["state"] == "COMPLETED"
    assert mission_payload["mission"]["outcome"] == "report_complete"
    status_call = call(13, "mission_status", {})
    assert status_call["isError"] is False
    status_payload = json.loads(status_call["content"][0]["text"])
    assert status_payload["mission"]["id"] == mission_payload["mission"]["id"]
    maturity_call = call(14, "maturity", {})
    assert maturity_call["isError"] is False
    maturity_payload = json.loads(maturity_call["content"][0]["text"])
    assert any(row["adapter_id"] == "python" for row in maturity_payload["adapters"])


def test_mcp_stdio_subprocess_roundtrip(copy_sample_django: Path, tmp_path: Path) -> None:
    env = {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "NEUROFORGE_HOME": str(tmp_path / "home"), "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", ""), "PATH": __import__("os").environ.get("PATH", "")}
    proc = subprocess.Popen(
        [sys.executable, "-m", "neuroforge.mcp", "--project", str(copy_sample_django), "--python", sys.executable],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
    )
    try:
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "impact", "arguments": {"files": ["payments/services.py"]}}},
        ]
        payload = "".join(json.dumps(item) + "\n" for item in requests)
        stdout, stderr = proc.communicate(payload, timeout=90)
        lines = [line for line in stdout.splitlines() if line.strip()]
        assert len(lines) == 3, (stdout, stderr)
        responses = [json.loads(line) for line in lines]
        assert responses[0]["id"] == 1 and responses[0]["result"]["serverInfo"]["name"] == "neuroforge"
        assert len(responses[1]["result"]["tools"]) == len(TOOL_SCHEMAS) == 14
        assert responses[2]["id"] == 3 and responses[2]["result"]["isError"] is False and "payments/views.py" in responses[2]["result"]["content"][0]["text"]
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
