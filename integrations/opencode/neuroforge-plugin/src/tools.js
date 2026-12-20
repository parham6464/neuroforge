/**
 * NeuroForge tools for OpenCode.
 *
 * Pure, dependency-free tool definitions so they can be unit tested with
 * `node --test` without the OpenCode host. Every tool shells out to
 * `python -m neuroforge --json ...` with an argument array (no shell).
 */
import { spawnSync } from "node:child_process";

const MAX_CONTENT_CHARS = 60000;
const MAX_JSON_BYTES = 10500; // stay below OpenCode's 12,000-character tool-result cap

function truncate(text, limit = MAX_CONTENT_CHARS) {
  if (text.length <= limit) return text;
  return text.slice(0, limit) + `\n…[truncated ${text.length - limit} characters; rerun the CLI with --json for the full record]`;
}

function clip(value, max) {
  const text = typeof value === "string" ? value : JSON.stringify(value ?? "");
  return text.length > max ? text.slice(0, Math.max(0, max - 1)) + "…" : text;
}

function byteLength(text) {
  return Buffer.byteLength(text, "utf8");
}

/** Valid JSON always: oversized payloads become a truncation envelope, never broken JSON. */
export function jsonPayload(data, maxBytes = MAX_JSON_BYTES) {
  const text = JSON.stringify(data);
  if (byteLength(text) <= maxBytes) return text;
  const envelope = {
    _truncated: true,
    _original_bytes: byteLength(text),
    note: "Result exceeded the host tool-result budget; preview only. Run the NeuroForge CLI with --json or read plan_file for the full result.",
  };
  const overhead = byteLength(JSON.stringify(envelope)) + 32;
  let budget = Math.max(200, maxBytes - overhead);
  let preview = text.slice(0, budget);
  while (byteLength(preview) > budget && preview.length > 120) preview = preview.slice(0, Math.floor(preview.length * 0.9));
  envelope.preview = preview;
  return JSON.stringify(envelope);
}

function stringList(value) {
  return Array.isArray(value) ? value.filter((v) => typeof v === "string" && v.trim().length > 0) : [];
}

