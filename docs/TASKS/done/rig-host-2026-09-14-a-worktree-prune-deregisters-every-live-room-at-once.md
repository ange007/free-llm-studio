---
id: rig-host-2026-09-14-a-worktree-prune-deregisters-every-live-room-at-once
project: free-llm
source: measurement
severity: major
status: done
closed: 2026-09-15
depends_on: []
evidence:
  - "A room's worktree is registered in the canonical repository as
    `<project>/.git/worktrees/<name>/`, and the `gitdir` file in that directory holds the path to the
    worktree's own `.git` file. The agent server creates the tree from inside the canvas container, where
    the canonical repository is `/workspace/<project>`, so the path it writes is
    `/workspace/components/pie-js/.git/worktrees/pie-js1` - measured verbatim in
    `.worktrees/3931ac24-1a2c-4468-8226-5afdb6d4e220/pie-js/.git` on 192.168.1.247, 2026-09-14."
  - "That path does not exist on the application host. `git worktree prune` removes any administrative
    entry whose recorded path is gone, so a single prune run in `components/pie-js` removed **all**
    of them at once: after it, `ls components/pie-js/.git/worktrees/` was `No such file or directory` and
    `git -C <any room tree> branch --show-current` answered `fatal: not a git repository`. Three live
    rooms (01638acd, 45359022, 6f21908a) went from registered to unregistered in one command."
  - "Nothing is lost that cannot be rebuilt - `prune` removes administrative entries, not refs; all three
    `task/components-pie-js-...` branches were still present in `for-each-ref` afterwards, and the
    working trees on disk were untouched. Rebuilding each entry by hand (`gitdir`, `commondir`,
    `HEAD`) and restoring the index with `git read-tree HEAD` brought all three back, with 01638acd's
    `git status` showing the same ` M packages/element/src/pie-editor.ts` it had before. The one thing
    genuinely lost is anything a room had **staged but not committed**."
  - "`sk-worktree`'s `scaffold_tree()` already contains the fix for the cause: it rewrites an absolute
    `gitdir:` pointer into a relative one, with a comment saying exactly why. But it only rewrites the
    pointer *inside the tree* (`<tree>/.git`), never the one in the admin directory
    (`.git/worktrees/<name>/gitdir`) which is the one prune reads - and as of rig-host-68 `prep` is
    deliberately never run for a component at all, which is the class this was measured on."
acceptance: "`git worktree prune` (or `sk-worktree gc`, which runs `worktree prune` for kontrl and vicus)
  run in any project's canonical repository leaves every live room's tree registered. Proven by listing
  the registered worktrees before and after a prune in a repository that has at least one tree the agent
  server created, and showing the list is unchanged; plus `sk-worktree gc` over components, which today
  iterates only kontrl and vicus and so has never cleaned a component tree at all."
generated_by: measurement
proposed_on: 2026-09-14
---

# One `git worktree prune` unregisters every room on a project

Found by causing it, during `rig-host-68`, while removing two disposable worktrees that had been created
for that task's acceptance proof. The `prune` that followed the removal took the three live rooms with it.
They were repaired within minutes and verified back to their exact prior state, and this file exists so
that the next person does not have to find it the same way.

The cause is a path written from the wrong side of a bind mount, and the rig already knows about it: the
worktree's own `.git` pointer gets rewritten from absolute to relative by `sk-worktree prep`. The admin
directory's `gitdir` file does not, and that is the one `prune` consults.

Two things to decide:

- Whether `sk-worktree prep` should also normalise `.git/worktrees/<name>/gitdir` — for the tree it is
  prepping, and idempotently, the way it already does for the tree's own pointer. Note that `prep` is a
  Laravel scaffold and (since rig-host-68) is skipped for components, so a pointer repair probably does
  not belong inside it; a separate `sk-worktree repair <project>` that walks every registered tree, or
  simply calling `git worktree repair` — which exists for precisely this — would be the cleaner shape.
- Whether the agent server should be writing a host path at all, given that the same tree has to be
  usable from both sides. `sk-worktree`'s own header already states the requirement: "The path is
  identical on both hosts and in the canvas container — otherwise a git worktree, which holds absolute
  paths, would be unusable from the other side." The admin `gitdir` is the place where that is currently
  not true.

