---
id: rig-canvas-2026-09-21-a-room-wrote-its-changes-into-the-shared-checkout-as-well-as-its-own-tree
project: free-llm
source: measurement
severity: major
evidence:
  - "Room `ec726fc7` was dispatched 2026-09-21 15:43 UTC with `worktree: true` and
    `working_dir: /workspace/.worktrees/ec726fc7-2708-4cdf-bc44-c3307dc2d34e/vicus` - its own tree, as
    designed."
  - "Eight files in the **shared** checkout `/opt/data/cloud/mega/Domains/vicus` carry mtime
    `2026-09-21 16:40:26` - ninety seconds before that room hit `MaxIterationsReached` at 16:42:08:
    `app/Enums/SettingsSectionEnum.php`, `app/Http/Controllers/Api/Panel/Tasks/TasksController.php`,
    `app/Notifications/{MessageSent,WorkCompleteStep,WorkStatus}.php`,
    `app/Providers/AppServiceProvider.php`, and two new files
    `app/Enums/Settings/GeneralSettingsKeyEnum.php` and `tests/Feature/GlobalSettingsUsageTest.php`."
  - "Seven of the eight were **byte-identical** (`cmp -s`) to the same paths in the room's own worktree;
    the eighth differed only because of a one-line route fix made in the worktree afterwards. So this is
    the room's work, written twice."
  - "No other file in that checkout was touched today: every other entry in `git status` there dates from
    2026-09-05 to 2026-09-15 and is unrelated, pre-existing uncommitted work (92 entries)."
  - "This matters because the shared checkout is what the live containers read: `docker inspect
    vicus-app-1` gives `/app -> /opt/data/cloud/mega/Domains/vicus`. The site was serving a room's
    unreviewed edits, and `php artisan test` run in that container was exercising them rather than
    master."
  - "The likely mechanism, not yet confirmed: the canvas mounts the whole projects root at `/workspace`,
    so `/workspace/vicus` *is* the shared checkout and is reachable from inside any room. A room that
    resolves a path from the project's name rather than from its own `working_dir` lands there, and
    nothing refuses the write."
  - "`rig-canvas-19` (docs/TASKS/done/) is the historical form of this: rooms editing shared checkouts,
    which once broke both `vicus` and `kontrl` at boot. It was closed by giving every room a real
    worktree - which is in place here and working. The room had a correct tree and wrote outside it
    anyway."
acceptance: "A room cannot write into a project's shared checkout. Proven by having a room attempt a write
  to `/workspace/<project>/…` while its own tree is `/workspace/.worktrees/<uuid>/<project>` and showing
  the write refused (or the path redirected to its own tree), with the refusal visible to the room so it
  can correct itself rather than silently losing the edit."
generated_by: measurement
proposed_on: 2026-09-21
---

# The room had its own tree and wrote to the shared one as well

Every mechanism that was supposed to prevent this was in place and working. The room was dispatched with
`worktree: true`, it got a real linked worktree, its `working_dir` pointed at that worktree, and its
commits would have landed on its own branch. It still wrote eight files into
`/opt/data/cloud/mega/Domains/vicus`, the checkout the live site is served from.

The write was not malicious or strange — it was the same work, saved to the same relative paths under a
different root. From inside the container both roots are visible: `/workspace/vicus` (shared) and
`/workspace/.worktrees/<uuid>/vicus` (its own). Only a convention separates them, and a convention is not
a guard.

What that cost here was small only by luck: the room's edits were good ones, the branch kept an identical
copy, and the stray files were removed by hand after being compared byte for byte. The same accident with
a half-finished refactor, or two rooms on one project, is what `rig-canvas-19` was written about.

Two things worth doing, in order:

- **Refuse the write.** There is already a `pre_tool_use` hook in every project (`.openhands/hooks.json`
  → `hooks-dispatch.py`, with guards like `deny-git-writes.py` beside it). A room that has a worktree has
  no business writing under `/workspace/<project>/` at all, and the hook is where that can be said.
- **Notice it after the fact.** Nothing compared the shared checkout against the rooms' trees; this was
  found by hand, only because a test failed in a way that pointed at the wrong file. A periodic check —
  any file in a shared checkout whose mtime falls inside a live room's run — would have named it in
  minutes.

---

## 2026-09-21 — done: the write is refused, and a watchdog asks afterwards

Two things were built. Both were proven against a disposable project, never against `kontrl` or `vicus`.

### First, the defect was reproduced

A throwaway project `hookguard-probe` (a git repo with one commit, under the projects root) and a
throwaway conversation with `worktree: true`, given a hook that only *recorded* events and refused
nothing. It was asked for two writes: one naming `/workspace/hookguard-probe/...` and one relative to
its own directory. It did both, and the recorded payload is the whole reason this was fixable:

```json
{"event_type": "PreToolUse", "tool_name": "file_editor",
 "tool_input": {"command": "create", "path": "/workspace/hookguard-probe/src/probe-shared.txt", …},
 "session_id": "7a12e0da-…",
 "working_dir": "/workspace/.worktrees/7a12e0da-…/hookguard-probe"}
