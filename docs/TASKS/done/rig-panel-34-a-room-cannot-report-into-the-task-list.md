---
id: rig-panel-34-a-room-cannot-report-into-the-task-list
project: free-llm
source: measurement
severity: major
evidence:
  - "`pct exec 109 -- grep -c 'client_tools' /usr/local/bin/review-server` -> `0`. The panel's dispatch path
    sends no client tools at all, so a room created from a task card has nothing to report an outcome with."
  - "The same grep against the bridge: `grep -c 'client_tools' /opt/stacks/oh-telegram/bridge.py` -> `2`, and
    the tool itself is fully implemented there - `bridge.py:9232 OUTCOME_TOOL = \"submit_task_outcome_v1\"`,
    `9237 OUTCOME_TOOL_NAMES = (OUTCOME_TOOL,)`, with the collector at 9282-9286. It landed and was proven live
    tonight (`docs/TASKS/done/rig-canvas-28-a-room-cannot-mark-its-own-task-done.md`), but only on the bridge's
    own dispatch path. The tool exists in the wrong hand: Telegram-dispatched rooms can reach it, panel-dispatched
    rooms cannot."
  - "State of the list as the owner sees it, 2026-09-13: `docs/TASKS/*.md` = 13 open, `docs/TASKS/done/*.md` = 30.
    The panel is not wrong - those thirteen genuinely are open. Nothing closes a task except a person moving the
    file, and most of tonight's honest partial closures (struck-through done parts, owner-decision remainders)
    correctly stay open."
  - "`room-outcome-audit`'s own docstring, quoted in `rig-canvas-28`'s investigation: *the canvas cannot tell
    'did the work' from 'produced a closing sentence'*. Today the panel infers completion from `execution_status`
    plus a `- [ ]` grep plus the task file's mtime - three proxies, none of which is the room's own claim."
  - "`rig-canvas-28` also measured why a room cannot simply edit the file itself: `/workspace/free-llm` inside
    `agent-canvas` is not a git repository, the dispatch brief (`DISPATCH_BRIEF`, `review-server`) ends with
    **Do not commit.**, and the `rig-tasks` skill's step 7 (\"move your task file into `done/`\") never reaches a
    room at all - `grep -c 'rig-tasks'` and `'docs/TASKS'` in `bridge.py` are both 0."
acceptance: "a room dispatched from a task card in the panel can report its own outcome through
  `submit_task_outcome_v1` (the tool reaches it, proven by a real panel dispatch, not a Telegram one); the panel
  card displays what the room actually claimed - the outcome and its note - rather than only the three proxies it
  infers from today; and a task file reaches `done/` as a consequence of a recorded outcome plus a review verdict,
  never by the room writing to the file it is judged by."
generated_by: measurement
---

# The tool for a room to say "done" exists, and the panel cannot hand it over

The owner's observation is the whole finding: free-llm tasks sit in the panel as open, and nothing ever moves
them. That is not a display bug. The list is accurate. What is missing is any path by which work performed in a
room becomes a closed task, and the reason is narrower than it looks - most of the mechanism landed tonight, in
the wrong dispatch path.

`submit_task_outcome_v1` was built and proven live on 2026-09-12/13: a room calls it, `outcome=done` and a note
land in the conversation's tags, the collector reads them back. It works. But `review-server` sends no
`client_tools` when it creates a conversation, so exactly the rooms the owner is looking at - the ones dispatched
from task cards - are handed no tools to answer with. A room dispatched from Telegram can report; a room
dispatched from the panel cannot. The cards that show "open" are precisely the ones structurally unable to say
otherwise.

## What to build, in order

1. **`review-server` sends `client_tools` on dispatch.** Without it the other two are decoration. Follow whatever
   shape `bridge.py` already uses when it creates a conversation - the tool names are a tuple for a reason
   (`memory/canvas-client-tool-versioning.md`: change a tool's schema without bumping its name and no new
   conversation can be created at all), so reuse the constant, do not re-declare it.
2. **The card shows the claim, not only the inference.** When a room has reported an outcome, the panel should
   render it - the verdict and the note the room wrote - beside, not instead of, the status it already computes.
   Both are useful and they disagree in the interesting cases; the point of `room-outcome-audit`'s own admission
   is that the inferred half is weak on its own.
3. **Moving to `done/` is the rig's action on a recorded claim, never the room's.**

