"""`rigcore.dispatcher.taskstate` - what the records say about one task: the park store and goal records read once per pass, the owner's hold, the
owner's two levers (an edit of the brief, a `cleared_on:` line, each dated by when it first reached the rig), the cause of a room's end and the
ladder that ended in a split. `_DRY` is set by the tick: a dry run reads, it never writes a park, a baseline or a first-seen date.
"""
import os
import time

import rigcore.common.cause as _cause
import rigcore.common.editsig as _editsig
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.ladder as _ladder
import rigcore.common.parked as _parked
import rigcore.common.roomburn as _roomburn
import rigcore.common.taskfile as _taskfile
import rigcore.dispatcher.explain as _explain
import rigcore.dispatcher.knobs as _knobs
import rigcore.dispatcher.laneread as _laneread
import rigcore.dispatcher.optional as _optional


_RUN_READ = {}

_DRY = {"on": False}                  # `run()` sets it: True in every mode but `on` (a dry run reads, it does not write)


def run_read(what):
    """The park store and the goal records, read once per pass (`run()` clears this); 30 s at most when called outside one."""
    got = _RUN_READ.get(what)
    if got is None or time.time() - got[0] > 30 or got[2] != _knobs.GOAL_DIR:
        got = (time.time(), _parked.read_parks(_knobs.GOAL_DIR) if what == "parks" else _parked.load_rows(_knobs.GOAL_DIR), _knobs.GOAL_DIR)
        _RUN_READ[what] = got
    return got[1]


def task_owner_hold(project, task, row):
    """The sentence that holds `task` for the owner, or "": `rigcore.common.parked.owner_hold`, the one rule the bridge asks too
    (`admission.task_hold_refusal`) before it opens an heir, a findings room or a fix round."""
    return _parked.owner_hold(run_read("rows"), run_read("parks"), project, task,
                              cleared_used_of(project, task, row), _knobs.PROJECTS_ROOT, folder=_knobs.GOAL_DIR, write=not _DRY["on"])


