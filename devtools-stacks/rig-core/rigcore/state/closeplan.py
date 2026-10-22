"""`rigcore.state.closeplan` - when a room that is not its task's current one is due to be ended, and what stops it (design C). Pure.

`close_plan(room, goal, ctx)` answers `{rule, due_at, blocked, kept}` for a room that can be closed, None for one that cannot (the holder, its helpers, a
room with no task). Nothing here ends anything: the step-9 executor re-reads `blocked` live (`treekeep.keep_why`, a dirty tree) right before it acts.

    done        the task is done: due after TASK_DONE_CLOSE_H of silence
    orphan      its task is gone, or the room it serves is over: due after `grace_h` (the policy's `room_close_grace_h`)
    superseded  an older attempt, or a dead or red one: due after `grace_h`. A NEWER attempt (a pending gate or review, or rig-started and not dead)
                and a room the owner started are never due: `kept` says why

`blocked` lists, by code, what stops the room now: it holds a place, its project is stopped, an open card (the holder's, or one touched after the last
holder change), a person stopped it, a rig step is in flight, an heir is pending.
"""
import time

import rigcore.common.places as _places

TASK_DONE_CLOSE_H = 1.0
GRACE_H = 6.0
DEAD_LIVE = ("stuck", "stopped")


def _newer_attempt(room, goal, holder_created):
    """A newer attempt than the holder's, still in play: a gate or a review is pending, or the rig started it and it is not dead."""
    if room["created"] <= holder_created:
        return False
    pending = (goal or {}).get("review_verdict") in ("", None) and room["status"] == "finished"
    return pending or (room["origin"] == "rig" and room["live"] not in DEAD_LIVE)


def close_plan(room, goal, ctx):
    """`ctx`: `now`, `grace_h`, `holder` (the room dict of the task's holder or None), `holder_since`, `stop` (the project's stop dict or None),
    `heirs` (cids naming this room as `inherit_of`). A `kept` plan has `due_at` None."""
    role, goal = room["role"], goal or {}
    if role not in ("done", "orphan", "superseded") or room["kind"] == "service":
        return None
    if role == "superseded" and room["kind"] == "attempt":
        if room["origin"] == "owner":
            return {"rule": "kept", "due_at": None, "blocked": [], "kept": "owner_room"}
        holder = ctx.get("holder")
        if holder and _newer_attempt(room, goal, holder["created"]):
            return {"rule": "kept", "due_at": None, "blocked": [], "kept": "newer_attempt"}
    hours = TASK_DONE_CLOSE_H if role == "done" else ctx.get("grace_h") or GRACE_H
    then = room.get("last_step")
    then = _places.epoch(room["updated"]) if then is None else then
    blocked = []
    if room["holds_place"]:
        blocked.append("holds_place")
    if ctx.get("stop"):
        blocked.append("project_stopped")
    card = room.get("card")
    if card and (ctx.get("holder") and ctx["holder"]["cid"] == room["cid"] or card["touched_at"] > (ctx.get("holder_since") or 0)):
        blocked.append("open_card")
    if _places.stopped_by_hand(goal):
        blocked.append("stopped_by_hand")
    if _places.step_in_flight(goal, ctx.get("now")):
        blocked.append("step_in_flight")
    if ctx.get("heirs") and not _places.abandoned(goal) and not _places.ended_reason(goal):
        blocked.append("heir_pending")
    return {"rule": role, "due_at": None if then is None else then + hours * 3600, "blocked": blocked, "kept": ""}


def due_now(plan, now=None):
    """True when the plan is due and nothing blocks it."""
    now = time.time() if now is None else now
    return bool(plan) and plan["due_at"] is not None and plan["due_at"] <= now and not plan["blocked"]
