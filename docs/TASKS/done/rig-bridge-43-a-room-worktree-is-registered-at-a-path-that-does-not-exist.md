---
id: rig-bridge-43-a-room-worktree-is-registered-at-a-path-that-does-not-exist
project: free-llm
source: measurement
severity: major
evidence:
  - "Found while proving `rig-bridge-42`, unrelated to it and pre-existing. Two rooms dispatched through the
    bridge against `components/vue-block-builder` on LXC 109, 2026-09-13. `git worktree list` in the project
    answered:
    `/opt/data/cloud/mega/Domains/.worktrees/4d4d4e9b-8e3b-4355-91f5-8f65b38306e6/components/vue-block-builder
    876300d [task/rig-bridge-42-probe-4d4d4e9b] prunable` - while the directory the canvas actually made, and
    the one the room actually worked in, is
    `/opt/data/cloud/mega/Domains/.worktrees/4d4d4e9b-8e3b-4355-91f5-8f65b38306e6/vue-block-builder`. The
    recorded path carries an extra `components/` segment and does not exist, which is why git calls the
    registration prunable."
  - "Read from the code rather than guessed at: `worktree_rebase_to_local()` computes
    `tree_on_host = tree.replace(WORKTREE_ROOT, CANON_ROOT + '/.worktrees', 1).rsplit('/', 1)[0]` - the parent
    of the room's checkout - and then writes the repository's back-pointer as
    `printf '%s/%s/.git' % (tree_on_host, project)`. It appends the **full** project name, `components/
    vue-block-builder`, to a directory whose last segment is already the project's **last** one. The tree's own
    forward pointer, written two lines earlier as `gitdir: ../../../<project>/.git/worktrees/<name>`, is
    correct - which is why the room notices nothing at all."
  - "So the defect is confined to projects whose name contains a path separator, which is most of them here:
    `components/*` and `libs/*`. A top-level project (`kontrl`, `vicus`, `auctia`) has no extra segment and the
    two paths agree."
  - "It is not cosmetic: a registration git considers dead is removed by any `git worktree prune`, on any
    project, by anybody - including the bridge's own cleanup path, which runs `git worktree prune` after every
    `worktree remove`. `c4ccafd8`'s registration disappeared exactly that way during this pass, between one
    `git worktree list` and the next, with its directory and its branch still in place."
  - "The residue is visible: nine orphaned directories under `/opt/data/cloud/mega/Domains/.worktrees/`
    (`3931ac24`, `3c5e6555`, `767b2f21`, `906b2a3f`, `9fce2009`, `bd4c78f5`, `bf532be6`, `c55b54bc`,
    `verify61`), each holding a real checkout that the owning repository no longer lists. `components/pie-js`'s
    own `.git/worktrees/` holds no record of `c55b54bc` at all, though
    `.worktrees/c55b54bc-1e9d-4f35-b016-4842d5e1fa1b/pie-js` is still on disk."
acceptance: "a room dispatched against a project whose name contains a slash is registered at the path its
  checkout actually occupies - proven by dispatching one such room and one top-level-project room, and
  confirming `git worktree list` in each project reports the room's tree without `prunable`, both before and
  after a `git worktree prune` in that project. The nine existing orphans are separately either re-registered
  or removed with their branches, and the count is quoted before and after."
generated_by: measurement
---

# The repository is told the room's tree is somewhere it isn't

`rig-canvas-25` gave each room a real linked worktree and `worktree_rebase_to_local()` fixes up the two
pointers that make it usable from three different mount points. One of the two is written wrong for any
project with a `/` in its name, and the mistake is invisible from the room: the pointer the *tree* uses to
find the repository is correct, so the room's git works normally. It is the pointer the *repository* uses to
find the tree that names a directory that was never created.

The result is a worktree git believes is dead. Nothing enforces that immediately - which is why this has been
running for weeks - but `git worktree prune` acts on it the moment anything runs one, and the bridge runs one
itself as part of tearing a room down. A prune triggered by room A quietly deregisters live room B's tree.

## What to check

