"""`rigcore.common.treekeep` - may this room's worktree be removed? Host-safe, pure, no model.

rig-room-2026-10-19-a-room-loses-its-worktree-while-it-runs: a tree went under a conversation that still stood in it (room d6eb44ce,
2026-10-14: `Stale file handle`). Every remover that decides "this room is gone or idle" asks THIS reading of the room's live canvas status,
never a timestamp, a roster written minutes ago or a status read at the start of a long pass:

- a room that is `running` (or `idle`, `stuck`, `waiting_for_confirmation`: it holds its place and may write at any moment) keeps its tree;
- a room that is `paused` while its successor is still pending (an heir exists, is not over, and the predecessor's record does not yet say
  `handed_over`) keeps its tree: the heir is being put on the predecessor's branch;
- a status the canvas did not give ("" or unreadable) is not "gone": the tree stays. Only a clean 404 (`None`) is gone.

A removal of a tree that a conversation still references (the canvas knows the room, in whatever state) is said in one line (`removal_line`,
prefix `tree-removal:`), so the journal answers "who removed it, and what did it know about the room".
"""
import rigcore.common.places as _places

GONE = None                                          # `status` for "the canvas answered 404": no conversation references the tree
HELD_STATES = tuple(_places.HOLD_STATES)             # running, idle, waiting_for_confirmation, stuck
OVER_STATES = ("finished", "deleted", "deleting")    # an heir in one of these is not a successor that is pending
PREFIX = "tree-removal:"


def pending_heir(cid, rooms, goals):
    """The short id of the room that is the pending successor of `cid` (a live conversation whose record says `inherit_of` it), else "".
    `rooms` are canvas search items, `goals` is `{cid: goal record}`. "Pending" ends when the predecessor's own record says it is handed
    over, parked or given up on (`places.abandoned`) or over (`places.ended_reason`)."""
    goals = goals or {}
    mine = _places._short_id(cid)
    held = {_places._short_id(key): row for key, row in goals.items()}.get(mine) or {}
    if _places.abandoned(held) or _places.ended_reason(held):
        return ""
    for room in rooms or []:
        heir = _places._short_id(room.get("id"))
        if not heir or heir == mine or str(room.get("execution_status") or "") in OVER_STATES:
            continue
        row = goals.get(str(room.get("id") or "")) or {}
        if _places._short_id(row.get("inherit_of")) == mine:
            return heir
    return ""


def keep_why(status, heir="", states=HELD_STATES):
    """"" when the tree may go, else the reason it stays. `status` is the live `execution_status` (`None`: the canvas says the room is gone;
    "": it said nothing usable). `heir` is `pending_heir`'s answer for a caller that has the room list; a caller without one passes "".
    `states` are the statuses that keep a tree: every state that holds its place by default (a gc, which does not know why a room is idle),
    `places.LANE_STATES` (running only) for a sweep whose whole purpose is to end rooms that have gone quiet."""
    if status is GONE:
        return ""
    status = str(status or "").strip().lower()
    if not status:
        return "the canvas gave no status for the room - not read as gone"
    if status in states:
        return "the room is %s" % status
    if status == "paused" and heir:
        return "the room is paused and its heir %s is still pending" % heir
    return ""


def removal_text(who, cid, status, path, why=""):
    """What a `tree-removal:` line says (without the prefix, for a logger that adds its own): a removal of the tree `path` of room `cid` that
    a conversation still references (`status` is not `None`): who removes it, what the canvas says the room is, and why that does not
    stop the removal."""
    return "%s room %s (%s) - %s%s" % (who, _places._short_id(cid), status if status else "no status", path, " - %s" % why if why else "")


def removal_line(who, cid, status, path, why=""):
    """`removal_text` with the prefix: one grep (`tree-removal:`) over every remover's journal answers "who took this tree"."""
    return "%s %s" % (PREFIX, removal_text(who, cid, status, path, why))


__all__ = ['GONE', 'HELD_STATES', 'OVER_STATES', 'PREFIX', 'keep_why', 'pending_heir', 'removal_line', 'removal_text']
