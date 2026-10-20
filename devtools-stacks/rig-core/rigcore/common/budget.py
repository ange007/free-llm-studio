"""`rigcore.common.budget` - where a room stands against its two limits, and which warning it has earned (pure, HOST_SAFE).

A room is cut at two bounds it never sees: the step limit it was created with (`max_iterations`) and, for a task's chain of rooms, the
call ceiling (`callceiling`). Room 902c23b8 read, grepped and planned for 300 steps and died at the cap having written no source.
`share_used` is the larger of the two shares used; `rung_reached` is how many of the rungs it has passed. The bridge tells the room once
per rung (`nudges.nudge_budget`), so a room hears three short messages in its life, not a counter on every step. The rungs are
`BUDGET_RUNGS` (config): shares of the limit, ascending; `off` switches the warning off. No constant here names a provider or a model."""


def share_used(steps, limit, calls=None):
    """The larger share of the two limits used, 0.0 when neither is known. `calls` is `(used, ceiling)` or None."""
    shares = []
    if limit and limit > 0:
        shares.append(float(steps) / float(limit))
    if calls and calls[1] and calls[1] > 0:
        shares.append(float(calls[0]) / float(calls[1]))
    return max(shares) if shares else 0.0


def rung_reached(share, rungs):
    """How many of `rungs` (ascending shares) `share` has reached: 0 below the first."""
    return sum(1 for r in rungs if share >= r)


def parse_rungs(text):
    """`"0.5,0.75,0.9"` -> `(0.5, 0.75, 0.9)`; a bad value, `off` or an empty one is no rungs."""
    try:
        return tuple(sorted(float(p) for p in str(text or "").split(",") if p.strip()))
    except ValueError:
        return ()
