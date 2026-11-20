"""`rigcore.panel.working` - while a room works on a task, nothing that changes its work, branch, verdict or task file is on offer.

The owner, 2026-10-15: "On the task page, review actions are available while the room is working. That is not safe. Remove the buttons
that make changes and could break something. Viewing files is fine."

One predicate, `room_active(row)`: the room is running, starting or waiting for a yes/no (`places.HANDS_ON`: it may still write the branch, though it does not count as working now, owner 2026-11-10). A fix round and a review round are rooms
too (an heir and a reviewer), so a task is "working" when ANY of its rooms is (`task_working`); it is "writing" when an active room can
still change the branch (`room_writes`, `writers_only`): any active room but a reviewer, which reads the branch and never moves it.
One table, `ACTION_INVENTORY`: every endpoint the panel POSTs to, and what each of its actions is:

    KIND_READ    a view or a draft of the owner's own (comments, viewed marks, the admit probe): always on
    KIND_ANSWER  the reply to a question the room itself asked (an answer, a sandbox yes/no): the room is waiting for exactly that
    KIND_BRAKE   stop and abandon: the owner's emergency brake, always on (the page asks first)
    KIND_LAND    the merge: off only while the task is writing - a running reviewer does not hold it
                 (2026-10-24: the reviewer of a superseded record refused the merge of the newer, strongly approved one as `working`); the
                 merge itself stops the task's rooms before it lands
    KIND_MUTATE  everything else: off while the task is working, in the page (`off: "working"`) and in the endpoint (HTTP 409)

An action the table does not name is KIND_MUTATE: a new button is safe until someone says otherwise. `PANEL_KEY_ACTION` maps the keys the
cards and the Review section draw to the (endpoint, action) they send, so the page and the endpoint read the same table.

Pure rules, no I/O: the host hands over the room rows (`/api/dash/rooms`).
"""

import rigcore.common.places as _places

WORKING_STATUSES = _places.HANDS_ON      # a room that may still write the branch: running, starting, waiting for a yes/no
WORKING_WHY = "a room is working on this task"
WORKING_OFF = "working"                 # the code an action carries when this is why it is off

KIND_READ, KIND_ANSWER, KIND_BRAKE, KIND_LAND, KIND_MUTATE = "read", "answer", "brake", "land", "mutate"

ACTION_INVENTORY = {
    "/api/decide": dict({k: KIND_MUTATE for k in ("park", "overrule", "fix", "skip", "task", "minors", "reviewer", "preview",
                                                  "automerge_stop", "revert", "buildfix", "mark_merged")},
                          merge=KIND_LAND, paid_yes=KIND_ANSWER, paid_no=KIND_ANSWER),   # the paid-consent card: the rig asked and waits for exactly this answer, so it is on while the room works
    "/api/dash/room": {"run": KIND_MUTATE, "continue": KIND_MUTATE, "requeue": KIND_MUTATE, "delete": KIND_MUTATE, "review": KIND_MUTATE,
                       "message": KIND_ANSWER,   # queued owner steering is allowed while its existing room works
                       "stop": KIND_BRAKE, "pause": KIND_BRAKE, "abandon": KIND_BRAKE, "admit": KIND_READ},
    "/api/dash/task": dict({k: KIND_MUTATE for k in ("dispatch", "split", "whole", "note", "assume")},
                           hold=KIND_BRAKE, release=KIND_BRAKE),   # taking a task by hand is the brake on the rig's rooms: it must work while one runs
    "/api/dash/project": {"hold": KIND_BRAKE, "release": KIND_BRAKE,   # stopping a project is the same brake, over every task of it
                          "automerge_reset": KIND_BRAKE, "to_base": KIND_BRAKE},   # the main tree back on its base lifts a hold: a brake              # the breaker's reset gives a stop back, like `release`: no task, no room to wait for
    "/api/dash/task-hold": {"clear": KIND_MUTATE, "close": KIND_MUTATE},
    "/api/dash/task-edit": {"": KIND_MUTATE},              # the owner edits or moves the task file from the task list: not while a room works from it
    "/api/dash/task-fix-suggest": {"": KIND_READ},         # a draft of an edit, written nowhere: its "apply" is the task-edit above
    "/api/send": {"": KIND_MUTATE},
    "/api/confirm": {"": KIND_ANSWER},
    "/api/ask": {"": KIND_ANSWER},
    "/api/comment": {"": KIND_READ},
    "/api/comment/drop": {"": KIND_READ},
    "/api/viewed": {"": KIND_READ},
}

