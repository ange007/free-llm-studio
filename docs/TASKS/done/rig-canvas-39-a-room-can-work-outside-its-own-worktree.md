---
id: rig-canvas-39-a-room-can-work-outside-its-own-worktree
project: free-llm
source: measurement
severity: major
evidence:
  - "Measured on a fresh LXC (127, destroyed after) while proving rig-host-02: two rooms dispatched against
    the same project. Room 1 found and used its own worktree correctly. Room 2 wrote to
    `/workspace/rig-smoke` on `main` directly - its own assigned branch stayed empty - while the panel still
    recorded its outcome as `done`."
  - "Root cause read from the actual dispatch payload, not inferred: the canvas *does* set `working_dir`
    correctly per room (native `worktree: true` from `rig-canvas-25` is working as designed). But the
    system prompt a room actually receives - measured at 15,930 bytes - contains the word `worktree` **zero
    times**, and the dispatch brief names the task file by a relative path rather than by the room's own
    working directory. A room has no textual reason to believe the directory it starts in is the only place
    it should touch."
  - "This is a different failure from anything `rig-canvas-19`/`rig-canvas-25` measured: those were about the
    *mechanism* not existing (no real worktree at all). Here the mechanism is present and correctly
    provisioned - the room simply isn't told to respect it, and nothing stops it from `cd`-ing or writing
    relative to a different root."
  - "Re-measured on the production rig (LXC 109), 2026-09-13, before changing anything. The room's own
    `SystemPromptEvent` as stored by the canvas is **16,820 bytes**, contains `worktree` **0 times** and
    contains **no `/workspace` path at all**. The whole of a room's context names its own directory in
    exactly one place - a single line inside the `terminal` tool's own JSON description (1 of 59 tool
    schemas in that event). Nothing addressed to the room says that directory is where its work has to
    land. Measured by walking
    `/root/.openhands-canvas/agent-canvas/conversations/<cid>/events/event-00003-*.json`."
  - "Reproduced live, five rooms dispatched through the panel's own `POST /api/dash/task` against one
    project (`components/vue-block-builder`, throwaway probe task files committed for the pass and removed
    after). Four stayed in their worktree; room `e7e28e5a` did not. Its own event log, in order:
    `event-00007` `cat /workspace/components/vue-block-builder/docs/TASKS/vbb-probe-a-rig-canvas-39.md` -
    the **shared** checkout, reached by resolving the brief's own bare relative path
    `<project>/docs/TASKS/<task>.md`, which does not resolve from the room's worktree at all and resolves
    from `/workspace` to the tree every other room is editing; then `event-00015`,
    `printf '%s\\n' ... >> /workspace/components/vue-block-builder/docs/TASKS/vbb-probe-a-rig-canvas-39.md`
    - a write at the shared checkout on `master`. It was answered `bash: ...: Permission denied` and only
    then fell back to its own worktree. Seven separate shared-checkout paths appear in that room's actions.
    The write was stopped by a file mode, not by anything the room had been told - on a tree whose task
    files are world-writable (`libs/@foundation`'s are `-rw-r--rw-`, and `components/pie-js` carries task
    files owned by the sandbox uid) the same sequence lands."
  - "Fixed in `devtools-stacks/host-scripts/review-server` and deployed to `/usr/local/bin/review-server`
    on LXC 109 by an idempotent patch script (`ast.parse` before install, `fsync` + `os.replace`,
    `.bak-room-knows-its-own-worktree` beside each file, second run reports `nothing to write`).
    `review-server` restarted, `systemctl is-active` = `active`, `GET /dash` = 200. The live file was
    patched in place rather than copied from the mirror on purpose: before this change it was 472 bytes
    behind the repo on an unrelated `APP_HOST`/`rigconf` hunk belonging to `rig-host-29` - committed in
    the repo, never deployed - and copying the whole file would have shipped somebody else's undeployed
    change alongside this one. That drift is still there and still theirs."
  - "Verified live under the fixed brief, three more rooms against the same project, all clean. Strongest
    of the three is the before/after on the *same task file*: room `e7e28e5a` (unfixed brief) opened with
    `cat /workspace/components/vue-block-builder/...` and tried to write there; room `5903007c` (fixed
    brief, identical task file, identical project) opened with
    `view /workspace/.worktrees/5903007c-.../vue-block-builder/docs/TASKS/vbb-probe-a-rig-canvas-39.md`
    and made **zero** references to the shared checkout in any of its six actions. Rooms `e9042242` and
    `87a7ee02` likewise: every action inside their own worktree, zero shared-checkout paths. Checked with
    git, not with the panel: `git worktree list` in the project showed each room's own linked worktree at
    its own branch, each branch's own tree held the room's change (`M docs/TASKS/<task>.md`, and for
    `e9042242` also the `docs/probe/` directory the probe asked for), and the shared checkout's own
    `git status docs/` was unchanged throughout (one pre-existing untracked file, `docs/TASKS/done/
    vbb-05-lint-red.md`, present before the pass and after it)."
  - "One thing the fix does not touch, recorded rather than hidden: room `87a7ee02` reported `done` and
    said in its own finish message that it had created `docs/probe/probe-f-rig-canvas-39.txt`, and it had
    not - its event log contains no such action and the directory does not exist in its worktree. That is
    a room overstating its work, which is `rig-panel-34`'s subject, not this one. It is still a clean
    result *for this task*: everything it did do, it did inside its own worktree."
  - "All test artifacts removed: 8 conversations deleted through the panel's own `delete` action (which
    revokes the room key with the room - `room_keys.listing()` afterwards holds no key mentioning this
    task, and the kept-key store holds none of the eight cids), 8 worktrees removed and
    `git worktree prune` run, 8 `task/...` branches deleted, the six probe task files deleted and the
    project's `master` reset from `fd8a0b3` back to its pre-pass `876300d` with its 34 pre-existing dirty
    files untouched (34 before, 34 after)."
