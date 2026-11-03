---
id: rig-gate-2026-11-02-a-library-merges-with-a-build-that-does-not-build
project: free-llm-studio
status: done
priority: P1
severity: major
source: measurement
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/gate/tests.py, devtools-stacks/rig-core/rigcore/gate/consumers.py, tests/test_library_gate_builds_2026_11_02.py
check: rig/slot-test <slot> tests/test_library_gate_builds_2026_11_02.py
evidence:
  - "components/vue-edit-form-inputs 67abcd3 (2026-11-01 05:57, efi-code-dead-files-and-stubs-s4-trim-helpers-and-index) deleted objectUtils and nine more re-wrappers from src/utils/helpers.ts and left src/utils/index.ts importing them; its gate ran only the unit suite ('Tests: 661 passed') and merged. `npm run build:lib` then failed: 'src/utils/index.ts (9:2): \"objectUtils\" is not exported by \"src/utils/helpers.ts\"'."
  - "The stage's own spec named the debt ('reports TS2305 until the next stage edits it', FOLLOW_UPS = ['utils/index.ts'] in tests/vitest/unit/core/helpersTrim.spec.ts) and the next stage s5 was never filed: only s6-s8 exist."
  - "components/vue-block-builder's pretest builds ../vue-edit-form-inputs, so its base was base_broken from then on: 47 vbb tasks held for about 1.5 days (rig-autodispatch 2026-11-02 'its base is broken (Error: Command failed: npm --prefix /components/vue-edit-form-inputs run build:lib)'). Fixed by hand in efi ed1ccba; efi unit 738 passed, vbb unit runs again (1197 passed, 1 own failure)."
  - "consumer_checks would catch it only through a consumer and is off/shadow with known defects (rig-gate-2026-10-31-consumer-checks-mount-and-unreadable-red)."
acceptance: "tests/test_library_gate_builds_2026_11_02.py: for a library project (components/*, libs/*) whose toolchain pack has `typecheck` or `build`, the gate's plan runs them besides `unit`, and a red typecheck or build holds the merge with its own line; an application keeps its current plan; a stage whose spec lists a follow-up file that no open task names is reported on the card; fails before the change and passes after it."
---

# A library merges with a build that does not build

A library's gate runs only its unit suite, so a merge that breaks the library's own type check or build lands, and every project that
builds it stops (evidence 1-3). Run the pack's `typecheck` (and `build` when the library has one) in a library's gate, as the consumer
check already proves a node edge by `unit` + `typecheck` (`gate/consumers.py` NODE_SUITES), and say on the card when a stage leaves a
named follow-up no task carries.

## Out of scope

Switching consumer_checks on (its own task); applications' gate plans.

## Outcome

Done on branch `fix/library-gate-builds` (2026-11-03). `rigcore.gate.builds` adds the library's `typecheck` (else `build` when it has only that) to
`gate.tests._component_gate_run` beside `unit`; a red one holds the merge with its own line, a typecheck red with the same errors on the canonical base is
forgiven, a stage 0, a docs/test-only diff and a red unit run earn none, an application keeps its plan. `rigcore.gate.followups` reads a changed spec's
`FOLLOW_UPS = [...]` and puts a file no task names on the merge card (`test_follow_ups`). Measured on efi (app host): unit 495 s, typecheck 46 s, build 147 s
(exclusive heavy lock) - typecheck chosen. Tests: tests/test_library_gate_builds_2026_11_02.py. Rule: docs/OPERATOR.md "A library's own gate proves it compiles".
Not covered: a multi-package workspace library (the workspace path runs per-package unit only).
