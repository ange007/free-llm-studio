"""`rigcore.review.parkhold` - a task parked for the owner stops spending: the rooms still running on it are paused.

2026-10-18: task pie-js-32-... was parked by its ladder ("every rung rejected this stage") while room 22514e8d, another room of the same task,
went on for hours (3685 events) on work the rig had given up on. A park only closed the doors (`admission.parked_hold`: no new room, no resume,
no round); a room that was already working there nobody asked. This sweep asks: every room of a parked task that is `running` is interrupted
(the goal loop is kept, so the panel's resume goes on where it stopped), marked `operator_stopped` (nothing automatic wakes it) and the card
says why. Not paused: a reviewer or resolver (it is bounded and its verdict is what the owner reads the branch with), a merged room, and a room the
OWNER started (`owner_started`). A room the rig made after the park (an heir, a continuation, a fix round) is paused like the rest. A room is paused
once per park: the owner's own resume stands.

A task TAKEN BY HAND (`common.holds`, kind `held`: a person or an agent that works it itself) is read the same way - `parked_hold` answers for it - so the rig's
rooms still running there are paused too, with the card note "taken: <who> - <why>" (`review.parkhold.held_note`). The holder's own room (`owner_started`) is not: it is the work being done.
"""
import time

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.holds as _holds
import rigcore.common.i18n as _i18n
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.places as _places
from rigcore import notify as _notify
from rigcore import records as _records

PARKED_SWEEP_SECONDS = 300
_SWEPT_AT = [0.0]
_RESUME_AT = [0.0]
RESUME_SWEEP_SECONDS = 60
_REFUSED = {}      # cid -> the refusal last logged for its expired-hold resume


def _own_work(row):
    """True for a room the sweep leaves alone: a reviewer or resolver, a merged room, or one the OWNER started (`owner_started`, written by
    `dispatch.start_conversation`). A room the rig made after the park - an heir, a continuation, a fix round - is paused like the rest."""
    return bool(row.get("review_of") or _mergetruth.is_merged(row) or row.get("owner_started"))


def hold_stamp(project, task, kind, parks=None):
    """The time a pause is "of": the hold's `since` for a task taken by hand, else the park's `at` (a new hold or a new park is a new reason, so a room is paused again)."""
    if kind == _holds.HELD:
        return float((_holds.active(_config.SNAP_DIR, project, task) or {}).get("since") or 0)
    parks = _parked.read_parks(_config.SNAP_DIR) if parks is None else parks
    return float((parks.get("%s/%s" % (project, task)) or {}).get("at") or 0)


def parked_candidates(rows, running, parks):
    """`[(cid, row, kind, why)]`: the running task rooms in `rows` (goal records, `_cid`) whose task is parked - or taken by hand (kind `held`) - and that
    were not already paused for this park or hold."""
    out = []
    for row in rows:
        cid, task = str(row.get("_cid") or ""), str(row.get("task") or "")
        projects = _records.row_projects(row)
        if not (cid in running and task and projects):
            continue
        if _own_work(row):
            continue
        kind, why = _admission.parked_hold(projects, task, continuing=cid)
        if kind == _holds.HELD and not _holds.pauses_rooms(_holds.active(_config.SNAP_DIR, projects[0], task)):
            continue                                              # a project hold without `pause_rooms`: no new room, the running ones go on
        said = row.get("park_paused") if isinstance(row.get("park_paused"), dict) else {}
        if kind and not (said.get("kind") == kind and said.get("at") == hold_stamp(projects[0], task, kind, parks)):
            out.append((cid, row, kind, why))
    return out


def pause_room(cid, row, kind, why):
    """Interrupt the room, check that it stopped, then mark it and tell its card. False when it is still running (asked again next pass)."""
    try:
        _canvas.agent_control(cid, "interrupt")
        state = str((_canvas.oh_get("/conversations/%s" % cid) or {}).get("execution_status") or "").lower()
    except Exception as e:                                        # noqa: BLE001
        _common.log("park:", "%s: not paused - %s" % (cid[:8], str(e)[:100]))
        return False
    if state in _places.LANE_STATES:
        return False
    project, task = (_records.row_projects(row) or [""])[0], str(row.get("task") or "")
    stamp = hold_stamp(project, task, kind)
    _records.mark_operator_stop(cid, "parked %s" % kind)
    _records.update_goal(cid, lambda fresh: fresh.__setitem__("park_paused", {"kind": kind, "at": stamp}), light=True)
    taken = _holds.active(_config.SNAP_DIR, project, task) if kind == _holds.HELD else None
    try:
        if taken:                                                 # "taken: <who> - <why>": the person or agent working it by hand
            text = _i18n.t(("review.parkhold.project_note" if _holds.is_project(taken) else "review.parkhold.held_note") + ("_open" if _holds.is_indefinite(taken) else ""),
                           who=taken.get("who") or "?", why=(taken.get("why") or "-")[:300], until=_holds.until_text(taken), branch=row.get("branch") or "?")
        else:
            text = _i18n.t("review.parkhold.note", kind=kind, why=why[:300], branch=row.get("branch") or "?")
        _notify.card_note(cid, text)
    except Exception as e:                                        # noqa: BLE001 - the pause stands whether or not the card was told
        _common.log("park:", "%s: the card was not told: %s" % (cid[:8], str(e)[:100]))
    _common.log("park:", "%s: paused, its task is parked for the owner (%s)" % (cid[:8], kind))
    return True


