"""`rigcore.common.callceiling` - the calls a task's chain of rooms has spent, for the hard backstop (`config.SECOND_CEILING_CALLS`, 600; pure, HOST_SAFE).

The calls ceiling was once derived from the merged tasks (6 x the median chain total, floor 200). It ended rooms on a second meter next to the action budget
(`common.actionbudget`), and on the data it cut honest attempts the action budget would have let finish (docs/research/2026-11-03-room-efficiency-independent-review.md,
section 2). 2026-11-04 (efficiency plan, step 4): the action budget with its no-progress cut is THE room-ender; only the constant stays, as a backstop that ends nothing
a room still working under the action budget would reach.

A chain total is the SUCCESSFUL gateway calls (`ok`, never `requests`: refused calls are not work) of a room plus its predecessors on
the same branch (`inherit_of`, carried by `handover.CARRY_KEYS`), counted since the last review approval: a predecessor whose review
approved its work is where the count restarts. Each room's count is stamped on its goal record as `ok_calls` by `room.room_ok_calls`.
No constant here names a provider or a model."""
import rigcore.common.mergetruth as _mergetruth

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


def skip(row):
    """Rooms the ceiling never ends: the review approved the work, it was handed over, or it merged. (A room that waits for a merge is
    `parked.waits_for_merge`, which the caller adds: that one reads the gate's own answer.)"""
    return bool(row.get("review_ok") or row.get("handed_over") or _mergetruth.is_merged(row))
