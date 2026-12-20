/**
 * Unit tests for the dependency-free OpenCode V2 plugin entry point.
 * These simulate the documented ctx.tool.transform editor without needing a host.
 */
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import plugin from "../src/index.js";

const here = path.dirname(fileURLToPath(import.meta.url));

test("plugin exports id and setup without external runtime dependencies", async () => {
  assert.equal(plugin.id, "neuroforge");
  assert.equal(typeof plugin.setup, "function");
  const pkg = JSON.parse(fs.readFileSync(path.join(here, "..", "package.json"), "utf-8"));
  assert.equal(pkg.dependencies, undefined);
  assert.equal(pkg.peerDependencies, undefined);
  const source = fs.readFileSync(path.join(here, "..", "src", "index.js"), "utf-8");
  assert.ok(!source.includes('from "@opencode/plugin"') && !source.includes("from '@opencode/plugin'"));
});

test("setup registers the namespace and all tools through ctx.tool.transform", async () => {
  const registered = [];
  let namespace = null;
  let transformCalls = 0;
  const ctx = {
    options: { python: "python-test" },
    location: { directory: os.tmpdir() },
    tool: {
      async transform(callback) {
        transformCalls += 1;
        callback({
          namespace(definition) {
            namespace = definition;
          },
          add(definition) {
            registered.push(definition);
          },
        });
      },
    },
  };
  await plugin.setup(ctx);
  assert.equal(transformCalls, 1);
  assert.equal(namespace.name, "neuroforge");
  assert.match(namespace.description, /Engineering intelligence/);
  const names = registered.map((tool) => tool.name);
  assert.deepEqual(names, ["plan", "analyze", "impact", "verify", "memory_search", "record_decision", "tech_recommend", "research_latest", "inspect", "repair", "improve", "resume", "mission_status", "maturity"]);
  for (const tool of registered) {
    assert.equal(tool.options.namespace, "neuroforge");
    assert.equal(tool.options.codemode, false);
    assert.equal(tool.input.type, "object");
    assert.equal(typeof tool.execute, "function");
    assert.ok(tool.description.length > 30);
  }
  const planTool = registered.find((tool) => tool.name === "plan");
  assert.deepEqual(planTool.input.required, ["request"]);
  assert.equal(planTool.input.additionalProperties, false);
});

test("setup is a safe no-op when the host lacks ctx.tool.transform", async () => {
  await plugin.setup({ options: {}, location: {} });
  await plugin.setup({ tool: {} });
  await plugin.setup(undefined);
});

test("setup also exposes the autonomous mission tools in the same namespace", async () => {
  const registered = [];
  const ctx = { options: {}, location: { directory: os.tmpdir() }, tool: { async transform(cb) { cb({ namespace() {}, add(d) { registered.push(d); } }); } } };
  await plugin.setup(ctx);
  for (const name of ["inspect", "repair", "improve", "resume", "mission_status", "maturity"]) {
    const tool = registered.find((item) => item.name === name);
    assert.ok(tool, `missing ${name}`);
    assert.equal(tool.options.codemode, false);
    assert.equal(tool.input.additionalProperties, false);
  }
  assert.deepEqual(registered.find((item) => item.name === "repair").input.required, ["request"]);
});

test("setup executes a registered tool end-to-end through the real CLI", async () => {
  const repoRoot = path.resolve(here, "..", "..", "..", "..");
  const python = process.env.NEUROFORGE_PYTHON || (process.platform === "win32" ? path.join(repoRoot, ".venv", "Scripts", "python.exe") : "python");
  if (!fs.existsSync(python) && python !== "python") {
    return; // environment without local venv: covered by tools.test.mjs in CI
  }
  const registered = [];
  const ctx = {
    options: { python },
    location: { directory: path.join(repoRoot, "examples", "sample_django") },
    tool: {
      async transform(callback) {
        callback({ namespace() {}, add(definition) { registered.push(definition); } });
      },
    },
  };
  await plugin.setup(ctx);
  const analyze = registered.find((tool) => tool.name === "analyze");
  const result = await analyze.execute({});
  assert.equal(result.isError, undefined);
  const data = JSON.parse(result.content);
  assert.ok(data.overview.file_count >= 8);
  assert.ok(data.architecture.stack.includes("Django"));
});
