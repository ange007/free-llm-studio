---
id: rig-canvas-66-a-project-lock-that-outlived-what-it-protected
project: free-llm
source: design
severity: major
evidence:
  - "Owner's own direction, 2026-09-14: a finished task waiting on a merge should release the project;
    and rather than locking a whole project, block only when a file another active branch has already
    changed is about to be changed - or, failing that, check after the fact whether the changes would
    conflict."
  - "What the lock still protects, measured 2026-09-14: **not the tree** - every room has had its own
    `git worktree` since rig-canvas-19 (`worktree: true`, `.worktrees/<cid>/<project>`). **Not the test
    database** - `sk-run --in=<key>` derives `TEST_DB` from the room's own key and gives each worktree its
    own database, its own source, and only shared *dependencies* (sk-run:336, :352, :361). So two of the
    three things the project claim was built for are now isolated by construction."
  - "What it does still protect, and this is the part a file-level lock would not catch: **shared build
    output**. Measured tonight, in pie-js-15's own task file, quoted verbatim from a real run: `Cannot
    find module '@pie-js/core' or its corresponding type declarations` appeared mid-build between two
    runs of an identical command with no source change in between - 'consistent with the concurrent
    agents this repository had tonight rebuilding shared dist/ output', and gone on the next retry. The
    two rooms' *source* files were disjoint. The collision was in `dist/`."
  - "The panel and the bridge disagree about what 'busy' means, right now, in production. The panel
    (`review-server`, dispatch_task) asks the canvas directly and treats only `running|idle|paused|stuck`
    as holding a project - its own comment says 'a finished or errored room does not hold the project - it
    holds a branch, which is the review page's business'. The bridge (`claim_stale`) keeps the claim until
    the conversation is gone, or for `CLAIM_STALE_HOURS` (default **6**) of idle time after its last
    event. So the same finished-awaiting-merge room frees the project instantly for a panel dispatch and
    blocks a Telegram dispatch for six hours."
  - "Explicit release (`release_claims`) happens on merge (either outcome - 'a project stays claimed by
    nobody once its merge attempt is done, success or failure alike'), on handover, on empty-branch
    cleanup, and on room deletion. Finishing and waiting for review is none of those, so on the bridge
    side it falls through to the 6-hour idle path - which is what kept `vicus` locked for hours today
    while `vicus-e2e-60` sat finished and unreviewed (see rig-bridge-65)."
  - "How much parallelism a file-level lock would actually buy, counted against this rig's own open
    backlog: of the eleven open pie-js tasks, **five** (14, 15, 16, 17, 18) name
    `packages/element/src/pie-editor.ts` in their own evidence - the same 4985-line file that `pie-js-16`
    exists to break up. Only 07 (packs/), 19 (rail CSS) and 12/13 (core/export, document) are genuinely
    disjoint. A per-file gate would unlock those and nothing else, until the god-file is split."
  - "The panel does not queue a refused dispatch at all - `dispatch_task` returns 409 and stops. The
    bridge's own path does queue (`queue_task`, 'зайнято: ...'), but its queue is gated on the same
    6-hour claim. So a task refused from the panel is simply dropped on the floor and has to be
    re-dispatched by hand - measured today with pie-js-14."
acceptance: "a room that has finished and is waiting on review or merge no longer blocks the next task in
  the same project from either dispatch path; two rooms whose branches touch the same file are surfaced to
  a person before the merge rather than only at it; and a refused dispatch is either queued or refused with
  the reason and the queue position - proven by dispatching a second task into a project whose previous
  room is finished-unmerged and watching it start, and by running two rooms that do touch one file and
  seeing the overlap reported while both are still working."
generated_by: design
---

# The lock is older than the isolation it was compensating for

When the project claim was written, two rooms in one project meant two agents editing one checkout and one
test database. Neither is true any more - the worktrees are per room and so are the test databases. What
is left shared is the merge target, the git refs, and the dependency/build output the overlay mounts into
every tree. So the claim is now a coarse instrument aimed at a problem that has mostly moved somewhere
else, and it costs real throughput: a finished room that is merely waiting for a person to read its review
holds its whole project for six hours on the bridge side.

Three changes, in the order they should probably be built.

## 1. Release on finish, and make the two halves agree

The panel already treats a finished room as not holding the project; the bridge does not. Pick the panel's
answer - a finished room holds *a branch*, and the branch is the review page's and the merge card's
business, not a reason to refuse the next task - and make `claim_stale`/`projects_taken` say the same
thing. Keep the 6-hour idle path as the fallback for rooms that die without saying so. This is the small,
safe half, and it is what the owner asked for first.

Do not skip the reason the claim existed for merging: two branches off one project still have to be merged
past each other. That is now a real mechanism rather than a hope - `rig-bridge-62` closed today and gives
a conflicting merge a proposed resolution and a person's confirmation instead of a refusal - so accepting
concurrent branches is a smaller bet than it was this morning.

## 2. An overlap detector, not a per-file lock

A per-file lock cannot be pre-emptive: nothing knows which files a room will touch until it touches them,
and the only place that could intercept an edit before it lands is inside the sandbox's own tool call,
which is the wrong side of the wall to be building a scheduler on.

What is cheap and real is *detection*: on each watchdog pass, for the active rooms sharing a project,
intersect `git diff --name-only <base>...<branch>` for each pair. A non-empty intersection is worth saying
out loud - a card in both rooms' topics naming the file - while both are still working and a person can
still choose which one should stop or rebase. At the merge itself, `rig-bridge-62`'s resolver already
handles the collision. Report first; only consider pausing a room if the overlap is real *and* one of the
two is about to merge - and read `/conversations/{id}/pause`'s own semantics before relying on it, because
a paused room that does not resume cleanly is a worse outcome than a conflict that does.

Be honest in the design about what this buys today: with five of the open pie-js tasks all editing
`pie-editor.ts`, overlap detection will mostly *confirm* that they cannot run together until `pie-js-16`
splits that file. That is still worth knowing early rather than at merge - but it is not, on its own, the
thing that unlocks parallelism for this backlog.

## 3. The collision a file check cannot see

Tonight's measured failure - `Cannot find module '@pie-js/core'` mid-build, disjoint sources, a sibling
room rebuilding shared `dist/` - is not a source-file conflict and no amount of per-file accounting would
have caught it. Either each room gets its own build output (the overlay already gives each tree its own
source; the question is what it costs to stop sharing `dist/` and `node_modules/.cache`), or builds within
one project take a mutex. Measure the disk and time cost of the first before assuming the second; a
per-room `node_modules` was rejected earlier for exactly that reason and this is a smaller ask than that
was.

## 4. While at it: a refused dispatch should not vanish

`dispatch_task` returning 409 and forgetting is the reason `pie-js-14` had to be dispatched by hand twice
today. Either queue it the way the bridge's own path does, or return the refusal *with* what it is waiting
for, so the panel can show it as queued rather than as a failed click.

## Status, 2026-09-14: three closed, one measured and deferred

**1. Closed.** `claim_stale()` (`bridge.py`) now releases at once on `execution_status == "finished"`
(covers both `done` and `blocked` outcomes), instead of waiting out `CLAIM_STALE_HOURS`; the idle-hours
fallback is unchanged for rooms that die without reaching a clean `finished`. `projects_taken()` calls
`claim_stale()` directly, so it agrees for free. Verified live: `claim_stale('93547f2e...')` (the real,
currently-stuck `vicus-e2e-60` room, finished six review rounds ago and still unmerged) flipped
`False -> True`, while the two genuinely running rooms (`01638acd` pie-js-15, `2151c8b0` kontrl-16e)
stayed `False` throughout, before and after the live restart of `oh-telegram`.

**2. Closed.** `goal-watch.py` gained `branch_files()`/`active_rooms_by_project()`/`check_overlaps()`,
run once per watchdog pass alongside the existing per-room loop: for goal-tracked rooms sharing a
project and busy (`running|idle|paused|stuck`), it diffs each pair's branch against the project's base
and reports a non-empty intersection into both rooms' own topics - report only, never a pause. Verified
live: `branch_files()` found a real one-file overlap (`packages/element/src/pie-editor.ts`) between two
disposable branches built with git plumbing only (no checkout, no change to any live branch);
`check_overlaps()` end-to-end (fake goal rows, cids that map to no real conversation) reported once and
was silent on a second identical pass (the dedup marker); the two real running rooms were included in
the scan and correctly received nothing, since neither's real branch overlapped anything. A full live
pass of the patched `goal-watch.py` afterward completed with no error.

**3. Measured, not fixed - filed as its own task**
(`docs/TASKS/proposed/rig-host-68-a-worktree-key-sk-run-validates-and-then-ignores.md`). The investigation
found a different and more severe gap than this item assumed: for a *component* package (pie-js and
everything under `components/`/`libs/`), `sk-run`'s `tool_run()` - the function every
`run_npm_script`/`install_deps` call actually reaches - validates that a worktree named by `--in=<key>`
exists and then never uses it, always building against the canonical checkout and one node_modules volume
shared by every task that has ever touched that package. That is a host-level, security-sensitive script
gating every project's build/test path, not a same-pass fix. Separately, the one concrete failure this
item's own evidence quoted (`Cannot find module '@pie-js/core'`, pie-js-15) came from `npm run
verify:release`, which is not on `sk-run`'s allowlist at all - so it ran directly in the room's own
sandbox, where `node_modules` and `packages/*/dist` are, as far as this investigation found, genuinely
per-room already (confirmed live: room `01638acd`'s own worktree has its own real, agent-installed
`node_modules`, workspace-linked with relative symlinks that never leave that worktree). Disk cost of
full per-room duplication was measured too: `nodedeps_pie-js` is 245.8MB, and the app host has only
5.3GB free - a real constraint against blind duplication, and part of why the follow-up task's own
recommendation leans toward reusing a room's *existing* `node_modules` rather than copying volumes.

**4. Closed, via the explicitly-permitted fallback.** Wiring the refusal into `bridge.py`'s own queue
was considered and rejected: `dispatch_task`'s rooms and `start_conversation`'s rooms are tagged
differently (`dash_tasks()`'s `task_file_of()` recognises a room by the panel's own
`source=panel-dispatch`/`task`/`project` tags specifically), so a room the bridge's queue produced would
look permanently undispatched to the panel even while genuinely running - reconciling that safely is its
own scoped change, not a same-pass addition. Both 409 sites in `dispatch_task` now carry a `blocked_by`
object (`project`, `task`, `cid`, `status`) beside the unchanged `error` string. Verified live against the
real situation this task describes: dispatching `pie-js-16` into `components/pie-js` right now (`pie-js-15`
genuinely running as `01638acd`) returned, before the patch, only the error sentence; after installing and
restarting `review-server`, the identical real request also returns
`"blocked_by": {"project": "components/pie-js", "task": "pie-js-16-...", "cid": "01638acd", "status":
"running"}`.

Left open: item 3's actual fix (see `rig-host-68`). This file stays out of `docs/TASKS/done/` until that
lands or is explicitly closed as its own task.

## Closed 2026-09-14: item 3 resolved by `rig-host-68`

`rig-host-68` (`docs/TASKS/done/rig-host-68-a-worktree-key-sk-run-validates-and-then-ignores.md`) found a
different, more severe version of this item's collision than item 3 assumed, verified it live, and fixed
it. `sk-run`'s `tool_run()` - the function every `run_npm_script`/`install_deps`/`run_e2e` MCP call for a
`components`/`libs` package actually reaches - validated a `--in=<key>` worktree and then silently
discarded it, always building against the canonical checkout plus one `nodedeps_<pkg>` volume shared,
writable, by every task that has ever touched that package. That is exactly the class item 3 named - shared
build output invisible to any per-file check - just one layer upstream of where item 3 looked for it.

Re-verified directly against the live host today (`ssh root@192.168.1.247`, not assumed): `/usr/local/bin/
sk-run` and the repo mirror `devtools-stacks/app-host-scripts/sk-run` are byte-identical
(md5 `de76525f7412d146013e6c9672464d59`, both dated the same patch). Reading the live code confirms
`rig-host-68`'s own description: `call_source()` (sk-run:104-106) returns the room's own tree for a
component when `WT_DIR` is set, `tool_run()` (sk-run:111-168) mounts that tree over the package's own path,
and `node_modules` follows the tree - the room's own when it has one, otherwise the shared volume mounted
`:ro` so no room's writes can land in another's, with `install` as the sole exception, writing into the
room's own tree. Build output (`dist/`) lives inside that same bind-mounted tree, so it is never shared
either - this is the first of item 3's two options ("each room gets its own build output"), not a mutex,
and it shipped at no measured disk cost (`nodedeps_pie-js` unchanged at 245.8MB, `df` unchanged).

This resolves item 3 for the path where real cross-room build-output sharing existed. It also narrows what
item 3's own quoted failure (`Cannot find module '@pie-js/core'`, pie-js-15, from `npm run verify:release`)
actually was: that command is not on `sk-run`'s allowlist at all, so it never went through the shared
canonical path above - it ran directly in the room's own sandbox, where `node_modules` and `dist` were
already confirmed per-room by construction (own git worktree, workspace-linked with relative symlinks,
`tsBuildInfoFile` a relative path). `rig-host-68` could not confirm the original quoted failure was a
cross-room collision at all, and offered intra-room build ordering (`prepare.mjs`) as the more likely
cause - but that would be a flake within one room's own build, not the cross-room "collision a file check
cannot see" this item is about. For that class, every place this investigation found actual cross-room
build-output sharing (the `sk-run` component path) is now fixed and live-verified through the real
ServerKit MCP path with two disposable worktrees on distinct branches; every place it checked for sharing
and found none (the room's own direct-bash build path, kontrl/vicus via docker-compose) was confirmed
already isolated, not assumed.
