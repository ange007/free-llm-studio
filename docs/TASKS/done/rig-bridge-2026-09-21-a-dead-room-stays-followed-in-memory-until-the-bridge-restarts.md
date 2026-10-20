---
id: rig-bridge-2026-09-21-a-dead-room-stays-followed-in-memory-until-the-bridge-restarts
project: free-llm
source: measurement
severity: major
evidence:
  - "Measured 2026-09-21 on 109: `agent-canvas` answered 404 to `GET /api/conversations/<id>` for four
    conversations - `5ff61f5c`, `6f21908a`, `93547f2e`, `e69814ca` - **3,696 times each**, 14,784
    requests in total, roughly 30% of every line in the canvas log since 2026-09-16 18:00."
  - "The requests came from `172.20.0.3`, which `docker inspect` names as the `oh-telegram` container -
    the bridge, not the panel and not the audit."
  - "Cadence: ~45 requests per dead id per 20 minutes, i.e. one every ~27s per id, steady for five days
    while the rig dispatched nothing at all."
  - "The conversations stopped existing when the `agent-canvas` container was recreated at 2026-09-16
    18:00 - which is exactly when the log's 404 run begins."
  - "**Not the goal records.** After `oh-telegram` was restarted 2026-09-21 13:2x the polling stopped
    dead: three minutes of canvas log afterwards contain 16 requests, all for the one live room
    `86ba2a06`, and none for any of the four. The four `*.goal.json` files were still on disk,
    unrenamed - so whatever held them did not survive a restart and was never read from disk."
  - "Bindings are not it either: `state.json` holds exactly one binding and it carries no
    `conversation_id`."
acceptance: "A room that the canvas stops knowing about is dropped from whatever the bridge follows it
  with, without a restart. Proven by deleting a live conversation out from under the bridge and showing
  the requests for it stop within a few cycles - and that the bridge survives a restart with the same
  behaviour, i.e. the fix is not itself in memory only."
generated_by: measurement
proposed_on: 2026-09-21
---

# Something in the bridge follows a room forever, and only a restart forgets

The polling is real, measured, and large: four conversations that no longer exist were asked about
every 27 seconds each, for five days, 14,784 times. It is also, by the evidence, *in memory*: restarting
`oh-telegram` stopped it instantly while leaving every file on disk exactly as it was.

That rules out the two structures worth suspecting first. It is not the goal records - they are still
there, unrenamed, and a fix that retires them on repeated 404s (shipped 2026-09-21, `active_tasks()`)
did not fire, because whatever was asking was not reading them. It is not the topic bindings - there is
one, and it points at no conversation.

So some list built while the rooms were alive keeps them after they die, and only process death clears
it. That is worth finding rather than living with, for two reasons beyond the wasted requests:

- **It hides the real room list.** `reap` refuses to act on an empty room list because it cannot tell
  "no rooms" from "the canvas did not answer" - and 404 noise on this scale is exactly the kind of
  answer that makes a list untrustworthy.
- **It comes back.** A restart clears it, so it looks fixed; the next room that dies while being
  followed starts the next five-day run.

The shipped `retire_gone_record()` is still the right shape for the disk-backed half of this - a record
the canvas 404s three times running is set aside instead of asked again. What is missing is the same
rule applied to whatever the bridge holds in memory, which this task is about finding.

## Done 2026-09-21

**The premise of this file was wrong, and that is the main finding.** Nothing in the bridge's memory was
holding those rooms. The asker is `goal-watch.py`, and it reads the records from disk:

```
# systemctl cat goal-watch.timer goal-watch.service
[Timer]   OnUnitActiveSec=5min
[Service] ExecStart=/usr/bin/docker exec oh-telegram python3 -u /data/tools/goal-watch.py
```

A `docker exec` into the bridge's container is why every request carries the bridge's container address
(`172.20.0.3`), and a *new process every five minutes* is why a restart of `oh-telegram` looked like a
cure: the window it was judged in was three minutes and the timer's interval is five. The restart
stopped nothing; the timer simply had not fired yet.

Isolated by experiment rather than by reading, 2026-09-21: `systemctl stop goal-watch.timer` for
12 min 50 s (20:41:04-20:54:04 UTC). Requests to the canvas for the four dead ids inside that window:

```
window 20:41:10..20:54:00 UTC
requests per dead id: NONE
total: 0
```

against the ~13 the same window normally holds, and 770 one-second samples of `ps` inside the container
found no `goal-watch` process at any point. The timer was re-armed immediately afterwards
(`goal-watch.timer restarted: active`).

Two corrections to the evidence above, from the same pass:

