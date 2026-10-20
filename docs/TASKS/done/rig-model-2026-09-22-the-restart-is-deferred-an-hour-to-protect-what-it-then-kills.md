---
id: rig-model-2026-09-22-the-restart-is-deferred-an-hour-to-protect-what-it-then-kills
project: free-llm
source: measurement
severity: major
evidence:
  - "`litellm-reload` defers a restart for up to `DEFER_MAX_SECONDS=3600` whenever
    `a_room_is_working()` is true, to avoid cutting a room's live request. Measured on the gateway
    today: **23 stops, 8 of them `State 'stop-sigterm' timed out. Killing.`** - and counting only from
    17:00, once rooms were actually working, **6 stops and 4 killed**. Over seven days: **340 stops,
    170 killed mid-drain.** So the restart the guard delays by up to an hour cuts a live request
    anyway, two times in three when rooms are busy."
  - "Why it cannot drain: `/etc/systemd/system/litellm.service.d/90-timeout-stop.conf` sets
    `TimeoutStopSec=15` (effective value confirmed `TimeoutStopUSec=15s`). A room's turn on the current
    chains is allowed `timeout: 120` per deployment in `config.yaml`. A 15-second drain can essentially
    never outlast one turn, so `Waiting for connections to close` is followed by `Killing` every time
    anything is in flight. The 15s is not an oversight - it was installed deliberately by
    `rig-model-2026-09-14-prisma-engine-death-crash-loops-the-gateway-every-2-3-minutes` because the
    Prisma reconnect watchdog can hang the graceful stop indefinitely, and the journal shows that hang
    still firing on stop today (`prisma-query-engine PID ... exited (waitpid thread); triggering
    reconnect` at 19:28:31 and 19:32:37, immediately after `Stopping`). The two fixes are in direct
    conflict and neither knows about the other."
  - "The guard also measures the wrong event. `a_room_is_working()` counts rows in
    `LiteLLM_SpendLogs` with `startTime` inside `ROOM_BUSY_MINUTES=10` - and a spend-log row is written
    when a call **completes**. So it answers 'did a room finish a call in the last ten minutes', never
    'is a call in flight right now'. It will defer for ten minutes after the last room goes quiet, and
    it will happily restart into a call that started nine minutes ago and is still running."
  - "The cost of the deferral is not zero while it waits. Measured today: `model-guard --force` proved
    `nvidia_nim/deepseek-ai/deepseek-v4.1-flash` dead (a direct call to the provider, bypassing the
    proxy entirely, hung past 100s; the fallback `nvidia/nemotron-3-super-120b-a12b` answered the same
    question in 0.7s), wrote a repaired `config.yaml`, and its restart was deferred. For the whole
    deferral window every call on `code`, `review`, `reasoning`, `plan`, `bulk` and `fast` - from rooms
    that already existed **and from every room opened during the window** - kept paying the dead head's
    full 120s timeout before failing over. The repair was known, written down, and not in effect."
acceptance: "either the drain outlasts a turn (so the deferral is protecting something real - which
  needs the Prisma-hang-on-stop dealt with rather than papered over with a 15s SIGKILL), or the router
  is changed without a restart at all (LiteLLM 1.99's `/model/new`, `/model/update` and `/model/delete`
  are present and validating on this instance - verified 2026-09-22 - and need `store_model_in_db:
  true`), or the deferral is honestly shortened to match what a 15s drain can actually protect. What
  must not remain is today's shape: wait up to an hour, serve a chain already known to be dead the
  whole time, then cut the request anyway."
generated_by: operator
proposed_on: 2026-09-22
---

# The restart is deferred an hour to protect what it then kills

Raised by the owner, from the right end: *"а як же тоді бути з новими кімнатами які будуть створюватись
весь цей час?"* - if a repair is held back because rooms are busy, every room opened during the hold is
born onto the configuration that was already judged broken.

That is true, and measuring it turned up something worse: the thing the hold is protecting is not
protected.

## The three measurements, together