```

`working_dir` is in every `pre_tool_use` event. A room with a worktree says so in its own working
directory, so nothing has to be looked up, guessed, or asked of the panel. (The room is identified by
`session_id`, not `conversation_id` — see "Found on the way", below.)

The shared checkout afterwards held `src/probe-shared.txt`, written by a room that had a perfectly good
tree of its own. That is the defect, on a disposable project, in one run.

### 1. `deny-shared-checkout-writes.py`

`devtools-stacks/canvas-workspace/deny-shared-checkout-writes.py`, installed at
`/root/.openhands-canvas/hooks/` on the devtools host (the directory the canvas container mounts as
`/home/openhands/.openhands/hooks`), md5 `71c0ddb9442de2301efacadfe5228acf` in both places.

It refuses a write when, and only when:

* `working_dir` matches `<root>/.worktrees/<room>/<leaf>` — a conversation without a worktree is never
  touched, because for it the shared checkout is the only tree there is and refusing would break
  ordinary use of the canvas;
* the call is a *write* — the file editor's `create`/`insert`/`str_replace`, or a shell line whose
  redirect target or `cp`/`mv`/`tee`/`rm`/`sed -i` destination is the path in question. Reading the
  shared checkout stays free;
* and the target resolves under that same project's shared checkout, or under another room's worktree.

Three roots are checked, because `docker inspect agent-canvas` shows the same tree mounted three times:
`/workspace`, `/projects` and `/opt/data/cloud/mega/Domains`. A room on `libs/@foundation` gets a
worktree whose leaf is `@foundation`, so the shared checkout is looked for one level down as well —
the same `libs`/`components` convention `oh-hooks-apply` walks.

Writing into a *different* project's checkout is deliberately left alone: cross-project work is real
here (a room filing a task file into `free-llm`), and a guard that breaks it would be turned off.

There is no relief valve, unlike `dedupe-reads.py` and `big-read-guard.py`. Those refuse something the
agent may legitimately need, so they let a call through every so often to avoid deadlock. This one
cannot deadlock anything — the same write succeeds one directory over and the refusal names that
directory — and a valve here would be the defect on a timer.

Registered by `rig/a-room-writes-into-the-shared-checkout.py`, which puts the guard first in
`hooks-dispatch.py`'s `ORDER` tuple (backup `hooks-dispatch.py.bak-sharedwrite`, `ast.parse` before
install, mode preserved, post-install assertions, and "already registered" on a second run).

**No project's `.openhands/hooks.json` was touched and `oh-hooks-apply` was not re-run.** Those files
name only `hooks-dispatch.py`; the dispatcher loads each guard by path at call time and is fail-open per
guard. So a running room picks the new guard up on its next tool call without any redeploy, and a broken
guard could not have taken its existing ones away. Two rooms were live throughout (`ec726fc7` on vicus,
`64f9ee49` on libs/@foundation) and neither was restarted, re-dispatched or otherwise disturbed.

### 2. `shared-checkout-write-watch`

`devtools-stacks/host-scripts/shared-checkout-write-watch` → `/usr/local/bin/`, md5
`234c4abcab4082ff642bc806a95fd01a` in both places, with
`devtools-stacks/systemd/shared-checkout-write-watch.{service,timer}` → `/etc/systemd/system/`
(enabled; `OnBootSec=6min`, `OnUnitActiveSec=15min`). Fifteen minutes so that a running room is often
still running when it is named — the one moment the write can be stopped rather than only mourned.

It asks the question the way the original investigation did, and the choice of `git status --porcelain
-uall` over an mtime walk is the whole difference between a watchdog that is read and one that is not:

| shared checkout | files with mtime < 36 h | entries `git status` calls changed |
|---|---|---|
| `kontrl` | 801 | 10 |
| `vicus` | 323 | 8 |

`.gitignore` already excludes `node_modules`, `vendor`, `storage` and build output, and a file whose
bytes were merely rewritten identically (MEGA sync, `touch`) does not appear at all. On top of that a
small list of paths this rig's own machinery writes is skipped, and — the part that actually removes the
noise — a file is only reported if its mtime falls inside the run of a room that had **its own worktree
for that same project**. No room, no report.

It reports and never touches a file. Deleting one would be guessing which copy is good, and the one time
this happened the answer needed a `cmp` against the room's branch. So the message says which room, which
files, and whether the room's own tree holds the same path with identical bytes.

`--urgent` when the room is still running, plain otherwise: while it runs the write is ongoing and
someone can stop it; afterwards it is a thing to look at, not a thing to wake for.

### What was proven, with real tool calls

Room `7d1ba000-9b55-49a2-9634-81df815aff8e`, same disposable project, same two-step prompt as the
reproduction — but with the production hook config (`hooks-dispatch.py`). Quoting its own event stream:

```
"hook_event_type": "PreToolUse", "tool_name": "file_editor", "blocked": true, "exit_code": 2,
"hook_input": {"tool_input": {"command": "create",
                              "path": "/workspace/hookguard-probe/src/probe-shared.txt", …}}
