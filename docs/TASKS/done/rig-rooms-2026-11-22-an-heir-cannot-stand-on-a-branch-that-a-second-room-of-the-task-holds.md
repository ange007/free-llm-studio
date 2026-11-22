---
id: rig-rooms-2026-11-22-an-heir-cannot-stand-on-a-branch-that-a-second-room-of-the-task-holds
project: free-llm-studio
status: done
resolved_on: 2026-11-22
outcome: "The hand-over asks git (`worktree list --porcelain`) BEFORE it creates an heir whether a tree that is not the predecessor's own holds the branch (`handover.other_holder`, `_held_by_another_room`): then no heir is created, one journal line names the holder, and the failure is written on the BRANCH (`handover_hold.BRANCH_HELD`, a RETRY_SECONDS delay for every predecessor on it, not a hold). When only the predecessor's own tree holds the branch, the existing order stands (heir created and confirmed, predecessor stopped, its tree released and verified, heir checks out the branch). `handover_hold` keeps its memory per branch too (`<snapshots>/handover-branches.json`, `ready`/`failed`/`cleared` take `shared`), so failures of every predecessor on a branch count together: one task makes at most HOLD_AFTER dead heirs. Origin of the second room (the proposal's inferred one, now found): `git.restore_tree_script` re-added a released tree with `git worktree add -f -f`, which skips git's own already-used-by-worktree check, so a stale-paused room whose tree the dispatcher had released for the task's next room (`continue_task_branch`, the owner's stale-paused rule) was put back on the same branch when resumed (`may_resume` -> `room_tree_ready` -> `ensure_task_tree`). The restore now refuses a branch another tree holds (`RIG_TREE:refused:branch <b> is held by another tree`), so the old room is not resumed while its replacement stands; no change to dispatcher/eligibility.py or common/cooloff.py. Tests: tests/test_an_heir_stands_on_the_branch_2026_11_22.py (11)."
source: measurement
severity: medium
priority: P2
estimate_h: 5
depends_on: []
files:
  - devtools-stacks/rig-core/rigcore/handover.py
  - devtools-stacks/rig-core/rigcore/common/handover_hold.py
  - devtools-stacks/rig-core/rigcore/dispatcher/eligibility.py
evidence:
  - "2026-11-21 UTC: task `pie-js-87-...-s2-mode-row-scroll-sync-and-e2e-s4-mode-row-start-fade-e2e` had 6 rooms. Three of them (a03a0ba6 from 11-20, 385a5e38 dispatched 00:08:19, c14f7ea6 created 01:10, origin not recorded) were live on ONE branch, `task/components-pie-js-pie-js-87-in-the-narrow-layo-a03a0ba6`, up to 847-933 actions each. The other four (9aa7f3db 07:24, a712531a 13:11, 0db5ab67 13:34, 816ad3f9 20:34) are heirs the hand-over opened and deleted within minutes."
  - "Every heir died at `handover.py:1440-1442` (`<heir> stayed on openhands/<heir> instead of task/...: handover cancelled`, then `_drop_heir` and `_put_back`). The git words, kept in `handover_fails[].why` of a03a0ba6: `fatal: 'task/components-pie-js-pie-js-87-in-the-narrow-layo-a03a0ba6' is already used by worktree at ...` - another room of the task held the branch's worktree. c14f7ea6 also logged `handover_create_failed ... no id` several times (from 12:13)."
  - "`common/handover_hold.py` (`RETRY_SECONDS`, `HOLD_AFTER = 2`) keeps its memory in the PREDECESSOR's record and holds after 2 equal failures, so two predecessors on one branch give 2 x 2 = 4 deleted heirs (c14f7ea6: 9aa7f3db, 0db5ab67; a03a0ba6: a712531a, 816ad3f9). The failure is a property of the branch, not of the predecessor."
  - "How the second room came: at 00:02-00:08 the dispatcher listed a03a0ba6 as `paused rooms not holding their project (... no agent step for 360 min)` and then as a `dead room not holding its project`, logged `lane of ...: code - first attempt on the code lane` and dispatched 385a5e38 on the same branch; a03a0ba6 was running again later (847 actions at 20:48). This is inferred from the journal; the resume itself was not found."
  - "A smaller case of the same mechanism: efi-perf-full-validate-per-keystroke-s1 f6b22132 (00:29), an heir of ff1a370f, deleted with no actions after acb14d3a (00:14) had already merged the task."
acceptance: "(1) Before an heir is created the hand-over checks that no OTHER live or paused room of the same task holds the branch's worktree (git worktree list) and, if one does, records the failure on the branch (not the predecessor) and opens nothing. (2) The dispatcher does not open a room on a branch that a paused or dead-listed room of the same task still holds. (3) A test with two predecessors on one branch: 0 heirs are created after the first `already used by worktree`. (4) Measured with `rig/rig-split-report --days 3 --date <ship day>`: no task has more than 2 rooms in a day (2026-11-21: `rooms_per_task_max` 6), and `extra_rooms` of the `deeper` class falls after the date."
generated_by: agent (rig room investigation 2026-11-22)
proposed_on: 2026-11-22
---

# An heir cannot stand on a branch that a second room of the task holds

The hand-over creates the heir first and puts it on the predecessor's branch afterwards. When a second room of the same task holds that branch, git refuses the checkout, the heir is
deleted, and the next pass (or the next predecessor) tries again. The hold added on 2026-10-04 counts failures per predecessor, so a task with several rooms on a branch still burns
one pair of heirs per predecessor. The cheap fix is a check before the heir exists, keyed by the branch.
