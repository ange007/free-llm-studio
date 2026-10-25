---
id: rig-dispatch-2026-10-23-the-queue-already-holds-tasks-the-readiness-check-would-refuse
project: free-llm
source: measurement
severity: moderate
status: done
resolved_on: 2026-10-25
outcome: "setting tasks.queue_check (off default | shadow | on): judge_task asks taskready for a queued task; shadow logs once per change and counts per project in last.json ready_shadow, on holds with the first reason (code not_ready); improvement tasks carry check: proj-test <project> <suite>. NOT INSTALLED, still off; the shadow count on the live queue is the next measurement."
depends_on: [rig-dispatch-2026-10-23-a-task-is-checked-for-readiness-before-it-enters-the-queue]
evidence:
  - "devtools-stacks/rig-core/rigcore/dispatcher/eligibility.py:156 holds a queued task only for an unknown severity or a missing acceptance; it never asks rigcore/common/taskready.py"
  - "components/pie-js on VM 105, 2026-10-23: 42 files in docs/TASKS, 22 of the 40 pie-js-* tasks carry estimate_h above 6, and most acceptances name no test file or command"
  - "devtools-stacks/rig-core/rigcore/panel/improvefile.py: an improvement task is filed with an acceptance that names no check, so every one of them is not ready for the queue (tests/tier2/test_improvement_tasks_filing.py)"
acceptance: "tests/test_queue_hold_not_ready_2026_10_23.py::test_a_queued_task_the_check_refuses_is_held_with_its_first_reason passes: judge_task holds a queued task for which taskready.refusals is not empty, in a shadow mode first (a setting, default off) that only logs it, and tests/tier2/test_improvement_tasks_filing.py shows a filed improvement task that names the project's check."
generated_by: agent
proposed_on: 2026-10-23
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/dispatcher/eligibility.py, devtools-stacks/rig-core/rigcore/review/improvements.py, devtools-stacks/rig-core/rigcore/common/settings.py
---

# The queue already holds tasks the readiness check would refuse

The readiness check guards every road INTO the queue now (the panel's move, the add-task door, the MCP). A task already in the
queue, or put there by hand, is not asked: the dispatcher's own pick still runs it. Measure first (a shadow setting that logs what
the check would hold, one tick, per project), then hold what it refuses with its first reason in the panel's language, the way the
other holds are said.

## What changes

1. `eligibility.py`: in `judge_task`, ask `taskready.check_ready_text` for the task's text; with the setting on, return the hold and its first sentence; with it in shadow mode, only log.
2. `settings.py`: one `choice` setting (`off`, `shadow`, `on`), default `off`; text in both catalogues.
3. `review/improvements.py`: the improvement task's acceptance names the project's own test command, so a filed improvement can be queued.

## How to verify

Run the new test file named in the acceptance and `tests/tier2/test_improvement_tasks_filing.py`.

## Out of scope

The readiness rules themselves (they live in `taskready.py`), the Proposals page, the panel's queue move.
