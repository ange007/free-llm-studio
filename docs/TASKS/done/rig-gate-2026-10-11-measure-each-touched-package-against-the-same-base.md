---
id: rig-gate-2026-10-11-measure-each-touched-package-against-the-same-base
project: free-llm
source: measurement
severity: important
depends_on: []
evidence:
  - "docs/research/2026-10-11-why-rooms-do-not-merge.md sections 2 and P2. 11 rooms are blocked by their base, not their own work."
  - "libs/@foundation: the workspace test script stops at the first red package (base-state, red on the base), so app-kernel and
    app-widgets are never measured; three of those rooms already have an approved review."
  - "vicus: the base is cached green at a head that contains the intentionally red stage-0 test, so every vicus room fails on it."
acceptance: "(1) rigcore/gate/tests.py runs each touched package by itself and compares it with the same package on the base; a
  package red on the base and unchanged by the branch does not fail the room; (2) a room failing only on files unchanged from a base
  cached green is re-measured against a fresh base once; (3) records stuck at 'не дійшов прогін' drop from 9 to 0 for rooms whose own
  packages are green. Tests with a two-package workspace where the first package is red on the base."
generated_by: operator
---

# Measure each touched package against the same base

See P2 in `docs/research/2026-10-11-why-rooms-do-not-merge.md` (component_gate_run, verdict_for_touched_packages, base_red_line).

## Done 2026-10-11

- `gate/tests.py` `verdict_for_each_package` runs every package the branch touches by itself (`run_npm_script` with the new
  `package` argument: serverkit-mcp `server.py`, sk-run `npm <component> <script> <package>`) and reads it against the same
  package on the base (`base_for_run`, `onbase.failures_on_base(..., package=)`, keyed `project/package|head`). Red on the
  base in the same tests: no new failure, named in the verdict line and in `test_vs_base`; red on the branch and green or
  absent on the base: the room fails. A package with no test report is "not measured". A runner without `package` (an older
  sk-run) falls back to the one combined run.
- A base cached green while the run fails only in files the branch did not change is measured fresh once
  (`failures_on_base(fresh=True)`, kept as `remeasured`), in `base_red_line` and in the per-package path.
- Tests: `tests/test_gate_per_package.py`. The rooms stuck at "не дійшов прогін" become measurable once sk-run, serverkit-mcp
  and the bridge are installed; the live count is the rig's to re-measure.
