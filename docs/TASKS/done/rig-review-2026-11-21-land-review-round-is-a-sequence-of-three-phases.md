---
id: rig-review-2026-11-21-land-review-round-is-a-sequence-of-three-phases
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "land_review_round is 20 lines (was 388) over three named phases: _normalise_verdict(d), _record_round(d) and _log_and_card(d) (127 lines: the outcome log, judged head, patches, merge gate, second review, fix round or escalation, card, reviewer retirement, void retry; it returns the verdict); the statements moved unchanged over the _Round carrier. tests/test_land_review_round_phases_2026_11_21.py pins land_review_round at most 90 lines, the three phases, their order and what they leave. The landing tests and the ratchets pass (536 passed on CT 109)."
source: measurement
severity: moderate
depends_on: rig-review-2026-11-21-land-review-round-records-the-round-in-its-own-function
evidence:
  - "devtools-stacks/rig-core/rigcore/review/landing.py:82-469 - `land_review_round` is 388 lines with 8 parameters (cid, model_used, verdict_model, findings, spoken, rcid, pick, void_why); its callers are review/start.py:301 and review/landing.py:512."
  - "devtools-stacks/rig-core/rigcore/review/landing.py:82 - `land_review_round` is 388 lines (ast, origin/future 2026-11-21)."
acceptance: "tests/test_land_review_round_phases_2026_11_21.py fails before the change and passes after it, and the existing tests of that area (tests/test_review_that_converges.py) stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/review/landing.py, tests/test_land_review_round_phases_2026_11_21.py
---

# land_review_round is three calls: `_normalise_verdict`, `_record_round`, `_log_and_card` (closing stage)

## Why

`land_review_round` in devtools-stacks/rig-core/rigcore/review/landing.py is 388 lines (measured 2026-11-21 by ast on origin/future), the longest function of its module. The pattern is the earlier events-loop split (`rigcore/loop.py`: `events_loop` is a few lines over named phases `_fast_passes`, `_slow_passes`, `_poll_bindings`, a small carrier class `_Poll` hands the state from phase to phase, `_guard` isolates a pass; pinned by tests/test_rigcore_loop_phases.py, which stubs every external call and asserts the ORDER of the calls).

## What changes

1. In devtools-stacks/rig-core/rigcore/review/landing.py cut the block at lines 343-469 out of `land_review_round` into a module-level function `_log_and_card(...)` for the compact outcome log (343), the approval-per-head record (370) and the auto-fix / card part (420-443). Each phase is cut out UNCHANGED: same statements in the same order; a local the next phase needs becomes a field of the carrier or a return value; no rename, no reformat, no comment edit, no new behaviour.
2. `land_review_round` calls it where the block was and keeps only the lines that join the phases.
3. Create tests/test_land_review_round_phases_2026_11_21.py: `land_review_round` is at most 90 lines (ast); each phase function exists; plus the behaviour assertion named in the acceptance.

## How to verify

First run the existing tests named below - they must be green before you start; then the new test; then the existing tests again. Existing tests that load this code: tests/test_review_that_converges.py, tests/test_review_void_and_approval.py, tests/test_review_calibration_2026_10_06.py, tests/test_fix_round_counts_only_when_it_ran.py, tests/test_review_reads_the_branch.py, tests/test_author_label_and_route_verdicts.py.

## Out of scope

Any other function of the module, any behaviour change, the other phases of `land_review_round` (other stages), formatting, renames.

