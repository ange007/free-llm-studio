---
id: rig-bridge-42-the-telegram-brief-never-names-the-worktree-either
project: free-llm
source: measurement
severity: major
evidence:
  - "`rig-canvas-39` (closed 2026-09-13) measured the panel's dispatch brief and fixed it: a room's
    `SystemPromptEvent` was **16,820 bytes**, contained `worktree` **zero times**, contained **no
    `/workspace` path at all**, and the only mention of the room's own directory anywhere in its context was
    one line inside the `terminal` tool's JSON schema - 1 of 59 tools."
  - "That brief actively pointed rooms at the shared checkout: its opening line named the task file as
    `<project>/docs/TASKS/<task>.md`, a relative path that does **not** resolve from the room's worktree and
    **does** resolve, from `/workspace`, to the shared tree. Reproduced live: of five rooms dispatched against
    `components/vue-block-builder`, room `e7e28e5a` read and then tried to append to
    `/workspace/components/vue-block-builder/docs/TASKS/…` - seven shared-checkout paths in one room's
    actions. The write failed only on a file mode (`Permission denied`), not on anything the room had been
    told."
  - "File modes are not a defence: `libs/@foundation`'s task files are `-rw-r--rw-` and `components/pie-js`
    carries task files owned by the sandbox uid, so the identical sequence lands successfully on those trees."
  - "`rig-canvas-39`'s fix was deliberately scoped to `review-server` only, and its closing report states the
    remaining half plainly: *\"`bridge.py` untouched as instructed. It builds its own brief and very likely has
    the same gap - that wants its own task and its own live proof, not a blind copy.\"*"
  - "Measured on LXC 109, 2026-09-13, before changing anything, by dispatching one room through the bridge's
    own `start_conversation()` (room `c4ccafd8`, project `components/vue-block-builder`, `no_topic=True` so no
    Telegram room was created) and reading the canvas's own stored events. The system-prompt half of
    `rig-canvas-39`'s finding holds here byte for byte: the room's `SystemPromptEvent` is **16,820 bytes**,
    contains `worktree` **0 times** and `/workspace` **0 times** - the 27 occurrences a naive grep finds in that
    event file are all inside the 59 tool schemas, not in the prompt addressed to the room."
  - "The other two halves of `rig-canvas-39` do **not** apply here, and were not ported. (a) The ordering
    constraint is already respected: with a native tree the create body has no `initial_message` at all (it is
    popped), and the assignment is the last statement of `start_conversation()` - after the canvas has answered
    with `workspace.working_dir` and after the branch rename. There was nothing to restructure. (b) There is no
    task file to name: `docs/TASKS` appears in none of the bridge's six `start_conversation()` call sites, and a
    Telegram room's text is whatever a person typed. Confirmed against the stored rooms - only `panel-dispatch`
    rooms carry `tags.task`/`tags.project` (`3931ac24`, `c55b54bc`, `906b2a3f`), while bridge-made rooms carry
    `{}` (`6e168af2`, `7049a360`, `f559c51f`). `brief_where`'s `os.path.isfile` half has nothing to act on."
  - "The bridge was therefore never in the panel's pre-fix position: `worktree_brief()` already existed, was
    already sent in the same message as the assignment, and already carried a `/workspace` path. What was wrong
    was the path itself. The brief said `Ти працюєш у **власному дереві** задачі:
    `/workspace/.worktrees/c4ccafd8-e8f8-450d-91f5-90f7a53f1900`` while the canvas reported
    `workspace.working_dir` as `/workspace/.worktrees/c4ccafd8-.../vue-block-builder` - the **parent** of the
    room's checkout, a directory holding one subdirectory and no git repository, from which every relative path
    in the task resolves to nothing. Cause: `save_goal` stores `working_dir.rsplit(\"/\", 1)[0]` on purpose
    (`task_root()` appends the project to it) and `worktree_brief()` printed that field as if it were the room's
    own directory."
  - "No escape was reproduced, and none is claimed. Room `c4ccafd8` made **zero** shared-checkout references
    across eleven actions: it ran a bare `pwd`, then `cd`-ed to its full checkout path and stayed there. The
    finding is a brief that states a directory the room does not work in - not a brief that sends it to the
    shared tree, which is what `rig-canvas-39` had. The honest fix is correspondingly smaller than the panel's."
  - "Fixed in `devtools-stacks/oh-telegram/bridge.py` and deployed to `/opt/stacks/oh-telegram/bridge.py` on
    LXC 109 by `rig/bridge-the-brief-names-the-room-own-directory.py` (`ast.parse` before install, `fsync` +
    `os.replace`, `.bak-brief-names-the-room-own-directory` beside the live file, second run reports `nothing to
    write`). Repo mirror and live file byte-identical afterwards, md5 `cbf7afec3119abe5c24399b7a99162ce`."
  - "Verified live with a before/after on the identical probe text and the identical project. Room `4d4d4e9b`,
    fixed brief, opens: `Ти працюєш у теці `/workspace/.worktrees/4d4d4e9b-8e3b-4355-91f5-8f65b38306e6/
    vue-block-builder` на гілці `task/rig-bridge-42-probe-4d4d4e9b` - це власне дерево цієї задачі.` - an exact
    string match against the `workspace.working_dir` the canvas reported, where `c4ccafd8`'s brief had not
    matched it. Seven actions, **zero** shared-checkout paths; the file it was asked to write was created at
    `/workspace/.worktrees/4d4d4e9b-.../vue-block-builder/PROBE-rig-bridge-42.md`, and its own closing message
    names that directory and its branch."
  - "Checked with git rather than a status display: `git worktree list` in `components/vue-block-builder` showed
    the room's own linked worktree at its own branch `task/rig-bridge-42-probe-4d4d4e9b`, the probe file existed
    in that worktree and **not** in the shared checkout, and the shared checkout was unchanged throughout the
    whole pass - `876300d` on `master` with 34 dirty files before, during and after."
  - "All test artefacts removed: both probe rooms deleted through the canvas API (`200`), both claims released,
    all four goal/snapshot records deleted, both worktree directories removed and `git worktree prune` run, both
    `task/rig-bridge-42-probe-*` branches deleted, both outbox directories removed, and the project left at
    `876300d` with the same 34 dirty files it had before. The nine unrelated directories under `.worktrees/`
    were there before this pass and were not touched."
