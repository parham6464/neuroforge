"""Command-line interface for NeuroForge.

Use ``--json`` on any command for machine-readable output (the OpenCode plugin
consumes this). Commands never modify source files.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from . import __version__
from .core.config import NeuroForgeConfig, load_config, write_default_config
from .core.permissions import PermissionManager
from .deployment.capacity import CapacityInputs
from .errors import NeuroForgeError, PermissionDenied
from .knowledge.research import ResearchRadar
from .knowledge.sources import SourceRegistry, SourceValidator
from .knowledge.technology import PRODUCT_PROFILES, TechnologyRadar, TechnologySelector
from .orchestrator import NeuroForge
from .reporting import render_plan_markdown
from .testing.loadtest import LoadTester
from .testing.security import SecurityScanner

app = typer.Typer(add_completion=False, help="NeuroForge: an engineering intelligence layer for AI coding agents.")
memory_app = typer.Typer(help="Project memory: decisions, failures, sessions and search.", add_completion=False)
tech_app = typer.Typer(help="Technology selection, decision records and radar.", add_completion=False)
research_app = typer.Typer(help="Global AI research archive (separate from project memory).", add_completion=False)
llm_app = typer.Typer(help="Optional LLM providers and model-assisted engineering workflows.", add_completion=False)
eval_app = typer.Typer(help="Reproducible LLM/agent evaluation harness with independent hidden checks.", add_completion=False)
app.add_typer(memory_app, name="memory")
app.add_typer(tech_app, name="tech")
app.add_typer(research_app, name="research")
app.add_typer(llm_app, name="llm")
app.add_typer(eval_app, name="eval")
harness_app = typer.Typer(help="Interactive Engineering Harness: pending questions, answers and reconstructed context.", add_completion=False)
capabilities_app = typer.Typer(help="Adaptive capability acquisition, registry, reuse and rollback.", add_completion=False)
agents_app = typer.Typer(help="Fourteen tool-backed engineering roles.", add_completion=False)
app.add_typer(harness_app, name="harness")
app.add_typer(capabilities_app, name="capabilities")
app.add_typer(agents_app, name="agents")

console = Console()


def _emit_json(data: object) -> None:
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def _fail(exc: Exception, as_json: bool) -> None:
    message = f"{type(exc).__name__}: {exc}"
    if as_json:
        typer.echo(json.dumps({"ok": False, "error": str(exc), "error_type": type(exc).__name__}, ensure_ascii=False))
    else:
        typer.echo(f"error: {message}", err=True)
    raise typer.Exit(code=2)


def _nf(project: Optional[str]) -> NeuroForge:
    return NeuroForge(project)


def _project(config: NeuroForgeConfig) -> str:
    return str(config.project_root)


@app.command()
def mcp(
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Project directory (default: current directory)."),
    python: Optional[str] = typer.Option(None, "--python", help="Python executable that can run the NeuroForge CLI."),
    timeout: int = typer.Option(420, "--timeout", help="Per-tool timeout in seconds."),
) -> None:
    """Run the dependency-free MCP stdio server exposing NeuroForge tools to any MCP client."""
    from .mcp import McpServer

    root = Path(project or ".").expanduser().resolve()
    McpServer(root, python=python, timeout_seconds=timeout).serve()


# --------------------------------------------------------------------------- basics
@app.command()
def version() -> None:
    """Print the NeuroForge version."""
    typer.echo(__version__)


@app.command()
def init(
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Project directory (default: current directory)."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    """Create .neuroforge/config.json with safe defaults (never overwrites without --force)."""
    root = Path(project or ".").expanduser().resolve()
    try:
        root.mkdir(parents=True, exist_ok=True)
        path = write_default_config(root)
        config = load_config(root)
        config.ensure_state_dirs()
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json({"ok": True, "project": str(root), "config": str(path), "state_dir": str(config.state_dir)})
    else:
        typer.echo(f"NeuroForge initialised for {root}")
        typer.echo(f"Config: {path}")


@app.command()
def status(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show indexed project status, architecture, memory and last session."""
    try:
        nf = _nf(project)
        analysis = nf.analyze(refresh=True)
        state = nf.memory.load_state()
        payload = {
            "project": str(nf.root),
            "version": __version__,
            "overview": analysis["overview"],
            "architecture": {
                "style": analysis["architecture"]["architecture_style"],
                "stack": analysis["architecture"]["stack"],
                "primary_language": analysis["architecture"]["primary_language"],
            },
            "memory": nf.memory.stats(),
            "last_session": state,
        }
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(payload)
        return
    ov = payload["overview"]
    arch = payload["architecture"]
    console.print(f"[bold]NeuroForge {__version__}[/bold] — {payload['project']}")
    console.print(f"Files: {ov['file_count']} • Symbols: {ov['symbol_count']} • Routes: {ov['route_count']} • Models: {ov['model_count']} • Tests: {ov['test_file_count']}")
    console.print(f"Stack: {', '.join(arch['stack']) or 'unknown'}  •  Style: {arch['style']}")
    mem = payload["memory"]
    console.print(f"Memory: {mem['decisions']} decisions • {mem['failures']} failures • {mem['sessions']} sessions • {mem['benchmarks']} benchmarks")
    if state:
        console.print(f"Last session: {state.get('last_run_id')} • mode {state.get('last_mode')} • {state.get('last_finished_at')}")
        console.print(f"Handover: {nf.config.memory_dir / 'sessions' / 'latest-handover.md'}")
    if ov.get("parse_errors"):
        console.print(f"[yellow]Parse errors:[/yellow] {len(ov['parse_errors'])} file(s) — run `neuroforge analyze --json` for details")


@app.command()
def analyze(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
    mermaid: bool = typer.Option(False, "--mermaid", help="Include the Mermaid dependency diagram in text output."),
) -> None:
    """Index the project and print its architecture map, routes, models and graph."""
    try:
        nf = _nf(project)
        data = nf.analyze(refresh=True)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data)
        return
    typer.echo(data["architecture_markdown"])
    ov = data["overview"]
    typer.echo("## Index\n")
    typer.echo(f"- Files: {ov['file_count']} • Symbols: {ov['symbol_count']} • Edges: {ov['edge_count']} • Parse errors: {len(ov['parse_errors'])}")
    typer.echo(f"- Routes ({len(data['routes'])}):")
    for route in data["routes"][:25]:
        typer.echo(f"  - `{route['method']} {route['path']}` → `{route['handler']}` ({route['framework']}, {route['file']})")
    typer.echo(f"- Models ({len(data['models'])}): " + ", ".join(f"{m['name']} ({m['file']})" for m in data["models"][:15]))
    typer.echo(f"- Test files ({len(data['test_files'])}): " + ", ".join(data["test_files"][:15]))
    if ov["parse_errors"]:
        typer.echo("- Parse errors:")
        for err in ov["parse_errors"][:10]:
            typer.echo(f"  - `{err['file']}`: {err['error']}")
    if mermaid:
        typer.echo("\n## Dependency graph (Mermaid)\n")
        typer.echo("```mermaid\n" + data["mermaid"] + "\n```")


