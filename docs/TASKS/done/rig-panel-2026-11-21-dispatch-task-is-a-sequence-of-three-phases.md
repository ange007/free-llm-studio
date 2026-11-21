---
id: rig-panel-2026-11-21-dispatch-task-is-a-sequence-of-three-phases
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "dispatch_task is 17 lines (was 479) over three named phases: _preflight(d), _open_room(d) and _tag_and_brief(d, cid) (243 lines: the plural tags, spend attribution, branch and stage-0 carry, brief, goal record, first message, guard check, run); the statements moved unchanged and the carrier is _Dispatch. tests/test_dispatch_task_phases_2026_11_21.py now pins dispatch_task at most 90 lines, the three phases, their refusals and answers and their order. Four source-text tests (scratch start, stage-0 carry, inbox dead cards) read the phase that holds the text now. 293 narrow tests and the ratchets passed on CT 109; tier2 owner-starts and task-page: 16 passed."
source: measurement
severity: moderate
depends_on: rig-panel-2026-11-21-dispatch-task-opens-the-room-in-its-own-function
evidence:
  - "devtools-stacks/rig-core/rigcore/panel/dispatching.py:70-548 - `dispatch_task` is 479 lines with 8 big blocks (115-145, 325-416 the largest at 92 lines) and two nested defs `canvas_post`/`canvas_get` (255, 258)."
  - "devtools-stacks/rig-core/rigcore/panel/dispatching.py:70 - `dispatch_task` is 479 lines (ast, origin/future 2026-11-21)."
acceptance: "tests/test_dispatch_task_phases_2026_11_21.py fails before the change and passes after it, and the existing tests of that area (tests/test_panel_dispatch_without_bridge.py) stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/panel/dispatching.py, tests/test_dispatch_task_phases_2026_11_21.py
---

# dispatch_task is three calls: `_preflight`, `_open_room`, `_tag_and_brief` (closing stage)

## Why

`dispatch_task` in devtools-stacks/rig-core/rigcore/panel/dispatching.py is 479 lines (measured 2026-11-21 by ast on origin/future), the longest function of its module. The pattern is the earlier events-loop split (`rigcore/loop.py`: `events_loop` is a few lines over named phases `_fast_passes`, `_slow_passes`, `_poll_bindings`, a small carrier class `_Poll` hands the state from phase to phase, `_guard` isolates a pass; pinned by tests/test_rigcore_loop_phases.py, which stubs every external call and asserts the ORDER of the calls).

## What changes

1. In devtools-stacks/rig-core/rigcore/panel/dispatching.py cut the block at lines 306-548 (the bridge's plural tags, spend attribution, send_message, `_rigcore_records` snapshot refresh) out of `dispatch_task` into a module-level function `_tag_and_brief(d, cid)` for the tagging, the spend attribution, the first message and the snapshot refresh. Each phase is cut out UNCHANGED: same statements in the same order; a local the next phase needs becomes a field of the carrier or a return value; no rename, no reformat, no comment edit, no new behaviour.
2. `dispatch_task` calls it where the block was and keeps only the lines that join the phases.
3. Create tests/test_dispatch_task_phases_2026_11_21.py: `dispatch_task` is at most 90 lines (ast); each phase function exists; plus the behaviour assertion named in the acceptance.

## How to verify

First run the existing tests named below - they must be green before you start; then the new test; then the existing tests again. Existing tests that load this code: tests/test_panel_dispatch_without_bridge.py, tests/test_refused_dispatch_leaves_branch.py, tests/test_check_measurable_before_dispatch.py, tests/test_scratch_starts_from_base_2026_10_26.py, tests/test_stage0_carried_to_the_last_stage.py, tests/test_task_branches.py.

## Out of scope

Any other function of the module, any behaviour change, the other phases of `dispatch_task` (other stages), formatting, renames.

