---
id: rig-review-2026-11-21-land-review-round-normalises-the-verdict-in-its-own-function
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "land_review_round's findings filtering, arbiter-less state and weak-ok flip (lines 95-200, 106 lines) are now _normalise_verdict(d) over a small _Round carrier (the call's arguments, then prow, prev_round, filter_counts, filtered_all, no_verdict, task_files, contract, off_task, dismissed_all, noted, diff_paths, judged_head, revived, had_findings, arbiter_cleared_all, same_head, flip, flip_held, findings); the statements moved unchanged. tests/test_land_review_round_phases_2026_11_21.py pins the phase, the shorter function and what the phase leaves on the carrier; the existing landing tests and the ratchets stay green (530 passed)."
source: measurement
severity: moderate
evidence:
  - "devtools-stacks/rig-core/rigcore/review/landing.py:82-469 - `land_review_round` is 388 lines with 8 parameters (cid, model_used, verdict_model, findings, spoken, rcid, pick, void_why); its callers are review/start.py:301 and review/landing.py:512."
  - "devtools-stacks/rig-core/rigcore/review/landing.py:82 - `land_review_round` is 388 lines (ast, origin/future 2026-11-21)."
acceptance: "tests/test_land_review_round_phases_2026_11_21.py fails before the change and passes after it, and the existing tests of that area (tests/test_review_that_converges.py) stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/review/landing.py
new_files: tests/test_land_review_round_phases_2026_11_21.py
---

# land_review_round: the verdict and findings filtering become `_normalise_verdict`

## Why

`land_review_round` in devtools-stacks/rig-core/rigcore/review/landing.py is 388 lines (measured 2026-11-21 by ast on origin/future), the longest function of its module. The pattern is the earlier events-loop split (`rigcore/loop.py`: `events_loop` is a few lines over named phases `_fast_passes`, `_slow_passes`, `_poll_bindings`, a small carrier class `_Poll` hands the state from phase to phase, `_guard` isolates a pass; pinned by tests/test_rigcore_loop_phases.py, which stubs every external call and asserts the ORDER of the calls).

## What changes

1. In devtools-stacks/rig-core/rigcore/review/landing.py cut the block at lines 95-200 (findings filtered at 107-173 and 176-191, the weak-ok rule opening at 197) out of `land_review_round` into a module-level function `_normalise_verdict(...)` returning the verdict, the findings and the filter counts, through a small carrier class. Each phase is cut out UNCHANGED: same statements in the same order; a local the next phase needs becomes a field of the carrier or a return value; no rename, no reformat, no comment edit, no new behaviour.
2. `land_review_round` calls it where the block was and keeps only the lines that join the phases.
3. Add one test to tests/test_land_review_round_phases_2026_11_21.py (create it if this is the first stage that needs it): the new phase function, called with stubs for its external calls, returns the same refusal / value the block gave on the base.

## How to verify

First run the existing tests named below - they must be green before you start; then the new test; then the existing tests again. Existing tests that load this code: tests/test_review_that_converges.py, tests/test_review_void_and_approval.py, tests/test_review_calibration_2026_10_06.py, tests/test_fix_round_counts_only_when_it_ran.py, tests/test_review_reads_the_branch.py, tests/test_author_label_and_route_verdicts.py.

## Out of scope

Any other function of the module, any behaviour change, the other phases of `land_review_round` (other stages), formatting, renames.

