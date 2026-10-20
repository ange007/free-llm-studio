---
id: rig-bridge-2026-09-23-a-component-rooms-run-can-never-be-measured
project: free-llm
source: measurement
severity: major
evidence:
  - "Measured 2026-09-23 17:34 on LXC 109, the first ending passes for pie-js-15 rooms 0c6429f5 and
    902c23b8 after rig-bridge-2026-09-23-a-finished-room-strands-its-work: gate_run() answered
    `прогін не запустився (DENIED: bad app name 'components/pie-js' ...)` - it passes the project path
    as the serverkit app name, and sk-run's name_ok() accepts a library only by its directory name
    (devtools-stacks/app-host-scripts/sk-run:601-603). Same for components/JQueryFormStyler-Modern
    (964ba9db)."
  - "With the leaf name it is still refused: sk_call('run_tests', {'app': 'pie-js', 'worktree':
    '0c6429f5'}) -> `DENIED: 'pie-js' is a component: it has no compose stack, so there is nothing for
    'tests' to run against (components take: npm, install, init-demo ...)`."
  - "gate_run() treats a run it cannot read as unknown, never green (bridge.py gate_run), so
    merge_allowed() can never open for any room on a component or library: the owner's only way to a
    merge card is 'дозволити злиття все одно' on the verdict card."
acceptance: "gate_run() measures a component/library room's own test suite in its tree (sk-run's `npm`
  verb, `npm test` or the package's own script, with the worktree key) and reads its exit code - proven on
  a pie-js room tree, green and red, with the canonical checkout untouched."
generated_by: measurement
proposed_on: 2026-09-23
---

# A component room's run can never be measured

The ending measures every room's full suite itself before it asks the owner. For applications that is
`sk-run tests <app>`; for a component there is no such verb, and the name the bridge passes is not even a
name sk-run accepts. So every pie-js, poster-gen or libs/* room reaches its verdict card with the gate
permanently shut ("невідоме не є зеленим"), however good its work is.

## Progress 2026-09-23 - `rig/.a-room-ends-with-a-card-the-owner-can-open.py` (not closed: green unproven)

`gate_run()` now sends a `components/*` or `libs/*` project to `component_gate_run()`: the MCP
`run_npm_script(app=<leaf>, script="test", worktree=<key>)`, i.e. sk-run `npm <leaf> test --in=<key>` ->
tool_run, with the room's tree mounted over the canonical package. The exit code decides once the runner
printed a summary (vitest `Tests …`, jest `Tests:`, mocha, node --test); no summary, a refusal, or a room
without a tree of its own is "not measured", with the reason kept in the record (`test_unmeasured`) and
shown on the card. A room with no tree is never measured in the canonical checkout.

Measured by the goal-watch pass of 20:39 UTC and the bridge on LXC 109:

- 902c23b8 (pie-js-15): red, `components/pie-js: Tests: 8 failed | 435 passed (443)`, the failing names in
  `test_fail_excerpt` (the angular/react/svelte/vue wrapper tests and the four plugin-text ones).
- 0c6429f5 (pie-js-15): not measured - `npm test вийшов з кодом 216 і не надрукував підсумку тестів - набір
  не запустився (виводу немає)`: its tree's node_modules has no vitest
  (rig-apphost-2026-09-23-a-room-trees-broken-node-modules-hides-the-shared-one-and-its-suite-cannot-start).
- 964ba9db (JQueryFormStyler-Modern): not measured - exit 1, no summary (the package has no `test` script).
- f148b92e (pilot, poster-gen, PHP): not measured - `exit: npm: not found` (the php83 toolchain image has
  no npm; sk-run has no verb that runs a PHP component's own suite).

Green is not proven: every pie-js tree is red on four plugin-text tests that fail on `future` itself in the
runner image (rig-apphost-2026-09-23-four-pie-js-text-tests-fail-in-the-runner-image-so-its-gate-can-never-be-green),
and no other component has a room tree whose suite runs. The canonical checkouts were not run by the gate.

## Closed 2026-10-13 (triage): done

Evidence: component_gate_run rigcore/gate/tests.py:561, fallback :519 use leaf name; test_unmeasured on card bridge.py:5871
