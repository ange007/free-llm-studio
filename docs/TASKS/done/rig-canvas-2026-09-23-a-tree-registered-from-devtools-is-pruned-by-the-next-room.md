---
id: rig-canvas-2026-09-23-a-tree-registered-from-devtools-is-pruned-by-the-next-room
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "agent-canvas's `_create_conversation_worktree` (openhands/agent_server/conversation_service.py:247)
    runs `git worktree prune` in the project before every `git worktree add`. Inside the container the
    projects root is `/workspace`, `/projects` and `/opt/data/cloud/mega/Domains`; `/mnt/mega` does not
    exist there (2026-09-23, `ls -ld` in agent-canvas)."
  - "On LXC 109 the projects root is `/mnt/mega` (rig.conf PROJECTS_ROOT and WORKSPACE_ROOT). A `git
    worktree add` or `git worktree repair` run there against `/mnt/mega/<project>` writes the admin
    `gitdir` as `/mnt/mega/...` - the mirror image of the canvas's `/workspace` spelling fixed in
    rig-canvas-2026-09-23-two-room-trees-shared-one-git-admin-entry. Agents have done exactly this on
    LXC 109 before (session transcripts 2026-09-10: trees under /mnt/mega/.worktrees, pruned from
    /mnt/mega)."
  - "Audit 2026-09-23 on all three sides: no entry is `/mnt/mega`-spelled today, so nothing is exposed
    right now."
acceptance: "A tree registered from LXC 109 under `/mnt/mega/...` survives the next room creation in the
  canvas (its entry is not pruned and its tree keeps its own branch), shown on a scratch repository."
generated_by: measurement
proposed_on: 2026-09-23
---

# A tree registered from devtools is pruned by the next room

The canvas prunes before every create, and `/mnt/mega` does not resolve in its container. The simple
fix - a `${WORKSPACE_ROOT}:${WORKSPACE_ROOT}` mount beside the existing `${PROJECTS_ROOT}:${PROJECTS_ROOT}`
- breaks a rig where the two are the same path (compose refuses a duplicate mount point) and needs a
canvas recreate, so it wants a guard in rig-stack-env and a quiet moment. Alternatives: `sk-worktree
repair` rewriting every spelling it recognises to the application host's (today it only handles trees
whose branch carries their key), or making LXC 109's own git calls go through the `/opt/data/...` path it
also has.

## Closed 2026-10-11

Fixed by 837b4eb5 (archive: «fix: a room tree's registration can no longer be pruned by a host…») (a room tree's registration can no longer be pruned by a host that cannot see it; reproduced on a scratch repository) with 49441df5 (archive: «fix: never a bare git worktree prune in rig-worktree-gc/sk-worktree») and d9cefb0c (archive: «fix: bridge.py's own worktree prunes could drop a live registration…») (never a bare git worktree prune in rig-worktree-gc, sk-worktree, bridge.py, review-server).
