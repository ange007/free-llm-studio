---
id: rig-merge-2026-10-19-a-heir-room-merges-with-no-task-and-the-task-stays-open
project: free-llm
source: measurement (pie-js stuck-task pass, 2026-10-19)
severity: major
depends_on: []
evidence:
  - "pie-js-40 (components/pie-js): room 6a396b94, the strong-lane heir of a4094f83, was merged into `future` by the auto path on 2026-10-18 01:30 (merge commit e3344c3, `/opt/stacks/oh-telegram/data/merges.jsonl`: `\"task\": \"\"`, `\"path\": \"auto\"`, gate `review_ok: true`, `test_green: true`). Every other merge of that day has a task name and ends with a `file: <task> merged, task moved to done/` commit; this one has neither. The task file stayed in docs/TASKS/, the dispatcher kept it open, and two more rooms (4bde03d5, a5a2c17d) were spent on it until it was parked as `rejected` on 2026-10-19."
  - "The heir's goal record (`run-snapshots/6a396b94-....goal.json.gone`) has `task_of: a4094f83-...` and `inherit_of`, and no `task` key at all; a normal room record has `task: <slug>` (daf6e88a does). 1 of 21 lines of merges.jsonl has an empty task."
  - "What was merged is unfinished: the reviewer's round-1 finding on a4094f83 (point-to-infinite-line distance for a line and an arrow, `annotate-object.ts:225`) is still in the merged `hitTest` on `future`, together with an uncentred ellipse test and a square-cornered rounded rectangle. So the gate's `review_ok` was true over code its own earlier review had rejected."
acceptance: "(1) A room whose record has no `task` but has `task_of`/`inherit_of` resolves its task from the room it inherits from, for the merge, the done-move and the outcome note; a merge with an empty task is refused with a card that names the room, never done silently. (2) A `review_ok` carried by an heir is true only when the heir's OWN last review of the merged head said ok (a verdict of the predecessor on an older head does not count). (3) A test builds an heir record without `task`, merges it through the auto path and asserts the task file is in done/ afterwards."
---

# A heir room merges with no task, so the merged task stays open

See the evidence. The pie-js side was repaired by hand on 2026-10-19 (task file rewritten with the defects still on `future`, new check, park cleared). The rig side is this file.

## Outcome (2026-10-19, branch fix/heir-room-task, not installed)

Root cause in code: the ledger and the done-move both read the task from places an heir's record does not fill. `merge/finish.py` `_task_file_slug_for` read only the room's canvas tag (gone with the room, or never set on an heir), and `common/mergetruth.py` `merge_row` wrote the ledger `task` from the record's `title`, which an heir does not carry; so `task_slug` was empty and the move to `done/` was skipped. On the start side `dispatch.task_of_room` and `handover._hand_over` read one level only (the predecessor's own `task`, else a canvas call that can fail), so an heir of a record with no `task` got none.

What changed:
- `rigcore/roomtask.py` (new): `of_room` reads the task along the lineage (`records.LINEAGE_KEYS`) from the records, offline, cycle-safe; `room_task_or_tag` adds the canvas tag as the last resort; `merge_refusal` refuses a task room (branch `task/...`) that no record or tag names a task for.
- The heir record carries the task (`_hand_over`, `dispatch.task_of_room`, the admission read in `start_conversation`).
- `git_finish_branch` and `apply_conflict_patch` refuse such a merge by name (state `no task`, catalogue text `merge.no_task`, logged as ERROR; the owner's card shows it through `decide.merge_unblock`); `_task_file_slug_for` reads the lineage first; the ledger line carries the resolved slug (`record_merge`).
- `merge-crosscheck --leftovers` (module `rigcore/merge/leftovers.py`): merged rooms whose task file is still open on the base, and merged task rooms that name no task. Read-only.
- Acceptance 2 (an heir's carried `review_ok` is true only when the heir's own last review of the merged head said ok) is NOT done here: it is the rule of `rig-review-2026-10-18-an-heir-inherits-a-changes-verdict-it-never-earned` and needs its own change in the gate; filed as docs/TASKS/proposed/rig-review-2026-10-19-an-heir-carries-review-ok-over-code-its-predecessor-rejected.md.
- Tests: `tests/test_heir_room_carries_its_task_2026_10_19.py`. Standing rule: docs/OPERATOR.md, "An heir room carries its task; a merge without a task is an error".
