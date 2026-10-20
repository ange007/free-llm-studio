---
generated_by: claude (merge-path self-heal session, 2026-10-11)
---
# libs/@foundation `npm test` stops at base-state, so a touched package after it is never measured

Measured 2026-10-10 on host 109: approved rooms foundation-test-13 (65c6e7df) and -14 (f902e502) keep
`test_unmeasured` = "app-kernel / app-widgets: не дійшов прогін (зупинився раніше на іншому пакеті: base-state, червоний)".
`libs/@foundation/package.json` line 12: `for p in base-state theme-core app-kernel app-widgets; do ... || exit 1; done`.
base-state is red on the base, so the loop exits at its first package and no later package prints a section.

`rigcore.gate.tests.verdict_for_touched_packages` already reads each package by its own section when every section
prints a summary ("a script that does not stop at the first red package ... cannot be read by position"), so the gate
needs no change: the project's script must not stop. Change `|| exit 1` to `|| rc=1` with `exit ${rc:-0}` after the loop.
Then `gate_run` measures the touched package, and the merge path's self-heal (`merge/policy.py: self_heal_refusal`)
turns "no green run" into a recorded run on its own.

Acceptance: `serverkit run_npm_script libs/@foundation test` prints `== app-kernel` and `== app-widgets` sections although
base-state fails; rooms 65c6e7df and f902e502 then record `test_green` for their touched package and merge.

## Closed 2026-10-11 - duplicate of foundation-2026-10-10-the-workspace-test-script-stops-at-the-first-red-package

Same defect, same one-line fix (`|| exit 1` in libs/@foundation package.json scripts.test); the foundation- file keeps the fuller evidence and acceptance. The kept task is still open: live libs/@foundation/package.json on 109 line 12 still has `|| exit 1`.
