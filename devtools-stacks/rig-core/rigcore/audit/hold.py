"""`rigcore.audit.hold` - Holding a room whose own lane is dark, and resuming it unchanged once `guard.json` calls that lane usable again.

Nothing is discarded and nothing is touched on canvas's side: holding is just not calling `/run`. Bounded by `HOLD_LIMIT` attempts or `HOLD_MAX_AGE` since first held, and
by `RESUME_ITERATION_LIMIT` resumes on a branch that still holds nothing (each resume hands the room a fresh iteration budget)."""
import json
import re
import time
import urllib.request

import rigcore.common.budgets as _budgets
import rigcore.audit.canvasapi as _canvasapi
import rigcore.audit.config as _config
import rigcore.audit.notices as _notices
import rigcore.audit.store as _store
import rigcore.audit.taskfacts as _taskfacts
import rigcore.common.infraend as _infraend


# Bounded give-up for hold_stranded_lane(): a lane that never comes back must not hold a room forever,
# and a lane that keeps coming up just long enough to fail again must not either. 20 resume attempts is
# generous for a flapping lane (this unit runs every 15 minutes - `room-outcome-audit.timer` - so 20 would
# take five hours of the lane actually answering and failing each time); six hours wall-clock covers a
# lane that never answers at all in between. Whichever bound is hit first ends the hold.
HOLD_LIMIT = 20
HOLD_MAX_AGE = 6 * 3600

# A different axis from HOLD_LIMIT/HOLD_MAX_AGE above - those answer "is this room's own lane ever
# coming back"; this answers "has resuming it ever produced a commit". Read directly off
# openhands-agent-server 1.47.0 (`LocalConversation.run()`/`arun()`, site-packages, agent-canvas
# container): `iteration = 0` is a local variable at the top of each call, checked against
# `self.max_iteration_per_run` (== the conversation's persisted `max_iterations`, confirmed live at 300
# on every room sampled 2026-09-16). `POST /conversations/{id}/run` takes no body and no iteration
# argument at all (confirmed against the live /openapi.json) - it just calls `event_service.run()`.
# There is no lifetime counter anywhere in `ConversationState`. So every `/run` this function issues
# resets the room's budget to a fresh 300, and `pie-js-16`'s `a82e6190` (315 calls, 0 commits, its lane
# - `plan` - flapping in and out of `usable_lanes` all evening per `guard.json`) is exactly the shape
# that produces: a room can be resumed indefinitely by the mechanism built to help it, each individual
# run staying under its own cap while the room's cumulative work never converges. Bounded here, at a
# much tighter number than HOLD_LIMIT, and gated on the branch still being empty - a room that has
# committed anything is not this function's problem and keeps the full HOLD_LIMIT/HOLD_MAX_AGE run.
RESUME_ITERATION_LIMIT = _budgets.RESUME_ITERATION_LIMIT