1. **The hold is long.** Up to `DEFER_MAX_SECONDS=3600`, re-armed every `DEFER_SECONDS=600`.
2. **The drain is short.** `TimeoutStopSec=15`. A turn is allowed 120s per deployment.
3. **So the kill happens anyway.** 4 of 6 restarts since 17:00 today ended in
   `stop-sigterm timed out. Killing.`; 170 of 340 over the week.

An hour of waiting buys a 15-second drain that a turn cannot fit inside. The rooms whose work the hold
was meant to save are the same rooms whose work the SIGKILL takes - just an hour later, and with a dead
chain served the whole time in between.

## And the guard cannot see what it claims to

`a_room_is_working()` reads `LiteLLM_SpendLogs`, which is written **on completion**. It is a record of
calls that have finished. Ten minutes of quiet after the last completion still reads as "busy", and a
call that began nine minutes ago and is still streaming reads as nothing at all. Whatever this guard is
measuring, it is not "a request is in flight".

## On the owner's own proposal, honestly

The suggestion was two lists - new rooms onto the repaired config, existing rooms left on the old one.
The instinct behind it is right: a repair should not have to wait for unrelated work, and the swap should
not be all-or-nothing.

But the split by room age does not survive contact with what is actually wrong, and it is worth saying
plainly: **nobody wants the old list.** The old list is the fault. The rooms already running were the
ones paying the 120s tax on a dead deployment; pinning them to it while only new rooms get the repair
would leave the existing work on a chain that has been proven not to answer. The axis is not old-vs-new,
it is broken-vs-repaired, and everyone wants the same side of it.

Where that instinct does land correctly is one level down. The reason a repair has to wait at all is that
applying it means **replacing the process**, and replacing the process cuts sockets. LiteLLM 1.99 does
not require that: `/model/new`, `/model/update` and `/model/delete` exist and validate on this instance
(probed read-only 2026-09-22 - 97 deployments listed, 0 db-backed, `store_model_in_db` unset). With the
DB store enabled, a repaired deployment can be installed into the live router with nothing restarted,
nothing deferred, and nothing cut. That is the owner's two lists taken to their end: the router becomes
*editable* instead of *replaceable*, and the question of who is on which list stops existing.

The cost is real and must be weighed, not waved through: `config.yaml` would stop being the only writer
of the router. Seven tools write it today - `model-plan`, `model-autoroute`, `model-daily-cap`,
`model-guard`, `model-repair`, `model-widen`, `model-prune` - and a second source of truth for routing is
exactly the class of confusion this rig has been bitten by before. A first step that does not pay that
cost is to fix the conflict named above: the 15s SIGKILL exists only because the Prisma watchdog hangs
the stop, so dealing with *that* lets the drain be as long as a turn, which makes the deferral protect
what it is already claiming to protect.

---

## Closing status (2026-09-22, same evening) - done, by route (1) and (3) together

Chosen: **make the drain real, and shorten the deferral to match it.** Not (2). Both halves are
installed on the gateway, both are mirrored into this repo, and the fix is proved by a matched pair of
restarts on the same call.

### First, the correction: there is no Prisma-hang-on-stop

The premise this task was written on does not survive walking the journal. Every stop segment in the
seven days to 2026-09-22 was segmented and classified by the stage uvicorn had reached when it ended -
416 stops, 228 of them killed:

|   n | outcome                                                              |
|-----|----------------------------------------------------------------------|
| 170 | clean, nothing to drain, `Application shutdown complete` inside a second |
| 119 | **KILLED** in `Waiting for connections to close` - a live request      |
| 118 | **KILLED** in `Waiting for background tasks to complete`              |
|  10 | clean after a drain that finished inside 15s (2,2,3,3,4,5,11,12,12,12) |

Not one of the 228 was killed with the Prisma reconnect as the last thing it logged. The reconnect fires
on 407 of the 416 stops - **including all 163 stops that then completed instantly**, so it cannot be what
hangs a stop. `P(killed | reconnect ran) = 229/407`; the reconnect is simply ubiquitous, not causal.

What actually holds the stop open is uvicorn 0.52.4's own `Server.shutdown()`:

```python
await asyncio.wait_for(self._wait_tasks_to_complete(), timeout=self.config.timeout_graceful_shutdown)
```

