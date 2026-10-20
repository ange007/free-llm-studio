---
id: rig-room-2026-10-15-ending-a-room-leaves-its-reviewer-running-and-dead-rooms-lock-projects
project: free-llm
source: measurement
severity: high
status: done
resolved_on: 2026-10-15
outcome: "ending, stopping, deleting, abandoning, merge-tearing-down or removing the tree of a room stops its child rooms first; a reviewer may not run when its subject is over; a room holds its project only while it may still do something (one predicate for the dispatcher and the panel); a reviewer is never an overlap"
evidence:
  - "2026-10-14 ~22:50 UTC: the operator abandoned room 7b328731 (pie-js-39) through the panel. Its reviewer 99b54456 (`origin: reviewer`, `reviewof: 7b328731`, `workdir` = 7b328731's tree) kept running 40+ minutes. With the subject's tree gone it ran `cd /workspace/components/pie-js && npx vitest run ...`, the CANONICAL tree."
  - "The panel's abandon (`_release_stuck_room`) deleted the room with no stop at all and marked only the reviewers that were not working (`records.park_siblings(is_live=...)`): a live reviewer was left alone by design. `stop_before_removal` and `stop_room_before_removal` stopped only the room they were given."
  - "The bridge's fail-closed pass supervises rooms through `supervised_rooms()`, and `adopt_rooms()` drops every room with a `reviewof` tag or a parent ('not a room'): a reviewer was never asked whether its working_dir was gone."
  - "`room_may_run` returned (True, '') for any reviewer: 'a reviewer reads another room's branch: it has no tree of its own to lose'. It never asked whether the room it reads still exists."
  - "The dispatcher then refused every pie-js task: `room 99b54456's changed files could not be read - an unknown overlap counts as one`. A reviewer never writes."
  - "Defect 2, 2026-10-15: `projects locked or limited: ... 89d20f2c,f7144cd6 on libs/@foundation, e580220f on kontrl`. e580220f is `finished` from 10-12, its task is in docs/TASKS/done/ and its tree is gone; f7144cd6's task (foundation-test-13 s1) is in done/. They came from the `awaiting_fix_round` block of rig-autodispatch (a record with `review_verdict: changes` within FIX_HOLD_S is counted as holding its place) and from rooms in BUSY_STATES, neither of which asked whether the task or the tree still existed."
acceptance: "(1) Stopping, deleting, abandoning or requeueing a room, the merge teardown and every tree removal stop the room's child rooms (reviewers, resolvers, rooms whose working_dir is inside its tree) before it, and read the stop back; a child that will not stop makes the answer False. (2) `room_may_run` refuses a reviewer whose subject is gone from the canvas, merged, closed, retired, or whose tree is gone; a person's own resume skips the card reading. (3) The bridge's fail-closed pass includes reviewers (`fail_closed_child`). (4) A room whose card is over, whose task file is under done/, or whose tree is gone holds no project, in the dispatcher's lock and in the panel's admission (`admission.room_holds_nothing_why`); a finished room whose branch awaits a fix round on an OPEN task still holds. (5) A reviewer among the rooms holding a project is no overlap at all, readable or not (`holding_overlap`)."
---

# What changed (universal: no project, provider or model names)

- `rigcore.common.places`: `child_rooms` (one reading of "its children": a `reviewof` tag, the canvas parent id, or a working
  directory inside the room's own `/.worktrees/` tree), `subject_over_why` (a reviewer's subject is gone, over or treeless),
  `holds_nothing_why` (card over, task in done/, tree gone: nothing left to do, so no project held).
- `rigcore.canvas.stop_before_removal(cid, wait_s, children=True)` stops the children first; `child_room_ids` lists them. Every
  caller that removes a tree (`git.tree_teardown`, `drop_empty_branch`, `handover`, both merge cleanups, `fail_closed`) gets it for free.
- review-server: `stop_room_before_removal(cid, wait_s, children=True)` and `child_room_ids`; `_release_stuck_room` (abandon, requeue)
  now stops before it deletes and before it marks; the panel's `stop` action stops and marks the reviewers too.
- `rigcore.gate.tree`: `room_may_run` asks `subject_over_why_now` for a reviewer; `fail_closed_child` (called by the bridge's
  `adopt_rooms` for every running reviewer) stops a reviewer whose subject is over or whose own directory is gone.
  `worktree_missing_on_disk` moved to `rigcore.admission` (one definition, shared with the dispatcher).
- `rigcore.admission.room_holds_nothing_why` reads the three facts (card, task file, tree) for the dispatcher's `project_locks`
  and its fix-round block, and for review-server's `admit_room`, `dispatch_project_guard` and the waiting rounds. `taskfile.task_in_done`.
- rig-autodispatch `holding_overlap` (extracted from `judge_task`) skips reviewer entries; review-server's guard does the same.

# Tests

`tests/test_ending_a_room_ends_its_children_2026_10_15.py` (tier 1). Two assertions of
`test_a_room_outlives_its_tree_2026_10_14.py` follow the new rule (a reviewer whose subject tree is gone may not run; the stop test
asks for `children=False`).