/** Slim plan payload for an agent context window: diagnostics stay in the CLI/session JSON. */
export function compactPlan(data) {
  const sections = data.sections || {};
  const overview = sections.overview || {};
  const architecture = sections.architecture || {};
  const product = sections.product || {};
  const blueprint = data.blueprint || {};
  const deep = sections.deep_engineering || {};
  const impact = sections.impact || null;
  const reqs = Array.isArray(product.requirements) ? product.requirements : [];
  const counts = {};
  for (const req of reqs) counts[req.category] = (counts[req.category] || 0) + 1;
  const pickReq = (req) => ({
    id: req.id, title: clip(req.title, 90), category: req.category, discovered: req.discovered,
    coverage: req.coverage, risk_if_missing: clip(req.risk_if_missing || "", 70), rationale: clip(req.rationale || "", 110),
  });
  return {
    run_id: data.run_id,
    project: data.project,
    mode: data.mode,
    intent: data.intent,
    overview: {
      file_count: overview.file_count, languages: overview.languages, symbol_count: overview.symbol_count,
      route_count: overview.route_count, model_count: overview.model_count,
      test_file_count: overview.test_file_count, test_files: (overview.test_files || []).slice(0, 10),
      parse_error_count: (overview.parse_errors || []).length,
    },
    architecture: {
      style: architecture.architecture_style, stack: architecture.stack, primary_language: architecture.primary_language,
    },
    product: {
      domains: (product.domains || []).slice(0, 3).map((d) => ({ domain: d.domain, title: d.title, confidence: d.confidence, score: d.score, request_hits: d.request_hits })),
      domain_confident: product.domain_confident,
      roles: product.roles,
      requirement_counts: counts,
      discovered_requirements: reqs.filter((r) => r.discovered && ["essential", "expected"].includes(r.category)).map(pickReq),
      optional_capabilities: reqs.filter((r) => r.category === "optional").slice(0, 6).map((r) => clip(r.title, 80)),
      assumptions: reqs.filter((r) => r.category === "assumption").slice(0, 4).map((r) => ({ title: clip(r.title, 90), rationale: clip(r.rationale || "", 100) })),
      open_questions: (product.open_questions || []).slice(0, 5).map((q) => clip(q, 130)),
    },
    blueprint: {
      task_id: blueprint.task_id, request: clip(blueprint.request || "", 220), goal: clip(blueprint.goal || "", 220),
      mode: blueprint.mode, revision: blueprint.revision,
      current_state: clip(blueprint.current_state || "", 300),
      steps: (blueprint.steps || []).map((s) => ({
        order: s.order, title: clip(s.title, 100), description: clip(s.description, 180),
        files: (s.files || []).slice(0, 6), tests: (s.tests || []).slice(0, 4), done_when: clip(s.done_when || "", 130),
      })),
      affected_files: (blueprint.affected_files || []).slice(0, 16),
      must_not_touch: (blueprint.must_not_touch || []).slice(0, 8),
      dependencies: (blueprint.dependencies || []).slice(0, 6).map((d) => clip(d, 130)),
      business_rules: (blueprint.business_rules || []).slice(0, 5).map((x) => clip(x, 140)),
      risks: (blueprint.risks || []).slice(0, 5).map((x) => clip(x, 150)),
      alternatives: (blueprint.alternatives || []).slice(0, 3).map((x) => clip(x, 130)),
      test_requirements: (blueprint.test_requirements || []).slice(0, 5).map((x) => clip(x, 130)),
      acceptance_criteria: (blueprint.acceptance_criteria || []).slice(0, 7).map((x) => clip(x, 150)),
      rollback: clip(blueprint.rollback || "", 150),
      discovered_scope: (blueprint.discovered_scope || []).slice(0, 4).map((x) => clip(x, 130)),
      out_of_scope_ideas: (blueprint.out_of_scope_ideas || []).slice(0, 3).map((x) => clip(x, 120)),
      unknown_questions: (blueprint.unknown_questions || []).slice(0, 4).map((x) => clip(x, 130)),
      task_id_full: undefined,
    },
    impact: impact ? {
      risk: impact.risk, risk_reasons: (impact.risk_reasons || []).slice(0, 4).map((x) => clip(x, 130)),
      direct_dependents: (impact.direct_dependents || []).slice(0, 12),
      transitive_dependents: (impact.transitive_dependents || []).slice(0, 18),
      affected_routes: (impact.affected_routes || []).slice(0, 8).map((r) => `${r.method} ${r.path} (${r.file})`),
      affected_models: (impact.affected_models || []).slice(0, 5).map((m) => `${m.name} (${m.file})`),
      affected_tests: (impact.affected_tests || []).slice(0, 10), migration_required: impact.migration_required,
      unknowns: (impact.unknowns || []).slice(0, 4).map((x) => clip(x, 110)),
    } : null,
    knowledge: (sections.knowledge || []).slice(0, 3).map((k) => ({ title: clip(k.title, 90), publisher: clip(k.publisher, 50), url: k.url, heading: clip(k.heading, 70) })),
    memory_hits: (sections.memory_hits || []).slice(0, 3).map((m) => ({ category: m.category, id: m.id, title: clip(m.title, 80), excerpt: clip(m.excerpt || "", 100) })),
    evidence: data.evidence || [],
    findings: data.findings || [],
    gate: data.gate,
    deep_engineering: {
      plan_id: deep.plan_id, profile: deep.profile, status: deep.status, needs_human_input: deep.needs_human_input,
      intent: deep.intent ? { primary_intent: deep.intent.primary_intent, confidence: deep.intent.confidence, mode: deep.intent.mode } : null,
      agents: (deep.agents || []).map((a) => a.role).slice(0, 12),
      questions: (deep.questions || []).slice(0, 5).map((q) => ({ id: q.id, type: q.type, question: clip(q.question || "", 140), options: (q.options || []).map((o) => o.label).slice(0, 4), recommended_option: q.recommended_option || "" })),
      research_plan: deep.research_plan ? { required: deep.research_plan.required, status: deep.research_plan.status, profile: deep.research_plan.profile } : null,
      capability_gaps: ((deep.capability_plan || {}).missing || []).map((g) => g.gap_id).slice(0, 8),
      report_sections: deep.report_sections || [],
    },
    context_budget: {
      total_chars: sections.context?.total_chars, max_chars: sections.context?.max_chars,
      estimated_tokens: sections.context?.estimated_tokens, sections: (sections.context?.sections || []).map((s) => s.name),
      dropped: sections.context?.dropped,
    },
    plan_file: sections.plan_file,
    note: "Planning output only; no source files were changed. Implement per mode: never edit code in report mode. Attach executed evidence before claiming completion.",
  };
}

