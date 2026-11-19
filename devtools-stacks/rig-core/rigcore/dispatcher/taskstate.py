"""`rigcore.dispatcher.taskstate` - what the records say about one task: the park store and goal records read once per pass, the owner's hold, the
owner's two levers (an edit of the brief, a `cleared_on:` line, each dated by when it first reached the rig), the cause of a room's end and the
ladder that ended in a split. `_DRY` is set by the tick: a dry run reads, it never writes a park, a baseline or a first-seen date.
"""
import os
import time

import rigcore.common.basebranch as _basebranch
import rigcore.common.cause as _cause
import rigcore.common.checkpointref as _checkpointref
import rigcore.common.editsig as _editsig
import rigcore.common.endfacts as _endfacts
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.handover_note as _handover_note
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


def task_owner_hold(project, task, row, detail=False):
    """The sentence that holds `task` for the owner, or "": `rigcore.common.parked.owner_hold`, the one rule the bridge asks too
    (`admission.task_hold_refusal`) before it opens an heir, a findings room or a fix round. `detail`: `(kind, sentence)` instead."""
    got = _parked.owner_hold_detail(run_read("rows"), run_read("parks"), project, task,
                                    cleared_used_of(project, task, row), _knobs.PROJECTS_ROOT, folder=_knobs.GOAL_DIR, write=not _DRY["on"], tip_check=True)
    return got if detail else got[1]


