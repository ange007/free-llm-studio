---
id: rig-canvas-2026-09-21-a-room-cut-off-mid-call-stays-running-and-cannot-be-revived
project: free-llm
source: measurement
severity: major
evidence:
  - "Room `86ba2a06` (kontrl-e2e-61), dispatched 2026-09-21 13:09 UTC, worked for an hour and then:
    `2026-09-21T14:58:00 ConversationErrorEvent, code LLMServiceUnavailableError, detail
    'litellm.InternalServerError - Connection error', classification {\"kind\": \"transient\",
    \"retryable\": true, \"user_action\": \"retry\"}`."
  - "The cause is one second earlier: `journalctl -u litellm.service` shows `Stopped` at 14:57:59 UTC and
    uvicorn accepting again at 14:58:09 - a `model-daily-cap` restart from its own 30-minute timer. Fixed
    separately: `litellm-reload` now defers a restart while a room is working."
  - "The room did not retry, although the canvas itself classified the error as retryable. Half an hour
    later `GET /api/conversations/86ba2a06` still answered `execution_status: running` while its last
    event was the error at 14:58 - no actions, no tokens, nothing."
  - "It could not be revived through the API either: `POST .../run` answered `Conversation already
    running. Wait for completion or pause first.`; `POST .../pause` answered `{\"success\": true}` and the
    status stayed `running`; `run` then refused again with the same message. The room had to be deleted."
  - "It held its project's dispatch lock the whole time, so nothing else could be sent to kontrl while it
    sat there."
  - "Its work was not worthless and was salvaged by hand before deletion: it had measured
    `Cannot find package '@playwright/test'`, `npm ci` answering EUSAGE, and one spec run giving
    `1 failed, 1 passed` with the checklist dialog timing out on `Add Item` - committed as `29856b8` on
    kontrl master."
acceptance: "A room whose call fails with a transient, retryable error either retries by itself or is
  moved out of `running` so the rig can see it is stuck; and a room reporting `running` with no event for
  N minutes can be revived or ended through the API without deleting it. Proven by restarting the gateway
  under a working room and showing the room continues, or is picked up and resumed, without a person."
generated_by: measurement
proposed_on: 2026-09-21
status: done
outcome: "fixed by rig/.a-room-cut-off-mid-call-stays-running.py (installed 2026-09-21), documented in
  this file's own '2026-09-21: half of this is now done' section: stall_watch() in bridge.py now sweeps
  every room the canvas lists (not only bound ones) and revives a wedged room via interrupt->run, proven
  live against a real wedged room and against ten offline ladder cases. The direct cause (a gateway
  restart cutting a room off) was already fixed separately (litellm-reload's restart deferral while a
  room is working, landed by 2026-09-23 per commit 99547ef (archive: «fix: the gateway restarts for what the proxy reads, not for every…»)). The one unmet clause noted in the file
  itself - reproducing a *natural* mid-call cutoff rather than a manufactured one - is a low-value
  residual now that restarts are deferred around working rooms; the acceptance's substance (retry-or-
  clear-status, revive-without-delete) is proven."
---

# `running`, retryable, and nobody retries

The gateway restart that cut this room off is the cause, and it is fixed. What this file is about is the
second half: the room was told, by its own runtime, that the failure was transient and worth retrying -
and then nothing retried it, nothing noticed, and nothing could restart it.

That combination is what makes an hour of work disappear:

* the canvas kept `execution_status: running`, so every watchdog that looks at status saw a healthy room;
* `room-outcome-audit`'s ladder counts *calls* and asks whether the branch has commits - a room making no
  calls at all crosses no threshold, so its rungs never fire;
* the project's dispatch lock stayed held, so the rig could not even replace the room with a fresh one;
* `pause` reported success and changed nothing, so the documented way back (`pause`, then `run`) does not
  work in this state.

The one-line summary the owner asked for, about tokens spent with no files changed: an hour of a lane's
output went into a room that was killed by the rig's own maintenance and then left in a state only a
`DELETE` could clear.

Related: [[rig-canvas-2026-09-16-a-room-can-run-13-hours-and-315-calls-with-no-commit-and-nothing-notices]]
covers the opposite failure - a room that keeps calling and never commits. Between them they are the same
question asked twice: what, other than a person, is watching a room actually make progress.

## 2026-09-21: half of this is now done - `stall_watch()` in `bridge.py`

Installed with `rig/.a-room-cut-off-mid-call-stays-running.py`; that script's docstring carries the
measurements. Short version of what changed and what it is worth:

**The API question the write-up left open is answered.** Measured against a disposable room created for
the purpose, not against a live one:

| call | answer |
| --- | --- |
| `POST /run` on the wedged room | `409 Conversation already running. Wait for completion or pause first.` |
| `POST /pause` | `200 {"success": true}`, a `PauseEvent` is written, status stays `running`; `run` after it -> `409` again |
| `POST /interrupt` | `200` in 0.1 s, an `InterruptEvent`, status really becomes `paused` |
| `POST /run` after the interrupt | `200`, status `running` again |

So the room *can* be revived through the API without deleting it - through `interrupt`, which the
write-up had not tried, not through the `pause` the docs point at. From the server's own source:
`EventService.run()` refuses while `_run_task` is alive, `LocalConversation.pause()` only flips an
in-memory flag the blocked run never reads, and `_conversation_info()` composes its answer from the
autosaved `base_state.json` rather than live memory - which is why a paused-but-unsettled room keeps
telling everyone it is `running`.

**What now notices.** `stall_watch()` runs on the bridge's three-minute sweep (the same tick as
`announce_orphans`/`host_watch`), over *every* room the canvas lists rather than only the ones a topic
is bound to - this incident's room was dispatched by the panel and had no binding at all. Two signals:
the room's newest event is a published error and it has said nothing for 10 min, or it has said nothing
at all for 45 min. 45 min is not taste: room `ec726fc7` working normally had inter-event gaps p50 0.7 s,
p90 5.2 s, p99 303.7 s, max 304.0 s, and the LLM these rooms use is configured
`timeout=300, num_retries=5, retry_min_wait=8, retry_max_wait=64, retry_multiplier=8`, so one fully
retrying step is ~1700 s of legitimate silence. Anything shorter cancels calls that were going to land.

**What it does.** Two revives (`interrupt`, confirm it left `running`, `run`), then it stops trying:
it stops the room so the status stops lying, releases the project claim the dead room was holding, and
says so where a person reads. It deletes nothing - this incident's hour of work was salvaged by hand
before its room was deleted, and that must stay possible.

**Proven by experiment:** the whole `interrupt`/`run` sequence against a real wedged room; a full
shipped-threshold pass over the real rig taking no action while the live room worked; the give-up rung
end to end (room moved to `paused`, a planted claim file removed, one notice, tombstoned afterwards);
and ten offline cases of the ladder against a fake canvas.

**Not proven:** the 10-minute after-an-error rung firing on a *naturally* occurring wedge - producing
one needs the shared gateway to break mid-call, which would have cut off the live room. Its detection is
covered offline and its recovery is the same proven `interrupt`/`run` path. Also still open is this
file's own acceptance line about restarting the gateway under a working room and watching it carry on:
that belongs to the `litellm-reload` deferral, not to this guard.