@app.command()
def impact(
    files: list[str] = typer.Argument(..., help="Changed files (relative to project root) or file::Symbol."),
    symbol: list[str] = typer.Option([], "--symbol", "-s", help="Changed symbol name (repeatable)."),
    depth: int = typer.Option(3, "--depth", help="Transitive dependency depth."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Analyse the blast radius of changing files or symbols."""
    try:
        nf = _nf(project)
        data = nf.impact(list(files), list(symbol), depth=depth)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data["report"])
    else:
        typer.echo(data["markdown"])


@app.command()
def product(
    request: str = typer.Argument(..., help="Product request in Persian or English."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Discover explicit and implicit product requirements; review code signals."""
    try:
        nf = _nf(project)
        data = nf.product(request)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data)
    else:
        typer.echo(data["markdown"])
        typer.echo(data["coverage_markdown"])


def _run_plan(request: str, project: Optional[str], mode: Optional[str], run_tests: bool, test_cmd: Optional[str], lint_cmd: Optional[str], json_output: bool) -> None:
    try:
        nf = _nf(project)
        result = nf.plan(request, mode=mode, run_tests=run_tests, test_command=test_cmd, lint_command=lint_cmd)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(result.to_dict())
    else:
        typer.echo(render_plan_markdown(result))


@app.command()
def plan(
    request: str = typer.Argument(..., help="Task request (quote it). Mode is detected automatically unless --mode is passed."),
    mode: Optional[str] = typer.Option(None, "--mode", "-m", help="report | debug | full_engineering (explicit override)."),
    run_tests: bool = typer.Option(False, "--run-tests", help="Execute configured test/lint commands and record evidence (never in Report Mode)."),
    test_cmd: Optional[str] = typer.Option(None, "--test-cmd", help="Test command override, e.g. 'python -m pytest -q'."),
    lint_cmd: Optional[str] = typer.Option(None, "--lint-cmd", help="Lint command override."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Analyse a request: intent, product requirements, impact, blueprint, context and verification gate."""
    _run_plan(request, project, mode, run_tests, test_cmd, lint_cmd, json_output)


@app.command()
def report(
    request: str = typer.Argument(..., help="What to inspect; Report Mode never modifies project files."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Read-only Report Mode."""
    _run_plan(request, project, "report", False, None, None, json_output)


@app.command()
def debug(
    request: str = typer.Argument(..., help="Describe the defect or unexpected behaviour."),
    run_tests: bool = typer.Option(False, "--run-tests"),
    test_cmd: Optional[str] = typer.Option(None, "--test-cmd"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Debug Mode: root-cause focused blueprint (not a blind rewrite)."""
    _run_plan(request, project, "debug", run_tests, test_cmd, None, json_output)


# --------------------------------------------------------------------------- autonomous missions
def _mission_output(data: dict, json_output: bool) -> None:
    mission = data["mission"]
    report = data.get("report") or mission.get("report") or {}
    if json_output:
        _emit_json(data)
    else:
        markdown = report.get("markdown") if isinstance(report, dict) else None
        if markdown:
            typer.echo(markdown)
        else:
            typer.echo(f"Mission {mission.get('id')} [{mission.get('state')}]: {mission.get('outcome_reason', '')}")
        typer.echo(f"Mission: {mission.get('id')}  |  State: {mission.get('state')}  |  Workflow: {(mission.get('workflow') or {}).get('id')}")


def _exit_for_mission(data: dict) -> None:
    if data["mission"].get("state") != "COMPLETED":
        raise typer.Exit(code=1)


@app.command()
def inspect(
    request: str = typer.Argument("Inspect this project.", help="What to inspect (read-only Report Mode)."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    interactive: bool = typer.Option(False, "--interactive", help="Ask required decisions in the terminal when a human answer is genuinely needed."),
    answers_file: Optional[str] = typer.Option(None, "--answers-file", help="JSON map of question ids to real user answers."),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Report Mode mission: discover technologies, risks and gaps without editing project files."""
    try:
        nf = _nf(project)
        data = nf.inspect_project(request, answers=_load_answers_file(answers_file), transport=_interactive_transport(interactive))
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _mission_output(data, json_output)
    _exit_for_mission(data)


@app.command()
def repair(
    request: str = typer.Argument(..., help="Specific problem or short request such as 'Fix the problems'."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    max_repairs: int = typer.Option(4, "--max-repairs", help="Bounded repair attempts for this mission."),
    interactive: bool = typer.Option(False, "--interactive"),
    answers_file: Optional[str] = typer.Option(None, "--answers-file"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Debug Mode mission: investigate, apply bounded safe repairs, review and verify."""
    try:
        nf = _nf(project)
        data = nf.repair_project(request, max_repairs=max_repairs, answers=_load_answers_file(answers_file), transport=_interactive_transport(interactive))
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _mission_output(data, json_output)
    _exit_for_mission(data)


@app.command()
def improve(
    request: str = typer.Argument("Improve this application.", help="Ordinary engineering request. Defaults to Full Engineering Mode."),
    mode: Optional[str] = typer.Option(None, "--mode", "-m", help="Optional explicit mode: full_engineering (default), debug or report."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    max_repairs: int = typer.Option(4, "--max-repairs", help="Bounded repair/improvement attempts."),
    interactive: bool = typer.Option(False, "--interactive"),
    answers_file: Optional[str] = typer.Option(None, "--answers-file"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Full Engineering mission: own a short request from discovery to evidence-backed completion."""
    try:
        nf = _nf(project)
        data = nf.improve_project(request, mode=mode, max_repairs=max_repairs, answers=_load_answers_file(answers_file), transport=_interactive_transport(interactive))
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _mission_output(data, json_output)
    _exit_for_mission(data)


@app.command()
def resume(
    mission_id: Optional[str] = typer.Argument(None, help="Mission id (default: latest unfinished mission)."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    interactive: bool = typer.Option(False, "--interactive"),
    answer: Optional[list[str]] = typer.Option(None, "--answer", help="Answer as question_id=value (repeatable). Authorization questions require approve/deny."),
    answers_file: Optional[str] = typer.Option(None, "--answers-file", help="JSON map of question ids to real user answers."),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Resume an interrupted mission after re-inspecting the current repository."""
    try:
        nf = _nf(project)
        from .harness import InteractiveHarness
        from .mission import MissionStore

        supplied = _load_answers_file(answers_file)
        for item in answer or []:
            if "=" not in item:
                raise ValueError("--answer must be question_id=value")
            qid, value = item.split("=", 1)
            supplied[qid.strip()] = value
        if supplied:
            mid = mission_id or MissionStore(nf.config.state_dir).latest().id
            harness = InteractiveHarness(nf.root, state_dir=nf.config.state_dir)
            for qid, value in supplied.items():
                question = harness.ledger(mid).get_question(qid)
                source = "USER_EXPLICIT" if question and question.get("type") == "authorization" else "USER_CLARIFIED"
                harness.submit_answer(mid, qid, value, source=source)
        data = nf.resume_mission(mission_id, transport=_interactive_transport(interactive))
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _mission_output(data, json_output)
    _exit_for_mission(data)


@app.command("mission-status")
def mission_status(
    mission_id: Optional[str] = typer.Argument(None, help="Mission id (default: latest)."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show persisted mission state, live task graph, evidence and recent events."""
    try:
        nf = _nf(project)
        data = nf.mission_status(mission_id)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    mission = data["mission"]
    if json_output:
        _emit_json(data)
        return
    typer.echo(f"Mission: {mission['id']}  |  State: {mission['state']}  |  Mode: {mission['mode']}  |  Workflow: {(mission.get('workflow') or {}).get('id')}")
    typer.echo(f"Objective: {mission['request']}")
    if mission.get("outcome_reason"):
        typer.echo(f"Outcome: {mission.get('outcome')} — {mission['outcome_reason']}")
    graph = mission.get("task_graph", {})
    typer.echo("Tasks:")
    for task in graph.get("tasks", []):
        typer.echo(f"  [{task.get('status'):>14}] {task.get('id')} — {task.get('title')} (verification: {task.get('verification_status')})")
    typer.echo("Transitions: " + " → ".join(item.get("to_state", "") for item in mission.get("state_history", [])))
    if mission.get("findings"):
        typer.echo("Findings:")
        for finding in mission["findings"][:12]:
            typer.echo(f"  [{finding.get('severity')}] {finding.get('category')}: {finding.get('title')}")


@app.command()
def maturity(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    native: bool = typer.Option(False, "--native", help="Execute isolated native conformance probes (no project source modified)."),
    repairs: bool = typer.Option(False, "--repairs", help="Run the isolated autonomous-repair conformance probe (implies --native)."),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Report truthful L1-L5 language/toolchain maturity, tool versions and conformance evidence."""
    try:
        nf = _nf(project)
        data = nf.maturity_report(run_native=native, run_repairs=repairs)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data)
        return
    inv = data["inventory"]
    typer.echo("# NeuroForge Support Maturity Report")
    typer.echo("")
    typer.echo(f"- Project: {data['project']}")
    typer.echo(f"- Primary language: {inv['primary_language']}; polyglot: {inv['is_polyglot']}")
    typer.echo(f"- Components: {len(inv['components'])}; frameworks: {', '.join(f['name'] for f in inv['frameworks']) or 'none detected'}")
    typer.echo("")
    typer.echo("| Adapter | Official level | Status | Recognition | Parsing | Semantic | Native | Autonomous |")
    typer.echo("|---|---|---|---|---|---|---|---|")
    for row in data["adapters"]:
        mat = row["maturity"]
        caps = {c["capability"]: f"{c['status']}" for c in mat["capabilities"]}
        typer.echo(f"| {mat['display_name']} | L{mat['level']} {mat['level_name']} | {mat['status']} | {caps.get('recognition')} | {caps.get('parsing')} | {caps.get('semantic')} | {caps.get('native_execution')} | {caps.get('autonomous_engineering')} |")
    typer.echo("")
    typer.echo("Detected project languages:")
    for item in data["detected_languages"]:
        mat = item.get("maturity") or {}
        typer.echo(f"- {item['language']}: {item['source_files']} source / {item['test_files']} test file(s); verified adapter result: L{mat.get('level', 0)} {mat.get('level_name', 'not conformance-tested')} ({mat.get('status', 'NOT_RUN')})")
    typer.echo("")
    typer.echo("L4/L5 are SUPPORTED only when isolated real execution/repair probes ran and passed; declarations alone never earn them.")


# --------------------------------------------------------------------------- verification
@app.command()
def verify(
    test_cmd: Optional[str] = typer.Option(None, "--test-cmd", help="Test command, e.g. '.venv/Scripts/python.exe -m pytest -q'."),
    lint_cmd: Optional[str] = typer.Option(None, "--lint-cmd", help="Lint command."),
    url: Optional[str] = typer.Option(None, "--url", help="URL to audit in a real browser (Playwright)."),
    screenshots: Optional[str] = typer.Option(None, "--screenshots", help="Directory for browser screenshots."),
    static_scan: bool = typer.Option(True, "--static/--no-static", help="Run secret + static security scan."),
    require_tests: Optional[bool] = typer.Option(None, "--require-tests/--no-require-tests"),
    require_db: bool = typer.Option(False, "--require-db", help="Require passed database evidence (supplied externally)."),
    auto_discover: bool = typer.Option(False, "--auto-discover", help="Discover applicable native checks from project manifests/scripts; never auto-installs tools."),
    label: Optional[str] = typer.Option(None, "--label", help="Short run label used in the evidence file name."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Execute verification checks, evaluate the Quality Gate and save evidence. Exit 0 only on PASS."""
    try:
        nf = _nf(project)
        data = nf.verify(
            test_command=test_cmd,
            lint_command=lint_cmd,
            browser_url=url,
            screenshot_dir=screenshots,
            static_scan=static_scan,
            require_tests=require_tests,
            require_database=require_db,
            run_label=label,
            auto_discover=auto_discover,
        )
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data)
    else:
        typer.echo(data["gate_markdown"])
        typer.echo(f"Evidence saved: {data['evidence_file']}")
        failed = [f for f in data["findings"] if f.get("severity") in {"critical", "high"}]
        if failed:
            typer.echo("\nHigh/critical findings:")
            for finding in failed[:15]:
                typer.echo(f"- [{finding['severity']}] {finding['title']} ({finding.get('file') or 'n/a'}:{finding.get('line') or '-'})")
    if data["status"] != "PASS":
        raise typer.Exit(code=1)


@app.command()
def review(
    request: str = typer.Option("", "--request", help="Original task description."),
    files: list[str] = typer.Option([], "--file", "-f", help="Changed files to review (default: git working tree)."),
    no_require_tests: bool = typer.Option(False, "--no-require-tests", help="Do not block when code changed without test evidence."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Independent deterministic review of working-tree changes. Non-approved verdict exits 1."""
    try:
        nf = _nf(project)
        data = nf.review_changes(
            request=request,
            changed_files=list(files) if files else None,
            require_tests=not no_require_tests,
        )
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data["review"])
    else:
        typer.echo(data["markdown"])
    if data["review"]["verdict"] != "approved":
        raise typer.Exit(code=1)


@app.command()
def security(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Scan project source for secrets and dangerous patterns (tests/examples skipped)."""
    try:
        nf = _nf(project)
        findings = SecurityScanner().scan_files(nf.root)
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    payload = {"findings": [f.to_dict() for f in findings], "high_or_critical": sum(1 for f in findings if f.severity in {"high", "critical"})}
    if json_output:
        _emit_json(payload)
    else:
        if not findings:
            typer.echo("No secret or static-security findings.")
        for f in findings:
            typer.echo(f"[{f.severity}] {f.category}: {f.title} — {f.file}:{f.line}")
    if payload["high_or_critical"]:
        raise typer.Exit(code=1)


@app.command()
def loadtest(
    url: str = typer.Argument(..., help="URL to load-test (use an isolated/local environment)."),
    requests: int = typer.Option(50, "--requests", "-n", help="Total requests (ignored when --duration is set)."),
    concurrency: int = typer.Option(5, "--concurrency", "-c"),
    method: str = typer.Option("GET", "--method", "-X"),
    duration: Optional[float] = typer.Option(None, "--duration", help="Run for this many seconds instead of a fixed count."),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run a small HTTP load test and report latency percentiles and throughput."""
    try:
        result = LoadTester().run(url, method=method, concurrency=concurrency, total_requests=requests, duration=duration)
    except (OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(result.to_dict())
    else:
        typer.echo(f"{result.method} {result.url} — {result.requests_completed} completed, {result.rps} req/s, errors {len(result.errors)}")
        typer.echo(f"Latency ms: avg {result.avg_ms}, p50 {result.p50_ms}, p95 {result.p95_ms}, p99 {result.p99_ms}, max {result.max_ms}")
        typer.echo(f"Statuses: {result.status_counts}")


@app.command()
def deps(
    online: bool = typer.Option(False, "--online", help="Query OSV.dev for exact-pinned dependencies (explicit network opt-in)."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Inventory dependencies and optionally query OSV.dev; never reports offline inventory as clean."""
    try:
        nf = _nf(project)
        data = nf.dependency_scan(online=online)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data["report"])
    else:
        typer.echo(data["markdown"])
    if data["high_or_critical"]:
        raise typer.Exit(code=1)


@app.command()
def contract(
    spec: str = typer.Argument(..., help="Path to an OpenAPI 3.x JSON/YAML spec."),
    url: Optional[str] = typer.Option(None, "--url", help="Base URL of an isolated, authorized environment to test."),
    authorized: bool = typer.Option(False, "--authorized", help="Confirm the --url target is an isolated/authorized environment."),
    operation: Optional[str] = typer.Option(None, "--operation", help="Only run one operationId."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Lint an OpenAPI spec; with --url and --authorized run deterministic valid/invalid contract checks."""
    try:
        if url and not authorized:
            raise PermissionDenied("contract execution requires --authorized to confirm the target environment is isolated and authorized")
        nf = _nf(project)
        data = nf.contract_test(spec, url, operation_id=operation)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data["run"] if data.get("mode") == "run" else data)
    else:
        typer.echo(data["markdown"])
    if data.get("mode") == "lint" and data.get("lint_issues"):
        raise typer.Exit(code=1)
    if data.get("mode") == "run":
        summary = data["run"]["summary"]
        if summary.get("failed", 0) > 0 or data["run"].get("lint_issues"):
            raise typer.Exit(code=1)


@app.command()
def capacity(
    dau: Optional[int] = typer.Option(None, "--dau", help="Daily active users."),
    mau: Optional[int] = typer.Option(None, "--mau", help="Monthly active users."),
    registered: Optional[int] = typer.Option(None, "--registered", help="Registered users."),
    requests_per_session: float = typer.Option(20.0, "--requests-per-session"),
    peak_window_hours: float = typer.Option(8.0, "--peak-window", help="Hours per day containing most traffic."),
    peak_factor: float = typer.Option(3.0, "--peak-factor", help="Peak traffic multiplier over the average in that window."),
    avg_response: float = typer.Option(0.25, "--avg-response", help="Average request duration in seconds."),
    workers: int = typer.Option(4, "--workers"),
    threads: int = typer.Option(1, "--threads", help="Concurrent requests per worker."),
    cpu: int = typer.Option(4, "--cpu"),
    ram: float = typer.Option(8.0, "--ram", help="RAM in GB."),
    db_max_connections: int = typer.Option(100, "--db-max-connections"),
    measured_rps: Optional[float] = typer.Option(None, "--measured-rps", help="Measured throughput from a load test (raises confidence to measured)."),
    measured_p95: Optional[float] = typer.Option(None, "--measured-p95", help="Measured p95 latency in ms."),
    concurrency_limit: Optional[int] = typer.Option(None, "--concurrency-limit"),
    jobs_per_day: int = typer.Option(0, "--jobs-per-day", help="Background jobs per day."),
    avg_job_seconds: float = typer.Option(2.0, "--avg-job-seconds"),
    job_workers: Optional[int] = typer.Option(None, "--job-workers"),
    websockets: int = typer.Option(0, "--websockets", help="Expected concurrent WebSocket connections."),
    memory_per_worker_mb: Optional[float] = typer.Option(None, "--memory-per-worker-mb"),
    avg_response_kb: float = typer.Option(0.0, "--avg-response-kb", help="Average response payload in KB (for bandwidth estimates)."),
    bandwidth_mbps: Optional[float] = typer.Option(None, "--bandwidth-mbps", help="Provisioned network bandwidth in Mbps."),
    db_queries_per_request: float = typer.Option(1.0, "--db-queries-per-request"),
    db_query_p95_ms: Optional[float] = typer.Option(None, "--db-query-p95-ms"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Estimate capacity with explicit assumptions (never a guarantee without a load test)."""
    from .deployment.capacity import CapacityPlanner

    inputs = CapacityInputs(
        registered_users=registered, daily_active_users=dau, monthly_active_users=mau, requests_per_session=requests_per_session,
        peak_window_hours=peak_window_hours, peak_factor=peak_factor, avg_response_seconds=avg_response,
        app_workers=workers, threads_per_worker=threads, cpu_cores=cpu, ram_gb=ram, db_max_connections=db_max_connections,
        measured_rps=measured_rps, measured_p95_ms=measured_p95, concurrency_limit=concurrency_limit,
        background_jobs_per_day=jobs_per_day, avg_job_seconds=avg_job_seconds, job_workers=job_workers,
        websocket_concurrent=websockets, memory_per_worker_mb=memory_per_worker_mb, avg_response_kb=avg_response_kb,
        bandwidth_mbps=bandwidth_mbps, db_queries_per_request=db_queries_per_request, db_query_p95_ms=db_query_p95_ms,
    )
    estimate = CapacityPlanner().estimate(inputs)
    if json_output:
        _emit_json(estimate.to_dict())
    else:
        typer.echo(estimate.to_markdown())


@app.command("deploy-review")
def deploy_review(
    product_type: str = typer.Option("internal", "--product", help=f"Product profile: {', '.join(sorted(PRODUCT_PROFILES))}."),
    effective_config: Optional[str] = typer.Option(None, "--effective-config", help="Verified effective production values: JSON object or path to a JSON file, e.g. {\"debug\": false, \"secure_cookies\": true, \"allowed_hosts\": [\"example.com\"]}."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Deployment readiness checklist, runtime hints, roadmap and technology radar."""
    try:
        nf = _nf(project)
        supplied = None
        if effective_config:
            candidate = Path(effective_config)
            raw = candidate.read_text(encoding="utf-8-sig") if candidate.is_file() else effective_config
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError("--effective-config must be a JSON object")
            supplied = parsed
        data = nf.deployment_report(product_type=product_type, effective_config=supplied)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data)
    else:
        typer.echo(data["readiness_markdown"])
        typer.echo(data["radar_markdown"])


@app.command("deploy-strategy")
def deploy_strategy(
    product: str = typer.Option("internal", "--product", help="Product profile (used as context hint)."),
    dau: Optional[int] = typer.Option(None, "--dau", help="Expected daily active users."),
    peak_rps: Optional[float] = typer.Option(None, "--peak-rps"),
    measured_rps: Optional[float] = typer.Option(None, "--measured-rps"),
    zero_downtime: bool = typer.Option(False, "--zero-downtime", help="Require zero-downtime deploys."),
    compliance: bool = typer.Option(False, "--compliance", help="Compliance/data-residency requirements apply."),
    multi_region: bool = typer.Option(False, "--multi-region"),
    team_size: int = typer.Option(1, "--team-size"),
    no_managed: bool = typer.Option(False, "--no-managed", help="Managed services are not allowed."),
    background_jobs: bool = typer.Option(False, "--background-jobs"),
    services: int = typer.Option(1, "--services", help="Number of deployable services."),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Recommend a proportional deployment topology from stated constraints."""
    from .deployment.strategy import StrategyAdvisor, StrategyContext

    try:
        ctx = StrategyContext(
            product_type=product, expected_dau=dau, peak_rps=peak_rps, measured_rps=measured_rps,
            zero_downtime_required=zero_downtime, compliance_or_data_residency=compliance,
            multi_region_required=multi_region, team_size=team_size, managed_services_allowed=not no_managed,
            has_background_jobs=background_jobs, service_count=services,
        )
        result = StrategyAdvisor().recommend(ctx)
    except (ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(result)
    else:
        typer.echo(StrategyAdvisor.to_markdown(result))


def _strategy_context_from_flags(
    *, product: str, dau: Optional[int], peak_rps: Optional[float], zero_downtime: bool, compliance: bool, multi_region: bool, team_size: int
):
    from .deployment.strategy import StrategyContext

    return StrategyContext(
        product_type=product, expected_dau=dau, peak_rps=peak_rps, zero_downtime_required=zero_downtime,
        compliance_or_data_residency=compliance, multi_region_required=multi_region, team_size=team_size,
    )


@app.command()
def runbook(
    strategy: str = typer.Option("auto", "--strategy", help="auto or a strategy id such as separated_app_db, multiple_app_load_balancer, docker_compose, single_vps, managed_paas, orchestration_ha."),
    product: str = typer.Option("internal", "--product"),
    dau: Optional[int] = typer.Option(None, "--dau"),
    peak_rps: Optional[float] = typer.Option(None, "--peak-rps"),
    zero_downtime: bool = typer.Option(False, "--zero-downtime"),
    compliance: bool = typer.Option(False, "--compliance"),
    multi_region: bool = typer.Option(False, "--multi-region"),
    team_size: int = typer.Option(1, "--team-size"),
    output: Optional[str] = typer.Option(None, "--output", help="Optional path to write the Markdown runbook."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Generate an operational runbook from the detected stack, readiness and strategy (not executed)."""
    try:
        nf = _nf(project)
        ctx = _strategy_context_from_flags(
            product=product, dau=dau, peak_rps=peak_rps, zero_downtime=zero_downtime, compliance=compliance,
            multi_region=multi_region, team_size=team_size,
        )
        data = nf.runbook(strategy=strategy, context=ctx)
        written = ""
        if output:
            out_path = Path(output).expanduser().resolve()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(data["markdown"], encoding="utf-8")
            written = str(out_path)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    payload = {**data["runbook"], "output_file": written}
    if json_output:
        _emit_json(payload)
    else:
        typer.echo(data["markdown"])
        if written:
            typer.echo(f"Runbook written: {written}")


@app.command()
def cost(
    prices: str = typer.Option(..., "--prices", help="YAML/JSON price catalog with source and retrieval dates (see examples/pricing.template.yaml)."),
    dau: Optional[int] = typer.Option(None, "--dau", help="Daily active users."),
    mau: Optional[int] = typer.Option(None, "--mau", help="Monthly active users."),
    requests_per_session: float = typer.Option(20.0, "--requests-per-session"),
    requests_per_month: Optional[float] = typer.Option(None, "--requests-per-month", help="Override monthly request volume."),
    peak_rps: Optional[float] = typer.Option(None, "--peak-rps"),
    storage_gb: float = typer.Option(10.0, "--storage-gb"),
    egress_gb: float = typer.Option(0.0, "--egress-gb", help="Monthly CDN/egress GB (0 = excluded)."),
    log_gb_per_month: float = typer.Option(1.0, "--log-gb-month"),
    retention_months: int = typer.Option(3, "--retention-months"),
    backup_ratio: float = typer.Option(0.5, "--backup-ratio"),
    backup_copies: int = typer.Option(2, "--backup-copies"),
    ai_input_tokens: int = typer.Option(0, "--ai-input-tokens", help="Monthly AI input tokens."),
    ai_output_tokens: int = typer.Option(0, "--ai-output-tokens", help="Monthly AI output tokens."),
    background_jobs: int = typer.Option(0, "--background-jobs-per-day"),
    avg_job_seconds: float = typer.Option(2.0, "--avg-job-seconds"),
    currency: Optional[str] = typer.Option(None, "--currency", help="Target currency; mismatches are reported, never converted."),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Estimate infrastructure cost tiers from a dated user-supplied price catalog (never live quotes)."""
    from .deployment.cost import CostEstimator, PriceCatalog, Workload

    try:
        catalog = PriceCatalog.from_file(prices)
        workload = Workload(
            daily_active_users=dau, monthly_active_users=mau, requests_per_session=requests_per_session,
            requests_per_month_override=requests_per_month, peak_rps=peak_rps, storage_gb=storage_gb,
            egress_gb_per_month=egress_gb, log_gb_per_month=log_gb_per_month, retention_months=retention_months,
            backup_ratio=backup_ratio, backup_copies=backup_copies, ai_input_tokens_per_month=ai_input_tokens,
            ai_output_tokens_per_month=ai_output_tokens, background_jobs_per_day=background_jobs, avg_job_seconds=avg_job_seconds,
        )
        report = CostEstimator().estimate(catalog, workload, currency=currency)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(report.to_dict())
    else:
        typer.echo(report.to_markdown())


@app.command()
def benchmark(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run built-in deterministic benchmarks (naive baseline vs NeuroForge on the sample fixture)."""
    try:
        nf = _nf(project)
        data = nf.benchmark()
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data)
    else:
        typer.echo(data["markdown"])


@app.command("sources")
def sources(
    query: str = typer.Option("", "--query", "-q", help="Filter by topic/technology."),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """List curated authoritative sources (and provenance trust classification)."""
    registry = SourceRegistry()
    items = registry.search(query) if query else registry.sources
    validator = SourceValidator()
    payload = [{**s.to_dict(), "trust": validator.assess(s.url).to_dict()} for s in items]
    if json_output:
        _emit_json(payload)
    else:
        for item in payload:
            typer.echo(f"- {item['name']} — {item['url']} [{item['trust']['trust']}]")


# --------------------------------------------------------------------------- memory
@memory_app.command("search")
def memory_search(
    query: str = typer.Argument(...),
    limit: int = typer.Option(8, "--limit"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Search project decisions, failures, architecture and sessions."""
    try:
        nf = _nf(project)
        hits = nf.memory.search(query, limit=limit)
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(hits)
    else:
        for hit in hits:
            typer.echo(f"- [{hit['category']}/{hit['id']}] {hit['title']} — {hit['excerpt'][:160]}")
        if not hits:
            typer.echo("No matching memory records.")


@memory_app.command("decisions")
def memory_decisions(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """List architecture decision records."""
    try:
        nf = _nf(project)
        decisions = nf.memory.decisions()
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(decisions)
    else:
        for d in decisions:
            typer.echo(f"- {d['id']} [{d['status']}] {d['title']} (topic: {d.get('topic')})")
        if not decisions:
            typer.echo("No decisions recorded.")


@memory_app.command("failures")
def memory_failures(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """List recorded failure lessons."""
    try:
        nf = _nf(project)
        failures = nf.memory.failures()
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(failures)
    else:
        for f in failures:
            typer.echo(f"- {f['id']} [{f['category']}] {f['hypothesis']} → {f['lesson']}")
        if not failures:
            typer.echo("No failures recorded.")


@memory_app.command("record-decision")
def memory_record_decision(
    title: str = typer.Option(..., "--title"),
    decision: str = typer.Option(..., "--decision"),
    context: str = typer.Option("", "--context"),
    topic: Optional[str] = typer.Option(None, "--topic"),
    affected_file: list[str] = typer.Option([], "--file", help="Affected file (repeatable)."),
    source: list[str] = typer.Option([], "--source", help="Evidence/source (repeatable)."),
    supersedes: Optional[str] = typer.Option(None, "--supersedes", help="ADR id that this decision replaces."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Record an Architecture Decision Record in project memory."""
    try:
        nf = _nf(project)
        pm = PermissionManager(allow_local_writes=nf.config.allow_local_writes)
        pm.require("write.memory", str(nf.config.memory_dir))
        record = nf.memory.record_decision(
            title, context, decision, affected_files=list(affected_file), sources=list(source), supersedes=supersedes, topic=topic
        )
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(record)
    else:
        typer.echo(f"Recorded {record['id']}: {record['title']}")


@memory_app.command("record-failure")
def memory_record_failure(
    task: str = typer.Option(..., "--task"),
    category: str = typer.Option("unknown", "--category"),
    hypothesis: str = typer.Option(..., "--hypothesis"),
    attempt: str = typer.Option(..., "--attempt"),
    outcome: str = typer.Option(..., "--outcome"),
    lesson: str = typer.Option(..., "--lesson"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Record a failed approach so it is not repeated blindly."""
    try:
        nf = _nf(project)
        record = nf.memory.record_failure(task=task, category=category, hypothesis=hypothesis, attempt=attempt, outcome=outcome, lesson=lesson)
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(record)
    else:
        typer.echo(f"Recorded {record['id']} ({record['category']})")


@memory_app.command("show-handover")
def memory_handover(project: Optional[str] = typer.Option(None, "--project", "-p")) -> None:
    """Print the latest session handover."""
    try:
        nf = _nf(project)
        path = nf.config.memory_dir / "sessions" / "latest-handover.md"
        if not path.exists():
            typer.echo("No handover recorded yet.")
            return
        typer.echo(path.read_text(encoding="utf-8"))
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, False)


# --------------------------------------------------------------------------- tech
@tech_app.command("recommend")
def tech_recommend(
    layer: str = typer.Option(..., "--layer", help="backend | frontend | mobile | database | infrastructure"),
    product_type: str = typer.Option(..., "--product", help=f"Product profile: {', '.join(sorted(PRODUCT_PROFILES))}."),
    current: str = typer.Option("", "--current", help="Comma-separated current stack technologies."),
    tdr: bool = typer.Option(False, "--tdr", help="Print a full Technology Decision Record."),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Weighted technology recommendation (curated scores, not benchmarks)."""
    try:
        selector = TechnologySelector()
        stack = [c.strip() for c in current.split(",") if c.strip()]
        rec = selector.recommend(layer, product_type, current_stack=stack)
    except (KeyError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json({"recommendation": rec.to_dict(), "tdr": rec.to_tdr()})
    elif tdr:
        typer.echo(rec.to_tdr())
    else:
        typer.echo(rec.to_markdown())


@tech_app.command("radar")
def tech_radar(
    product_type: str = typer.Option("internal", "--product"),
    current: str = typer.Option("", "--current", help="Comma-separated current stack technologies."),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Print a context-aware technology radar."""
    try:
        helper = TechnologyRadar()
        stack = [c.strip() for c in current.split(",") if c.strip()]
        radar = helper.build(product_type=product_type, current_stack=stack)
    except (KeyError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(radar)
    else:
        typer.echo(helper.to_markdown(radar))


# --------------------------------------------------------------------------- llm
@llm_app.command("status")
def llm_status(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show configured LLM providers (enabled/available/key source) without exposing secrets."""
    try:
        nf = _nf(project)
        data = nf.llm_status()
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data)
        return
    typer.echo(f"Network access: {'allowed' if data['network_allowed'] else 'blocked (set allow_network or NEUROFORGE_ALLOW_NETWORK=true)'}")
    for item in data["providers"]:
        status = "available" if item.get("available") else ("enabled but not ready" if item["enabled"] else "disabled")
        typer.echo(f"- [{item['role']}] {item['kind']}:{item['model'] or '(no model)'} — {status}; base_url={item['base_url'] or '(default)'}; key env={item['api_key_env']} ({'set' if item.get('api_key_present') else 'not set'}); pricing entries={item['pricing_entries']}")
        if item.get("error"):
            typer.echo(f"  error: {item['error']}")
    typer.echo("Deterministic commands (plan/analyze/verify/...) never require an LLM.")


@llm_app.command("ask")
def llm_ask(
    request: str = typer.Argument(..., help="Engineering question or task for the model-assisted workflow."),
    mode: Optional[str] = typer.Option(None, "--mode", "-m", help="report | debug | full_engineering"),
    max_steps: int = typer.Option(6, "--max-steps", help="Maximum model steps (1-20)."),
    allow_tool: list[str] = typer.Option([], "--allow-tool", help="Restrict the model to these tool names (repeatable)."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run the model-assisted workflow: deterministic context, permission-checked tools, structured summary."""
    try:
        nf = _nf(project)
        result = nf.llm_run(request, mode=mode, max_steps=max_steps, allowed_tools=list(allow_tool) if allow_tool else None)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(result.to_dict())
    else:
        typer.echo(result.to_markdown())
    if result.status != "completed":
        raise typer.Exit(code=1)


@llm_app.command("models")
def llm_models(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Discover models from the configured provider (requires network access and credentials)."""
    try:
        nf = _nf(project)
        from .core.permissions import PermissionManager
        from .llm.providers import build_provider

        PermissionManager(allow_network=nf.config.allow_network).require("network.read", nf.config.provider.base_url or "provider")
        provider = build_provider(nf.config.provider)
        if not provider.available:
            raise ValueError("LLM provider is not ready; run `neuroforge llm status`")
        models = provider.list_models()
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json({"provider": provider.name, "models": models})
    else:
        for model in models:
            typer.echo(model)
        if not models:
            typer.echo("Provider returned no models.")


# --------------------------------------------------------------------------- evaluation harness
@eval_app.command("tasks")
def eval_tasks(json_output: bool = typer.Option(False, "--json")) -> None:
    """List the deterministic evaluation tasks and categories."""
    from .benchmark.llm_tasks import list_tasks

    tasks = list_tasks()
    if json_output:
        _emit_json(tasks)
    else:
        for task in tasks:
            typer.echo(f"- [{task['category']}] {task['id']} — {task['title']}")


@eval_app.command("run")
def eval_run(
    configs_file: str = typer.Option(..., "--configs", "-c", help="YAML/JSON file with command-template configurations (see examples/llm_eval_config.example.json)."),
    tasks: str = typer.Option("", "--tasks", help="Comma-separated task ids (default: all tasks)."),
    report_dir: Optional[str] = typer.Option(None, "--report-dir", help="Directory for JSON/Markdown reports (default: .neuroforge/memory/benchmarks)."),
    keep_workspaces: bool = typer.Option(False, "--keep-workspaces", help="Keep temporary task workspaces for inspection."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run configured agent commands on isolated task workspaces and evaluate hidden acceptance checks."""
    try:
        from .benchmark.llm_harness import EvalSuiteRunner, load_eval_configs
        from .benchmark.llm_harness import get_task as select_task

        configs = load_eval_configs(configs_file)
        selected = [item.strip() for item in tasks.split(",") if item.strip()] or None
        report_dir_path = Path(report_dir) if report_dir else None
        if report_dir_path is None:
            try:
                nf = _nf(project)
                report_dir_path = nf.config.memory_dir / "benchmarks"
            except Exception:
                report_dir_path = Path(".neuroforge") / "memory" / "benchmarks"
        suite = EvalSuiteRunner(configs, tasks=[select_task(task_id) for task_id in selected] if selected else None, keep_workspaces=keep_workspaces)
        report = suite.run()
        files = report.save(report_dir_path)
        payload = report.to_dict()
        payload["report_files"] = files
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(payload)
    else:
        typer.echo(report.to_markdown())
        typer.echo(f"Report saved: {files['json']} and {files['markdown']}")
    if any(result.status in {"runner_error", "timeout", "acceptance_error"} for result in report.results):
        raise typer.Exit(code=1)


# --------------------------------------------------------------------------- research
@research_app.command("run")
def research_run(
    online: bool = typer.Option(False, "--online", help="Explicitly allow fetching public feeds (default is offline)."),
    stack: str = typer.Option("", "--stack", help="Comma-separated technologies to prioritise, e.g. django,flutter,python."),
    limit: int = typer.Option(8, "--limit", help="Max items per source."),
    max_age: float = typer.Option(60.0, "--max-age", help="Reuse cached source responses fresher than this many minutes (0 = always check network)."),
    force: bool = typer.Option(False, "--force", help="Ignore freshness cache and conditional headers."),
    for_stack: bool = typer.Option(False, "--for-stack", help="Auto-detect the project stack and fetch only stack-relevant + general AI feeds."),
    feeds_file: Optional[str] = typer.Option(None, "--feeds", help="Custom feeds YAML."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Fetch configured official feeds into the global research archive (deduplicated, cached)."""
    try:
        nf = _nf(project)
        if online:
            nf.config.allow_network = True
        tags = [t.strip() for t in stack.split(",") if t.strip()]
        run = nf.research(
            online=online,
            stack_tags=tags or None,
            limit_per_source=limit,
            feeds_file=feeds_file,
            max_age_minutes=max_age,
            force=force,
            filter_for_stack=for_stack,
        )
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(run.to_dict())
    else:
        typer.echo(run.to_markdown())


@research_app.command("latest")
def research_latest(
    limit: int = typer.Option(20, "--limit"),
    query: str = typer.Option("", "--query", "-q"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show the latest archived research items (from the global archive)."""
    try:
        nf = _nf(project)
        radar = ResearchRadar(nf.config.research_dir)
        items = radar.search(query, limit=limit) if query else radar.latest(limit=limit)
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json([i.to_dict() for i in items])
    else:
        for item in items:
            typer.echo(f"- [{item.relevance_label} {item.relevance_score}] {item.title} — {item.source} ({item.published or 'date unknown'}) {item.link}")
        if not items:
            typer.echo("Research archive is empty. Run `neuroforge research run --online`.")


@research_app.command("watch")
def research_watch(
    kind: str = typer.Option("all", "--kind", help="security | deprecation | all"),
    limit: int = typer.Option(20, "--limit"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show keyword-detected security/deprecation watch signals (verify primary sources before acting)."""
    try:
        if kind not in {"security", "deprecation", "all"}:
            raise ValueError("--kind must be security, deprecation or all")
        nf = _nf(project)
        records = ResearchRadar(nf.config.research_dir).watch(kind, limit=limit)
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(records)
    else:
        if not records:
            typer.echo("No matching watch signals recorded yet.")
        for record in records:
            typer.echo(f"- [{record.get('kind')} / confidence {record.get('confidence')}] {record.get('title')} — {record.get('link')}")
            typer.echo(f"  {record.get('why_it_matters')}")


@research_app.command("stats")
def research_stats(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show global research archive statistics."""
    try:
        nf = _nf(project)
        stats = ResearchRadar(nf.config.research_dir).stats()
    except (NeuroForgeError, OSError, ValueError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(stats)
    else:
        typer.echo(json.dumps(stats, ensure_ascii=False, indent=2))


# --------------------------------------------------------------------------- v0.4 harness / capabilities / agents
def _load_answers_file(path: Optional[str]) -> dict[str, str]:
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("answers file must be a JSON object mapping question ids to answers")
    return {str(k): str(v) for k, v in data.items()}


def _interactive_transport(interactive: bool):
    if not interactive:
        return None
    from .harness import CLIInteractionTransport

    return CLIInteractionTransport()


@harness_app.command("pending")
def harness_pending(
    mission_id: Optional[str] = typer.Argument(None),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show pending structured questions for a mission (default: latest)."""
    try:
        nf = _nf(project)
        from .harness import InteractiveHarness
        from .mission import MissionStore

        mid = mission_id or MissionStore(nf.config.state_dir).latest().id
        harness = InteractiveHarness(nf.root, state_dir=nf.config.state_dir)
        payload = {"mission_id": mid, "pending": harness.pending(mid), "context": harness.resume_context(mid)}
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(payload)
    else:
        if not payload["pending"]:
            typer.echo(f"No pending questions for {payload['mission_id']}.")
        for q in payload["pending"]:
            typer.echo(f"[{q['id']}] ({q['type']}) {q['question']}\n  Why: {q['why_it_matters']}\n  Options: {', '.join(o['label'] for o in q.get('options', [])) or 'free text'}")


@harness_app.command("answer")
def harness_answer(
    mission_id: str = typer.Argument(...),
    question_id: str = typer.Argument(...),
    answer: str = typer.Option(..., "--answer", "-a"),
    source: str = typer.Option("USER_CLARIFIED", "--source", help="USER_CLARIFIED for normal answers; USER_EXPLICIT is required for authorization questions."),
    resume_after: bool = typer.Option(False, "--resume", help="Resume the mission after recording the answer."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Record a real user answer; clarification answers never authorize restricted operations."""
    try:
        nf = _nf(project)
        from .harness import InteractiveHarness

        harness = InteractiveHarness(nf.root, state_dir=nf.config.state_dir)
        answered = harness.submit_answer(mission_id, question_id, answer, source=source)
        payload: dict[str, object] = {"ok": True, "question": answered, "pending": harness.pending(mission_id)}
        if resume_after:
            payload["resumed"] = nf.resume_mission(mission_id)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(payload)
    else:
        typer.echo(f"Recorded answer for {question_id}. Pending questions: {len(harness.pending(mission_id))}")
        if resume_after:
            typer.echo(f"Mission outcome: {payload['resumed']['mission'].get('outcome') or payload['resumed']['mission'].get('state')}")


@harness_app.command("context")
def harness_context(
    mission_id: str = typer.Argument(...),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Reconstruct objective, pending work, decisions, evidence, approvals and retries after restart/compaction."""
    try:
        nf = _nf(project)
        from .harness import InteractiveHarness

        payload = InteractiveHarness(nf.root, state_dir=nf.config.state_dir).resume_context(mission_id)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(payload)
    else:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


@capabilities_app.command("list")
def capabilities_list(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """List versioned acquired/registered capabilities."""
    try:
        nf = _nf(project)
        from .capabilities import CapabilityRegistry

        rows = [r.to_dict() for r in CapabilityRegistry(nf.config.state_dir).list_all()]
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(rows)
    else:
        for row in rows:
            typer.echo(f"- {row['capability_id']}@{row['version']} [{row['status']}] L{row['maturity_level']} — {row['title']}")


@capabilities_app.command("gaps")
def capabilities_gaps(
    request: str = typer.Option("", "--request"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Detect capability gaps from the project and request."""
    try:
        nf = _nf(project)
        from .capabilities import CapabilityAcquisitionEngine

        gaps = [gap.to_dict() for gap in CapabilityAcquisitionEngine(nf.root, state_dir=nf.config.state_dir).detect_gaps(request=request)]
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(gaps)
    else:
        for gap in gaps:
            typer.echo(f"- {gap['gap_id']} ({gap['category']}): {gap['description']}")


@capabilities_app.command("acquire")
def capabilities_acquire(
    gap_id: str = typer.Argument(..., help="Gap id such as parser.toml."),
    approve: bool = typer.Option(False, "--approve", help="Explicitly approve local installation after isolated checks pass."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run the 12-stage acquisition lifecycle; privileged installs only produce a plan."""
    try:
        nf = _nf(project)
        from .capabilities import CapabilityAcquisitionEngine

        engine = CapabilityAcquisitionEngine(nf.root, state_dir=nf.config.state_dir)
        gaps = {gap.gap_id: gap for gap in engine.detect_gaps(request=gap_id)}
        if gap_id not in gaps:
            if gap_id in {"parser.toml", "parser.yaml"}:
                from .capabilities import CapabilityGap

                gaps[gap_id] = CapabilityGap(gap_id=gap_id, category="missing_parser", description=f"Acquire {gap_id}", capability_kind="parser", target=gap_id.split(".")[-1], evidence=["explicit request"])
            else:
                raise ValueError(f"gap '{gap_id}' was not detected; run `neuroforge capabilities gaps`")
        run = engine.acquire(gaps[gap_id], approve=approve, activate=True)
        payload = run.to_dict()
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(payload)
    else:
        typer.echo(f"{run.gap.gap_id}: {run.status} — {run.summary}")
    if run.status not in {"active", "verified", "awaiting_approval", "requires_approval"}:
        raise typer.Exit(code=1)


@capabilities_app.command("run")
def capabilities_run(
    capability_id: str = typer.Argument(...),
    action: str = typer.Option("parse", "--action"),
    text: str = typer.Option("", "--text"),
    input_file: Optional[str] = typer.Option(None, "--input-file"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Execute an active acquired capability through its installed adapter."""
    try:
        nf = _nf(project)
        from .capabilities import CapabilityAcquisitionEngine

        payload_text = Path(input_file).read_text(encoding="utf-8") if input_file else text
        result = CapabilityAcquisitionEngine(nf.root, state_dir=nf.config.state_dir).execute(capability_id, action, {"text": payload_text})
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(result)
    else:
        typer.echo(json.dumps(result, ensure_ascii=False, indent=2))
    if not result.get("ok"):
        raise typer.Exit(code=1)


@capabilities_app.command("rollback")
def capabilities_rollback(
    acquisition_id: str = typer.Argument(...),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Disable/remove an acquired capability and restore no installed files remain."""
    try:
        nf = _nf(project)
        from .capabilities import CapabilityAcquisitionEngine

        payload = CapabilityAcquisitionEngine(nf.root, state_dir=nf.config.state_dir).rollback(acquisition_id)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(payload) if json_output else typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


@agents_app.command("list")
def agents_list(json_output: bool = typer.Option(False, "--json")) -> None:
    """List the 14 canonical engineering roles."""
    from .agents.engineering_roles import ENGINEERING_ROLES

    rows = [{"id": role.id, "title": role.title, "mission": role.mission, "permissions": list(role.permissions)} for role in ENGINEERING_ROLES.values()]
    if json_output:
        _emit_json(rows)
    else:
        for row in rows:
            typer.echo(f"- {row['id']}: {row['title']} — {row['mission']}")


@agents_app.command("run")
def agents_run(
    role_id: str = typer.Argument(...),
    task: str = typer.Option(..., "--task"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Dispatch one real tool-backed agent role."""
    try:
        nf = _nf(project)
        from .agents.engine import EngineeringAgentExecutor

        result = EngineeringAgentExecutor(nf.root, state_dir=nf.config.state_dir).run_role(role_id, task)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(result.to_dict())
    else:
        typer.echo(f"[{result.status}] {result.role}: {result.summary}")


# --------------------------------------------------------------------------- v0.4 specialized commands
@research_app.command("deep")
def research_deep(
    question: str = typer.Argument(...),
    profile: Optional[str] = typer.Option(None, "--profile", help="focused | deep | comprehensive"),
    online: bool = typer.Option(False, "--online", help="Explicitly allow official docs/GitHub/arXiv network providers."),
    max_queries: int = typer.Option(80, "--max-queries"),
    max_seconds: float = typer.Option(90.0, "--max-seconds"),
    resume_run: Optional[str] = typer.Option(None, "--resume-run"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run provider-independent deep discovery with numerical floors, saturation, counter-research and persisted state."""
    try:
        nf = _nf(project)
        from .deepresearch import DeepResearchEngine, ResearchBudget, build_default_research_providers

        engine = DeepResearchEngine(nf.root, providers=build_default_research_providers(allow_network=online))
        budget = ResearchBudget(max_queries=max_queries, max_seconds=max_seconds, max_sources=max(200, max_queries * 5))
        report = engine.resume(resume_run, budget=budget) if resume_run else engine.run(question, profile=profile, budget=budget)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(report.to_dict())
    else:
        typer.echo(report.to_markdown())


@app.command("ui-audit")
def ui_audit(
    url: str = typer.Option(..., "--url"),
    viewports: str = typer.Option("mobile-390,small-320,desktop-1440", "--viewports"),
    screenshots: Optional[str] = typer.Option(None, "--screenshots"),
    authorized: bool = typer.Option(False, "--authorized"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Real browser UI audit: console/network, overflow, broken images, labels, contrast and screenshots."""
    try:
        from .ui import BrowserEngineeringEngine
        from .ui.verify_browser import _parse_viewports

        audit = BrowserEngineeringEngine().audit(url, viewports=_parse_viewports(viewports), screenshot_dir=screenshots, authorized=authorized)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(audit.to_dict())
    else:
        typer.echo(f"UI audit {audit.status}: {len(audit.issues)} issue(s), {len(audit.screenshots)} screenshot(s)")
        for issue in audit.issues[:15]:
            typer.echo(f"- [{issue.severity}] {issue.viewport} {issue.rule}: {issue.detail}")
    if audit.status != "passed":
        raise typer.Exit(code=1)


@app.command("ui-repair")
def ui_repair(
    url: str = typer.Option(..., "--url"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Repair a reproducible responsive overflow transactionally with before/after browser evidence."""
    try:
        nf = _nf(project)
        from .ui import UIRepairService

        result = UIRepairService(nf.root, state_dir=nf.config.state_dir).repair_overflow(url)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    data = result.to_dict()
    if json_output:
        _emit_json(data)
    else:
        typer.echo(f"UI repair verified={data['verified']} status={data['repair'].get('status')} files={data['repair'].get('changed_files')}")
    if not data["verified"]:
        raise typer.Exit(code=1)


@app.command("business-analyze")
def business_analyze(
    request: str = typer.Option("", "--request"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Business/domain intelligence with classified requirements and traceable rules."""
    try:
        nf = _nf(project)
        from .product.business import BusinessIntelligenceEngine

        report = BusinessIntelligenceEngine(nf.root).analyze(request)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(report.to_dict()) if json_output else typer.echo(report.to_markdown())


@app.command("generate-business-tests")
def generate_business_tests(
    output: str = typer.Option("tests/test_generated_business_rules.py", "--output"),
    request: str = typer.Option("", "--request"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Generate pytest business-rule tests from traceable project rules or explicit hypotheses."""
    try:
        nf = _nf(project)
        from .product.business import BusinessIntelligenceEngine, BusinessRuleTestGenerator

        report = BusinessIntelligenceEngine(nf.root).analyze(request)
        result = BusinessRuleTestGenerator().generate(report, output, root=nf.root)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(result.to_dict()) if json_output else typer.echo(f"Generated {result.tests_generated} test(s) in {result.output_file}")


@app.command("test-quality")
def test_quality(
    paths: Optional[list[str]] = typer.Argument(None),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Static weak-test assessment (always-pass, missing assertions/negative cases, skips, broad mocks)."""
    try:
        nf = _nf(project)
        from .testing.test_intelligence import TestQualityAssessor

        report = TestQualityAssessor().analyze(nf.root, paths=list(paths) if paths else None)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(report.to_dict()) if json_output else typer.echo(report.to_markdown())


@app.command("mutation")
def mutation(
    test_cmd: str = typer.Option(..., "--test-cmd"),
    files: Optional[list[str]] = typer.Option(None, "--file", "-f"),
    max_mutants: int = typer.Option(15, "--max-mutants"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run mutation testing in an isolated temporary copy; project files are never modified."""
    try:
        nf = _nf(project)
        from .testing.test_intelligence import MutationTester

        report = MutationTester(nf.root).run(test_cmd, files=list(files) if files else None, max_mutants=max_mutants)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(report.to_dict()) if json_output else typer.echo(report.to_markdown())
    if report.status != "completed":
        raise typer.Exit(code=1)


@app.command("performance-audit")
def performance_audit(
    database: Optional[str] = typer.Option(None, "--database", help="SQLite database path (relative to project)."),
    where_columns: str = typer.Option("", "--where-columns", help="e.g. orders:customer_name,status;items:order_id"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Static performance/N+1/asset and SQLite query-plan investigation (no unmeasured optimization claims)."""
    try:
        nf = _nf(project)
        from .testing.performance import PerformanceAnalyzer

        columns: dict[str, list[str]] = {}
        for part in where_columns.split(";"):
            if ":" in part:
                table, cols = part.split(":", 1)
                columns[table.strip()] = [c.strip() for c in cols.split(",") if c.strip()]
        report = PerformanceAnalyzer(nf.root).analyze(database=database, where_columns=columns)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(report.to_dict()) if json_output else typer.echo(report.to_markdown())


@app.command("security-audit")
def security_audit(
    url: Optional[str] = typer.Option(None, "--url"),
    authorized: bool = typer.Option(False, "--authorized"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Security investigation separating confirmed observations from potential findings."""
    try:
        nf = _nf(project)
        from .testing.security_workflow import SecurityInvestigator

        report = SecurityInvestigator(nf.root).investigate(url=url, authorized=authorized)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(report.to_dict()) if json_output else typer.echo(report.to_markdown())


@app.command("health")
def health(
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Per-dimension project health with traceable evidence and no unexplained aggregate score."""
    try:
        nf = _nf(project)
        from .intelligence.health import ProjectHealthAssessor

        report = ProjectHealthAssessor(nf.root).assess()
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(report.to_dict()) if json_output else typer.echo(report.to_markdown())


@app.command("infra-assess")
def infra_assess(
    facts_file: Optional[str] = typer.Option(None, "--facts-file"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Infrastructure options from single VPS to HA with cost/complexity/migration/backup/rollback/risks."""
    try:
        nf = _nf(project)
        from .deployment.infrastructure import InfrastructureAssessor

        facts = json.loads(Path(facts_file).read_text(encoding="utf-8")) if facts_file else {}
        report = InfrastructureAssessor(nf.root).assess(facts=facts)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(report) if json_output else typer.echo(json.dumps(report, ensure_ascii=False, indent=2))


@app.command("delivery-plan")
def delivery_plan(
    request: str = typer.Argument(...),
    mode: str = typer.Option("full_engineering", "--mode"),
    workflow: str = typer.Option("general", "--workflow"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Adaptive DISCOVER..RELEASE lifecycle plan; release always requires approval."""
    try:
        from .mission.delivery import DeliveryLifecyclePlanner

        payload = DeliveryLifecyclePlanner().plan(request, mode=mode, workflow_id=workflow)
    except (ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(payload) if json_output else typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


@app.command("benchmark-engineering")
def benchmark_engineering(
    config: str = typer.Option(..., "--config", help="JSON file with tasks and arms command templates."),
    report_dir: Optional[str] = typer.Option(None, "--report-dir"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run reproducible engineering benchmark arms on isolated snapshots with hidden tests."""
    try:
        nf = _nf(project)
        from .benchmark.engineering import BenchmarkArm, BenchmarkTask, EngineeringBenchmarkRunner

        data = json.loads(Path(config).read_text(encoding="utf-8"))
        tasks = [BenchmarkTask(id=str(t["id"]), prompt=str(t["prompt"]), snapshot_dir=t["snapshot_dir"], hidden_test_files=dict(t.get("hidden_test_files") or {}), hidden_test_command=list(t["hidden_test_command"]), requirements=list(t.get("requirements") or []), time_budget_seconds=int(t.get("time_budget_seconds", 120)), tool_permissions=list(t.get("tool_permissions") or [])) for t in data.get("tasks", [])]
        arms = [BenchmarkArm(name=str(a["name"]), command=a["command"], kind=str(a.get("kind", "command_template")), environment=dict(a.get("environment") or {}), notes=str(a.get("notes") or "")) for a in data.get("arms", [])]
        if not tasks or not arms:
            raise ValueError("benchmark config requires at least one task and one arm")
        report = EngineeringBenchmarkRunner(nf.root, tasks=tasks, arms=arms, report_dir=report_dir or (nf.config.memory_dir / "benchmarks" / "engineering")).run()
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(report) if json_output else typer.echo(f"Benchmark saved: {report['report_files']['json']} and {report['report_files']['markdown']}")


@app.command("self-guard")
def self_guard(
    files: Optional[list[str]] = typer.Option(None, "--file", "-f"),
    allow_policy_change: bool = typer.Option(False, "--allow-policy-change"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Check whether self-engineering targets touch protected policy/trusted configuration."""
    try:
        nf = _nf(project)
        from .agents.self_engineering import SelfEngineeringGuard

        payload = SelfEngineeringGuard(nf.root).validate_change(list(files or []), allow_policy_change=allow_policy_change)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    _emit_json(payload) if json_output else typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    if not payload["allowed"]:
        raise typer.Exit(code=1)


@app.command("benchmark-ai-first")
def benchmark_ai_first(
    runs: int = typer.Option(3, "--runs", min=1, max=10),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run the deterministic AI-first benchmark (native host tools vs same host + optional NeuroForge assistance)."""
    try:
        nf = _nf(project)
        from .benchmark.ai_first import run_ai_first_benchmark, write_ai_first_benchmark

        report = run_ai_first_benchmark(runs=runs)
        report["report_files"] = write_ai_first_benchmark(report, Path(nf.config.state_dir) / "reports")
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(report)
    else:
        typer.echo(report["markdown"])


@app.command()
def assist(
    host_capability: Optional[list[str]] = typer.Option(None, "--host-capability", help="Host fact as name=available|unavailable|unknown (repeatable). Only real host facts should be supplied."),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show the AI-first assistance contract, optional capability catalogue and honest host capability status."""
    try:
        nf = _nf(project)
        supplied: dict[str, str] = {}
        for item in host_capability or []:
            if "=" not in item:
                raise ValueError("--host-capability must use name=available|unavailable|unknown")
            name, value = item.split("=", 1)
            supplied[name.strip()] = value.strip().lower()
        data = nf.assistance(supplied or None)
    except (NeuroForgeError, OSError, ValueError, KeyError) as exc:
        _fail(exc, json_output)
        return
    if json_output:
        _emit_json(data)
        return
    from .assist.sovereignty import render_assistance_contract

    typer.echo(render_assistance_contract())
    typer.echo("Host capabilities (unknown is never claimed available):")
    for name, status in data["host_capabilities"].items():
        typer.echo(f"- {name}: {status['status']}")
    typer.echo("Optional assistance catalogue:")
    for item in data["catalog"]:
        typer.echo(f"- {item['name']} (optional): {item['purpose']} Native alternative: {item['native_alternative']}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
