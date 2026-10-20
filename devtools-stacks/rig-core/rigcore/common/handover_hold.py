"""`rigcore.common.handover_hold` - when a room that wants to hand its task to a new room must wait, and for what. No I/O.

Two paths make a room hand a task to an heir (`handover._hand_over`): the ceiling handover (the room's history has grown)
and the clean round (a fix round in a fresh room). Both create the heir first and put it on the predecessor's branch
afterwards. When that fails - the heir stayed on its own `openhands/<cid>` branch, the predecessor's tree would not let
go, the canvas did not know the heir - the heir is deleted and the predecessor goes on as it was. Nothing in that
changed the reason, so the next pass opened the next heir. The only memory of the failure was a ten-minute timer held
in the bridge's process memory (gone at every restart): on 2026-10-04 room 70993e8b (php-foundation, task pf-03) opened
six heirs in eight hours, each deleted within minutes, and `rigcore.common.places` did not see them because an heir is
not a second room but a replacement.

The memory now lives in the predecessor's goal record, as two keys:

    handover_fails  [{at, kind, branch, why}, ...]  the failures of this predecessor, newest last (at most FAILS_KEPT)
    handover_hold   {kind, branch, why, since, n}   set when the last HOLD_AFTER failures are the same kind on the same branch

`ready(row, now)` is the whole decision. A failure is retried once, after RETRY_SECONDS; the same failure twice holds the
handover until the reason changes: the predecessor's branch is another one, or a handover succeeds (`cleared`). It is
not a timer: waiting longer fixes nothing that a person or a changed branch does not. A failure that opened no room
(the canvas refused to create the heir) never holds: nothing is lost by trying again, and the delay is the retry.
"""
RETRY_SECONDS = 600.0
HOLD_AFTER = 2
FAILS_KEPT = 6
# the failures that leave a deleted heir behind; the creation failure leaves nothing and is only delayed
OPENS_ROOM = ("handover_switch_failed", "handover_release_failed", "handover_heir_missing")


def ready(row, now):
    """`(True, "")` when a handover may be tried now, else `(False, "held" | "wait")`."""
    row = row or {}
    if row.get("task_parked"):
        return False, "parked"                                    # given to the owner (`rigcore.common.parked`): no heir, no clean round
    hold = row.get("handover_hold")
    if hold and hold.get("branch") == row.get("branch"):
        return False, "held"
    fails = row.get("handover_fails") or []
    if fails and float(fails[-1].get("at") or 0) + RETRY_SECONDS > now:
        return False, "wait"
    return True, ""


def failed(row, kind, branch, why, now):
    """Record one failed handover in `row` (in place). True when this failure is the one that sets the hold."""
    branch, why = str(branch or ""), str(why or "")[:160]
    fails = list(row.get("handover_fails") or [])
    fails.append({"at": now, "kind": kind, "branch": branch, "why": why})
    row["handover_fails"] = fails[-FAILS_KEPT:]
    last = row["handover_fails"][-HOLD_AFTER:]
    same = len(last) == HOLD_AFTER and kind in OPENS_ROOM and all(
        f.get("kind") == kind and f.get("branch") == branch for f in last)
    if not same or (row.get("handover_hold") or {}).get("branch") == branch:
        return False
    row["handover_hold"] = {"kind": kind, "branch": branch, "why": why, "since": now, "n": len(row["handover_fails"])}
    return True


def cleared(row):
    """A handover succeeded: the reason is gone, and so is the memory of it (in place)."""
    row.pop("handover_fails", None)
    row.pop("handover_hold", None)


__all__ = ["FAILS_KEPT", "HOLD_AFTER", "OPENS_ROOM", "RETRY_SECONDS", "cleared", "failed", "ready"]