Also worth noting while here: `sk-worktree gc` iterates `for app in kontrl vicus` only, so no component's
trees have ever been garbage-collected — `.worktrees/3931ac24.../pie-js` has been sitting there since
Sep 10, deregistered, holding 533 entries of `node_modules` on a disk with under 6G free.

## Closed 2026-09-15

Patch: `rig/.rig-host-2026-09-14-worktree-admin-gitdir.py` (idempotent; asserts the exact text it
replaces and prints "already patched" on a second run; `bash -n` stands in for `ast.parse` since the
target is shell, not Python). Live file `/usr/local/bin/sk-worktree` on VM 105 (192.168.1.247) backed
up first to `/usr/local/bin/sk-worktree.bak-worktree-admin-gitdir`, mode `-rwxr-xr-x` preserved on
both. Repo mirror `devtools-stacks/app-host-scripts/sk-worktree` is byte-identical to live afterwards
(md5 `1b5fb9d031bb332af7630c01f079887a` on both).

### What changed

1. `repair_pointers()`, new: fixes *both* directions of a tree's admin link. Tested against a
   disposable repo before trusting either direction: a **relative** path resolves correctly for the
   in-tree `.git` pointer (confirmed - this is what `scaffold_tree` already relied on), but git does
   **not** extend that to the admin `.git/worktrees/<name>/gitdir` file - writing a provably-correct
   relative path there still left `git worktree list` reporting `prunable`, and `prune` removed it
   anyway. The admin half is corrected to an absolute path instead (the tree's own real, on-host
   path, `$dir/.git` - nothing computed, already in hand from the `$ROOT/*/<leaf>` walk).
2. `project_dir()`, new: resolves a project name whether given bare, already-qualified
   (`components/pie-js`), or as just its own leaf (`pie-js`/`php-foundation`).
3. `scaffold_tree()` calls `repair_pointers()` instead of inlining half the job - same behaviour for
   `add` and `prep`, plus the second half.
4. A new `repair [project]` subcommand: the same fix for a tree of any project, including a
   component, without any of `scaffold_tree`'s Laravel side effects.
5. `gc`'s per-project body (`gc_project()`, factored out): calls `repair_pointers()` on every tree
   before deciding whether to remove or prune it, and the loop that calls it now also walks every
   `components/*` and `libs/*` project, not only kontrl and vicus.

### A second bug found while proving the fix, live, and fixed before this closed

The first cut of `repair_pointers()` decided whether a tree could claim an admin entry by comparing
`git -C <dir> branch --show-current` against the admin entry's own `HEAD` - which does not work,
because that command does not read anything of the tree's own: it follows the in-tree pointer
straight to the admin entry and reports whatever is recorded *there*. Run for real against `vicus`,
this discovered (the hard way) that three tree directories on disk - `5ff61f5c` (genuinely live),
`93547f2e` and `94243826` (both stale leftovers from earlier rooms, whose branches are
`task/vicus-vicus-e2e-60-twenty-eight-re-93547f2e` and nothing at all, respectively) - all carried
the exact same, already-relative, already-resolvable in-tree pointer naming the project's one and
only `vicus` admin entry, because that single name gets reused by the next room every time this bug
deregisters it. Every one of them "passed" the branch check in turn (trivially - the check was
comparing the admin entry against itself), and the admin entry ended up pointing at whichever
candidate the glob visited last (`94243826`, a dead directory), taking the live registration away
from `5ff61f5c` mid-repair-pass. Nothing was actually lost - only the `gitdir` file had moved, `HEAD`
was untouched, and `5ff61f5c`'s branch still had its commit - and it was restored by hand within
minutes, verified via `git -C vicus worktree list` showing `5ff61f5c` back on
`task/vicus-vicus-e2e-60-twenty-eight-re-5ff61f5c`, `prunable` gone.

The fix: identity is checked against the tree's own **key** - the `$ROOT/<key>/<leaf>` directory
name on disk, independent of any git-internal link - rather than against a git command that turns
out to be answering on the admin entry's behalf. A candidate may only claim an admin entry whose own
`HEAD` ends in that key (full UUID or the eight-character prefix `sk-run` itself truncates worktree
keys to - confirmed as the naming convention on every branch found live, `task/<slug>-<key>` or
`openhands/<key>`). Re-proven in the disposable sandbox with a case built to reproduce exactly this
shape (three candidates, one live, two stale, one shared pointer) before trusting it again.

