"""`rigcore.audit.stranded` - Rooms the other recovery paths cannot or will not carry: a worker room with no test tool, a reviewer whose subject is gone, and a room stuck on a lane that does not
answer whose work is already in its task file (it is replaced; otherwise it is only reported)."""
import os
import re
import time

import rigcore.common.i18n as _i18n
import rigcore.audit.canvasapi as _canvasapi
import rigcore.audit.config as _config
import rigcore.audit.keys as _keys
import rigcore.audit.notices as _notices
import rigcore.audit.store as _store
import rigcore.audit.taskfacts as _taskfacts


TEST_TOOLS = ("run_tests", "run_npm_script", "run_unit_spec", "run_phpunit", "run_suite")
FIRST_PAGES = 5                                                    # the first 500 events of a room: a tool it lacks is found out on its first attempts


def report_rooms_without_test_tools(rooms, known):
    """Raise one urgent notice for a worker room that cannot run a test (rig-room-2026-10-14-a-clean-round-room-gets-no-test-tools).

    A worker room is one with `tags.task`; a room built from the canvas default tool set has no ServerKit runner, so its first
    `AgentErrorEvent`s read "Tool 'run_npm_script' not found" (rooms ba8ed6fb and 391e548c spent 22.7M tokens that way). Only the room's
    first FIRST_PAGES pages of its log are read for it (`canvasapi.room_errors`; the canvas ignores `kind__eq`, so the old filtered read of "the first five errors" read the first five events of any kind and saw none), once per room (`told_no_tools`); a running room only."""
    told = known.setdefault("told_no_tools", {})
    for room in rooms:
        tags = room.get("tags") or {}
        cid = room.get("id") or ""
        if not tags.get("task") or tags.get("reviewof") or room.get("execution_status") != "running" or told.get(cid):
            continue
        found = _canvasapi.room_errors(cid, pages=FIRST_PAGES)
        missing = [name for name in ((found or {}).get("missing_tools") or {}) if name in TEST_TOOLS]
        if not missing:
            continue
        told[cid] = missing[0]
        _store.save(known)
        _notices.say("  %s is a worker room with no test tool (%s not found)" % (cid[:8], missing[0]))
        _notices.rig_notify(_i18n.t("room.no_test_tools", tool=missing[0], profile=tags.get("agentprofile") or "none"),
                   "rooms", "free-llm: room outcome", kind="no-test-tools", room=cid, urgent=True)


def report_stranded_reviewers(rooms, known):
    """Notice a reviewer room that both recovery paths above cannot see at all.

    Measured live 2026-09-15: room `79618041` ("рев'ю: задача") sat dead in `error` for 11+ hours,
    tagged only `branch`/`reviewof`/`projects` - no `tags.task`, no `tags.project` - because it reviews
    a room rather than running a task of its own (`bridge.py`'s `TAG_FIELDS` mirrors the goal record's
    `review_of` onto the conversation as `reviewof`). `resume_transient()` and `replace_stranded()` both
    key off `tags.task`/`tags.project` before doing anything, so a room like this never reaches either
    one - not mishandled, just never considered, regardless of how long it sits there. Its own subject
    room (`2151c8b0`) had already been superseded and no longer existed at all, which is exactly the
    "reviewing nothing any more" case this function looks for.

    This does not resume or replace anything - a reviewer room has no task/project to re-dispatch
    against, and its lane is not this function's business. It only reports, the same posture
    `replace_stranded()` already uses for a case it will not resolve on its own: named once, not
    guessed at, not silently skipped. The one exception: when the subject room is *confirmed* gone (a
    real 404 from canvas, not merely absent from this run's page of rooms) and the reviewer itself is
    already dead (`error`/`stuck`, never `running`), there is nothing left to review and nothing to
    lose - the same condition that made deleting 79618041 itself safe - so it is closed instead of
    reported forever.
    """
    by_id = {room.get("id"): room for room in rooms}
    told = known.setdefault("told_reviewer", {})
    closed = known.setdefault("closed_reviewer", {})
    out = []
    for room in rooms:
        tags = room.get("tags") or {}
        subject = tags.get("reviewof")
        if not subject or tags.get("task") or tags.get("project"):
            continue                                              # an ordinary task room, or not a reviewer at all
        status = room.get("execution_status")
        if status not in ("error", "stuck"):
            continue                                              # still running, or finished - not stranded
        cid = room["id"]

        if subject in by_id:
            subject_state = by_id[subject].get("execution_status") or "?"
        else:
            try:
                fetched = _canvasapi.fetch_room(subject)
            except Exception as error:                            # noqa: BLE001
                _notices.say("  [!!] %s: could not check its subject %s: %s"
                    % (cid[:8], subject[:8], str(error)[:80]))
                continue
            subject_state = "gone" if fetched is None else (fetched.get("execution_status") or "?")

        if subject_state == "gone" and not closed.get(cid):
            try:
                _canvasapi.delete_room(cid)
                _keys.drop_room_key(cid)
            except Exception as error:                            # noqa: BLE001
                _notices.say("  [!!] %s not deleted: %s" % (cid[:8], str(error)[:70]))
            else:
                closed[cid] = True
                _store.save(known)
                _notices.say("  %s is a reviewer room reviewing %s, which is gone - deleted, nothing left to review"
                    % (cid[:8], subject[:8]))
                out.append((cid[:8], subject[:8]))
                _notices.tell("*A reviewer room outlived what it was reviewing.*\n`%s` (\"%s\") stopped on `%s` "
                     "reviewing `%s`, and `%s` no longer exists in canvas at all. Nothing left to review, "
                     "nothing written down that a deleted transcript would lose, so it was closed rather "
                     "than left to sit.\n"
                     % (cid[:8], (room.get("title") or "")[:60], status, subject[:8], subject[:8]), room=cid)
            continue

        if told.get(cid) == subject_state:
            continue                                              # already reported this exact verdict once
        told[cid] = subject_state
        _store.save(known)
        _notices.say("  %s is a reviewer room, stopped (%s), reviewing %s which is %s"
            % (cid[:8], status, subject[:8], subject_state))
        _notices.tell("*A reviewer room is stranded and neither recovery path here can see it.*\n`%s` (\"%s\") "
             "stopped on `%s` reviewing `%s`, which is %s. It carries `tags.reviewof`, not "
             "`tags.task`/`tags.project`, so it is invisible to `resume_transient()` and "
             "`replace_stranded()` alike - reported, not resolved.\n%s"
             % (cid[:8], (room.get("title") or "")[:60], status, subject[:8], subject_state,
                "http://canvas.local/canvas/conversations/" + cid), room=cid)
    return out