def ladder_split_why(project, task, row=None):
    """The sentence when `task` is to be cut into stages because its ladder ended (the code lane and the strong lane both had their
    rooms rejected, or a stage burned its rooms - `rigcore.common.ladder`), else "". Not once its stages exist. The rooms read are those since
    the brief last changed (`parked.brief_since`): a `cleared_on` does not turn a cut back into another room on the same brief. (`row` is kept
    for the callers; the file is the record.)"""
    try:
        ended, why = _parked.ladder_end(run_read("rows"), project, task, since=_parked.brief_since(_knobs.GOAL_DIR, project, task),
                                        root=_knobs.PROJECTS_ROOT)
        if ended != "split" or _optional.rig_split is None or _optional.rig_split.has_stages(os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS"), task):
            return ""
        return "its ladder ended: %s" % why
    except Exception as error:                                       # noqa: BLE001 - a record that cannot be read splits nothing
        _explain.say_line("  ladder state of %s/%s not read: %s" % (project, task, str(error)[:80]))
        return ""


def recut_due(project, task):
    """The parent to cut once more when `task` is a stage of a stage its rooms burned (`parked.burn_hold`: its ladder ended, or its rejected rooms
    leave no other room) and whose parent was not re-cut yet for its brief (`parked.recut_state`), else "" (owner, 2026-11-03). The stage itself is
    never dispatched again (`picking.recut_parent`)."""
    try:
        if _parked.recut_state(_knobs.GOAL_DIR, _knobs.PROJECTS_ROOT, project, task) != _parked.RECUT_DUE:
            return ""
        kind, _why = _parked.burn_hold(run_read("rows"), project, task, since=_parked.brief_since(_knobs.GOAL_DIR, project, task),
                                       root=_knobs.PROJECTS_ROOT)
        return _parked.stage_parent(_knobs.PROJECTS_ROOT, project, task) if kind else ""
    except Exception as error:                                       # noqa: BLE001 - a record that cannot be read re-cuts nothing
        _explain.say_line("  re-cut state of %s/%s not read: %s" % (project, task, str(error)[:80]))
        return ""


def proof_due(project, task, state):
    """`(parent, finding)` when the check of `task` - a stage the splitter wrote - ran on the base and proved nothing (`eligibility.proved_nothing` kept the
    finding, `{base, line, at}`, in `state["proof"]`) and its parent was not yet cut again for (its brief, that base head) (`parked.proof_recut_due`);
    else `("", {})` (`lifecycle.who_fixes`). The stage is not dispatched meanwhile; `picking.recut_parent` makes the re-cut."""
    found = ((state or {}).get("proof") or {}).get("%s/%s" % (project, task)) or {}
    if not found.get("base"):
        return "", {}
    try:
        parent = _parked.proof_recut_due(_knobs.GOAL_DIR, _knobs.PROJECTS_ROOT, project, task, found["base"])
    except Exception as error:                                       # noqa: BLE001 - a record that cannot be read re-cuts nothing
        _explain.say_line("  proof re-cut of %s/%s not read: %s" % (project, task, str(error)[:80]))
        return "", {}
    return (parent, found) if parent else ("", {})


def ladder_split_extra(project, task):
    """`(extra, left)` for the split of a task whose ladder ended. `extra` is what the splitter is told: why (the rooms' own evidence when it
    says so), the findings the review rejected it with and what the burned rooms' branch holds, so the stages are cut along them. `left` is
    what every new stage file carries in its body (`split.run_split(burned=)`), so the stage's room starts from what was done and found
    (`handover_note.burned_sections`) - "" when the rooms left nothing to say."""
    rows = run_read("rows")
    found, source = _parked.carried_findings(rows, project, task, since=_parked.brief_since(_knobs.GOAL_DIR, project, task))
    last = source or _parked.newest_rejected(rows, project, task) or {}
    branch = str(last.get("branch") or "")
    work = None
    if branch:
        root = os.path.join(_knobs.PROJECTS_ROOT, project)
        work = _basebranch.branch_work(_basebranch.subprocess_runner(root), head=branch)
    cid = str(last.get("_cid") or "")
    kept = ""
    if cid:
        run = _basebranch.subprocess_runner(os.path.join(_knobs.PROJECTS_ROOT, project))
        kept = _checkpointref.off_branch(run, cid, branch) if branch else _checkpointref.newest(run, cid)
    left = _handover_note.burned_sections(task, branch, work, found, cid, kept)
    head = "The review rejected this task on the code lane and again on the strong lane, so it is too big for one room."
    decided = _parked.attempt_decision(rows, project, task, since=_parked.brief_since(_knobs.GOAL_DIR, project, task), root=_knobs.PROJECTS_ROOT)
    if decided["action"] == "split":                      # the rooms' own evidence (`rigcore.common.attempts`): spread findings, or rooms burned on one
        head = "%s It is too big for one room." % decided["why"]
    head += (" Cut it so that each stage is one thing a room can finish. The burned rooms' branch below is not merged: every stage starts from the"
             " base and may take from that branch what it can use.")
    return (head + "\n\n" + left if left else head), left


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
    ledger = {"empties": len(empties), "version_rooms": int(entry.get("rooms") or 0), "watcher_up": True, "caps_by_hold": _parked.caps_wait(),
              "day_rooms": _roomburn.opened_since(_roomburn.read(_knobs.GOAL_DIR), project, task, now - 86400.0),
              "top_rung": bool(empties) and not _ladder.retry_lane(lane, empties=len(empties)),
              "collapsed": kind == "empty" and _laneread.room_lanes_collapse(),
              "fix_spent": _fixbudget.spent(room or {}), "check_heads": len(_editsig.missing_heads_of(_knobs.GOAL_DIR, project, task)),
              "check_spent": _fixbudget.spent(room or {}, "check")}
    if kind == _cause.EMPTY:             # a room that changed nothing on a branch with work: that work's gate decides (`decide_end`)
        ledger["branch_ahead"] = _endfacts.branch_ahead(os.path.join(_knobs.PROJECTS_ROOT, project), str((room or {}).get("branch") or "")) or 0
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

__all__ = ['_DRY', '_RUN_READ', 'cause_step', 'cleared_on_of', 'cleared_used_of', 'front_matter', 'ladder_split_extra', 'ladder_split_why', 'owner_edit_at', 'proof_due', 'recut_due', 'run_read', 'task_owner_hold']
