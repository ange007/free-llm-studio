"""`rigcore.roomtask` - which task a room works, read through the rooms it continues. Host-safe, no model.

A goal record carries `task` when the rig made the room for a task file. An heir, a fix-round child, a reviewer or a resolver is made FROM
another room, and its record can come out without `task` (2026-10-18: the heir 6a396b94 of pie-js-40 had `task_of` and `inherit_of` and no
`task`; its merge named no task, the task file stayed open, the dispatcher went on opening rooms for a merged task, two more were spent).
The task is one fact of the whole lineage, so it is read along the lineage - from the record, offline - and the canvas tag is only the last
resort. A room the rig made for a task (its branch is `task/...`) that names no task by any of these is an error at merge time, never a
merge with an empty name.
"""
import rigcore.common.i18n as _i18n
import rigcore.common.mergecode as _code
from rigcore import canvas as _canvas
from rigcore import records as _records

TASK_BRANCH = "task/"
NO_TASK = _code.NO_TASK            # the code `git_finish_branch` answers a room it refuses for want of a task
LINEAGE_LIMIT = _records.LINEAGE_LIMIT      # rooms looked at in one walk


def lineage(cid, row=None):
    """`(room id, record)` for `cid` and then every room it continues, nearest first - `records.room_lineage` (the walk lives there, so the layers below this
    one can ask the same question). Reads records only; at most `LINEAGE_LIMIT` rooms."""
    return _records.room_lineage(cid, row)


def of_room(cid, row=None):
    """The task slug of `cid`: its own record's `task`, else the nearest room it continues (`lineage`) whose record has one. "" when no
    record on the way names a task."""
    return _records.lineage_task(cid, row)


UNKNOWN = None                     # what `room_task_or_tag` answers when the canvas tag could not be read: not "no task" (""), not known


def room_task_or_tag(cid, row=None):
    """`of_room`, else the room's own canvas `task` tag (a panel-dispatched room carries it before its record does), else "" when the tag was read and names
    none; `UNKNOWN` (None, falsy like "") when the canvas could not be asked - a caller that tells "no task" from "not known" (the run budget) must not take it
    for none."""
    got = of_room(cid, row)
    if got:
        return got
    try:
        conv = _canvas.oh_get("/conversations/" + str(cid))
    except Exception:                                             # noqa: BLE001
        return UNKNOWN
    if not isinstance(conv, dict):
        return UNKNOWN                                            # a `null` answer is no room read: not known, never "no task"
    return str((conv.get("tags") or {}).get("task") or "").strip()


def is_task_room(row, branch=""):
    """True for a room the rig made for a task file: its branch is `task/...`."""
    return str(branch or (row or {}).get("branch") or "").startswith(TASK_BRANCH)


def merge_refusal(cid, row=None, branch=""):
    """Why a merge of `cid` must not go on, or "": a task room that names no task would merge with an empty name, and its task file would
    stay open for the dispatcher to spend rooms on. The text names the room and what to do."""
    row = row if isinstance(row, dict) else (_records.recall_goal(cid) or {})
    if not is_task_room(row, branch) or room_task_or_tag(cid, row):
        return ""
    return _i18n.t("merge.no_task", room=str(cid)[:8], branch=branch or row.get("branch") or "?")
