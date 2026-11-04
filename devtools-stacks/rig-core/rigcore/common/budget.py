"""`rigcore.common.budget` - where a room stands against its step limit, and which warning it has earned (pure, HOST_SAFE).

A room is cut at the step limit it was created with (`max_iterations`), which it never sees. Room 902c23b8 read, grepped and planned for 300 steps and died at the cap
having written no source. `share_used` is the share of the limit used; `rung_reached` is how many of the rungs it has passed. The bridge tells the room once
per rung (`nudges.nudge_budget`), so a room hears three short messages in its life, not a counter on every step. The rungs are
`BUDGET_RUNGS` (config): shares of the limit, ascending; `off` switches the warning off. A warning only: what ends a room for spending is the action budget with
its no-progress cut (`common.actionbudget`, `handover.end_over_action_budget`) - the rungs and the derived call ceiling stopped being room-enders on 2026-11-04.
No constant here names a provider or a model."""


def share_used(steps, limit):
    """The share of the step limit used, 0.0 when the limit is not known."""
    return float(steps) / float(limit) if limit and limit > 0 else 0.0


def rung_reached(share, rungs):
    """How many of `rungs` (ascending shares) `share` has reached: 0 below the first."""
    return sum(1 for r in rungs if share >= r)


def parse_rungs(text):
    """`"0.5,0.75,0.9"` -> `(0.5, 0.75, 0.9)`; a bad value, `off` or an empty one is no rungs."""
    try:
        return tuple(sorted(float(p) for p in str(text or "").split(",") if p.strip()))
    except ValueError:
        return ()
