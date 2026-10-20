---
id: rig-review-2026-10-04-a-fix-round-is-sent-into-a-broken-worktree
project: free-llm
source: measurement
severity: high
evidence:
  - "agent-canvas 2026-10-04: 030c6e08's tree has its own `.git` directory (branch master, no commits, 5 dirty files); 262ab040's `.git` file points to `/mnt/mega/components/pie-js/.git/worktrees/pie-js3` -> `not a git repository`; 000fce89 and d26bb8f8 have a directory with no repository; `git worktree list` shows the poster-gen trees as `prunable`."
  - "poster-gen head stayed 547c578 from 2026-10-03 22:47 to now across rooms 030c6e08, f7e20eed, d994f9b3, 51a2492b (2245 calls on 030c6e08). validate excerpt: `REFUSED demo/ajax.php: no such file in the tree 030c6e08-...`, which the round-3 reviewer counted as a major."
  - "000fce89 events 07:31:19-07:32:32: 29 goal-audit redrives, each answered `submit_task_outcome_v2 blocked` («tests/Feature/Panel/TariffCheckoutContractTest.php does not exist»)."
  - "bridge log: `правки: f63860d6: власне дерево кімнати - '.git' не файл або rev-parse не відповів - пропускаю` x4; `review/sweeps.py:122-125` skips an unhealthy tree instead of repairing it."
acceptance: "Before delivering a fix round, pushing a goal or sending a goal-audit redrive, the bridge checks the room's tree (`.git` is a gitfile that resolves inside the canvas, HEAD equals the branch). A broken tree is rebuilt with `ensure_task_tree` from the branch head, or the room is stopped with a card reason; redrives stop after 2 identical `blocked` answers when the tree is missing. The stale-changes sweep repairs the tree of f63860d6-like rooms instead of skipping them. After the fix, a room's validate line never names `no such file in the tree` for a file the branch contains."
generated_by: rig-triage
proposed_on: 2026-10-04
---

# A fix round is sent into a broken worktree

The rig has `worktree_healthy` and uses it only to skip. A live room with a broken tree cannot commit, so the
review never sees its work (head frozen), validate refuses every file, and the audit loop burns calls.
Likely cause to investigate: worktree registration paths differ between the host (`/opt/data/cloud/mega/...`,
`/mnt/mega/...`) and the canvas (`/workspace/.worktrees/...`); the `prunable` entries support it. Verify before
fixing.

## Closed 2026-10-11

Fixed by 3690fd84 (archive: «fix: the rig bugs that kept reviews from ever approving a branch») (item 4): rigcore/gate/tree.py checks and repairs the room tree from the branch ref before every fix hand-off and goal redrive; tests/test_a_room_tree_is_repaired_before_work_is_sent.py.
