---
id: rig-repo-2026-09-27-reset-task-branch-fails-on-a-stale-worktree
project: free-llm
source: measurement
severity: moderate
evidence:
  - "The test agent building tests/test_task_branches.py found that every existing
    reset_task_branch() test explicitly tore the fixture worktree down first
    (`git worktree remove --force`) before calling it, with a comment admitting the function's own
    docstring assumption ('the previous attempt's own room and tree are already gone') was never
    actually proven false."
  - "git refuses `branch -f <branch> <base>` outright - 'fatal: cannot force update the branch
    ... checked out at ...' - the instant any worktree still has that branch checked out, torn down
    or not. reset_task_branch() (review-server) called `git branch -f` directly with no check at all
    beforehand."
  - "A stale worktree is a real, reachable state: a room whose teardown never ran
    git_finish_branch() (a crash, an abandoned room, room-outcome-audit giving up mid-way), or a
    worktree a person left mounted by hand - none of these unregister the worktree from git's own
    list on their own."
acceptance: "reset_task_branch() succeeds when a stale worktree still holds the task's branch: a clean
  stale worktree is released and the reset proceeds; a dirty one (uncommitted changes) is archived to a
  tar.gz beside it before being released, and the note names the archive; proven on a scratch repo, not
  the live tree."
generated_by: measurement
proposed_on: 2026-09-27
---

# reset_task_branch fails when a stale worktree still holds the branch

`reset_task_branch()`'s own "з нуля" flow tags the old head, then force-resets the branch to the
project's base - but skipped straight to `git branch -f` with no thought for whether some worktree,
live or abandoned, still had that branch checked out. Git refuses the force-update outright in that
case, and the owner's explicit "start this task over" action would fail with a raw git error instead of
either succeeding or explaining why not.

## What changed

`devtools-stacks/host-scripts/review-server`, three new helpers ahead of `reset_task_branch()`:

- `_worktree_holding_branch(root, branch)` - `git worktree list --porcelain`, the same source
  `worktree_branch()` already reads a few hundred lines up, matched against `refs/heads/<branch>`.
- `_worktree_is_dirty(path)` - `git status --porcelain`; unreadable is treated as dirty (the safer
  reading - never silently drop something that might hold work).
- `_salvage_worktree(path, branch)` - `tar -czf` beside the worktree, named by branch and a timestamp
  so a second reset the same day cannot overwrite an earlier salvage; returns "" on any failure, which
  the caller treats as "do not proceed" rather than "proceed anyway".
- `_release_worktree(root, path)` - `git worktree remove --force`, falling back to `git worktree prune`
  for a registration whose directory is already gone from disk.

`reset_task_branch()` itself: after tagging the old head and before `git branch -f`, checks whether any
worktree still holds the branch; if it is dirty, salvages it first and refuses to proceed (leaving the
tag but not the worktree or the branch touched) if the archive could not be made; releases the worktree
either way; only then resets the branch. The success note names the archive path when one was made.

## Tests

`tests/test_task_branches.py`, two new cases against a real scratch git repository (no mock, the same
convention every other test in this file already uses):

- `test_reset_task_branch_releases_a_stale_clean_worktree_still_holding_the_branch` - the worktree is
  never torn down before the call (the one thing every prior test in this file did); asserts the reset
  still succeeds and the stale registration is gone afterward.
- `test_reset_task_branch_salvages_a_dirty_stale_worktree_before_releasing_it` - an uncommitted change
  sits in the stale worktree; asserts the note names a `.tar.gz`, the archive exists, and `tar -tzf`
  shows the dirty file inside it.

## Outcome (2026-09-27)

Acceptance met: `pytest tests/test_task_branches.py` - 8/8 pass (6 pre-existing + 2 new). Full suite
unaffected: tier-1 786/786 (excluding the pre-existing, unrelated `test_hygiene.py` gap -
`rig-repo-2026-09-27-test-hygiene-finds-nothing-on-a-windows-checkout.md`), tier-2 18/18, tier-3 15/15 +
1 skip. Deployed to 109 as part of the same `review-server` install as the other two `review-server`
changes this session made (parity `e3bd9e14…` -> `ad6941ed…`; see
`docs/TASKS/done/rig-repo-2026-09-27-rig-code-falls-back-to-this-rigs-addresses.md` for the full
deployment record) - `reset_task_branch()`'s own new behaviour was not separately exercised against a
real stale worktree on the live tree (real rooms: no fix/merge/delete there), only against the scratch
repo the tests above use.
