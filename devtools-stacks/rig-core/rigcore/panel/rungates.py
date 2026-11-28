"""`rigcore.panel.rungates` - "run this task now" from a task row: what the dispatch asks before it opens a room, the lanes the owner may pick,
and the two owner overrides the dispatcher already has.

Nothing here is a second gate. `dispatch_task` (`rigcore.panel.dispatching`) asks every question and refuses with the `gate` that said no; `gates`
asks the same read-only ones in the same order so the page can show them BEFORE the click, and `run_now` is the click: it passes the owner's lane
and, only when the owner pressed "start anyway", one override:

    `clear`  the dispatcher's owner lever for a park, a cap or an ended ladder: a `cleared_on:` line in the task file, used once (`taskfile.edit`
             `clear`, the same write as the card's "clear"). It lifts what the owner's `cleared_on` lifts and nothing the file or a person holds.
    `owner`  `places.admit`'s `owner`: the owner's start goes ahead of the fix rounds waiting for a lane (`fix_first`) and past nothing else.

The lanes being full is no gate for the owner: the press is queued for the next free lane (`common.ownerstarts`, the `room` gate says `queues`).
A gate with no override (the project's room limit, a hold taken by hand, a blocked file, a check that cannot be measured, a
gateway with no lane) refuses with its reason and offers none. Quiet hours and the same-task cool-off are the machine dispatcher's alone: the panel's
manual dispatch never asked them, and the cool-off is the dispatcher's, not a thing a click may be asked to wait out.
"""
import os
import time

import rigcore.common.filestore as _fs
import rigcore.common.ownerstarts as _ownerstarts
import rigcore.common.parked as _parked
import rigcore.panel.dash_tables as _dash_tables
import rigcore.panel.dispatching as _dispatching
import rigcore.panel.pageactions as _pageactions
import rigcore.panel.roomguard as _roomguard
import rigcore.panel.worktrees as _worktrees
from rigcore import _legacy_panel

GATES = ("paused", "task", "basepin", "hold", "ticked", "check", "room", "preflight")     # the order `dispatch_task` asks them in (its later gates only refuse a broken host)
OVERRIDES = ("clear", "owner")


def override_of(refusal):
    """The override the dispatcher has for this refusal (`clear`, `owner`), else "". `refusal` is `dispatch_task`'s body or one of `gates`."""
    gate, kind, code = refusal.get("gate"), str(refusal.get("kind") or ""), refusal.get("code")
    if gate == "hold" and kind and kind not in _parked.NO_CLEAR:
        return "clear"
    if gate == "room" and code == "fix_first":
        return "owner"
    return ""


def _gate(gate, why="", **extra):
    out = dict({"gate": gate, "ok": not why, "why": why, "override": ""}, **extra)
    out["override"] = override_of(dict(out, code=extra.get("code"))) if why else ""
    return out


def gates(project, task):
    """`[{gate, ok, why, override, ...}]` the dispatch asks for this task, in order, answered now and writing nothing."""
    out = []
    held = _legacy_panel.lane_pause()
    out.append(_gate("paused", ("the gateway has no lane that answers - %d min to the reset" % int((int(held["until"]) - time.time()) // 60)) if held else ""))
    rows = (_dash_tables.dash_tasks().get(project) or {}).get("open") or []
    row = next((item for item in rows if item["id"] == task), None)
    out.append(_gate("task", "" if row else "no open task file %s in %s" % (task, project)))
    if not row:
        return out
    # The project's base pin: the same read-only question `dispatch_task` asks before its first destructive step
    # (`_base_pin_check`), so a pinned project whose base the fresh probe cannot confirm is shown here, before
    # the click, not only as the click's refusal. On a host without the opt-in (`config.base_pin_enforce` off, the
    # default) that one question answers ok before the store is read, and the preview and the dispatch both let
    # the legacy resolution run - the two cannot disagree about this gate.
    base = _dispatching._base_pin_check(project)
    out.append(_gate("basepin", base["why"]))
    kind, why = _pageactions.task_dispatch_hold_detail(project, task)
    out.append(_gate("hold", why, kind=kind))
    out.append(_gate("ticked", "every box in that file is ticked - it wants a verdict, not a room" if row.get("boxes") and not row.get("todo") else ""))
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    said = _fs.read_text(os.path.join(root, "docs", "TASKS", task + ".md"), 200000, None)
    code, text = "", ""
    if _legacy_panel._onbase is not None and said is not None:
        code, text, _mark = _legacy_panel._onbase.dispatch_verdict(project, root, said, None, run=False)
    out.append(_gate("check", text if code else "", hold=code))
    denied = _roomguard.dispatch_project_guard(project, task, str(row.get("recommended_cid") or ""))
    full = (denied or {}).get("code") == _ownerstarts.FULL                 # a full rig refuses no owner's start: the press waits for the next free lane
    out.append(_gate("room", (denied or {}).get("error", "") if denied and not full else "", code=(denied or {}).get("code"), queues=full))
    blocking, _warnings = _worktrees.room_preflight(project)
    out.append(_gate("preflight", blocking[0] if blocking else ""))
    return out


def options(project, task):
    """`GET /api/dash/run-options`: the gates, the lanes a room may be started on, and the lane it would take if none is chosen."""
    lanes = _dispatching.lanes_answer()["lanes"]
    lane, lane_why = _dispatching.dispatch_lane_for(project, task)
    asked = gates(project, task)
    return {"ok": True, "project": project, "task": task, "gates": asked, "blocked": next((g for g in asked if not g["ok"]), None),
            "lanes": lanes, "default_lane": lane, "default_why": lane_why}, 200


def run_now(data):
    """`POST /api/dash/task` `dispatch` from a task row: `(answer, http status)`. `lane` is the owner's pick (one of `options`' lanes), `override` one of
    `OVERRIDES` when he pressed "start anyway" for the gate that refused. An override that does not fit what holds the task is refused, not ignored."""
    project, task = str(data.get("project") or ""), str(data.get("task") or "")
    override, lane = str(data.get("override") or ""), str(data.get("lane") or "")
    if override and override not in OVERRIDES:
        return _dispatching.refused_by("override", "there is no such override: %s" % override[:40], 400)
    cleared = ""
    if override == "clear":
        kind, why = _pageactions.task_dispatch_hold_detail(project, task)
        if override_of({"gate": "hold", "kind": kind}) != "clear" or not why:
            return _dispatching.refused_by("override", "nothing here is held that a `cleared_on` lifts" + ((": %s" % why) if why else ""))
        sha, said = _dispatching.clear_task(project, task, "task cleared (start anyway)")
        if not sha:
            return _dispatching.refused_by("override", "the task file could not be cleared: %s" % said)
        cleared = sha[:12]
    body, status = _dispatching.dispatch_task(task, project, from_scratch=bool(data.get("from_scratch")), lane_choice=lane, owner=override == "owner")
    if not body.get("ok"):
        body["override"] = override_of(body)
    if cleared:
        body["cleared_on"] = cleared
    return body, status


__all__ = ["GATES", "OVERRIDES", "gates", "options", "override_of", "run_now"]
