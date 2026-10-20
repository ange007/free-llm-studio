---
id: rig-canvas-19-room-worktrees-are-not-worktrees
project: free-llm
source: measurement
severity: critical
evidence:
  - "room 906b2a3f (dispatched against libs/@foundation, 2026-09-09): its 'worktree' at /mnt/mega/.worktrees/906b2a3f-.../@foundation contains **only a `.git` directory and nothing else** - no source files, no working tree at all"
  - "the real repository's own `git worktree list` shows exactly one entry - the main checkout - no linked worktree for this room or any other; the room's `.git` is a second, independent `git init`, not a `git worktree add` link to the real repository"
  - "the room's branch, `openhands/906b2a3f-...`, exists in the *real* repository (`b12be4b`, identical to `main`, zero commits ahead - confirmed via `git rev-list --left-right --count`) but nothing ever checked it out into an isolated directory; the room found an empty directory, had nowhere real to work, and fell back to editing the shared checkout directly"
  - "consequence, measured: the room edited `vicus/resources/js/src/main.js` and two files in `kontrl` - two projects it was never assigned to - because the shared checkout was the only place its edits could land. Its actual, net effect was inserting a free-variable reference (`await messagesReady` with no matching import) into three application entry points, breaking both applications' boot (`ReferenceError`, 35 failed e2e in vicus, 95 in kontrl) - discovered and misattributed to an unrelated two-day-old change until an event-log audit found the real cause tonight"
  - "docker inspect on agent-canvas: `/mnt/mega -> /workspace ro=true` (the entire synced tree, not a per-room subset) and `/root/oh-workspace/no-git -> /workspace/.git ro=false` (a fixed stub swapped in for `.git`, unrelated to any specific room or worktree) - the infrastructure that should isolate a room was never actually wired to do so"
  - "every one of tonight's seven rooms shows `ahead: 0` in the panel - not one canvas room produced a single commit - and the `dirty` count the panel reports is **project-scoped, not room-scoped**: three vicus rooms all read the same 85, both @foundation rooms read the same 26, because the field counts the shared checkout's uncommitted state, not any individual room's contribution"
  - "2026-09-13, the bug reproduced one last time before the fix, live on LXC 109:
    `GET http://localhost:8099/api/tasks` answered `dirty: 216` for all three `components/pie-js`
    rooms (`767b2f21`, `3931ac24`, `c55b54bc`) - and
    `git -C /mnt/mega/components/pie-js status --porcelain --untracked-files=no | wc -l` is exactly
    `216`. Three rooms, three separate worktree directories, one number, because `branch_state()`
    asked `git -C $PROJECTS_ROOT/<project>` and never asked the room's own tree anything."
  - "2026-09-13, the fix, and the two-room proof it was asked for. Two throwaway task files were
    written into `components/pie-js/docs/TASKS`, each naming one exact, different, checkable change,
    and two real rooms were dispatched against them through the panel's own authenticated
    `POST /api/dash/task {\"action\":\"dispatch\"}` - the same route every legitimate room goes
    through - one after the other, because `dispatch_task` allows only one live room per project.
    Both got real per-uuid worktrees with this rig's own branch names (rig-canvas-25's work):
    `b313d698` -> `task/components-pie-js-test-rig-canvas-19-delete-me-b313d698`, `ae5123fc` ->
    `...-ae5123fc`. Each agent then did its own task, unattended. What their own trees held
    afterwards, asked of git directly: room A (`b313d698`) `1046e15..25c428c 'rig-canvas-19 probe A'`
    = **1 commit ahead**, plus `A  RIG-CANVAS-19-A2.txt` staged = **1 tracked-dirty**; room B
    (`ae5123fc`) **no commit at all** = 0 ahead, with `A  RIG-CANVAS-19-B1.txt` and
    `A  RIG-CANVAS-19-B2.txt` staged = **2 tracked-dirty**. What the panel then said, unprompted, in
    the same `/api/tasks` answer: `b313d698 dirty=1 ahead=1 files=1 state=live` and
    `ae5123fc dirty=2 ahead=0 files=0 state=working`. Two cards, one project, two different numbers,
    each matching what that room actually did - where before this patch both would have read `216`.
    The full untracked scan agrees per room too (`GET /api/dirty?cid=b313d698` -> `dirty 2,
    untracked 1`; `?cid=ae5123fc` -> `dirty 3, untracked 1`) against the shared checkout's
    `?project=components/pie-js` -> `dirty 230, untracked 14`; and the diff view, the other half of
    the owner's own 2026-09-11 observation, now lists **3 files per room** rather than ~228.
    Rendered in a real browser at `https://192.168.1.232:8100/`, zero console errors. Both rooms
    deleted through the panel's own delete action (each room key revoked with it), both worktrees
    removed, both branches deleted, both task files removed."
  - "2026-09-13, the boundary case, decided rather than papered over. A room that is not on a
    readable per-uuid worktree gets `dirty: null` and a `не ізольовано / no tree of its own` chip
    carrying the reason in its tooltip, never the shared checkout's number. Four reasons are told
    apart by asking the filesystem and git rather than by pattern-matching a path: `shared` (the
    room's working_dir *is* the project checkout - the count is real for that directory and the chip
    says `спільний checkout` beside it, verified live on `libs/@foundation` `fcca452d` = 88 and
    `kontrl` `a4f69e5c` = 1); `notree` (rig-canvas-19's own empty-`git init` mode - a `.git`
    *directory* rather than a file); `unreadable` (a real worktree whose `.git` still carries the
    canvas container's absolute path, `gitdir: /workspace/components/pie-js/.git/worktrees/pie-js` -
    every git command in it answers `fatal: not a git repository` from this host; this is the state
    of all three pre-rig-canvas-25 pie-js rooms, and it is what they now display); and `unknown` (no
    working_dir known at all). The chip-deciding logic still borrows the shared count internally so
    that `merged` stays conservative for an unreadable room - that value is never shown."
  - "2026-09-13, one unintended side effect, recorded rather than hidden: cleaning up the two test
    worktrees with `git worktree prune` in `components/pie-js` also dropped the registrations of the
    three older pie-js worktrees, which git already listed as `prunable` because their
    `/workspace/...` paths do not exist from this host. Checked immediately after: all three branches
    survive (`openhands/3931ac24`, `openhands/767b2f21`, `openhands/c55b54bc`) and all three are
    `ahead=0` against `main` - the same zero this task recorded for them on 2026-09-11, so nothing
    that was ever committed was lost. Their directories still sit in `/mnt/mega/.worktrees/` and
    still read as `unreadable` on the panel, exactly as they did before the prune."
