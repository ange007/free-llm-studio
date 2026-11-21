---
id: rig-panel-2026-11-19-a-task-already-in-done-is-reported-once-not-every-tick
project: free-llm-studio
source: review
severity: minor
evidence:
  - "Rig actions log, command: grep -a 'is already in done/' per day: 7848 lines on 2026-11-17, 7464 on 2026-11-18, 3576 on 2026-11-19 until 11:29 UTC (first line 2026-11-04 22:22). In the last 2000 lines 12 distinct (room, task) pairs of the vue-block-builder stages repeat 167 times each, about once a minute per pair."
  - "devtools-stacks/rig-core/rigcore/panel/taskwrite.py:455-461 - close_task_on_verdict writes 'task NOT closed <cid> -> <task> is already in done/ - left where it is' and returns; it keeps no memory of having said it, and it is called for every finished merged room on every pass (devtools-stacks/rig-core/rigcore/panel/dash_tables.py:252, devtools-stacks/rig-core/rigcore/panel/taskwrite.py:491)."
  - "devtools-stacks/rig-core/rigcore/panel/taskclose.py:258-263 - the refusal 'already in done/' is returned whenever a done/ copy exists and the open copy is still there."
  - "The cause in the data was open copies of stage task files that stood beside their done/ copies in the vue-block-builder tree; they were removed by hand in commit 6fc6da2 of that project at 2026-11-19 11:31 UTC, after which the log line stopped. Nothing in the rig removes such a copy or records that the case was handled."
acceptance: "tests/test_task_already_in_done_is_handled_once.py (new) passes and fails before the change: close_task_on_verdict called twice for the same room and task whose done/ copy exists writes the 'task NOT closed ... already in done/' action once, not twice; when the open copy is identical to (or a strict subset of) the done/ copy the open copy is removed by a commit built like move_task_file_committed does, and the action says 'open copy removed'; when it differs from the done/ copy nothing is removed and the line is still written once."
generated_by: agent
proposed_on: 2026-11-19
files: devtools-stacks/rig-core/rigcore/panel/taskwrite.py, devtools-stacks/rig-core/rigcore/panel/taskclose.py
new_files: tests/test_task_already_in_done_is_handled_once.py
estimate_h: 3
assumptions:
  - "Where the 'handled' record lives -> in the room's goal record (a small field such as close_note_at) so it survives a panel restart; a differing open copy keeps being left alone and is reported once per change of either file."
---

# A task already in done is reported once, not every tick

## What it is / what it should become

For 15 days the panel wrote about 7,500 lines a day, "task NOT closed ... is already in done/ - left where it is", for a handful of finished stages. The fault is a stale open copy of a task beside its `done/` copy; the rig noticed it every tick and did nothing else. A person finally removed the copies by hand today. The rig should treat the case once: remove an open copy that adds nothing to the `done/` copy (as a commit, never a bare delete in the owner's tree) or, when the two differ, say so once and leave both.

## How to check it is done

`python3 -m pytest tests/test_task_already_in_done_is_handled_once.py` passes; the new file fails on the base. Then, with the room's notes, count the lines again with the command of the first evidence line over a full hour: it must be 0 for tasks that were handled.

## Boundaries

No change to the rule that a task is closed only when its work is in the base. Do not touch any project's task files by hand and do not restart the panel.

## Done

2026-11-21. `close_task_on_verdict` now hands the "already in done/" case to `_handle_task_in_done_once` (`panel/taskwrite.py`). The mark is `done_copy_handled` in the room goal record (`records.update_goal`, light), keyed on a hash of both files, so it survives a restart and a change of either file gives a new look. Rule: the open copy is removed when every non-empty stripped line of it is in the done/ copy (identical or a subset), by `taskclose.remove_open_copy_committed` (HEAD tasks via scratch index, `split.commit_object` with only that removal, `git merge --ff-only`, identity agent / agent@local, under the tree lease); the action says "open copy removed". A differing pair is left and said once ("differs"); a refused removal is said once with why; a busy tree lease is silent and retried. Tests: `tests/test_task_already_in_done_is_handled_once.py` fails on base (4 failed) and passes after; the close, tree-lease, fast-forward and panel-layout tests passed on CT 109 (see the commit report).
