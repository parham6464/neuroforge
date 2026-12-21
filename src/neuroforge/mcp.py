"""Dependency-free MCP (Model Context Protocol) stdio server exposing NeuroForge tools.

Protocol: newline-delimited JSON-RPC 2.0 on stdin/stdout. Tool calls shell out
to the project's real NeuroForge CLI with an argument array (no shell), so the
same permission/QGate logic used by every other host applies here too.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from . import __version__
from .llm.tools import SchemaValidationError, validate_json

MAX_CONTENT_CHARS = 50000
_PROTOCOL_VERSIONS = {"2024-11-05", "2025-03-26", "2025-06-18"}

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "plan": {
        "description": "Analyse an engineering request BEFORE changing code: selects Report, Debug or Full Engineering mode, discovers implicit product requirements, maps change impact, retrieves cited knowledge and drafts a blueprint with acceptance criteria and quality-gate state. Read-only: modifies no source files.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "request": {"type": "string", "minLength": 1, "description": "The user's request, in Persian or English, including all constraints."},
                "mode": {"type": "string", "enum": ["report", "debug", "full_engineering"], "description": "Optional explicit mode override."},
                "run_tests": {"type": "boolean", "description": "Run configured test/lint commands and record evidence. Never executes in Report mode."},
                "test_cmd": {"type": "string", "description": "Optional test command override."},
            },
            "required": ["request"],
            "additionalProperties": False,
        },
    },
    "analyze": {
        "description": "Index the project and return its architecture map, detected stack, routes, models, test files and dependency graph. No source files are modified.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "impact": {
        "description": "Analyse the blast radius of changing files or symbols: direct/transitive dependents, affected routes, models, tests, risk level and migration hint.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "files": {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 1, "maxItems": 30},
                "symbols": {"type": "array", "items": {"type": "string"}, "maxItems": 20},
                "depth": {"type": "integer", "minimum": 1, "maximum": 6},
            },
            "required": ["files"],
            "additionalProperties": False,
        },
    },
    "verify": {
        "description": "Run real verification (test command, optional lint, secret/static scan, optional real-browser audit) and evaluate the Quality Gate. Exit status PASS is the only passing result. Saves evidence under .neuroforge/evidence.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "test_cmd": {"type": "string"},
                "lint_cmd": {"type": "string"},
                "url": {"type": "string"},
                "label": {"type": "string"},
                "require_tests": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
    },
    "memory_search": {
        "description": "Search project memory (decisions, failures, architecture, past sessions) for relevant prior knowledge.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    "record_decision": {
        "description": "Record an Architecture Decision Record (ADR) in project memory when a significant architectural or technology decision is made.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "minLength": 1},
                "decision": {"type": "string", "minLength": 1},
                "context": {"type": "string"},
                "topic": {"type": "string"},
                "affected_files": {"type": "array", "items": {"type": "string"}},
                "sources": {"type": "array", "items": {"type": "string"}},
                "supersedes": {"type": "string"},
            },
            "required": ["title", "decision"],
            "additionalProperties": False,
        },
    },
    "tech_recommend": {
        "description": "Get a context-aware technology recommendation with weighted comparison and Technology Decision Record. Scores are curated engineering judgements, not benchmarks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "layer": {"type": "string", "enum": ["backend", "frontend", "mobile", "database", "infrastructure"]},
                "product": {"type": "string", "enum": ["ecommerce", "fintech", "saas", "content", "mobile", "internal"]},
                "current": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["layer", "product"],
            "additionalProperties": False,
        },
    },
    "research_latest": {
        "description": "Read the latest archived AI/engineering research items (global archive, separate from project memory). Verify at the original source before adopting.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 30},
            },
            "additionalProperties": False,
        },
    },
    "inspect": {
        "description": "Run a read-only Report Mode mission: weighted technology discovery, static risks, dependencies and test needs, with an evidence-backed engineering report. Never edits project source.",
        "inputSchema": {
            "type": "object",
            "properties": {"request": {"type": "string", "minLength": 1, "description": "What to inspect (default: Inspect this project.)."}},
            "additionalProperties": False,
        },
    },
    "repair": {
        "description": "Run a bounded Debug Mode mission: discover/reproduce defects, apply only evidence-backed semantic repairs in declared files, validate, roll back on failure, independently review and verify.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "request": {"type": "string", "minLength": 1, "description": "Specific problem or short ordinary request."},
                "max_repairs": {"type": "integer", "minimum": 0, "maximum": 12},
            },
            "required": ["request"],
            "additionalProperties": False,
        },
    },
    "improve": {
        "description": "Run the persistent evidence-driven mission orchestrator with Full Engineering as the default mode for general development/improvement requests; returns state, live task graph, evidence and report.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "request": {"type": "string", "minLength": 1},
                "mode": {"type": "string", "enum": ["report", "debug", "full_engineering"]},
                "max_repairs": {"type": "integer", "minimum": 0, "maximum": 12},
            },
            "required": ["request"],
            "additionalProperties": False,
        },
    },
    "resume": {
        "description": "Resume an interrupted mission after re-inspecting the current repository (detects repository drift rather than replaying stale actions). Omit mission_id for the latest unfinished mission. If the mission is waiting for human input, inspect pending questions via mission_status, then pass real answers as a question-id to answer map; authorization questions accept only approve/deny.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mission_id": {"type": "string", "minLength": 1},
                "answers": {"type": "object", "additionalProperties": {"type": "string"}, "description": "Map of question_id to real user answer; never invent answers."},
            },
            "additionalProperties": False,
        },
    },
    "mission_status": {
        "description": "Show persisted mission state, live task graph, verification evidence, findings and recent events. Omit mission_id for the latest mission.",
        "inputSchema": {
            "type": "object",
            "properties": {"mission_id": {"type": "string", "minLength": 1}},
            "additionalProperties": False,
        },
    },
    "maturity": {
        "description": "Report truthful official L1-L5 support maturity per adapter/capability with conformance status, detected project languages and optional isolated native/repair probes. Declarations alone never earn L4/L5.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "native": {"type": "boolean", "description": "Execute isolated native conformance probes in temporary fixtures."},
                "repairs": {"type": "boolean", "description": "Execute the isolated autonomous-repair probe (implies native)."},
            },
            "additionalProperties": False,
        },
    },
}


def _truncate(text: str, limit: int = MAX_CONTENT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 80] + f"\n...[truncated {len(text) - limit + 80} characters; rerun the CLI directly for full output]"


def _cli_arguments(name: str, args: dict[str, Any]) -> list[str]:
    if name == "plan":
        out = ["plan", "--json"]
        if args.get("mode"):
            out += ["--mode", str(args["mode"])]
        if args.get("run_tests") is True:
            out.append("--run-tests")
        if args.get("test_cmd"):
            out += ["--test-cmd", str(args["test_cmd"])]
        out += ["--", str(args["request"])]
        return out
    if name == "analyze":
        return ["analyze", "--json"]
    if name == "impact":
        out = ["impact", "--json"]
        if isinstance(args.get("depth"), int):
            out += ["--depth", str(args["depth"])]
        for symbol in args.get("symbols") or []:
            out += ["--symbol", str(symbol)]
        out += ["--", *[str(path) for path in args["files"]]]
        return out
    if name == "verify":
        out = ["verify", "--json"]
        if args.get("test_cmd"):
            out += ["--test-cmd", str(args["test_cmd"])]
        if args.get("lint_cmd"):
            out += ["--lint-cmd", str(args["lint_cmd"])]
        if args.get("url"):
            out += ["--url", str(args["url"])]
        if args.get("label"):
            out += ["--label", str(args["label"])]
        if isinstance(args.get("require_tests"), bool):
            out.append("--require-tests" if args["require_tests"] else "--no-require-tests")
        return out
    if name == "memory_search":
        out = ["memory", "search", "--json"]
        if isinstance(args.get("limit"), int):
            out += ["--limit", str(args["limit"])]
        out += ["--", str(args["query"])]
        return out
    if name == "record_decision":
        out = ["memory", "record-decision", "--json", "--title", str(args["title"]), "--decision", str(args["decision"])]
        for key, flag in (("context", "--context"), ("topic", "--topic"), ("supersedes", "--supersedes")):
            if args.get(key):
                out += [flag, str(args[key])]
        for item in args.get("affected_files") or []:
            out += ["--file", str(item)]
        for item in args.get("sources") or []:
            out += ["--source", str(item)]
        return out
    if name == "tech_recommend":
        out = ["tech", "recommend", "--json", "--layer", str(args["layer"]), "--product", str(args["product"])]
        current = args.get("current") or []
        if current:
            out += ["--current", ",".join(str(item) for item in current)]
        return out
    if name == "research_latest":
        out = ["research", "latest", "--json"]
        if isinstance(args.get("limit"), int):
            out += ["--limit", str(args["limit"])]
        if args.get("query"):
            out += ["--query", str(args["query"])]
        return out
    if name == "inspect":
        return ["inspect", "--json", "--", str(args.get("request") or "Inspect this project.")]
    if name == "repair":
        out = ["repair", "--json"]
        if isinstance(args.get("max_repairs"), int):
            out += ["--max-repairs", str(args["max_repairs"])]
        out += ["--", str(args["request"])]
        return out
    if name == "improve":
        out = ["improve", "--json"]
        if args.get("mode"):
            out += ["--mode", str(args["mode"])]
        if isinstance(args.get("max_repairs"), int):
            out += ["--max-repairs", str(args["max_repairs"])]
        out += ["--", str(args["request"])]
        return out
    if name in {"resume", "mission_status"}:
        command = "resume" if name == "resume" else "mission-status"
        out = [command, "--json"]
        if args.get("mission_id"):
            out.append(str(args["mission_id"]))
        if name == "resume":
            for qid, value in (args.get("answers") or {}).items():
                out += ["--answer", f"{qid}={value}"]
        return out
    if name == "maturity":
        out = ["maturity", "--json"]
        if args.get("native") is True or args.get("repairs") is True:
            out.append("--native")
        if args.get("repairs") is True:
            out.append("--repairs")
        return out
    raise KeyError(name)


def _compact_for_mcp(name: str, data: Any) -> Any:
    """Keep MCP tool results valid JSON and within content limits; full evidence stays on disk."""
    if name == "plan" and isinstance(data, dict) and isinstance(data.get("sections"), dict):
        sections = data["sections"]
        blueprint = data.get("blueprint") or {}
        product = sections.get("product") or {}
        deep = sections.get("deep_engineering") or {}
        cap = deep.get("capability_plan") or {}
        research = deep.get("research_plan") or {}
        graph = deep.get("task_graph") or {}
        context = sections.get("context") or {}
        return {
            "run_id": data.get("run_id"), "project": data.get("project"), "mode": data.get("mode"), "intent": data.get("intent"),
            "overview": sections.get("overview"), "architecture": sections.get("architecture"),
            "product": {
                "domains": (product.get("domains") or [])[:3],
                "domain_confident": product.get("domain_confident"),
                "roles": (product.get("roles") or [])[:8],
                "requirements": [{"id": r.get("id"), "title": r.get("title"), "category": r.get("category"), "discovered": r.get("discovered"), "coverage": r.get("coverage")} for r in (product.get("requirements") or [])[:12]],
                "open_questions": (product.get("open_questions") or [])[:5],
            },
            "blueprint": {
                "task_id": blueprint.get("task_id"), "goal": blueprint.get("goal"), "mode": blueprint.get("mode"), "current_state": blueprint.get("current_state"),
                "steps": [{"order": s.get("order"), "title": s.get("title"), "done_when": s.get("done_when"), "files": (s.get("files") or [])[:6]} for s in (blueprint.get("steps") or [])[:10]],
                "affected_files": (blueprint.get("affected_files") or [])[:20], "must_not_touch": (blueprint.get("must_not_touch") or [])[:10],
                "business_rules": (blueprint.get("business_rules") or [])[:5], "risks": (blueprint.get("risks") or [])[:6], "alternatives": (blueprint.get("alternatives") or [])[:3],
                "test_requirements": (blueprint.get("test_requirements") or [])[:6], "acceptance_criteria": (blueprint.get("acceptance_criteria") or [])[:8],
                "rollback": blueprint.get("rollback"), "discovered_scope": (blueprint.get("discovered_scope") or [])[:5], "unknown_questions": (blueprint.get("unknown_questions") or [])[:5],
            },
            "deep_engineering": {
                "plan_id": deep.get("plan_id"), "deep_engineering": deep.get("deep_engineering", True), "profile": deep.get("profile"), "status": deep.get("status"),
                "needs_human_input": deep.get("needs_human_input"), "read_only": deep.get("read_only"),
                "intent": deep.get("intent"), "agents": deep.get("agents"), "questions": (deep.get("questions") or [])[:6], "assumptions": (deep.get("assumptions") or [])[:8],
                "research_plan": {k: research.get(k) for k in ("required", "status", "profile", "network_required", "counter_research_rounds")} | {"policy": {k: (research.get("policy") or {}).get(k) for k in ("unique_references_target", "inspected_target", "primary_target", "expansion_rounds", "counter_rounds", "saturation_rounds")}},
                "capability_plan": {"required": (cap.get("required") or [])[:20], "missing": [g.get("gap_id") for g in (cap.get("missing") or [])][:12], "actions": (cap.get("actions") or [])[:10]},
                "task_graph": {"revision": graph.get("revision"), "counts": graph.get("counts"), "tasks": [{"id": t.get("id"), "title": t.get("title"), "kind": t.get("kind"), "status": t.get("status"), "depends_on": t.get("depends_on"), "assigned_agent": t.get("assigned_agent"), "risk": t.get("risk"), "verification_status": t.get("verification_status")} for t in (graph.get("tasks") or [])[:30]]},
                "report_sections": deep.get("report_sections"), "risk": deep.get("risk"), "permissions": deep.get("permissions"),
                "acceptance_criteria": (deep.get("acceptance_criteria") or [])[:8], "validation_procedure": deep.get("validation_procedure"),
                "decision_authority": deep.get("decision_authority", "AI"), "task_graph_advisory": deep.get("task_graph_advisory", True),
                "strategy_is_suggestion": deep.get("strategy_is_suggestion", True), "alternative_strategies": (deep.get("alternative_strategies") or [])[:4],
            },
            "impact": sections.get("impact"), "knowledge": (sections.get("knowledge") or [])[:4], "memory_hits": (sections.get("memory_hits") or [])[:4],
            "evidence": data.get("evidence", []), "findings": data.get("findings", []), "gate": data.get("gate"),
            "sections": {"context": {"total_chars": context.get("total_chars"), "max_chars": context.get("max_chars"), "dropped": context.get("dropped")}, "plan_file": sections.get("plan_file"), "delivery_lifecycle": sections.get("delivery_lifecycle")},
            "plan_file": sections.get("plan_file"),
            "note": "Compact plan for MCP; full DEO plan, market/domain evidence and blueprint are in plan_file and the CLI/session JSON.",
        }
    if name == "maturity" and isinstance(data, dict) and isinstance(data.get("adapters"), list):
        return {
            "project": data.get("project"),
            "primary_language": (data.get("inventory") or {}).get("primary_language"),
            "is_polyglot": (data.get("inventory") or {}).get("is_polyglot"),
            "detected_languages": [
                {"language": item.get("language"), "adapter": item.get("adapter"), "level": (item.get("maturity") or {}).get("level"), "status": (item.get("maturity") or {}).get("status"), "capabilities": [f"{c.get('capability')}:{c.get('status')}" for c in (item.get("maturity") or {}).get("capabilities", [])]}
                for item in (data.get("detected_languages") or [])[:20]
            ],
            "adapters": [
                {
                    "adapter_id": row.get("adapter_id"),
                    "level": (row.get("maturity") or {}).get("level"),
                    "level_name": (row.get("maturity") or {}).get("level_name"),
                    "status": (row.get("maturity") or {}).get("status"),
                    "capabilities": [f"{c.get('capability')}:{c.get('status')}" for c in (row.get("maturity") or {}).get("capabilities", [])],
                    "toolchain_versions": (row.get("maturity") or {}).get("toolchain_versions", {}),
                    "tested_versions": (row.get("maturity") or {}).get("tested_versions", {}),
                }
                for row in data["adapters"]
            ],
            "identity_contract_present": bool(data.get("identity_contract")),
            "note": "L4/L5 are SUPPORTED only after real isolated probes. Full evidence: `neuroforge maturity --json [--native --repairs]`.",
        }
    if name in {"inspect", "repair", "improve", "resume", "mission_status"} and isinstance(data, dict) and isinstance(data.get("mission"), dict):
        mission = data["mission"]
        report = data.get("report") or mission.get("report") or {}
        graph = mission.get("task_graph") or {}
        gate = mission.get("gate_report") or None
        return {
            "mission": {
                "id": mission.get("id"), "state": mission.get("state"), "mode": mission.get("mode"),
                "workflow": (mission.get("workflow") or {}).get("id"),
                "outcome": mission.get("outcome"), "outcome_reason": str(mission.get("outcome_reason") or "")[:400],
                "changed_files": sorted((mission.get("changes") or {}).keys()),
                "tasks": [{"id": t.get("id"), "status": t.get("status"), "verification": t.get("verification_status")} for t in (graph.get("tasks") or [])[:40]],
                "task_counts": graph.get("counts", {}),
                "transitions": [h.get("to_state") for h in (mission.get("state_history") or [])],
                "findings": [{"severity": f.get("severity"), "category": f.get("category"), "title": f.get("title")} for f in (mission.get("findings") or [])[:12]],
                "interaction": {
                    "state": (mission.get("interaction") or {}).get("state"),
                    "pending_questions": [
                        {"id": q.get("id"), "type": q.get("type"), "question": str(q.get("question") or "")[:180], "why_it_matters": str(q.get("why_it_matters") or "")[:140], "options": [o.get("label") for o in (q.get("options") or [])][:5], "recommended_option": q.get("recommended_option"), "required": q.get("required", True)}
                        for q in ((mission.get("interaction") or {}).get("pending_questions") or [])[:8]
                    ],
                },
                "active_agents": mission.get("active_agents", []),
                "research_plan": {k: (mission.get("research_plan") or {}).get(k) for k in ("required", "status", "profile")},
                "capability_gaps": [g.get("gap_id") for g in ((mission.get("capability_plan") or {}).get("gaps") or [])][:10],
            },
            "gate": {"verdict": gate.get("verdict"), "summary": gate.get("summary"), "checks": [{"id": c.get("id"), "status": c.get("status"), "required": c.get("required"), "classification": c.get("classification")} for c in (gate.get("checks") or [])[:16]]} if gate else None,
            "report": {
                "tested": (report.get("tested") or [])[:12], "changes": (report.get("changes") or [])[:8], "unresolved": (report.get("unresolved") or [])[:8],
                "remaining_risks": (report.get("remaining_risks") or [])[:6], "completion_levels": report.get("completion_levels") or {},
                "assistance_reminders": [{"rule": r.get("rule"), "message": str(r.get("message") or "")[:160]} for r in (report.get("assistance_reminders") or [])[:5]],
                "decision_authority": (report.get("assistance") or {}).get("decision_authority", "AI"),
            },
            "events": [{k: e.get(k) for k in ("event", "state", "at")} for e in (data.get("events") or [])[-10:]],
            "note": "Compact mission result. Full evidence: .neuroforge/missions/<id>/mission.json and events.jsonl.",
        }
    return data


class McpServer:
    def __init__(self, project_root: str | Path, *, python: str | None = None, timeout_seconds: int = 420, env: dict[str, str] | None = None) -> None:
        self.project_root = Path(project_root).expanduser().resolve()
        self.python = python or sys.executable
        self.timeout_seconds = timeout_seconds
        self.env = dict(env) if env is not None else None

    def list_tools(self) -> list[dict[str, Any]]:
        return [{"name": name, "description": spec["description"], "inputSchema": spec["inputSchema"]} for name, spec in TOOL_SCHEMAS.items()]

    def call_tool(self, name: str, arguments: Any) -> dict[str, Any]:
        if name not in TOOL_SCHEMAS:
            return {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}
        if arguments is None:
            arguments = {}
        try:
            validate_json(arguments, TOOL_SCHEMAS[name]["inputSchema"])
        except SchemaValidationError as exc:
            return {"content": [{"type": "text", "text": f"Invalid arguments for {name}: {exc}"}], "isError": True}
        try:
            cli_args = _cli_arguments(name, arguments)
        except (KeyError, TypeError, ValueError) as exc:
            return {"content": [{"type": "text", "text": f"Invalid arguments for {name}: {exc}"}], "isError": True}
        env = dict(os.environ if self.env is None else self.env)
        env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"})
        try:
            completed = subprocess.run(
                [self.python, "-m", "neuroforge", *cli_args],
                cwd=self.project_root,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_seconds,
                shell=False,
            )
        except subprocess.TimeoutExpired:
            return {"content": [{"type": "text", "text": f"NeuroForge tool '{name}' timed out after {self.timeout_seconds}s"}], "isError": True}
        except OSError as exc:
            return {"content": [{"type": "text", "text": f"Could not run NeuroForge with '{self.python}': {type(exc).__name__}: {exc}"}], "isError": True}
        stdout = (completed.stdout or "").strip()
        try:
            data = json.loads(stdout)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict) and data.get("ok") is False:
            return {"content": [{"type": "text", "text": f"NeuroForge error: {data.get('error') or 'unknown error'} ({data.get('error_type') or 'error'})"}], "isError": True}
        if completed.returncode == 2:
            return {"content": [{"type": "text", "text": _truncate((completed.stderr or stdout or "NeuroForge refused the request (exit code 2).").strip())}], "isError": True}
        if data is not None:
            return {"content": [{"type": "text", "text": _truncate(json.dumps(_compact_for_mcp(name, data), ensure_ascii=False, indent=1))}], "isError": False}
        if completed.returncode != 0:
            return {"content": [{"type": "text", "text": _truncate(f"NeuroForge exited with code {completed.returncode}: {(completed.stderr or stdout).strip()}")}], "isError": True}
        return {"content": [{"type": "text", "text": _truncate(stdout or "(no output)")}], "isError": False}

    def _error(self, request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

    def _result(self, request_id: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def handle_message(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            request_id = message.get("id") if isinstance(message, dict) else None
            return self._error(request_id, -32600, "Invalid Request")
        method = message["method"]
        request_id = message.get("id")
        is_notification = "id" not in message
        params = message.get("params") or {}
        if is_notification:
            # notifications/initialized, notifications/cancelled, etc. need no response
            return None
        if method == "initialize":
            requested = params.get("protocolVersion") if isinstance(params, dict) else None
            version = requested if requested in _PROTOCOL_VERSIONS else "2024-11-05"
            return self._result(
                request_id,
                {
                    "protocolVersion": version,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "neuroforge", "version": __version__},
                    "instructions": "NeuroForge engineering intelligence tools: plan before editing, verify with real evidence, never claim unverified completion.",
                },
            )
        if method == "ping":
            return self._result(request_id, {})
        if method == "tools/list":
            return self._result(request_id, {"tools": self.list_tools()})
        if method == "tools/call":
            if not isinstance(params, dict) or not isinstance(params.get("name"), str):
                return self._error(request_id, -32602, "Invalid params: 'name' is required")
            result = self.call_tool(params["name"], params.get("arguments") or {})
            return self._result(request_id, result)
        if method in {"resources/list", "prompts/list"}:
            key = "resources" if method.startswith("resources") else "prompts"
            return self._result(request_id, {key: []})
        return self._error(request_id, -32601, f"Method not found: {method}")

    def serve(self, stream: Iterable[bytes] | None = None, writer: Any = None) -> None:
        input_stream = stream if stream is not None else sys.stdin.buffer
        out = writer if writer is not None else sys.stdout
        for raw in input_stream:
            if isinstance(raw, bytes):
                line = raw.decode("utf-8", errors="replace").strip()
            else:
                line = str(raw).strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                response: dict[str, Any] | None = self._error(None, -32700, "Parse error")
            else:
                try:
                    response = self.handle_message(message)
                except Exception as exc:  # protocol server must not crash on one bad request
                    request_id = message.get("id") if isinstance(message, dict) else None
                    response = self._error(request_id, -32603, f"Internal error: {type(exc).__name__}")
            if response is not None:
                out.write(json.dumps(response, ensure_ascii=False) + "\n")
                out.flush()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="neuroforge-mcp", description="NeuroForge MCP stdio server")
    parser.add_argument("--project", "-p", default=None, help="Project directory (default: current directory)")
    parser.add_argument("--python", default=None, help="Python executable that can run 'python -m neuroforge'")
    parser.add_argument("--timeout", type=int, default=420, help="Per-tool timeout in seconds")
    args = parser.parse_args(argv)
    project = Path(args.project or os.getcwd()).expanduser()
    McpServer(project, python=args.python, timeout_seconds=args.timeout).serve()


if __name__ == "__main__":
    main()
