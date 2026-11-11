"""`rigcore.panel.roomstops` - stopping and releasing rooms: interrupt, stop before the tree is removed, release of a stuck room, the
operator's own mark, and the out-of-steps watch that tells the owner a room ran out of steps.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). The watch loop is started by
review-server's own `main`; its globals are reached lazily through `_legacy_panel`, inside a function body."""

import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

import rigcore.common.filestore as _fs
import rigcore.common.loadgov as _loadgov
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.scrub as _scrub
import rigcore.common.treekeep as _treekeep
import rigcore.panel.dash_rooms as _dash_rooms
import rigcore.panel.roomsweeps as _roomsweeps
import rigcore.panel.stores as _stores
from rigcore import _legacy_panel


# What the owner needs to see first.  A broken room goes to the top of the list, not to the bottom of it
# and not into a fold: the whole risk in answering a "too many rooms" complaint is that a failure gets
# quietly tidied away, and this ordering is the guard against that.
# rig-panel-confirm: `confirm` sits right under `failed` - a room waiting on a decision is spending
# money and making no progress until the operator answers, which is more urgent than the audit's own
# `stranded`/`retrying` readings of a room's *history* just below it.
VERDICT_ORDER = {"failed": 0, "confirm": 1, "stranded": 2, "retrying": 3, "alive": 4, "paused": 5,
                 "mergeable": 6, "done": 7, "merged": 8, "finished": 9}
# a-room-that-runs-out-of-steps-can-be-given-more. `OUTOFSTEPS_TOLD` is set below, once STATE_DIR
# itself is (that name is defined further down in this file - see the STATE_DIR edit below); these two
# do not depend on it and are safe at module load.
RIG_NOTIFY_BIN = os.environ.get("RIG_NOTIFY", "/usr/local/bin/rig-notify")
OUTOFSTEPS_SWEEP_EVERY = float(os.environ.get("OUTOFSTEPS_SWEEP_EVERY", "300"))
AUTOMATIC_AGENTS = ("free-llm/", "rig-autodispatch")      # the User-Agent of the rig's own timers (lane-follow, the audit, the dispatcher)


def _is_automatic(caller):
    """True when the request came from one of the rig's own timers, not from a person or their tools."""
    return str((caller or {}).get("ua") or "").startswith(AUTOMATIC_AGENTS)


def _stopped_refusal(cid, caller):
    """The error to answer a rig timer that asks to run a room the operator stopped, else "". The timers check the mark themselves;
    this is the one place that holds when one of them forgets."""
    if not _is_automatic(caller) or _legacy_panel._rigcore_records is None:
        return ""
    try:
        held = _legacy_panel._rigcore_records.peek_goal(cid, _legacy_panel.SNAP_DIR) or {}
    except Exception:                                              # noqa: BLE001
        return ""
    return "the operator stopped this room - nothing automatic runs it" if _places.operator_stopped(held) else ""


def governor_refusal(cid, caller):
    """The error to answer a rig timer other than the load governor that asks to run a room the governor paused, else "": the governor brings
    its rooms back one at a time when the pressure falls, and a timer that resumed one meanwhile would undo it (`common.loadgov`)."""
    if not _is_automatic(caller) or str((caller or {}).get("ua") or "").startswith(_loadgov.AGENT) or not _loadgov.governor_holds_room(cid):
        return ""
    return "the load governor paused this room under host pressure - it resumes it when the pressure falls"


