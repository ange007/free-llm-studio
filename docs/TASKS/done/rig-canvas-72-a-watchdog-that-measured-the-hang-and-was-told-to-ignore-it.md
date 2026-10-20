---
id: rig-canvas-72-a-watchdog-that-measured-the-hang-and-was-told-to-ignore-it
project: free-llm
source: measurement
severity: critical
depends_on:
  - rig-canvas-71-a-worktree-bases-itself-on-whichever-line-is-actually-current
evidence:
  - "Found while closing rig-canvas-71: the agent-canvas container had been in a rig-wide freeze where
    every mutating API call hung indefinitely while reads answered normally, blocking all dispatch. It was
    cleared only by a manual `docker restart` at 2026-09-14 10:15:46 UTC."
  - "Timeline, measured from the container's own surviving log (`docker logs agent-canvas`, same container
    since 2026-09-13 17:53, RestartCount 0): completed POSTs ran steadily at 4-12 per minute until
    **04:10:22**, whose last one was `POST /api/conversations/96c07253…/goal/stop -> 200`. Then **no
    completed POST at all until 07:30** and only three more before the restart (09:53, 09:54, 09:55).
    GET requests kept answering normally throughout - 200s every few seconds at 04:11, 04:12, 04:13 and
    on - so this was never an HTTP-level or event-loop-level freeze. Reads fine, writes dead."
  - "Mechanism, read from the vendored code (agent-canvas,
    /usr/local/lib/python3.13/site-packages/openhands/agent_server/conversation_service.py:1119-1147):
    `_conversation_lifecycle()` waits on `_lifecycle_condition.wait_for(lambda: not
    _exclusive_lifecycle_pending)` then increments `_active_lifecycle_operations`;
    `_exclusive_lifecycle()` sets `_exclusive_lifecycle_pending = True` and waits on
    `wait_for(lambda: _active_lifecycle_operations == 0)`. **Neither `wait_for` has a timeout.** So a
    single lifecycle operation that never completes keeps the counter above zero forever, the exclusive
    operation latches the pending flag forever, and from that moment every new mutating call blocks
    permanently - while reads, which do not take this path, are unaffected. The last successful mutation
    having been a `goal/stop` (a lifecycle operation) fits exactly."
  - "**The rig's own watchdog measured the hang correctly for six hours and was structurally forbidden
    from acting on it.** `canvas-watch` ran every 15 minutes throughout, printing e.g. at 10:00:26 and
    10:15:26: `час роботи: 16.1 г | тиша: 377.4 хв | список: 0.01 с` → `нічого не роблю: працює менше 24
    годин`. That is 6.3 hours of proven silence, measured from the event store **on disk** (not through
    the API), with the list answering in 0.01 s - a textbook hang signature - discarded because
    `if hours < MAX_UPTIME_HOURS (24): sys.exit(0)` is checked first and short-circuits everything else."
  - "That uptime gate is not a mistake; it is scar tissue from a real earlier incident recorded in
    `canvas-watch`'s own docstring - an older version restarted on a slow conversation list, read
    'is anything running?' from the same API that had just stopped answering, and killed three agents
    mid-step ('A restart occurred while this tool was in progress', non-retryable). The fix then was
    'unknown must not be treated as idle' plus 'only long uptime *and* proven idleness'. The second half
    of that conjunction is what blinds it here: this freeze began at ~10 hours of uptime and would have
    had to last until hour 24 to be noticed at all."
acceptance: "a proven silence long enough that no legitimate work could explain it triggers a restart
  regardless of uptime, while every protection the earlier incident bought is kept intact (silence proven
  from disk, never inferred from an unresponsive API; `idle is None` still means do nothing) - proven by
  replaying this incident's own numbers (uptime 16.1 h, silence 377 min, list 0.01 s) through the patched
  tool and seeing it decide to restart, and by the current healthy rig still deciding to do nothing."
generated_by: measurement
---

# The hang was visible, measured, printed every fifteen minutes, and gated out

Two independent things had to be true for this rig to sit frozen for six hours, and only one of them is
upstream's.

The vendored agent server has an unbounded global escalation: any single stuck conversation operation
becomes a permanent, service-wide mutation freeze, because both sides of its lifecycle handshake wait
without a timeout. That is real, it is not this rig's code, and patching a file inside a container image
is a poor way to own it - it is wiped by the next image pull and it makes every future upgrade a merge.

What *is* this rig's to own is that `canvas-watch` - a watchdog written for exactly this job, positioned
exactly right, measuring exactly the right thing from exactly the right place (the event store on disk,
deliberately not the API) - printed the correct diagnosis 25 times in a row and exited zero every time,
because a threshold meant to keep hygiene restarts rare was placed in front of the hang check rather than
beside it.

## The fix

Add a second, independent door rather than loosening the first: **silence beyond a long threshold is
sufficient on its own**, uptime irrelevant. Keep the existing rule (long uptime + 30 min idle = the
routine hygiene restart) untouched, and keep every guarantee the earlier incident bought - idleness still
proven from disk, `idle is None` still means do nothing, slowness alone still means nothing.

The number matters and should be justified, not picked: this rig has measured a room sitting ~34 minutes
without producing an event while its whole model chain was rate-limited (`rig-model-67`'s evidence), so
half an hour is ordinary. Hours of *zero* events across *every* conversation is not something legitimate
work does here. Two hours is the proposed default, env-tunable like the existing thresholds.

## What this deliberately does not do

It does not try to fix the upstream deadlock, and it does not try to detect it precisely (e.g. by probing
a mutating endpoint and timing it). A restart triggered by proven, prolonged, disk-measured silence is
strictly more conservative than a synthetic write probe, needs no new failure modes of its own, and would
have caught this incident four hours earlier than the existing rule could have. The upstream hazard is
recorded here so the next person does not have to re-derive it from a 40 000-line log.
