---
id: rig-bridge-2026-09-30-the-workspace-test-run-cannot-be-scoped-to-one-package
project: free-llm
source: agent
severity: important
evidence:
  - "Room bae59ec2 (foundation-test-12) touched theme-core in libs/@foundation. The gate ran the workspace root's
    `test` script through `run_npm_script`, which loops over the packages in a fixed order and stops at the first
    failing one. The record read 'theme-core: не дійшов прогін (зупинився раніше на іншому пакеті)': the task's own
    package was never measured, whatever the room said."
  - "sk-run admits a library only by its bare directory name under components/ or libs/ (`is_component`), and only
    these npm scripts: test, build, lint, type-check, type-check:checkjs, vue3:readiness, build:lib, build:types,
    test:vue2, test:coverage, lint:fix. There is no argument that selects one workspace package, so the rig cannot
    make the task's package run first from outside."
  - "What the rig does now (a-re-dispatched-task-inherits-the-broken-branch): the unreached package is named together
    with the package the loop stopped on, a `done` over such a run is not accepted by the merge gate, and the room is
    told once. That reports the gap; it does not close it."
acceptance: "A task that touches one package of a workspace gets that package's own test summary, whichever package
  fails elsewhere in the workspace. `sk-run npm <library> test --pkg=<dir> --in=<key>` (or equivalent) runs only that
  package's `test` script; `component_gate_run` calls it for every touched package that has no section in the combined
  run, and the record reads green/red for it instead of 'не дійшов прогін'. A test drives the workspace fixture with a
  red untouched package ahead of the touched one."
touches: [devtools-stacks/app-host-scripts/sk-run, rigcore/gate/tests.py]
generated_by: agent
proposed_on: 2026-09-30
---

# The workspace test run cannot be scoped to one package

`verdict_for_touched_packages` reads the packages the diff touched out of one combined run. When the loop stops on an
untouched package first, the touched one is 'not reached' and the gate can only report it. Closing the gap needs a
package selector in `sk-run` (host file on the app host, allow-listed scripts), which is outside `rigcore`.

## Closed 2026-10-13 (triage): done

Evidence: gate/tests.py:464 verdict_for_each_package passes package; serverkit-mcp/server.py:403,410; sk-run:829-832 NPM_PACKAGE