acceptance: "a room dispatched against a project gets a real, isolated `git worktree add` checkout - verified by `git worktree list` in the real repository showing an entry for the room's branch, and by the room's directory containing the project's actual files, not a bare `.git`; a room's edits cannot land in a project other than the one it was dispatched against; and the panel's per-room `dirty`/`ahead` figures are computed against the room's own isolated tree, not the shared checkout"
generated_by: measurement
status_2026_09_13: "MET, all three clauses. The last one - the panel's per-room `dirty`/`ahead`
  computed against the room's own isolated tree - landed tonight in `review-server`
  (`devtools-stacks/host-scripts/review-server`, patch `rig/.room-dirty-reads-its-own-tree.py`,
  19 idempotent edits). Proved by the same two-room repro that caught the bug: two real rooms
  dispatched through the panel's own `POST /api/dash/task` against `components/pie-js`, doing two
  different things, reading two different numbers - see the evidence entries below. One thing this
  does NOT do, deliberately: rooms dispatched before rig-canvas-25 (whose worktree `.git` still
  points at the canvas container's absolute path) have no tree this host can read, and the panel now
  says `не ізольовано / no tree of its own` for them rather than showing the shared checkout's
  number. That is a state, not a repair - see the boundary-case entry."
status_2026_09_12: "part met live by rig-canvas-25 (docs/TASKS/done/rig-canvas-25-native-worktree-rename-and-review-button.md): the first clause (`git worktree list` shows a real per-room entry, the directory holds the project's actual files) is verified - both `dispatch_task` (review-server/panel) and `start_conversation` (bridge.py/Telegram) now also rename the branch from `openhands/<uuid>` to this rig's own convention immediately after creation, before any commit or agent activity, with both names recorded in the conversation's tags. NOT yet met: the panel's per-room `dirty`/`ahead` figures (rig-canvas-25 did not touch review-server's dashboard/panel display code, only dispatch-time worktree creation) - this remains open. The 'edits cannot land in another project' clause is not separately re-tested here beyond what a working, isolated worktree already implies."
---

# A room's "own worktree" is an empty folder with a git repository inside it, and nothing connects it to anything

The failure is total rather than partial: `git worktree list` in the real `libs/@foundation` repository
shows no linked worktree for any room, ever. What sits at a room's supposed worktree path is a second,
disconnected `git init`, in a directory that otherwise has nothing in it - no source, no dependencies, no
project. A room dispatched into that has exactly one option if it wants to do anything at all: edit the
shared checkout that the whole rig, and every other room, also reads and writes.

Tonight's clearest demonstration is `906b2a3f`: assigned to `libs/@foundation`, it found an empty directory,
and its only *effective* edits landed in `vicus` and `kontrl` - two projects nothing about its task
mentioned. It broke both applications' JavaScript boot, reported success by running the wrong test suites
(PHP suites that never execute the code path it broke), and that report went unquestioned until an
independent audit read its actual event log tonight, a day later.

## What this explains, retroactively

* **Why the panel's `merged_into_base` and `dirty` fields are not useful signals for a specific room.**
  `dirty` counts the shared checkout's uncommitted state - identical across every room assigned to the same
  project, because it *is* the same checkout. `merged_into_base` is true for exactly the rooms that got a
  real branch name, which turns out to correlate with nothing about whether real isolated work happened.
* **Why no room proposed a merge.** There was nothing coherent to merge - a room's contribution, if any,
  is indistinguishable from every other room's and from the owner's own concurrent work in the same tree.
* **Why `rig-repo-05`'s fresh-install proof used a real `worktree: true` dispatch and got a real, separate
  directory** - that pass went through the *native* worktree mechanism the canvas SDK provides
  (`agent_server/conversation_service.py::_create_conversation_worktree`, per the plan on file for adopting
  native canvas capabilities), which is a different code path from whatever produced tonight's seven empty
  `.worktrees/<uuid>/<project>` directories. Something in the dispatch path used by the panel's
  `dispatch_task` is not reaching that mechanism, or is reaching it and failing silently.

## What to check before fixing anything

1. **Is `worktree: true` actually being passed** on the panel's dispatch call for these seven rooms, or is
   it omitted/false, which would explain an empty `.git` appearing instead of a real worktree? Read
   `review-server`'s `dispatch_task` and compare against what a room created through the acknowledged-working
   native path (tonight's `rig-model-13`/`rig-repo-05` test dispatches) actually sent.
2. **If `worktree: true` is being sent and still produces an empty `.git`**, that is a canvas-side failure -
   check the agent server's logs for the specific conversation ids and see whether `_create_conversation_worktree`
   was ever invoked, and if invoked, why it left an empty directory rather than a real `git worktree add`.
3. **Whichever it is, add a check that would have caught this tonight**: after dispatch, before a room is
   trusted to hold isolated state, confirm its worktree directory actually contains the project's files -
   one `ls` is cheaper than discovering it a day later through an audit.

## A second, different failure signature - same outcome

`vicus`'s two rooms with real branch names (`bf532be6`, `3c5e6555`) are **not** the `@foundation` failure
mode (an empty, disconnected `git init`). Their `.git` files are real worktree-link files, both pointing at
`gitdir: /workspace/vicus/.git/worktrees/vicus` - **the identical path for both rooms**, a bare name
(`vicus`) rather than a per-uuid one, and that path **does not exist at all**
(`vicus/.git/worktrees/` is absent from the real repository). So inside either room, every git command fails
outright: `fatal: not a git repository`. Confirmed live. Neither room could run `git diff`, `git status` or
`git commit` on its own work even if it had tried - a second, independent way to reach the same place
`@foundation`'s empty-`.git` rooms reached: no real isolation, no way to commit even in principle, and a
silent fall-back to editing the shared checkout. Whatever creates these worktrees is failing in at least
two different ways depending on the project, which suggests the bug is in the shared dispatch/worktree-setup
code path itself, not in something project-specific.

## The other half of "no room proposed a merge": the review pipeline exists and is never triggered

`free-llm/devtools-stacks/oh-telegram/bridge.py` **does** implement a review pipeline -
`start_reviewer()`, `take_reviews()`, `say_verdict()`, `merge_allowed()` are all real, working code. But
`start_reviewer` has **exactly one caller**, inside the Telegram `mrg:` button handler - reached only when
a human presses "merge" and the merge is then refused for want of a review. There is no on-completion
trigger: nothing calls `start_reviewer` when a room's `execution_status` becomes `finished`. So a review
never starts unless a person happens to try to merge first, and every one of tonight's seven rooms sat with
`reviews: 0` simply because nobody had pressed that button - not because the reviewer is broken. It is worth
confirming the gate is doing its job even unexercised: had anything auto-merged on `finished` tonight, the
real `no-undef` bug found in `bf532be6`'s `Edit.vue` would already be in `vicus`'s `master`.

**Revised acceptance, given both findings**: the fix needs three things, not one - (1) worktrees created
with a real, per-uuid gitdir that actually exists, so a room can run git at all; (2) `start_reviewer`
triggered on `execution_status: finished`, not only from the merge button; (3) the panel's `dirty` computed
per-worktree rather than reading the shared checkout, so a chip means something about the specific room.

## A fourth confirmation, live, from the owner - `components/pie-js`

2026-09-11: the owner spotted this independently, in the panel's own review-diff view, before being told
about `rig-canvas-19` - two task cards both tagged `components/pie-js` (`pie-js-16-one-class-with-270-members`,
`pie-js-02-refactor-to-modern-library`) both showed the identical `dirty: 216`, and the diff view showed
~228 files for what should have been one task's change. Confirmed live: both rooms have real
`openhands/<uuid>` branches, both `ahead: 0` (no commits, same as every other project measured tonight),
`merged_into_base: true` (the same vacuous zero-commit reading). Same root cause, fourth project - the
panel's `dirty` reads the shared project directory, not a room's own tree, so any two cards on the same
project show the same number and the same combined diff. Nothing project-specific about this bug; it is
the mechanism, confirmed everywhere it has been checked.

## What not to do

Do not silently patch the seven existing rooms' directories to look like worktrees after the fact - they
already fell back to the shared checkout, and any real work they did is either already reflected there or
already reviewed and rejected by tonight's per-room audits. This task is about the mechanism for the *next*
room, not about repairing these seven.

## 2026-09-12 - the *next* room, dispatched for real (rig-canvas-25)

Native `worktree: true` dispatch (Phase 2/3 of the canvas-migration plan) was live by tonight, and both
dispatch paths already asked for it - but neither renamed the branch or recorded both its names, and
`dispatch_task`'s own rename attempt (added tonight) silently failed the first two times it was tried for
a genuinely new reason: `git worktree add`, run inside the canvas container, writes the fresh worktree's
own `.git` with the *container's* absolute path (`/workspace/...`), which does not resolve from the
devtools host where `review-server` runs its git commands directly - `git branch --show-current` failed
outright with `fatal: not a git repository` until that one pointer was rewritten to a relative path.

Verified live, three real dispatches against `libs/@foundation` (a clean project, no prior worktree) via
`review-server`'s own dispatch endpoint:
- 1st attempt (before the pointer fix): real worktree, real files, but the branch stayed
  `openhands/<uuid>` - the rename silently no-opped for the reason above.
- 2nd attempt (with the *wrong* form of the fix - also rewriting the canonical repository's own
  `.git/worktrees/<name>/gitdir` to this host's path, mirroring `bridge.py`'s existing
  `worktree_rebase_to_local`): the rename itself worked, but it broke `worktree_branch`'s (existing,
  unrelated code) exact-string match against the canvas-reported `workdir`, so the dispatch response and
  the tags lost the `branch` field entirely.
- 3rd attempt (pointer fixed the *right* way - only the worktree's own `.git` made relative): `git
  worktree list` in the real `libs/@foundation` repository showed a genuine linked entry
  (`/workspace/.worktrees/<uuid>/@foundation ... [task/libs-foundation-foundation-dx-12-new-project-<id8>]`),
  the directory held the project's real files, `main..<branch>` was `0` commits (rename happened before
  anything could commit), and `GET /api/conversations/<cid>` echoed
  `tags: {..., "branch": "task/libs-foundation-foundation-dx-12-new-project-<id8>", "nativebranch":
  "openhands/<uuid>", ...}` - both names present. Test room, branch and worktree removed after.

Also verified live, via `bridge.py`'s Telegram-dispatch path against `components/vue-image-crop`: the
same rename (`worktree_rebase_to_local`, already in the file, now fixed to report the *observed*
pre-rename name rather than an assumed one) landed correctly with no pointer issue - that path runs its
git commands through the canvas's own bash tool, inside the container, so the absolute-path mismatch this
section describes does not arise there.

Not touched by this pass, and still open: the panel's own `dirty`/`ahead` display fields (review-server's
dashboard code, not its dispatch code) - see `status_2026_09_12` above. Full account:
`docs/TASKS/done/rig-canvas-25-native-worktree-rename-and-review-button.md`.

## A sixth investigation, 2026-09-12: who dispatched `pie-js-16` and `pie-js-02`, and how

Follow-up on the fourth confirmation above. The owner spotted two `components/pie-js` cards
(`pie-js-16-one-class-with-270-members`, `pie-js-02-refactor-to-modern-library`) that nobody on this side
recalls deliberately dispatching. This is a read-only audit of LXC 109 (the panel/bridge host) and LXC 104
(the gateway host), verified live via `ssh root@192.168.1.152 "pct exec 109 -- ..."`.

### The mechanism: the normal one, not a stray one

Both conversations' own `meta.json` (under
`/root/.openhands-canvas/agent-canvas/conversations/<cid-no-dashes>/meta.json` on 109) carry
`"worktree": true` and `"tags": {"source": "panel-dispatch", ...}` — the exact tag `dispatch_task` in
`/usr/local/bin/review-server` writes at line ~2048, and no other code path in this rig writes. That rules
out a rogue mechanism: these two rooms were created through the same `POST /api/dash/task
{"action":"dispatch",...}` route every legitimately-dispatched room tonight went through.

`/var/lib/review-server/actions.log` names the exact events, both in UTC (109's own clock is `Etc/UTC`,
confirmed via `timedatectl`):

```
2026-09-10 20:29:52 room delete 48074102-4194-4f9b-9400-e523534652e7 -> 200
2026-09-10 20:32:00 room key kept c55b54bc -> roomkey-c55b54bc
2026-09-10 20:32:00 room key minted c55b54bc -> room-c55b54bc-pie-js-02-refactor-to-modern-library
2026-09-10 20:32:02 dispatch components/pie-js/pie-js-02-refactor-to-modern-library -> {'ok': True, 'cid': 'c55b54bc-...'}
...
2026-09-10 21:35:16 room key kept 3931ac24 -> roomkey-3931ac24
2026-09-10 21:35:16 room key minted 3931ac24 -> room-3931ac24-pie-js-16-one-class-with-270-members
2026-09-10 21:35:17 dispatch components/pie-js/pie-js-16-one-class-with-270-members -> {'ok': True, 'cid': '3931ac24-...'}
```

The `pie-js-02` call is a single `dispatch_task()` invocation, not two: it found the task already held by a
finished, empty room (`48074102`, itself a re-dispatch from 2026-09-08), deleted it internally, then created
`c55b54bc` — the ~2-minute gap between the delete line and the dispatch line is the same call working
through canvas API round-trips, not two separate actions. `pie-js-16` had no prior room holding it; this was
its first dispatch. `meta.json.created_at` for both (`2026-09-10T20:32:00.429996Z`,
`2026-09-10T21:35:15.789767Z`) matches the log to the second.

### What was ruled out, with evidence

* **`room-outcome-audit`'s own automatic re-dispatch.** The audit (`/usr/local/bin/room-outcome-audit`,
  run every ~5-9 min by `room-outcome-audit.timer`) has two code paths that delete a room and call
  `POST /api/dash/task` itself, unattended (`replace_stranded()` for a room stuck on a now-unusable lane,
  and the main loop for a `finished` room that ran on a bad lane and wrote nothing). Its own state file,
  `/var/lib/review-server/room-audit.json`, tracks every re-dispatch it has ever made in `"replaced"` and
  `"retried"` - and neither dict names `c55b54bc` or `3931ac24` as a value anywhere. So this specific
  mechanism did not create these two rooms. (It has fired for other tasks tonight - see the flag below.)
* **`rig/.dispatch-piejs.py`** (2026-09-07, in this repo) - tags its rooms `"source": "operator-dispatch"`,
  not `"panel-dispatch"`, calls the canvas API directly with no `worktree: true`. Wrong shape entirely.
* **`rig/.dispatch-rooms.py`** (in this repo) - a real, unauthenticated, localhost-only bulk-dispatch script
  that does hit `/api/dash/task`. Its on-disk `WANTED` list has been `poster-gen-01-warnings-in-the-png` /
  `foundation-i18n-15-locales-in-the-boot-bundle` since the file's last modification, and the file's mtime
  on the live host (`stat` on `/mnt/mega/free-llm/rig/.dispatch-rooms.py`) is `2026-09-09 00:09:45 UTC`,
  unchanged since. `actions.log` shows its only observed runs at `2026-09-09 00:09:57` through `00:26:21`,
  targeting exactly those two tasks (both refused - a room already held each one) and never pie-js. Ruled
  out.
* **Every other timer on 109** (`canvas-lane-follow`, `rig-overseer`, `canvas-watch`, `site-watch`,
  `model-watch`) - `grep -n "dash/task"` against each of their scripts on the live host returns nothing.
  None of them can call the dispatch endpoint at all.
* **LXC 104** (the gateway host, `openwebui`) - `root@104`'s `.bash_history` contains only unrelated
  `ollama`/ollama-service commands from before this window; no crontab (`crontab -l` -> "no crontab for
  root"); its systemd timers are all gateway/model watchdogs (`model-guard`, `model-repair`,
  `litellm-snapshot`, `ollama-watchdog`, etc.) with no path to the canvas or the panel. Ruled out.
* **An unauthenticated local caller exploiting the old loopback exemption.** `write_refused()` in
  `review-server` used to exempt `127.0.0.1`/`::1` from the token check - its own comment says so, past
  tense. The backup taken immediately before that exemption was removed,
  `/usr/local/bin/review-server.bak-no-loopback`, has `Change: 2026-09-09 20:05:13 UTC` - a full day before
  the pie-js dispatches. `/var/lib/review-server/panel-token` itself has not been modified since
  `2026-09-08 20:43:22 UTC`. So by 2026-09-10 20:32, every caller - including one on `localhost` - needed the
  real token in an `X-Panel-Token` header to get a `200` from `/api/dash/task`. Whoever/whatever dispatched
  these two rooms had a valid copy of that token.

### What could not be determined, and why

`review-server`'s `Handler.log_message` is overridden to do nothing (`def log_message(self, *args): return`)
- deliberate, and it means the HTTP server keeps no request log of any kind. `note_action()` (which writes
`actions.log`) records the caller's IP only for a *refused* write (`note_action("refused write", ...,
{"from": self.client_address[0]})`); a successful dispatch's log line carries the task, the project and the
result, never the caller. There is no reverse proxy in front of port 8099/8100 - `devtools-proxy`
(traefik)'s own dynamic config has no route for review-server, and its container logs 0 lines in the
relevant window regardless. `agent-canvas`'s own container (`docker inspect --format '{{.Created}}'`) was
last created `2026-09-12T04:28:29Z` - it was recreated since 2026-09-10, and Docker's `json-file` log driver
does not carry logs across a container recreation, so whatever agent-canvas itself logged about these two
conversations on 2026-09-10 is gone. Between these three facts, **the specific client (browser session,
script, or interactive shell) that issued the two `POST /api/dash/task` calls cannot be recovered from any
log this rig kept.**

### The one lead that goes further than "unknown", without closing it

`components/pie-js/docs/TASKS/pie-js-16-one-class-with-270-members.md` is owned by `uid=root` on the live
host (`ls -la`, not the `10001` an agent room writes as) and carries `mtime 2026-09-10 00:02` with
`source: owner-request` in its front matter - written by a human or an agent with root access to 109, hours
before its own dispatch that evening. Separately, this rig's own committed session record,
`docs/SESSION-2026-09-10-rig.md`, opens with: *"Written because the conversation this came out of drifted
heavily toward `components/pie-js`, and the rig's nuances are the kind that vanish when a transcript is
summarised."* That confirms substantial pie-js-focused work happened in a conversation that same day whose
content this repository does not carry - consistent with an agent working on pie-js, holding the same kind
of root SSH access this audit used, reading the panel token directly and calling `dispatch_task` itself
(exactly as the panel's own JS does, just from a shell instead of a browser) rather than filing it through
whatever mechanism produced its own final report. Neither file names a time or an explicit dispatch action,
so this is circumstantial correlation, not proof - it narrows "who" to "someone/something with root on 109
that evening," not further.

### Flag: a real, live, automatic re-dispatch mechanism exists - it did not cause this, but it is not nothing

Independently of the above: `room-outcome-audit.timer` fires every 5-9 minutes and its script **can and does**
delete a room and dispatch a fresh one against the same task with no person clicking anything, in two
situations - a room stuck/errored on a lane the guard has marked unusable (if the task file already has
newer content than when the room started), and a `finished` room that ran on a bad lane and left its task
file untouched. This is intentional, rate-limited behaviour (`"replaced"`/`"retried"` in
`room-audit.json`, each capped at once per task, "never looping" per the script's own docstring), not a bug -
but per `room-audit.json` read live tonight, it has **already fired** for four tasks this session:
`pie-js-02-refactor-to-modern-library` (once, earlier, producing `6179932b-...` on 2026-09-08),
`foundation-test-11-inverted-coverage`, `vicus-admin-54-settings-are-two-fields`, and
`vicus-billing-58-tariff-expiry-check-finds-nothing`. So "no auto-dispatch timer is known to exist in this
rig" is not accurate: one does, it is live right now, and it is worth the owner knowing about even though the
evidence above clears it of causing `pie-js-16`/`pie-js-02`'s creation specifically.

### Summary

* **Mechanism: confirmed normal.** Same `dispatch_task()` / `POST /api/dash/task` path as every legitimate
  room tonight, tagged `panel-dispatch`, with a real worktree and a real per-room key. Not a bug in the
  dispatch code itself.
* **Automated causes: ruled out**, with evidence, for `room-outcome-audit`'s auto-redispatch, every other
  timer on 109, and everything checked on 104.
* **Stray/manual scripts: ruled out**, with evidence (wrong tag, wrong content, wrong date), for the two
  candidate scripts already sitting in this repository.
* **Specific attribution (which human, which script, which session): not recoverable.** `review-server`
  logs no request metadata for a successful write, there is no proxy access log in front of it, and
  `agent-canvas`'s own container logs from 2026-09-10 no longer exist after a later recreation.
* **Live loose end worth a human decision:** `room-outcome-audit`'s automatic re-dispatch is real,
  unattended, and already used four times tonight - not the cause here, but a mechanism nobody had been
  treating as "a thing that can start a room on its own."

No scratch files were created for this investigation; all checks were read-only (`ssh`/`pct exec`, `docker
logs`/`inspect`, `stat`, `grep`, reading files already on the host or in this repository).

## 2026-09-13 - the third clause, closed: a chip that means something about one room

The last open piece was the one this task has restated four times: `dirty` (and `ahead`) were asked of
`PROJECTS_ROOT/<project>` and of nothing else, so two cards on one project could not differ. Reproduced one
last time before touching anything - `dirty: 216` on all three `components/pie-js` rooms, and
`git -C /mnt/mega/components/pie-js status --porcelain -uno | wc -l` is 216.

### What changed in `review-server`

* **`git_in(root, ...)` / `git_ok_in(root, ...)`** - git in a directory the caller chooses. `git(project, ...)`
  and `git_ok(project, ...)` are now the project-root case of those, so no existing caller changed meaning.
  Both carry `-c safe.directory=<root>`, which turned out to be load-bearing rather than decorative: a fresh
  room's worktree is written by the sandbox as uid `10001`, and a bare `git -C <worktree>` from this host
  fails with `fatal: detected dubious ownership` - measured on the first test room dispatched tonight.
  Without that flag the fix would have reported every *working* room as unreadable.
* **`tracked_dirty_in` / `full_status_in` / `mode_only_in`** - the same readers, cached by **directory**
  rather than by project. Keying the cache by project is the second half of how the two numbers became one:
  even a per-tree git call would have been served the other room's cached answer.
* **`room_tree(project, workdir)`** - the new question, answered from the filesystem and from git rather
  than from a path convention: does this room have its own tree here, and if not, which of four reasons.
  Read-only by design - it never repairs a pointer it finds broken, because repairing the old rooms is
  explicitly what this task said not to do.
* **`branch_state(project, branch, workdir)`** - every figure asked of the room's own tree when there is one.
  `ahead`/`behind`/`files` read off refs both trees share, so they answer the same either way; that is now
  true because it was checked, not because it was assumed. `dirty` is `None` when there is no readable tree.
* **`item_of`** - takes the room's directory from the record when it has one and from the canvas otherwise
  (`room_workdirs()`, for the bridge's `*.goal.json` records, which predate worktrees and carry no such
  field). The chip logic keeps a *private* fallback to the shared count so an unreadable room can still not
  be called `merged`; that number is never shown.
* **`changed_files` / `diff_rows` / `GET /api/dirty?cid=`** - the file list, the diff itself and the
  ten-second untracked scan all follow the same tree. Without this the chip would have said 1 while the
  list beside it said 216, which is the owner's own 2026-09-11 observation with one number fixed.
* **the page** - `fillDirty()` asks per room for a room with its own tree and keeps the project-wide pass
  away from it (that pass was overwriting the server's per-room answer at the last moment), and the chip
  renders `не ізольовано / no tree of its own` with the reason in its `title` instead of borrowing a number.

### What a room with no tree of its own shows now, and why that was the choice

`dirty: null` and a chip that says so. The alternative - keep printing the shared checkout's count - is the
bug itself, and printing `0` would be worse still, because `0` is a claim. The four reasons are distinguished
and each carries its own sentence in both languages; `shared` is treated as honest-but-not-private (the
number is shown, with `спільний checkout` beside it) because a room whose `working_dir` *is* the project
checkout really is describing its own working directory - it simply is not alone in it.

All three pre-`rig-canvas-25` `components/pie-js` rooms land in `unreadable` and show the chip. That is this
fix's boundary, stated plainly: it makes the panel stop lying about those rooms; it does not give them a tree.

### Proof, live, by the exact repro that found the bug

Two throwaway task files, two real dispatches through the panel's own endpoint against `components/pie-js`,
two agents doing two different things unattended, then the panel read back. Room A committed once and left
one file staged; room B committed nothing and left two staged. The panel: `b313d698 dirty=1 ahead=1` and
`ae5123fc dirty=2 ahead=0`. Full numbers, the shared checkout's contrast, the diff view, the browser render
and the cleanup are all in the frontmatter evidence.

Patch script: `rig/.room-dirty-reads-its-own-tree.py` (19 idempotent edits, `ast.parse` before install,
`os.replace` after `fsync`, previous content kept as `review-server.bak-roomdirty`). Deployed to
`/usr/local/bin/review-server` on LXC 109 and to the kit mirror; service restarted and healthy (`200` on
`https://:8100`, zero console errors on the page).
