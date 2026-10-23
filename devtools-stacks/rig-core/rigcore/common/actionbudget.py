"""`rigcore.common.actionbudget` - how many actions a task room may take before it hands its stage back, read from the merged rooms (pure, HOST_SAFE).

Measured 2026-10-23 (docs/research/2026-10-23-room-productivity.md): rooms over 200 actions were 81% of the prompt tokens of a window and 3 of
23 merged, two of those three through an heir; 46% of all prompt tokens were spent after a room's 150th action. The step limit (`config.TASK_ITERATIONS`,
300) is the only thing that ended such a room. The owner chose the budget: the actions the PERCENT-th rank of the merged rooms of the last DAYS days needed,
heir-assisted rooms left out, between a floor and the step limit. Read from the data, so a change in what merges moves it; never a literal in a reader.

A room's actions are stamped on its goal record as `actions` (`supervise.nudges.nudge_budget`, which counts them). A merged room is HEIR-ASSISTED when it
continues another room's branch (`inherit_of`) or another room continues its own: its count is not what one room needed. Fewer than MIN_ROOMS samples
say nothing: the ceiling stands. A floor above the ceiling loses to it (the owner set the step limit lower on purpose). No constant here names a provider or a model."""
import calendar
import math
import time

import rigcore.common.mergetruth as _mergetruth

KEY = "actions"          # the goal record's stamp: the actions the room has taken


def _goal_created_epoch(stamp):
    """Epoch seconds of a goal record's `created` (an ISO UTC stamp), 0.0 when it cannot be read."""
    try:
        return float(calendar.timegm(time.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return 0.0


def samples(goals, now, days):
    """The actions of each merged room created in the last `days` days that was not heir-assisted. `goals` is `(cid, row)` pairs; a reviewer's room
    (`review_of`) is not a task room, and a room with no stamp or a zero count says nothing."""
    goals = [(str(cid), row) for cid, row in goals if isinstance(row, dict)]
    inherited = {str(row.get("inherit_of")) for _cid, row in goals if row.get("inherit_of")}
    since = float(now) - float(days) * 86400.0
    out = []
    for cid, row in goals:
        if row.get("review_of") or row.get("inherit_of") or cid in inherited or not _mergetruth.is_merged(row):
            continue
        actions = row.get(KEY)
        if isinstance(actions, int) and not isinstance(actions, bool) and actions > 0 and _goal_created_epoch(row.get("created")) >= since:
            out.append(actions)
    return out


def nearest_rank(values, percent):
    """The `percent`-th rank of `values` (nearest rank: the smallest value with at least that share of them at or below it), 0 for none."""
    vals = sorted(int(v) for v in values or [])
    if not vals:
        return 0
    return vals[min(len(vals), max(1, int(math.ceil(len(vals) * float(percent) / 100.0 - 1e-9)))) - 1]


def budget(values, percent, floor, ceiling, minimum, margin=0):
    """The actions a task room may take: the `percent`-th rank of `values` plus `margin` percent of it, within [`floor`, `ceiling`]; the
    `ceiling` when fewer than `minimum` values back it. A `ceiling` below the floor wins."""
    ceiling = int(ceiling)
    counts = [v for v in values or [] if int(v) > 0]
    if len(counts) < int(minimum):
        return ceiling
    with_margin = int(math.ceil(nearest_rank(counts, percent) * (100 + int(margin)) / 100.0))
    return int(min(ceiling, max(int(floor), with_margin)))


def over(steps, limit, ceiling):
    """True when a room that has taken `steps` actions has used the budget `limit`: only a budget below the ceiling cuts (at the ceiling the step
    limit of the canvas ends the room, as it always did)."""
    return int(limit) < int(ceiling) and int(steps) >= int(limit)