def resume_expired_pauses(dry_run=False):
    """Resume rooms that were paused due to a hold that has since expired. Returns count resumed."""
    _holds.clean(_config.SNAP_DIR)
    resumed = 0
    for cid, row in _records.iter_goals():
        paused = row.get("park_paused")
        if not isinstance(paused, dict) or paused.get("kind") != _holds.HELD:
            continue
        projects = _records.row_projects(row)
        task = str(row.get("task") or "")
        if not projects or not task:
            continue
        project = projects[0]
        hold = _holds.active(_config.SNAP_DIR, project, task)
        if hold is not None:
            continue  # hold still active, keep paused
        status = str((_canvas.oh_get("/conversations/%s" % cid) or {}).get("execution_status") or "").lower()
        if status != "paused":
            if not dry_run:
                _records.update_goal(cid, lambda fresh: fresh.pop("park_paused", None), light=True)
            continue
        try:                                                      # an expired hold is not a licence: the budget (a paid lane of a budget-parked run), a park and the rig's lanes still decide
            ok, why = _admission.may_start(projects, task, replaces=cid, reviewer=bool(row.get("review_of")), grant=not dry_run)
        except Exception as e:                                    # noqa: BLE001 - a gate that cannot answer is not a yes
            ok, why = False, "the admission gate raised: %s" % e.__class__.__name__
        if not ok:
            if _REFUSED.get(cid) != why:                          # said once per reason, not once per sweep
                _REFUSED[cid] = why
                _common.log("park:", "%s: not resumed after the expired hold - %s" % (cid[:8], str(why)[:160]))
            continue
        _REFUSED.pop(cid, None)
        if dry_run:
            resumed += 1
            continue
        try:
            _canvas.agent_control(cid, "resume")
            new_status = str((_canvas.oh_get("/conversations/%s" % cid) or {}).get("execution_status") or "").lower()
            if new_status != "paused":
                _records.update_goal(cid, lambda fresh: fresh.pop("park_paused", None), light=True)
                _common.log("park:", "%s: resumed after expired hold" % cid[:8])
                resumed += 1
            else:
                _common.log("park:", "%s: resume did not take, asked again next pass" % cid[:8])
        except Exception as e:
            _common.log("park:", "%s: not resumed - %s" % (cid[:8], str(e)[:100]))
    return resumed


def sweep_parked_rooms(dry_run=False):
    """Pause every running room of a parked task (`parked_candidates`). Returns how many were paused (or listed, `dry_run`)."""
    if not dry_run:
        _holds.clean(_config.SNAP_DIR)                            # a hold past its time leaves the file here too
        resume_expired_pauses()                                    # auto-resume rooms whose hold has expired
    # one page on purpose: only RUNNING rooms are paused here, and the canvas lists the newest first
    running = {str(c.get("id") or "") for c in _canvas.conversations(limit=100) if str(c.get("execution_status") or "").lower() in _places.LANE_STATES}
    if not running:
        return 0
    found = parked_candidates(_parked.load_rows(_config.SNAP_DIR), running, _parked.read_parks(_config.SNAP_DIR))
    if dry_run:
        return len(found)
    return sum(1 for cid, row, kind, why in found if pause_room(cid, row, kind, why))


def maybe_sweep_parked_rooms():
    """Gate `sweep_parked_rooms()` to once in `PARKED_SWEEP_SECONDS` (the bridge's fast loop calls it)."""
    now = time.time()
    if now - _SWEPT_AT[0] < PARKED_SWEEP_SECONDS:
        return 0
    _SWEPT_AT[0] = now
    return sweep_parked_rooms()


def maybe_resume_expired_pauses():
    """Gate `resume_expired_pauses()` to once in `RESUME_SWEEP_SECONDS` (faster than the park sweep)."""
    now = time.time()
    if now - _RESUME_AT[0] < RESUME_SWEEP_SECONDS:
        return 0
    _RESUME_AT[0] = now
    return resume_expired_pauses()


__all__ = ["PARKED_SWEEP_SECONDS", "RESUME_SWEEP_SECONDS", "parked_candidates", "maybe_resume_expired_pauses", "maybe_sweep_parked_rooms", "pause_room", "resume_expired_pauses", "sweep_parked_rooms"]