acceptance: "a room dispatched from Telegram receives a brief that names its own working directory as a fact
  and refers to its task file by a path that resolves from that directory - proven the way `rig-canvas-39`
  proved the panel side: reproduce an escape first under the current brief, then dispatch the same task again
  under the fixed brief and confirm the room's actions contain zero shared-checkout paths, checked against
  `git worktree list` and the branch's own tree rather than against a status display."
generated_by: measurement
---

# The panel's rooms now know where they are; Telegram's still don't

`rig-canvas-39` found that a dispatched room is never told which directory is its own, fixed it for the
panel's dispatch path, and proved the fix with a before/after on the same task file: the room that had opened
the shared checkout opened its own worktree instead, with zero shared-checkout references across all its
actions.

The bridge builds its **own** brief, on its own dispatch path, and was left untouched on purpose - the fix
was not copied across blind, because a brief that reads correctly and a brief that is *measured* correct are
different claims. This task is the other half.

## What to do

Read `rig-canvas-39`'s closing evidence and the `brief_where(workdir, project, task, branch)` helper it added
to `review-server` - it re-derives nothing (`workdir` is the canvas's own `workspace.working_dir`, `branch` is
what `worktree_branch()` already asked git) and it handles four real cases rather than one: a real worktree, a
shared checkout, no `working_dir` at all (falls back to the old text rather than naming a wrong directory),
and a task file not yet committed to the branch (`os.path.isfile` asked, not assumed - the brief then names
which copy to read and which to write).

Apply the same shape to the bridge's brief. Note one structural difference to work out rather than assume:
`review-server` had to build its brief **after** the room exists, because that is when both facts are known -
check whether the bridge's `start_conversation` path has the same ordering constraint, and if it does, respect
it rather than reaching for a value that isn't there yet.

Also worth checking while in this code: whether a Telegram-dispatched room names a task file at all.
`rig-panel-34` measured that only a panel dispatch carries `tags.task`/`tags.project`; if a Telegram room has
no task file by construction, then half of `brief_where`'s logic is inapplicable here and the honest fix is
smaller - say so with the measurement rather than porting code that has nothing to act on.

## Why this matters beyond tidiness

