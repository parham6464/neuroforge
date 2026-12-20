/**
 * OpenCode V2 plugin entry point for NeuroForge.
 *
 * Registers the `neuroforge` tool namespace (neuroforge_plan, neuroforge_analyze,
 * neuroforge_impact, neuroforge_verify, ...). See integrations/opencode/README.md.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Plugin } from "@opencode/plugin";
import { createTools } from "./tools.js";

const here = path.dirname(fileURLToPath(import.meta.url));

function readRuntimeConfig() {
  try {
    const file = path.resolve(here, "..", "runtime.json");
    return JSON.parse(fs.readFileSync(file, "utf-8"));
  } catch {
    return {};
  }
}

export default Plugin.define({
  id: "neuroforge",
  async setup(ctx) {
    const runtime = readRuntimeConfig();
    const options = ctx.options || {};
    const directory = ctx.location?.directory || ctx.location?.project?.canonical || process.cwd();
    const python = options.python || process.env.NEUROFORGE_PYTHON || runtime.python || "python";
    const tools = createTools({ directory, python });

    await ctx.tool.transform((editor) => {
      editor.namespace({
        name: "neuroforge",
        description:
          "Engineering intelligence: request planning with implicit requirements, codebase analysis, change-impact, project memory and evidence-based quality gates.",
      });
      for (const definition of tools) {
        editor.add({
          name: definition.name,
          description: definition.description,
          input: definition.input,
          options: { namespace: "neuroforge", codemode: true },
          execute: definition.execute,
        });
      }
    });
  },
});