## The principle worth not breaking

A room must not write to the task file it is being judged by. This is already stated in
`docs/TASKS/proposed/free-llm-self-repair-03-the-gate-for-infra-work.md`, and the reasoning holds here exactly:
a room editing the `evidence:` or `acceptance:` of its own task is editing the ruler. The `rig-tasks` skill's
step 7 asks an agent to move its own file into `done/`; for a self-directed local agent that is fine, and for a
dispatched room it is not the same act.

So the direction of trust runs one way: **the room claims, the rig records, a person or a review verdict
decides.** The room reports through the tool; the bridge or panel writes that claim where it can be read; the
file moves when there is both a recorded outcome and a passing review (`merge_allowed` already encodes what
"passing" means, and `rig-canvas-25` wired the independent reviewer that produces it). Nothing in this chain
requires giving a room filesystem access to `docs/TASKS/`, and nothing should.

## Deliberately not in scope

* Auto-closing anything without a review verdict. The gate that exists (`rig-canvas-23`, `rig-canvas-25`) was
  built precisely so that a claim is not a decision; this task feeds that gate, it does not bypass it.
* The `0600`-from-MEGA trap that used to stop a room even *reading* its task file - fixed on 2026-09-13, and the
  prevention half is recorded as owed in `rig-canvas-28` rather than here.

## Measured 2026-09-13, from `rig-host-02`: the claim is made, read, and then dropped at the last hop

Found while proving a room to completion on 109 for `rig-host-02`, so it is evidence rather than a
proposal. The chain this task built works up to its final write and then fails silently on **every**
panel-dispatched room.

A throwaway room (`35e33232`) finished, did the work, and called the tool correctly:

```
submit_task_outcome_v1  ActionEvent  {"state": "done", "acceptance_quote": "$ cat HELLO.txt\n...", "notes": "..."}
```

`room_outcome()` read it — replaying the panel's exact request returns `match, state= done`. Then:

```
/var/lib/review-server/actions.log
  05:09:39 room outcome NOT written 35e33232 -> HTTP Error 422: Unprocessable Content
  05:09:39 room outcome NOT written b313d698 -> HTTP Error 422: Unprocessable Content
  05:10:15 (the same two again)   05:12:16 (and again)
```

so the panel showed `"outcome": ""` for a room that had said `done` — indistinguishable, on the page,
from a room that said nothing, which is the one distinction this task exists to draw.

**Cause, measured against the canvas rather than inferred.** Five PATCHes with one tag value varied:

| tag value | result |
|---|---|
| `done` | 200 |
| 400 chars, no newline | **422** `Value error, Tag value for 'probe' exceeds maximum length of 256 characters` |
| a value containing a newline | 200 |
| Cyrillic | 200 |
| a non-string (`int`) | **500** `object of type 'int' has no len()` |

`record_outcome` truncates to **400**: `want["outcomenote"] = notes[:400]` and `want["outcomequote"] =
quote[:400]`. The canvas caps a tag value at **256**.

Two things make it worse than an off-by-something:

1. **`PATCH` replaces the whole tag map** — this file's own comment says so, and says the bridge learned
   it by erasing a tag it had just written. So one over-long value loses the *entire* write: not merely
   the quote, but `outcome` itself, and `keyed`, `workdir`, `branch` and `nativebranch` would go with it
   if the call ever succeeded with a short map. A room that says nothing is recorded identically to a
   room that says everything.
2. **The better the evidence, the likelier the loss.** `acceptance_quote` is meant to carry the run that
   meets the acceptance — a transcript. The room above quoted `cat`, `od -c` and `ls -la`, about 330
   characters, and that is what cost it its outcome. The field is designed to be long and the transport
   refuses long.

The fix is `[:256]` rather than `[:400]` on both fields (and `str()` on the value, for the 500 above) —
but the decision of *what* to truncate to 256 belongs here: a quote cut at 256 may no longer show the
run, so storing the state plus a short note and keeping the quote somewhere without the cap may be the
better shape. Named, measured, not decided.

Confirmed the rest of the chain is sound by writing the short form by hand afterwards: with
`outcome: done` in the tags, `/api/dash/tasks` renders
`"room": {"cid": "35e33232", "status": "finished", "outcome": "done"}`. Everything except the truncation
constant works.

## Steps 1 and 2, built and proven 2026-09-13 (step 3 followed the same night — see the last section)

