"""`rigcore.common.actionbudget` - how many actions a task room may take before it hands its stage back, read from the merged rooms (pure, HOST_SAFE).

Measured 2026-10-23 (docs/research/2026-10-23-room-productivity.md): rooms over 200 actions were 81% of the prompt tokens of a window and 3 of
23 merged, two of those three through an heir; 46% of all prompt tokens were spent after a room's 150th action. The step limit (`config.TASK_ITERATIONS`,
300) is the only thing that ended such a room. The owner chose the budget: the actions the PERCENT-th rank of the merged rooms of the last DAYS days needed,
heir-assisted rooms left out, between a floor and the step limit. Read from the data, so a change in what merges moves it; never a literal in a reader.

A room's actions are stamped on its goal record as `actions` (`supervise.nudges.nudge_budget`, which counts them). A merged room is HEIR-ASSISTED when it
continues another room's branch (`inherit_of`) or another room continues its own: its count is not what one room needed. Fewer than MIN_ROOMS samples
say nothing: the ceiling stands. A floor above the ceiling loses to it (the owner set the step limit lower on purpose). No constant here names a provider or a model.

What counts as an action is one rule (`counted_actions`), and which rooms carry the stamp is one predicate (`works_a_task`). 2026-10-24: 3 of 138 records
carried a stamp. The stamp came with the install of 2026-10-23 evening, and it was written only for rooms the bridge supervises under a room key - a task room
a Telegram topic watches (2e79ccc0, ae9e1bc3) was never stamped, never told its budget and never cut by it. Records from before are stamped from their
conversation's own events by `rig/action-stamp-backfill` (`unstamped` picks them), with the same rule."""
import calendar
import math
import time

import rigcore.common.mergetruth as _mergetruth
import rigcore.common.testruns as _testruns

KEY = "actions"          # the goal record's stamp: the actions the room has taken


def _goal_created_epoch(stamp):
    """Epoch seconds of a goal record's `created` (an ISO UTC stamp), 0.0 when it cannot be read."""
    try:
        return float(calendar.timegm(time.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return 0.0


def counted_actions(events):
    """The actions among `events` (canvas events, as the API hands them or as the conversation's own event files hold them): an `ActionEvent` whose tool is not
    the agent's `finish`. THE counting rule of the stamp: `supervise.nudges.nudge_budget` adds each cycle's fresh events with it, the backfill a whole room's."""
    return sum(1 for e in (events or []) if isinstance(e, dict) and e.get("kind") == "ActionEvent" and not str(e.get("tool_name") or "").startswith("finish"))


def works_a_task(row):
    """True for the goal record of a room that works a task - it names one, or it stands on a task branch (an heir may carry no `task`) - and reviews nothing:
    the rooms whose actions are stamped and held to the budget, whether the bridge supervises them under a room key or a topic watches them."""
    row = row if isinstance(row, dict) else {}
    return not row.get("review_of") and bool(row.get("task") or str(row.get("branch") or "").startswith("task/"))


def unstamped(goals, now, days, key=KEY):
    """`(cid, row)` of every task room (`works_a_task`) created in the last `days` days whose record carries no stamp `key` at all (any value on it stands: a
    backfill never overwrites one), in the order given. `goals` is `(cid, row)` pairs."""
    since = float(now) - float(days) * 86400.0
    return [(str(cid), row) for cid, row in goals
            if works_a_task(row) and key not in row and _goal_created_epoch(row.get("created")) >= since]


def samples(goals, now, days, key=KEY):
    """The `key` stamp (the actions, or another count of the same shape: `common.teststretch.KEY`) of each merged room created in the last `days` days that was
    not heir-assisted. `goals` is `(cid, row)` pairs; a reviewer's room (`review_of`) is not a task room, and a room with no stamp or a zero count says nothing."""
    goals = [(str(cid), row) for cid, row in goals if isinstance(row, dict)]
    inherited = {str(row.get("inherit_of")) for _cid, row in goals if row.get("inherit_of")}
    since = float(now) - float(days) * 86400.0
    out = []
    for cid, row in goals:
        if row.get("review_of") or row.get("inherit_of") or cid in inherited or not _mergetruth.is_merged(row):
            continue
        actions = row.get(key)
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


PROGRESS_KEY = "progress_at"      # the goal record's stamp: the action count at the room's last progress (0 = none yet)
# the goal record's stamp: the action count (`counted_actions`, the commit guard's own count of calls) at which the room's tree first changed (`supervise.nudges`,
# with `progress_at`); the commit guard's rungs are read from it over the merged rooms (`handover.no_change_limit`), like the budget from `actions`. Written once.
FIRST_CHANGE_KEY = "first_change_at_call"
PROGRESS_SIG_KEY = "progress_sig"  # the goal record's stamp: the signature of the room's tree diff at its last progress


def stalled(steps, limit, ceiling, progress_at, share, window):
    """True when a room that has taken `steps` actions has used `share` percent of the budget `limit` (a budget below the ceiling, like `over`) and made no progress
    in its last `window` percent of those actions: its last progress was at action `progress_at` (0 when it never made any). The same cut as `over`, earlier for a
    room that is not getting anywhere; a room that made progress in the window goes on to the whole budget."""
    steps = int(steps)
    if int(limit) >= int(ceiling) or steps * 100 < int(limit) * int(share):
        return False
    return steps - int(progress_at or 0) >= math.ceil(steps * int(window) / 100.0)


def green_run_in(events):
    """True when the newest test run in `events` ran and passed (exit code 0): the room's own run, read from its events (`testruns.last_run`)."""
    last = _testruns.last_run(events)
    return bool(last) and last.get("exit_code") == 0


def edit_in(events):
    """True when an action in `events` may have changed a file (`testruns.is_edit`): the cue to ask whether the tree's diff really moved."""
    return any(_testruns.is_edit(e) for e in events or [] if isinstance(e, dict))
