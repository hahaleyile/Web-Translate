#!/usr/bin/env node
/**
 * Thin Node.js wrapper for single-file-cli@2.37+ that polyfills globalThis.CloseEvent
 * on Node 22 and resolves single-file-cli from either the workflow directory or CWD.
 */
import { existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

if (typeof globalThis.CloseEvent === "undefined") {
  globalThis.CloseEvent = class CloseEvent extends Event {
    constructor(type, init = {}) {
      super(type, init);
      this.code = init.code || 0;
      this.reason = init.reason || "";
      this.wasClean = Boolean(init.wasClean);
    }
  };
}

const here = dirname(fileURLToPath(import.meta.url));
const candidates = [
  process.env.SINGLE_FILE_CLI_ENTRY,
  resolve(here, "../node_modules/single-file-cli/single-file-node.js"),
  resolve(process.cwd(), "node_modules/single-file-cli/single-file-node.js"),
  "/home/antigravity/bilingual-webpage-workflow/node_modules/single-file-cli/single-file-node.js",
].filter(Boolean);

const entry = candidates.find((p) => existsSync(p));
if (!entry) {
  console.error(
    "[single-file-wrapper] Could not find single-file-cli/single-file-node.js. " +
      "Install it with: npm install single-file-cli@2.37.0"
  );
  process.exit(1);
}

await import(pathToFileURL(entry).href);