`rig/panel-room-reports-its-outcome.py` installs all of this into `review-server`; it is idempotent, and
`grep -c client_tools /usr/local/bin/review-server` has gone **0 → 1**.

### 1. The panel sends the tool

The two files cannot share the constant, and this was measured rather than assumed: `bridge.py` runs inside
the `oh-telegram` container, whose entire mount list is

```
/root/.openhands-canvas -> /canvas      /opt/stacks/oh-telegram/data -> /data
/root/canvas-workspace/hooks.json       /root/oh-subagents -> /subagents
/opt/stacks/oh-telegram/bridge.py -> /app/bridge.py
```

`/usr/local/lib/free-llm` — where `review-server` already shares `room_keys` with the host's other scripts —
is not among them, so an import would mean editing the stack **and** `bridge.py`, which was under another
agent's hand. So the block is a **verbatim copy**, and because a copy that drifts by one word is the exact
shape `memory/canvas-client-tool-versioning.md` warns about (one tool name, two schemas, `422` on every
create — on whichever path creates second), `outcome_tool_drift()` reads both declarations back out of the
two files with `ast.get_source_segment` and reports a difference. Measured after deploy, all five
declarations byte-identical:

```
OUTCOME_TOOL        4702b1ee247ddaac  4702b1ee247ddaac  SAME
OUTCOME_TOOL_NAMES  381aefbcc484e6dc  381aefbcc484e6dc  SAME
OUTCOME_TOOL_SPEC   7ccc27492b98f3f0  7ccc27492b98f3f0  SAME
OUTCOME_STATES      7e38ef49fe16e2d2  7e38ef49fe16e2d2  SAME
outcome_tool_call   18e1449a4045cc39  18e1449a4045cc39  SAME
```

`ASK_TOOL_SPEC` is deliberately **not** sent: `DISPATCH_NOTES` tells this room *"Nobody is going to answer
you"*, and that is true here — a panel dispatch has no chat behind it. `DISPATCH_NOTES` gained a paragraph
naming the tool, its four states, and the sentence that matters: *"It records what you claim; it does not
close the task."*

### 2. The panel records the claim, because nothing else will

A panel dispatch writes no goal record — this file's own `canvas_rows()` says so — and the bridge's
`capture_outcome` → `save_goal` → `tags_mirror` chain mirrors a goal row, so for these rooms there is
nothing to mirror and never will be. `record_outcome()` therefore reads the room's own call out of its
events and writes it into the conversation's tags under the bridge's key names (`outcome`, `outcomenote`
from `TAG_FIELDS`), so `room-outcome-audit`, the bridge and the page all keep reading one place. Only
rooms tagged `source: panel-dispatch`: writing to a bridge-owned room would race its `tags_mirror`, which
rebuilds the whole map from its own row.

### The 256-character cap, answered

The section above (`from rig-host-02`) measured this against a half-deployed state of exactly this change,
and it was right: `[:400]` against a cap of 256, losing the whole PATCH including the `outcome` enum. It
left the design question open — *what* to cut to 256, given that a quote cut at 256 may no longer show the
run. Decided here, and the reasoning is that the cap is a display constraint rather than a storage one:

* `tag_fit()` cuts to 255 and appends `…`, so a truncated value is visibly truncated rather than quietly
  wrong, and the enum — the part a machine reads — is never the part that is lost.
* The **uncut** text is already stored: it is the `ActionEvent` in the room's own events, which is where
  `room_outcome()` read it from and which has no cap. Nothing needs a new store; a reader that wants the
  whole quote reads the event, and the tag is the index into it.
* Every value goes out through `str()`, which also disposes of the `500 object of type 'int' has no len()`
  named above.

### Proven live, through the page, on the panel's own dispatch path

Clicked **взяти в роботу** on the `vicus-arch-46-task-edit-split` card at `https://<panel>/dash` (a real
card, a real browser, not the API and not Telegram). Room `b68a3553-c1e7-4993-a5db-943348988d3d`:

* **created without `422`**, and the tool is on it — read back off the live conversation:

```
client_tools on the conversation = ["submit_task_outcome_v1"]
agent tools = ['terminal', 'file_editor', 'task_tracker', 'browser_tool_set', 'submit_task_outcome_v1']
```

* **the room called it**, after ~20 minutes of real work (`serverkit_install_deps`, `serverkit_run_e2e`,
  `file_editor`, `task_tracker`) and one message telling it to record and stop:

```
{"state": "partial", "acceptance_quote": "",
 "notes": "Зроблено лише підготовку: git status чистий; базові заміри записано у файл задачі
           (code-health: Edit.vue 728, Step.vue 539, data() 69 — збігається з evidence; збірка
           «✓ built in 28.85s»; e2e bundle-size «3 passed (10.3s)») …"}
```

* **the panel recorded it**, with nobody reading its prose — `actions.log`: `room outcome b68a3553 ->
  partial: …`, and on the conversation: `"outcome": "partial", "outcomenote": "Зроблено лише підготовку…"`
  (cut at 256 with the `…`, beside the untouched `source`/`task`/`project`/`branch`/`workdir`).
* **the card shows both signals, and they disagree** — which is the case this task was written about.
  `/api/dash/tasks` for that card:

```
"room": {"cid": "b68a3553", "status": "finished", "outcome": "partial", "outcome_quote": ""}
```

  and on the page itself, the pill `каже partial` beside the slug with the note as its tooltip, and in the
  detail box, under the `acceptance:` it is a claim about: `Кімната повідомила: partial b68a3553 …`. The
  inferred half still says `finished`. An empty `acceptance_quote` on a `partial` is a result too, and it
  is now visible as one.
* **silence is still silence**: the five other finished panel-dispatched rooms (`3931ac24`, `c55b54bc`,
  `906b2a3f`, `fcca452d`, `a4f69e5c`) were swept in the same pass and got no `outcome` tag, because none of
  them ever called the tool. `767b2f21`'s empty `FinishAction` and `a4f69e5c`'s 430-passing run do not look
  alike in the record any more.

The test room was deleted afterwards (`DELETE -> 200`, then `GET -> 404`), its branch removed
(`task/vicus-vicus-arch-46-task-edit-spli-b68a3553`), its 29 MB worktree removed, and
`git -C /mnt/mega/vicus status` left as it was found. The canonical task file was never touched
(`vicus-arch-46-task-edit-split.md`, mtime still `Sep 2 08:35`) — the room worked only in its worktree.

### Acceptance, item by item

* **the tool reaches a room dispatched from a task card in the panel** — met, quoted above, on a real
  panel dispatch driven from the page.
* **the card displays what the room claimed, the outcome and its note, rather than only the three
  proxies** — met, and beside the inference rather than instead of it: the page shows `finished` and
  `каже partial` at once.
* **a task file reaches `done/` as a consequence of a recorded outcome plus a review verdict** —
  met later the same night, through `merge_allowed` and the independent reviewer rather than around
  them. See *"Step 3, wired and proven"* at the end of this file. At the time this section was written
  it was not attempted, and deliberately so: wiring a "move to done" driven by the room's own claim
  without that gate is the exact wrong direction this file's *"principle worth not breaking"* names.

### Measured on the way, not fixed here (`bridge.py` is under another agent's hand)

1. **`capture_outcome` is dead code on the bridge.** `grep -n 'capture_outcome' /opt/stacks/oh-telegram/bridge.py`
   gives exactly one line — `9362:def capture_outcome(cid):` — and the committed copy agrees.
   `rig/bridge-task-outcome.py`'s section 4 was meant to call it in the `status == "finished"` branch and
   that call site is absent from both. So **no bridge-dispatched room's outcome is recorded either**, and
   `rig-canvas-28`'s live proof was a direct invocation rather than the wired path. The panel now has its
   own reader and does not depend on this; the Telegram path still does.
2. **`tags_mirror` has the same latent 422.** `bridge.py:6846` is still `want[key] = str(val)[:400]`
   against the canvas's cap of 256. It has not been hit only because the notes written through it so far
   were short; `outcome_note` is the field that will hit it, and when it does it will lose the whole tag
   map, not just the note.

> **Both resolved by `rig-bridge-37` (2026-09-13).** Finding 1: the call site was never installed rather
> than lost — `rig/bridge-task-outcome.py`'s hunk 4 guarded on `"capture_outcome(cid)" not in src`, which
> its own hunk 1 had already made true by inserting `def capture_outcome(cid):`, so it skipped itself on
> the first run and printed success. `capture_outcome` now has a caller in `events_loop` and surfaces the
> claim in the topic, `/status` and `/active`. Finding 2: fixed with a `tag_fit()` of the same shape as
> this file's, and the prediction above was exactly right — the proving run's room wrote a 600-character
> note, which now lands as a 256-character tag ending in an ellipsis with the `outcome` enum intact. The
> ceiling was measured directly: 256 passes, 257 takes the whole map down with a `value_error` on
> `["body","tags"]`. See `docs/TASKS/done/rig-bridge-37-a-rooms-claim-through-telegram-goes-nowhere.md`.

