"""`rigcore.audit.judge` - Judging a finished room by what it LEFT, and keeping the mark store honest about it.

Since 2026-10-15 (docs/research/2026-10-15-retry-by-cause-not-by-timer.md) a mark is no longer a pause: what a room left is read by `rigcore.common.cause.classify_end`
from its own commits since `start_head` and the bridge's look at its tree (`judge_room`, `note_verdict`). Work that exists or that the owner threw away leaves no mark;
`empty` and `unknown` do, and what happens next is `cause.decide`'s. The mark store is walked on every pass (`revisit_marks`), and the 24 h an unreadable room may
wait stands still while goal-watch is down (`keep_the_clock`)."""
import os
import time

import rigcore.common.roomerrors as _errors
import rigcore.audit.canvasapi as _canvasapi
import rigcore.audit.config as _config
import rigcore.audit.notices as _notices
import rigcore.audit.store as _store
import rigcore.audit.taskfacts as _taskfacts
import rigcore.audit.deps as _deps

CAUSE_WHY = _deps.CAUSE_WHY
_cause = _deps._cause
_editsig = _deps._editsig
_endfacts = _deps._endfacts
_hygiene = _deps._hygiene
_ladder = _deps._ladder
_parked = _deps._parked
_records = _deps._records
_rgit = _deps._rgit
_roomburn = _deps._roomburn


def work_not_secured(room, branch):
    """True while a finished room's tree may hold work the bridge has not yet committed (or when that cannot be
    told: the unknown is not "nothing there"). No time limit - a room deleted here is gone from the list."""
    if _records is None:
        return True
    try:
        row = _records.peek_goal(room["id"], _config.GOAL_DIR) or {}
        return _records.work_pending(row, branch=branch, ended_at=_taskfacts.records_epoch(room.get("updated_at")),
                                     grace=None)
    except Exception:                                              # noqa: BLE001
        return True


def goal_row(cid):
    """The room's goal record, {} when there is none or it cannot be read."""
    if _records is None:
        return {}
    try:
        return _records.peek_goal(cid, _config.GOAL_DIR) or {}
    except Exception:                                              # noqa: BLE001
        return {}


def watcher_up(now=None):
    """True while goal-watch's heartbeat is fresh. Missing counts as down: nothing can be said about what a room left."""
    try:
        return (time.time() if now is None else now) - os.path.getmtime(_config.WATCHER_HEARTBEAT) < _config.WATCHER_STALE_S
    except OSError:
        return False


def junk_test(project):
    """A callable on a repo-relative path: the hygiene module's own junk set (`rigcore.git.hygiene_junk_lines`, with the project's overrides read
    from its tree), or None when it cannot be built."""
    try:
        lines = _rgit.hygiene_junk_lines(project=project, root=os.path.join(_config.PROJECTS, project))
        return lambda path: _hygiene.path_is_junk(path, lines)
    except Exception:                                              # noqa: BLE001
        return None


def judge_room(cid, project, branch, ended_at, row=None, now=None):
    """`classify_end` of the finished room `cid` (its goal record `row`): what it left in `branch`, read from git, with the bridge's look at its
    tree as the gate (`records.work_pending`). `unknown` when the cause modules or the repository cannot be read."""
    row = goal_row(cid) if row is None else row
    if _cause is None or _records is None:
        return {"kind": "unknown", "why": "the cause rules did not import: %s" % CAUSE_WHY, "claim": "", "heads": []}
    now = time.time() if now is None else now
    try:
        pending = bool(_records.work_pending(row, branch=branch, ended_at=ended_at, grace=None))
        facts = _endfacts.gather_end_facts(os.path.join(_config.PROJECTS, project), branch, str(row.get("start_head") or ""), row, cid=cid,
                                 is_junk=junk_test(project), pending=pending, ended_at=ended_at or 0, now=now)
        return _cause.classify_end({}, row, facts)
    except Exception as error:                                     # noqa: BLE001 - unread is `unknown`, never `empty`
        return {"kind": "unknown", "why": "not read: %s" % str(error)[:120], "claim": "", "heads": []}


def park_owner(project, task, cid, branch, step, entry, rooms=(), quiet=False):
    """The owner's turn, with the reason and the file version it is tied to (an owner edit or a once-used `cleared_on` lifts it)."""
    why = ("%s: %s" % (step["why"], _cause.empty_reason(list(rooms)))) if step["park_kind"] == _cause.PARK_EMPTY and rooms else step["why"]
    if not _parked.park(_config.GOAL_DIR, project, task, step["park_kind"], why, cid, branch, sig=_editsig.version_tag(entry)):
        return                                                       # parked before by this room for this version: said once
    _notices.say("  %s/%s: parked for the owner (%s): %s" % (project, task, step["park_kind"], why[:160]))
    if quiet:
        return
    _notices.tell("*A task needs you.* `%s/%s`: %s. Edit the task file (or write `cleared_on:` with today's date) and the rig tries again."
         % (project, task, why[:300]), kind="room-outcome-audit:%s:%s" % (step["park_kind"], task))


