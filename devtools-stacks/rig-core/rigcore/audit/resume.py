"""`rigcore.audit.resume` - Resuming a room that fell over something transient while the lanes were fine.

Canvas's own `classification.retryable` on the room's last error gates this before anything else; at most `RESUME_LIMIT` attempts an hour, then the room is reported
once instead of restarted."""
import json
import re
import time
import urllib.request

import rigcore.common.budgets as _budgets
import rigcore.audit.canvasapi as _canvasapi
import rigcore.audit.config as _config
import rigcore.audit.notices as _notices
import rigcore.audit.store as _store


# Three attempts an hour: enough to ride out an overloaded upstream, few enough that a room with a real
# problem stops being restarted and starts being noticed.
RESUME_LIMIT = _budgets.RESUME_LIMIT
RESUME_WINDOW = 3600


def resume_transient(rooms, guard, known, held_cids=()):
    """Resume rooms that fell over something transient while the lanes were fine.

    Canvas's own `classification.retryable` on the room's last error now gates this before anything
    else does (overseer-opus-2026-09-13: two rooms sat in bare `error` for three days because nothing
    read it - one was `retryable: true` and never even reached the old `tags.task` gate below, since it
    had no dispatch tag; the other was `retryable: false` and would have been retried blindly forever if
    it ever did). `retryable: false` is reported once, distinctly, and never resumed. `retryable: true`
    is resumed even without a `tags.task` - a room opened ahead of a task carries no dispatch tag and
    was previously invisible to this function no matter what its classification said. `None` (no error
    event to classify, or the read failed) falls back to the original `tags.task`-gated behaviour.

    `held_cids` is every room `hold_stranded_lane()` claimed this pass, and rooms in it are skipped
    outright. Without that, this function re-resumed a room the hold had resumed seconds earlier: it
    reads the `rooms` page fetched at the top of `main()`, where a just-resumed room still says
    `execution_status: error`. Measured 2026-09-15 18:00:18-19 UTC on `7e5d05e0` - the hold ran it,
    canvas moved it to `running` at 18:00:18.704, this function POSTed `run` for it again 0.3 s later,
    and review-server answered 409 `a room in state 'running' is not resumed`.
    """
    usable = guard.get("usable_lanes") or []
    dead = guard.get("dead_lanes") or []                         # measured and not answering; unmeasured is not dead
    if not usable or guard.get("recommended_unfit") or int(guard.get("paused_until") or 0) > time.time():
        return []
    tries = known.setdefault("resumes", {})
    fatal = known.setdefault("classified_fatal", {})
    now = time.time()
    started = []
    for room in rooms:
        if room.get("execution_status") not in ("error", "stuck"):
            continue
        tags = room.get("tags") or {}
        cid = room["id"]
        if cid in held_cids:
            _notices.say("  %s is held (hold_stranded_lane owns it this pass) - not resuming it again" % cid[:8])
            continue
        mark = _canvasapi.error_classification(cid)
        retryable = mark.get("retryable") if isinstance(mark, dict) else None

        if retryable is False:
            # Canvas decided this once, from the stored event, and cannot revisit it. "Invalid model
            # name" is permanent-looking in isolation and was right to be called so - but not when the
            # cause was the router being short of the lane, which is over the moment the lane answers.
            # Measured 2026-09-22: 13 rooms stranded in the afternoon and 5 in the evening by exactly
            # that, every one resumed by hand. Both conditions must hold, and the second is the live one.
            on_lane = re.sub(r"-fb\d+$", "",
                             str((((room.get("agent") or {}).get("llm") or {}).get("model")) or "")
                             .split("/")[-1])
            lane_is_back = bool(on_lane) and on_lane not in dead and _canvasapi.lane_outage_error(cid)
            if not lane_is_back:
                if not fatal.get(cid):
                    fatal[cid] = True
                    _store.save(known)
                    _notices.tell("*A room's own error says trying again will not help.*\n`%s` (%s) last failed "
                         "classified `kind: %s, retryable: false, user_action: %s` by canvas itself. It "
                         "will not be auto-resumed - reported once so it does not read as the same bare "
                         "`error` as a room that is still being retried.\n%s"
                         % (cid[:8], tags.get("task") or "no task tag", mark.get("kind") or "?",
                            mark.get("user_action") or "?",
                            "http://canvas.local/canvas/conversations/" + cid), room=cid)
                continue
            if fatal.pop(cid, None) is not None:
                _store.save(known)
            _notices.say("  %s was marked fatal on a lane outage and %s answers again - letting it retry"
                % (cid[:8], on_lane))
            # and fall through to the ordinary resume path, where RESUME_LIMIT still applies unchanged

        if retryable is None and not tags.get("task"):
            continue                                              # nothing to classify, nothing to report on

        lane = str((((room.get("agent") or {}).get("llm") or {}).get("model")) or "").split("/")[-1]
        base = re.sub(r"-fb\d+$", "", lane)
        if base and base in dead:
            _notices.say("  %s is on %s, which does not answer - the hold deals with that" % (cid[:8], base))
            continue
        recent = [when for when in (tries.get(cid) or []) if now - when < RESUME_WINDOW]
        if len(recent) >= RESUME_LIMIT:
            if known.get("gave_up") != cid:
                known["gave_up"] = cid
                _store.save(known)
                _notices.tell("*A room keeps falling over.* `%s` (%s) has been resumed %d times in the last hour and "
                     "stopped again. That is not bad luck any more - it wants reading.\n%s"
                     % (cid[:8], tags.get("task") or "no task tag", len(recent),
                        "http://canvas.local/canvas/conversations/" + cid), room=cid)
            continue
        try:
            body = json.dumps({"action": "run", "cid": cid}).encode()
            request = urllib.request.Request(_config.PANEL + "/api/dash/room", data=body, method="POST",
                                             headers=_canvasapi.panel_headers())
            with urllib.request.urlopen(request, timeout=240) as response:
                answer = json.loads(response.read().decode() or "{}")
        except Exception as error:                                # noqa: BLE001
            _notices.say("  [!!] %s not resumed: %s" % (cid[:8], _canvasapi.panel_reason(error)[:160]))
            continue
        if answer.get("ok"):
            tries[cid] = recent + [now]
            _store.save(known)
            started.append((cid[:8], tags.get("task"), len(recent) + 1))
            _notices.say("  resumed %s (%s), attempt %d of %d"
                % (cid[:8], tags.get("task") or "no task tag", len(recent) + 1, RESUME_LIMIT))
        else:
            _notices.say("  %s stayed: %s" % (cid[:8], str(answer.get("error"))[:80]))
    return started


__all__ = ['RESUME_LIMIT', 'RESUME_WINDOW', 'resume_transient']
