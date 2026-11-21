---
id: rig-dispatch-2026-11-21-start-conversation-creates-the-canvas-room-in-its-own-function
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "The body of start_conversation's 'if _backend.is_canvas()' up to the first brief (215 lines: the heir's tree key, directory checks, room spec, run-budget key gate, lineage record, the one create, native tree, claim, goal, topic, branch, tier, before_brief) is now _create_canvas_room(d), de-indented by one level and otherwise unchanged; it returns None for a refusal (the unchanged 'return None' statements) and the _Start carrier with created, outbox_hint, profile_id, room_tree and text on it when the start goes on. Four new tests in tests/test_start_conversation_phases_2026_11_21.py; two source-text tests of the run budget read the phase that holds the text now; the 41 test files naming start_conversation and the ratchets stay green (650 passed, 2 skipped)."
source: measurement
severity: moderate
depends_on: rig-dispatch-2026-11-21-start-conversation-guards-are-their-own-function
evidence:
  - "devtools-stacks/rig-core/rigcore/dispatch.py:1207-1562 - `start_conversation` is 356 lines with 10 parameters; 239 of them are one `if _backend.is_canvas():` block (1311-1549); callers: handover.py:1304, merge/conflicts.py:184, review/fixround.py:122, review/start.py:400."
  - "devtools-stacks/rig-core/rigcore/dispatch.py:1207 - `start_conversation` is 356 lines (ast, origin/future 2026-11-21)."
acceptance: "tests/test_start_conversation_phases_2026_11_21.py fails before the change and passes after it, and the existing tests of that area (tests/test_a_room_tree_is_repaired_before_work_is_sent.py) stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/dispatch.py, tests/test_start_conversation_phases_2026_11_21.py
---

# start_conversation: the canvas room creation becomes `_create_canvas_room`

## Why

`start_conversation` in devtools-stacks/rig-core/rigcore/dispatch.py is 356 lines (measured 2026-11-21 by ast on origin/future), the longest function of its module. The pattern is the earlier events-loop split (`rigcore/loop.py`: `events_loop` is a few lines over named phases `_fast_passes`, `_slow_passes`, `_poll_bindings`, a small carrier class `_Poll` hands the state from phase to phase, `_guard` isolates a pass; pinned by tests/test_rigcore_loop_phases.py, which stubs every external call and asserts the ORDER of the calls).

## What changes

1. In devtools-stacks/rig-core/rigcore/dispatch.py cut the block at lines 1311-1526 (215 lines of the 239-line `if _backend.is_canvas()` block) out of `start_conversation` into a module-level function `_create_canvas_room(...)` for the body of `if _backend.is_canvas():` before the first-brief send (the heir's DONE WHEN key at 1312 through line 1526). Each phase is cut out UNCHANGED: same statements in the same order; a local the next phase needs becomes a field of the carrier or a return value; no rename, no reformat, no comment edit, no new behaviour.
2. `start_conversation` calls it where the block was and keeps only the lines that join the phases.
3. Add one test to tests/test_start_conversation_phases_2026_11_21.py (create it if this is the first stage that needs it): the new phase function, called with stubs for its external calls, returns the same refusal / value the block gave on the base.

## How to verify

First run the existing tests named below - they must be green before you start; then the new test; then the existing tests again. Existing tests that load this code: tests/test_a_room_tree_is_repaired_before_work_is_sent.py, tests/test_a_room_without_a_plan_file_hands_over.py, tests/test_a_reviewer_checkout_in_the_main_tree_is_refused.py, tests/test_a_failed_handover_does_not_open_a_room_every_hour.py, tests/test_a_heir_is_not_started_on_a_parked_task_2026_10_14.py, tests/test_a_superseded_room_is_left_alone_2026_11_09.py.

## Out of scope

Any other function of the module, any behaviour change, the other phases of `start_conversation` (other stages), formatting, renames.

