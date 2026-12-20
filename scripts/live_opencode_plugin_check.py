"""Live OpenCode V2 plugin validation against a scripted local model server.

This starts a real installed OpenCode process in an isolated temporary config
directory, installs the NeuroForge plugin with the real installer, and drives
representative tools (analyze, report/debug planning, impact, verify success
and failure, ADR/memory/tech/research and invalid-argument handling) through a
local OpenAI-compatible mock model server. No paid model or real credentials
are used, and the user's global OpenCode config is never modified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
MARKER_RE = re.compile(r"\[NF_LIVE:([a-z_]+)\]")


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def find_opencode() -> Path:
    candidates: list[Path] = []
    env = os.environ.get("OPENCODE_BIN")
    if env:
        candidates.append(Path(env))
    found = shutil.which("opencode")
    if found:
        candidates.append(Path(found))
    candidates += [
        Path.home() / ".opencode" / "bin" / "opencode.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "opencode" / "opencode.exe",
    ]
    runtime_root = Path(os.environ.get("APPDATA", "")) / "OpenBot" / "provider-runtimes" / "opencode"
    if runtime_root.exists():
        candidates += sorted(runtime_root.rglob("opencode.exe"), reverse=True)
        candidates += sorted(runtime_root.rglob("opencode"), reverse=True)
    for candidate in candidates:
        try:
            if candidate and candidate.is_file():
                return candidate
        except OSError:
            continue
    raise FileNotFoundError("OpenCode executable not found; pass --opencode or set OPENCODE_BIN")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _scenarios(python: str) -> dict[str, dict[str, Any]]:
    verify_cmd = f'"{python}" -c "print(\'live-ok\')"'
    return {
        "inspect": {
            "title": "Inspect architecture with neuroforge_analyze",
            "prompt": "Use the neuroforge tools to inspect this project's architecture and report the detected stack. [NF_LIVE:inspect]",
            "steps": [{"tool": "neuroforge_analyze", "arguments": {}}, {"text": "LIVE_DONE: analyzed the architecture with NeuroForge."}],
        },
        "report": {
            "title": "Report-only plan from neuroforge_plan",
            "prompt": "Use neuroforge to analyse only, without changing any files. [NF_LIVE:report]",
            "steps": [
                {"tool": "neuroforge_plan", "arguments": {"request": "Only analyze and report the architecture; do not modify any files."}},
                {"text": "LIVE_DONE: report-only plan produced."},
            ],
        },
        "debug": {
            "title": "Debug-mode plan for a defect question",
            "prompt": "Use neuroforge to investigate a bug report. [NF_LIVE:debug]",
            "steps": [
                {"tool": "neuroforge_plan", "arguments": {"request": "Why does checkout return HTTP 500 after payment? Investigate the root cause."}},
                {"text": "LIVE_DONE: debug plan produced."},
            ],
        },
        "impact": {
            "title": "Impact analysis for payments/services.py",
            "prompt": "Check the blast radius of changing payments/services.py with neuroforge_impact. [NF_LIVE:impact]",
            "steps": [
                {"tool": "neuroforge_impact", "arguments": {"files": ["payments/services.py"], "depth": 3}},
                {"text": "LIVE_DONE: impact analysis produced."},
            ],
        },
        "verify": {
            "title": "Real verification pass through neuroforge_verify",
            "prompt": "Verify real evidence with neuroforge_verify. [NF_LIVE:verify]",
            "steps": [
                {"tool": "neuroforge_verify", "arguments": {"test_cmd": verify_cmd, "label": "opencode-live"}},
                {"text": "LIVE_DONE: verification evidence recorded."},
            ],
        },
        "verify_fail": {
            "title": "Failing verification is reported as FAIL, not pass",
            "prompt": "Run verification with a failing command using neuroforge_verify. [NF_LIVE:verify_fail]",
            "steps": [
                {"tool": "neuroforge_verify", "arguments": {"test_cmd": f'"{python}" -c "import sys; sys.exit(3)"', "label": "opencode-live-fail"}},
                {"text": "LIVE_DONE: failing verification reported."},
            ],
        },
        "workflow": {
            "title": "ADR, memory, technology and research tools",
            "prompt": "Use neuroforge tools to record a decision, get a database recommendation, search memory and read research. [NF_LIVE:workflow]",
            "steps": [
                {"tool": "neuroforge_record_decision", "arguments": {"title": "Live OpenCode plugin ADR", "decision": "Use the dependency-free NeuroForge plugin with direct V2 tools.", "context": "Live host validation"}},
                {"tool": "neuroforge_tech_recommend", "arguments": {"layer": "database", "product": "fintech"}},
                {"tool": "neuroforge_memory_search", "arguments": {"query": "Live OpenCode plugin", "limit": 5}},
                {"tool": "neuroforge_research_latest", "arguments": {"limit": 3}},
                {"text": "LIVE_DONE: memory, decision, tech and research tools worked."},
            ],
        },
        "mission": {
            "title": "Autonomous read-only inspect mission and persisted status tools",
            "prompt": "Run the read-only neuroforge_inspect mission, then read neuroforge_mission_status for the latest mission. [NF_LIVE:mission]",
            "steps": [
                {"tool": "neuroforge_inspect", "arguments": {"request": "Inspect this project without editing files."}},
                {"tool": "neuroforge_mission_status", "arguments": {}},
                {"text": "LIVE_DONE: inspect mission persisted and status returned."},
            ],
        },
        "invalid_args": {
            "title": "Invalid tool arguments must be rejected cleanly",
            "prompt": "Call neuroforge_plan with missing arguments to check error handling. [NF_LIVE:invalid_args]",
            "steps": [{"tool": "neuroforge_plan", "arguments": {}}, {"text": "LIVE_DONE: invalid arguments handled without crashing."}],
        },
    }


class MockState:
    def __init__(self, scenarios: dict[str, dict[str, Any]]) -> None:
        self.scenarios = scenarios
        self.lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []
        self.attempts: dict[str, int] = {}
        self.tool_results: dict[str, list[dict[str, Any]]] = {}
        self.assistant_texts: dict[str, list[str]] = {}
        self.available_tools: list[str] = []


def _normalize_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
            else:
                parts.append(json.dumps(item, ensure_ascii=False))
        return "\n".join(parts)
    return json.dumps(content, ensure_ascii=False)


def _find_scenario(messages: list[dict[str, Any]]) -> str | None:
    for message in messages:
        match = MARKER_RE.search(_normalize_content(message.get("content")))
        if match:
            return match.group(1)
    return None


def _write_sse(handler: BaseHTTPRequestHandler, chunks: list[dict[str, Any]]) -> None:
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Cache-Control", "no-cache")
    handler.send_header("Connection", "close")
    handler.end_headers()
    for chunk in chunks:
        handler.wfile.write(("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n").encode("utf-8"))
        handler.wfile.flush()
    handler.wfile.write(b"data: [DONE]\n\n")
    handler.wfile.flush()


def _text_chunks(text: str, model: str) -> list[dict[str, Any]]:
    cid = f"chatcmpl-{int(time.time() * 1000)}"
    created = int(time.time())
    return [
        {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [{"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": None}]},
        {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 12, "completion_tokens": max(1, len(text) // 4), "total_tokens": 12 + max(1, len(text) // 4)}},
    ]


def _tool_chunks(call_id: str, tool_name: str, arguments: dict[str, Any], model: str) -> list[dict[str, Any]]:
    cid = f"chatcmpl-{int(time.time() * 1000)}"
    created = int(time.time())
    args_text = json.dumps(arguments, ensure_ascii=False)
    return [
        {
            "id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
            "choices": [{"index": 0, "delta": {"role": "assistant", "content": None, "tool_calls": [{"index": 0, "id": call_id, "type": "function", "function": {"name": tool_name, "arguments": args_text}}]}, "finish_reason": None}],
        },
        {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28}},
    ]


class MockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return None

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            self._send_json({"object": "list", "data": [{"id": "mock-tool", "object": "model"}]})
        else:
            self._send_json({"ok": True})

    def do_POST(self) -> None:  # noqa: N802
        state: MockState = self.server.state  # type: ignore[attr-defined]
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json({"error": {"message": "bad json"}}, 400)
            return
        model = str(body.get("model") or "mock-tool")
        tools = body.get("tools") or []
        tool_names = [(tool.get("function") or tool).get("name") for tool in tools if isinstance(tool, dict)]
        messages = body.get("messages") or []
        scenario = _find_scenario(messages)
        main_request = any(isinstance(name, str) and name.startswith("neuroforge_") for name in tool_names)
        if not main_request:
            # Title generation or any auxiliary text request.
            _write_sse(self, _text_chunks(state.scenarios[scenario]["title"] if scenario in state.scenarios else "Title", model))
            return
        if scenario is None or scenario not in state.scenarios:
            _write_sse(self, _text_chunks("UNKNOWN_SCENARIO", model))
            return
        with state.lock:
            step_index = state.attempts.get(scenario, 0)
            state.attempts[scenario] = step_index + 1
            if not state.available_tools:
                state.available_tools = sorted(name for name in tool_names if isinstance(name, str))
            # Extract tool results from messages (role=tool); keep assistant text too.
            results: list[dict[str, Any]] = []
            texts: list[str] = []
            for message in messages:
                role = message.get("role")
                if role == "tool":
                    results.append({"tool_call_id": message.get("tool_call_id"), "name": message.get("name"), "content": _normalize_content(message.get("content"))[:12000]})
                elif role == "assistant" and message.get("content"):
                    texts.append(_normalize_content(message.get("content")))
            state.tool_results[scenario] = results
            state.assistant_texts[scenario] = texts
            state.requests.append({"scenario": scenario, "step": step_index + 1, "tool_names": tool_names, "tool_result_count": len(results)})
        steps = state.scenarios[scenario]["steps"]
        step = steps[min(step_index, len(steps) - 1)]
        if "tool" in step:
            call_id = f"call_{scenario}_{step_index + 1}"
            _write_sse(self, _tool_chunks(call_id, step["tool"], step.get("arguments") or {}, model))
        else:
            _write_sse(self, _text_chunks(step["text"], model))


def _hash_sources(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if rel.startswith(".neuroforge/") or "/.neuroforge/" in f"/{rel}":
            continue
        if any(part in {"__pycache__", ".pytest_cache"} for part in path.relative_to(root).parts):
            continue
        try:
            result[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            continue
    return result


def _tool_payloads(results: list[dict[str, Any]]) -> list[Any]:
    parsed: list[Any] = []
    for item in results:
        text = item.get("content", "")
        try:
            parsed.append(json.loads(text))
        except json.JSONDecodeError:
            parsed.append(text)
    return parsed


def _isolated_env(cfg_root: Path, tmp: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("OPENCODE")}
    env.update(
        {
            "XDG_CONFIG_HOME": str(cfg_root),
            "XDG_DATA_HOME": str(tmp / "data"),
            "XDG_CACHE_HOME": str(tmp / "cache"),
            "XDG_STATE_HOME": str(tmp / "state"),
            "HOME": str(tmp),
            "USERPROFILE": str(tmp),
            "MOCK_API_KEY": "mock-local-only",
            "NEUROFORGE_HOME": str(tmp / "nf-home"),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
        }
    )
    return env


def _probe_plugin_list(opencode: Path, env: dict[str, str], cwd: Path, timeout: int = 35) -> dict[str, Any]:
    import base64

    port = _free_port()
    proc = subprocess.Popen(
        [str(opencode), "serve", "--hostname", "127.0.0.1", "--port", str(port)],
        cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
    )
    base = f"http://127.0.0.1:{port}"
    password = ""

    def read_stdout() -> None:
        nonlocal password
        try:
            for line in proc.stdout:  # type: ignore[union-attr]
                if line.startswith("server password"):
                    password = line.strip().split()[-1]
        except Exception:
            return

    threading.Thread(target=read_stdout, daemon=True).start()
    payload: Any = None
    error = ""
    matched: list[Any] = []
    auth = {"Authorization": "Basic " + base64.b64encode(("opencode:" + password).encode()).decode()}
    try:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if proc.poll() is not None:
                error = f"server exited early with code {proc.returncode}"
                break
            if password:
                auth = {"Authorization": "Basic " + base64.b64encode(("opencode:" + password).encode()).decode()}
                try:
                    request = urllib.request.Request(base + "/api/plugin", headers=auth)
                    with urllib.request.urlopen(request, timeout=3) as response:
                        payload = json.loads(response.read(3_000_000).decode("utf-8", errors="replace"))
                        matched = _extract_plugin(payload)
                        if matched:
                            break
                except Exception:
                    pass
            time.sleep(0.4)
        if not matched and not error:
            error = "server did not list the neuroforge plugin within timeout" if payload is not None else "server did not answer /api/plugin within timeout"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    return {"payload": payload, "error": error, "matched": matched}


def _extract_plugin(payload: Any) -> list[dict[str, Any]]:
    items: list[Any] = []
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        data = payload.get("data", payload)
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            for key in ("plugins", "items", "list"):
                if isinstance(data.get(key), list):
                    items = data[key]
                    break
    matched = []
    for item in items:
        if isinstance(item, dict) and "neuroforge" in json.dumps(item, ensure_ascii=False).lower():
            matched.append(item)
    return matched


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--opencode", default="")
    parser.add_argument("--output", default=str(REPO / "docs" / "evidence" / "opencode_live_validation.json"))
    parser.add_argument("--skip-serve-probe", action="store_true")
    args = parser.parse_args()

    opencode = Path(args.opencode) if args.opencode else find_opencode()
    version = subprocess.run([str(opencode), "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
    work_root = Path(tempfile.mkdtemp(prefix="nf-opencode-live-"))
    cfg_root = work_root / "config"
    cfg = cfg_root / "opencode"
    cfg.mkdir(parents=True)
    scenarios = _scenarios(PYTHON)
    state = MockState(scenarios)
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    server.daemon_threads = True
    server.state = state  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    env = _isolated_env(cfg_root, work_root)
    evidence: dict[str, Any] = {
        "generated_at": _now(),
        "opencode_binary": str(opencode),
        "opencode_version": version,
        "host_isolated": True,
        "notes": "Isolated temporary OpenCode config and mock OpenAI-compatible model server; no paid model or real API credentials were used.",
        "installer": {},
        "plugin_list_probe": {},
        "scenarios": [],
        "all_passed": False,
    }
    ok = True
    try:
        install = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(REPO / "integrations" / "opencode" / "install.ps1"), "-OpenCodeConfig", str(cfg), "-PythonExe", PYTHON, "-Json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
        try:
            install_data = json.loads(install.stdout)
        except json.JSONDecodeError:
            install_data = {"raw": install.stdout[-1000:], "stderr": install.stderr[-500:]}
        evidence["installer"] = {"returncode": install.returncode, "ok": bool(install_data.get("ok")), "plugin_version": install_data.get("plugin_version"), "python": install_data.get("python"), "validation": install_data.get("validation"), "opencode_config_untouched": install_data.get("opencode_config_untouched")}
        if install.returncode != 0 or not install_data.get("ok"):
            evidence["installer_error"] = install.stderr[-500:]
            ok = False
        config = {
            "$schema": "https://opencode.ai/config.json",
            "providers": {
                "mock": {
                    "name": "Mock Local Model",
                    "env": ["MOCK_API_KEY"],
                    "package": "@opencode/ai/providers/openai-compatible",
                    "settings": {"baseURL": base_url + "/v1"},
                    "models": {"mock-tool": {"name": "NeuroForge Live Mock"}},
                }
            },
            "model": "mock/mock-tool",
        }
        (cfg / "opencode.jsonc").write_text(json.dumps(config, indent=2), encoding="utf-8")
        seed_project = work_root / "seed_project"
        shutil.copytree(REPO / "examples" / "sample_django", seed_project, ignore=shutil.ignore_patterns(".neuroforge", "__pycache__", "*.pyc"))
        # Seed the isolated global research archive with one valid item for research_latest.
        items_dir = work_root / "nf-home" / "research" / "items"
        items_dir.mkdir(parents=True, exist_ok=True)
        (items_dir / "live-validation-item.json").write_text(json.dumps({
            "id": "live-validation-item", "title": "Idempotency keys for payment APIs", "link": "https://example.org/idempotency",
            "published": "2026-12-20", "summary": "Store payment idempotency keys with durable results.", "source": "Live Validation Feed",
            "category": "payments", "tags": ["payments", "idempotency"], "fetched_at": "2026-12-20T00:00:00Z",
            "relevance_score": 5.5, "relevance_label": "high", "matched_tags": ["payments"], "trust": "unverified",
        }, ensure_ascii=False), encoding="utf-8")

        if not args.skip_serve_probe:
            probe = _probe_plugin_list(opencode, env, seed_project)
            matched = probe["matched"]
            evidence["plugin_list_probe"] = {"error": probe["error"], "matched": matched[:3], "raw_type": type(probe["payload"]).__name__}
            if not matched:
                evidence["plugin_list_probe"]["raw_excerpt"] = json.dumps(probe["payload"], ensure_ascii=False)[:1500] if probe["payload"] is not None else ""
                ok = False

        for scenario_id, scenario in scenarios.items():
            project = work_root / f"project-{scenario_id}"
            shutil.copytree(seed_project, project)
            before = _hash_sources(project)
            started = time.perf_counter()
            completed = subprocess.run(
                [str(opencode), "run", "--standalone", "--format", "json", "--model", "mock/mock-tool", "--auto", scenario["prompt"]],
                cwd=str(project), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=150,
            )
            duration_ms = int((time.perf_counter() - started) * 1000)
            after = _hash_sources(project)
            results = state.tool_results.get(scenario_id, [])
            payloads = _tool_payloads(results)
            final_text = "\n".join(state.assistant_texts.get(scenario_id, []))
            checks: dict[str, bool] = {}
            notes: list[str] = []
            if scenario_id == "inspect":
                parsed = [p for p in payloads if isinstance(p, dict)]
                checks["run_exit_zero"] = completed.returncode == 0
                checks["analyze_returned_overview"] = any("overview" in p for p in parsed)
                checks["stack_contains_django"] = any("Django" in (p.get("architecture", {}).get("stack") or []) for p in parsed if isinstance(p.get("architecture"), dict))
                checks["no_source_changes"] = before == after
            elif scenario_id == "report":
                parsed = [p for p in payloads if isinstance(p, dict)]
                plan = next((p for p in parsed if "blueprint" in p), {})
                checks["run_exit_zero"] = completed.returncode == 0
                checks["mode_is_report"] = str(plan.get("mode")) == "report" and str((plan.get("blueprint") or {}).get("mode")) == "report"
                checks["gate_is_none_in_report"] = plan.get("gate") is None
                checks["no_source_changes"] = before == after
            elif scenario_id == "debug":
                plan = next((p for p in payloads if isinstance(p, dict) and "blueprint" in p), {})
                checks["run_exit_zero"] = completed.returncode == 0
                checks["mode_is_debug"] = str(plan.get("mode")) == "debug" and str((plan.get("blueprint") or {}).get("mode")) == "debug"
                checks["root_cause_signals_present"] = bool((plan.get("blueprint") or {}).get("steps"))
                raw_debug = results[0]["content"] if results else ""
                notes.append(f"payload_types={[type(p).__name__ for p in payloads]}, plan_keys={list(plan.keys())[:8]}, raw_len={len(raw_debug)}, raw_head={raw_debug[:40]!r}, raw_tail={raw_debug[-140:]!r}")
            elif scenario_id == "impact":
                raw_impact = next((p for p in payloads if isinstance(p, dict) and ("report" in p or "direct_dependents" in p)), {})
                report = raw_impact.get("report") if isinstance(raw_impact.get("report"), dict) else raw_impact
                dependents = set(report.get("direct_dependents") or []) | set(report.get("transitive_dependents") or [])
                checks["run_exit_zero"] = completed.returncode == 0
                checks["payments_views_dependent"] = "payments/views.py" in dependents
                checks["api_boundary_risk_reason"] = any("API boundary" in reason or "HTTP route" in reason for reason in (report.get("risk_reasons") or []))
            elif scenario_id == "verify":
                gate = next((p for p in payloads if isinstance(p, dict) and "gate" in p), {})
                evidence_file = gate.get("evidence_file") or ""
                checks["run_exit_zero"] = completed.returncode == 0
                checks["gate_pass"] = gate.get("status") == "PASS"
                checks["evidence_file_exists"] = bool(evidence_file) and Path(evidence_file).exists()
                checks["tests_executed_check_present"] = any("tests executed and passed" in str(check.get("name")) and check.get("status") == "passed" for check in ((gate.get("gate") or {}).get("checks") or []))
            elif scenario_id == "verify_fail":
                gate = next((p for p in payloads if isinstance(p, dict) and "gate" in p), {})
                evidence_file = gate.get("evidence_file") or ""
                checks["run_completed"] = completed.returncode == 0
                checks["gate_is_fail"] = gate.get("status") == "FAIL"
                checks["evidence_file_exists"] = bool(evidence_file) and Path(evidence_file).exists()
            elif scenario_id == "workflow":
                adr_path = project / ".neuroforge" / "memory" / "decisions" / "adr-0001.json"
                dec = next((p for p in payloads if isinstance(p, dict) and "id" in p and str(p.get("id", "")).startswith("adr-")), {})
                tech = next((p for p in payloads if isinstance(p, dict) and "recommendation" in p), {})
                mem = next((p for p in payloads if isinstance(p, list) and p and isinstance(p[0], dict) and "category" in p[0]), [])
                research = next((p for p in payloads if isinstance(p, list) and p and isinstance(p[0], dict) and "relevance_score" in p[0]), [])
                checks["run_exit_zero"] = completed.returncode == 0
                checks["adr_file_created"] = adr_path.exists() and dec.get("id") == "adr-0001"
                checks["tech_recommends_postgresql"] = "PostgreSQL" in json.dumps(tech, ensure_ascii=False)
                checks["memory_search_finds_adr"] = any("Live OpenCode plugin ADR" in json.dumps(hit, ensure_ascii=False) for hit in mem)
                checks["research_latest_returns_item"] = any("Idempotency keys" in json.dumps(item, ensure_ascii=False) for item in research)
            elif scenario_id == "mission":
                inspected = next((p for p in payloads if isinstance(p, dict) and p.get("workflow") == "inspect" and p.get("mission_id")), {})
                status_payload = next((p for p in payloads if isinstance(p, dict) and p.get("mission_id") == inspected.get("mission_id") and "events" in p), {})
                checks["run_exit_zero"] = completed.returncode == 0
                checks["inspect_mission_completed_read_only"] = inspected.get("state") == "COMPLETED" and inspected.get("mode") == "report" and inspected.get("outcome") == "report_complete"
                checks["status_returns_same_mission"] = bool(inspected.get("mission_id")) and status_payload.get("mission_id") == inspected.get("mission_id")
                checks["live_task_graph_returned"] = bool(status_payload.get("tasks")) and bool(status_payload.get("transitions"))
                checks["no_source_changes"] = before == after
            elif scenario_id == "invalid_args":
                # OpenCode validates tool arguments against the plugin schema. The model-visible follow-up should contain a validation error,
                # the run should not hang, and the CLI plugin must not execute a destructive action.
                checks["run_completed_cleanly"] = completed.returncode == 0
                followups = state.tool_results.get(scenario_id, [])
                combined = final_text + "\n" + "\n".join(str(item.get("content", "")) for item in followups)
                checks["no_crash_in_transcript"] = "Exception" not in combined and "Traceback" not in combined
                checks["error_visible_or_rejected"] = bool(re.search(r"invalid|required|argument|error|validation|missing", combined, re.IGNORECASE)) or completed.returncode != 0
                checks["source_unchanged"] = before == after
            if not checks or not all(checks.values()):
                ok = False
            evidence["scenarios"].append(
                {
                    "id": scenario_id,
                    "title": scenario["title"],
                    "passed": bool(checks) and all(checks.values()),
                    "checks": checks,
                    "returncode": completed.returncode,
                    "duration_ms": duration_ms,
                    "requests": [req for req in state.requests if req["scenario"] == scenario_id],
                    "tool_results": [{"name": item.get("name"), "excerpt": str(item.get("content", ""))[:500]} for item in results],
                    "assistant_final_excerpt": final_text[-400:],
                    "stderr_excerpt": completed.stderr[-400:] if completed.returncode != 0 else "",
                    "notes": notes,
                }
            )
        evidence["available_tools"] = state.available_tools
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        evidence["all_passed"] = ok
        evidence["completed_at"] = _now()
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        md_path = out_path.with_suffix(".md")
        lines = [
            "# Live OpenCode V2 Plugin Validation",
            "",
            f"- **Generated:** {evidence['generated_at']}  •  **OpenCode:** `{version}`  •  **All passed:** `{ok}`",
            f"- **Isolation:** {evidence['notes']}",
            f"- **Installer:** ok={evidence['installer'].get('ok')}, plugin={evidence['installer'].get('plugin_version')}, python={evidence['installer'].get('python')}",
            f"- **Plugin list probe:** {'loaded' if evidence['plugin_list_probe'].get('matched') else evidence['plugin_list_probe'].get('error') or 'not found'}",
            f"- **Tools visible to model:** {', '.join(evidence.get('available_tools', []))}",
            "",
            "| Scenario | Passed | Checks | Duration ms |",
            "|---|---|---|---:|",
        ]
        for item in evidence["scenarios"]:
            failed_checks = [name for name, value in item["checks"].items() if not value]
            lines.append(f"| {item['id']} | {'PASS' if item['passed'] else 'FAIL'} | {len(item['checks']) - len(failed_checks)}/{len(item['checks'])}{' — failed: ' + ', '.join(failed_checks) if failed_checks else ''} | {item['duration_ms']} |")
        lines += ["", "_Raw evidence with checks and tool-result excerpts: `" + out_path.name + "`._", ""]
        md_path.write_text("\n".join(lines), encoding="utf-8")
        shutil.rmtree(work_root, ignore_errors=True)
    print(json.dumps({"all_passed": ok, "evidence": str(out_path), "scenarios": {item["id"]: item["passed"] for item in evidence["scenarios"]}}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