def ledger_of(project, task, entry, lane, empties, now):
    """The inputs of `cause.decide` that the stores know: the empties of this version, the rooms opened for it and today, and whether the room ran on
    the top rung (`ladder.retry_lane` has no lane to retry on)."""
    return {"empties": len(empties), "version_rooms": int((entry or {}).get("rooms") or 0),
            "day_rooms": _roomburn.opened_since(_roomburn.read(_config.GOAL_DIR), project, task, now - 86400.0),
            "top_rung": not _ladder.retry_lane(lane, empties=len(empties)), "watcher_up": True, "caps_by_hold": _parked.caps_wait()}


def record_errors(mark, cid):
    """Put what went wrong along the whole room on its `mark` (`errors`: `roomerrors.compact`) and say it in one line. A room that met no error leaves no
    `errors`; one whose log could not be read leaves the mark as it was (unread is not "no errors")."""
    summary = _canvasapi.room_errors(cid)
    kept = _errors.compact(summary)
    if kept:
        mark["errors"] = kept
        _notices.say("  %s: %s%s" % (cid[:8], _errors.short(summary), " (more than the read cap)" if summary.get("truncated") else ""))
    return kept


def close_nothing_left(project, task, cid):
    """True when `task` is an improvement task (`generated_by: review-improvements`) whose room `cid` left no commit and said in its outcome that every item is
    already applied or not applicable: the task file is moved to `docs/TASKS/done/` with the items listed (`split.close_nothing_left`, one commit) and nothing is
    parked. An ordinary task's empty room is never read this way. False (the ordinary empty rule goes on) when the claim does not name every item or the file
    cannot be read or moved."""
    try:
        import rigcore.common.taskfile as taskfile
        import rigcore.review.improvements as improvements
        import rigcore.split as split
        root = os.path.join(_config.PROJECTS, project)
        text = taskfile.read_task(os.path.join(root, "docs", "TASKS", task + ".md"))[1]
        claim = str(goal_row(cid).get("outcome_note") or "")
        items = improvements.nothing_left(text, claim)
        if not items:
            return False
        sha, why = split.close_nothing_left(root, _config.PROJECTS, task, text, improvements.outcome_section(items, claim, time.strftime("%Y-%m-%d", time.gmtime())))
    except Exception as error:                                     # noqa: BLE001 - what cannot be read is the ordinary empty rule's
        _notices.say("  %s/%s: not closed as nothing left: %s" % (project, task, str(error)[:120]))
        return False
    _notices.say("  %s/%s: closed, nothing left to do (%s)" % (project, task, ("commit " + sha[:8]) if sha else "not closed: " + str(why)[:100]))
    return bool(sha)


def note_verdict(known, task, project, cid, lane, verdict, ended_at):
    """Write what `judge_room` found into the mark store. `committed` and `superseded` leave NO mark (the gate and the owner decide what comes
    next, not a pause) and drop an older one; `deferred` waits for the bridge's look; `empty` and `unknown` mark the task with the room that left
    them. An empty is also counted for this version of the task file (`editsig.note_empty`). Returns the kind."""
    told = known.setdefault("told", {})
    kind = verdict["kind"]
    if kind == "deferred":
        _notices.say("  %s: %s - not judged yet" % (cid[:8], verdict["why"]))
        return kind
    if kind in ("committed", "superseded"):
        gone = told.pop(task, None) is not None
        if _store.note_judged(known, task, cid, kind) or gone:
            _store.save(known)
        _notices.say("  %s: %s (%s) - no mark" % (cid[:8], kind, verdict["why"]))
        return kind
    if kind == "empty" and close_nothing_left(project, task, cid):
        told.pop(task, None)                                         # an improvement list the code already satisfies: done, not parked
        _store.note_judged(known, task, cid, "closed")
        _store.save(known)
        return "closed"
    _store.mark(told, task, cid, kind)
    told[task].update(why=verdict["why"][:200], claim=verdict["claim"][:200], ended=ended_at or 0, lane=lane or "")
    record_errors(told[task], cid)
    if kind == "empty" and _editsig is not None:
        row = goal_row(cid)
        root, branch = os.path.join(_config.PROJECTS, project), str(row.get("branch") or "")
        ahead = _endfacts.branch_ahead(root, branch)
        _editsig.observe(_config.GOAL_DIR, project, task, _editsig.file_sig(_config.PROJECTS, project, task))
        if not ahead:                    # a room that changed nothing on a branch WITH work is not an empty of the task: its gate decides (below)
            _editsig.note_empty(_config.GOAL_DIR, project, task, cid, verdict["claim"], lane=lane)
        entry = _editsig.read_sig_store(_config.GOAL_DIR, _editsig.SIGS_FILE).get(_editsig.sig_key(project, task)) or {}
        empties = _editsig.empties_of(entry)
        ledger = dict(ledger_of(project, task, entry, lane, empties, time.time()), branch_ahead=ahead or 0)
        step = _cause.decide_end(kind, _cause.gate_of(row, _endfacts.head_of(root, branch)), ledger, time.time())
        told[task]["next"] = step["action"]
        if step["action"] == _cause.OWNER and step["park_kind"]:
            park_owner(project, task, cid, str(goal_row(cid).get("branch") or ""), step, entry, empties)
    _store.note_judged(known, task, cid, kind, told[task].get("next", ""))
    _store.save(known)
    _notices.say("  %s: %s (%s)" % (cid[:8], kind, verdict["why"]))
    return kind