`timeout_graceful_shutdown` defaults to `None`, and LiteLLM's CLI does not expose it, so that wait is
**unbounded** and `TimeoutStopSec` was the only bound in existence. The wait is for real work: open
connections first, then request tasks whose client has already gone. So the 15s was never protecting the
gateway from a hang - it was the thing cutting 228 drains a week, 119 of them with a client still
attached.

Two more corrections to the evidence above, in the same spirit:

* **The crash loop is gone, so the 15s guards nothing.** `grep -c 'Scheduled restart job'` over the same
  seven days = **0**: systemd has not auto-restarted this unit once. `grep -c '_Prisma__engine'` = **0**
  - the 09-14 root-cause fix holds. `grep -c engine_process_death` = **518**, every one absorbed
  in-process with no restart, exactly as 09-14 proved it would be. Raising `TimeoutStopSec` therefore
  cannot reintroduce a crash-looping gateway; there is no crash loop and `Restart=always` /
  `RestartSec=5` are untouched.
* **"A 15-second drain can essentially never outlast one turn" is too strong.** From 4076 keyed room
  turns over the week: p50 **6.0s**, p90 **26.4s**, p99 **141.6s**, longest **587.2s**; only 843 (20.7%)
  exceed 15s. A 15s drain covers four turns in five. The reason it nevertheless failed 119 times out of
  128 whenever anything was in flight is length-biased sampling: a restart lands at a random instant, and
  a random instant is far likelier to fall inside a long turn than a short one. The conclusion in the
  task holds; the arithmetic behind it did not.

### What was installed

