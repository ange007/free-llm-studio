// Loads the real devtools-stacks/review-panel/panel.js into a vm context and hands back the names
// this test suite needs. panel.js is a classic script (deliberate globals, no module system - see its
// own header comment: "these are deliberately globals... a page must not re-declare any name defined
// here"), so it cannot be `import`ed - a vm context is the least-invasive way to run the *real* file
// and read its top-level `const`s back out, with the browser globals it touches at load time
// (`adoptCarriedSettings()`'s `location`/`localStorage`/`history`) stubbed.
import vm from "node:vm";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const PANEL_JS_PATH = path.resolve(__dirname, "..", "..", "devtools-stacks", "review-panel", "panel.js");

export function loadPanel(sourceOverride) {
  const source = sourceOverride !== undefined ? sourceOverride : fs.readFileSync(PANEL_JS_PATH, "utf-8");
  // panel.js now carries its own Node-compatibility shim (rig-panel-2026-09-27-no-dead-ends: "a
  // Node test importing the pure functions this file exports ... has to execute the whole file top
  // to bottom first") - when `window` is undefined it sets up `global.localStorage`/`location`/
  // `history`/`document` itself. `global` inside a vm context is not the host process's `global` -
  // pointing it at the context object itself is the standard trick: `global.x = ...` then becomes a
  // context-level binding, reachable as a bare `x` by the rest of the script exactly like any other
  // vm-context global.
  const store = {};
  const context = {
    console,
    // Belt and suspenders: the current file shims these itself (via `global.x = ...`, below) when
    // `window` is undefined, but `panel_prefix.test.mjs` loads *old* pre-fix source through this same
    // function for its proof tests, and that older code touches `location`/`localStorage`/`history`
    // directly at load time with no shim of its own at all.
    document: { getElementById: () => null, querySelector: () => null, querySelectorAll: () => [] },
    localStorage: {
      getItem: (k) => (Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null),
      setItem: (k, v) => { store[k] = String(v); },
      removeItem: (k) => { delete store[k]; },
    },
    location: { hash: "", pathname: "/", search: "" },
    history: { replaceState: () => {} },
  };
  context.global = context;
  vm.createContext(context);
  vm.runInContext(source, context, { filename: PANEL_JS_PATH });
  const names = [
    "DICT", "t", "esc", "groupByProject", "groupOpen", "groupToggled",
    "bucketCounts", "summaryText", "reasonBucket", "reasonSummary", "REASON_KEYS",
    "taskStatus", "NEEDS_OWNER_ACTIONS", "statusActions", "cardActionsFor",
    "hygieneGroups", "HYGIENE_KIND_ORDER",
  ];
  const exportScript = "({ " + names.map((n) => `${n}: typeof ${n} !== "undefined" ? ${n} : undefined`).join(", ") + " })";
  return vm.runInContext(exportScript, context, { filename: "<export>" });
}