def pause_between_steps(cid, by, why, timeout=60):
    """`POST /pause` on a room, its record written first (`records.mark_pause`: who and why). The room stops when its current step ends, not
    in the middle of one (the panel's `stop` interrupts and is a person's). Returns the HTTP status."""
    if _legacy_panel._rigcore_records is not None:
        _legacy_panel._rigcore_records.mark_pause(cid, by, why, snap_dir=_legacy_panel.SNAP_DIR)
    request = urllib.request.Request(_legacy_panel.CANVAS + "/api/conversations/%s/pause" % cid,
                                     data=b"{}", method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status


def interrupt_room(cid, timeout=120):
    """`POST /interrupt` on a room: the one stop the panel's `stop` action and every stop-before-remove use. Not `/pause`, which waits
    for the current model call to return, so the room reads as still running long after. Returns the HTTP status."""
    request = urllib.request.Request(_legacy_panel.CANVAS + "/api/conversations/%s/interrupt" % cid,
                                     data=b"{}", method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status


def stop_room_before_removal(cid, wait_s=10.0, children=True, who=""):
    """Stop room `cid` and wait until the canvas no longer shows it running, BEFORE its tree is removed or the conversation deleted
    (2026-10-14: a merged room's tree went under a live conversation; every hook failed to start and it wrote the canonical tree).
    True when it is stopped or the canvas does not know it; a room that will not stop in `wait_s` is False. Never raises.
    Its child rooms (`child_room_ids`: reviewers, resolvers, rooms working inside its tree) are stopped first, the same way, and one
    that will not stop makes the answer False (2026-10-14: an abandoned room's reviewer ran on in the canonical tree).

    rig-room-2026-10-19: `who` names the remover; a room the canvas still knows is written to the actions log as one `tree-removal:` line
    (what it was doing when its tree was taken) BEFORE the stop, and a caller that gets False KEEPS the tree."""
    cid = str(cid or "")
    if len(cid) < 8:
        return True
    if children:
        every = all([stop_room_before_removal(child, wait_s, children=False, who=who) for child in _legacy_panel.child_room_ids(cid)])
        return stop_room_before_removal(cid, wait_s, children=False, who=who) and every
    try:
        seen = str(_legacy_panel.canvas("/api/conversations/%s" % cid, timeout=20).get("execution_status") or "")
        _legacy_panel.note_action(_treekeep.PREFIX, cid, _treekeep.removal_text(who or "the panel", cid, seen, "its worktree", "stopped first, then removed"))
    except Exception:                                              # noqa: BLE001 - a room the canvas does not know has no tree it references
        pass
    try:
        interrupt_room(cid, timeout=60)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return True
    except Exception:                                              # noqa: BLE001 - the status read below says whether it stopped
        pass
    deadline = time.time() + wait_s
    while True:
        try:
            seen = str(_legacy_panel.canvas("/api/conversations/%s" % cid, timeout=20).get("execution_status") or "").lower()
        except urllib.error.HTTPError as error:
            return error.code == 404
        except Exception:                                          # noqa: BLE001
            return False
        if seen not in _places.LANE_STATES:
            return True
        if time.time() >= deadline:
            return False
        time.sleep(1.0)


def _room_of_tree(path):
    """The conversation id a room's tree path belongs to (`<root>/.worktrees/<id>/<leaf>`), else ""."""
    marker = "/.worktrees/"
    text = str(path or "")
    if marker not in text:
        return ""
    first = text.split(marker, 1)[1].split("/", 1)[0]
    return "" if first.startswith("_") else first


def _recommended_of(cid):
    """The id of the attempt `pick_recommended_attempt` names for `cid`'s task (`roomadmission.recommended_of_tasks`: the card the owner sees),
    "" for a task with one attempt. Raises when the ranking cannot be read - the caller then parks no sibling."""
    import rigcore.panel.roomadmission as _roomadmission      # roomadmission imports this module: reached at call time
    held = _legacy_panel._rigcore_records.peek_goal(cid, _legacy_panel.SNAP_DIR) or {}
    task = str(held.get("task") or "")
    return str(_roomadmission.recommended_of_tasks({task}).get(task) or "") if task else ""


def _operator_mark(cid, how, caller=None):
    """Record that the operator stopped or abandoned a room, in the goal records the bridge reads (`rigcore.records`), so that
    nothing automatic wakes it or its older attempt again: `stop` marks `cid`; `abandon` (the OWNER's own click only) marks the task's other
    rooms that are not working and the reviewers of `cid`, never the room that holds the task (an open card, a step in flight, the
    recommended attempt: `records.park_siblings`); `end` (a sweep, `requeue`: anything but the owner's abandon) marks the reviewers of `cid` only,
    so ending one room never takes the place of another; `run` and `continue` (the operator's own resume) lift `cid`'s mark. Never raises: the
    action itself must not fail for a missing record."""
    if _legacy_panel._rigcore_records is None:
        return []
    try:
        if how == "stop":
            return ["stop"] if _legacy_panel._rigcore_records.mark_operator_stop(cid, "panel stop", snap_dir=_legacy_panel.SNAP_DIR) else []
        if how == "resume":
            if _is_automatic(caller):
                return []                                          # a timer's run is not the operator's word
            return ["lifted"] if _legacy_panel._rigcore_records.clear_operator_stop(cid, snap_dir=_legacy_panel.SNAP_DIR) else []

        def live(other):
            try:
                state = (_legacy_panel.canvas("/api/conversations/%s" % other, timeout=30) or {}).get("execution_status") or ""
            except Exception:                                      # noqa: BLE001 - unreadable: treated as working, left alone
                return True
            return state in ("running", "waiting_for_confirmation")
        keep = None
        if how == "abandon":
            try:
                recommended = _recommended_of(cid).replace("-", "")
            except Exception:                                      # noqa: BLE001 - the holder is unknown: no sibling is parked
                return _legacy_panel._rigcore_records.park_siblings(cid, is_live=live, snap_dir=_legacy_panel.SNAP_DIR, same_task=False)
            keep = lambda other: bool(recommended) and str(other).replace("-", "") == recommended
        return _legacy_panel._rigcore_records.park_siblings(cid, is_live=live, snap_dir=_legacy_panel.SNAP_DIR, same_task=how == "abandon", keeps=keep)
    except Exception:                                              # noqa: BLE001
        return []


def _live_status(cid):
    """The canvas's `execution_status` of room `cid` NOW: `None` for a clean 404 (no conversation references its tree), "" when the canvas gave
    nothing usable (never read as gone: `treekeep.keep_why` keeps the tree)."""
    try:
        return str(_legacy_panel.canvas("/api/conversations/%s" % cid, timeout=20).get("execution_status") or "")
    except urllib.error.HTTPError as error:
        return None if error.code == 404 else ""
    except Exception:                                              # noqa: BLE001
        return ""


def _release_stuck_room(cid, caller=None, park=False):
    """DELETE a room and revoke its key/profile - the same cleanup the plain 'delete' action already
    does, reused by 'requeue' and 'abandon' alike: rig-autodispatch's TROUBLED_STATES check reads the
    live `/api/dash/rooms` list, so a deleted room is simply gone from it on the scheduler's very next
    pass and the project is free, whether or not the branch survives the call.

    The reviewers of this room are marked `operator_stopped` first, while the record still names the task. With `park` - the OWNER's own
    abandon click, nothing else (`abandon` passes `not _is_automatic(caller)`; `requeue` and every sweep leave it off) - so are the task's
    other rooms that are not working (an older, finished attempt with a fix round still queued), except the one that holds the task: a
    released room frees exactly what those were waiting for (2026-10-13: 357e08fd was resumed within a minute of c574456b's release).
    A mark releases the room's place (`places.task_moved_on`), so a sweep that ended one stale room must not take another's
    (2026-10-22: an approved older attempt waiting for its merge lost its place that way).

    rig-room-2026-10-19: a rig timer (`_is_automatic`) never removes a room the canvas says is running NOW, whatever list it chose the room
    from - a person's own click may (the room is stopped first, and the answer says so).
    """
    if _is_automatic(caller):
        kept = _treekeep.keep_why(_live_status(cid), "", _places.LANE_STATES)
        if kept:
            raise RuntimeError("kept: %s - nothing automatic removes it" % kept)
    stop_room_before_removal(cid, who="panel-abandon (a rig timer)" if _is_automatic(caller) else "panel-abandon")          # the room and its child rooms (reviewers, resolvers) stop BEFORE it goes; then the reviewers read as not working and are marked
    parked = _operator_mark(cid, "abandon" if park else "end")
    if parked:
        _legacy_panel.note_action("room release: siblings left alone", cid, ", ".join(parked), caller=caller)
    request = urllib.request.Request(_legacy_panel.CANVAS + "/api/conversations/%s" % cid, method="DELETE")
    with urllib.request.urlopen(request, timeout=120) as response:
        _legacy_panel.note_action("room release", cid, response.status, caller=caller)
    gone, why = [], ""
    if _legacy_panel.room_keys is not None:
        try:
            gone = _legacy_panel.room_keys.revoke(cid)
        except Exception as error:                                 # noqa: BLE001
            why = str(error)[:160]
    _legacy_panel.note_action("room key revoked" if gone else "room key not revoked", cid[:8],
               gone or why or "none found", caller=caller)
    _roomsweeps.sweep_room_profiles("room release %s" % cid[:8])
    return gone, why


def _outofsteps_card_path(cid):
    return os.path.join(_legacy_panel.SNAP_DIR, "cards", "%s.json" % cid)


def _outofsteps_card_write(cid, update):
    """Merge `update` into this room's card record - creating it, when a MaxIterationsReached room never
    got one at all (its ending is `error`, not the outcome-tool call `send_card()` waits for), so the
    page's existing card box (its rendering is unchanged) shows the same way forward the row already
    offers."""
    # the bridge's own card writer takes this one directory lock (`records.card_update`): two writers, one lock
    _fs.update_json(_outofsteps_card_path(cid), lambda store: store.update(update), default={}, mode=0o644, keep=False,
                    lock_on=os.path.join(_legacy_panel.SNAP_DIR, "cards", "_cards"), ensure_ascii=False, indent=1)


def _outofsteps_write_card(cid, row):
    """The fields `loadCard()` needs (`card`, `facts`, `actions`) - added once. A file that already
    exists for this cid with unrelated keys (a topic binding, say - measured live on af4b7d15: a card
    file existed with only `topic` in it, no `card`/`actions`, and a file-exists guard skipped writing
    them forever, so the card box kept saying "no card yet" even after the row's own buttons worked) is
    merged into, not replaced, and any existing notes are kept rather than dropped.
    """
    store = _stores.card(cid)
    if isinstance(store.get("card"), dict) and "actions" in store:
        return                                                      # already has what loadCard() needs
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    notes = list(store.get("notes") or [])
    notes.append({"at": now, "sent": False,
                 "text": "Кімната зупинилась - вичерпала ліміт кроків. Обери дію нижче."})
    _outofsteps_card_write(cid, {
        "card": {"kind": "maxiter", "sent": False, "at": now, "state": "open"},
        "facts": {"branch": row.get("branch") or "",
                 "projects": [row.get("project")] if row.get("project") else [],
                 "title": row.get("task") or "",
                 "run": "%s (%s), %d calls, %d events" % (row.get("fail_code") or "?",
                                                          row.get("fail_detail") or "?",
                                                          row.get("calls") or 0, row.get("events") or 0)},
        "actions": ["continue", "requeue", "abandon"],
        "notes": notes[-20:],
    })


def requeue_lifts_park(cid, caller=None):
    """A requeue sends the room's task back to the queue: the park on that task is closed (`parked.close_park`, why `requeued`), else the task it
    asked to be tried again stays held and its card stays on the owner's page (2026-11-11: vbb-ux-locked s5-s3, requeued 11-10, still a "gave up" card).
    Read before the room goes (its record names the task). The sentence of what was done, "" when nothing was parked."""
    if _legacy_panel._rigcore_records is None:
        return ""
    try:
        row = _legacy_panel._rigcore_records.peek_goal(cid, _legacy_panel.SNAP_DIR) or {}
        project = str((_legacy_panel._rigcore_records.row_projects(row) or [row.get("project") or ""])[0])
        task = str(row.get("task") or "")
        if not (project and task):
            return ""
        if not _parked.close_park(_legacy_panel.SNAP_DIR, project, task, "%s: room %s requeued by %s" % (_parked.OVER_REQUEUED, str(cid)[:8],
                                                                                                         caller or "the panel")):
            return ""
    except Exception as error:                                     # noqa: BLE001 - the requeue itself goes on
        return "park not lifted: %s" % str(error)[:120]
    _legacy_panel.note_action("requeue lifts the park", "%s/%s" % (project, task), str(cid)[:8], caller=caller)
    return "the task's park was lifted"


def _outofsteps_mark(cid, what, steps=None):
    """Append one note to this room's card recording what the owner just did about it."""
    notes = _stores.card(cid).get("notes") or []
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    notes = list(notes) + [{"at": now, "sent": False, "text": str(what)}]
    update = {"outofsteps_action": str(what), "outofsteps_action_at": now, "notes": notes[-20:]}
    if steps is not None:
        update["outofsteps_steps"] = steps
    _outofsteps_card_write(cid, update)


def _outofsteps_told():
    return _fs.read_json(_legacy_panel.OUTOFSTEPS_TOLD, {}, dict)


def _outofsteps_told_save(data):
    _fs.write_json(_legacy_panel.OUTOFSTEPS_TOLD, data, ensure_ascii=False, indent=1)


def rig_notify_rooms(text, room=""):
    """One notice through rig-notify, category `rooms` - the same channel room-outcome-audit and
    rig-autodispatch already use, so quiet hours and the Telegram mirror switch apply the same way. `room`: the
    notice is about that room, so rig-notify says it in the room's task topic (one door for Telegram, stage 3)."""
    try:
        done = subprocess.run([RIG_NOTIFY_BIN, "--category", "rooms", "--source", "review-server"]
                              + (["--room", room] if room else []) + ["--quiet", text],
                              capture_output=True, text=True, timeout=60)
        return done.returncode == 0
    except Exception as error:                                     # noqa: BLE001
        print("out-of-steps: rig-notify failed: %s" % str(error)[:120], flush=True)
        return False


def outofsteps_watch_once():
    """Give every MaxIterationsReached room a card if it has none, and notice each such room once."""
    try:
        rows = (_dash_rooms.dash_rooms() or {}).get("rows") or []
    except Exception as error:                                     # noqa: BLE001
        print("out-of-steps watch: rooms unreadable (%s)" % str(error)[:120], flush=True)
        return 0
    told = _outofsteps_told()
    changed, acted = False, 0
    for row in rows:
        if not _scrub.hit_step_limit(row.get("fail_code")):
            continue
        cid = str(row.get("cid") or "")
        if not cid:
            continue
        try:
            _outofsteps_write_card(cid, row)
        except Exception as error:                                 # noqa: BLE001
            print("out-of-steps: card for %s not written: %s" % (cid[:8], str(error)[:100]), flush=True)
        if cid in told:
            continue
        text = ("%s (%s) stopped out of steps (%s, %d calls, %d events). In the panel: continue, "
                "back to the queue, or delete." % (row.get("task") or cid[:8], row.get("project") or "-",
                row.get("fail_detail") or "?", row.get("calls") or 0, row.get("events") or 0))
        if rig_notify_rooms(text, room=cid):
            told[cid] = time.time()
            changed, acted = True, acted + 1
    if changed:
        _outofsteps_told_save(told)
    return acted


def outofsteps_watch_loop():
    """Daemon thread, started from __main__ - see profile_sweep_loop for the same shape."""
    while True:
        try:
            outofsteps_watch_once()
        except Exception as error:                                 # noqa: BLE001
            print("out-of-steps watch: %s" % str(error)[:160], flush=True)
        time.sleep(OUTOFSTEPS_SWEEP_EVERY)


__all__ = ['requeue_lifts_park', 'AUTOMATIC_AGENTS', 'governor_refusal', 'pause_between_steps', 'OUTOFSTEPS_SWEEP_EVERY', 'RIG_NOTIFY_BIN', 'VERDICT_ORDER', '_is_automatic', '_operator_mark', '_outofsteps_card_path', '_outofsteps_card_write', '_outofsteps_mark', '_outofsteps_told', '_outofsteps_told_save', '_outofsteps_write_card', '_release_stuck_room', '_room_of_tree', '_stopped_refusal', 'interrupt_room', 'outofsteps_watch_loop', 'outofsteps_watch_once', 'rig_notify_rooms', 'stop_room_before_removal']
