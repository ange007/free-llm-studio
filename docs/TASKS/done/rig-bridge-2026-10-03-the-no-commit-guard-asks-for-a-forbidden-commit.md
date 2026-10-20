---
id: rig-bridge-2026-10-03-the-no-commit-guard-asks-for-a-forbidden-commit
project: free-llm
source: independent-review
severity: important
depends_on: []
evidence:
  - "commit_progress_recover (bridge.py:3588-3652) counts a room's calls. While branch_is_empty
    (rigcore/git.py:818) holds, it sends 'Commit what you have now' at 50 calls (i18n.py:231-235),
    condenses and repeats at 100, and stops the room at 150 (NO_COMMIT_RUNG1..3, config.py:217-219)."
  - "The room cannot commit. deny-git-writes.py refuses commit, add and similar (canvas-workspace/
    deny-git-writes.py:48-52), git-guard.py refuses ref updates, and the skill says commits are forbidden
    (01-workspace.md.tmpl:262). The bridge commits only at an ending or a hand-over (goal-watch.py:212,
    440; rigcore/handover.py:556). So a working room with a dirty tree and no ending yet always has an
    empty branch."
  - "Live 109 state.json commit_guard, read 2026-10-03: 80 rooms tracked. 10 were stopped at rung 3
    (af4b7d15 151 calls, 566f9185 334, 3420c6ab 192, cef83df6 192, 69f6fdf6 602, de9f914d 256,
    dc8598cc 244, 6f0a390a 548, 0877cd56 211, 94b176d9 366), 2 reached rung 2 and 1 rung 1. de9f914d and
    dc8598cc are the paused rooms rig-stale-holds reports as about 68 h old."
acceptance: "(1) The guard counts a dirty worktree, by tree_dirty(cid), as progress, and its nudge
  text never asks the room to commit; (2) the bridge checkpoint-commits a dirty room tree at most once per
  goal-watch pass while the room runs, through git_commit_task with a `wip:` title, so the branch is never
  empty once a file changed; (3) unit tests cover a dirty-tree room past 150 calls (not stopped) and a
  clean-tree room past 150 calls (stopped); (4) over 7 days live, no room with a non-empty diff is
  stopped by the guard. Proven by the tests and the commit_guard entries in state.json."
generated_by: independent-review
proposed_on: 2026-10-03
---

# The no-commit guard asks for a commit the room cannot make

## Why

The guard was meant to catch rooms that read forever and never change anything. But it measures "no commit on the branch", and only the bridge can commit, and only at the end. So it fires on rooms that are working. It tells them to do something a hook refuses, which wastes steps on a refusal, and then it stops them.

Bridge checkpoint commits also give s1 (`round_regression_check`) and hand-overs real points to return to.

## Stages

- **s1: progress means changed files.**
  - Before acting, `commit_progress_recover` asks `tree_dirty(cid, projects)`. Any changed source file clears the guard, exactly as a commit does today.
  - Rewrite the rung-1 and rung-2 texts to "you have made no change to the files yet. Make the smallest change you can justify, or report blocked".
  - Add unit tests.
- **s2: bridge checkpoints.**
  - goal-watch's running-room pass commits a dirty tree of a running room with `git_commit_task(..., title="wip: <task>")` at most once per pass, and only when the last checkpoint is at least 10 minutes old.
  - The merge squashes nothing; `wip:` commits are history.
  - s1 snapshots and the hand-over's checkpoint ref start using these commits.

## Out of scope

- Showing the guard's rung on the panel: the existing `rig-canvas-2026-09-16-forward-the-no-commit-ladder-to-the-panel`.


## Outcome

Proven cause: `commit_progress_recover` used `branch_is_empty` as "no progress". A room cannot commit
(deny-git-writes, git-guard) and the bridge commits only at an ending or hand-over, so a working room with a dirty
tree always had an empty branch. On the pre-fix code the test with a dirty tree at 160 calls is stopped (rung 3) and
rung 1 tells the room "Commit what you have now".

Fix:
- `rigcore.git.room_progress(cid, projects)`: True when the branch holds a commit OR the room's own tree has a changed
  file (`tree_dirty`, junk not counted); False only when both are known and empty; None (unreadable) means "try
  again next time", never "no progress". `commit_progress_recover` clears the guard on True.
- The rung texts (`commit_guard_rung1/2`, their operator lines and the stop line, English and Ukrainian) now say "you
  have not changed any file; make the smallest change you can justify or report blocked", and say the bridge saves
  the files. No text asks for a commit.
- `rigcore.git.checkpoint_commit(cid)` (config `CHECKPOINT_SECONDS`, default 600): goal-watch's running-room pass
  commits a dirty tree of a running task-branch room as `wip: <task>` through `git_commit_task` (key scan and
  not-on-its-branch refusal unchanged), at most once per interval; an attempt that was refused is stamped too, so it
  is not retried every pass. Reviewers and non-`task/` branches are never touched.

Tests: `tests/test_the_no_commit_guard_counts_changed_files.py` (9 tests: dirty past 150 calls not stopped, clean
past 150 stopped, unreadable tree not "no progress", commits still clear the guard, nudge text without a commit
request in both languages, checkpoint once per interval / renewed after it / not for clean, reviewer or master
branch / refusal not retried). 7 of them fail on the old code, all pass on the new (LXC 109).

Not yet proven: acceptance (4), "over 7 days live no room with a non-empty diff is stopped by the guard", needs the
install; read it from `state.json` `commit_guard` (rung 3 entries) against the rooms' diffs.
