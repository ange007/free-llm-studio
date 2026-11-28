"""`rigcore.panel.routes_room` - the POST route of a room's actions (run, pause, stop, delete, message, continue, requeue, abandon, review, admit), moved out of the review-server's `do_POST` unchanged (see `rigcore.panel.routes`)."""
import time
import urllib.error

from rigcore import _legacy_panel as panel
from rigcore import canvas as _canvas
import rigcore.common.agentwork as _agentwork_guard
import rigcore.panel.routes as routes


@routes.post_route("/api/dash/room")
def post_room(ctx, data, caller):
    """POST /api/dash/room."""
    action = str(data.get("action") or "")
    cid = str(data.get("cid") or "")
    if len(cid) < 8:
        return ctx._json({"ok": False, "error": "which room?"}, 400)
    # The page hides an impossible action; a stale page must not be able to send it anyway.
    gone = False
    try:
        # the whole record, not just the status: its `tags` carry the task name, which
        # clear_audit_mark() needs and which would otherwise cost a second call
        info = panel.canvas("/api/conversations/%s" % cid, timeout=30)
        status = info.get("execution_status") or ""
    except urllib.error.HTTPError as error:
        info, status = {}, ""
        gone = error.code == 404
    except Exception:                                      # noqa: BLE001
        info, status = {}, ""
    tags = info.get("tags") or {}
    already = panel._ownerstarts.noop_answer(data, status, panel.ROOM_BUSY)     # a queued start whose room resumed while it waited: done, not refused
    if already:
        return ctx._json(*already)
    held = panel.working_refusal("/api/dash/room", action, str(tags.get("project") or ""), str(tags.get("task") or ""), cid)
    if held:
        return ctx._json(*held)
    # rig-panel-2026-09-28-a-note-sent-to-a-superseded-attempt-says-ok-and-goes-nowhere:
    # `requeue` on a gone conversation used to answer HTTP 400 from deep inside
    # `_release_stuck_room()`'s own canvas call, and `run`/`stop`/`continue` would each try
    # their own canvas call below and fail the same opaque way - never naming the task's own
    # later attempt, which is what the owner actually needed to act on instead.
    if gone and action in ("run", "stop", "continue", "requeue", "message"):
        latest = panel._latest_open_attempt_cid(cid)
        if latest:
            return ctx._json({"ok": False, "error":
                               "this room's own conversation is gone - the task's own later "
                               "attempt is %s; act there instead" % latest[:8]}, 409)
        return ctx._json({"ok": False, "error": "this room's own conversation is gone"}, 409)
    if action in ("run", "continue", "message"):
        stopped = panel._stopped_refusal(cid, caller)
        if stopped:
            return ctx._json({"ok": False, "error": stopped, "code": "operator_stopped"}, 409)
        governed = panel.governor_refusal(cid, caller)       # a room the load governor paused is brought back by the governor (or a person)
        if governed:
            return ctx._json({"ok": False, "error": governed, "code": "load_governor"}, 409)
    if action in ("run", "continue", "message", "admit") and status not in panel.ROOM_BUSY and not (
            action == "run" and status not in ("error", "stuck", "idle", "paused", "")):
        # A resume is a start: lanes and places, the same gate as a dispatch. `admit` only asks.
        refusal = panel.admit_existing_room(cid, info, caller)
        if refusal:
            return ctx._json({"ok": False, "error": refusal["error"], "code": refusal["code"]}, 409)
    call = _RoomCall(ctx, data, caller, cid, action, info, status, tags)
    if action == "admit":
        return _ACTIONS["admit"](call)
    if action in ("run", "continue", "message"):
        rekey = panel.rekey_before_resume(cid, info)
        if rekey:
            panel.note_action("room rekey", cid, rekey, caller=caller)
            return ctx._json({"ok": False, "error": rekey, "code": "key"}, 409)
    held = panel.lane_pause() if action == "run" else {}
    if held:
        left = int((int(held["until"]) - time.time()) // 60)
        return ctx._json({"ok": False, "error":
                           "the gateway has no lane that answers - the allowance resets in "
                           "%d min, and it resumes by itself then" % left}, 409)
    if action == "run" and status not in ("error", "stuck", "idle", "paused", ""):
        return ctx._json({"ok": False, "error": "a room in state '%s' is not resumed" % status}, 409)
    if action == "stop" and status not in ("running", "idle"):
        return ctx._json({"ok": False, "error": "a room in state '%s' is not running" % status},
                          409)
    if action == "delete" and status in ("running", "waiting_for_confirmation"):
        # rig-panel-confirm: a room paused on a decision has the same in-flight step a
        # running one does - deleting it under it is the same loss, just one click later.
        return ctx._json({"ok": False, "error": "it is running - the step in flight would be lost"},
                          409)
    handler = _ACTIONS.get(action)
    if handler:
        return handler(call)
    return ctx._json({"ok": False,
                       "error": "action must be run, stop, delete, review, continue, "
                                "requeue, abandon or admit"}, 400)  # a-room-that-runs-out-of-steps-can-be-given-more


def _act_run(room):
    """The `run` action of a room."""
    ctx, caller, cid, info, tags = room.ctx, room.caller, room.cid, room.info, room.tags
    try:
        with _agentwork_guard.project_execution([tags.get("project")]):
            response_status = _canvas.status_or_raise(_canvas.request("post", "/conversations/%s/run" % cid, timeout=180, body={}))
            panel._ADMIT_GRANTS[cid] = time.time() + panel.ADMIT_GRANT_S
            panel.note_action("room run", cid, response_status, caller=caller)
            panel._operator_mark(cid, "resume", caller)
            # A person resuming the room answers the "needs a person" the audit was asking
            # for, so the mark stops standing. If this run also ends empty the audit marks
            # it again on its own pass - see clear_audit_mark().
            cleared = panel.clear_audit_mark(
                cid, str((info.get("tags") or {}).get("task") or ""))
            if cleared:
                panel.note_action("room run: audit mark cleared", cid,
                            ", ".join(cleared), caller=caller)
            panel._CACHE.pop("dash_rooms", None)
            panel._CACHE.pop("tasks", None)
            return ctx._json({"ok": True, "status": response_status,
                               "cleared": cleared})
    except Exception as error:                             # noqa: BLE001
        panel.note_action("room run", cid, error, caller=caller)
        return ctx._json({"ok": False, "error": str(error)[:200]})


def _act_pause(room):
    """The `pause` action of a room."""
    ctx, data, caller, cid, status = room.ctx, room.data, room.caller, room.cid, room.status
    # Between steps, with its record (`pause_between_steps`): the load governor's lever (rigcore.common.loadgov). Not a person's
    # stop: no operator mark, so the rig's own paths may bring it back.
    if status != "running":
        return ctx._json({"ok": False, "error": "a room in state '%s' is not running" % status}, 409)
    agent = str((caller or {}).get("ua") or "")
    by = agent.split("/", 1)[1].split()[0] if panel._is_automatic(caller) and "/" in agent else "panel pause"
    why = " ".join(str(data.get("why") or "").split())[:200] or "paused between steps"
    try:
        status_code = panel.pause_between_steps(cid, by, why)
        panel.note_action("room pause", cid, "%s by %s: %s" % (status_code, by, why), caller=caller)
        panel._CACHE.pop("dash_rooms", None)
        panel._CACHE.pop("tasks", None)
        return ctx._json({"ok": True, "status": status_code})
    except Exception as error:                             # noqa: BLE001
        panel.note_action("room pause", cid, error, caller=caller)
        return ctx._json({"ok": False, "error": str(error)[:200]})


def _act_stop(room):
    """The `stop` action of a room."""
    ctx, caller, cid = room.ctx, room.caller, room.cid
    # Not `/pause`: that one waits for the current model call to return, so the room reads
    # as still running long after the click. `/interrupt` cancels it and the room is paused.
    try:
        status_code = panel.interrupt_room(cid)
        panel.note_action("room stop", cid, status_code, caller=caller)
        panel._operator_mark(cid, "stop")             # nothing automatic wakes it until the operator runs it
        for child in panel.child_room_ids(cid):       # its reviewers and resolvers stop with it, and are marked the same way
            panel.stop_room_before_removal(child, children=False)
            panel._operator_mark(child, "stop")
        panel._CACHE.pop("dash_rooms", None)
        panel._CACHE.pop("tasks", None)
        panel._nudge.schedule_pass("room stopped")                 # a lane is free: the dispatcher need not wait for its timer
        return ctx._json({"ok": True, "status": status_code})
    except Exception as error:                             # noqa: BLE001
        panel.note_action("room stop", cid, error, caller=caller)
        return ctx._json({"ok": False, "error": str(error)[:200]})


def _act_delete(room):
    """The `delete` action of a room."""
    ctx, data, caller, cid = room.ctx, room.data, room.caller, room.cid
    import rigcore.panel.agentwork as _agentwork_results
    _deletion_lease = _agentwork_results.deletion_guard(cid, data.get("agent_result_sha256"))
    try:
        _deletion_lease.__enter__()
    except Exception as error:
        return ctx._json({"ok": False, "error": str(error)[:200]}, 409)
    try:
        panel.stop_room_before_removal(cid, who="panel-delete")
        _agentwork_results.before_delete(cid, data.get("agent_result_sha256"), tags=room.tags)
        response_status = _canvas.status_or_raise(_canvas.request("delete", "/conversations/%s" % cid, timeout=120))
        # `why`: a rig timer's reason (`room-superseded-close`: `room-gc saved: ...`, names only) - the one quiet line per deleted room
        # the daily summary counts (`rig-health-daily`, `why=room-gc`)
        said = str(data.get("why") or "").replace("\n", " ")[:160] if panel._is_automatic(caller) else ""
        panel.note_action("room delete", cid, "%s%s" % (response_status, " why=" + said if said else ""), caller=caller)
        # The room's key does not outlive the room. Revoked after the delete
        # succeeded, so a failed delete leaves a working room with a working key
        # rather than a working room that can no longer speak.
        gone, why = [], ""
        if panel.room_keys is not None:
            try:
                gone = panel.room_keys.revoke(cid)
            except Exception as error:             # noqa: BLE001
                why = str(error)[:160]
        panel.note_action("room key revoked" if gone else "room key not revoked",
                    cid[:8], gone or why or "none found", caller=caller)
        # And the profile that held that key, if `revoke` did not already take it.
        # The sweep re-reads the live conversation list first, so this cannot
        # remove a profile belonging to a room that survived the delete.
        panel.sweep_room_profiles("room delete %s" % cid[:8])
        panel._CACHE.pop("dash_rooms", None)
        panel._CACHE.pop("tasks", None)
        panel._nudge.schedule_pass("room deleted")
        return ctx._json({"ok": True, "status": response_status,
                           "revoked": gone, "revoke_error": why})
    except Exception as error:                             # noqa: BLE001
        panel.note_action("room delete", cid, error, caller=caller)
        return ctx._json({"ok": False, "error": str(error)[:200]})
    finally:
        _deletion_lease.__exit__(None, None, None)


# a-room-that-runs-out-of-steps-can-be-given-more: MaxIterationsReached is its own ending -
# measured, raising max_iterations on an existing conversation is not possible through this
# API (POST with the same id always takes conversation_service's "existing record" branch,
# which never reaches the resume path where a fresh max_iterations would apply; PATCH takes
# only title/tags; fork carries no max_iterations field either). What room-outcome-audit
# already measured still holds: `/run` takes no body and resets the per-run count to a fresh
# `max_iterations` every time, so "continue" sends a message and relies on that, honestly.
def _act_message(room):
    """The `message` action of a room."""
    ctx, data, cid, tags = room.ctx, room.data, room.cid, room.tags
    message = data.get("message")
    if not isinstance(message, str) or not message.strip() or len(message.strip()) > 16000:
        return ctx._json({"ok": False, "error": "message must contain 1-16000 characters"}, 400)
    try:
        from rigcore import canvas as _message_canvas
        import rigcore.common.holds as _message_holds
        with _agentwork_guard.project_execution([tags.get("project")]):
            if _message_holds.active(panel.SNAP_DIR, tags.get("project"), tags.get("task") or "*"):
                return ctx._json({"ok": False, "error": "project/task is held"}, 409)
            response = _message_canvas.send_message(cid, message.strip())
            panel._ADMIT_GRANTS[cid] = time.time() + panel.ADMIT_GRANT_S
        return ctx._json({"ok": True, "accepted": True, "execution_requested": True,
                           "execution_confirmed": False, "response": response})
    except Exception as error:
        return ctx._json({"ok": False, "error": str(error)[:200], "acceptance": "unknown"}, 409)


def _act_continue(room):
    """The `continue` action of a room."""
    ctx, data, caller, cid, info, status, tags = room.ctx, room.data, room.caller, room.cid, room.info, room.status, room.tags
    if status in panel.ROOM_BUSY:        # a finished room is continued too: it is the owner's "go on" for a task given up
        return ctx._json({"ok": False, "error":
                           "a room in state '%s' is not continued" % status}, 409)
    try:
        steps = max(1, min(2000, int(data.get("steps") or 150)))
    except (TypeError, ValueError):
        steps = 150
    message = (
        "You stopped earlier after reaching this run's step limit. Continue exactly where "
        "you left off: re-orient with a quick look at your prior work and the task file, "
        "then keep going until the task is actually done. The owner asked for about %d more "
        "steps; this run gets its own fresh step budget regardless of that number, since "
        "there is no way to raise the ceiling on an existing conversation - use the budget "
        "efficiently." % steps)
    try:
        body = {"role": "user",
                "content": [{"type": "text", "text": message}],
                "run": True}
        with _agentwork_guard.project_execution([tags.get("project")]):
            response_status = _canvas.status_or_raise(_canvas.request("post", "/conversations/%s/events" % cid, timeout=180, body=body))
            panel._ADMIT_GRANTS[cid] = time.time() + panel.ADMIT_GRANT_S
            panel.note_action("room continue", cid, "%s steps=%d" % (response_status, steps),
                       caller=caller)
            panel._operator_mark(cid, "resume", caller)
            cleared = panel.clear_audit_mark(cid, str((info.get("tags") or {}).get("task") or ""))
            panel._outofsteps_mark(cid, "continue requested (+%d steps)" % steps, steps=steps)
            panel._CACHE.pop("dash_rooms", None)
            panel._CACHE.pop("tasks", None)
            return ctx._json({"ok": True, "status": response_status, "steps": steps,
                               "cleared": cleared})
    except Exception as error:                             # noqa: BLE001
        panel.note_action("room continue", cid, error, caller=caller)
        return ctx._json({"ok": False, "error": str(error)[:200]})


def _act_requeue(room):
    """The `requeue` action of a room."""
    ctx, caller, cid = room.ctx, room.caller, room.cid
    try:
        panel.requeue_lifts_park(cid, caller=caller)                       # before the room goes: its record names the task
        gone, why = panel._release_stuck_room(cid, caller=caller)
        panel._outofsteps_mark(cid, "requeued - room removed, branch kept")
        panel._CACHE.pop("dash_rooms", None)
        panel._CACHE.pop("tasks", None)
        panel._nudge.schedule_pass("room requeued")
        return ctx._json({"ok": True, "revoked": gone, "revoke_error": why})
    except Exception as error:                             # noqa: BLE001
        panel.note_action("room requeue", cid, error, caller=caller)
        return ctx._json({"ok": False, "error": str(error)[:200]})


def _act_abandon(room):
    """The `abandon` action of a room."""
    ctx, caller, cid = room.ctx, room.caller, room.cid
    try:
        # only a person's own click parks the task's other attempts; a sweep (`room-superseded-close`) ends this room alone
        gone, why = panel._release_stuck_room(cid, caller=caller, park=not panel._is_automatic(caller))
        if panel._rigcore_records is not None:               # nothing is queued or started for it any more (`records.mark_abandoned`)
            panel._rigcore_records.mark_abandoned(cid, snap_dir=panel.SNAP_DIR, review_dir=panel.REVIEW_DIR)
        panel._outofsteps_mark(cid, "abandoned - room removed, branch left as is")
        panel._CACHE.pop("dash_rooms", None)
        panel._CACHE.pop("tasks", None)
        panel._nudge.schedule_pass("room abandoned")
        return ctx._json({"ok": True, "revoked": gone, "revoke_error": why})
    except Exception as error:                             # noqa: BLE001
        panel.note_action("room abandon", cid, error, caller=caller)
        return ctx._json({"ok": False, "error": str(error)[:200]})


def _act_review(room):
    """The `review` action of a room."""
    ctx, caller, cid = room.ctx, room.caller, room.cid
    # rig-panel-34 (c): ask for the independent reviewer rig-canvas-25 built. It lives in
    # `bridge.py` (`start_reviewer`) and its only trigger so far was the `revsub:` button
    # on a Telegram keyboard, which a panel-dispatched room - with no topic behind it -
    # can never reach. Asked for through the directory the review page already uses to
    # reach the bridge's own loop (`take_reviews`), rather than by building a second
    # review mechanism on this side of the wall.
    try:
        info = panel.canvas("/api/conversations/%s" % cid, timeout=45) or {}
    except Exception as error:                         # noqa: BLE001
        return ctx._json({"ok": False, "error": str(error)[:200]}, 502)
    tags = {str(k): str(v) for k, v in (info.get("tags") or {}).items()}
    branch = tags.get("branch") or ""
    if not branch:
        return ctx._json({"ok": False, "error":
                           "this room has no branch of its own - there is no diff for a "
                           "reviewer to read"}, 409)
    over = panel._places.subject_over_why((panel._rigcore_records.peek_goal(cid, panel.SNAP_DIR) if panel._rigcore_records is not None else None) or {})
    if over:                                           # the same reading `start_reviewer` asks: nothing is queued for an over room
        return ctx._json({"ok": False, "error": over}, 409)
    body = {"cid": cid, "branch": branch,
            "projects": [p for p in str(tags.get("projects")
                                        or tags.get("project") or "").split(",") if p],
            "title": tags.get("task") or ""}
    # Whole or not at all: `take_reviews` reads this directory on its own clock.
    panel._mailbox.post(panel.REVIEW_DIR, "%s.reviewer.json" % cid, body)
    panel.note_action("reviewer asked", cid[:8], branch, caller=caller)
    return ctx._json({"ok": True, "branch": branch})


def _act_admit(room):
    """`admit` only asks: the gates above were the whole answer."""
    return room.ctx._json({"ok": True})


class _RoomCall:
    """What the preflight of `post_room` knows, handed to one action."""
    __slots__ = ("ctx", "data", "caller", "cid", "action", "info", "status", "tags")

    def __init__(self, ctx, data, caller, cid, action, info, status, tags):
        self.ctx, self.data, self.caller, self.cid = ctx, data, caller, cid
        self.action, self.info, self.status, self.tags = action, info, status, tags


_ACTIONS = {
    "run": _act_run,
    "pause": _act_pause,
    "stop": _act_stop,
    "delete": _act_delete,
    "message": _act_message,
    "continue": _act_continue,
    "requeue": _act_requeue,
    "abandon": _act_abandon,
    "review": _act_review,
    "admit": _act_admit,
}
