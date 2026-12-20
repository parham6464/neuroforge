/**
 * OpenCode V2 plugin entry point for NeuroForge.
 *
 * Dependency-free by design: the OpenCode V2 host calls the default export's
 * `setup(ctx)`. Tools are registered in the `neuroforge` namespace using the
 * documented `ctx.tool.transform` API. No `@opencode/plugin` import is needed
 * at runtime, so a plain directory install under `~/.config/opencode/plugins/`
 * loads without running npm install.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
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

export default {
  id: "neuroforge",
  /**
   * @param {any} ctx OpenCode V2 plugin context
   */
  async setup(ctx) {
    if (!ctx || !ctx.tool || typeof ctx.tool.transform !== "function") {
      return;
    }
    const runtime = readRuntimeConfig();
    const options = ctx.options || {};
    const location = ctx.location || {};
    const directory =
      location.directory ||
      (location.project && location.project.canonical) ||
      process.cwd();
    const python =
      options.python || process.env.NEUROFORGE_PYTHON || runtime.python || "python";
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
          // Direct tools (codemode: false) appear to every model as
          // neuroforge_<name> with their full input schema. Code Mode
          // namespaces hide tools behind execute+search, which makes plain
          // "neuroforge_plan" skill instructions fail unless discovered first.
          options: { namespace: "neuroforge", codemode: false },
          execute: definition.execute,
        });
      }
    });
  },
};