/** Fit the compact plan into the host tool-result budget while keeping it valid JSON. */
export function fitPlanPayload(plan, maxBytes = MAX_JSON_BYTES) {
  let text = JSON.stringify(plan);
  if (byteLength(text) <= maxBytes) return text;
  const trimmed = JSON.parse(text);
  trimmed.note = "Trimmed to fit the host tool-result budget. Full details are in plan_file and via `neuroforge ... --json`.";
  if (trimmed.blueprint) {
    trimmed.blueprint.steps = (trimmed.blueprint.steps || []).map((s) => ({
      order: s.order, title: clip(s.title, 80), description: clip(s.description, 110), files: (s.files || []).slice(0, 4), done_when: clip(s.done_when || "", 90),
    }));
    for (const key of ["business_rules", "dependencies", "risks", "test_requirements", "discovered_scope", "out_of_scope_ideas", "unknown_questions"]) {
      if (Array.isArray(trimmed.blueprint[key])) trimmed.blueprint[key] = trimmed.blueprint[key].slice(0, 3).map((x) => clip(x, 95));
    }
    if (Array.isArray(trimmed.blueprint.acceptance_criteria)) trimmed.blueprint.acceptance_criteria = trimmed.blueprint.acceptance_criteria.slice(0, 5).map((x) => clip(x, 100));
    trimmed.blueprint.current_state = clip(trimmed.blueprint.current_state || "", 180);
  }
  if (trimmed.product) {
    trimmed.product.discovered_requirements = (trimmed.product.discovered_requirements || []).map((r) => ({
      id: r.id, title: clip(r.title, 70), category: r.category, discovered: r.discovered, coverage: r.coverage, risk_if_missing: clip(r.risk_if_missing || "", 50),
    }));
    trimmed.product.assumptions = (trimmed.product.assumptions || []).slice(0, 2).map((a) => ({ title: clip(a.title, 70) }));
  }
  text = JSON.stringify(trimmed);
  if (byteLength(text) <= maxBytes) return text;
  // Final fallback: keep essential structure (mode, product discovery IDs, step count/titles, gate, plan file) valid JSON.
  const minimal = {
    run_id: plan.run_id, project: plan.project, mode: plan.mode, intent: plan.intent, overview: plan.overview,
    architecture: plan.architecture,
    product: {
      domains: (plan.product?.domains || []).slice(0, 2),
      domain_confident: plan.product?.domain_confident,
      roles: (plan.product?.roles || []).slice(0, 6),
      requirement_counts: plan.product?.requirement_counts,
      discovered_requirements: (plan.product?.discovered_requirements || []).map((r) => ({ id: r.id, title: clip(r.title, 45), category: r.category, discovered: r.discovered, coverage: r.coverage })),
      open_questions: (plan.product?.open_questions || []).slice(0, 3).map((q) => clip(q, 80)),
    },
    blueprint: {
      task_id: plan.blueprint?.task_id, goal: clip(plan.blueprint?.goal || "", 140), mode: plan.blueprint?.mode,
      current_state: clip(plan.blueprint?.current_state || "", 140),
      steps: (plan.blueprint?.steps || []).map((s) => ({ order: s.order, title: clip(s.title, 55), files: (s.files || []).slice(0, 4) })),
      affected_files: (plan.blueprint?.affected_files || []).slice(0, 10),
      risks: (plan.blueprint?.risks || []).slice(0, 3).map((x) => clip(x, 80)),
      acceptance_criteria: (plan.blueprint?.acceptance_criteria || []).slice(0, 3).map((x) => clip(x, 80)),
    },
    impact: plan.impact ? { risk: plan.impact.risk, direct_dependents: (plan.impact.direct_dependents || []).slice(0, 8), affected_routes: (plan.impact.affected_routes || []).slice(0, 4) } : null,
    evidence: plan.evidence || [], findings: plan.findings || [], context_budget: plan.context_budget || null,
    gate: plan.gate, plan_file: plan.plan_file, note: "Reduced to essentials to fit the host tool-result budget; read plan_file and run the NeuroForge CLI with --json for complete details.",
  };
  text = JSON.stringify(minimal);
  if (byteLength(text) <= maxBytes) return text;
  return JSON.stringify({ run_id: plan.run_id, project: plan.project, mode: plan.mode, architecture: plan.architecture, overview: plan.overview, evidence: plan.evidence || [], findings: plan.findings || [], gate: plan.gate, plan_file: plan.plan_file, note: minimal.note });
}

