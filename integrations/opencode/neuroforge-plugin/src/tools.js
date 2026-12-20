/**
 * NeuroForge tools for OpenCode.
 *
 * Pure, dependency-free tool definitions so they can be unit tested with
 * `node --test` without the OpenCode host. Every tool shells out to
 * `python -m neuroforge --json ...` with an argument array (no shell).
 */
import { spawnSync } from "node:child_process";

const MAX_CONTENT_CHARS = 60000;

function truncate(text, limit = MAX_CONTENT_CHARS) {
  if (text.length <= limit) return text;
  return text.slice(0, limit) + `\n…[truncated ${text.length - limit} characters; rerun the CLI with --json for the full record]`;
}

function stringList(value) {
  return Array.isArray(value) ? value.filter((v) => typeof v === "string" && v.trim().length > 0) : [];
}

/** Slim plan payload for an agent context window: dump diagnostics stay in the CLI/session JSON. */
export function compactPlan(data) {
  const sections = data.sections || {};
  const overview = sections.overview || {};
  const architecture = sections.architecture || {};
  const product = sections.product || {};
  const blueprint = data.blueprint || {};
  const impact = sections.impact || null;
  const reqs = Array.isArray(product.requirements) ? product.requirements : [];
  const counts = {};
  for (const req of reqs) counts[req.category] = (counts[req.category] || 0) + 1;
  const pickReq = (req) => ({
    id: req.id, title: req.title, category: req.category, discovered: req.discovered,
    coverage: req.coverage, risk_if_missing: req.risk_if_missing, rationale: req.rationale,
  });
  return {
    run_id: data.run_id,
    project: data.project,
    mode: data.mode,
    intent: data.intent,
    overview: {
      file_count: overview.file_count, languages: overview.languages, symbol_count: overview.symbol_count,
      route_count: overview.route_count, model_count: overview.model_count,
      test_file_count: overview.test_file_count, test_files: (overview.test_files || []).slice(0, 12),
      parse_error_count: (overview.parse_errors || []).length,
    },
    architecture: {
      style: architecture.architecture_style, stack: architecture.stack, primary_language: architecture.primary_language,
    },
    product: {
      domains: (product.domains || []).map((d) => ({ domain: d.domain, title: d.title, confidence: d.confidence, score: d.score, request_hits: d.request_hits })),
      domain_confident: product.domain_confident,
      roles: product.roles,
      requirement_counts: counts,
      discovered_requirements: reqs.filter((r) => r.discovered && ["essential", "expected"].includes(r.category)).map(pickReq),
      optional_capabilities: reqs.filter((r) => r.category === "optional").map((r) => r.title),
      assumptions: reqs.filter((r) => r.category === "assumption").map((r) => ({ title: r.title, rationale: r.rationale })),
      open_questions: product.open_questions,
    },
    blueprint,
    impact: impact ? {
      risk: impact.risk, risk_reasons: impact.risk_reasons,
      direct_dependents: impact.direct_dependents, transitive_dependents: impact.transitive_dependents,
      affected_routes: (impact.affected_routes || []).map((r) => `${r.method} ${r.path} (${r.file})`).slice(0, 12),
      affected_models: (impact.affected_models || []).map((m) => `${m.name} (${m.file})`),
      affected_tests: impact.affected_tests, migration_required: impact.migration_required, unknowns: impact.unknowns,
    } : null,
    knowledge: (sections.knowledge || []).map((k) => ({ title: k.title, publisher: k.publisher, url: k.url, heading: k.heading })),
    memory_hits: (sections.memory_hits || []).map((m) => ({ category: m.category, id: m.id, title: m.title, excerpt: m.excerpt })),
    evidence: data.evidence || [],
    findings: data.findings || [],
    gate: data.gate,
    context_budget: {
      total_chars: sections.context?.total_chars, max_chars: sections.context?.max_chars,
      estimated_tokens: sections.context?.estimated_tokens, sections: (sections.context?.sections || []).map((s) => s.name),
      dropped: sections.context?.dropped,
    },
    plan_file: sections.plan_file,
    note: "Planning output only; no source files were changed. Implement per mode: never edit code in report mode. Attach executed evidence before claiming completion.",
  };
}

/**
 * @param {{directory: string, python?: string, timeoutMs?: number, env?: Record<string,string|undefined>}} options
 */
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
    if (data !== null) {
      // Exit code 1 with JSON (verify FAIL / review blocked) is a valid result to show to the model.
      return { content: truncate(JSON.stringify(data, null, 1)) };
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
          return { content: truncate(JSON.stringify(compactPlan(data), null, 1)) };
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

  return [plan, analyze, impact, verifyGate, memorySearch, recordDecision, techRecommend, researchLatest];
}