**`rig/.the-drain-outlasts-a-turn.py`** - `/etc/systemd/system/litellm.service.d/90-timeout-stop.conf`,
`TimeoutStopSec` 15 -> **150**. 150 >= p99 of a room turn (141.6s), and only 1.4% of turns exceed 120s -
more in practice, because a restart lands part-way through a turn and only the remainder has to fit. The
drop-in's comment now carries the re-measurement instead of the belief it replaced. `systemd-analyze
verify` rc=0; `TimeoutStopUSec` 15s -> `2min 30s`; `OnFailure`, `Restart` and `RestartUSec` unchanged.
Proved from a clean state by restoring the backup and re-installing, then re-run for idempotency.

**`rig/.the-guard-counts-what-is-in-flight.py`** - `/usr/local/bin/litellm-reload`:

* `a_room_is_working()` is gone. It counted `LiteLLM_SpendLogs` rows, which are written on *completion*,
  so it answered "did a room finish a call in the last ten minutes" while its name and every caller read
  it as "is a call in flight". Replaced by **`requests_in_flight()`**, which asks `/health/backlog` -
  LiteLLM 1.99's own `InFlightRequestsMiddleware` counter, incremented when a request enters the ASGI app
  and decremented in a `finally` when it leaves. It was already running on this gateway and nothing was
  asking it. 200 with the master key, 401 without, so it is authenticated exactly like the `/v1/models`
  call next to it. The caller's own request counts itself and is subtracted.
* **The deferral bound is no longer a number in this file.** `defer_max_seconds()` asks systemd for
  `litellm.service`'s `TimeoutStopUSec` and defers for no longer than that, under one statable rule:
  *never wait longer than the drain you have* - whatever is still running when the deferral expires is
  exactly what the drain then has to carry. `DEFER_MAX_SECONDS=3600` against `TimeoutStopSec=15` was the
  specific shape of "two fixes in direct conflict and neither knows about the other"; they can no longer
  drift apart, because only one of them is written down.
* `DEFER_SECONDS` 600 -> **30**. Re-checking once every ten minutes cannot find a gap in traffic whose
  median length is six seconds.

The honest arithmetic the task asked for: the longest single call on this rig in the whole week was
**587.2 seconds**. An hour of deferral could not have been protecting a call, because no call runs for an
hour - it was ~3000 seconds past the longest one that exists, spent serving a configuration a guard had
already judged broken.

### Why not (2), live router mutation

Measured rather than preferred: **422 `Started litellm.service` in seven days - the router process is
replaced on average every 24 minutes.** `config.yaml` is re-read from the file at every one of those, and
seven tools rewrite that file. A deployment installed through `/model/new` would therefore survive a
median of twelve minutes before the next `model-plan` restart re-read the file and the DB's opinion
stopped mattering. That is not a second source of truth to be reconciled, it is a race with a 24-minute
clock - and it would still be a race after this task's fix, because the fix does not reduce the restart
rate. `/model/new` is worth revisiting only once something has stopped the file being rewritten every
twenty minutes; it is not a smaller change than that, and this task should not be the one that pretends
it is.

### The proof: the same call, cut before, completed after

Matched pair - same lane (`plan`), same prompt, same `max_tokens=2000`, on the live gateway.

**Before** (`TimeoutStopSec=15`). The restart was the rig's own, from the deferral that was already
pending; no restart was triggered by hand for this half.

```
20:59:53  client START
21:00:52  Stopping litellm.service ... / Waiting for connections to close.
21:01:07  litellm.service: State 'stop-sigterm' timed out. Killing.     <- exactly 15s
client:   CUT elapsed=74.0s error=RemoteDisconnected: Remote end closed connection without response
```

**After** (`TimeoutStopSec=150`), restart issued by hand 20 seconds into the call, with `/health/backlog`
reporting 4 requests in flight at that moment:

```
21:08:04  client START
21:08:24  Stopping litellm.service ... / Waiting for connections to close.
21:09:34  Waiting for application shutdown. / Application shutdown complete. / Finished server process
21:09:34  Stopped / Started litellm.service                              <- drained in 70s, no SIGKILL
client:   DONE elapsed=90.3s status=200 content_chars=1689 last='is single-paragraph summary of the task.'
```

The drain took 70 seconds, ended in an orderly `Application shutdown complete` rather than a SIGKILL, and
the client received a complete 200. All four in-flight requests were carried, not just the instrumented
one. This is also the first stop in at least seven days to reach `Waiting for application shutdown` with
work in flight - which means LiteLLM's own `GracefulShutdownManager.wait_for_drain()`, wired into the
lifespan shutdown and present all along, had never once run on this gateway: it sits *after* uvicorn's
unbounded wait, and the 15s SIGKILL always landed first.

### What it cost, stated rather than buried

* One restart triggered by hand (21:08:24). It drained rather than cut, so it cost the rooms 70 seconds
  of refused connections instead of 15 seconds of refused connections plus four lost turns. uvicorn
  closes the listening socket at the *start* of shutdown, so drain time is downtime for everyone else -
  that is the real trade here and it is why 150 rather than 600.
* A stop that genuinely cannot drain now costs up to 150s of downtime instead of 15s. Bounded by the same
  single knob, and reversible by turning that one number back down.
* Crash-loop recovery is **unchanged**: `Restart=always`, `RestartSec=5`, and zero systemd-initiated
  restarts in seven days. This trade buys a longer stop and does not sell any crash-loop protection,
  because there is no crash loop left to protect.

### Left behind

`/etc/systemd/system/litellm.service.d/90-timeout-stop.conf` was not mirrored in this repo at all before
today - `rig/.litellm-timeout-stop-shrink.py` installed it on the host on 2026-09-14 and nothing kept a
copy. It is now mirrored at `devtools-stacks/litellm/90-timeout-stop.conf`.

One consequence is filed rather than fixed, because it lives on another host:
`rig-bridge-2026-09-22-a-room-waits-seventy-minutes-for-a-deferral-that-is-now-one-hundred-fifty-seconds`
- `bridge.py`'s `LANE_WAIT_MAX = 4200` is sized, in its own comment, against the 3600s deferral this task
just removed.

md5 parity, repo mirrors what runs:

```
6eddd1be83ba7a9feaa427c8204845a7  devtools-stacks/litellm/litellm-reload   = /usr/local/bin/litellm-reload
0f30688c73d7e3dafd1fb2990137b3bb  devtools-stacks/litellm/90-timeout-stop.conf
                                  = /etc/systemd/system/litellm.service.d/90-timeout-stop.conf
```
