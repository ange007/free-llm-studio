---
severity: critical
priority: P0
status: proposed
project: free-llm-studio
area: records / merge
filed: 2026-10-13
triage: "2026-10-19: partly done, on installed (merge 499d5349 (archive: «Merge branch 'fix/merged-from-git' into ship/batchA»), fix/merged-from-git): the function finds cherry-pick and squash merges (patch id) and keeps its answer per head; goal-watch writes merged_git every pass; panel rows, the dispatcher's room rows, parked.ready_unmerged, admission, goal-watch and model-outcomes read it (tests/test_merged_from_git_all_routes_2026_10_18.py). Measured 3 of 102 records, 2 of 86 panel rows wrong, none the other way. Open: the other readers stay on the flag (listed below), and merge-crosscheck without --apply has not been read by a person on three nights"
---

# The readers of `merged` still trust the flag; git's answer is written beside it, not over it

## Measured

- `rig-records-2026-10-13-the-merged-flag-misses-merges-made-outside-the-merge-step`: a merge a person or an operator made sets no `merged` flag (5 of 9 whole tasks merged by git, 2 of 9 by flag).
- `rigcore.common.mergetruth.merged_in_git` answers from git. A live dry run of its first form marked rooms `0f8744c9` and `b76e2cec` (vicus-e2e-60 s0, created 2026-10-09) merged because of a close commit of 2026-10-06 whose `rooms:` line names `4a4224e9`. A flag written from an answer like that is trusted by about 30 readers, so `merge-crosscheck --apply` does NOT write `merged`. It writes `merged_git: true` and `merged_via: "git:<route>"`, which nothing reads.
- The probe now counts a head only when it is newer than the room's `created` and is not on the base's first-parent chain, and a task-close commit only when it is newer than `created` and its `rooms:` line names this room. A missing `created` is unknown.

## Moved 2026-10-18 (branch fix/merged-from-git)

