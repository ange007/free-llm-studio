---
id: rig-bridge-2026-09-30-a-released-worktree-comes-back-as-an-empty-git-init
project: free-llm
source: operator
severity: important
evidence:
  - "Rooms 8d7a5ef7 (vicus-prod-47) and 55e3c847 (pie-js-25): /opt/data/cloud/mega/Domains/.worktrees/<cid>/<project>
    holds a bare skeleton .git directory (HEAD 23 bytes = ref to master), owned by uid 10001 (canvas), created
    2026-09-30 11:37 and 08:01, with no files (55e3c847 has only node_modules). `git worktree list` in the
    canonical repos no longer knows either path; the room branches still exist."
  - "Review round 5 of 8d7a5ef7 (11:37-11:46) was read in that empty tree and returned the blocker 'Current
    branch is master, expected task/vicus-vicus-prod-47-no-checkout-decbf9ea'; the test run was DENIED on the
    same path. goal-watch logged 'components/pie-js стоїть на master, а не на task/...-fbaa45d6 - не комітю'
    for another released room."
  - "So something run by the canvas (reviewer room or a room resumed after release) got the released path as
    its workdir, created the directory and ran `git init` there."
acceptance: "(1) find the caller that creates/inits a git repo in a released worktree path (review dispatch
  workdir, resume after release, preview, or goal-watch) and make it refuse: a missing worktree is recreated
  only with `git worktree add` on the room's own branch, or the action fails loudly with one notice; never
  `git init`; (2) a reviewer of a released room reads the branch through git (merge-base diff) or a fresh
  worktree on that branch, never an empty path; (3) a sweep lists and removes skeleton .git dirs under
  .worktrees/ that no canonical repo knows (dry-run first, report to the operator); (4) tests: released path
  + review dispatch -> worktree re-added on the branch or a clear failure, no `git init`."
generated_by: operator
proposed_on: 2026-09-30
---

# A released worktree comes back as an empty `git init`

After a room is finished and its worktree is released, the same path reappears as an empty repository on
`master`. Everything that later runs there (a review round, a test run, goal-watch's commit) sees the wrong
branch or nothing at all, and reports it as the room's fault.

## Outcome

Proven caller (2026-09-30). Not a rig command and not an agent's terminal: the agent server itself.
`openhands/agent_server/event_service.py` (1.49.3, in the `agent-canvas` container) `EventService.start`
runs `working_dir.mkdir(parents=True, exist_ok=True)` and then `_ensure_workspace_is_git_repo`, which
runs `git init` when the directory is not a repository. Any conversation started or resumed with a
released room's path as its workdir gets a bare `master` repository there.

Evidence:
- goal-watch journal on 109: `11:37:21 рев'ю: 2b405183 читає гілку task/vicus-vicus-prod-47-no-checkout-decbf9ea`
  (`start_reviewer` -> `start_conversation(work_dir=task_home(...))`, the released path). The skeleton
  under `.worktrees/8d7a5ef7-.../vicus` on 105: cid dir created 11:37:17.05, `.git/{branches,hooks,info,
  description,config,refs,HEAD,objects}` 11:37:17.21-.43, HEAD `ref: refs/heads/master` (23 bytes), uid
  10001. At 11:33:49 the bridge's own `git -C <path> branch --show-current` still answered `fatal: cannot
  change to ...: No such file or directory` (canvas bash_events), i.e. the path did not exist until the
  reviewer conversation was created.
- The same code explains the other room: 55e3c847/pie-js skeleton born 08:01:57, in the burst where 17
  conversation `meta.json` files were rewritten (a canvas start reloading stored conversations).
- No `git init`/`git clone`/`mkdir` from any agent or bridge command exists in the canvas `bash_events`
  or in the surviving conversation events for those minutes.

Fix:
- `rigcore.git.ensure_task_tree` (+ `restore_tree_script`): before a reviewer is started the room's tree
  is checked; a healthy one is left alone, a path that is gone or holds only a proven `git init` skeleton
  is re-added with `git worktree add <path> <room branch>`; anything else (a file, a commit, a ref, a
  missing branch) is refused untouched. `review.reviewer.start_reviewer` then starts nothing and says the
  refusal once per reason (`tree_refused` on the room's record).
- `rigcore.dispatch.start_conversation` refuses (`tree_missing`) a workdir or parent workdir that is a
  released `.worktrees/<id>/<leaf>` with no `.git` link, before the canvas is asked.
- `canvas-workspace/deny-git-writes.py`: `git init` is judged by where it runs (event `working_dir`, `cd`,
  `-C`, explicit path) and refused under /workspace, /projects, /opt/data; scratch repositories under
  /tmp stay allowed.
- `host-scripts/rig-tree-skeletons`: dry run by default; lists skeleton `.git` directories under
  `.worktrees/` that no canonical repository's `git worktree list` knows and that hold no object, ref,
  index or other file; `--apply` removes exactly those. Dry run on the app host found 43 (not 2).

Not fixed here: a canvas restart re-inits every released tree again -
`rig-canvas-2026-09-30-every-canvas-restart-re-inits-every-released-room-tree` (proposed).

Tests (tier 1 on 109, `rig-test-env 1 --slot worktree-init --load`): PASS, 1532 collected, none failed;
40 of them are new: `tests/test_released_worktree_is_not_reinitialised.py` (released path + review
dispatch -> tree re-added on the branch, or one notice and nothing started; `start_conversation` refuses),
`tests/test_deny_git_init_under_workspace_hook.py`, `tests/test_rig_tree_skeletons.py`.
