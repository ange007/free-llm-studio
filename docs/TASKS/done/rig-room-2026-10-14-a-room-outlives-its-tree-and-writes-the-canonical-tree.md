---
id: rig-room-2026-10-14-a-room-outlives-its-tree-and-writes-the-canonical-tree
project: free-llm
source: measurement
severity: critical
status: done
resolved_on: 2026-10-14
outcome: "one predicate (rigcore.gate.tree.room_may_run) on every resume path; every tree removal stops the room first; a hook that cannot start or a gone working_dir stops a running room with one urgent notice; a staged canonical index holds the project and raises an urgent notice"
evidence:
  - "2026-10-14 04:16:43: the auto-merge of room d6eb44ce's branch removed its tree (bridge log `merge: kontrl: <tree removed by the app host>: removed: .../.worktrees/d6eb44ce-.../kontrl`) and did not stop the conversation; 04:19:11 the bridge logged the supervision as lifted (`merged`)."
  - "Three resumes followed. 05:20:12 room-outcome-audit `resumed d6eb44ce ..., attempt 1 of 3` (at 04:04 the same tool had got a 409 `already done on the base branch`: the guard exempts a merged room, so it was not on every path); 05:49:42 rig-autodispatch `transient error: d6eb44ce resumed ahead of any new room`; canvas-lane-follow also auto-resumes. The merged room held one of the 3 lanes."
  - "With working_dir gone every canvas hook failed to spawn (`Hook command not found: [Errno 2] No such file or directory: '/workspace/.worktrees/...'`, `blocked: false`): hooks-dispatch, deny-canonical-tree-writes, deny-git-writes and record-dirt never ran - the hooks failed OPEN."
  - "The room fell back to the canonical tree /workspace/kontrl and ran `git checkout task/...`. git-guard refuses at reference-transaction, after the files and index had switched: the canonical tree was left half-switched with stale files staged."
  - "rig-autodispatch (around lines 934, 1614, 1714) read docs/TASKS from that working tree: done tasks looked open, each got a 409, and the whole project was backed off for 4 h."
  - "shared-checkout-write-watch sent an urgent notice at 05:50 but is report-only and suppresses repeats; nothing held the project."
  - "The same on libs/@foundation, 2026-10-12, room 7bdf6009 (goal-watch: `room retired: its own tree ... is gone`)."
acceptance: "(1) a merged/closed/retired room, or one whose tree is gone, is refused by may_resume, resume_or_push, the stall revive and the panel's run/continue/admit, whichever caller (rig-autodispatch, room-outcome-audit, canvas-lane-follow, goal-watch, the bridge); a person's own resume skips the card reading, never the tree. (2) merge teardown (both merge paths), empty-branch drop, handover release, the panel's release and leak sweep, room delete, rig-worktree-gc and room-outcome-audit's delete stop the room and read the stop back BEFORE the tree goes. (3) a running room whose HookExecutionEvent says a hook command was not found / could not start, or whose working_dir does not exist, is stopped at once with one urgent notice naming the room; it is marked so nothing automatic wakes it. (4) a canonical index that differs from HEAD gives one urgent notice naming the last room seen writing there, and rig-autodispatch asks the same question every pass and holds the project (code canon_dirty) while the answer is yes; an unstaged edit or untracked task is read; the tree is never reset."
---

# What was wrong

A room's conversation outlived its tree. Nothing stopped it before the tree was removed, every resume path had its own
(partial) guard, hooks that could not start counted as a pass, the dispatcher believed the working tree over the base
commit, and the watcher that saw the damage could only say so.

# What changed (universal: no project, provider or model names)

- `rigcore.common.places.ended_reason` reads "this room is over" (merged, closed, retired) from the goal record or the
  canvas tags: one reading.
- `rigcore.gate.tree.room_may_run` is the one predicate. The bridge side is `room_tree_ready` (card open, tree repaired from
  its branch or refused; never rebuilt for a merged room). The panel side reads the working directory on its own disk. It is
  reached by `admission.may_resume` through `common.hooks.room_gate` (admission sits below gate), so `resume_or_push`, `inject`,
  goal-watch's redrive and queue, the fix rounds and Telegram's resume all ask it; review-server's `admit_existing_room`
  asks it first, which covers the three host scripts that POST `run`/`continue`/`admit`; the stall revive asks it.
  `stale.transient_waiting` no longer waits for a merged room.
- `canvas.stop_before_removal` (stop, then read back until the room leaves `running`) is called before every removal:
  `git.tree_teardown`, `git.drop_empty_branch`, `handover.release_task_worktree`, both merge cleanups
  (`merge.finish`, `merge.conflicts`); the panel's `_release_worktree`, leak sweep and room delete
  (`stop_room_before_removal`, sharing `interrupt_room` with the stop action); `rig-worktree-gc`; `room-outcome-audit`'s
  deletes.
- `gate.tree.fail_closed`: the bridge reads `HookExecutionEvent` with the events it already fetched; a hook that could not
  start (not a refusal) or a working_dir that no longer exists stops the running room once, marks it like an operator stop, and
  says so urgently in its topic and in the rig's.
- Task files are read from the working tree (new tasks and owner edits arrive uncommitted); the base-commit reading was dropped.
- `shared-checkout-write-watch` asks `git diff --cached --quiet HEAD` in every project's canonical tree; a difference gives
  one urgent notice naming the last room seen writing there; `rig-autodispatch` asks the same question each pass
  (`canon_dirty_hold`, code `canon_dirty`, exit 1 only) and holds the project for that pass.

# Not done

- The watcher timer stays at 15 min; a faster cadence is a one-line unit change if wanted.
- A person's own panel resume of a room whose tree is gone is refused (the panel cannot repair a tree; the bridge's
  resume can).
