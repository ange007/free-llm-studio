---
id: rig-panel-2026-11-21-dispatch-task-opens-the-room-in-its-own-function
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "dispatch_task's profile, guard, from_scratch reset, room spec, canvas create and key/lane notes (105 lines) are now _open_room(d), which returns the created cid or the refusal (body, status) and leaves boxes, branch, branch_why, guard, keep, key_why, keyed, lane, lane_rule, lane_why, profile_name and workdir on the _Dispatch carrier; the statements moved unchanged. Four new tests in tests/test_dispatch_task_phases_2026_11_21.py; tests/test_scratch_starts_from_base_2026_10_26.py reads the source of the phase now (it asserted text of dispatch_task). Existing dispatch tests and ratchets green (173 passed)."
source: measurement
severity: moderate
depends_on: rig-panel-2026-11-21-dispatch-task-preflight-is-its-own-function
evidence:
  - "devtools-stacks/rig-core/rigcore/panel/dispatching.py:70-548 - `dispatch_task` is 479 lines with 8 big blocks (115-145, 325-416 the largest at 92 lines) and two nested defs `canvas_post`/`canvas_get` (255, 258)."
  - "devtools-stacks/rig-core/rigcore/panel/dispatching.py:70 - `dispatch_task` is 479 lines (ast, origin/future 2026-11-21)."
acceptance: "tests/test_dispatch_task_phases_2026_11_21.py fails before the change and passes after it, and the existing tests of that area (tests/test_panel_dispatch_without_bridge.py) stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/panel/dispatching.py, tests/test_dispatch_task_phases_2026_11_21.py
---

# dispatch_task: the profile, the guard and the room creation become `_open_room`

## Why

`dispatch_task` in devtools-stacks/rig-core/rigcore/panel/dispatching.py is 479 lines (measured 2026-11-21 by ast on origin/future), the longest function of its module. The pattern is the earlier events-loop split (`rigcore/loop.py`: `events_loop` is a few lines over named phases `_fast_passes`, `_slow_passes`, `_poll_bindings`, a small carrier class `_Poll` hands the state from phase to phase, `_guard` isolates a pass; pinned by tests/test_rigcore_loop_phases.py, which stubs every external call and asserts the ORDER of the calls).

## What changes

1. In devtools-stacks/rig-core/rigcore/panel/dispatching.py cut the block at lines 201-305 (agent profile, freed lanes, guard install, the destructive `from_scratch` reset, room spec, `canvas_post`/`create_room` retries, rig_lane and key handling) out of `dispatch_task` into a module-level function `_open_room(d)` taking the `_Dispatch` carrier and returning the created conversation id or a refusal. Each phase is cut out UNCHANGED: same statements in the same order; a local the next phase needs becomes a field of the carrier or a return value; no rename, no reformat, no comment edit, no new behaviour.
2. `dispatch_task` calls it where the block was and keeps only the lines that join the phases.
3. Add one test to tests/test_dispatch_task_phases_2026_11_21.py (create it if this is the first stage that needs it): the new phase function, called with stubs for its external calls, returns the same refusal / value the block gave on the base.

## How to verify

First run the existing tests named below - they must be green before you start; then the new test; then the existing tests again. Existing tests that load this code: tests/test_panel_dispatch_without_bridge.py, tests/test_refused_dispatch_leaves_branch.py, tests/test_check_measurable_before_dispatch.py, tests/test_scratch_starts_from_base_2026_10_26.py, tests/test_stage0_carried_to_the_last_stage.py, tests/test_task_branches.py.

## Out of scope

Any other function of the module, any behaviour change, the other phases of `dispatch_task` (other stages), formatting, renames.