acceptance: "a room's own system prompt or dispatch brief names its own working directory explicitly and
  states plainly that changes outside it don't count - proven by dispatching two rooms against the same
  project again, under the fixed brief, and confirming both land their work in their own branch this time,
  not just one of two."
generated_by: measurement
---

# The worktree is real; the room is never told it's the only place that counts

`rig-canvas-25` gave every room a real, isolated `git worktree` directory. Measured tonight: that isn't
enough on its own. One of two rooms dispatched against the same project, in the same pass, wrote its actual
changes to the shared project checkout instead of its own worktree - not because the worktree was missing or
broken, but because nothing in the 15,930-byte system prompt it received ever uses the word "worktree," and
the task file it was pointed at is named by a relative path rather than anchored to the room's own working
directory. The room had no reason, in its own instructions, to believe where it started mattered.

This is worth telling apart from `rig-canvas-19`'s earlier finding in one exact sentence: that task was "the
isolation doesn't exist," this one is "the isolation exists and the room isn't told about it." Both produce
the same visible symptom - work landing in the shared tree - so a report of one can look like a report of the
other; check the room's own worktree directory contents before assuming which failure this is.

## What was actually measured before anything was changed (2026-09-13, LXC 109)

The finding held, and one part of it turned out to be sharper than written. A room's `SystemPromptEvent` is
16,820 bytes on this rig today, and it contains `worktree` zero times **and no `/workspace` path at all**.
The room's own directory reaches it through exactly one channel: a line inside the `terminal` tool's JSON
description, one of 59 tool schemas. Everything a room knows about where it is, it knows incidentally.

The brief made that worse rather than better. Its opening line said

    Read `<project>/docs/TASKS/<task>.md` in full first

which is a path that **does not exist** from the room's own worktree, and **does** exist from `/workspace` -
where it names the shared checkout. Five rooms were dispatched against one project under that brief. Four
found their own copy anyway. The fifth, `e7e28e5a`, did what the brief told it: read the shared copy, then
appended to it. `bash: ...: Permission denied` is the only reason that write did not land on `master`; the
probe file happened to be root-owned `0644`, while real task files on this rig are routinely world-writable
and routinely owned by the sandbox uid.

## What changed

**`devtools-stacks/host-scripts/review-server`**, three edits, one idea:

