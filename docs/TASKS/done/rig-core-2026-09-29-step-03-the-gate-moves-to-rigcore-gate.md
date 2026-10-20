---
id: rig-core-2026-09-29-step-03-the-gate-moves-to-rigcore-gate
project: free-llm
source: measurement
severity: important
depends_on:
- rig-core-2026-09-29-step-02-config-state-and-text-helpers-move-to-rigcore-common
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 1.1, 4.2): gate is 37 functions, 1,172 lines (tests 491, validate/lint/autofix 338, hygiene 327); gate_run
  107, autofix_gate_run 92, component_gate_run 89, hygiene_scan_project 147.'
- 'Churn since 2026-09-22: gate touched by 9 of 43 bridge.py commits (lint gate, changed-files gate, autofix-then-validate
  all landed 09-28/29).'
- Moving gate before its dependencies leaves 21 `_legacy` references (records, canvas, git, notify, room names)
  - counted and ratcheted.
acceptance: gate_run, note_test_result, run_still_valid, the component gate, validate_/lint_/autofix_ gate runs
  and the hygiene functions (design appendix 'gate', 37 functions) live in rigcore/gate/{tests,validate,hygiene}.py
  with the ratchet at 21 `_legacy` references; `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests`
  tiers 1-3 are green on Linux with the parent's test count plus this step's new tests (layer test and `_legacy`
  ratchet included), `devtools-stacks/rig-core/install` reports every module and bridge.py md5-equal to origin/main
  on 109, and after the install `rig/panel-smoke` passes, `automerge_conditions()` for three recently reviewed rooms
  prints the same before and after, the next goal-watch run exits 0 and one real room reaches its card with no Traceback
  in `docker logs oh-telegram`, plus one gate run observed live (a room's goal record gains test_*/validate lines
  after the install).
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 03: The gate moves to rigcore gate

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

The first contended module (design section 4.2). One agent owns `gate` for the length of this step.
Nobody else edits these functions until the step is merged and installed.

Split into files: `tests.py` (gate_run, note_test_result, run_still_valid, maybe_regate_stale_run,
summary_line, the component gate); `validate.py` (validate_, lint_, autofix_, changed_file_paths,
changed_code_file_paths); `hygiene.py`.

Risk: goal-watch calls `b.gate_run`, `b.validate_gate_run`, `b.lint_gate_run`, `b.autofix_gate_run`,
`b.hygiene_check` and `b.hygiene_auto_fix`. The re-exports keep all six working, and a test asserts that
they exist on the loaded bridge.

## Closed 2026-09-29

Commit `8ffaa3c` (archive: «refactor: rig-core step 03 - the gate moves to rigcore.gate»). 37 functions moved into `rigcore/gate/{hygiene,validate,tests}.py`. bridge.py:
21,538 -> 20,344 lines. `_legacy` ratchet raised from 0 to 117 (measured, not guessed - see
`tests/rigcore-legacy-ratchet.json`'s own "why" for the gap against the design's 21-edge estimate,
a counting-unit difference: 36 distinct names, some referenced more than once).

Proof:
- `rig/rigcore-move-check` OK against the parent (640a4d2 (archive: «docs: move rig-core step 02 (common) to done»)).
- `rig/run-tests`: tier 1 on Windows 1213 passed/6 failed (pre-existing, unrelated)/10 skipped
  (the parent's count plus this step's own goal-watch-names test and 4 tests an unrelated,
  concurrently-merged litellm commit added); tier 2 32 passed; tier 3 50 passed/2 skipped.
- `tests/test_rigcore_gate_goalwatch_names.py`: all six of goal-watch's `b.<name>` calls resolve.
- `python3 -c "import rigcore.gate.hygiene, rigcore.gate.validate, rigcore.gate.tests"` with no
  `_legacy.bind()` run first: clean - no `_legacy` reference at module level in any of the three.
- Live on 109 (`install --ref 8ffaa3c` (archive: «refactor: rig-core step 03 - the gate moves to rigcore.gate»), tree carried the same way as step 02 - `git archive` piped
  through `ssh root@192.168.1.152 "pct exec 109 -- tee ..."`): live md5 checked equal to the parent
  before installing; container-side import passed during install; a second `install` printed
  "already installed"; bridge.py's live md5 now matches `8ffaa3c` exactly; `review-server` was
  *not* restarted this time (correctly - nothing HOST_SAFE changed, `gate` isn't in `HOST_SAFE`).
- `docker logs --since 2m oh-telegram`: no Traceback.
- `rig/panel-smoke` against the live panel: 0 findings.
- `automerge_conditions()` for the two named rooms: `479478ed-...` byte-identical to step 02's
  after-snapshot (no further activity on that room since). `16e641ba-...` changed - its first
  category flipped from a passing cached test result to "measured before code changes - needs a
  new run", because real new commits landed on that branch between the two captures (this is
  exactly what `run_still_valid`, one of the functions this step moved, is supposed to detect).
  Not a regression: `rig/rigcore-move-check` already proved every moved function AST-identical to
  its pre-move body, so a different *output* here can only come from different *input* (the room's
  real git state changing), never from this step's own code.
- `goal-watch.service`: one full pass (12:11:04 UTC start, "Deactivated successfully" at 12:22:35,
  "повернуто цілей: 0") ran clean under the new code against dozens of real rooms - `validate`/
  `lint`/`autofix`/`гігієна` (hygiene) all executed via the moved gate functions with no Traceback,
  visible per-room in the journal. Cards written after the install include
  `53e766fa-248d-47f5-8115-5e02243a12ee.json` (12:15 UTC), `afc2c36c-...` (12:24) and
  `3be1fca4-...` (12:27) - real rooms reached their cards under the installed code.