## Step 3, wired and proven 2026-09-13 — the gate closes the task, and nothing else does

`rig/panel-a-verdict-closes-the-task.py` installs it. Nothing was designed here: the claim
(`record_outcome`, above) and the verdict (`merge_allowed`, `start_reviewer`,
`collect_reviewer_verdicts` — `rig-canvas-23`/`rig-canvas-25`) both already worked, in different
processes, and neither could see the other.

### Why the two halves had to stay in different processes

Measured rather than assumed, and it decides the whole shape:

* only `review-server` may move a file under `docs/TASKS` — it runs on the host and owns
  `PROJECTS_ROOT`. The `oh-telegram` container's whole mount list is quoted in step 1 above:
  `/canvas`, `/data`, `/subagents`, `bridge.py`. **The bridge cannot see `/mnt/mega` at all.**
* only `bridge.py` can answer `merge_allowed()`. That rule reaches into the goal record, the run's
  freshness against the branch head (`run_still_valid`), its scope, and a `git diff` run through the
  canvas's own bash tool. Re-deciding it on the panel's side is the drift `outcome_tool_drift()` was
  written to catch, and this rule is far larger than a tool declaration.

So: **the bridge decides, the panel acts.**

1. `publish_merge_gate(cid)` (new, beside `merge_allowed`) calls `merge_allowed` — the single
   definition, not a copy — and writes its answer into the task's record as `merge_ok`/`merge_why`.
   `TAG_FIELDS` carries both into the conversation's tags (`mergeok`, `mergewhy`), beside the
   `outcome` the room itself reported. Called from the two places this rig already weighs a room's
   finished-and-reviewed state: `collect_reviewer_verdicts` (the moment a verdict becomes known) and
   `maybe_offer_merge` (`rig-canvas-23`'s own guard site, where `merge_ask_key` has just asked
   `merge_allowed` the same question anyway).
2. `take_reviews` learns one more request file, `<cid>.reviewer.json` → `start_reviewer`. The
   independent reviewer's only trigger was the `revsub:` button on `ask_merge`'s Telegram keyboard,
   which a panel-dispatched room — with no topic behind it — can never reach. Asked for through the
   directory the review page already uses to reach the bridge's loop; the panel gets a `рев'ю` button
   on the task card and a `POST /api/dash/room {"action":"review"}` behind it. No second review
   mechanism.
3. `close_task_on_verdict()` in `review-server`, called from the sweep in `dash_tasks()` that already
   walks every live room against every task file and already calls `record_outcome()` there — the same
   pass, one more thing done in it, not a new poll loop. It moves the file when, and only when, the
   room's tags carry `outcome == done` **and** `mergeok == True`.

### Which file moves, and why that is not ambiguous

`task_file_of()` answers it from the conversation's own tags: only a panel dispatch names a task file,
because only `dispatch_task` writes `task` and `project`, and the file is
`<PROJECTS_ROOT>/<project>/docs/TASKS/<task>.md` — the same path `dash_tasks()` read it from, in
**whichever project's repository that is**, which is usually not free-llm. The proof below moved a file
inside `libs/@foundation`. A Telegram-dispatched room names no task file at all (`grep -c 'docs/TASKS'`
in `bridge.py` is still 0, as this file's own evidence measured), so nothing is guessed for one and
nothing moves. `dispatch_task` also now writes the bridge's plural `projects` tag: without it
`tags_recall`/`row_projects` see no project for a panel room, and `merge_allowed`'s docs-only escape
has no diff to look at — every panel room's gate would answer "no run recorded" whatever the review
said.

### Proven live on 109, on real panel dispatches, all four cases

Three throwaway task files, three real rooms dispatched through `POST /api/dash/task` (the panel's own
dispatch, the endpoint its button posts to), each with its own native worktree and its own minted key.

* **Positive — both signals, and the file moves.** Room `dd14c274` (`libs/@foundation`) did the work,
  committed one `.md` on its own branch, and an independent reviewer started **from the panel** read
  that branch and returned `ok`:

```
11:57:37 рев'ю: dd14c274: рев'ювера cba20c90 поставив на прохання панелі
12:00:14 рев'ю: вердикт інструментом: ok, знахідок 2
12:00:15 ворота: dd14c274: можна - дифф без коду (лише текст) - прогін тут незастосовний
```

  With the verdict in and **no** claim, the file stayed open (see the next bullet). Twelve minutes
  later the room reported through the tool, and the very next sweep closed it:

```
12:12:14 room outcome dd14c274 -> done: rig-panel-34 proof-02: прогони pwd, git rev-parse …
12:12:14 task closed dd14c274 -> rig-panel-34-proof-02-review-without-a-claim.md -> done/
         (the room reported done, and the gate said yes: дифф без коду (лише текст) - прогін тут
          незастосовний)