- New `brief_where(workdir, project, task, branch)`. It re-derives nothing: `workdir` is the
  `workspace.working_dir` the canvas already returns in `ConversationInfo` and `dispatch_task` has already
  read since `rig-canvas-25`; `branch` is what `worktree_branch()` already asked git. It returns the
  absolute path of the task file and the paragraph that states the room's own directory as a fact -
  "you are working in `<path>` ... a change made anywhere else is not part of this task, will not be
  reviewed and will not be merged ... where a path could mean either tree, it means yours." It names the
  shared checkout explicitly as the thing to read and never write.
- `DISPATCH_BRIEF` takes `%(taskfile)s` (absolute) in place of the bare relative path, and carries the new
  `%(where)s` paragraph. `Check git status in the project` became `in that directory`, so the one other
  place the brief said "the project" can no longer be read as the shared tree.
- `dispatch_task` builds the brief **after** the room exists, because the two facts it was missing are only
  known then. Nothing else moved with it: the brief was never in the create body (the comment there says
  why) and is still sent by the last statement of the function.

Three cases, all decided from what is there rather than assumed:

| what the canvas reported | what the brief says |
| --- | --- |
| a real worktree | its absolute path, its branch, and that nothing outside it counts |
| the shared checkout (no worktree cut) | that directory named plainly, no claim of isolation that isn't true |
| no `working_dir` at all | the old relative path, and no paragraph - a sentence naming the wrong directory is worse than none |

A fourth case is handled in the same function: a task file that was never committed does not exist in the
room's branch at all (several do not - `docs/TASKS/*.md` are routinely untracked here). `os.path.isfile` is
asked rather than assumed, and when the file is only in the shared checkout the brief says so, names it as
the copy to *read*, and names the worktree path as the copy to *write*.

## Verified live (2026-09-13)

Before, room `e7e28e5a`, first action:

    cat /workspace/components/vue-block-builder/docs/TASKS/vbb-probe-a-rig-canvas-39.md

and later

    printf '%s\n' ... >> /workspace/components/vue-block-builder/docs/TASKS/vbb-probe-a-rig-canvas-39.md
    bash: /workspace/components/vue-block-builder/docs/TASKS/vbb-probe-a-rig-canvas-39.md: Permission denied

After, room `5903007c`, same task file, same project, fixed brief, first action:

    view /workspace/.worktrees/5903007c-96ce-4602-8327-29c55a374650/vue-block-builder/docs/TASKS/vbb-probe-a-rig-canvas-39.md

with zero shared-checkout paths in any of its six actions, and the same for rooms `e9042242` and
`87a7ee02`. The brief a room now receives opens:

    Take `vbb-probe-e-rig-canvas-39` in `components/vue-block-builder`. Read
    `/workspace/.worktrees/e9042242-52ce-4f80-90df-399c4cf42aa5/vue-block-builder/docs/TASKS/vbb-probe-e-rig-canvas-39.md`
    in full first ...

    You are working in `/workspace/.worktrees/e9042242-52ce-4f80-90df-399c4cf42aa5/vue-block-builder`. That
    directory is this task's own checkout of `components/vue-block-builder` on its own branch
    `task/components-vue-block-bui-vbb-probe-e-rig-canvas-39-e9042242`, and it is the only place your work
    counts ...

Checked with `git worktree list` and each branch's own tree, not with the panel's status display. The shared
checkout's `git status docs/` was identical before and after the whole pass.

## What is deliberately not done here

- The live `/usr/local/bin/review-server` is still behind the repo on an unrelated `APP_HOST`/`rigconf`
  hunk (`rig-host-29`) that is committed but was never deployed. Patching in place rather than copying
  the mirror file kept that change where its owner left it, undeployed.
- `bridge.py`'s Telegram dispatch path builds its own brief and was not touched: a separate agent was
  working in that file during this pass. The same gap very likely exists there; it wants its own task and
  its own live proof rather than a blind copy of this one.
- Room `87a7ee02` claimed work it had not done. That is `rig-panel-34`'s subject and is recorded above
  rather than fixed here.
