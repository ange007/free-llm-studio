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
LINEAGE_LIMIT = 24                 # rooms looked at in one walk: a lineage is a handful, a cycle or a runaway chain is not read on


def lineage(cid, row=None):
    """`(room id, record)` for `cid` and then every room it continues, nearest first (`records.LINEAGE_KEYS`: the room it was made from, the
    one it reviews, resolves for or speaks for): breadth-first, cycle-safe, at most `LINEAGE_LIMIT` rooms. Reads records only. The room's own
    is read as `records.recall_goal` always did (a missing file is restored from the canvas tags); an ancestor's is only looked at (`peek_goal`,
    else the record set aside once the canvas forgot the room, `peek_retired`: no canvas call, nothing written). A room with no record on the
    way is walked past with an empty one. `row` is `cid`'s record when the caller already holds it."""
    seen, queue = set(), [(str(cid or ""), row)]
    while queue and len(seen) < LINEAGE_LIMIT:
        here, held = queue.pop(0)
        if not here or here in seen:
            continue
        seen.add(here)
        own = here == str(cid or "")
        record = held if isinstance(held, dict) and held else \
            ((_records.recall_goal(here) if own else (_records.peek_goal(here) or _records.peek_retired(here))) or {})
        yield here, record
        queue.extend((str(record[key]), None) for key in _records.LINEAGE_KEYS if record.get(key))


def of_room(cid, row=None):
    """The task slug of `cid`: its own record's `task`, else the nearest room it continues (`lineage`) whose record has one. "" when no
    record on the way names a task."""
    for _here, record in lineage(cid, row):
        got = str(record.get("task") or "").strip()
        if got:
            return got
    return ""


def room_task_or_tag(cid, row=None):
    """`of_room`, else the room's own canvas `task` tag (a panel-dispatched room carries it before its record does), else ""."""
    got = of_room(cid, row)
    if got:
        return got
    try:
        return str(((_canvas.oh_get("/conversations/" + str(cid)) or {}).get("tags") or {}).get("task") or "").strip()
    except Exception:                                             # noqa: BLE001
        return ""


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
