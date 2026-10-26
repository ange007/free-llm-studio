"""reap_stale_lane_waits(): a `lane_wait` row outlives its own `LANE_WAIT_MAX` when nothing ever asks
about that room again.

`wait_for_lane()` (devtools-stacks/studio-bridge/bridge.py) only re-checks its own `LANE_WAIT_MAX` bound
when something asks about the conversation again - a poll cycle over its binding, a webhook,
`stall_watch()`'s walk of `all_conversations()`. A room that leaves every list this bridge walks
(deleted from the canvas outright, and carrying no goal record for `sweep_gone_records()` to retire)
is simply never asked about again, so its `lane_wait` row sits forever - not a longer cooldown, no
cooldown at all, because nothing is left to apply the one that already exists.

Measured live 2026-09-27: conversation `56a1145e-1e55-4487-b270-396050d79084` (404 from the canvas, no
goal record of any kind) still carried a `lane_wait` row with `since` five days before, `LANE_WAIT_MAX`
being 3600 s.

`reap_stale_lane_waits()` is the fix: it applies the same bound directly to every recorded row, not
only to the ones something else still happens to be polling.
"""
import time

import conftest


def test_reap_clears_a_wait_past_its_own_bound(bridge):
    module = bridge.module
    cid = "56a1145e-1e55-4487-b270-396050d79084"
    stale_since = time.time() - (module.LANE_WAIT_MAX + 3600)   # an hour past the bound, plus margin
    module.STATE["lane_wait"] = {cid: {"since": stale_since, "tries": 2, "next": stale_since + 30,
                                        "alias": "reasoning", "resumes": 0}}

    cleared = module.reap_stale_lane_waits()

    assert cleared == 1
    assert cid not in (module.STATE.get("lane_wait") or {}), (
        "a lane_wait row five days past LANE_WAIT_MAX must not survive a reap pass")


def test_reap_leaves_a_wait_still_inside_its_bound(bridge):
    module = bridge.module
    cid = "room-still-waiting"
    fresh_since = time.time() - 60          # one minute in - nowhere near LANE_WAIT_MAX (3600s default)
    module.STATE["lane_wait"] = {cid: {"since": fresh_since, "tries": 1, "next": fresh_since + 30,
                                        "alias": "code", "resumes": 0}}

    cleared = module.reap_stale_lane_waits()

    assert cleared == 0
    assert cid in module.STATE.get("lane_wait", {}), (
        "a room still inside its own wait window must not be reaped early - that is a person's or "
        "wait_for_lane's own decision, not this sweep's"
    )


def test_reap_survives_an_unreadable_timestamp(bridge):
    """A corrupt/missing `since` must not crash the sweep, and must not be read as 'ancient' either -
    see `_clear_lane_wait`'s own note that unknown must never be treated as a reason to act."""
    module = bridge.module
    cid = "room-bad-timestamp"
    module.STATE["lane_wait"] = {cid: {"since": None, "tries": 0}}

    cleared = module.reap_stale_lane_waits()

    assert cleared == 0
    assert cid in module.STATE.get("lane_wait", {})