def revisit_marks(known, now=None):
    """The mark store is walked on every pass, not the newest 30 rooms. A mark whose task file is gone is dropped; an `unknown` mark is read again (its
    room may have been looked at since): one whose goal record is gone (nothing left to read) or whose room was handed over is DROPPED, one the owner
    answered by editing what the room is briefed with is dropped, and one dated `at: 0` (from before marks were dated) is dated now, once, so the 24 h
    an unreadable room may wait can end in an `unread` park."""
    now = time.time() if now is None else now
    told = known.setdefault("told", {})
    for task, value in list(told.items()):
        if not isinstance(value, dict):
            continue
        project = _taskfacts.find_project_for_task(task)
        if not project:
            if _taskfacts.project_tasks_listable():
                told.pop(task, None)                                     # no task file any more: it was closed
                (known.get("judged") or {}).pop(task, None)
                _store.save(known)
            continue
        if value.get("kind") != "unknown":
            continue
        cid = str(value.get("cid") or "")
        if not float(value.get("at") or 0):
            value["at"] = now
            _store.save(known)
        row = goal_row(cid)
        if not row or row.get("handed_over"):
            _store.drop_mark(known, task, "superseded", "its room has no goal record any more" if not row else "its room was handed over")
            continue
        entry = _editsig.observe(_config.GOAL_DIR, project, task, _editsig.file_sig(_config.PROJECTS, project, task), now) if _editsig else {}
        if float(entry.get("owner_edit_at") or 0) > float(value.get("at") or 0):
            _store.drop_mark(known, task, "wrote", "the task file was edited since")
            continue
        verdict = judge_room(cid, project, str(row.get("branch") or ""), float(value.get("ended") or value.get("at") or 0), row)
        if verdict["kind"] not in ("unknown", "deferred"):
            note_verdict(known, task, project, cid, str(value.get("lane") or ""), verdict, float(value.get("ended") or 0))
        elif verdict["kind"] == "unknown" and _cause is not None:
            step = _cause.decide_end("unknown", _cause.NO_GATE, {"watcher_up": True, "unknown_since": float(value.get("at") or 0),
                                                             "paused_s": float(value.get("paused_s") or 0)}, now)
            value["next"] = step["action"]
            if step["action"] == _cause.OWNER and step["park_kind"]:
                park_owner(project, task, cid, str(row.get("branch") or ""), step, entry)
            _store.save(known)


def keep_the_clock(known, now=None):
    """The 24 h an `unknown` mark may wait stands still while goal-watch is down (nothing can be read then): `known["paused"]["since"]` is when it
    stopped; when it runs again the pause is added to every unknown mark's `paused_s`. ONE rig notice when it stops, never one per task. Returns
    whether the watcher is up."""
    now = time.time() if now is None else now
    up = watcher_up(now)
    paused = known.get("paused") if isinstance(known.get("paused"), dict) else {}
    if not up and not paused:
        known["paused"] = {"since": now}
        _notices.tell("*goal-watch is not running.* Nobody is looking at what finished rooms left in their trees, so the rig cannot tell an empty room from "
             "one with work; the 24 h clock on unreadable rooms stands still until it runs again. This is one notice, not one per task.",
             kind="room-outcome-audit:watcher-down", severity="warning")
        _store.save(known)
    elif up and paused:
        stood = max(0.0, now - float(paused.get("since") or now))
        for value in (known.get("told") or {}).values():
            if isinstance(value, dict) and value.get("kind") == "unknown":
                value["paused_s"] = float(value.get("paused_s") or 0) + stood
        known.pop("paused", None)
        _store.save(known)
    return up


__all__ = ['goal_row', 'judge_room', 'junk_test', 'keep_the_clock', 'ledger_of', 'note_verdict', 'park_owner', 'record_errors', 'revisit_marks', 'watcher_up', 'work_not_secured']
