---
id: rig-bridge-2026-09-22-a-room-waits-seventy-minutes-for-a-deferral-that-is-now-one-hundred-fifty-seconds
project: free-llm
source: measurement
severity: minor
evidence:
  - "`bridge.py` sizes its missing-lane wait directly against the gateway's deferral, and says so:
    `# 70 min > the 60-minute deferral above, with room for the restart itself to land.` followed by
    `LANE_WAIT_MAX = float(os.environ.get(\"LANE_WAIT_MAX_SECONDS\", \"4200\"))`. The comment two
    paragraphs above it states the number it is derived from: *\"`litellm-reload` defers the restart
    that applies a repaired config for up to `RELOAD_DEFER_MAX_SECONDS` = 3600 s\"*."
  - "That derivation is no longer true. `rig-model-2026-09-22-the-restart-is-deferred-an-hour-to-
    protect-what-it-then-kills` replaced the deferral bound on the gateway 2026-09-22: `litellm-reload`
    no longer carries a `DEFER_MAX_SECONDS` constant at all - `defer_max_seconds()` asks systemd for
    `litellm.service`'s own `TimeoutStopUSec` and defers for no longer than that. Verified live on the
    gateway the same day: `drain_seconds() = 150`, `defer_max_seconds() = 150`. The deferral the 4200s
    was sized against is now **150 seconds**, not 3600."
  - "So the worst case a room can now face is the deferral (<=150s) plus the restart itself. Measured
    on the gateway 2026-09-22 with the new drain in force: a restart with four requests in flight took
    70s to drain and 9s to start serving again - `Stopping` 21:08:24, `Started` 21:09:34, `Started
    server process` 21:09:43. Call it 150 + 150 + 60 = **six minutes** with every margin doubled.
    `LANE_WAIT_MAX = 4200` is 14x that."
  - "The cost is not that a healthy room waits longer - the wait is a cap, not a fixed sleep, and the
    backoff ladder `LANE_WAIT_STEPS = (30, 60, 120, 240, 480)` exits as soon as the lane answers. The
    cost is a lane that is genuinely and permanently gone: the room sits on it for seventy minutes
    before the bridge will consider doing anything else, when the condition it is waiting out cannot
    last more than about six."
acceptance: "`LANE_WAIT_MAX` is sized against the deferral that actually exists, and the comment above
  it names the measurement it is derived from rather than a 60-minute deferral that was removed on
  2026-09-22. Ideally it stops being a copied constant at all, the same way `defer_max_seconds()`
  stopped being one - but a correct number with a correct comment is enough."
generated_by: operator
proposed_on: 2026-09-22
---

# A room waits seventy minutes for a deferral that is now one hundred and fifty seconds

This is fallout from `rig-model-2026-09-22-the-restart-is-deferred-an-hour-to-protect-what-it-then-kills`,
filed rather than fixed in the same pass because it lives in a different service on a different host
(`bridge.py`, devtools 192.168.1.232) and deserves its own deploy and its own proof.

The bridge did the right thing when it was written: it read the gateway's deferral bound, wrote the
number down, and sized its own patience to exceed it. `litellm-reload` has now stopped having a number
to read - it asks systemd for the drain and never waits longer than that - and the 4200s on the bridge
is the last copy of the old 3600 anywhere in the rig.

## Why it is worth doing rather than shrugging at

The whole point of the gateway change was that waiting longer than the thing you are waiting for is not
patience, it is a stall that nobody can see. This is the same shape, one host over: a room that hits
`ProxyModelNotFoundError` on a lane that is never coming back now spends seventy minutes discovering
that, and the evidence for the seventy minutes is a deferral that no longer exists.

## The tidy version

The gateway stopped copying the number and started asking for it. The bridge could do the same - it
already talks to the gateway - but that is a bigger change than this is worth on its own. A correct
constant with a comment that names the 2026-09-22 measurement closes the gap honestly.