- it is four ids, not five and not "conversations the canvas lists": in the 3.5 h of canvas log still
  available, `5ff61f5c`, `6f21908a`, `93547f2e`, `e69814ca` had **152 refusals each and not one 200**,
  while every live room in the same window answered 200. `64f9ee49`, briefly suspected, answers 200 and
  was never one of them;
- `goal-watch.py` never let them go for a stated reason: a record holding an unmerged `branch` is
  deliberately exempt from its cleanup ("тримає гілку - не чіпаю"), and all four hold one. That
  exemption is right about the branch and wrong about the polling.

And the one genuinely in-memory thing here is why the earlier fix never fired: `retire_gone_record()`
counted into `_GONE_404`, a module global, in a process that exits after every pass. Its tally was
always 1 and `GONE_404_LIMIT` = 3 was unreachable by construction.

### What was changed (`bridge.py` only, installed by `rig/.a-dead-room-record-is-retired-not-restarted.py`)

- the 404 tally moved out of `_GONE_404` and into the record itself (`gone_404`, `gone_404_at`), so it
  outlives both a pass and a restart - which is what the acceptance means by "not itself in memory only";
- `clear_gone_tally()` resets it whenever the canvas answers about that room, so "three" really means
  three *consecutive*. This matters: `ec726fc7` collected 12 stray 404s in 3.5 h among 193 answers, and
  without the reset three of those, far enough apart, would have retired a working room's record;
- `sweep_gone_records()`, called once per event-loop cycle and rate-limited to one pass per
  `RECORD_SWEEP_SECONDS` (600 s), asks the canvas once about every `*.goal.json` and retires the ones it
  no longer knows. Two guards: three refusals at least `GONE_404_SPACING` (300 s) apart, so no single
  canvas restart can supply them all; and nothing at all is retired in a sweep where the canvas
  recognised *no* record - that describes the canvas, not the records.

A retired record is **renamed** `.goal.json.gone`, not deleted, so the branch it names stays readable -
and every walker of `*.goal.json`, including `goal-watch.py`, stops seeing it in the same instant. That
is what ends the polling without touching a file outside the bridge.

### Proven, twice

Unit, against a disposable room created and deleted by the test, each sweep run as its **own container
process** - which is the whole point, since the real walker is a fresh `docker exec` every five minutes:

```
=== setup        live room kept for the guard: 382c30ea | deleted 500f1a9d -> 200
=== guard: a sweep in which the canvas refuses everything
   записи: канва не впізнала жодного з 2 записів - це про неї, нічого не відставляю
   sweep with every record refused: retired=0 (must be 0)
=== sweep 1 (process 1)  goal 500f1a9d ... (1 з 3)   record exists=True gone_404=1
=== sweep 2 (process 2)  goal 500f1a9d ... (2 з 3)   record exists=True gone_404=2
=== sweep 3 (process 3)  goal 500f1a9d ... 3 рази поспіль - запис відставлено
                         (гілка task/sweep-proof-500f1a9d ціла)
=== check        files: ['500f1a9d-....goal.json.gone']
```

Live, on the four records this task was filed about, with no restart involved beyond the one that loaded
the patch:

```
21:00:57 записи: 4 із 8 розмов канва не знає, відставлено 0
21:10:58 goal 5ff61f5c ... 3 рази поспіль - запис відставлено
         (гілка task/vicus-vicus-e2e-60-twenty-eight-re-5ff61f5c ціла)
21:10:58 goal 6f21908a ... відставлено (гілка task/components-pie-js-pie-js-14-...-6f21908a ціла)
21:10:58 goal 93547f2e ... відставлено (гілка task/vicus-vicus-e2e-60-...-93547f2e ціла)
21:10:58 goal e69814ca ... відставлено (гілка task/components-pie-js-pie-js-16-...-e69814ca ціла)
21:10:58 записи: 4 із 8 розмов канва не знає, відставлено 4
```

and the canvas log's own tally afterwards - last request for each of the four at **21:10:58**, nothing
in the following 19 minutes, which contained four `goal-watch.timer` firings and two sweeps:

```
5ff61f5c   {'404': 152}   17:56:14..21:10:58
6f21908a   {'404': 152}   17:56:14..21:10:58
93547f2e   {'404': 152}   17:56:14..21:10:58
e69814ca   {'404': 152}   17:56:14..21:10:58
```

The four branches are untouched; the four records are `*.goal.json.gone` on disk.

### Left for the owner of `goal-watch.py`

This fix ends the polling from the bridge's side, by taking the record away from everything that walks
`*.goal.json`. The exemption inside `goal-watch.py` itself - "holds a branch, do not touch" - is still
there and is still the reason such a record would otherwise be asked about for ever. It is a one-line
change in a file this agent does not own, so it is named here rather than made.
