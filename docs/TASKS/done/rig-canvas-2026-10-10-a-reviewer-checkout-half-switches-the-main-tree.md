# A reviewer room's `git checkout` half-switches a project's main tree

## Why
Measured 2026-10-10 for vicus (the files that blocked rooms 46776e81 and 7d08653d):
- Reviewer room e6d996a3 (reviewing 46776e81) ran `git checkout task/vicus-vicus-prod-47-s3-cancel-hidd-46776e81`
  in the canonical vicus tree at 16:02 UTC on 2026-10-06 (its trail in oh-telegram `state.json` → `tool_bubbles`
  `rev:…:e6d996a3`: "19:02 Запустив: git checkout task/vicus-vicus-prod-47-s3-cancel-hidd-46776e81 2>&1").
- Index.vue and tariff-change.spec.ts have mtime 2026-10-06 16:02:13 UTC, uid 10001 (the canvas user), and blobs
  `23ef9934` / `6f7d2c8f` - exactly that branch's. `git diff --cached HEAD` equals `git diff HEAD <that branch>`
  (4 entries: the 2 files, a rename of the closed vicus-e2e-60 task file back out of `done/`, the deletion of
  `tests/Feature/VicusE2e60TwentyEightRedAfterYesterdaysWorkTest.php`).
- `.git/HEAD` was not touched (mtime 2026-10-04) and the HEAD reflog has no checkout entry: the index and files
  were switched, the HEAD move was refused (git-guard's `reference-transaction` runs after git has rewritten the
  tree). The first layer, `deny-git-writes.py`, lists `checkout` as a write but did not stop this command.

The merge gate now clears the two overlapping files itself (rigcore.merge.dirt, patch saved). The other two staged
entries stay: master's tree says the e2e-60 task is open again and its test is deleted, staged, waiting for any
`git add -A; git commit` that runs in the main tree.

## Acceptance
- Find why `deny-git-writes.py` let a reviewer room's `git checkout <branch>` run (no `hook_config` on reviewer
  rooms, cwd judged as a worktree, or a parse miss) and close it; a test with that exact command and cwd.
- A refused HEAD move leaves no switched index behind: either the first layer refuses every `checkout <branch>` /
  `switch` under the project roots, or the guard restores the index it lets git rewrite.
- vicus main tree: the two remaining staged entries are measured and returned to HEAD, with a saved patch.

## Status 2026-10-11
- Hook side was already closed by 9eb6cf0c (archive: «fix: git writes stay refused when the guard cannot judge; split…») (dispatcher refuses git when deny-git-writes cannot judge); the exact command
  and cwd are pinned in tests/test_a_reviewer_checkout_in_the_main_tree_is_refused.py.
- Root cause of the reviewer standing in the main tree: reviewer.start_reviewer took `home = task_home()` and, when empty or the
  main tree, passed `work_dir=""` plus `parent=cid` - `dispatch.start_conversation` then used the parent's directory or
  `canvas_working_dir` (/workspace/<project>). Now `rigcore.review.tree.ensure` makes `<CANON_ROOT>/.worktrees/rev-<id>/<leaf>`
  for such a reviewer, and `start_conversation` refuses any reviewer whose directory is not under `.worktrees/`.
- Open: vicus main tree still holds the 2 staged entries (renamed e2e-60 task file, deleted
  VicusE2e60...Test.php); to be returned to HEAD with a saved patch. Reviewer trees `rev-*` are not yet removed at room end.

## Closed 2026-10-11

Fixed by 9eb6cf0c (archive: «fix: git writes stay refused when the guard cannot judge; split…») (the dispatcher refuses a git command when deny-git-writes cannot judge) and 8b09c57d (archive: «fix: a reviewer gets its own tree when the task has none, never a…») + 0708b6ee (archive: «test: reviewer tree tests pin the script and the dispatch refusal») (devtools-stacks/rig-core/rigcore/review/tree.py ensure(): a reviewer gets <CANON_ROOT>/.worktrees/rev-<id>/<leaf>, start_conversation refuses a reviewer outside .worktrees/; tests/test_a_reviewer_checkout_in_the_main_tree_is_refused.py). Live check (read-only, 109): /mnt/mega/vicus has no staged entries (the cached diff is empty; status shows only the untracked file-url-probe.cjs, libs/, test.php), so the two staged entries named in the task are gone, and no .worktrees/rev-* tree is left behind.
