"""`rigcore.common.teststretch` - how long a task room may edit before it runs a check, read from the merged rooms (pure, HOST_SAFE).

Measured 2026-10-24 on CT 109 (task rooms of 30 days, the longest run of actions after a file edit with no test-tool call): 44 merged rooms p50 8, p90 43, max 87;
46 failed rooms p50 46, p90 252, max 657, 10 of them with no test-tool call at all (3c978745: 482 actions). The nudge that existed (`nudge_missing_tests`) was PHP-only,
fired after two edits and spoke once. This is its replacement, the same shape as `common.actionbudget`: a room's STRETCH is its actions since its last check
(`testruns.ran_a_check`) once a file was edited in it (`testruns.is_edit`); the longest one a room had is stamped on its goal record as `test_stretch`; the limit N is
the `ACTION_BUDGET_PERCENT`-th rank of that stamp over the merged, not heir-assisted rooms of the last `ACTION_BUDGET_DAYS` days (`actionbudget.samples`,
`budget`: the step limit while fewer than `ACTION_BUDGET_MIN_ROOMS` say it) - read from the data, never written. A room whose current stretch reaches N is nudged
once (`supervise.nudges.nudge_test_stretch`), and again only after another N.

The loop sees a window of events, not the whole room, so the stretch is advanced cycle by cycle from the fresh events and kept in the room's stage
(`advance`); the backfill (`rig/action-stamp-backfill`) feeds `advance` a whole room's events. What counts as an action is `actionbudget.counted_actions`' rule.
No constant here names a provider or a model."""
import rigcore.common.actionbudget as _actions
import rigcore.common.testruns as _testruns

KEY = "test_stretch"          # the goal record's stamp: the longest stretch of actions the room took after an edit with no check run


def advance(state, events):
    """The room's stretch state after `events` (chronological, as the canvas hands them): `{"gap", "edited", "told", "longest"}`. `gap` is the actions since the
    last check (or since the start), `edited` whether a file was changed in them, `told` how many nudges that stretch has had, `longest` the longest stretch
    with an edit the room has had. A check run starts a new stretch; the room's `finish` is not an action."""
    state = state if isinstance(state, dict) else {}
    gap, edited, told, longest = (int(state.get(name) or 0) for name in ("gap", "edited", "told", "longest"))
    for event in events or []:
        if not (isinstance(event, dict) and _actions.counted_actions([event])):
            continue
        if _testruns.ran_a_check(event):
            gap, edited, told = 0, 0, 0
            continue
        gap += 1
        edited = edited or int(_testruns.is_edit(event))
        if edited:
            longest = max(longest, gap)
    return {"gap": gap, "edited": edited, "told": told, "longest": longest}


def longest_of(events):
    """The stamp of a whole room: the longest stretch of its events."""
    return advance({}, events)["longest"]


def due(state, limit):
    """True when the current stretch (with an edit in it) has reached `limit`, or another `limit` since the last nudge: the Nth action, then the 2Nth. A limit
    of 0 (nothing read) says nothing."""
    return int(limit) > 0 and bool(state.get("edited")) and int(state.get("gap") or 0) >= int(limit) * (int(state.get("told") or 0) + 1)


__all__ = ["KEY", "advance", "due", "longest_of"]
