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

import rigcore.common.ladder as _ladder
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.testruns as _testruns

KEY = "actions"          # the goal record's stamp: the actions the room has taken

# Owner, 2026-11-20 (independent review of the split rules): the samples were pooled over every merged task room, so a whole task's budget was read from
# stage-sized rooms (14 days to 2026-11-20: the 90th rank + 10% was 360 for whole rooms (n=9), 128 for first-level stages, 179 pooled). Each reading
# (`handover.action_budget`, `no_change_limit`, `stretch_limit`) now takes the samples of the room's own CLASS: a whole task (no cut above it), a
# first-level stage (one cut), a deeper stage (two or more). The class is the cut depth of the room's task (`DEPTH_KEY`, stamped once by
# `handover.room_class` from `lanes.task_cut_depth`); a record from before the stamp is read by its id's `-s<N>` marks (`ladder.cut_depth` with no reader).
CLASS_WHOLE, CLASS_STAGE, CLASS_DEEPER = "whole", "stage", "deeper"
CLASSES = (CLASS_WHOLE, CLASS_STAGE, CLASS_DEEPER)
DEPTH_KEY = "cut_depth"   # the goal record's stamp: the cuts of the splitter above the room's task (`lanes.task_cut_depth`), written once

# A sub-agent run (the `task` tool) is ONE action of the room (`counted_actions`); what it spends is billed to the room's key (rig-tools/canvas_ui_tool.py:
# the gateway's spend log says `caller: subagent`) and shows in the conversation's own usage as `task:<id>` rows. Both are kept on the goal record beside the
# room's own count, never inside it. The room's OWN tokens are not taken from that usage: a room switched to its key (`switch_llm`) loses its canvas-side
# counters (room_keys.activity); the gateway's count per room is what `rig/rig-split-report --tokens` reads.
SUBAGENT_TOOL = "task"
SUBAGENT_CALLS_KEY = "subagent_calls"      # the goal record's stamp: the sub-agent runs the room started
SUBAGENT_TOKENS_KEY = "subagent_tokens"    # ... the prompt + completion tokens of those runs (the canvas's `task:*` usage rows)
SUBAGENT_USAGE_PREFIX = "task:"


def class_of_depth(depth):
    """The class of a room whose task has `depth` cuts above it: `whole` (0), `stage` (1), `deeper` (2 or more)."""
    depth = int(depth or 0)
    return CLASS_WHOLE if depth <= 0 else CLASS_STAGE if depth == 1 else CLASS_DEEPER


def goal_row_class(row):
    """The class of a goal record: its `DEPTH_KEY` stamp when it has one, else the `-s<N>` marks of its task id (`ladder.cut_depth` with no reader)."""
    row = row if isinstance(row, dict) else {}
    depth = row.get(DEPTH_KEY)
    if isinstance(depth, bool) or not isinstance(depth, int):
        depth = _ladder.cut_depth(str(row.get("task") or ""))
    return class_of_depth(depth)


def subagent_actions(events):
    """The sub-agent runs among `events` (an `ActionEvent` of the `task` tool). Counted apart; each one stays ONE action of `counted_actions`."""
    return sum(1 for e in (events or []) if isinstance(e, dict) and e.get("kind") == "ActionEvent" and str(e.get("tool_name") or "") == SUBAGENT_TOOL)


def subagent_event_in(events):
    """True when `events` hold a sub-agent's start or its answer (the `task` tool's action or observation): the cue to read its tokens again."""
    return any(isinstance(e, dict) and str(e.get("tool_name") or "") == SUBAGENT_TOOL for e in events or [])


def subagent_tokens(cost_rows):
    """The prompt + completion tokens of the sub-agents in a conversation's usage rows (`canvas.conversation_cost`: `{who, prompt, completion}`; a
    sub-agent's row is `task:<id>`), None when nothing was read."""
    if not isinstance(cost_rows, list):
        return None
    return sum(int(r.get("prompt") or 0) + int(r.get("completion") or 0) for r in cost_rows
               if isinstance(r, dict) and str(r.get("who") or "").startswith(SUBAGENT_USAGE_PREFIX))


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


def samples(goals, now, days, key=KEY, cls=None):
    """The `key` stamp (the actions, or another count of the same shape: `common.teststretch.KEY`) of each merged room created in the last `days` days that was
    not heir-assisted. `goals` is `(cid, row)` pairs; a reviewer's room (`review_of`) is not a task room, and a room with no stamp or a zero count says nothing.
    `cls` (one of `CLASSES`) keeps only the rooms of that class (`goal_row_class`); None pools them all."""
    goals = [(str(cid), row) for cid, row in goals if isinstance(row, dict)]
    inherited = {str(row.get("inherit_of")) for _cid, row in goals if row.get("inherit_of")}
    since = float(now) - float(days) * 86400.0
    out = []
    for cid, row in goals:
        if row.get("review_of") or row.get("inherit_of") or cid in inherited or not _mergetruth.is_merged(row):
            continue
        if cls and goal_row_class(row) != cls:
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


def pooled_floor(pooled, percent, floor, minimum, margin=0):
    """The least budget of a class (owner, 2026-11-20): the `percent`-th rank of the POOLED samples (every class's merged rooms) plus `margin` percent,
    never under `floor`; just `floor` when `percent` is 0 (the owner's off) or fewer than `minimum` pooled samples back it (too few say nothing). With it
    a class's own reading can only raise its budget: the first day of per-class budgets put first-level stages at 128 against the pooled 179, and every
    stage it cut was cut for no progress at 88-105 actions."""
    counts = [v for v in pooled or [] if int(v) > 0]
    if int(percent) <= 0 or len(counts) < int(minimum):
        return int(floor)
    return max(int(floor), int(math.ceil(nearest_rank(counts, percent) * (100 + int(margin)) / 100.0)))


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
