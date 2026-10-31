// The rig's ESLint for a project with no ESLint config of its own (sk_riglint.py, rig-gate-2026-10-31-js-without-its-own-eslint-gets-no-lint).
// eslint:recommended and Vue's essential rules, errors only, no style; TypeScript is only parsed (its own compiler is sk-validate's
// validate mode). Lives in /usr/local/lib/rig-lint/eslint beside the node_modules rig-lint-install builds from rig-eslint-package.json.
// Tuned on 2026-10-31 against pie-js (TS), vue-image-crop (Vue 2) and JQueryFormStyler-Modern (gulp-concatenated jQuery scripts).
import js from "@eslint/js";
import pluginVue from "eslint-plugin-vue";
import tseslint from "typescript-eslint";
import globals from "globals";

const TS = ["**/*.ts", "**/*.tsx", "**/*.mts", "**/*.cts"];

// Vue 3 migration rules flag every Vue 2 component; this config cannot tell the two apart, so they are off
const vue3Only = Object.fromEntries(Object.keys(pluginVue.rules).filter((r) => r.startsWith("no-deprecated-")).map((r) => ["vue/" + r, "off"]));

export default [
  js.configs.recommended,
  ...pluginVue.configs["flat/essential"],
  {
    // registered, never enabled: a project's own `eslint-disable @typescript-eslint/...` comment must name a known rule
    plugins: { "@typescript-eslint": tseslint.plugin },
    linterOptions: { reportUnusedDisableDirectives: "off" },
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      globals: { ...globals.browser, ...globals.node, ...globals.jquery },
    },
    rules: {
      ...vue3Only,
      // concatenated scripts define top-level names another file uses: only locals are checked
      "no-unused-vars": ["error", { vars: "local", args: "none", caughtErrors: "none" }],
    },
  },
  { files: TS, languageOptions: { parser: tseslint.parser } },
  { files: ["**/*.vue"], languageOptions: { parserOptions: { parser: tseslint.parser } } },
  // types and imports-only-for-types read as undefined or unused to the JS rules; tsc already checks both
  { files: [...TS, "**/*.vue"], rules: { "no-undef": "off", "no-unused-vars": "off", "no-redeclare": "off" } },
];