def replace_stranded(rooms, guard, known, held_cids=()):
    """Replace rooms stuck on a lane that does not answer, when their work is already in the task file.

    `held_cids` is `hold_stranded_lane()`'s return value for this same pass: a room it is holding (or has
    just decided to hold) is skipped here even though it matches every other condition below - the two
    functions solve the same detection (error/stuck room, own lane not in `usable_lanes`) with opposite
    defaults (discard-and-redispatch vs. wait-unchanged), and `hold_stranded_lane()` runs first in
    `main()` precisely so it gets first refusal. Without this, a room `hold_stranded_lane()` just decided
    to preserve could be deleted by this function in the very same pass.
    """
    usable = guard.get("usable_lanes") or []
    dead = guard.get("dead_lanes") or []                         # measured and not answering; unmeasured is not dead
    best = guard.get("recommended_lane") or ""
    if not usable or not best or guard.get("recommended_unfit"):
        return []
    if int(guard.get("paused_until") or 0) > time.time():
        return []                                                 # the fleet-wide hold owns this case

    replaced = known.setdefault("replaced", {})
    out = []
    for room in rooms:
        if room.get("execution_status") not in ("error", "stuck"):
            continue
        tags = room.get("tags") or {}
        task, project = tags.get("task"), tags.get("project")
        if not task or not project:
            continue
        cid = room["id"]
        if cid in held_cids:
            _notices.say("  %s is held (hold_stranded_lane owns it this pass) - not replacing" % cid[:8])
            continue
        lane = str((((room.get("agent") or {}).get("llm") or {}).get("model")) or "").split("/")[-1]
        base = re.sub(r"-fb\d+$", "", lane)
        if not base or base not in dead:
            continue                                              # its lane is fine; not this function's job
        if replaced.get(task):
            _notices.say("  %s is stranded on %s and was already replaced once - leaving it" % (cid[:8], base))
            continue

        path = os.path.join(_config.PROJECTS, project, "docs", "TASKS", task + ".md")
        began = _taskfacts.started(room)
        try:
            written = os.path.getmtime(path) >= began
        except OSError:
            written = False
        if not written:
            _notices.say("  %s is stranded on %s and %s has nothing written - reporting, not replacing"
                % (cid[:8], base, task))
            if known.get("told_stranded") != cid:
                known["told_stranded"] = cid
                _store.save(known)
                _notices.tell("*A room is stranded and its work is not written down.*\n`%s` stopped on `%s`, which "
                     "does not answer, and `%s` has not been written into since it started. The transcript "
                     "is the only record, so nothing here will delete it - it needs reading.\n%s"
                     % (cid[:8], base, task, "http://canvas.local/canvas/conversations/" + cid), room=cid)
            continue

        # The work is in the file, so the room is expendable and the lane is not coming back for it.
        try:
            _canvasapi.delete_room(cid)
            _keys.drop_room_key(cid)
        except Exception as error:                                # noqa: BLE001
            _notices.say("  [!!] %s not deleted: %s" % (cid[:8], str(error)[:60]))
            continue
        answer = {}
        try:
            answer = _canvasapi.call(_config.PANEL + "/api/dash/task", "POST",
                          {"action": "dispatch", "task": task, "project": project}, timeout=300)
        except Exception as error:                                # noqa: BLE001
            _notices.say("  [!!] %s not re-dispatched: %s" % (task, str(error)[:70]))
        if answer.get("ok"):
            _store.mark(replaced, task, answer.get("cid"))
            _store.save(known)
            out.append((cid[:8], task, str(answer.get("cid"))[:8], best))
            _notices.say("  replaced %s (stranded on %s) with %s on %s"
                % (cid[:8], base, str(answer.get("cid"))[:8], best))
    if out:
        _notices.tell("*Rooms moved off a lane that stopped answering.* Their work was already in the task files, so "
             "the transcripts were expendable:\n" +
             "\n".join("- `%s` -> `%s` on `%s` (%s)" % (old, new, lane, task)
                        for old, task, new, lane in out))
    return out


__all__ = ['FIRST_PAGES', 'TEST_TOOLS', 'replace_stranded', 'report_rooms_without_test_tools', 'report_stranded_reviewers']
