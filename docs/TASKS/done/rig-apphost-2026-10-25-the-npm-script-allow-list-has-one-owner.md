---
id: rig-apphost-2026-10-25-the-npm-script-allow-list-has-one-owner
severity: critical
priority: P0
project: free-llm-studio
source: operator
estimate_h: 2
depends_on: []
evidence:
  - "Toolchain packs design 2026-10-25, 2.2: `checkplan.NPM_SCRIPTS` (rigcore/common/checkplan.py) is the owner of the npm scripts a room may run; sk-run's case in `verb_npm` (sk-run-verbs.sh) and the hook's copy (canvas-workspace/deny-test-runner.py) were to be generated from it at ship time, with a test holding them equal. Not done in s6."
  - "2026-10-25: the three lists differ - `lint:fix` is in sk-run's case only; checkplan's has `typecheck` and `type-check`; packspec.BUILTIN_SUITES (s6) now says which npm script each node22 suite runs, a fourth place that names scripts."
acceptance: "One list of allowed npm scripts (checkplan.NPM_SCRIPTS or packspec beside BUILTIN_SUITES, one of them); sk-run's case and the hook read or are generated from it by the ship (no hand copy), and a test fails when any copy differs; `lint:fix` is in the list or out of sk-run, decided and said."
generated_by: operator
proposed_on: 2026-10-25
---

# The npm script allow-list has one owner

Three hand-kept lists say which npm scripts may run (checkplan, sk-run's `npm` verb, the deny-test-runner hook) and they already differ.
Keep one and derive the others at ship time, as the toolchain packs design planned for s6.

## Outcome (2026-11-10)

`packspec.NPM_SCRIPTS` is the one list (packspec is already shipped to 105 beside rigpacks.py). sk-run's `npm` verb asks it (no `case`
list); `checkplan.NPM_SCRIPTS` is `packspec.NPM_CHECKS` (the list minus `NPM_WRITES`). `lint:fix` is IN the list (a room may run it for
the formatting sweeps efi-04, vbb-05) and out of checks (it writes the tree). The canvas hook (no rigcore in its container) and the
run_npm_script description (baked image) are copies held equal by `tests/test_npm_scripts_have_one_owner_2026_11_10.py`, which also fails
on a new tuple of npm script names anywhere else.