def ladder_split_why(project, task, row=None):
    """The sentence when `task` is to be cut into stages because its ladder ended (the code lane and the strong lane both had their
    rooms rejected - `rigcore.common.ladder`), else "". Not once its stages exist."""
    try:
        cleared = cleared_used_of(project, task, row or {})
        ended, why = _parked.ladder_end(run_read("rows"), project, task, since=cleared)
        if ended != "split" or _optional.rig_split is None or _optional.rig_split.has_stages(os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS"), task):
            return ""
        return "its ladder ended: %s" % why
    except Exception as error:                                       # noqa: BLE001 - a record that cannot be read splits nothing
        _explain.say_line("  ladder state of %s/%s not read: %s" % (project, task, str(error)[:80]))
        return ""


def ladder_split_extra(project, task):
    """What the splitter is told about a task whose ladder ended: the findings the review rejected it with, so the stages are cut along them."""
    found, _row = _parked.carried_findings(run_read("rows"), project, task)
    lines = ["- %s: %s" % (f.get("where") or "?", str(f.get("what") or "")[:240]) for f in found[:6]]
    head = "The review rejected this task on the code lane and again on the strong lane, so it is too big for one room."
    decided = _parked.attempt_decision(run_read("rows"), project, task, since=cleared_used_of(project, task, {}), root=_knobs.PROJECTS_ROOT)
    if decided["action"] == "split":                      # the rooms' own evidence (`rigcore.common.attempts`): findings spread over many files
        head = "%s It is too big for one room." % decided["why"]
    if not lines:
        return head
    return head + " Cut it so that each stage is one thing a room can finish; the rejected findings were:\n" + "\n".join(lines)


def owner_edit_at(project, task):
    """When the owner last edited what the task's room is briefed with (`editsig.observe`: a brief hash no rig writer registered), 0.0 for never. Looking
    at the file's hash is what notices an edit, so this is also called when nothing else asks."""
    entry = _editsig.observe(_knobs.GOAL_DIR, project, task, _editsig.file_sig(_knobs.PROJECTS_ROOT, project, task), write=not _DRY["on"])
    return float(entry.get("owner_edit_at") or 0)


def cause_step(project, task, room, verdict, now=None):
    """`rigcore.common.cause.decide_end` for the newest ended room of the task: what the audit read (`verdict`: its `judged` entry) and the room's gate.
    For an empty room the owner's turn is also WRITTEN here (a park of the file's version), when the lanes collapse: only the dispatcher can see the router
    config. `{"action", "why", "park_kind"}`."""
    now = time.time() if now is None else now
    kind = str(verdict.get("kind") or "")
    if kind == "wrote":
        return {"action": _cause.NONE, "why": "the room wrote into the task file", "park_kind": ""}
    entry = _editsig.observe(_knobs.GOAL_DIR, project, task, _editsig.file_sig(_knobs.PROJECTS_ROOT, project, task), now, write=not _DRY["on"])
    empties = _editsig.empties_of(entry)
    lane = str((empties[-1] if empties else {}).get("lane") or "")
    ledger = {"empties": len(empties), "version_rooms": int(entry.get("rooms") or 0), "watcher_up": True,
              "day_rooms": _roomburn.opened_since(_roomburn.read(_knobs.GOAL_DIR), project, task, now - 86400.0),
              "top_rung": bool(empties) and not _ladder.retry_lane(lane, empties=len(empties)),
              "collapsed": kind == "empty" and _laneread.room_lanes_collapse(),
              "fix_spent": _fixbudget.spent(room or {}), "check_heads": len(_editsig.missing_heads_of(_knobs.GOAL_DIR, project, task)),
              "check_spent": _fixbudget.spent(room or {}, "check")}
    step = _cause.decide_end(kind, _cause.gate_of(room or {}), ledger, now)
    if step["action"] == _cause.OWNER and step["park_kind"] and not _DRY["on"]:
        why = ("%s: %s" % (step["why"], _cause.empty_reason(empties))) if step["park_kind"] == _cause.PARK_EMPTY and empties else step["why"]
        _parked.park(_knobs.GOAL_DIR, project, task, step["park_kind"], why, str((room or {}).get("_cid") or verdict.get("cid") or ""),
                     str((room or {}).get("branch") or ""), sig=_editsig.version_tag(entry))
    return step


def cleared_on_of(project, task, row):
    """The task file's own `cleared_on:`, because the panel does not pass it through.

    Measured 2026-09-21: `GET /api/dash/tasks` returns `age, boxes, id, room, severity, todo, words` and
    nothing else, so the `row.get("cleared_on")` this used to rely on was always empty and no annotation
    could ever re-admit a task. The file is the record a person actually edits; read it there.

    The row is still consulted first, so nothing breaks if the panel ever does start sending the field.
    """
    said = str(row.get("cleared_on") or "").strip()
    if said:
        return said
    try:
        fields, _text = front_matter(os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS", task + ".md"))
    except Exception:                                              # noqa: BLE001 - an unreadable file
        return ""                                                  # is not a clearing signal
    return str((fields or {}).get("cleared_on") or "").strip()


def cleared_used_of(project, task, row):
    """The epoch the task file's `cleared_on:` first reached the rig (`rigcore.common.editsig.cleared_used`), or None: a value is used once, so it
    lifts only what was held before it was first seen."""
    return _editsig.cleared_used(_knobs.GOAL_DIR, project, task, cleared_on_of(project, task, row), write=not _DRY["on"])


# (dict of string fields, whole text) or (None, "") when the file has no front matter this can read - the one reader
# every part of the rig shares (rigcore.common.taskfile).
front_matter = _taskfile.read_flat

__all__ = ['_DRY', '_RUN_READ', 'cause_step', 'cleared_on_of', 'cleared_used_of', 'front_matter', 'ladder_split_extra', 'ladder_split_why', 'owner_edit_at', 'run_read', 'task_owner_hold']
