---
id: rig-gate-2026-10-31-js-without-its-own-eslint-gets-no-lint
project: free-llm-studio
source: measurement
severity: minor
depends_on: rig-gate-2026-10-31-php-without-its-own-linter-gets-no-lint
evidence:
  - "measured 2026-10-31: 7 of the 28 projects the rooms work in ship an ESLint config (kontrl, vicus, ohorona-online, tj, components/ep-builder, components/vue-block-builder, components/vue-edit-form-inputs); the other 21, including pie-js, @foundation and the jQuery components, get no JS lint"
  - "devtools-stacks/app-host-scripts/sk-validate.py:774-848 runs eslint only with the project's own config and its own node_modules/.bin/eslint"
  - "the PHP default (rig-gate-2026-10-31-php-without-its-own-linter-gets-no-lint) adds rig-lint-install, the read-only /rig-lint mount and the new-errors-only comparison in lint_gate_run; this task reuses all three"
acceptance: "tests/test_rig_default_eslint_2026_10_31.py::test_default_eslint_runs_only_without_a_project_config and ::test_default_eslint_json_becomes_warn_lines_tagged_rig fail before the change and pass after it, and tests/test_changed_files_gate.py stays green."
generated_by: agent
proposed_on: 2026-10-31
check: python3 tests/test_rig_default_eslint_2026_10_31.py
estimate_h: 4
files: devtools-stacks/app-host-scripts/rig-lint-install, devtools-stacks/app-host-scripts/rig-lint/eslint/package.json, devtools-stacks/app-host-scripts/rig-lint/eslint/eslint.config.mjs, devtools-stacks/app-host-scripts/sk-validate.py, devtools-stacks/rig-core/rigcore/gate/validate.py, tests/test_rig_default_eslint_2026_10_31.py
---

# JS, TS and Vue in a project with no ESLint config of its own are checked by a rig-owned eslint:recommended, new errors only

## Why

21 of 28 projects have no ESLint config (evidence 1), so their JS/TS/Vue is checked for syntax and types only (evidence 2).

## What changes

1. `rig-lint/eslint/package.json` (new): pinned `eslint` 9, `eslint-plugin-vue`, `vue-eslint-parser`, `typescript-eslint`, `globals`. `rig-lint-install` runs `npm ci` for it inside the node22 pack image into `/usr/local/lib/rig-lint/eslint/node_modules`.
2. `rig-lint/eslint/eslint.config.mjs` (new, flat config): `js.configs.recommended`, `pluginVue.configs['flat/essential']`, typescript-eslint parser for .ts/.tsx and inside .vue, `globals.browser` + `globals.node` + `globals.jquery`, and every rule at `error` severity only as those presets set it; no stylistic rule.
3. `sk-validate.py`, eslint section: when no project config is found, run `/rig-lint/eslint/node_modules/.bin/eslint --no-config-lookup -c /rig-lint/eslint/eslint.config.mjs -f json <files>` in the same node container with `/usr/local/lib/rig-lint` mounted read-only (the `extra_mounts` argument the PHP task adds). Tag messages `eslint(rig): ...`. Never in `fix` mode.
4. `validate.py`, `lint_gate_run`: extend the new-errors-only comparison from the PHP task to the `eslint(rig):` tag.
5. `tests/test_rig_default_eslint_2026_10_31.py` (new): the two tests named in the acceptance.

## How to verify

The test file and tests/test_changed_files_gate.py on CT 109; after shipping, `sk-run lint pie-js <one .ts file>` on VM 105.

## Out of scope

prettier, Biome or any formatter; `--fix`; projects with their own ESLint config; blocking a merge.

## Outcome (2026-10-31)

Done, installed 4d8b94ed (4d8b94ed). ESLint 10.14 with rig-eslint-default.mjs, packages pinned by rig-eslint-package(-lock).json and
built by rig-lint-install with npm ci in the node pack image. Tuned live: typescript-eslint registered (never enabled) so a project's
own disable comments resolve, Vue 3 migration rules off (Vue 2 components), top-level names of concatenated scripts not counted as
unused. Live `sk-run lint`: pie-js 3 files OK, JQueryFormStyler-Modern real no-undef findings tagged eslint(rig), ~3 s.
