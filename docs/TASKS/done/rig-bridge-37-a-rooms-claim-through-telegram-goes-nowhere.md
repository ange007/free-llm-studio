---
id: rig-bridge-37-a-rooms-claim-through-telegram-goes-nowhere
project: free-llm
source: measurement
severity: major
evidence:
  - "`grep -n capture_outcome /opt/stacks/oh-telegram/bridge.py` -> one line, the `def` itself at 9362. No caller
    anywhere in the live file."
  - "`grep -n capture_outcome` against the committed mirror agrees - one line. `rig/bridge-task-outcome.py`'s own
    section 4 describes a call site that is absent from both the live file and the committed copy it patched.
    The wiring was written and never actually installed, or was installed and then lost to the same
    live-vs-mirror drift class `rig-repo-31` found and fixed for the gateway tools - not yet checked which."
  - "`docs/TASKS/done/rig-canvas-28-a-room-cannot-mark-its-own-task-done.md` proved `submit_task_outcome_v1` live
    by dispatching a room and reading its call back directly - a correct proof of the tool and the collector, but
    not a proof that the bridge's own dispatch path (`start_conversation`/whatever calls a room into being from
    Telegram) ever invokes `capture_outcome` on a real event stream. `rig-panel-34`'s later work built the panel's
    own independent reader (`record_outcome`) precisely because it could not lean on this function - it is not
    reachable from that side either, by design (different dispatch path), but its own investigation is what
    surfaced that the bridge side was never wired at all."
  - "So today: a room dispatched from the panel can report and (once `rig-panel-34`'s tag-size fix lands) be
    read back; a room dispatched from Telegram calls the same tool, the call is a real event in its history, and
    nothing on the bridge side ever reads it. The `/status`, `/active` and finished-notice text a person sees in
    Telegram still comes entirely from `execution_status` plus the plan-checkbox/mtime proxies `rig-canvas-28`
    already named as weak."
acceptance: "a room dispatched from Telegram whose agent calls `submit_task_outcome_v1` has that call read by
  the bridge and surfaced somewhere a person can see it - the finished-notice text, `/status`, or the room's own
  binding state - proven by a real Telegram-dispatched room calling the tool and the claim appearing outside the
  raw event log, not by re-proving the tool and collector in isolation again."
generated_by: measurement
---

# `capture_outcome` is defined, and calls itself never happen

Found while wiring the panel's dispatch path (`rig-panel-34`), not while looking for it. The finding cuts the
other way from what tonight's earlier work believed: `rig-canvas-28` proved `submit_task_outcome_v1` works by
dispatching a room and reading its outcome tag back directly - a real, correct proof of the tool itself and of
whatever reads tags after the fact. It was never a proof that the bridge's own message loop does anything with
the call when it happens live, because nothing in the bridge calls `capture_outcome` at all. One function,
zero callers, in a 13,000+ line file that otherwise wires everything it defines.

The practical consequence: a Telegram-dispatched room that faithfully calls the outcome tool today is exactly as
invisible to a person watching that topic as a room that never calls it. The finished-notice text, `/status`,
`/active` all still read `execution_status` and the plan-checkbox/mtime proxies - the three signals
`rig-canvas-28`'s own investigation named as the weak half of "did the work" vs. "produced a closing sentence."
The panel side of this exact gap is now closed (`rig-panel-34`); the Telegram side never was.

## What to check before wiring anything

`rig/bridge-task-outcome.py`'s own section 4 names a call site this task should find missing or misplaced -
read it first rather than re-deriving where `capture_outcome` was meant to be called from. Determine whether
this is: (a) code that was written and never actually installed on the live host, (b) code that was installed
once and lost to live-vs-mirror drift the way several other mechanisms were tonight (`rig-notify`'s hold/collapse
mechanism, `room_keys.py`), or (c) a call site that exists but doesn't reach this function for a reason not yet
understood (a dead branch, a guard that never passes). Each has a different fix; don't assume without checking
which.

