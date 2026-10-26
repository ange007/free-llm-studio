---
id: rig-panel-2026-09-23-a-panel-room-can-start-without-its-branch-tag-and-then-never-reaches-its-ending
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "Measured 2026-09-23 21:20 on LXC 109: the panel dispatch of `pilot-card` (components/poster-gen, room
    f148b92e) answered `\"branch\": \"\"`, and the room's tags had `nativebranch: openhands/f148b92e-...`
    but no `branch`, although the rename had happened: in the tree `git branch --show-current` said
    `task/components-poster-gen-pilot-card-f148b92e`, and `git -C /mnt/mega/components/poster-gen worktree
    list --porcelain` run a minute later listed `worktree /workspace/.worktrees/f148b92e-.../poster-gen`
    with that branch - the exact workdir the dispatch returned."
  - "review-server worktree_branch() is the only writer of that tag and returns \"\" on any miss, silently.
    goal-watch adopt_panel_rooms() skips a panel room without a `branch` tag, so such a room would finish
    and never get its commit, run, review or card. The pilot only reached its ending because the tag was
    added by hand (PATCH of the conversation's tags) before it finished."
  - "Also in actions.log for the same dispatch: `room has NO pre_tool_use guard components/poster-gen/pilot-card
    -> f148b92e: the canvas stored no hook_config for it` (canvas hooks - owned by the agent piloting
    sub-agents; recorded here only as a fact seen on the same dispatch)."
acceptance: "A panel dispatch whose rename succeeded always tags the room with its branch (or says in the
  dispatch answer and actions.log why it could not), and goal-watch adopts a finished panel room whose tags
  lack `branch` by asking git for the tree's branch - proven by a dispatch that ends with a card."
generated_by: measurement
proposed_on: 2026-09-23
priority: P1
estimate_h: 1
triage: "Dispatch half fixed by 89f34268 (archive: «fix: a panel room the canvas stored no guard for does not run») (worktree_branch_why + safe.directory, review-server:6207,6658). goal-watch.py:327 adopt_panel_rooms still skips a panel room with no branch tag, no git fallback, no test (2026-10-18)"
---

# A panel room can start without its branch tag, and then never reaches its ending

Why worktree_branch() answered empty is not established: at the moment it ran, the listing may still
have named the tree by another path (the dispatch rewrites the tree's gitdir pointer just before it), or
the git call may have failed; the function cannot tell the two apart because it returns "" for both.

## Progress (2026-09-24): the dispatch half is fixed; goal-watch's fallback is still open

**Cause: the git call failed.** review-server runs under systemd with no `HOME`, so root's global
`safe.directory` list is never read, and `worktree_branch()` was the one git call on the dispatch path
without `-c safe.directory`. On a repository the canvas user owns (components/poster-gen, and every fresh
project) git answers `fatal: detected dubious ownership`, exit 128, and the function returned "". Measured
on hooks-pilot: `env -u HOME git -C /mnt/mega/hooks-pilot worktree list --porcelain` -> 128; with HOME
it lists the tree under exactly the workdir the dispatch returns. kontrl, vicus, pie-js are root-owned,
which is why their rooms kept their tags.

Fixed in `rig/.a-room-the-canvas-stored-no-guard-for-does-not-run.py`: `worktree_branch()` passes
`-c safe.directory=<repo>`; if the listing still misses, the dispatch asks the tree itself
(`git branch --show-current`, the call the rename already uses) and says what the listing held, in
actions.log (`room branch from its tree` / `room branch UNKNOWN`) and in the dispatch answer
(`branch_why`). Proven before the safe.directory half: pilots 7d88f5ae, 4ab901c7, 7ee33481 (all on
10001-owned repositories) got their `branch` tag from the tree, and 7d88f5ae went on to adoption by
goal-watch, a bridge commit, a review and a card (`картка: 7d88f5ae: verdict -> повідомлення 13654`).

Still open (not the dispatch path): goal-watch `adopt_panel_rooms()` asking git for a finished panel
room's branch when its tags lack `branch`.

## Audit 2026-10-26 (REAL)

Dispatch half fixed (89f34268). Still open 2026-10-26: devtools-stacks/studio-bridge/goal-watch.py:330 `adopt_panel_rooms` skips a panel room with no branch tag; no git fallback, no test.
