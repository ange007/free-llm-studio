---
id: rig-review-2026-10-11-a-review-reads-the-branch-or-it-is-not-a-round
project: free-llm
source: measurement
severity: critical
depends_on: []
evidence:
  - "docs/research/2026-10-11-why-rooms-do-not-merge.md section 1 and P1. 27 task rooms 10-03..10-11, 3 merged. In 6 rooms the review never read the branch."
  - "rig-worktree-gc removed the trees of 96 finished-but-unmerged rooms 304 times in 30 h; reviewers of 7ea86e9c and 1cf5077c started
    in a tree the GC then removed ('not a git repository') and answered diagnosis. The only approved room (4301e134) cannot merge: its
    preview was refused 'no tree'."
  - "pie-js-25 branches: 891-948 KB of regenerated examples/*.js against 4-8 KB of real change; review/static.py cuts at 200,000 chars,
    so the static reviewer saw only bundles and answered diagnosis with no findings - no fix round, no retry, read as a rejection.
    gate.hygiene.path_is_generated already classifies every one of those files."
acceptance: "(1) A tree a review, preview or merge still needs is git-worktree-locked and rig-worktree-gc removes no unmerged room's
  tree (journal: zero salvage-remove lines for unmerged branches over 24 h); (2) a reviewer that cannot stand on the branch, and a
  diagnosis with no findings, are void rounds retried on another model, never counted as a verdict; (3) the review diff (static and
  agent) excludes paths path_is_generated classifies, and a diff still over the cut falls back to the agent reviewer. Tests for each;
  measured over the next 24 h: zero-finding diagnosis rounds and 'not a git repository' reviewer starts both 0."
generated_by: operator
---

# A review reads the branch, or it is not a round

See P1 in `docs/research/2026-10-11-why-rooms-do-not-merge.md` for the exact functions (rig-worktree-gc, review/reviewer.py retire_reviewer, merge/finish.py,
review/brief.py, review/static.py _branch_diff_and_files).

## Done 2026-10-11

What changed:
- Locks. `rigcore.git.lock_tree_script` / `unlock_tree_script` (reason `rig: <holder>`); `ensure_task_tree(..., lock=)` and
  `restore_tree_script(..., lock=)` lock the tree a review starts in (`reviewer.start_reviewer`, holder "review of <cid8>, branch
  unmerged"); `review.tree.ensure` locks the reviewer's own `rev-<id>` tree and `retire_reviewer` releases it (`review.tree.release`).
  The task's tree stays locked until the branch merges or is abandoned: `merge/finish.py` and `merge/conflicts.py` cleanup,
  `git.drop_empty_branch`, `handover.release_task_worktree` and review-server `_release_worktree` lift the rig's own lock (`rig: ...`)
  first and leave any other lock. `rig-worktree-gc`, `safe_prune_command` and `sk-worktree` already skipped locked trees (verified
  by tests); `worktree add -f -f` so a locked registration whose directory vanished can be re-added.
- Void rounds. `land_review_round`: a `diagnosis` with no finding (what a reviewer that cannot stand on the branch says) is
  `VERDICT_NONE`: not counted, retried once on another model by the existing `retry_void_round`, a second void stops.
- Generated files. `review.static._branch_diff_and_files` leaves out what `gate.hygiene.path_is_generated` classifies (plus the base's
  `.freellm/readignore`) and reports `generated` and `cut` through `info`; `build_review_bundle` names the regenerated files and is
  over the cap (so the agent reviewer takes the round) when the remaining diff is still cut. `review.brief.build(generated=)` gives
  the agent a diff line with `:(exclude,literal)` pathspecs (or names the files when there are many).

Tests: `tests/test_review_reads_the_branch.py`.

Measure over 24 h: `rig-worktree-gc` journal has no salvage-remove or remove-registration line for an unmerged room's branch; goal
records have no `review_rounds_history` entry with `verdict=diagnosis` and no findings; reviewer rooms whose first terminal
observation contains "not a git repository" = 0; preview "refused DENIED: no tree" = 0.
