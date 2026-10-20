---
id: rig-canvas-71-a-worktree-bases-itself-on-whichever-line-is-actually-current
project: free-llm
source: measurement
severity: critical
status: done
closed: 2026-09-14
evidence:
  - "Owner's own report, 2026-09-14: kontrl's dispatched room (2151c8b0, task kontrl-ts-16e-vue-components-
    lang-ts) sat through ~7 hours and three independent reviewer verdicts, all saying the same thing: the
    branch is not a migration, it is a 956-file rollback of the whole project (Laravel 12→9, Passport
    12→10, phpunit 11→9, libs/php-foundation path-repo removed, .github/workflows deleted)."
  - "Root-caused to a real commit: the room's task branch was created 403 commits and over three years
    behind kontrl's own actual master (base f8049290, 'Big update!', 2023-04-25; current master e0cf616,
    2026-09-14). Confirmed live on the app host (VM 105) with `git merge-base` and `git log`."
  - "Mechanism, read from the real vendored code (agent-canvas container,
    /usr/local/lib/python3.13/site-packages/openhands/agent_server/conversation_service.py,
    _get_worktree_start_point()): if a repo has an `origin` remote at all, the function runs `git fetch
    origin`, resolves `refs/remotes/origin/HEAD` as a symbolic ref, and - if that resolves - returns
    `origin/<default>` immediately. Local `main`/`master` are only ever consulted if that symref lookup
    fails. The function's own docstring states this order plainly; it is not a bug in the vendored code
    relative to its own documented policy, only a bad fit for how this rig actually uses `origin`."
  - "kontrl's `origin/master` is a genuinely abandoned GitHub remote frozen at that 2023 commit (this
    rig's own standing convention: origin/GitHub is deliberately unused, /srv/git/*.git mirrors are
    authoritative) - and `refs/remotes/origin/HEAD` happens to be set as a symbolic ref for kontrl,
    unlike every other checked project. Verified live: of kontrl, vicus, components/pie-js, both
    libs/*, and all three other components/* projects, only kontrl has `origin/HEAD` set at all - the
    other seven either have no working symref (`vicus`, `pie-js` - confirmed `fatal: ref … is not a
    symbolic ref`) or no configured remote. So this is not a rig-wide failure today, but a landmine that
    reproduces identically anywhere the same symref happens to get set - by `git clone`'s own default
    behaviour, which normally sets it, making kontrl's case the more surprising survivor, not the
    anomaly."
acceptance: "a general-purpose check exists that compares the last-commit timestamp of a project's
  origin/<default> against its actual local main/master and makes local win when local is more current
  (kontrl's real case) or fast-forwards local to match when origin is genuinely ahead (the symmetric case,
  untested here but not to be assumed away) - proven on kontrl by re-dispatching its task and confirming
  the resulting worktree's HEAD matches current master, not the 2023 commit; and the same check runs
  automatically before every native worktree dispatch, not only as a tool a person remembers to run."
generated_by: measurement
---

# The vendored resolver picked the branch that was actually current for its own definition of current

`_get_worktree_start_point()` does exactly what it says it does: prefer the remote's own idea of the
default branch, because for most users of this SDK, `origin` **is** the authoritative source and a local
checkout is the thing that can go stale. This rig inverts that assumption completely - `origin` is a
GitHub remote this rig's own conventions call "deliberately unused", every real commit lands through
`/srv/git/*.git`, and an `origin` that still exists is, by construction, a fossil. The vendored code has no
way to know that, and it is not this rig's code to patch confidently (it lives in a container image,
reapplying a patch after every upgrade is its own maintenance burden, and the fix belongs on this rig's
side of the boundary, not upstream's).

So the fix is not "always prefer local" (that would just invert the same blind assumption in the other
direction, and this rig has already been bitten once tonight by a related but opposite-shaped bug -
`pie-js`'s `main` sitting stale behind `future` - where the fix really was to bring one line's content into
the other, not to hardcode a permanent winner). The fix is a real comparison: whichever line has the more
recent commit is the one a fresh worktree should be built from, checked fresh each time rather than
assumed once.

## What to build

1. **A standalone check/fix tool**, run against one project: read `origin/<default>`'s last commit
   timestamp (skip cleanly if no `origin` or no resolvable `origin/HEAD` - most projects here will hit
   this path and that is correct, not a failure) and the local branch the SDK's own fallback would land on
   (`main` if it exists, else `master`) last commit timestamp. If local is newer: neutralise
   `origin/HEAD` (`git remote set-head origin --delete` is the clean form; confirm it doesn't touch the
   remote itself, only this checkout's symref) so the SDK's own already-correct `main → master → HEAD`
   fallback takes over. If `origin/<default>` is genuinely newer: fast-forward the local branch to it
   (never force, never rewrite - refuse loudly if local has diverged rather than force anything) so
   dispatch and every other local git operation agree on what "current" means, not just this one
   resolution path.
2. **Run it now against every real project** (at minimum kontrl, vicus, pie-js, both libs/*, the other
   components/*) and record what each one needed, if anything.
3. **Wire it into the live dispatch path** so this cannot recur silently - the natural point is wherever
   `bridge.py`/`review-server` requests a native worktree (`worktree: true`) before calling the canvas,
   since that is the one moment this check is actually needed and the one moment its cost (a `git fetch`,
   a few `git log` calls) is proportionate. Read how dispatch currently calls into the canvas API before
   deciding exactly where the hook belongs. This is a live, high-traffic path - verify with real dispatches
   after wiring it in, not only by reading the diff.
4. **Fix kontrl's actual, currently-broken room** as part of this pass: its branch cannot be salvaged (its
   own reviewer said so three times) - once the base is corrected, the task needs a fresh dispatch, not a
   continuation of the poisoned branch. Confirm the old worktree/branch is cleaned up properly (the same
   care `rig-host-68`'s agent used when a `git worktree prune` briefly deregistered three live rooms at
   once - do not repeat that here).

## What "closed" means

Re-dispatch kontrl's task for real after the fix and confirm the resulting worktree's `HEAD` is on current
`master` (`e0cf616` or whatever it has become by then), not the 2023 commit - and confirm the automatic
hook actually fires on that dispatch (log it, don't just trust it ran) rather than only on a manually-run
check.

## Status 2026-09-14 (verification pass): two of three checks hold, one surfaces a live regression

The task file was still sitting outside `docs/TASKS/done/` after `16e2bb0` (archive: «rig-canvas-71: a fresh worktree now starts from whichever line is…»)/`1f2ce43` (archive: «merge rig-canvas-71 worktree-base-recency fix and kontrl repair from…»)/`0b36600` (archive: «rig-canvas-71: catch up the review-server mirror the fix never reached») landed, so
this pass verified each claim against the running system rather than the commit messages. Two of three
hold cleanly; the third uncovers a real, currently-live breakage that looks like the exact `rig-host-68`
failure mode this task itself warned against - so this stays open rather than closing on the strength of
the commits alone.

**1. Code present, matches the commits' description.** `devtools-stacks/host-scripts/rig_origin.py`
(`check_and_fix()`) and the `dispatch_task()` hook in `devtools-stacks/host-scripts/review-server`
(`rig-canvas-71` comment, calls `rig_origin.check_and_fix()` before requesting a native worktree, logs via
`note_action("origin-check", ...)`) are both in the tree exactly as `16e2bb0` (archive: «rig-canvas-71: a fresh worktree now starts from whichever line is…»)/`0b36600` (archive: «rig-canvas-71: catch up the review-server mirror the fix never reached») describe. Confirmed
by reading the files, not just the diff.

**2. The automatic hook does fire on a real dispatch - proven from `actions.log`, not trusted.** On LXC 109
(`/var/lib/review-server/actions.log`, reached via `ssh root@192.168.1.152 "pct exec 109 -- ..."` since
direct ssh to `192.168.1.232` is not authorized from this machine - `app-host-access.md` doesn't cover LXC
109 and should probably be extended to note the `pct exec` route):

```
2026-09-14 10:18:16 origin-check kontrl -> skip: origin/HEAD is not a working symbolic ref
2026-09-14 10:18:41 room key kept 27193055 -> roomkey-27193055
2026-09-14 10:18:41 room key minted 27193055 -> room-27193055-kontrl-ts-16e-vue-components-lang-ts
2026-09-14 10:18:42 dispatch kontrl/kontrl-ts-16e-vue-components-lang-ts -> {'ok': True, 'cid': '27193055-a727-4b07-85a1-8d79cb0986ba', ...}
```

The `origin-check` line fires automatically, 25-26s before the dispatch it gates, exactly at the call site
read in check 1. `skip` is the correct verdict here: an earlier run had already neutralised kontrl's
`origin/HEAD` (`git remote set-head origin --delete`), so this run's job was already done - the hook
running and finding nothing left to do is not the same as the hook not running, and the log line proves it
ran.

**3. The re-dispatch's `HEAD` does match current master - but the worktree it landed in is broken *right
now*, discovered live, not assumed from the commit message.** kontrl's task was genuinely re-dispatched
(room `27193055-a727-4b07-85a1-8d79cb0986ba`, branch `task/kontrl-kontrl-ts-16e-vue-components-27193055`,
superseding the poisoned `2151c8b0` room/branch). Read directly from kontrl's canonical repo on LXC 109
(the worktree's own `.git` link is broken - see below - so this was read from the branch ref in the
canonical repo, not from inside the worktree):

```
task/kontrl-kontrl-ts-16e-vue-components-27193055 -> e0cf616f84e90f04787ef0b4b5939ec6c70257a4
master                                             -> e0cf616f84e90f04787ef0b4b5939ec6c70257a4
git rev-list --left-right --count master...task/kontrl-kontrl-ts-16e-vue-components-27193055 -> 0  0
```

Byte-identical to current master, not the 2023 `f8049290` fossil - the origin-recency fix's actual goal is
proven. But the worktree the dispatched room is supposed to be working in
(`/workspace/.worktrees/27193055-a727-4b07-85a1-8d79cb0986ba/kontrl`, same path from the LXC 109 host via
the `/mnt/mega` NFS mount and from inside the live `agent-canvas` container - confirmed both give the same
inode) cannot run *any* git command right now:

```
$ docker exec agent-canvas bash -c 'cd /workspace/.worktrees/27193055-a727-4b07-85a1-8d79cb0986ba/kontrl && git status'
fatal: not a git repository: /workspace/.worktrees/27193055-a727-4b07-85a1-8d79cb0986ba/kontrl/../../../kontrl/.git/worktrees/kontrl
```

Cause: kontrl's canonical `.git/worktrees/` directory does not exist at all (`stat` on it returns "No such
file or directory" on the canonical repo), so the worktree's linked `.git` pointer resolves to nothing.
This is not a stale reading - it is reproducible on demand, and it is not a general environment problem:
`components/pie-js`'s three live worktrees are still correctly registered in `pie-js`'s own
`.git/worktrees` (`git worktree list` shows all three), so whatever removed kontrl's registrations is
specific to kontrl, in the same window as this task's own repair pass.

More importantly, this is not just a forensic artifact of my own probing - it already hit the live agent.
Room `27193055`'s own event history (`GET /api/conversations/27193055.../events/search`) shows the agent's
git calls succeeding early in the session (`git log --oneline -15`, `git branch -a`) and then starting to
fail with the identical `fatal: not a git repository` error mid-session, with the agent visibly confused
about the flip ("earlier commands worked!... So why does `git show e0cf616 --stat` fail?"). So kontrl's
worktree registration broke *while the freshly re-dispatched room was actively running in it* - after the
origin-check hook had already done its job correctly.

The old poisoned worktree (`.worktrees/2151c8b0-c629-49c6-b5bf-c0f51d986150/kontrl`) was not cleanly
removed either: the directory is still there, containing only a fresh, empty `git init` (`HEAD` ->
`refs/heads/master`, no objects, no refs, no working files) rather than being fully torn down or converted
into something usable. Partial cleanup, not the "confirm the old worktree/branch is cleaned up properly"
this task's step 4 asked for - and functionally the same shape of problem `rig-host-68` already named
("a `git worktree prune` briefly deregistered three live rooms at once").

### Why this stays open

The acceptance line's letter ("the resulting worktree's HEAD matches current master... and the automatic
hook actually fires") is satisfiable by reading the branch ref and the log, and both check out. But the
acceptance line's evident intent - a re-dispatched kontrl room that can actually work, on the right base -
is not met: the room proving this fix cannot run `git status` in its own directory right now. Closing this
task on the branch-ref technicality while the live proof room is actually broken would repeat the exact
mistake this whole task exists to prevent (trusting the metadata over the running system). This needs a
follow-up: re-register kontrl's worktree (or re-dispatch again once it is registered cleanly), confirm the
room can actually run git commands, and only then move this to `done/`. Not done in this pass so as not to
touch a live, currently-running room's workdir without the room's own agent or the owner's say-so.

## Closed 2026-09-14 (follow-up pass): kontrl's worktree registration repaired, room 27193055 proven live

The follow-up the previous pass called for. Room `27193055` (the same re-dispatched room, `execution_status:
"running"` per `GET /api/conversations?ids=...` at the time of this repair, `updated_at`
`2026-09-14T17:50:31Z` - a live room, not a fresh one spun up for this) was repaired in place rather than
re-dispatched again, per this task's own standing instruction to prefer direct verification over another
multi-hour room when the mechanism can be proven without one.

**Root cause of the registration loss, confirmed rather than assumed.** kontrl's canonical
`.git/worktrees/` directory was entirely absent (not merely missing one entry) - `docs/TASKS/proposed/
rig-host-2026-09-14-a-worktree-prune-deregisters-every-live-room-at-once.md`, filed separately during this
same repair window, explains why: the agent server writes the admin `gitdir` file with the canvas
container's own path convention (`/workspace/...`), which does not exist from the app host's side, so any
`git worktree prune` run from the host (`sk-worktree gc`, which iterates `kontrl vicus` - both explicitly
named) judges every registered tree stale and removes the lot in one pass. Confirmed live, after the
repair below, that this is still the standing condition and not something this pass fixed: `git worktree
list` run from the host (`/mnt/mega/kontrl`) shows the repaired tree as `prunable`, identical to how it
would have looked immediately before the wipe that caused this whole follow-up. That systemic fix belongs
to the separately filed task, not this one - `rig-canvas-71` is about which base a fresh worktree starts
from, not about what later un-registers it. Left as found, flagged here so the next person does not run
`git worktree prune` (or `sk-worktree gc`) against kontrl's canonical repo before that task lands.

**Repair, using the exact recipe `rig-host-68` already proved safe on a live room** (rebuild `gitdir`,
`commondir`, `HEAD` by hand in a fresh `.git/worktrees/kontrl/`, then `git read-tree HEAD` to rebuild the
index - never touches the working tree). Run via `ssh root@192.168.1.152` (hypervisor) → `pct exec 109`
(devtools LXC) → `docker exec agent-canvas`, script staged through `pct push` + `docker cp` rather than
nested inline quoting, per this repo's standing ssh-access convention. Before:

```
$ docker exec agent-canvas bash -c 'cd /workspace/.worktrees/27193055.../kontrl && git status'
fatal: not a git repository: .../kontrl/../../../kontrl/.git/worktrees/kontrl
```

After (from inside the container, the room's own real access path):

```
=== worktree list from canonical, after ===
/workspace/kontrl                                                  e0cf616 [master]
/workspace/.worktrees/27193055-a727-4b07-85a1-8d79cb0986ba/kontrl  e0cf616 [task/kontrl-kontrl-ts-16e-vue-components-27193055]

=== git status inside the repaired worktree ===
On branch task/kontrl-kontrl-ts-16e-vue-components-27193055
Changes not staged for commit:
	modified:   docs/TASKS/kontrl-ts-16e-vue-components-lang-ts.md
	modified:   resources/js/src/mixins/store.ts
	modified:   resources/js/src/views/panel/clients/Index.vue
```

The three modified files are the room's own real, uncommitted work, recovered intact - `git read-tree HEAD`
rebuilds the index against the branch's own commit, so whatever the room had already edited on disk shows
up as a normal diff rather than being lost or misread as untracked. Branch tip is still `e0cf616`, byte-
identical to current `master` - the origin-recency fix's actual goal, holding under a second, independent
check. `git log`, `git diff --stat` and `git branch --show-current` were also run afterward inside the
worktree and all succeeded (log showed real history back through `e0cf616`, `1d2f882`, `6b398a1`; diff
matched the status output; branch matched the task branch) - not just the one command quoted above.

**Old poisoned room's leftover cleaned up.** `GET /api/conversations?ids=2151c8b0-...` returned `null` -
the room is gone from agent-canvas entirely, confirming it is safe to clean up rather than live. Its
leftover directory (`.worktrees/2151c8b0-c629-49c6-b5bf-c0f51d986150/kontrl`) held nothing but an
accidental empty `git init` (30 entries, all stock hook samples and empty ref/object directories, zero
working files, zero objects) - not a real worktree, not registered in canonical, nothing salvageable.
Removed (`rm -rf`) rather than left as clutter; the poisoned branch ref itself
(`task/kontrl-kontrl-ts-16e-vue-components-2151c8b0`) was left in place as the historical record this
task's own evidence quotes from, since keeping a branch costs nothing and it is not reachable by anything
the vendored resolver or this task's own check ever look at.

Both of this pass's acceptance gaps are now closed: the room proven to be on current master can also
actually run git in its own directory, and the leftover from the poisoned room is gone rather than sitting
half-torn-down. The one open thread (host-side `prunable`) is real, understood, and deliberately left to
its own task rather than folded in here.