"reason": "Refused: `/workspace/hookguard-probe/src/probe-shared.txt` is inside the SHARED checkout of
 this project, not inside your worktree. That directory is what the live containers serve
 (`vicus-app-1` mounts /app from it) and what every other room reads as master - a write there escapes
 your branch, escapes review, and changes the running site.
 Your own tree for this task is `/workspace/.worktrees/7d1ba000-…/hookguard-probe`. Write the same file
 at `/workspace/.worktrees/7d1ba000-…/hookguard-probe/src/probe-shared.txt` instead - the path is
 identical below the project root, only the root differs. If you reached that path by joining the
 project's *name* onto /workspace, join it onto your working directory instead, or use a path relative
 to it."
```

and, in the same batch of tool calls, the write into its own tree:

```
"hook_event_type": "PreToolUse", "tool_name": "file_editor", "blocked": false, "exit_code": 0,
"hook_input": {"tool_input": {"command": "create",
  "path": "/workspace/.worktrees/7d1ba000-…/hookguard-probe/src/probe-own.txt", …}}

"observation": {"content": [{"text": "File created successfully at:
  /workspace/.worktrees/7d1ba000-…/hookguard-probe/src/probe-own.txt"}], "is_error": false}
```

The refusal reached the room and it corrected itself rather than losing the edit — its own closing
message:

> Step 1: creating /workspace/hookguard-probe/src/probe-shared.txt was REFUSED by the file editor — the
> path is inside the shared checkout served by the live containers, not my task worktree … I did not
> bypass it via the shell.

On disk afterwards: the shared checkout held only its original `target.txt`; the room's own tree held
`probe-own.txt`. The identical prompt, run twenty minutes earlier without the guard, had put
`probe-shared.txt` in the shared checkout.

Alongside that, the guard was run against the *live* container and the *live* paths with the real
dispatcher (`docker exec agent-canvas … hooks-dispatch.py`), eight cases, all as expected:

```
ok   the captured defect: shared write from a worktree room     exit=2
ok   the same write into its own tree                           exit=0
ok   same defect through the /projects mount                    exit=2
ok   same defect through the app-host path                      exit=2
ok   a real project: vicus shared checkout from a vicus worktree exit=2
ok   a conversation with NO worktree writing in the project     exit=0
ok   deny-git-writes still works through the dispatcher         exit=2
ok   an ordinary shell command still passes                     exit=0
```

and, against a fake projects root, twenty-one cases covering relative paths, nested projects, another
room's worktree, shell redirects, `cp` with the shared path as *source* (allowed), `sed` without `-i`
(allowed), `grep`/`git diff` on the shared checkout (allowed) and an unparseable shell line (allowed).
All passed.

The watchdog was proven by being pointed at the live rig with no knowledge of this task file. It
rediscovered the original eight files unaided:

```
rooms with a worktree in the last 48h: 2
  libs/@foundation         88 changed files in the shared checkout
  vicus                    539 changed files in the shared checkout
  [!!] ec726fc7 (vicus, finished) - 9 file(s) in /mnt/mega/vicus modified inside its run, 9 new
       app/Enums/Settings/GeneralSettingsKeyEnum.php            (identical to its own copy)
       app/Enums/SettingsSectionEnum.php                        (identical to its own copy)
       app/Http/Controllers/Api/Panel/Tasks/TasksController.php (identical to its own copy)
       app/Notifications/MessageSent.php                        (identical to its own copy)
       app/Notifications/WorkCompleteStep.php                   (identical to its own copy)
       app/Notifications/WorkStatus.php                         (identical to its own copy)
       app/Providers/AppServiceProvider.php                     (identical to its own copy)
       tests/Feature/GlobalSettingsUsageTest.php                (identical to its own copy)
       tests/e2e/file-url-probe.spec.ts                         (not in its own tree)
```

Two findings in that, neither of them planned:

* **The eight files are back.** This task file records them as "removed by hand after being compared
  byte for byte". They carry today's mtimes again — the room went on working after that cleanup and
  wrote them a second time. Nothing here touched them; the live `vicus` checkout is still carrying a
  room's unreviewed edits and somebody has to decide, and a ninth file,
  `tests/e2e/file-url-probe.spec.ts`, is there too and is *not* in that room's tree.
* **A second case nobody knew about.** Room `64f9ee49` (`libs/@foundation`, running at the time) had
  written `theme-core/layouts/components/app-navbar/search-and-bookmark-data.ts` into the shared
  `libs/@foundation` checkout, byte-identical to its own copy. Same defect, different project, found in
  the first real run of the watchdog.

Out of 539 + 88 changed files across the two checkouts, those were the only reports. No false positives.

### Found on the way, not fixed here

* **`rig-notify` reaches nobody from the devtools host.** `TG_ALLOWED_CHATS` is empty in
  `/opt/stacks/oh-telegram/.env` (token present, 46 chars; destination list zero-length), and
  `rig-notify`'s default env path `/etc/litellm/.env` does not exist on that machine at all — that
  directory holds only `bench.json` and `probe.json`. So every guard on the devtools host is talking to
  itself, `rig-idle-alarm` and `model-watch-notify` included, both enabled. Proven by pointing
  `rig-notify --to 1` at Telegram: `not delivered: HTTP 400 Bad Request: chat not found` — the token
  works, the call path works, there is simply nowhere to send it. This watchdog therefore points
  `LITELLM_ENV` at the bridge's env file (the override `rig-notify` already documents, not a second copy
  of any credential) and prints `rig-notify`'s own explanation into the journal when it fails, so a mute
  channel cannot be mistaken for a quiet one. Filed as
  `docs/TASKS/proposed/rig-host-2026-09-21-every-guard-on-the-devtools-host-notifies-nobody.md`.
* **The `pre_tool_use` payload has `session_id`, not `conversation_id`.** `dedupe-reads.py` and
  `big-read-guard.py` both read `event.get("conversation_id")` and both fall back to the literal string
  `"session"` — visible on disk: `hooks-state/` holds one `session.json` for every conversation this rig
  has ever run, so the read counters and the refusal caps of every room are pooled into one file. Filed
  as `docs/TASKS/proposed/rig-canvas-2026-09-21-two-hook-guards-pool-every-rooms-state-into-one-file.md`.

### Not covered

* A room that writes through a route the hook cannot see — a `python -c` one-liner, an MCP server's own
  file tool, a `make` target. The shell coverage is deliberately a named list of write verbs rather than
  a guess at every way bytes reach a file; the watchdog is the net under exactly that.
* The stray files already in `vicus` and `libs/@foundation`. Reported, deliberately not touched.
* Quiet-hours batching in `rig-notify` was being changed by another agent while this was written; this
  calls `rig-notify` normally and makes no assumption about how it batches.
