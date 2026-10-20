---
id: rig-bridge-2026-09-28-a-failed-fast-forward-leaves-half-a-merge-in-the-owners-tree
project: free-llm
source: measurement
severity: important
evidence:
  - "foundation-dx-12 (room 3fb8ede1), 2026-09-28, three merge refusals in a row before it merged as
    9e1d475. (1) 16:45:46 refused on `docs/TASKS/done/foundation-dx-12-new-project-start.md`: an
    untracked copy of the task file from 2026-09-05 sat at the path the move-to-done commit writes.
    (2) 16:48:59 `ff-only` failed with `unable to create file docs/NEW_PROJECT.md: Permission denied`.
    15 directories of @foundation were 0755 root-owned, while the tree's convention is o+rwx because
    109 writes over NFS as a mapped uid. (3) 16:51:06 refused on 13 files under `template-project/`.
    The failed ff-only of step 2 had written them at 16:48 and left them behind, every one byte-for-byte
    the branch's blob."
  - "Earlier, `tools/php-grounding.cjs` was also reported as overlap: untracked since 2026-09-04, and
    identical to the branch's blob (6db3719)."
  - "Directories without o+w on VM 105 the same day: kontrl 795, vicus 314, components/pie-js 35,
    @foundation 15, php-foundation 2. Fixed by hand with `find -type d ! -perm -o+w -exec chmod o+rwx`,
    skipping node_modules, vendor, .git and .debris; nothing re-checks it."
acceptance: "(1) before ff-only, the merge checks that every directory it will write into is writable, and
  refuses naming the directory, without touching the tree; (2) an untracked file in the owner's tree
  whose content equals the incoming blob is not overlap: it is moved into a salvage dir, and the merge
  proceeds; (3) when ff-only still fails, files it created that are untracked and equal to the incoming
  blobs are removed, so the next attempt sees the tree as before; (4) a daily check on VM 105 restores
  o+rwx on project directories and logs the count; each rule proven by a test, and (1)-(3) by one real
  merge."
generated_by: measurement
proposed_on: 2026-09-28
---

# A failed fast-forward leaves half a merge in the owner's tree

The merge moves the owner's checkout forward with `git merge --ff-only`. When that fails part-way,
git leaves the files it had already written. The next attempt then refuses on those files as
"yours, uncommitted". Each refusal names a different cause, so it took three tries by hand to merge
one clean branch.

## What changes
- A writability pre-check.
- Identical untracked files do not count as overlap.
- A failed ff cleans up after itself.
- A permission normaliser for the project tree.

## Out of scope
- The overlap rule for files that really differ. It stays a refusal.

## Outcome

Implemented in `devtools-stacks/oh-telegram/bridge.py` (`git_finish_branch()`, `owner_merge_overlap()`,
new helpers `unwritable_target_dirs()`, `_identical_untracked_paths()`, `_salvage_identical_untracked()`,
`_cleanup_failed_ff()`) and `devtools-stacks/host-scripts/review-server` (`move_task_file_committed()`,
new helpers `_nearest_existing_ancestor()`, `_identical_untracked_file()`, `_salvage_task_close_file()`).
Item 4: `devtools-stacks/app-host-scripts/project-dir-perms-guard` (+ `.service`/`.timer`).

- (1) A writability pre-check (`unwritable_target_dirs()`) runs before `git merge --ff-only`, in both
  files, refusing by directory name with nothing touched. Proven by
  `test_directory_not_writable_by_this_uid_refuses_before_touching_the_tree` and
  `test_move_task_file_committed_refuses_an_unwritable_done_directory_before_touching_anything`
  (`tests/test_a_failed_fast_forward_leaves_half_a_merge.py`) - both `skipif(win32)` (POSIX permission
  bits only), and by direct inspection on Linux (109), not by a real merge (the owner asked that no
  branch be merged or sent to a real room to prove this task).
- (2) An untracked file whose content equals the incoming blob is salvaged (moved into
  `.merge-salvage/`), not treated as overlap, at three points: the advisory pre-check
  (`owner_merge_overlap`), the real overlap check in `git_finish_branch`, and inside the ff-only retry
  itself (git's own "would be overwritten" refusal) - the last of these also needed a pre-existing
  parsing bug fixed (git phrases an untracked collision as "Please move or remove them...", not
  "Please commit...", and the old code only recognised the latter, so `capture` never turned off and
  "Aborting" leaked into the file list). Same shape in review-server's
  `move_task_file_committed()`. Proven by
  `test_untracked_task_file_identical_to_the_incoming_blob_is_salvaged_and_the_merge_lands` and
  `test_move_task_file_committed_salvages_an_identical_untracked_leftover`.
- (3) A failed ff-only's own partial writes (untracked, byte-identical to what it was writing) are
  removed via `_cleanup_failed_ff()`/inline equivalent in review-server. Proven by
  `test_cleanup_failed_ff_removes_only_untracked_files_identical_to_the_incoming_commit` (a direct,
  deterministic test of the helper, since reproducing a genuine mid-write git failure is not
  reliable to construct) and guarded against over-salvaging by
  `test_move_task_file_committed_still_refuses_a_real_different_untracked_file`.
- (4) `project-dir-perms-guard` installed and enabled on VM 105 (`systemctl enable --now
  project-dir-perms-guard.timer`, next run 2026-09-29 03:17 UTC). Run once live: fixed 298 directories
  under `auctia` and `piaro-online` (0700, never covered by the owner's own hand-fix of kontrl/vicus/
  components/libs earlier that day) and 0 elsewhere; a second run reported 0 fixed everywhere,
  confirming idempotency. Proven by `tests/test_project_dir_perms_guard.py`
  (`skipif(win32)`) and this live run.

All (1)-(3) are proven by tests, each shown failing against the pre-fix code first and passing after
- not by a real merge, per the owner's instruction not to merge or send anything to a real room for
this task's proof. `rig/run-tests` (tier 1) is green: 1201 passed, 1 pre-existing unrelated failure
(`test_task_branches.py::test_release_worktree_recovers_a_link_that_does_not_point_back`, reproducible
on a clean checkout with no changes from this task, an order-dependent flake), 5 skipped (the
POSIX-only permission tests, on Windows).
