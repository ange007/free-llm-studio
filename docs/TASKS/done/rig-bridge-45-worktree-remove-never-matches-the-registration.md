---
id: rig-bridge-45-worktree-remove-never-matches-the-registration
project: free-llm
source: measurement
severity: major
evidence:
  - "Found while proving `rig-bridge-43`, distinct from it and with a different cause. Two probe rooms
    were dispatched through the bridge on 2026-09-13 - `f4983ff8` on `libs/@foundation` and `985a9339`
    on `vicus` - and then torn down through the bridge's own `drop_empty_branch()`. Both failed
    identically, including the top-level project that `rig-bridge-43`'s fix does not touch:
    `libs/@foundation: error: cannot delete branch 'task/rig-bridge-43-registration-p-f4983ff8' used by`
    and the same for `vicus`. The branch could not be deleted because its worktree was never released."
  - "Isolated by running the two forms of the command by hand in the canvas container, against the same
    live registration:
    `git -C /projects/libs/@foundation worktree remove --force
    /workspace/.worktrees/f4983ff8-.../@foundation` ->
    `fatal: '/workspace/.worktrees/f4983ff8-.../@foundation' is not a working tree`, registration still
    listed, directory still on disk; while
    `git -C /opt/data/cloud/mega/Domains/libs/@foundation worktree remove --force
    /opt/data/cloud/mega/Domains/.worktrees/f4983ff8-.../@foundation` succeeded silently and took both
    the tree and the registration with it."
  - "Read from the code: `merge_task_branches()` builds its target from the stored `worktree` field,
    which `save_goal` writes as a WORKTREE_ROOT path (`/workspace/.worktrees/<cid>` - confirmed in
    `bd4c78f5`'s archived goal record), and `drop_empty_branch()` builds `tree = '%s/%s' %
    (WORKTREE_ROOT, cid)` outright. The registration those paths must match is written by
    `worktree_rebase_to_local()` in CANON_ROOT terms, deliberately and for good reasons of its own
    (`/opt/data/cloud/mega/Domains/...`, the one spelling all three mount points share). Git matches a
    worktree by the string it recorded, and `/workspace` is a mount rather than a symlink, so realpath
    does not reconcile the two."
  - "This is the other half of what left nine orphaned directories under `.worktrees/`. `rig-bridge-43`
    explains why a live registration is marked `prunable`; this explains why the directory survives the
    prune that removes it. Neither alone produces the residue."
acceptance: "a room torn down through the bridge's own path leaves nothing behind - proven by dispatching
  one room on a slash-named project and one on a top-level project, letting `drop_empty_branch()` (or the
  merge cleanup) run, and confirming for each that `git worktree list` no longer names the tree, the
  directory is gone from `.worktrees/`, and the branch was actually deleted rather than refused with
  `used by`."
generated_by: measurement
---

# The bridge asks git to release a tree by a name git never wrote down

A linked worktree is bound to its repository by two absolute paths, and git compares them as strings.
`worktree_rebase_to_local()` knows this - it goes out of its way to write the registration in the one
spelling that resolves on the application host, in devtools and in the canvas alike. The two places that
later ask git to *release* that tree do not: both build their path from `WORKTREE_ROOT`, which is the
canvas-and-sandbox spelling `/workspace/.worktrees/...`.

So `git worktree remove` has been answering `is not a working tree` for every room, on every project,
since linked trees arrived. Nothing notices, because the output is piped through `tail -1` into a log
line, and the `git worktree prune` that follows clears the registration regardless - leaving a directory
with a real checkout in it that no repository lists. After a few weeks that is nine directories and
~120 MB.

## What to check

* `merge_task_branches()`: `home` comes from the goal record, where `save_goal` stored
  `tree.rsplit("/", 1)[0]` of the canvas's own `working_dir` - a `/workspace` path. `canon` beside it was
  already corrected to `CANON_ROOT` for exactly this reason; the comment there names the failure mode
  ("the same directory under another string, and git refuses") but the target path was left alone.
* `drop_empty_branch()`: `tree = "%s/%s" % (WORKTREE_ROOT, cid)`, and `canon` here is
  `CANVAS_PROJECT_ROOT` rather than `CANON_ROOT` - a second spelling again.
* Whether `worktree_here()`'s counterpart is what is wanted: a `worktree_on_host()` that maps
  `WORKTREE_ROOT` back to `CANON_ROOT + "/.worktrees"`, which `worktree_rebase_to_local()` already does
  inline and nothing else can reach.
* That the fix is safe to land: this makes a destructive operation start succeeding where it has been
  silently failing. Both call sites are already gated (an empty branch, or a completed merge), but that
  gate has never actually been load-bearing until now.

## Why this is worth doing

`rig-bridge-43` stops live rooms losing their registration. This is what stops the disk filling with
checkouts nobody lists - and, more to the point, it is why a merged task's branch cannot be deleted:
`branch -D` refuses while the branch is checked out somewhere, so every merged room leaves its branch
behind too, and the next room that wants that name finds it taken.

## Done, 2026-09-13

`rig/bridge-worktree-remove-matches-the-registration.py` - five edits, deployed to LXC 109,
`oh-telegram` restarted and healthy, md5 of the live file equal to the repo's
(`428c447dce10a1f210de0934b9502864`).

* `worktree_on_host(path)` and `project_on_host(project)`, new, beside `worktree_here` - the
  counterpart this task asked for. The first is the mapping `worktree_rebase_to_local` performed
  inline and nothing else could reach; the second is its repository half.
* `worktree_rebase_to_local`: the inline `.replace(WORKTREE_ROOT, CANON_ROOT + "/.worktrees", 1)` is
  now that helper. Same value, one statement, shared.
* the merge cleanup - in `git_finish_branch`, not `merge_task_branches`: **no function of that name
  exists in the bridge**, the finding named it from the comment rather than from the file. The block
  is the one this task points at, `home` and all.
* `drop_empty_branch`: the tree through `worktree_on_host`, and `-C` moved from
  `CANVAS_PROJECT_ROOT` to `CANON_ROOT`. The `branch -d` beside it stays on the canvas path: same
  repository, and the spelling does not matter for a branch.
* **a third call site the finding does not name** - the handover cleanup that releases an exhausted
  parent's tree so the successor can check the branch out. Same defect, same two paths. Its own
  comment says the successor otherwise "went to work in a branch of its own"; that is what was
  happening, because the release never succeeded. Two of three fixed would have left the branch held.

### Both halves of the command have to be canonical, not just the target

Measured in the canvas container against a hand-made registration, and then again against the live
registration of probe room `8a6bed56` (`vicus`, no slash in the name):

```
git -C /workspace/vicus worktree remove --force /workspace/.worktrees/8a6bed56-.../vicus
fatal: '/workspace/.worktrees/8a6bed56-.../vicus' is not a working tree

git -C /opt/.../vicus worktree remove --force /workspace/.worktrees/8a6bed56-.../vicus
fatal: '/workspace/.worktrees/8a6bed56-.../vicus' is not a working tree

git -C /workspace/vicus worktree remove --force /opt/.../.worktrees/8a6bed56-.../vicus
fatal: validation failed, cannot remove working tree: '/opt/.../8a6bed56-.../vicus'
       does not point back to '.git/worktrees/vicus'

git -C /opt/.../vicus branch -D task/rig-bridge-45-teardown-probe-8a6bed56
error: cannot delete branch '...' used by worktree at '/opt/.../.worktrees/8a6bed56-.../vicus'
```

The tree's back-pointer resolves to the CANON_ROOT repository, so `-C` through `/workspace` fails
validation even when the target is right. That is why `drop_empty_branch`'s second spelling mattered.

### Proven live, by dispatching real rooms and tearing them down through the bridge

Three rooms through `start_conversation()` itself, then `drop_empty_branch()` - the bridge's own
teardown, called on the bridge's own record, in the running container:

| room | project | shape | verdict | registration | branch | directory |
|---|---|---|---|---|---|---|
| `48bbe57a` | `libs/@foundation` | slash | `Deleted branch task/rig-bridge-45-teardown-probe-48bbe57a (was b12be4b).` | gone from `worktree list` | gone | gone from `.worktrees/` |
| `8a6bed56` | `vicus` | plain | `Deleted branch ... (was 4c025d7).` | gone | gone | checkout gone, note left (below) |
| `b5410b75` | `vicus` | plain | `Deleted branch ... (was 4c025d7).` | gone | gone | gone from `.worktrees/` |

No `used by` on any of them, and `<project>/.git/worktrees/` itself was removed by the `prune` that
follows. The slash case and the no-slash case both pass, which is what this task asked for.

`8a6bed56` is in the middle because it found the last piece. `worktree remove` takes the *checkout*,
never the tree root above it, and what remained in the root was `sk-worktree`'s own
`.sk-worktree-vicus` note - written on the application host so that `gc` can identify a tree the
bridge deregistered but could not delete. `gc` removes that note in a loop over checkouts, so once
the removal really works, nothing on either side would ever take it again and the directory lives
forever. Both teardown paths now take the note and then `rmdir` the root; `rmdir` still refuses a root
holding another project's checkout, which is the wanted behaviour for a multi-project room. The test
database is unaffected - `gc` drops it on the absence of the checkout, not of the note. `b5410b75` is
the same case run again with the finished patch: note and directory both gone.

### The merge cleanup, against a real registration of both shapes

The merge itself is gated on a green suite and is not something to drive on a probe, so the cleanup
block of `git_finish_branch` was rebuilt with the same helper calls it now makes, from the same kind
of `worktree` record a room holds (`/workspace/.worktrees/<key>`), and run against a real
registration with a real commit on its branch - i.e. the `branch -D` that used to answer `used by`:

```
$ git -C /opt/.../libs/@foundation worktree remove --force /opt/.../.worktrees/mergeprobe-a/@foundation
$ git -C /opt/.../libs/@foundation worktree prune
$ rm -f /opt/.../.worktrees/mergeprobe-a/.sk-worktree-* 2>/dev/null || true
$ rmdir /opt/.../.worktrees/mergeprobe-a 2>/dev/null || true
$ git -C /workspace/libs/@foundation branch -D task/rig-bridge-45-merge-probe-mergeprobe-a
Deleted branch task/rig-bridge-45-merge-probe-mergeprobe-a (was 59f273f).
```

and identically for `vicus` (`646c002`). Registration gone, note gone, directory gone, branch deleted.

### What this deliberately does not cover

* A room the bridge did not create keeps the agent server's own registration, in `/workspace` terms -
  live room `93547f2e` is one, its `gitdir` reads `/workspace/.worktrees/93547f2e-.../vicus/.git`
  because `worktree_rebase_to_local` never ran for it. The bridge never tears such a room down: with
  no goal record the merge path's `home` is empty and `drop_empty_branch` has neither projects nor a
  branch. Every room the bridge *does* tear down is one it registered canonically, so the canonical
  spelling is right there, and a speculative fallback would only blur which failure means what.
* The five orphaned directories already under `.worktrees/` are left where they are: they are
  checkouts of rooms long gone, `sk-worktree gc`'s to remove, and nothing here recreates them.

Probe residue cleaned: three conversations deleted (HTTP 200 each), `vicus_test_8a6bed56` and
`vicus_test_b5410b75` dropped (`vicus_test_%` count back to 0), and `.worktrees/` holds exactly what
it held before this work - the five known orphans and the two live rooms.