## What "wired" should mean, concretely

Not a new mechanism - `rig-panel-34`'s `record_outcome()` is the working reference for what reading a claim back
into something visible looks like, on the other dispatch path. This task is about making the Telegram side do
the equivalent: `capture_outcome` (or its replacement) needs an actual caller in the event-processing loop, and
whatever it produces needs to reach a place a person watching the topic would see it - not just a tag nobody
reads from that side.

## What not to do

Do not re-prove the tool or the collector - both are correct, per `rig-canvas-28`'s own live test. Do not build
a second implementation of outcome-recording parallel to `rig-panel-34`'s panel-side one if the two can share
logic; check first whether `record_outcome`'s approach (read the room's own event stream for the tool call,
independent of any goal-record mirror) can be reused directly rather than reinventing a bridge-specific version.

---

# Done - 2026-09-13

Patch: `rig/bridge-outcome-reaches-the-topic.py`. Installed live on 109, `oh-telegram` restarted, healthy.

## Which of the three scenarios it was: (a), never installed - and why

Not drift, and not a dead branch. `rig/bridge-task-outcome.py` is a four-hunk patch whose **fourth hunk
guarded itself out of existence on its own first run**:

```python
# hunk 1 inserts, among other things, the line `def capture_outcome(cid):`
if "OUTCOME_TOOL =" not in src:
    src = src.replace(ANCHOR_REVIEW, TOOL_SRC + ANCHOR_REVIEW, 1)
...
# hunk 4, several hundred lines later
if "capture_outcome(cid)" not in src:          # already true, because of hunk 1
    src = src.replace(ANCHOR_FIN, NEW_FIN, 1)
```

`def capture_outcome(cid):` contains the substring `capture_outcome(cid)`, so hunk 4's idempotency guard
read as "already installed" the first time the script was ever run. The script then found `src != original`
(hunks 1-3 had changed it), passed `ast.parse`, installed, and printed success. A silent three-quarters
install with no failure anywhere to notice.

Evidence it was never installed rather than lost afterwards:

- `bridge.py.bak-task-outcome` exists beside the live file - the script did run.
- Hunks 1-3 are present in both the live file and the committed mirror; hunk 4 is in neither.
- Every revision of `devtools-stacks/oh-telegram/bridge.py` since `ef488f0` (archive: «rig-canvas-28: a room can state its own outcome, as data») (rig-canvas-28, the commit that
  added the tool) greps to exactly **one** occurrence of `capture_outcome(cid)` - the `def` line. The call
  site has never existed in any committed revision.
- The anchor hunk 4 wanted was present and unchanged in the live file the whole time, so it would have
  applied had it been reached.

## What was installed

Following `review-server`'s `record_outcome()` rather than building a second mechanism - the room's **own
event stream** is the source, not any goal-record mirror:

1. The missing caller, in `events_loop`'s finished-turn branch: `capture_outcome(cid, chat_id, thread)`.
2. `capture_outcome` now announces as well as records, because recording alone left the claim in the
   conversation's `tags`, which nothing on the Telegram side reads. A said-marker (`outcome_said`) lives in
   the goal row, so the notice survives a restart without repeating and the tags are not rewritten every poll.
3. Three readers a person actually has: the **topic** (said once, when the claim is first captured),
   **`/status`** (beside the inferred status, never instead of it), and the **`/active`** listing (free - the
   listing already carries `tags`).

The five declarations `review-server`'s `outcome_tool_drift()` compares byte-for-byte (`OUTCOME_TOOL`,
`OUTCOME_TOOL_NAMES`, `OUTCOME_TOOL_SPEC`, `OUTCOME_STATES`, `outcome_tool_call`) were deliberately not
touched; the guard was run against the patched file before install and reports `no drift` both before and
after.

## Live proof - a Telegram-dispatched room, its claim, and where it surfaced