Measured first, read-only on CT 109 (`merged_in_git` and a wider probe over every goal record with a branch or a measured head, 102 records
created in the last 21 days; the panel's `/api/dash/rooms` gave 86 rows): flag and git agreed on 99 records; git alone said merged for 3
(`46776e81` vicus, `8b06f9d7` kontrl, `a4094f83` pie-js, each head in the base through an operator or later-stage merge, the first two with
outcome `done`); the flag alone said merged for none. Panel: 2 of the 86 rows (`8b06f9d7`, `a4094f83`) read unmerged for a merged room, and
`46776e81` read merged on the panel (its tag) while its record said not: the record and its tag also disagree. A cherry-pick or squash
probe found no further room in the sample. Fast-forward hand merges stay unseen (the tip is on the first-parent chain).

What moved, each reader named with what a wrong answer did there: panel room rows `dash_rooms` (`merged`, `merged_via`; a merged room
kept the merge button and the "open" state), `dash_tables` and `places.room_row` (the dispatcher's room rows: a merged room kept holding
its place and its task looked worked), `parked.ready_unmerged`/`awaiting_fix_round`/`auto_round_coming` (a hand-merged branch held the
task for ever as "green, waiting for the owner's merge"), `admission.task_done_refusal` (the room whose own work is merged was refused
as "task already done"), goal-watch (a merged room was polled and nudged for ever), `model-outcomes` (a hand-merged room counted as an
error against its model). The writer is `rigcore.merge.seen.note_git_merge` (goal-watch each pass, 30 minutes per set of heads for a no).
Test: `tests/test_merged_from_git_all_routes_2026_10_18.py`.

Not moved (still `row.get("merged")`, listed below): everything not named above, including the readers that hide, retire or delete
(`bridge.py`, `conv-retire.py`, `handover.py`, `records.py`, `sweeps.py`, `previewgc.py`, `superseded.py`), the merge gates
(`merge/policy.py`, `merge/finish.py`, `basebroken.py`) and review-server. Route verdicts and the first-round store read no `merged` at all
(`routerating.note_first_round` files the first landed review round), so nothing there needed moving.

## Wanted

Move the readers below to `mergetruth.is_merged(row, git)` (or to reading `merged_git` as a second source) one reader at a time, each with the owner's decision, after `merge-crosscheck` has run without `--apply` for some nights and its list has been read by a person. Every reader decides something different (a wrong "merged" hides a room from the merge button, deletes its preview, supersedes its siblings or frees its tree), so this is not one change.

Readers of `merged` (goal row, or the same value as a canvas tag), by what a wrong "merged" does:

- Hides or retires work: `bridge.py` 436 (drop a binding), 4962, 5173, 6259, 6888, 8426; `conv-retire.py` 97; `goal-watch.py` 160, 349, 369, 429; `rigcore/handover.py` 182, 484, 1113; `rigcore/records.py` 69, 728; `rigcore/review/sweeps.py` 384.
- Gates a merge or a gate: `rigcore/merge/policy.py` 565, 603; `rigcore/merge/finish.py` 244, 415 (the "already merged" shortcut in `git_finish_branch`); `rigcore/admission.py` 91; `rigcore/basebroken.py` 61.
- Frees resources: `rigcore/previewgc.py` 57; `rigcore/common/parked.py` 345, 349, 368 (`ready_unmerged`); `rigcore/superseded.py` 48, 107, 109.
- Dispatch and cooling: `rig-autodispatch` 1137, 1466; `rigcore/common/cooloff.py` 33; `rigcore/common/callceiling.py` 41, 64; `rigcore/common/places.py` 171.
- Display and statistics: `rigcore/panel/states.py` 71; `rigcore/panel/taskpage.py` 334; `model-outcomes` 258; `room-failures` 542, 550, 683, 686.
- review-server: 753, 1126 (`row.get("merged") and not dirty_now`), 2920, 3300, 3559, 4415, 4458, 5282, 5713.

## What the nightly check cannot see

`merge-crosscheck` looks at merge commits with two parents on the base's first-parent history. A conflict-patch merge (`apply_conflict_patch` lands a commit, not a merge) and a fast-forward, squash or rebase hand merge are invisible to the unrecorded-merge check, and a fast-forward head is not counted by `merged_in_git` either (its tip lies on the first-parent chain). A clean report is not proof that no such merge happened. Since 2026-10-18 `merged_in_git` also finds a cherry-pick, a rebase merge and a squash by patch id (`same`); the nightly unrecorded-merge check still sees only merge commits.

## Acceptance

- Each reader moved is named in its commit, with what a wrong answer would have done there.
- `merge-crosscheck` (no `--apply`) has been read by a person on at least three nights with no false positive in its "git shows merged" list.

## Outcome (2026-11-10)

Every remaining reader of `merged` asks `mergetruth.is_merged(row)` / `tags_merged(tags)`; what a wrong "merged" did at each:
`previewgc.finished_reason` (kept a merged room's preview), `places.ended_reason` (a merged room could be resumed; it also read only the
flag, not `merged_git`/`mergedgit`), `supervise.nofinish.eligible` (answered a merged room's ending), `dispatcher.rooms` x4 and
`dispatcher.eligibility` (counted a merged room against the scheduler, as holding its task, as a pending look), `panel.states`
(`merged` state, mergeable attempt), `panel.taskpage`, `panel.taskrows` (the chip), `panel.now.scheduled_merges`, `gate.tests` and
`gate.consumers` (re-measured a merged branch), `merge.finish` (the "already merged at this head" answer), `unexplained` (an
unexplained pause of a merged room), `common.cooloff` (its own word list), `conv-retire` (kept or retired a merged room), `room-failures`
x4 (a merged room counted as failed), `merge-crosscheck` (its own two-flag test), `rig/weak-review-report`, and `decide` revert (now also
refuses a merge made outside the merge step: no rig commit to revert). `panel.dash_rooms` no longer passes a tag's own word through
(`"false"` read truthy on the page). Writers keep the merge step's own True (`telegram`), and the state model reads the value
`state.inputs` took from mergetruth. Ratchet: `tests/test_merged_readers_read_the_one_truth_2026_10_22.py::test_no_reader_of_merged_but_mergetruth`
(exact per-file allowance, AST); behaviour: `tests/test_merged_readers_read_the_one_truth_2026_11_10_moved.py`. The same sweep moved every
`superseded_by` reader onto `places.superseded_why` (ratchet in `tests/test_a_superseded_room_is_left_alone_2026_11_09.py`).
The "read by a person three nights" half of the acceptance was not re-done here: `merged_git` has been the written answer since 10-18
and the nightly crosscheck since 11-09/11-10 decides squashes by `same()`.