* `worktree_rebase_to_local()` in `devtools-stacks/oh-telegram/bridge.py`: the `printf` that writes
  `<repo>/.git/worktrees/<name>/gitdir`. `tree_on_host` is already the parent of the room's checkout, and the
  checkout's own last segment is `project.rsplit("/", 1)[-1]`, not `project`.
* Whether the same assumption is made anywhere else that translates between the three roots - the same
  `rsplit`/`replace` pair appears more than once in this file.
* The nine orphans: each is a checkout with work in it that no repository lists. Decide per directory rather
  than in bulk, and quote what was in each branch before removing anything.

## Why this is worth doing before more rooms run

Every merge gate in the rig reads a room's branch. A branch whose worktree has been deregistered still exists,
so the gate answers normally - but `git worktree remove` will refuse it, the tree will not be cleaned up, and
the next room to want that branch name finds it taken. The nine directories above are what that looks like
after a few weeks.

## Fixed

`rig/bridge-a-room-tree-is-registered-where-it-stands.py`, six edits in `bridge.py`, one idea: the
directory a room's checkout occupies is the project's **last** path segment, and that rule now lives in
one place (`tree_leaf` / `tree_checkout`, beside `worktree_here`) instead of being restated - wrongly -
at four call sites.

* `worktree_rebase_to_local`: `tree_on_host` is now the host path of the **checkout**, not of its
  parent, and the `printf` writes that path instead of re-appending the project name to the parent.
  `tree` is the `workspace.working_dir` the canvas reported, so it already named the checkout exactly;
  the old code took it apart and put it back together wrongly.
* `merge_task_branches` and `drop_empty_branch`: the `git worktree remove` target is the checkout, not
  `<tree root>/<project>` - which named nothing at all for a slashed project.
* `task_home`'s fallback, whose own docstring said `<root>/<id>/<project>` where it is `<root>/<id>/<leaf>`.
* `worktree_brief` was left alone: it is the one site that already had this right, since `rig-bridge-42`.

Deployed to LXC 109, `oh-telegram` restarted, md5 of the live file equal to the repo's.

### Proven live, by dispatching real rooms

Two rooms through `start_conversation()` itself on 2026-09-13 - one on a slash-named project, one on a
top-level one - then `git worktree prune` in **both** repositories:

```
after dispatch
  libs/@foundation
    /opt/data/cloud/mega/Domains/libs/@foundation                     b12be4b [main]
    /opt/data/cloud/mega/Domains/.worktrees/f4983ff8-.../@foundation  b12be4b [task/rig-bridge-43-registration-p-f4983ff8]
  vicus
    /opt/data/cloud/mega/Domains/vicus                                4c025d7 [master]
    /opt/data/cloud/mega/Domains/.worktrees/985a9339-.../vicus        4c025d7 [task/rig-bridge-43-registration-p-985a9339]

  gitdir recorded for f4983ff8: /opt/data/cloud/mega/Domains/.worktrees/f4983ff8-.../@foundation/.git
  checkout on disk:             /opt/data/cloud/mega/Domains/.worktrees/f4983ff8-.../@foundation/

git worktree prune  ->  libs/@foundation: (nothing pruned)
                        vicus:            (nothing pruned)

after prune: both registrations still listed, neither marked prunable
```

No `prunable` on either, before or after. For comparison, the same command in `libs/php-foundation`
still answers `.worktrees/bd4c78f5-.../libs/php-foundation ... prunable` - a registration written by
the old code, one `libs/` segment too long. The top-level room is byte-for-byte what it would have been
before the change: this bug and its fix are a no-op where the project name holds no slash.

Both probe rooms were then torn down - conversations deleted, trees removed, branches deleted,
directories removed, the `vicus_test_985a9339` database dropped (`vicus_test_%` count back to 0).

### The nine orphans: 9 -> 4

Each was read against its own repository with a throwaway index, because a broken `.git` pointer
otherwise hides whether anything is in there.

**Removed (5)** - every one provably holds nothing that is not already committed:

