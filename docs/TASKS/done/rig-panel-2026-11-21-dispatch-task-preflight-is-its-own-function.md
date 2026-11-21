---
id: rig-panel-2026-11-21-dispatch-task-preflight-is-its-own-function
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "dispatch_task's holds and guards before a room exists (118 lines) are now _preflight(d), over a small _Dispatch carrier (the call's arguments, then row, task_path, carried, freed); the statements moved unchanged and a refusal is still returned as (body, status). tests/test_dispatch_task_phases_2026_11_21.py pins the phase, the shorter dispatch_task and the refusals; the existing dispatch tests and the ratchets stay green (171 passed)."
source: measurement
severity: moderate
evidence:
  - "devtools-stacks/rig-core/rigcore/panel/dispatching.py:70-548 - `dispatch_task` is 479 lines with 8 big blocks (115-145, 325-416 the largest at 92 lines) and two nested defs `canvas_post`/`canvas_get` (255, 258)."
  - "devtools-stacks/rig-core/rigcore/panel/dispatching.py:70 - `dispatch_task` is 479 lines (ast, origin/future 2026-11-21)."
acceptance: "tests/test_dispatch_task_phases_2026_11_21.py fails before the change and passes after it, and the existing tests of that area (tests/test_panel_dispatch_without_bridge.py) stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/panel/dispatching.py
new_files: tests/test_dispatch_task_phases_2026_11_21.py
---

# dispatch_task: the holds and guards before a room exists become `_preflight`

## Why

`dispatch_task` in devtools-stacks/rig-core/rigcore/panel/dispatching.py is 479 lines (measured 2026-11-21 by ast on origin/future), the longest function of its module. The pattern is the earlier events-loop split (`rigcore/loop.py`: `events_loop` is a few lines over named phases `_fast_passes`, `_slow_passes`, `_poll_bindings`, a small carrier class `_Poll` hands the state from phase to phase, `_guard` isolates a pass; pinned by tests/test_rigcore_loop_phases.py, which stubs every external call and asserts the ORDER of the calls).

## What changes

1. In devtools-stacks/rig-core/rigcore/panel/dispatching.py cut the block at lines 82-200 (task row read, `task_dispatch_hold`, carried stage-0 refusal, room-left-nothing hygiene, onbase static check, `dispatch_project_guard`, repo_can_branch and warnings, rig_origin refresh) out of `dispatch_task` into a module-level function `_preflight(task, project, from_scratch, lane_choice)` returning the refusal `(body, status)` or None plus what the later phases read (row, carried head, lane), through a small `_Dispatch` carrier class like `_Poll` in loop.py. Each phase is cut out UNCHANGED: same statements in the same order; a local the next phase needs becomes a field of the carrier or a return value; no rename, no reformat, no comment edit, no new behaviour.
2. `dispatch_task` calls it where the block was and keeps only the lines that join the phases.
3. Add one test to tests/test_dispatch_task_phases_2026_11_21.py (create it if this is the first stage that needs it): the new phase function, called with stubs for its external calls, returns the same refusal / value the block gave on the base.

## How to verify

First run the existing tests named below - they must be green before you start; then the new test; then the existing tests again. Existing tests that load this code: tests/test_panel_dispatch_without_bridge.py, tests/test_refused_dispatch_leaves_branch.py, tests/test_check_measurable_before_dispatch.py, tests/test_scratch_starts_from_base_2026_10_26.py, tests/test_stage0_carried_to_the_last_stage.py, tests/test_task_branches.py.

## Out of scope

Any other function of the module, any behaviour change, the other phases of `dispatch_task` (other stages), formatting, renames.

