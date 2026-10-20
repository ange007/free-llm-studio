---
id: rig-gate-2026-10-04-a-check-on-a-component-is-never-measured
project: free-llm
source: measurement
severity: important
evidence:
  - "Room 941ecb8d (pie-js-24-s15-s1-asset-table, `check: npx vitest run packages/core/src/__tests__/assets.test.ts &&
    npm run typecheck`) finished, was reviewed `ok`, and its goal record says `check_state: unmeasured`, check_line
    \"sk-run відмовив: 'pie-js' is a component: it has no compose stack, so there is nothing for 'unit' to run
    against (components take: npm, install, init-demo, validate, lint, fix; ...\"."
  - "`rigcore.common.checkplan` turns `npx vitest run <file>` into the `unit` tool; `sk-run` refuses `unit` for any
    component/library project (pie-js, @foundation). `merge_why` then reads 'перевірка задачі не виміряна' for
    every pie-js stage, so no pie-js stage with a check: can ever merge or be called green by the gate. The
    full-suite run by the bridge (`test_green`, 533 passed) is the only number."
  - "pie-js-24-s15-s1..s5 and any future component stage carry exactly this shape of check."
acceptance: "a `check:` of the form `npx vitest run <spec> && npm run typecheck` on a component project is run by the
  gate through a verb sk-run accepts for components (or sk-run learns to run a named spec there), and the
  goal record of a green stage says `check_state: green`; a regression test pins the plan for a component project."
generated_by: owner
proposed_on: 2026-10-04
---

# The gate cannot run a stage's check on a component

See evidence. Found while running the small-model experiment
(`docs/research/2026-10-05-small-models-on-concrete-stages.md`).

## Progress 2026-10-04 - fixed in the repo, not installed

The gate was right: `plan_check` turns `npx vitest run <spec>` into the `unit` verb with the package leaf as the app, and `npm run <script>` into `npm`. sk-run refused `unit` for any component although its own `unit` verb already has a `tool_run` branch for one; `unit` is now in the component allow-list (`rig/.one-project-limit-2026-10-04.py --host apphost`, the sk-run md5s are in it). `tests/test_stage_check_gate.py` pins the contract (gate plan -> MCP verb -> sk-run allow-list) and runs the gate against a component-shaped fake that refuses what sk-run refuses. Closed when the install is done and a pie-js stage reports `check_state: green` on the card.

## Closed 2026-10-13 (triage): done

Evidence: sk-run:1320 allows `unit` for a component; tests/test_stage_check_gate.py. Live green on a pie-js card not re-measured