### Verified live

Read fresh before touching anything, corrected, then re-verified:

* **kontrl**: canonical repo has no `.git/worktrees` directory at all - room `27193055`
  (`task/kontrl-kontrl-ts-16e-vue-components-27193055`, checked out since the same day) has already
  been fully deregistered by a `gc` run that predates this fix, not merely mis-pathed. This is a
  step further than the "foreign absolute path" class this task fixes - there is no `gitdir` file
  left to correct, only a from-scratch admin rebuild (`gitdir`, `commondir`, `HEAD`, `git read-tree
  HEAD`) the way `rig-host-68` did once already for this same project. Left alone here deliberately:
  `repair_pointers()` correctly declines to touch it (no admin entry exists to check a claim
  against), and reconstructing git-internal state by hand on a live room is a separate, riskier
  action than this task's own acceptance asks for. Flagged for whoever owns room lifecycle; the tree
  and its branch are both intact and nothing about them decays further by waiting.
* **vicus**: one entry, foreign-absolute before the fix (`/workspace/.worktrees/5ff61f5c-.../vicus/.git`).
  Corrected to the real path; `git worktree list` no longer shows it `prunable`; `git worktree prune -v`
  afterward removed nothing and the list is unchanged. Two further, older, already-orphaned
  directories (`3c5e6555`, `bf532be6`, both `openhands/<key>` branches, no `task/...` room ever
  named them) were found and correctly left alone by `gc`'s existing "no registration, no note, left
  for a person" path - unchanged by this task.
* **components/pie-js**: four live entries (`pie-js`/`aaa45156`, `pie-js2`/`ea28256f`,
  `pie-js3`/`1fcde688`, `pie-js4`/`cc238574`) all foreign-absolute before the fix, all corrected.
  `pie-js1`/`6f21908a` was already correct (repaired by hand during `rig-host-68`). `git worktree
  prune -v` in `components/pie-js` afterward: no output, no removals, all five entries unchanged in
  `git worktree list` before and after. Two further orphans (`01638acd`, `3931ac24`) have no admin
  entry at all - the same class of gap as kontrl's, both already known (`rig-host-68` left `3931ac24`
  "as found"), both left alone by `gc`'s existing safe path.
* **libs/php-foundation**: one entry, a *different* wrong shape - absolute with an extra `libs/`
  segment (`.../bd4c78f5-.../libs/php-foundation/.git` instead of `.../bd4c78f5-.../php-foundation/.git`),
  `git worktree list` already showing it `prunable` before this task touched anything. Same fix,
  same result: corrected, no longer prunable, survives `prune -v`.
* **free-llm**: one entry, foreign-absolute (a different room's tree than the one this task itself
  runs in), corrected the same way.
* **components/*, libs/*** beyond the two above: no other project under either directory currently
  has a `.git/worktrees` entry at all, so there was nothing else to check.
* **`sk-worktree gc`, run for real** after all of the above, now walking kontrl, vicus and every
  components/libs project (previously only kontrl and vicus): all seven live entries
  (vicus/`5ff61f5c`, free-llm/`7e80f8e9`, the four pie-js rooms, php-foundation/`bd4c78f5`) are
  unchanged in `git worktree list` afterward. The five already-orphaned directories named above were
  each reported "a tree with no registration and no note, left for a person" and not touched -
  `gc`'s pre-existing, unmodified behaviour for a tree it cannot safely resolve.

### Acceptance

`git worktree prune`, run in `components/pie-js`, `vicus` and `libs/php-foundation` - the three
projects that had a live, foreign-or-malformed entry - now leaves every one of them registered,
proven before and after. `sk-worktree gc`, which used to reach only kontrl and vicus, now reaches
every components/libs project too and, run for real, removed nothing live from any of them.

### Left open, not this task

The two fully-deregistered rooms this task's own fix cannot reach (kontrl's `27193055`, pie-js's
`01638acd`) are a further-along symptom of the same original bug - the admin entry is not merely
wrong, it is gone. Recovering them needs the from-scratch rebuild `rig-host-68` already did once by
hand; doing that blind, again, for a live room, is a separate and riskier piece of work than this
task's acceptance calls for, and is left for whoever owns these rooms to decide is still wanted.