/**
 * @param {{directory: string, python?: string, timeoutMs?: number, env?: Record<string,string|undefined>}} options
 */
/** Slim persistent-mission payload: state, live tasks, findings, gate and report stay valid JSON under the host cap. */
export function compactMission(data) {
  const mission = data.mission || data;
  const report = data.report || mission.report || {};
  const graph = mission.task_graph || {};
  const tasks = (graph.tasks || []).slice(-18).map((task) => ({
    id: clip(task.id || "", 70), title: clip(task.title || "", 65), status: task.status,
    verification: task.verification_status, outcome: clip(task.actual_outcome || "", 100),
    depends_on: (task.depends_on || []).slice(0, 6), priority: task.priority, risk: task.risk,
  }));
  const gateChecksAll = mission.gate_report?.checks || [];
  const gateChecks = [...gateChecksAll]
    .sort((a, b) => Number(["passed", "not_applicable"].includes(a.status)) - Number(["passed", "not_applicable"].includes(b.status)))
    .slice(0, 10)
    .map((check) => ({
      id: clip(check.id || "", 60), name: clip(check.name || "", 55), required: check.required,
      status: check.status, classification: check.classification,
      actual: clip(check.actual || "", 85),
    }));
  const gate = mission.gate_report ? {
    verdict: mission.gate_report.verdict,
    summary: clip(mission.gate_report.summary || "", 180),
    checks: gateChecks,
    checks_truncated: gateChecksAll.length > gateChecks.length,
  } : null;
  const payload = {
    mission_id: mission.id, state: mission.state, mode: mission.mode,
    workflow: mission.workflow?.id, workflow_title: mission.workflow?.title,
    objective: clip(mission.request || "", 220), outcome: mission.outcome,
    outcome_reason: clip(mission.outcome_reason || "", 320),
    steps_executed: mission.steps_executed, repair_attempts: mission.repair_attempts,
    interaction: {
      state: mission.interaction?.state || "RUNNING",
      pending_questions: (mission.interaction?.pending_questions || []).slice(0, 6).map((q) => ({
        id: q.id, type: q.type, question: clip(q.question || "", 150), why_it_matters: clip(q.why_it_matters || "", 120),
        options: (q.options || []).slice(0, 5).map((o) => o.label), recommended_option: q.recommended_option || "", required: q.required !== false,
      })),
    },
    changed_files: Object.keys(mission.changes || {}),
    review: mission.review ? { verdict: mission.review.verdict, files: mission.review.reviewed_files || [] } : null,
    findings: (mission.findings || []).slice(0, 8).map((f) => ({ severity: f.severity, category: f.category, title: clip(f.title || "", 90), file: f.file || undefined })),
    tasks,
    task_counts: graph.counts || {},
    tasks_truncated: (graph.tasks || []).length > 18,
    transitions: (mission.state_history || []).slice(-30).map((h) => h.to_state),
    gate,
    report: {
      tested: (report.tested || []).slice(0, 10).map((t) => ({ name: clip(t.name || "", 65), status: t.status, required: t.required, detail: clip(t.detail || "", 110) })),
      changes: (report.changes || []).slice(0, 6).map((c) => ({ title: clip(c.title || "", 80), files: c.files || [], detail: clip(c.detail || "", 120) })),
      unresolved: (report.unresolved || []).slice(0, 6).map((x) => clip(x, 160)),
      remaining_risks: (report.remaining_risks || []).slice(0, 5).map((x) => clip(x, 140)),
      confidence: report.confidence || {},
      markdown_excerpt: clip(report.markdown || "", 1200),
    },
    events: Array.isArray(data.events) ? data.events.slice(-8).map((e) => ({ event: e.event, state: e.state, at: e.at })) : undefined,
    note: "Persistent mission summary. Full evidence and report: `neuroforge mission-status --json` or .neuroforge/missions/<id>/.",
  };
  return payload;
}

