---
id: rig-state-2026-10-27-drive-the-shadow-to-zero
project: free-llm-studio
source: measurement
severity: important
depends_on: []
evidence:
  - "CT 109, rig-state build 21955 (installed 6ff7ee6c), 2026-10-27 ~11:20 UTC: 22 of 184 open tasks differ from /api/inbox + /api/dash/tasks; shadow.jsonl over 24 h: 529 rows on 67 tasks."
  - "Cause A, 15 tasks, room only or paused/queued (model right): the canvas holds 126 rooms; rig-state pages through all of them (inputs._canvas_items), /api/dash/tasks read `search?limit=40` (dash_tables, canvas_rows, room_workdirs, dispatching), admission/dash_rooms/pageactions 100, worktrees 80. The tasks' only rooms sat at positions 41-75 of the list (e953d752 53, 19b22324 66, 50ed5678 42, 625a3fc8 56, 6c0abb83 45, 3c978745 64, 19a8e666 75, 2c5428a0 62, 146777b4 55, 22db557a 70, 3094753a 61, 8a21936a 44, 653d1aee 52, 5c91621b 41, d1b5c1df 68); the panel's own recommended_cid named the same room as the model for 14 of them."
  - "Cause B, 4 tasks (pages right): hand-overs on one branch - d9c92fe5 -> 9172e81f, 520e0043 -> ae0d1120 -> d80efeac, 12b6e647 -> e0dda492, c3f2915c -> 5c3003c4 -> 7f81255f. The model's rule d ranked every room of the branch and picked the reviewed predecessor (fix_round_pending on a room whose heir already was the round); the panel folds a branch's records into its last room (taskrows fold_continuation)."
  - "Cause C, 2 tasks (model right): efi-i18n - the task list named reviewer ac04d4c6 (tagged with the task, listed after the attempt: last-write-wins); efi-dx-no-served-playground - both rooms operator_stopped 'parked split_person' (task_moved_on), the page showed 18a46b1e paused, the model no holder (queued)."
  - "Cause D+E, 1 task, pie-js-untrack-example-bundles (model right on the cause, inputs differed on the rank): the page's cause came from the task's NEWEST record 26a4895e (another branch) -> fix not startable -> needs/changes_returned, while its row's room 0e114731 had the round coming; the model's copy of the attempt ranking (roles.recommend) had no replaced_by_newer and broke ties on the canvas stamp, the panel on the record's mtime (26a4895e 11:32 vs 0e114731 11:15)."
  - "1 task (font-embedding-in-svg-export-s2, depends_on) and the 24 h tail (working vs paused, look_pending, umbrella vs umbrella_stuck, owner_park appearing) did not stand: the pages are cached up to 120 s, the model rebuilt every 20 s."
acceptance: "One room list (places.every_room) for every page reader and the model; one attempt ranking (common/attemptrank.py) for the panel, the dispatcher's branch choice and the model; the last room of a branch is the branch's candidate (roles.branch_tips); a reviewer/resolver or a room whose task moved on never speaks (places.speaks_for_task); a row's cause is its room's record; the shadow says how many differences STAND (3 passes). Trial build of the branch on CT 109 against the live pages: 16 differences left, every one of them cause A or C, which the page half of the branch removes. tests/test_one_state_shadow_causes_2026_10_27.py."
generated_by: operator agent (one-state)
proposed_on: 2026-10-27
done_on: 2026-10-27
---

# Drive the rig-state shadow to zero

## Who was right, and the fix

| cause | tasks | right | fix |
|---|---|---|---|
| A. pages read one page of the canvas (40/80/100 of 126 rooms) | 15 | model | `places.every_room` (every page); review-server `canvas_rooms()`; dash_tables, canvas_rows, room_workdirs, dispatching, dash_rooms, roomadmission, pageactions, roomguard, worktrees, `canvas.child_room_ids`, `inputs._canvas_items` read it; `ROOM_LIST_LIMIT` deleted |
| B. model ranked every room of a hand-over branch | 4 | pages | `roles.branch_tips`: the last room of a branch (not named by another's `inherit_of`, newest `created`) is its only candidate for rule d |
| C. a reviewer / a moved-on room named as the task's room | 2 | model | `places.room_kind` (shared with `inputs`) and `places.speaks_for_task`; dash_tables picks only among speakers (recommended, else the room that worked last; it was last-write-wins over a newest-first list, i.e. the oldest); rule c of the model skips a moved-on room too |
| D. a row's cause from the task's newest record | 1 | model | `rooms.task_cause_fields` reads the record of the row's room, the newest only when the row has none |
| E. two copies of the attempt ranking | (same task) | panel's rule | `rigcore/common/attemptrank.py` holds `pick_recommended_attempt` and its parts; `roles.recommend` maps rooms onto it, recency = the record's mtime (`goal written_at`) |
| skew | 1 + the 24 h tail | - | `shadow.standing_count`: only a difference unchanged for 3 passes counts |

## Measured after the fix (trial build, not shipped)
`PYTHONPATH=/tmp/onestate` build on CT 109 against the LIVE (old) pages: the model now agrees with the pages on all four hand-overs and on
untrack; the 16 left are the 15 of cause A minus the ones whose room changed meanwhile, plus efi-dx (C) - all removed by the page half. After the
install, `journalctl -u rig-state | grep 'standing'` should read `0 standing`; anything else is a new cause to classify.

## Left as their own tasks
- `docs/TASKS/proposed/rig-state-2026-10-27-cutover-step-4-the-inbox-reads-the-snapshot.md`
- `docs/TASKS/proposed/rig-state-2026-10-27-a-stale-current-room-would-hold-its-place-forever.md`
- `docs/TASKS/proposed/rig-canvas-2026-10-27-bridge-and-host-readers-still-read-one-page-of-rooms.md`
- `docs/TASKS/proposed/rig-state-2026-10-27-the-model-keeps-a-copy-of-work-pending.md`
- `docs/TASKS/proposed/rig-panel-2026-10-27-the-current-attempt-flips-with-a-record-write.md`