Room `f559c51f-c779-4866-b631-c2ade911ff0b`, dispatched through the bridge's own `start_conversation()` -
the same function `/new` calls, same create body, same `ensure_topic()` + `bind()` - into real forum topic
**10995**. The canvas confirms the room was handed the tool by that path:

```
client_tools: ['ask_user_v2', 'submit_task_outcome_v1']
```

The room called it (`ActionEvent`, `2026-09-13T10:12:12`, `state=done`). The **running bridge's own loop**
then read it - this line is the installed call site firing, not a hand call:

```
10:17:02 підсумок: f559c51f сказала: done
```

And what a person watching topic 10995 saw (message 11008, read back through `forwardMessage`):

```
✅ Кімната підбила підсумок: done
Я виконала перевірку зв'язка системи, якій було доручено. Першим кроком запустила команду uname -sr
у терміналі, щоб дізнатися версію ядра та ім'я хоста — вона повернула Linux 6.17.2-2-pve, ...

підстава: Linux 6.17.2-2-pve
Sun Sep 13 10:08:43 UTC 2026

Це заявка кімнати, а не рішення: задачу закриває людина після перевірки.
```

`/active` and `/status`, rendered from the live data by the patched expressions:

```
/active f559c51f   finished  rig-bridge-37 перевірка підсумку   ✅ каже: done
/active 3931ac24   finished  💄 Pie-js component task
/active c55b54bc   finished  ♻️ Refactor pie-js to modern library

підсумок кімнати: **done** — Я виконала перевірку зв'язка системи, якій було доручено. ...
підстава: Linux 6.17.2-2-pve
```

A room that never called the tool shows nothing, which is the distinction this task was written to make
visible: silence now reads as silence rather than as success.

## Part 2 - the 256-vs-400 truncation `rig-panel-34` flagged at `bridge.py:6846`

Reproduced first, through the bridge's own client shape, against the live canvas
(`.scratch/bridge37-tagmax-probe.py`):

```
len    code   outcome   note len   detail
100    200    'done'    100
255    200    'done'    255
256    200    'done'    256
257    422    ''        0          value_error, loc ["body","tags"]
400    422    ''        0          value_error, loc ["body","tags"]

fit len 400 -> 200, outcome='done', note kept 256 chars, ends '…'
```

The ceiling is 256 and the failure is total - the `outcome` enum was thrown away by the over-long
`outcomenote` in the same request. On the bridge side this is worse than it was on the panel's, because
`tags_mirror` sends **every** `TAG_FIELDS` key in one map: one over-long note also stops `branch`, `merged`
and `testgreen` from being mirrored, so the room reads back as one that neither reported nor worked.
`outcome_note` is fed from `str(args.get("notes") or "")[:600]`, so a room writing the two sentences the
tool asks for clears 256 easily.

Fixed with `tag_fit()` (255 + an ellipsis), the same shape and the same reasoning as `review-server`'s -
the untruncated text stays in the room's own event log. Applied to every tag value, not just the note: the
ceiling always applied to all of them, the short ones simply never reached 400.

Proven in the same live run rather than only by probe - the room's note was **600 characters**:

```
goal row  outcome_note : 600 characters
tag       outcome      :   4 chars
tag       outcomenote  : 256 chars  <- cut, ends with an ellipsis
```

Before the fix `str(val)[:400]` would have sent 400 characters, taken a 422, and written **neither** tag.

## Adjacent finding, not fixed here (out of scope)

The binding this test wrote into `/data/state.json` from another process was **not** picked up by the
running bridge: `refresh_state()` logged no `стан: підхопив ...`, the binding's `last_ts` never advanced,
and the room's own messages were never relayed into its topic until `oh-telegram` was restarted - after
which the same binding was polled immediately and the claim captured within one cycle. `refresh_state()`'s
docstring says cross-process bindings are supposed to be merged in, and on this run they were not. Worth a
task of its own; it is not what rig-bridge-37 was about, and the proof above was taken after the restart, on
a binding the bridge genuinely owned.