def hold_stranded_lane(rooms, guard, known):
    """Hold a room that died because its own lane is currently unusable, and resume it - unchanged -
    once `guard.json` calls that lane usable again.

    The owner asked for this directly, 2026-09-15: pie-js-16 burned three rooms in one day to a fleet
    condition (three of four agent lanes dead) that cleared on its own inside the hour - `resume_transient()`
    only acts on `retryable: true` and skips a dead-lane room outright (see its own "the hold deals with
    that" line), `replace_stranded()` only swaps a room onto a *different* lane, and only when its task
    file already carries the work. Neither one waits for a room's own lane to come back, so each of the
    three sat in bare `error` until a person noticed. This is the option in between: nothing is
    discarded, the room is not touched at all - the only decision this function makes is which rooms it
    is willing to hand back to `PANEL /api/dash/room {action: run}`, and when.

    Classification does not gate this, on purpose - the task's own evidence is that all three of
    pie-js-16's dead rooms carried *different*, individually-unretryable classifications (`config`,
    `auth`, `agent_action` - MaxIterationsReached) and every one of them was caused by the same thing: the
    lane behind the room could not serve a request. "Is the error retryable" and "is the resource the
    room needs available right now" are different axes; this reads only the second one, directly from
    `guard.json`'s `usable_lanes`, against the lane the room itself was created on
    (`agent.llm.model` = `litellm_proxy/<lane>`).

    What "hold" means mechanically: nothing on canvas's side. `review-server`'s own `action == "stop"`
    handler uses `/interrupt` rather than `/pause` because `/pause` waits for the in-flight model call to
    return, so the room reads as still running long after the click - a real distinction, but not one
    that applies here: every room this function considers is already stopped (`execution_status` is
    `error` or `stuck` - there is no call in flight to interrupt or wait out). Holding it is therefore
    just *not* calling `/run` - tracked in this file's own state (`known["held"]`), the same place
    `resume_transient()`/`replace_stranded()` already keep theirs. Nothing is written to
    `canvas-lane-follow`'s `/var/lib/review-server/lane-pause.json`: that file means "nothing usable
    anywhere" and gates *new* dispatch fleet-wide; this is the narrower, per-room question "is *this*
    room's own lane usable", which can be true for one room while false for another, and can be true
    while the fleet-wide file says nothing is paused at all. Measured live, 2026-09-15 19:00 UTC+3:
    `guard.json` had `usable_lanes: ['plan']` and `paused_until: 0` - three lanes dead, no fleet-wide
    pause - while two real rooms sat exactly in the state this function exists for: `7e5d05e0`
    (`vicus-e2e-60-...`, `execution_status: error`, `classification: {kind: auth, retryable: false}`,
    lane `code`) and `27193055` (`kontrl-ts-16e-...`, `execution_status: stuck`, no error event to
    classify at all, lane `reasoning`) - both on lanes `guard.json` called dead at that moment, neither
    touched by either existing recovery path (both already `classified_fatal`/`told_stranded` once, and
    neither task file had been written into, so `replace_stranded()` only ever reported them).

    Bounded give-up (HOLD_LIMIT resume attempts or HOLD_MAX_AGE wall-clock since first held, whichever
    comes first) so a permanently dead lane does not hold a room forever - reported once, the same
    report-don't-guess posture every other give-up in this file already uses, and the room is then left
    for a person (or, on a later pass, for `replace_stranded()` - the hold does not reclaim a room it has
    already given up on).

    Returns every cid under this function's authority for this pass - newly held, still held, just
    resumed, or just given up - so `main()` can keep `replace_stranded()` off them (see its own docstring
    for why the overlap exists).
    """
    # the one reading of a dark lane is `common.infraend.lane_dead` (the ladder reads it too): measured and not answering; unmeasured is not dead
    now = time.time()
    held = known.setdefault("held", {})
    gave_up = known.setdefault("held_gave_up", {})
    # Survives across this room's individual `held` entries (each resume, successful or not, replaces
    # or removes that entry) - keyed by cid for exactly as long as this function keeps seeing the room
    # at all, so RESUME_ITERATION_LIMIT counts across the room's whole life under this function, not
    # just its current stint in `held`.
    resume_counts = known.setdefault("resume_counts", {})
    claimed = set(held)                                           # rooms already held coming into this pass

    for room in rooms:
        cid = room["id"]
        if cid in held:
            continue                                              # already held - handled in the pass below
        status = room.get("execution_status")
        tags = room.get("tags") or {}
        task, project, branch = tags.get("task"), tags.get("project"), tags.get("branch")
        if status not in ("error", "stuck") or not task or not project or gave_up.get(cid):
            continue
        lane = str((((room.get("agent") or {}).get("llm") or {}).get("model")) or "").split("/")[-1]
        base = re.sub(r"-fb\d+$", "", lane)
        if not base or not _infraend.lane_dead(base, guard):
            continue                                              # its own lane answers - not this function's job

        held[cid] = {"task": task, "project": project, "lane": base, "branch": branch, "since": now,
                     "attempts": 0}
        claimed.add(cid)
        _store.save(known)
        _notices.say("  %s held: its own lane (%s) does not answer - resumes by itself once it does" % (cid[:8], base))
        _notices.tell("*A room's own lane went dark - held rather than left in error.*\n`%s` (%s) stopped on `%s`, "
             "which `guard.json` currently calls unusable. Nothing about the room changes and nothing is "
             "discarded; it resumes by itself, unchanged, the next time that lane answers - or is reported "
             "instead, after %d attempts or %d hours, whichever comes first.\n%s"
             % (cid[:8], task, base, HOLD_LIMIT, HOLD_MAX_AGE // 3600,
                "http://canvas.local/canvas/conversations/" + cid), room=cid)

    resumed, given_up = [], []
    for cid, info in list(held.items()):
        # A fresh, authoritative read per held room rather than the `rooms` page fetched at the top of
        # `main()`: that page is capped (`limit=30`) and a held room can age off it while still very much
        # alive. `fetch_room()` tells a real 404 (the room is actually gone) apart from merely being off
        # the page - the same distinction `report_stranded_reviewers()` already relies on it for.
        try:
            room = _canvasapi.fetch_room(cid)
        except Exception as error:                                # noqa: BLE001
            _notices.say("  [!!] %s: could not check on it - leaving it held: %s" % (cid[:8], str(error)[:70]))
            continue
        if room is None:
            held.pop(cid, None)
            resume_counts.pop(cid, None)
            _store.save(known)
            _notices.say("  %s left the hold: canvas no longer has it" % cid[:8])
            continue
        status = room.get("execution_status")
        if status not in ("error", "stuck"):
            # Resumed by a person, or moved on some other way - the hold's job here is done.
            held.pop(cid, None)
            resume_counts.pop(cid, None)
            _store.save(known)
            _notices.say("  %s left the hold on its own (now %s)" % (cid[:8], status or "?"))
            continue

        age = now - info["since"]
        if info["attempts"] >= HOLD_LIMIT or age >= HOLD_MAX_AGE:
            held.pop(cid, None)
            gave_up[cid] = True
            _store.save(known)
            given_up.append((cid[:8], info["task"], info["lane"]))
            _notices.say("  %s stopped being held: %d attempts / %d min on a dead lane (%s) - reporting, not "
                "holding forever" % (cid[:8], info["attempts"], int(age // 60), info["lane"]))
            continue

        if _infraend.lane_dead(info["lane"], guard):
            continue                                              # still waiting - does not count against the bound

        # Its lane answers again - which is not the same as the room being able to run. `7e5d05e0` was
        # held on `code`, `code` came back, this function ran it at 18:00:18.704 on 2026-09-15 and
        # canvas wrote `error` again at 18:00:19.012 with the `LLMAuthenticationError` it already
        # carried twice ("Unable to find token in cache or `LiteLLM_VerificationTokenTable`",
        # `{kind: auth, retryable: false}`): its gateway key had been revoked at 03:28:51 by this
        # file's own key sweep, one second after dispatch minted it. No lane coming back fixes that.
        # `resume_transient()` has had this gate since overseer-opus-2026-09-13; the hold shipped
        # without it. Reported once and released - the same report-don't-guess posture as the other
        # give-ups here - rather than held forever against a verdict that will not change.
        mark = _canvasapi.error_classification(cid)
        if isinstance(mark, dict) and mark.get("retryable") is False:
            held.pop(cid, None)
            gave_up[cid] = True
            _store.save(known)
            # Deliberately not `given_up`: that list feeds the "its own lane never came back inside the
            # bound" message at the end of this function, and here the lane came back - saying so would
            # be a second wrong sentence about the same room. This case has its own `tell` below.
            _notices.say("  %s stopped being held: %s answers again, but its own last error is `kind: %s, "
                "retryable: false` - running it would only repeat it"
                % (cid[:8], info["lane"], mark.get("kind") or "?"))
            _notices.tell("*A held room's lane came back and the room still cannot run.*\n`%s` (%s) was waiting "
                 "on `%s`, which answers again - but canvas classifies the room's own last error "
                 "`kind: %s, retryable: false, user_action: %s`, so the lane was never what stopped it. "
                 "Not resumed, and no longer held: this one wants a person.\n%s"
                 % (cid[:8], info["task"], info["lane"], mark.get("kind") or "?",
                    mark.get("user_action") or "?",
                    "http://canvas.local/canvas/conversations/" + cid), room=cid)
            continue

        # RESUME_ITERATION_LIMIT: a room this function has already resumed this many times, on a branch
        # still holding nothing, is not "waiting on its lane" any more - each resume handed it a fresh
        # `max_iterations` (see the constant's own docstring above) and it has not used any of them to
        # commit anything. Checked only now, once the lane says the room is otherwise eligible to run
        # again - not on every pass - so `task_branch_empty()`'s `git` call is paid for exactly as often
        # as a resume would actually happen.
        already = resume_counts.get(cid, 0)
        if already >= RESUME_ITERATION_LIMIT:
            empty = _taskfacts.task_branch_empty(info["project"], info.get("branch"))
            if empty is None:
                # Report-don't-guess cuts the other way here: refusing to resume is itself a
                # consequential, room-stranding action, and an unread branch is not evidence of
                # anything. Same posture as a `fetch_room()` failure elsewhere in this function -
                # keep waiting rather than act on missing data.
                _notices.say("  %s: resumed %d times already, but could not read branch %s - resuming anyway"
                    % (cid[:8], already, info.get("branch") or "?"))
            elif empty is True:
                held.pop(cid, None)
                resume_counts.pop(cid, None)
                gave_up[cid] = True
                _store.save(known)
                _notices.say("  %s stopped being held: resumed %d times already on a still-empty branch (%s) - "
                    "not resuming again, this wants a person"
                    % (cid[:8], already, info.get("branch") or "?"))
                _notices.tell("*Gave up holding a room - not for its lane, for its progress.*\n`%s` (%s) has been "
                     "resumed off hold %d time(s) already; its branch `%s` still holds no commit. Each "
                     "resume gives it a fresh iteration budget, so its own lane coming back is no longer "
                     "the question - whether it can finish is. Not resumed again automatically: this "
                     "wants a person.\n%s"
                     % (cid[:8], info["task"], already, info.get("branch") or "?",
                        "http://canvas.local/canvas/conversations/" + cid), room=cid)
                continue
            # empty is False: the branch holds commits - this axis is not this room's problem: resume it
            # exactly as HOLD_LIMIT/HOLD_MAX_AGE already allow.

        try:
            body = json.dumps({"action": "run", "cid": cid}).encode()
            # Through the panel, the same call `resume_transient()` already makes and the same one
            # `canvas-lane-follow`'s own `resume_held_rooms()` uses for its fleet-wide pause: it inherits
            # review-server's own status/hold checks, and it does not depend on `studio-bridge/bridge.py`
            # (and therefore the Telegram bot) being up at all - a resume from this timer should be exactly
            # as safe as a resume from a click on the panel, and no safer or less safe for the bridge being
            # down. `bridge.py`'s `canvas_run()` calls canvas's `/run` directly for the same reason a
            # Telegram button needs to: it has no panel session of its own to go through.
            request = urllib.request.Request(_config.PANEL + "/api/dash/room", data=body, method="POST",
                                             headers=_canvasapi.panel_headers())
            with urllib.request.urlopen(request, timeout=240) as response:
                answer = json.loads(response.read().decode() or "{}")
        except Exception as error:                                # noqa: BLE001
            _notices.say("  [!!] %s not resumed off hold: %s" % (cid[:8], _canvasapi.panel_reason(error)[:160]))
            info["attempts"] += 1
            _store.save(known)
            continue
        info["attempts"] += 1
        if not answer.get("ok"):
            _store.save(known)
            _notices.say("  %s stayed held: %s" % (cid[:8], str(answer.get("error"))[:80]))
            continue
        # The announcement must not precede the result it announces. `ok` is the panel saying canvas
        # accepted `/run`; whether the room is running is a separate question, and on 2026-09-15 the
        # answer arrived 308 ms after this line had already claimed a success and told Telegram.
        landed = _canvasapi.settled(cid)
        if landed in ("error", "stuck", "gone"):
            _store.save(known)
            after = _canvasapi.error_classification(cid) or {}
            _notices.say("  %s was run off hold and went straight back to %s - not counted as resumed "
                "(attempt %d of %d)%s"
                % (cid[:8], landed, info["attempts"], HOLD_LIMIT,
                   (": `kind: %s, retryable: %s`"
                    % (after.get("kind") or "?", after.get("retryable"))) if after else ""))
            continue
        held.pop(cid, None)
        resume_counts[cid] = resume_counts.get(cid, 0) + 1
        _store.save(known)
        resumed.append((cid[:8], info["task"], info["lane"]))
        _notices.say("  resumed %s off hold (%s back on %s, now %s, resume %d/%d before this axis asks for a "
            "commit)" % (cid[:8], info["task"], info["lane"], landed or "?",
                        resume_counts[cid], RESUME_ITERATION_LIMIT))

    if resumed:
        _notices.tell("*A held room resumed by itself.* Its own lane answers again, unchanged from where it "
             "stopped:\n" + "\n".join("- `%s` (%s) on `%s`" % row for row in resumed))
    if given_up:
        _notices.tell("*Gave up holding a room.* Its own lane never came back inside the bound (%d attempts or %d "
             "hours):\n" % (HOLD_LIMIT, HOLD_MAX_AGE // 3600) +
             "\n".join("- `%s` (%s) on `%s`" % row for row in given_up) +
             "\nNot held again automatically - it needs a person.")
    return claimed


__all__ = ['HOLD_LIMIT', 'HOLD_MAX_AGE', 'RESUME_ITERATION_LIMIT', 'hold_stranded_lane']
