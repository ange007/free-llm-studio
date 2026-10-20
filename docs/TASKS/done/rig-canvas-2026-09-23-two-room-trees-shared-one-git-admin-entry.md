---
id: rig-canvas-2026-09-23-two-room-trees-shared-one-git-admin-entry
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "components/pie-js on the app host, 2026-09-23 ~19:55 UTC, `.git/worktrees/*/gitdir`: `pie-js11 ->
    /opt/data/cloud/mega/Domains/.worktrees/b0999862-.../pie-js/.git` and `pie-js14 ->
    /workspace/.worktrees/a07f84e0-.../pie-js/.git` - the second in the canvas container's own path, which
    does not exist on the app host."
  - "The tree of room `ab5fe151` (created 17:32 UTC) had `.git` = `gitdir:
    /workspace/components/pie-js/.git/worktrees/pie-js11`. Asked from inside the canvas, that tree answered
    `git branch --show-current` with `openhands/b0999862-...` - the branch of a room created 45 minutes
    later. Its own admin entry had been removed while the tree still existed, and the name `pie-js11` was
    handed to the next worktree the canvas cut. Two live trees then shared one HEAD and one index."
  - "Earlier the same afternoon `git worktree list` on the app host marked the canvas-path entries
    `prunable` (`/workspace/.worktrees/b0999862-.../pie-js ... prunable`). A `git worktree prune` run on the
    host - by any tool - removes exactly those, because the host cannot see a `/workspace/...` path."
  - "Which rooms are exposed: the panel's `dispatch_task` rewrites the pointer with `worktree_fix_pointer`
    right after create (review-server). A room created on the canvas API any other way - the pilot's
    twelve, a GUI room with a worktree - keeps the container path. The twelve pilot trees were deleted;
    the protected pie-js-15/17/18 trees all carry host paths."
acceptance: "A canvas-created worktree that was not dispatched by the panel has a host-resolvable gitdir
  within a minute of creation (or the host never prunes an entry whose tree still exists), shown by
  creating one room on the canvas API, running `git worktree prune` on the app host, and the room's tree
  still reporting its own branch."
generated_by: measurement
proposed_on: 2026-09-23
done_on: 2026-09-23
---

# Two room trees shared one git admin entry

A worktree's admin entry was pruned on the host because its recorded path was the container's, and the
canvas then reused the freed name for the next room. The older tree's `.git` still pointed at that name,
so it silently became a second checkout of the newer room's branch - a commit in either would have moved
the other. Found while cleaning up the snippet-lane pilot; all twelve affected trees were the pilot's own
and are gone, so nothing was lost here. The next time it happens to a real room it would be.

## Result (2026-09-23)

**Who pruned.** A proving agent, by hand, on the application host: at 17:51 UTC session transcript
`agent-ae28659b532b28fe7` ran `git -C /opt/data/cloud/mega/Domains/components/pie-js worktree prune`
after removing its own scratch tree (`skdemoproof0923`). Room ab5fe151 had been cut at 17:32 as
`pie-js11`, still `/workspace`-spelled; `sk-worktree gc`, which repairs the spelling before its own
prune, ran at 17:25 and 18:25 (journal), so this one entry was the only unresolvable one in the window
and the only one removed. b0999862 was then cut and got the freed `pie-js11` (the 18:25 gc log repairs
it under that name). The other prunes: the canvas runs one before every `git worktree add`
(`conversation_service.py` `_create_conversation_worktree`) and the bridge's teardown runs one - both in
the container, where `/workspace` resolves; review-server's `sweep_initializing_worktrees` runs one on
LXC 109, where it did not (it did not fire that afternoon: no "swept worktrees" in actions.log).

**Who names.** git itself, from the canvas's `git worktree add`: the tree's leaf plus the first free
counter. A pruned name is the next one handed out.

**Reproduced** on a scratch repository on the application host: an entry spelled under a prefix the
host cannot open is removed by `prune` ("gitdir file points to non-existent location"), the next add
takes the same name, and the first tree answers with the second tree's branch.

**Fix: every host can open the canvas's spelling.** `/workspace` and `/projects` (both fixed in
agent-canvas/compose.yaml) are symlinks to the projects root on the application host (made by
`sk-worktree`'s new `ensure_path_aliases`, run first by `gc` and `repair`, so a host without them heals
within the hour) and on LXC 109 (a new step in `oh-provision`). git's prune only asks whether the
recorded path exists, so a prune on any side now removes an entry only when its tree is gone, and a
reused name can then never belong to a tree still on disk. Rejected: `git worktree lock` (a locked tree
refuses the bridge's single-`--force` `worktree remove`, so every room would outlive its ending);
per-room admin names (needs the vendored canvas patched or a rename after the fact, with the same window
as the prune); a faster repair timer (narrows the window, does not close it). Patch script:
`rig/.a-room-tree-path-resolves-on-every-host.py`.

**Acceptance, as run.** A tree cut from inside agent-canvas with git (the same call the canvas makes, so
the same `/workspace` spelling in both pointers), on a scratch repository under the projects root; then
`git worktree prune -v` on the application host and on LXC 109: nothing pruned, the tree still answered
`openhands/roomA`; a second tree cut in the container got `repo1`, not the first tree's name. Not run
literally: no room was created through the canvas API for this.

**Audit, all repositories, three sides** (application host, LXC 109, the container): 14 trees under
`.worktrees`, 14 admin entries, no entry claimed by two trees, no orphan tree. One mismatch fixed:
`free-llm`'s entry for room 18f282df was still `/workspace`-spelled - `gc` never repairs a top-level
repository that has no stack in /opt/stacks - so it was prunable from both hosts; `sk-worktree repair
free-llm` rewrote it (branch matches the key; content untouched). Left and reported:
`components/JQueryFormStyler-Modern`'s one tree (room 964ba9db) has `dev` checked out rather than its
room branch - one tree, one entry, consistent pointers, so not an identity mismatch.

**Still open:** an entry spelled `/mnt/mega/...` (anything run on LXC 109 against `/mnt/mega`) is still
unresolvable inside the container, where the canvas prunes before every create - filed as
`rig-canvas-2026-09-23-a-tree-registered-from-devtools-is-pruned-by-the-next-room`.
