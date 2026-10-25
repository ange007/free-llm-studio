---
id: rig-canvas-2026-09-30-every-canvas-restart-re-inits-every-released-room-tree
project: free-llm-studio
source: measurement
severity: moderate
evidence:
  - "agent-server 1.49.3 `EventService.start` does `working_dir.mkdir(parents=True, exist_ok=True)` then
    `_ensure_workspace_is_git_repo` (`git init`) for every stored conversation it loads, whatever the
    directory was before. The rig releases a room's tree (`git worktree remove`) but never deletes the
    conversation, so the next canvas start recreates the path as a bare repository."
  - "`rig-tree-skeletons` dry run on the app host, 2026-09-30: 43 skeleton `.git` directories under
    /opt/data/cloud/mega/Domains/.worktrees, all uid 10001, born in three bursts - 05:16:12-26, 08:01:11-
    08:02:15 (17 conversation `meta.json` files were rewritten in the same half minute, i.e. a canvas start) and
    11:37:17 (the reviewer 2b405183 dispatched into 8d7a5ef7's released path, fixed by
    rig-bridge-2026-09-30-a-released-worktree-comes-back-as-an-empty-git-init)."
  - "`rig-worktree-gc` does not clear them: it skips a cid the canvas still answers for with a busy
    `execution_status`, and these conversations are still known to the canvas."
acceptance: "After a canvas restart on the live rig, `rig-tree-skeletons` (dry run) lists no new
  skeleton, or the restart procedure runs `rig-tree-skeletons --apply` and its output is in the
  restart's log; proven by one real `docker restart agent-canvas` with rooms idle."
generated_by: overseer
proposed_on: 2026-09-30
priority: P2
estimate_h: 2
triage: "rig-tree-skeletons exists but no call from canvas restart or canvas-watch found (2026-10-13)"
---

# A canvas restart re-inits every released room tree

The reviewer path is fixed (`ensure_task_tree`, `tree_missing`); a restart is not something the bridge
dispatches, so no bridge guard reaches it.

Options, cheapest first: run `rig-tree-skeletons --apply` from the canvas restart step (`canvas-watch`
or the compose start hook) once the server answers; retire the conversation of a room whose tree was
released so it is not loaded again (`retired/` already exists under the canvas state dir); or carry a
one-line patch of `_ensure_workspace_is_git_repo` in the canvas image. Out of scope: deleting any tree
that holds a file.