```

  `/api/dash/tasks` for `libs/@foundation` went `6 open / 11 done` → `5 open / 12 done`, and the file
  was in `docs/TASKS/done/` on disk.

* **Negative — a verdict with nothing claimed beside it.** The same room between 12:00 and 12:12:
  `merge_ok = True`, `reviewed = True`, `outcome = ''`. Two sweeps ran over it in that window and
  `ls docs/TASKS/` still held the file; `done/` was empty.

* **Negative — a claim with no verdict.** Room `ad5716eb` reported `done` at 12:00 with no review
  anywhere: `outcome = 'done'`, `merge_ok = False`, `reviewed = False`. Swept in the same pass as the
  bullet above and left exactly where it was.

* **Negative — a claim with a verdict that refused.** The same room then got a real reviewer, which
  answered `diagnosis` rather than `ok`:

```
12:07:24 рев'ю: вердикт інструментом: diagnosis, знахідок 0
12:07:24 ворота: ad5716eb: не можна - рев'ю просило правки (кіл: 1) і схвалення не давало
```

  so `outcome = done` and `mergeok = False` stood side by side on the card, and the file stayed open.
  This is the case the clause exists for: the claim was `done`, and it was not what decided.

A fourth room (`b4313a6c`, `kontrl`) reported `partial` and is recorded under *"found on the way"*
below. All three rooms, both reviewer conversations, three worktrees, three branches, three room keys
and all three throwaway task files were removed afterwards; `libs/@foundation` and `kontrl` were left
with the same `HEAD` and the same working-tree state they were found with.

### Found on the way, and how each was handled

1. **`start_conversation` could not create a room for any project whose name holds `/` or `@`.** Found
   by asking the panel for a reviewer over a `libs/@foundation` branch:
   `POST /conversations -> 422 {"loc":["body","observability_span_name"]}`. `bridge.py` built that
   field as `"task:%s" % projects[0]` and the canvas validates it against a narrow alphabet. Probed
   directly, same body otherwise: `task:libs/@foundation` and `task:libs@foundation` are refused,
   `task:libs-foundation` and `task:kontrl` pass. That is **seven of this rig's eleven projects** —
   every `libs/*` and `components/*` — unable to get a room on either dispatch path, behind a 422 that
   names a tracing field instead of the project. Fixed, because clause (c) is unreachable without it:
   `rig/bridge-a-span-name-the-canvas-accepts.py` adds `span_name()`, which cleans the label to the
   alphabet the canvas accepts (`-`, the same separator `rig_branch_name` already uses on those names).
2. **`kontrl`'s worktrees are cut 403 commits behind `master`.** Room `b4313a6c`'s worktree stood on
   `f804929 Big update!`, which predates `docs/TASKS` entirely — so the room could not find its own
   task file in its own tree, read it out of the shared checkout instead, and reported `partial`
   because step 2 (commit) was impossible. `rev-list --count master..<branch>` = 0,
   `<branch>..master` = 403. `libs/@foundation`'s worktrees are cut from a current head and behaved
   correctly, so this is one project's checkout rather than the worktree mechanism. Not this task's
   boundary; named here with the measurement rather than left to be rediscovered.
3. **The live `review-server` on 109 was six lines behind the committed one** when this work started —
   `rig-host-29`'s `APP_HOST`/`rigconf` change is committed and was never deployed. Both copies were
   patched independently rather than by copying one over the other, so that gap is unchanged: neither
   widened nor silently closed by this commit.