# the key a button carries -> (endpoint, action) it sends; `None` is a button that only looks (open the task file)
PANEL_KEY_ACTION = {
    "text": ("/api/ask", ""), "allow": ("/api/confirm", ""), "refuse": ("/api/confirm", ""),
    "merge": ("/api/decide", "merge"), "park": ("/api/decide", "park"), "reviewer": ("/api/decide", "reviewer"),
    "fix": ("/api/decide", "fix"), "overrule": ("/api/decide", "overrule"), "minors": ("/api/decide", "minors"),
    "task": ("/api/decide", "task"), "preview": ("/api/decide", "preview"), "automerge_stop": ("/api/decide", "automerge_stop"),
    "revert": ("/api/decide", "revert"), "buildfix": ("/api/decide", "buildfix"), "mark_merged": ("/api/decide", "mark_merged"),
    "paid_yes": ("/api/decide", "paid_yes"), "paid_no": ("/api/decide", "paid_no"),
    "scratch": ("/api/dash/task", "dispatch"), "dispatch": ("/api/dash/task", "dispatch"), "newroom": ("/api/dash/task", "dispatch"),
    "resplit": ("/api/dash/task", "split"), "split": ("/api/dash/task", "split"), "whole": ("/api/dash/task", "whole"),
    "note": ("/api/dash/task", "note"), "reopen": ("/api/dash/task", "note"), "override": ("/api/dash/task", "assume"),
    "clarify": ("/api/dash/task", "note"),
    "close": ("/api/dash/task-hold", "close"), "accept": ("/api/dash/task-hold", "close"), "clear": ("/api/dash/task-hold", "clear"),
    "run": ("/api/dash/room", "run"), "continue": ("/api/dash/room", "continue"), "requeue": ("/api/dash/room", "requeue"),
    "delete": ("/api/dash/room", "delete"), "review": ("/api/dash/room", "review"), "stop": ("/api/dash/room", "stop"),
    "abandon": ("/api/dash/room", "abandon"), "open": None,
    # a toolchain pack's card (panel.packforms): no task and no room, so never "working"; not in ACTION_INVENTORY, whose endpoints are a task's
    "admit_pack": ("/api/packs", "admit"), "discard_pack": ("/api/packs", "discard"),
    # a sync conflict's card (panel.projsync): a unit's files, no task and no room, so never "working" either
    "keep_server": ("/api/sync", "conflict-keep-server"), "keep_far": ("/api/sync", "conflict-keep-far"),
    "keep_both": ("/api/sync", "conflict-keep-both"),
}


def room_active(row):
    """True when this room is working now: running, starting, or waiting for a yes/no (`places.HANDS_ON`)."""
    return str((row or {}).get("status") or "").lower() in WORKING_STATUSES


def room_writes(row):
    """True when this room is active AND can change its task's branch: any active room but a reviewer (it only reads the branch)."""
    return room_active(row) and not ((row or {}).get("review_of") or (row or {}).get("reviewer"))


def _task_key(row, by_cid):
    """`(project, task)` a room row belongs to; a reviewer's row without a task of its own takes its parent's."""
    parent = by_cid.get(str(row.get("review_of") or ""))
    row = parent or row                  # a reviewer's own title is not a task: it belongs to the room it reviews
    return (str(row.get("project") or ""), str(row.get("task") or ""))


def working_tasks(rows, writers_only=False):
    """The set of `(project, task)` with a room that is active (`writers_only`: one that can change the branch, `room_writes`). THE reading
    every page and endpoint uses."""
    by_cid = {str(r.get("cid") or ""): r for r in rows or []}
    keys = {_task_key(r, by_cid) for r in rows or [] if (room_writes(r) if writers_only else room_active(r))}
    return {key for key in keys if key[1]}


def task_working(rows, project, task, writers_only=False):
    """True when a room of this task is active (`writers_only`: a room that can change the branch)."""
    return (str(project or ""), str(task or "")) in working_tasks(rows, writers_only)


def working_room_task(rows, cid):
    """`(project, task)` of the room that `cid` names (a prefix is enough), or `None` when no row says."""
    by_cid = {str(r.get("cid") or ""): r for r in rows or []}
    row = by_cid.get(str(cid or "")) or next((r for k, r in by_cid.items() if cid and k.startswith(str(cid))), None)
    return _task_key(row, by_cid) if row else None


def working_action_kind(path, action=""):
    """What this action is: KIND_READ, KIND_ANSWER, KIND_BRAKE, KIND_LAND or KIND_MUTATE. An action the table does not name is KIND_MUTATE."""
    return ACTION_INVENTORY.get(path, {}).get(str(action or ""), KIND_MUTATE)


def working_key_kind(key):
    """What the button with this key does (`PANEL_KEY_ACTION`); an unknown key is KIND_MUTATE, `open` is KIND_READ."""
    if key not in PANEL_KEY_ACTION:
        return KIND_MUTATE
    return KIND_READ if PANEL_KEY_ACTION[key] is None else working_action_kind(*PANEL_KEY_ACTION[key])


def _action_waits(kind, working, writing):
    """Whether an action of `kind` waits: a changing one while the task is `working`, the merge while a room that can change the branch is
    (`writing`; None from a caller that does not say is `working`)."""
    if kind == KIND_LAND:
        return bool(working if writing is None else writing)
    return kind == KIND_MUTATE and bool(working)


def working_refusal(path, action, working, writing=None):
    """`WORKING_WHY` when the endpoint must refuse this action because the task is working, else `""`. The endpoints' one question:
    `working` is `task_working`, `writing` the same with `writers_only`."""
    return WORKING_WHY if _action_waits(working_action_kind(path, action), working, writing) else ""


def working_key_off(key, working, writing=None):
    """`WORKING_OFF` when the button with this key is off because the task is working, else `None`. The pages' one question."""
    return WORKING_OFF if _action_waits(working_key_kind(key), working, writing) else None


__all__ = ["WORKING_STATUSES", "KIND_ANSWER", "KIND_BRAKE", "KIND_LAND", "ACTION_INVENTORY", "KIND_MUTATE", "PANEL_KEY_ACTION", "KIND_READ", "WORKING_OFF",
           "WORKING_WHY", "working_action_kind", "working_key_off", "working_key_kind", "room_active", "room_writes", "working_room_task", "task_working",
           "working_refusal", "working_tasks"]
