---
id: rig-room-2026-10-26-ended-rooms-are-deleted-not-just-marked
project: free-llm
source: owner-request
severity: minor
status: done
resolved_on: 2026-10-26
outcome: "room-superseded-close deletes an ended room through the panel's own delete after a registry grace (rooms.ended_grace_hours), reads a tree's generated files as clean, saves real work or tars a broken tree first, keeps a room the panel refuses; the stale and pause passes ship live (rooms.stale_sweep_live, rooms.pause_sweep_live); the daily summary counts the deletions"
evidence:
  - "2026-10-26 (the operator): the owner asked 'how do we stop garbage rooms piling up?'. 40 rooms were deleted by hand from 100: 31 reviewers sitting paused or gave-up (stalls on a hung route) and 9 older task attempts with a newer attempt on the same task."
  - "Six of those trees were dirty only by an untracked node_modules. Two were broken worktrees (HEAD without the project's files, so every project file showed untracked)."
  - "devtools-stacks/host-scripts/room-superseded-close: the superseded pass only marked ('Nothing is deleted'), skipped any tree with uncommitted work node_modules included, and the stale and pause passes only listed while STALE_SWEEP_DRY_RUN / PAUSE_SWEEP_DRY_RUN were 1."
acceptance: "(1) An ended room (superseded attempt, reviewer of an over room, stale room of any kind) is deleted through the panel's delete after the registry grace; the branch stays. (2) A tree whose git status lists only untracked generated files (the hygiene junk list) counts as clean; real uncommitted work is saved (patch + untracked files, names only in the log) then deleted; a broken worktree is tarred without node_modules then deleted; a reviewer is never kept for its tree. (3) A running room, a paused room with a pending heir and a room the panel refuses (code working) are kept. (4) The stale and pause passes are live by default with registry rows to turn them back; each deletion is one quiet line in the panel's actions log, no Telegram, a count in the daily summary. (5) Tests on fixtures: superseded clean attempt deleted, node_modules-only tree clean, real dirt saved then deleted, working-guarded room kept, reviewer of an over room deleted, nothing in dry run."
---

# What was wrong

Rooms that were over stayed on the canvas and in the panel's count. The sweeper `room-superseded-close` ended them in three weak ways: the
superseded pass only marked the record (key revoked, room kept); every pass skipped a tree with uncommitted work, an untracked `node_modules`
included; the stale and pause passes listed what they would end while the dry-run switches stood at 1.

# What changed

- One door, `end_room` in `room-superseded-close`: read the tree (`treekeep.tree_reading`), save what a delete would lose (`rigcore.common.roomgc`),
  then the panel's `/api/dash/room {action: delete}` (stops the room, deletes the conversation, revokes the key; the branch stays), then
  `records.mark_abandoned`. The superseded, task-done, stale and unexplained-pause passes all end a room through it; `superseded.Kept` lets the
  door leave a room (work not saved, panel refused with `working`) without a card note saying it ended.
- Clean means: `git status --porcelain` lists only UNTRACKED paths that the hygiene junk list (`rigcore.git.HYGIENE_JUNK_DEFAULT`, the project's own
  lines included) calls generated (`treekeep.is_junk`, `real_changes`); a tracked file that looks like junk is work.
- Saved work: `work.patch` (`git diff HEAD --binary`) and the untracked files under `ROOM_BACKUP_DIR/<date>/<cid8>`; a broken worktree (HEAD
  unreadable or empty, or every tracked file missing) is a `tree.tar.gz` without `node_modules`. Pruned after `rooms.backup_keep_days`.
- Registry rows (`rigcore.common.settings`): `rooms.ended_grace_hours` (24), `rooms.stale_sweep_live`, `rooms.pause_sweep_live` (both on),
  `rooms.backup_keep_days` (30). `STALE_SWEEP_DRY_RUN`, `PAUSE_SWEEP_DRY_RUN` and `STALE_SWEEP_HOURS` are gone, `rig.conf` included.
- Quiet: the panel's delete writes `room delete <cid> -> 200 why=room-gc ...` (a rig timer's `why`, names of saved files only); the task-done
  and unexplained-close Telegram notices are gone; `rig-health-daily` counts the lines (`rooms.deleted`, the summary and a morning line when > 0).
- Rule in `docs/OPERATOR.md`: "Ended rooms are deleted, not just marked". Tests: `tests/test_ended_rooms_are_deleted_2026_10_26.py`.

# Not done

- Not shipped and not run live: the owner's go decides when 109 gets this.
- A superseded attempt whose task has a room working on it is refused by the panel (`working`) and tried again next pass.
