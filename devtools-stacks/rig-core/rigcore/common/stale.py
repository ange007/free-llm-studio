"""`rigcore.common.stale` - when a refusal that nobody will clear stops being a refusal. Pure rules (the host's down time is read from its record).

rig-autodispatch refuses a project on a state somebody was expected to resolve: an errored room ("the audit or a person will deal
with it"). Measured 2026-10-04, 40 open tasks and none eligible: `libs/@foundation` was shut by one errored room that
room-outcome-audit had classified `retryable: false` and then only reported once, and a second errored room in the same project,
9 hours old, would have shut it again. Nothing ever ended it. This module is the one place that says when it ends, and the panel
prints the same numbers beside the card.

1 An errored room holds its project only while something can still recover it:
  * the rig holds it for a lane (`held`) and has not given up on it - until that hold's own bound;
  * canvas called its last error `retryable: false` - never: no loop will resume it, so it holds nothing and the task is a card;
  * a transient LLM error the audit resumes (`TRANSIENT_KINDS`, canvas `retryable`) - `TRANSIENT_HOLD_MIN` minutes after its last event: it
    holds no place while it waits for a lane (22514e8d blocked 14 tasks for 6 h after one gateway "Connection error");
  * a room the canvas restart stopped (`RESTART_KINDS`: a tool cut by the restart, or the host stopped under it - `common.hoststop`) - `ERROR_HOLD_H`
    hours, and it is first in line for a lane all that time (`resumes_itself`): a restart stops every running room at once, and each is the
    rig's own work in progress, resumed where it stood (2026-11-01: fac0a94c lost its place and its turn to new rooms);
  * anything else - `ERROR_HOLD_H` hours after its last event, the same window the Now
    page keeps it on screen.
Every one of these clocks is a silence, so it runs on the host's up time: `hoststop.quiet_age` takes the time the host was down out.
An audit mark is no longer a pause that lapses (retry by cause, not by timer: `rigcore.common.cause`, docs/research/2026-10-15): what happens after a room
left the task file alone is decided by WHY it ended, not by a clock, so nothing about marks lives here any more.
"""
import rigcore.common.budgets as _budgets
import time

import rigcore.common.hoststop as _hoststop
import rigcore.common.infraend as _infraend
import rigcore.common.places as _places

TRANSIENT_KINDS = _infraend.TRANSIENT_KINDS   # the `common.scrub.fail_kind` codes of an error that passes by itself: `common.infraend` owns the list
RESTART_KINDS = ("restart",)       # ... of them, the canvas restart (a tool cut by it, the host stopped under the room): held and waited for ERROR_HOLD_H
TRANSIENT_HOLD_MIN = 20            # an errored room that fell on one of those holds its project only this long: the audit resumes it, it waits for no place
ERROR_HOLD_H = 6                  # an errored room nobody can resume holds its project, and stays on the Now page, this long


def _quiet_h(room, now=None):
    """Hours of up time since the room's last agent step (`places.last_step`; the rig's tag writes bump `updated`, so that is the fallback only); None unknown."""
    then = room.get("last_step")
    if then is None:
        then = _places.epoch(room.get("updated"))
    age = _hoststop.quiet_age(then, now)
    return None if age is None else age / 3600.0


def error_hold_left_h(room, now=None):
    """Hours an errored room (a `/api/dash/rooms` row) still holds its project: 0 when it holds nothing, `float("inf")` while the
    rig itself holds it for a lane (that hold ends the room on its own bound)."""
    if room.get("held"):
        return 0.0 if room.get("held_gave_up") else float("inf")
    if room.get("fail_retryable") is False:
        return 0.0
    short = room.get("fail_retryable") is True and room.get("fail_kind") in TRANSIENT_KINDS and room.get("fail_kind") not in RESTART_KINDS
    hours = TRANSIENT_HOLD_MIN / 60.0 if short else float(ERROR_HOLD_H)
    quiet = _quiet_h(room, now)
    return hours if quiet is None else max(0.0, hours - quiet)


TRANSIENT_FIRST_MIN = 60           # a room that fell on one of those is first in line for a lane this long after its last step
TRANSIENT_RESUMES = _budgets.RESUME_LIMIT              # resumes per TRANSIENT_FIRST_MIN a room gets before it stops being waited for (the audit's RESUME_LIMIT)


def resumes_itself(room, now=None):
    """True while the rig resumes the errored or stuck room (a panel row) by itself: it stopped on a transient error (canvas `retryable`, and a
    timeout, rate limit, provider outage or restart by kind), is not on a hold of the rig's own, not stopped by the rig and not over, and its
    last step is younger than `TRANSIENT_FIRST_MIN` (a restart: `ERROR_HOLD_H`) of up time. The dispatcher waits for it (`transient_waiting`)
    and the pages say the rig is on it, not that it gave up."""
    if str(room.get("status") or "") not in ("error", "stuck") or room.get("held") or room.get("rig_stopped") \
            or room.get("fail_retryable") is not True or _places.ended_reason(room):
        return False                                    # a merged room is nobody's work to wait for (it held a lane 2026-10-14)
    kind = room.get("fail_kind")
    if kind not in TRANSIENT_KINDS:
        return False
    quiet = _quiet_h(room, now)
    window = float(ERROR_HOLD_H) if kind in RESTART_KINDS else TRANSIENT_FIRST_MIN / 60.0
    return quiet is not None and quiet <= window


def transient_waiting(rows, resumed=None, now=None):
    """`[{"cid", "task", "projects"}]` out of the panel's room rows: the rooms that `resumes_itself` and that were resumed fewer than
    `TRANSIENT_RESUMES` times in the last `TRANSIENT_FIRST_MIN` (`resumed` is `{cid: [epoch, ...]}`).
    Shaped like `parked.waiting_rounds`: such a room is waited for by `places.admit(waiting=...)` exactly as a fix round is -
    its context and half-done work outweigh a new room (2026-10-13: 196 resumes refused for full lanes in 48 h, the next
    action after a timeout a median 59 min later while new rooms took every lane)."""
    now = time.time() if now is None else now
    out = []
    for room in rows:
        if not resumes_itself(room, now):
            continue
        if len([t for t in (resumed or {}).get(str(room.get("cid") or ""), ()) if now - t < TRANSIENT_FIRST_MIN * 60]) >= TRANSIENT_RESUMES:
            continue
        out.append({"cid": str(room.get("cid") or ""), "task": str(room.get("task") or ""),
                    "projects": [p for p in [room.get("project")] if p]})
    return out
