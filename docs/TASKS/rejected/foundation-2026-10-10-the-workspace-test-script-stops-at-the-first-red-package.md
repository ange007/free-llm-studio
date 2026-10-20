---
id: foundation-2026-10-10-the-workspace-test-script-stops-at-the-first-red-package
project: "@foundation"
source: measurement
severity: important
depends_on: []
evidence:
  - "libs/@foundation/package.json scripts.test is `for p in base-state theme-core app-kernel app-widgets; do echo \"== $p\"; (cd $p && ../node_modules/.bin/vitest run --root . ) || exit 1; done` (read 2026-10-10). The gate can address only that one root script (sk-run `npm` runs root scripts; no per-package verb), so a red `base-state` hides every package after it."
  - "Room 65c6e7df (foundation-test-13, app-kernel), goal record 2026-10-10: test_unmeasured = `libs/@foundation: app-kernel: не дійшов прогін (зупинився раніше на іншому пакеті: base-state, червоний)`. The review said ok; the merge is refused for 'unknown is not green'."
  - "Base itself: goal 3be1fca4 (base-state scope) test_line = `base-state: Tests: 1 passed (1) · 3 test files failed to load` (FAIL i18n/__tests__/slavicPluralization.spec.ts, acl/__tests__/acl.spec.ts, store/__tests__/notifications.spec.ts). The base is red in base-state before any room touches it, so every room that touches a LATER package (theme-core, app-kernel, app-widgets) is unmeasurable while it stays red."
  - "Rooms 9d3b8a54 / f902e502 / 4f10b259 (foundation-test-13/14/12) show the same unmeasured outcome for a second reason (retired trees; rig side, fixed in the rig by a timed restore retry) and would hit this one the moment their tree is back."
acceptance: "`npm test` in libs/@foundation runs every package listed, prints each package's own `== <pkg>` marker and vitest summary, and exits non-zero if ANY package failed (collect the codes, do not `|| exit 1` at the first). Measured: with base-state still red, `npm test` output holds a `Tests` summary for theme-core, app-kernel and app-widgets, and the exit code is 1. The rig reads each touched package from its own section (gate/tests.py verdict_for_touched_packages, 2026-10-10), so after this change a room that only touches app-kernel is green or red on app-kernel alone. Separately the three base-state files that fail to load (see foundation-2026-10-06-the-packages-test-configs-hardcode-an-absolute-consumer-path) load, so the base is green."
generated_by: measurement
proposed_on: 2026-10-10
---

# The workspace test script stops at the first red package

The rig measures a library workspace through its one root `test` script. The script's `|| exit 1` turns the first red
package into "every later package: not reached", and a red `base-state` on the base (files that fail to load outside
the reference application) therefore makes unrelated rooms unmeasurable. Change the script to run all packages and
fail at the end; the rig side already reads per-package sections.

## Note 2026-10-11

The rig side no longer depends on this script: the gate runs each touched package by itself (`rig-gate-2026-10-11-measure-each-touched-package-against-the-same-base`). The acceptance here is about libs/@foundation's own `package.json`, which is outside this repository, so the task stays open for that file.

## Closed 2026-10-13 (triage): belongs to project @foundation

What the project should do: In libs/@foundation/package.json change the workspace test script from `|| exit 1` to accumulate `|| rc=1` so one red package does not stop the others (the rig side is done: each touched package is run by itself).

Evidence: `done/rig-2026-10-11-foundation-workspace-test-script-stops-at-the-first-red-package.md` was closed as a duplicate of this file; the fix is `\|\| rc=1` in libs/@foundation/package.json, not in this repo.
