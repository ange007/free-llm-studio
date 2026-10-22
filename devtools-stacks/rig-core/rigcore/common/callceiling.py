"""`rigcore.common.callceiling` - the second ceiling's call count, derived from the tasks that merged (pure, HOST_SAFE).

`SECOND_CEILING_CALLS` (config) was a constant, twice the step limit. The data's own answer to "how many calls does a task that works
take" is the merged tasks: FACTOR times the MEDIAN of their chain totals, never below FLOOR, never above the configured constant, and
only when at least MIN_TASKS merged tasks back it - with fewer the constant stands. The median is used because merged totals have a
long right tail (one 620-call merge among eight at 18-66) that a mean or a high percentile would follow.

A chain total is the SUCCESSFUL gateway calls (`ok`, never `requests`: refused calls are not work) of a room plus its predecessors on
the same branch (`inherit_of`, carried by `handover.CARRY_KEYS`), counted since the last review approval: a predecessor whose review
approved its work is where the count restarts. Each room's count is stamped on its goal record as `ok_calls` by `room.room_ok_calls`.
No constant here names a provider or a model."""
import math

import rigcore.common.mergetruth as _mergetruth

FACTOR = 6.0                  # a task may take this many times the median merged task before the ceiling hands it over
FLOOR = 200                   # a ceiling below this would hand over an honest attempt on a large task
MIN_TASKS = 8                 # fewer merged tasks than this say nothing: the configured constant stands
CHAIN_LIMIT = 30
KEY = "ok_calls"


def chain_total(cid, load, key=KEY, head_counts=True):
    """Successful calls of the room `cid` and its predecessors since the last review approval: the walk follows `inherit_of` and
    stops before a predecessor whose own review approved (`review_ok`) - its calls belong to the approved work. `head_counts` False
    applies the same rule to `cid` itself (a caller that adds the live room's own count to its predecessors'). `load(cid)` is a goal record."""
    total, seen, here = 0, set(), str(cid or "")
    while here and here not in seen and len(seen) < CHAIN_LIMIT:
        seen.add(here)
        row = load(here)
        if not isinstance(row, dict) or not row:
            break
        if row.get("review_ok") and (len(seen) > 1 or not head_counts):
            break
        total += int(row.get(key) or 0)
        here = str(row.get("inherit_of") or "")
    return total


def merged_totals(goals, load, key=KEY):
    """The chain totals of the merged tasks: one per merged goal record (a reviewer's own room is not a task), zeros dropped
    (a room never counted says nothing). `goals` is `(cid, row)` pairs."""
    return [t for t in (chain_total(cid, load, key) for cid, row in goals if _mergetruth.is_merged(row) and not row.get("review_of")) if t > 0]


def median(values):
    vals = sorted(float(v) for v in values)
    if not vals:
        return 0.0
    mid = len(vals) // 2
    return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2.0


def ceiling(samples, default, factor=FACTOR, floor=FLOOR, minimum=MIN_TASKS):
    """The calls a chain may spend: `factor` x the median of `samples`, within [`floor`, `default`]; `default` when there are
    fewer than `minimum` samples. A `default` below the floor wins (the owner set it lower on purpose)."""
    counts = [int(s) for s in (samples or []) if int(s or 0) > 0]
    if len(counts) < minimum:
        return int(default)
    return int(min(int(default), max(int(floor), int(math.ceil(factor * median(counts))))))


def skip(row):
    """Rooms the ceiling never ends: the review approved the work, it was handed over, or it merged. (A room that waits for a merge is
    `parked.waits_for_merge`, which the caller adds: that one reads the gate's own answer.)"""
    return bool(row.get("review_ok") or row.get("handed_over") or _mergetruth.is_merged(row))
