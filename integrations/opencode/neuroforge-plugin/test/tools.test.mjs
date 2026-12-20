import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { createTools } from "../src/tools.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, "../../../..");
const python = process.env.NEUROFORGE_PYTHON || path.join(repoRoot, ".venv", "Scripts", "python.exe");
const fixture = path.join(repoRoot, "examples", "sample_django");

const tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), "nf-opencode-plugin-"));
const project = path.join(tempRoot, "sample_django");
const home = path.join(tempRoot, "neuroforge-home");
fs.cpSync(fixture, project, { recursive: true, filter: (src) => !src.includes(`${path.sep}.neuroforge`) && !src.includes("__pycache__") });
const env = { ...process.env, NEUROFORGE_HOME: home };
const tools = createTools({ directory: project, python, env });
const byName = (name) => tools.find((tool) => tool.name === name);

test.after(() => {
  fs.rmSync(tempRoot, { recursive: true, force: true });
});

test("registers the eight neuroforge tools with strict JSON schemas", () => {
  assert.deepEqual(
    tools.map((tool) => tool.name).sort(),
    ["analyze", "impact", "memory_search", "plan", "record_decision", "research_latest", "tech_recommend", "verify"],
  );
  for (const tool of tools) {
    assert.ok(tool.description.length > 30, `${tool.name} needs a description`);
    assert.equal(tool.input.type, "object");
    assert.equal(typeof tool.execute, "function");
  }
  assert.deepEqual(byName("plan").input.required, ["request"]);
  assert.equal(byName("plan").input.additionalProperties, false);
  assert.deepEqual(byName("impact").input.required, ["files"]);
});

test("analyze runs the real CLI against the bound project", async () => {
  const result = await byName("analyze").execute({});
  assert.equal(result.isError, undefined, result.content);
  const data = JSON.parse(result.content);
  assert.ok(data.overview.file_count >= 18);
  assert.ok(data.architecture.stack.includes("Django"));
  assert.ok(data.architecture.stack.includes("PostgreSQL"));
  assert.equal(data.overview.route_count, 5);
  assert.ok(data.mermaid.startsWith("flowchart LR"));
});

test("plan discovers implicit requirements and an incomplete gate without editing source", async () => {
  const before = fs.readFileSync(path.join(project, "orders", "services.py"), "utf-8");
  const result = await byName("plan").execute({ request: "برای فروشگاه اینترنتی یک پنل مدیریت سفارش بساز" });
  assert.equal(result.isError, undefined, result.content.slice(0, 500));
  assert.ok(!result.content.includes("…[truncated"), "plan output should fit in the tool content budget");
  const data = JSON.parse(result.content);
  assert.equal(data.mode, "full_engineering");
  assert.equal(data.product.domains[0].domain, "ecommerce");
  const duplicate = data.product.discovered_requirements.find((req) => req.id === "ec.duplicate_payment_prevention");
  assert.equal(duplicate.category, "essential");
  assert.equal(data.product.domain_confident, true);
  assert.equal(data.gate.status, "INCOMPLETE");
  assert.equal(data.blueprint.steps.length, 8);
  assert.deepEqual(data.evidence, []);
  assert.equal(fs.readFileSync(path.join(project, "orders", "services.py"), "utf-8"), before);
  assert.ok(fs.existsSync(path.join(project, ".neuroforge", "memory", "sessions", "latest-handover.md")));
});

test("plan honours explicit report mode and rejects bad input with a clear error", async () => {
  const report = await byName("plan").execute({ request: "Why does checkout fail after payment?", mode: "report" });
  assert.equal(report.isError, undefined, report.content.slice(0, 300));
  const data = JSON.parse(report.content);
  assert.equal(data.mode, "report");
  assert.equal(data.gate, null);
  assert.deepEqual(data.evidence, []);
  assert.equal(data.blueprint.mode, "report");

  const missing = await byName("plan").execute({});
  assert.equal(missing.isError, true);
  assert.match(missing.content, /'request'/);
  const badMode = await byName("plan").execute({ request: "do something", mode: "normal" });
  assert.equal(badMode.isError, true);
  assert.match(badMode.content, /NeuroForge error|unknown mode/i);
});

test("impact returns real dependents for a changed payment service", async () => {
  const result = await byName("impact").execute({ files: ["payments/services.py"] });
  assert.equal(result.isError, undefined, result.content.slice(0, 400));
  const data = JSON.parse(result.content);
  assert.equal(data.risk, "high");
  assert.deepEqual([...data.direct_dependents].sort(), ["orders/services.py", "orders/tests/test_orders.py", "payments/views.py"]);
  assert.ok(data.transitive_dependents.includes("config/urls.py"));
  assert.ok(data.affected_routes.length >= 4);

  const empty = await byName("impact").execute({ files: [] });
  assert.equal(empty.isError, true);
});

test("record_decision and memory_search persist ADRs through the CLI", async () => {
  const recorded = await byName("record_decision").execute({
    title: "PostgreSQL for orders",
    decision: "Use PostgreSQL with row locks for stock updates.",
    context: "Concurrent orders oversell stock.",
    topic: "database",
    affected_files: ["orders/models.py"],
    sources: ["architecture analysis"],
  });
  assert.equal(recorded.isError, undefined, recorded.content.slice(0, 400));
  const record = JSON.parse(recorded.content);
  assert.equal(record.id, "adr-0001");
  const found = await byName("memory_search").execute({ query: "PostgreSQL stock" });
  assert.equal(found.isError, undefined);
  const hits = JSON.parse(found.content);
  assert.ok(hits.some((hit) => hit.id === "adr-0001" && hit.category === "decisions"), JSON.stringify(hits.slice(0, 3)));
});

test("tech_recommend returns a decision record and research_latest uses the isolated archive", async () => {
  const tech = await byName("tech_recommend").execute({ layer: "database", product: "fintech", current: ["SQLite"] });
  assert.equal(tech.isError, undefined, tech.content.slice(0, 300));
  const data = JSON.parse(tech.content);
  assert.equal(data.recommendation.ranked[0].name, "PostgreSQL");
  assert.match(data.tdr, /Technology Decision Record/);
  assert.match(data.recommendation.caveat, /not measured benchmarks/);

  const research = await byName("research_latest").execute({});
  assert.equal(research.isError, undefined, research.content.slice(0, 300));
  assert.deepEqual(JSON.parse(research.content), []);
});

test("verify runs real pytest and returns gate PASS or FAIL (not a launch error)", async () => {
  fs.writeFileSync(path.join(project, "smoke_plugin_test.py"), "def test_plugin_ok():\n    assert True\n", "utf-8");
  const ok = await byName("verify").execute({ test_cmd: `"${python}" -m pytest -q smoke_plugin_test.py`, label: "plugin-ok" });
  assert.equal(ok.isError, undefined, ok.content.slice(0, 600));
  const data = JSON.parse(ok.content);
  assert.equal(data.status, "PASS");
  assert.equal(data.gate.status, "PASS");
  assert.deepEqual(data.evidence.map((e) => e.kind).sort(), ["command", "static"]);

  fs.writeFileSync(path.join(project, "smoke_plugin_fail_test.py"), "def test_plugin_fail():\n    assert False\n", "utf-8");
  const failing = await byName("verify").execute({ test_cmd: `"${python}" -m pytest -q smoke_plugin_fail_test.py`, label: "plugin-fail" });
  assert.equal(failing.isError, undefined, failing.content.slice(0, 600));
  const failed = JSON.parse(failing.content);
  assert.equal(failed.status, "FAIL");
  assert.ok(failed.findings.some((finding) => finding.category === "verification" && finding.blocks_completion));
});