export function compactMaturity(data) {
  return {
    project: data.project,
    primary_language: data.inventory?.primary_language,
    is_polyglot: data.inventory?.is_polyglot,
    detected_languages: (data.detected_languages || []).slice(0, 20).map((item) => ({
      language: item.language, adapter: item.adapter,
      level: item.maturity?.level, status: item.maturity?.status,
      capabilities: (item.maturity?.capabilities || []).map((c) => `${c.capability}:${c.status}`),
    })),
    adapters: (data.adapters || []).map((row) => ({
      adapter: row.adapter_id, level: row.maturity.level, status: row.maturity.status,
      capabilities: (row.maturity.capabilities || []).map((c) => `${c.capability}:${c.status}`),
      native: (row.maturity.capabilities || []).find((c) => c.capability === "native_execution")?.status,
      autonomous: (row.maturity.capabilities || []).find((c) => c.capability === "autonomous_engineering")?.status,
    })),
    note: "Official L1-L5: SUPPORTED only after conformance checks pass. BLOCKED/NOT_RUN are never boosted to supported. Run `neuroforge maturity --native --repairs --json` for tool versions and evidence.",
  };
}

export function createTools({ directory, python = "python", timeoutMs = 240000, env = process.env }) {
  const run = (args, timeout = timeoutMs) => {
    const childEnv = { ...env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" };
    const result = spawnSync(python, ["-m", "neuroforge", ...args], {
      cwd: directory,
      env: childEnv,
      encoding: "utf-8",
      timeout,
      maxBuffer: 48 * 1024 * 1024,
      windowsHide: true,
      shell: false,
    });
    if (result.error) {
      return { launchError: `Could not run NeuroForge with "${python}": ${result.error.message}. Install it (pip install -e <repo>) or set the Python executable in the plugin options.` };
    }
    return { status: result.status, stdout: result.stdout || "", stderr: result.stderr || "" };
  };

  const format = (result) => {
    if (result.launchError) return { content: result.launchError, isError: true };
    let data = null;
    try {
      data = JSON.parse(result.stdout);
    } catch {
      data = null;
    }
    if (data && data.ok === false) {
      return { content: `NeuroForge error: ${data.error || "unknown error"} (${data.error_type || "error"})`, isError: true };
    }
    if (result.status === 2) {
      return { content: truncate(result.stderr || result.stdout || "NeuroForge refused the request (exit code 2)."), isError: true };
    }
    if (data !== null && data !== undefined) {
      // Exit code 1 with JSON (verify FAIL / review blocked) is a valid result to show to the model.
      return { content: jsonPayload(data) };
    }
    if (result.status !== 0) {
      return { content: truncate(`NeuroForge exited with code ${result.status}:\n${result.stderr || result.stdout}`), isError: true };
    }
    return { content: truncate(result.stdout || result.stderr || "(no output)") };
  };

  const plan = {
    name: "plan",
    description:
      "Analyse an engineering request BEFORE changing code: selects Report, Debug or Full Engineering mode, discovers implicit product requirements, maps change impact, retrieves cited knowledge and drafts a blueprint with explicit acceptance criteria and quality-gate state. Read-only: modifies no source files.",
    input: {
      type: "object",
      properties: {
        request: { type: "string", description: "The user's request, in Persian or English, including all constraints." },
        mode: { type: "string", enum: ["report", "debug", "full_engineering"], description: "Optional explicit override of automatic mode detection." },
        run_tests: { type: "boolean", description: "Run configured test/lint commands and record evidence. Never executes in Report mode." },
        test_cmd: { type: "string", description: "Optional test command override, e.g. 'python -m pytest -q'." },
      },
      required: ["request"],
      additionalProperties: false,
    },
    async execute(input) {
      if (!input || typeof input.request !== "string" || !input.request.trim()) {
        return { content: "Error: 'request' must be a non-empty string.", isError: true };
      }
      const args = ["plan", "--json"];
      if (input.mode) args.push("--mode", String(input.mode));
      if (input.run_tests === true) args.push("--run-tests");
      if (input.test_cmd) args.push("--test-cmd", String(input.test_cmd));
      args.push("--", input.request);
      const result = run(args, Math.max(timeoutMs, 360000));
      // Parse the raw JSON before formatting so the agent gets a compact, valid payload instead of truncated JSON.
      try {
        const data = JSON.parse(result.stdout);
        if (data && data.blueprint && data.sections) {
          return { content: fitPlanPayload(compactPlan(data)) };
        }
      } catch {
        // fall through to generic formatting (launch errors, CLI errors, non-JSON output)
      }
      return format(result);
    },
  };

  const analyze = {
    name: "analyze",
    description: "Index the project and return its architecture map, detected stack, routes, models, test files and dependency graph. No source files are modified.",
    input: { type: "object", properties: {}, additionalProperties: false },
    async execute() {
      return format(run(["analyze", "--json"]));
    },
  };

  const impact = {
    name: "impact",
    description: "Analyse the blast radius of changing files or symbols: direct/transitive dependents, affected routes, models, tests, risk level and migration hint.",
    input: {
      type: "object",
      properties: {
        files: { type: "array", items: { type: "string" }, description: "Changed files relative to project root, or 'path::Symbol'." },
        symbols: { type: "array", items: { type: "string" }, description: "Changed symbol names (optional)." },
        depth: { type: "integer", minimum: 1, maximum: 6, description: "Transitive depth (default 3)." },
      },
      required: ["files"],
      additionalProperties: false,
    },
    async execute(input) {
      const files = stringList(input && input.files);
      if (!files.length) return { content: "Error: 'files' must contain at least one path.", isError: true };
      const args = ["impact", "--json"];
      if (Number.isInteger(input.depth)) args.push("--depth", String(input.depth));
      for (const symbol of stringList(input.symbols)) args.push("--symbol", symbol);
      args.push("--", ...files);
      return format(run(args));
    },
  };

  const verifyGate = {
    name: "verify",
    description:
      "Run real verification for the project (test command, optional lint, secret/static scan, optional real-browser audit) and evaluate the Quality Gate. Exit status PASS is the only passing result. Saves evidence under .neuroforge/evidence.",
    input: {
      type: "object",
      properties: {
        test_cmd: { type: "string", description: "Test command, e.g. 'python -m pytest -q'." },
        lint_cmd: { type: "string", description: "Optional lint command." },
        url: { type: "string", description: "Optional http(s) URL to audit in a real browser." },
        label: { type: "string", description: "Short label for the evidence file." },
        require_tests: { type: "boolean", description: "Require passed test evidence (default true when test_cmd or config test_command exists)." },
      },
      additionalProperties: false,
    },
    async execute(input = {}) {
      const args = ["verify", "--json"];
      if (input.test_cmd) args.push("--test-cmd", String(input.test_cmd));
      if (input.lint_cmd) args.push("--lint-cmd", String(input.lint_cmd));
      if (input.url) args.push("--url", String(input.url));
      if (input.label) args.push("--label", String(input.label));
      if (typeof input.require_tests === "boolean") args.push(input.require_tests ? "--require-tests" : "--no-require-tests");
      return format(run(args));
    },
  };

  const memorySearch = {
    name: "memory_search",
    description: "Search project memory (decisions, failures, architecture, past sessions) for relevant prior knowledge.",
    input: {
      type: "object",
      properties: {
        query: { type: "string", description: "Topic, file, symbol or question." },
        limit: { type: "integer", minimum: 1, maximum: 20 },
      },
      required: ["query"],
      additionalProperties: false,
    },
    async execute(input) {
      if (!input || typeof input.query !== "string" || !input.query.trim()) return { content: "Error: 'query' is required.", isError: true };
      const args = ["memory", "search", "--json"];
      if (Number.isInteger(input.limit)) args.push("--limit", String(input.limit));
      args.push("--", input.query);
      return format(run(args));
    },
  };

  const recordDecision = {
    name: "record_decision",
    description: "Record an Architecture Decision Record (ADR) in project memory when a significant architectural or technology decision is made.",
    input: {
      type: "object",
      properties: {
        title: { type: "string" },
        decision: { type: "string" },
        context: { type: "string" },
        topic: { type: "string" },
        affected_files: { type: "array", items: { type: "string" } },
        sources: { type: "array", items: { type: "string" } },
        supersedes: { type: "string", description: "Existing ADR id that this replaces." },
      },
      required: ["title", "decision"],
      additionalProperties: false,
    },
    async execute(input) {
      if (!input || !input.title || !input.decision) return { content: "Error: 'title' and 'decision' are required.", isError: true };
      const args = ["memory", "record-decision", "--json", "--title", String(input.title), "--decision", String(input.decision)];
      if (input.context) args.push("--context", String(input.context));
      if (input.topic) args.push("--topic", String(input.topic));
      for (const file of stringList(input.affected_files)) args.push("--file", file);
      for (const source of stringList(input.sources)) args.push("--source", source);
      if (input.supersedes) args.push("--supersedes", String(input.supersedes));
      return format(run(args));
    },
  };

  const techRecommend = {
    name: "tech_recommend",
    description: "Get a context-aware technology recommendation with a weighted comparison and Technology Decision Record. Scores are curated engineering judgements, not benchmarks.",
    input: {
      type: "object",
      properties: {
        layer: { type: "string", enum: ["backend", "frontend", "mobile", "database", "infrastructure"] },
        product: { type: "string", enum: ["ecommerce", "fintech", "saas", "content", "mobile", "internal"] },
        current: { type: "array", items: { type: "string" }, description: "Current stack technologies (optional)." },
      },
      required: ["layer", "product"],
      additionalProperties: false,
    },
    async execute(input) {
      if (!input || !input.layer || !input.product) return { content: "Error: 'layer' and 'product' are required.", isError: true };
      const args = ["tech", "recommend", "--json", "--layer", String(input.layer), "--product", String(input.product)];
      const current = stringList(input.current);
      if (current.length) args.push("--current", current.join(","));
      return format(run(args));
    },
  };

  const researchLatest = {
    name: "research_latest",
    description: "Read the latest archived AI/engineering research items (global archive, separate from project memory). Use before adopting a new technique; verify at the original source.",
    input: {
      type: "object",
      properties: {
        query: { type: "string", description: "Optional search terms." },
        limit: { type: "integer", minimum: 1, maximum: 30 },
      },
      additionalProperties: false,
    },
    async execute(input = {}) {
      const args = ["research", "latest", "--json"];
      if (Number.isInteger(input.limit)) args.push("--limit", String(input.limit));
      if (input.query) args.push("--query", String(input.query));
      return format(run(args));
    },
  };

  const missionFormat = (result) => {
    if (result.launchError) return format(result);
    let data = null;
    try { data = JSON.parse(result.stdout); } catch { data = null; }
    if (data && data.mission) {
      if (data.ok === false) return format(result);
      return { content: jsonPayload(compactMission(data)) };
    }
    return format(result);
  };

  const inspect = {
    name: "inspect",
    description: "Read-only Report Mode mission: discover weighted project technologies, frameworks, native checks, risks and test needs with an evidence-backed report. Never edits project source or runs mutating commands.",
    input: { type: "object", properties: { request: { type: "string", description: "What to inspect (default: Inspect this project.)." } }, additionalProperties: false },
    async execute(input = {}) {
      const args = ["inspect", "--json"];
      if (input.request) args.push("--", String(input.request));
      return missionFormat(run(args, Math.max(timeoutMs, 360000)));
    },
  };

  const repair = {
    name: "repair",
    description: "Debug Mode autonomous repair: reproduce discovered defects, apply bounded semantic repairs only in declared target files, validate, roll back failures, independently review the diff and verify. No production/push/secret/destructive actions.",
    input: {
      type: "object",
      properties: {
        request: { type: "string", description: "Specific problem or short ordinary request, e.g. Fix the problems." },
        max_repairs: { type: "integer", minimum: 0, maximum: 12 },
      },
      required: ["request"], additionalProperties: false,
    },
    async execute(input) {
      if (!input || typeof input.request !== "string" || !input.request.trim()) return { content: "Error: 'request' is required.", isError: true };
      const args = ["repair", "--json"];
      if (Number.isInteger(input.max_repairs)) args.push("--max-repairs", String(input.max_repairs));
      args.push("--", input.request);
      return missionFormat(run(args, Math.max(timeoutMs, 360000)));
    },
  };

  const improve = {
    name: "improve",
    description: "Persistent evidence-driven mission for ordinary short development requests. Full Engineering is the default; discovers implicit technical checks, runs them, repairs only safe verified defects, reviews and reports PASS/FAIL/BLOCKED truthfully.",
    input: {
      type: "object",
      properties: {
        request: { type: "string", description: "Ordinary request, e.g. Make this project production-ready." },
        mode: { type: "string", enum: ["report", "debug", "full_engineering"] },
        max_repairs: { type: "integer", minimum: 0, maximum: 12 },
      },
      required: ["request"], additionalProperties: false,
    },
    async execute(input) {
      if (!input || typeof input.request !== "string" || !input.request.trim()) return { content: "Error: 'request' is required.", isError: true };
      const args = ["improve", "--json"];
      if (input.mode) args.push("--mode", String(input.mode));
      if (Number.isInteger(input.max_repairs)) args.push("--max-repairs", String(input.max_repairs));
      args.push("--", input.request);
      return missionFormat(run(args, Math.max(timeoutMs, 420000)));
    },
  };

  const resumeMission = {
    name: "resume",
    description: "Resume an interrupted NeuroForge mission. It always re-inspects the current repository fingerprint first and invalidates stale pending repair/check assumptions instead of replaying old actions. If waiting for human input, read pending_questions from mission_status, ask the developer via the host question tool, and pass their real answers as a question-id map; authorization questions accept only approve/deny.",
    input: {
      type: "object",
      properties: {
        mission_id: { type: "string" },
        answers: { type: "object", additionalProperties: { type: "string" }, description: "Map of question_id to real user answer; never invent answers." },
      },
      additionalProperties: false,
    },
    async execute(input = {}) {
      const args = ["resume", "--json"];
      if (input.mission_id) args.push(String(input.mission_id));
      for (const [qid, value] of Object.entries(input.answers || {})) args.push("--answer", `${qid}=${value}`);
      return missionFormat(run(args, Math.max(timeoutMs, 360000)));
    },
  };

  const missionStatus = {
    name: "mission_status",
    description: "Inspect the persisted mission state machine, live task graph, changes, evidence, findings and recent events (latest mission by default).",
    input: { type: "object", properties: { mission_id: { type: "string" } }, additionalProperties: false },
    async execute(input = {}) {
      const args = ["mission-status", "--json"];
      if (input.mission_id) args.push(String(input.mission_id));
      return missionFormat(run(args));
    },
  };

  const maturity = {
    name: "maturity",
    description: "Report official evidence-based L1-L5 support maturity per adapter/capability for this project. L4 requires executed native probes; L5 requires a verified isolated autonomous repair. Optional probes run only in temporary fixtures.",
    input: {
      type: "object",
      properties: {
        native: { type: "boolean", description: "Execute isolated native conformance probes." },
        repairs: { type: "boolean", description: "Execute isolated repair conformance probe (implies native)." },
      },
      additionalProperties: false,
    },
    async execute(input = {}) {
      const args = ["maturity", "--json"];
      if (input.native === true || input.repairs === true) args.push("--native");
      if (input.repairs === true) args.push("--repairs");
      const result = run(args, Math.max(timeoutMs, 180000));
      if (result.launchError) return format(result);
      try {
        const data = JSON.parse(result.stdout);
        if (data && data.adapters) return { content: jsonPayload(compactMaturity(data)) };
      } catch { /* fall through */ }
      return format(result);
    },
  };

  return [plan, analyze, impact, verifyGate, memorySearch, recordDecision, techRecommend, researchLatest, inspect, repair, improve, resumeMission, missionStatus, maturity];
}