| directory | project | what it held |
|---|---|---|
| `767b2f21` | components/pie-js | checkout identical to `main`, no branch, no registration (4.9M) |
| `c55b54bc` | components/pie-js | identical to `main`; its `.git` pointed at a bookkeeping name since taken over by live room `14d01450`, so it was removed with `rm -rf` and never `git worktree remove` (4.9M) |
| `9fce2009` | libs/@foundation | identical to `main`, nothing uncommitted (3.1M) |
| `906b2a3f` | libs/@foundation | an empty `git init` - a `.git` and no files, no commits (128K) |
| `verify61` | - | no checkout at all, one `.sk-worktree-vicus` marker from a manual check on 2026-09-11 (8K) |

**Left, and why** - each holds content that is on no branch anywhere, so removing it would destroy the
only copy. Listed rather than guessed at:

* `3931ac24` (components/pie-js) - an untracked `gulpfile.js`, a rewritten `package.json` (126 lines
  changed) and 179 added lines in `docs/TASKS/pie-js-01-node-sass-eol.md`. The task itself was later
  finished by a different route (`node-sass` is gone from `future`, the file sits in `docs/TASKS/done/`),
  so the work is superseded - but the gulp build exists in no commit.
* `3c5e6555` (vicus) - an untracked `docs/TASKS/vicus-billing-58-tariff-expiry-check-finds-nothing.md`
  that is not on master. Its branch `openhands/3c5e6555-...` is 0 commits ahead of master.
* `bf532be6` (vicus) - untracked `resources/js/src/services/{ElementOptions.js,TaskService.js}` and
  `views/panel/tasks/StepsList.vue`, plus edits to `Edit.vue` and `docs/TASKS/vicus-arch-46-task-edit-split.md`.
  None of it on master; branch 0 ahead.
* `bd4c78f5` (libs/php-foundation) - the textbook victim of this bug, and still registered one segment
  too long. Its branch is fully merged into master (0 ahead, an ancestor), but the `PROJECT-BRIEF.md` the
  room was created to write was never committed and is on no branch. A dead room's registration being
  prunable is the correct outcome, so it was neither re-registered nor removed.

**Re-registered (1), not one of the nine.** Live room `14d01450` (`components/pie-js`) was created
outside the bridge and never rebased, so its registration still held the canvas-only path
`/workspace/.worktrees/14d01450-.../pie-js/.git`. `git worktree list` called that `prunable` from LXC 109
and from the application host - where `/workspace` does not exist - while looking fine from inside the
canvas. It now records the canonical path, and resolves from all three roots:

```
from canvas /workspace : /opt/data/cloud/mega/Domains/.worktrees/14d01450-.../pie-js  [task/...-14d01450]
from canvas /projects  : /opt/data/cloud/mega/Domains/.worktrees/14d01450-.../pie-js  [task/...-14d01450]
from the app host      : /opt/data/cloud/mega/Domains/.worktrees/14d01450-.../pie-js  [task/...-14d01450]
```

no `prunable` from any of them, and the room's own tree still answers
`## task/components-pie-js-pie-js-15-a-placed-object-is-14d01450`. The previous value is kept beside it
as `gitdir.bak-rig-bridge-43`.

## Found while doing this, and deliberately not fixed here

`git worktree remove` in the bridge **never works**, for any project, slashed or not - a second defect
with a different cause, which is why the directories outlive their registrations. Both call sites build
the target from `WORKTREE_ROOT` (`/workspace/.worktrees/...`) while the registration they must match is
written in `CANON_ROOT` terms, and git matches a worktree by the string it recorded. Measured on probe
room `f4983ff8`:

```
git -C /projects/libs/@foundation worktree remove --force /workspace/.worktrees/f4983ff8-.../@foundation
fatal: '/workspace/.worktrees/f4983ff8-.../@foundation' is not a working tree

git -C /opt/.../libs/@foundation worktree remove --force /opt/.../.worktrees/f4983ff8-.../@foundation
(succeeds - tree gone, registration gone)
```

The bridge's own teardown was run against both probe rooms and failed exactly this way on both, leaving
the branch undeletable (`cannot delete branch ... used by <worktree>`); the cleanup above had to be done
by hand with the canonical path. The two defects compose into what was on disk: this task's bug makes a
live registration prunable, that one keeps the directory after the registration is pruned. It is filed as
`rig-bridge-45` rather than smuggled into this diff, because it changes when a destructive operation
starts succeeding, and that deserves its own proof.
