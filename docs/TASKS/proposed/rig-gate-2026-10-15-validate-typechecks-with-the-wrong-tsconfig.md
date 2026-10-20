---
id: rig-gate-2026-10-15-validate-typechecks-with-the-wrong-tsconfig
project: free-llm
source: operator-audit
severity: major
depends_on: []
evidence:
  - "components/pie-js room 07f0685b (pie-js-41): the pre-merge validate reported 'FAIL packages/element/src/pie-editor/action-bar.ts:25:32: TS2307: Cannot find module '@pie-js/core'' and 'звірив з базою: усі нові' (all new compared with base). The same import exists on base at line 25, and five other files under packages/element/src import '@pie-js/core'."
  - "pie-js type-checks tests with packages/element/tsconfig.test.json, whose `paths` point '@pie-js/core' at the core's source. packages/element/tsconfig.json excludes tests and resolves the package through dist/types, which is only there after a build. A per-file tsc against the wrong config or an unbuilt worktree reports errors the project's own `npm run typecheck` (green on base and after the merge of 2026-10-15) does not."
  - "Result: a green, approved room is refused at the merge and shown to the owner as a merge decision."
acceptance: "(1) validate type-checks a changed file with the config the project itself uses for that file, using the project's own typecheck script where there is one; tests use the test config. (2) The 'compared with base' step runs the same command on base, so an error that exists on base is not 'new'. (3) A test reproduces the pie-js-41 false positive with a fixture monorepo (a package importing a sibling via tsconfig paths) and shows it passes. (4) Universal: the config is found from the project's files, with no project names."
generated_by: operator-audit
---

The validate step must not fail a room on an error its own project does not have.