Every guard built this week assumes a room's work is in its own branch: `rig-canvas-23`'s merge gate reads
`ahead`, `rig-canvas-25`'s reviewer reads the branch's diff, `rig-panel-34`'s close-on-verdict acts on both.
A room that quietly works in the shared checkout produces an empty branch and a clean-looking gate while the
change is somewhere nobody is looking - which is `rig-canvas-19`'s original failure, arriving by a different
road.

## What was measured, and why the fix is smaller than the panel's (2026-09-13, LXC 109)

Two of the three things this task asked to establish came back "already true here", and that is the useful
half of the answer:

| `rig-canvas-39` found on the panel | what the bridge actually does |
| --- | --- |
| brief built before the room exists, so `working_dir` was unknown | already built last, after the create and the branch rename - nothing to restructure |
| brief named the task file by a relative path that resolved to the shared checkout | names no task file at all: a Telegram room's text is what a person typed, and `docs/TASKS` appears in none of the bridge's six dispatch call sites |
| system prompt: 16,820 bytes, `worktree` 0, `/workspace` 0 | identical, byte for byte |
| brief contained no `/workspace` path at all | contained one - and it was the wrong directory |

So `brief_where`'s task-file half was deliberately **not** copied: it decides which copy of a task file to read
and which to write, and there is no task file here to decide about. Porting it would have added a paragraph
that can never fire, which is the thing this task explicitly asked not to do.

### The one real finding

`worktree_brief()` printed the goal record's `worktree` field. That field is the tree's **root** on purpose -
`save_goal` stores `working_dir` minus its last segment because `task_root()` appends the project back onto it
- so the brief named `/workspace/.worktrees/<cid>` while the room worked in
`/workspace/.worktrees/<cid>/<project>`. One level up, a directory with no repository in it, and every relative
path in the task resolving to nothing from there.

Room `c4ccafd8` (before) worked it out for itself: a bare `pwd`, then a `cd` to the full path, and zero
shared-checkout references in eleven actions. That is a room recovering from a wrong instruction, not a room
following a right one.

### What changed

**`devtools-stacks/oh-telegram/bridge.py`**, two edits:

- `worktree_brief(cid, projects, workdir=None)` takes the `workspace.working_dir` the canvas already reported,
  names it and the branch as facts, says plainly that a change made outside it is not part of the task and will
  not be reviewed or merged, and names `/workspace/<project>` as the shared checkout to read and never write -
  with the same "where a path could mean either tree, it means yours" line the panel's brief carries. With no
  `workdir` it rebuilds the room's directory from the stored root and the project's last segment, which is
  exact rather than a guess: the tree's own `.git` pointer is written as `../../../<project>/.git/worktrees/…`,
  which only resolves when the tree's last segment is the project's. With neither, the old wording stands and
  nothing is claimed.
- `start_conversation` keeps the working directory it already read (`room_tree`) and hands it over. It asks the
  canvas nothing new - that `GET` already happens ten lines above, for the rebase - and it survives a failed
  rebase, which the goal record does not.

### Before / after, same probe text, same project

    c4ccafd8 (before):  Ти працюєш у **власному дереві** задачі:
                        `/workspace/.worktrees/c4ccafd8-e8f8-450d-91f5-90f7a53f1900`
                        -> does not match workspace.working_dir

    4d4d4e9b (after):   Ти працюєш у теці
                        `/workspace/.worktrees/4d4d4e9b-8e3b-4355-91f5-8f65b38306e6/vue-block-builder`
                        на гілці `task/rig-bridge-42-probe-4d4d4e9b` - це власне дерево цієї задачі.
                        -> exact match

Seven actions, zero shared-checkout paths, the probe file written inside its own worktree and nowhere else -
checked with `git worktree list` and the worktree's own tree, and against the shared checkout's `git status`,
which was `876300d` / 34 dirty files before the pass and after it.

## Found in passing, not fixed here

`git worktree list` reports every room's worktree as **`prunable`** on any project whose name has a path
separator in it. `worktree_rebase_to_local()` writes the repository's back-pointer as
`<trees>/<cid>/<project>/.git` - `components/vue-block-builder` - while the directory the canvas actually
made is `<trees>/<cid>/vue-block-builder`. The tree's own forward pointer is correct, so the room works
normally and notices nothing; the repository, however, considers the registration dead, and a
`git worktree prune` anywhere deregisters a live room's tree. `c4ccafd8`'s registration vanished exactly that
way during this pass. Filed as `rig-bridge-43`.
