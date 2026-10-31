---
id: rig-bridge-2026-10-31-a-room-that-stops-without-finish-is-resumed-and-its-tree-committed
project: free-llm-studio
status: done
priority: P1
evidence:
  - "fb221094 (efi-dx-no-served-playground): the whole task (KitchenSink.vue, main.ts, index.html, vite.config.ts, spec, package.json, README) sat uncommitted in its tree for 3 days; its check and npm test exited 0; the task parked 'attempts: 6 rooms'"
  - "4b895b9d: 14 calls, 3 AgentErrorEvents 'terminal: command Field required', then an agent message with a plan and no tool call -> 'empty on the top rung' park; 2020406d and ebb293cb idle after the brief (1 call)"
acceptance: "(1) a room the rig declares stuck, gave-up or ended has its tree committed by git.git_commit_task before the record is marked; (2) a room whose last event is an agent message without finish, or that is idle with <= 2 calls, is resumed once with the finished-turn nudge on the next link of its lane before it counts as an attempt; (3) 'empty' and the attempts cap skip rooms ended that way; tests via rig/slot-test"
---

# A room that stops without finishing is resumed once and its tree is committed

## Outcome (2026-11-01, branch `starts-queue`, based on installed bc25a4a0)

Measured: fb221094's goal record had no `left_work_state` at all (only branch, native_branch, test_stretch); the canvas said `stuck` since
2026-10-28 21:42 (183 calls, 1273 events). goal-watch committed a room's tree only for `finished` (plan closed, hopeless, out of redrives)
and for a gone conversation - never for `stuck`/`error`; the handover's park marked `task_parked` and stopped the room with no commit; the
ladder's end marked `ceiling_cut`/`ladder_state` before its stop and commit; the stall guard marked `stall_gave_up` with no commit.

What changed:
- (1) `git.commit_before_mark(cid, row, why)`: `git_commit_task` (junk, untrack rule, key scan, own branch only) for a task branch of a
  non-reviewer, never raising. Called BEFORE the mark in the stall guard's give-up (`supervise/stall.py`), `handover._park_task` (stop ->
  commit -> `task_parked`) and `handover._end_burned` (stop -> commit -> mark; a late stop stays `finish_end`'s). goal-watch looks at the tree
  of a `stuck`/`error` room (`commit_left_work`, the recorded look) once per change of the room.
- (2) `supervise/nofinish.py`, called from goal-watch before the look: `stop_kind` (`message`: the last agent event is a message with no tool
  call and no finish; `idle_brief`: idle with <= 2 tool calls; silent >= `NOFINISH_QUIET_S` and < `LOOK_GRACE_S`), `eligible` (task branch,
  not reviewer / merged / handed over / parked / cut / stopped / abandoned / already looked at / waiting for a merge, resume not spent), `resume_once` (`admission.may_resume`, the next
  link of the lane by `lanes.tier_chain` read back, the `nofinish_resume` nudge, record `nofinish`).
- (3) `cause.classify_end` reads a `nofinish` not yet resumed as `deferred` (at most `LOOK_GRACE_S`): the empty park and the attempts cap
  skip it; after the one resume the room is judged as any other.

Evidence (CT 109, `rig/slot-test starts-queue`): `tests/test_a_room_that_stops_without_finish_2026_10_31.py` (12): real git - the one commit
path commits a stopped room's tree; `_park_task` with real git: the record is marked with a clean tree (`git status` empty at the mark) and
the work is HEAD; the stall and ladder marks follow the commit; `stop_kind` for 4b895b9d's and 2020406d's endings; the resume goes once to
`strong-fb1` with the nudge, a full rig holds it; the audit defers until the resume, counts after it, and never past the grace; goal-watch
resumes before the look, and commits a `stuck` room's tree. Related goal-watch / handover / cause tests and `--affected`: see the panel task
file of the same branch.
Not proven live: nothing was installed. fb221094's tree is backed up under /var/backups/rig-operator-2026-10-31/ on CT 109; the first pass of
goal-watch after the ship will commit what is still in it (its record has no look).
