"""`rigcore.audit.finished` - The newest rooms that `finished`.

A room that wrote into its task file (the main checkout's copy, or its own branch's) is done. One that left it alone is read by what it left (`judge.judge_room`); when it
ran on a lane the guard calls dead and its branch is confirmed empty and the bridge has looked at its tree, the room is deleted and the task dispatched again, once;
when it ended on a question it is answered once. A task directory that cannot be listed is "unknown, not closed" and the pass exits non-zero."""
import os
import time

import rigcore.audit.canvasapi as _canvasapi
import rigcore.audit.config as _config
import rigcore.audit.judge as _judge
import rigcore.audit.keys as _keys
import rigcore.audit.notices as _notices
import rigcore.audit.question as _question
import rigcore.audit.store as _store
import rigcore.audit.taskfacts as _taskfacts


def audit_finished_rooms(rooms, guard, known):
    """The newest rooms that `finished`: one that wrote into its task file is done; one that left it alone is read by what it LEFT (`judge_room`), replaced when its
    lane never answered and nothing was lost, answered once when it ended on a question. True when a task directory could not be read (the pass then exits non-zero)."""
    dead = guard.get("dead_lanes") or []                         # measured and not answering; unmeasured is not dead
    retried = known.setdefault("retried", {})
    told = known.setdefault("told", {})

    # Per-project cache for `project_tasks_readable`, and a flag set the first time a task directory
    # cannot be told apart from "everything in it was closed" (rig-host-32/overseer-opus-2026-09-13).
    tasks_health = {}
    unreadable = False

    for room in rooms:
        if room.get("execution_status") != "finished":
            continue
        tags = room.get("tags") or {}
        task, project = tags.get("task"), tags.get("project")
        cid = room["id"]
        if not task or not project:
            continue
        if _judge.goal_row(cid).get("handed_over"):
            continue                       # its heir carries the task on; goal-watch skips such a room too and never looks at its tree
        path = os.path.join(_config.PROJECTS, project, "docs", "TASKS", task + ".md")
        try:
            touched = os.path.getmtime(path)
        except OSError:
            healthy, why = _taskfacts.project_tasks_readable(project, tasks_health)
            if not healthy:
                _notices.say("%s: could not read the task directory for %s (%s) - %s's status is unknown, "
                    "not closed" % (cid[:8], project, why or "empty", task))
                unreadable = True
                continue
            _notices.say("%s: %s has no task file any more - it was closed" % (cid[:8], task))
            continue
        began = _taskfacts.started(room)
        branch = tags.get("branch")
        # rig-autodispatch-2026-09-27-21-tasks-excluded-by-an-uncleared-mark-that-never-checked-the-
        # branch: a room works in its own branch/worktree and never touches the main checkout at all -
        # the mtime check above read almost every finished room as having written nothing, `pie-js-12`'s
        # `d7f3fbf3` (3+ commits, a write-up included) among them. "Touched" now means either: the main
        # checkout's own copy changed after the room started (the check just above), or the room's own
        # branch changed the file itself, relative to its base - `branch_touched_task_file()`, read off
        # the same `tags.branch` `task_branch_empty()` reads a few lines down.
        branch_touched = _taskfacts.branch_touched_task_file(
            project, branch, os.path.join("docs", "TASKS", task + ".md"))
        if touched >= began or branch_touched is True:
            _notices.say("%s wrote into %s - nothing to do (%s)"
                % (cid[:8], task, "main checkout" if touched >= began else "own branch"))
            if _store.note_judged(known, task, cid, "wrote"):
                _store.save(known)
            continue

        lane = str((((room.get("agent") or {}).get("llm") or {}).get("model")) or "").split("/")[-1]
        # rig-canvas-2026-09-16: an untouched task file is not proof of an empty branch - `d1497bf6`
        # (task `pie-js-14-the-layer-model-question`) had 7 real commits on its own branch (the
        # `pie-editor/` extraction series) and this loop still reported it exactly like `895df49c`
        # (task `pie-js-14-the-layer-model-question`, genuinely 0 commits), because neither branch was
        # ever read. `task_branch_empty()` asks the same question `hold_stranded_lane()` already asks
        # for a *running* room's give-up notice, on the same tag (`tags.branch`, written by the
        # dispatcher) - so a `finished` room gets the same "is the branch actually empty" check rather
        # than a second, inconsistent answer. `None` means unread, and is never read as "empty" below.
        branch_empty = _taskfacts.task_branch_empty(project, branch)
        closing = _canvasapi.final_words(cid)
        empty_for = int((time.time() - began) // 60)
        _notices.say("%s finished on %s and left %s untouched (%d min) - branch %s: %s"
            % (cid[:8], lane or "?", task, empty_for, branch or "no branch tag",
               "confirmed empty" if branch_empty is True else
               ("holds commits" if branch_empty is False else "could not be read")))

        replaceable = bool(lane and lane in dead and _store.mark_cid(retried.get(task)) != cid and branch_empty is True)
        if replaceable and _judge.work_not_secured(room, branch):
            # An empty branch is not an empty room: the agent cannot commit, so what it did sits in its tree until
            # the bridge's ending pass commits it. Deleting before that is the loss measured on b30238ab.
            _notices.say("  %s: branch empty but the bridge has not recorded its look at the tree - not deleting"
                % cid[:8])
            continue
        if replaceable:
            # The work never had a chance: the lane it ran on does not answer an agent-sized request.
            # Gated on `branch_empty is True` (not merely "lane is bad") - the module's own claim below,
            # "nothing in it to lose", was never actually checked before this: a room whose branch holds
            # commits, or whose branch could not be read, is not safe to delete on a lane guess alone.
            try:
                _canvasapi.delete_room(cid)
                _keys.drop_room_key(cid)
            except Exception as error:                            # noqa: BLE001
                _notices.say("  [!!] not deleted: %s" % str(error)[:70])
                continue
            answer = {}
            try:
                answer = _canvasapi.call(_config.PANEL + "/api/dash/task", "POST",
                              {"action": "dispatch", "task": task, "project": project}, timeout=300)
            except Exception as error:                            # noqa: BLE001
                _notices.say("  [!!] not re-dispatched: %s" % str(error)[:80])
            if answer.get("ok"):
                # Gated above on `branch_empty is True` - this path never fires otherwise - so the mark
                # it leaves is always "empty", never guessed.
                _store.mark(retried, task, answer.get("cid"), "empty")
                _store.save(known)
                _notices.say("  replaced: %s on %s" % (str(answer.get("cid"))[:8], guard.get("recommended_lane")))
                _notices.tell("*A room finished having done nothing, and it was the lane's fault.*\n"
                     "`%s` ran %d min on `%s`, which does not answer a full-size request, and `%s` was never "
                     "touched. Room deleted (nothing in it to lose) and the task dispatched again on `%s`: "
                     "`%s`."
                     % (cid[:8], empty_for, lane, task, guard.get("recommended_lane") or "?",
                        str(answer.get("cid"))[:8]), room=cid)
            continue

        if _question.looks_like_a_question(closing) and _question.answer_once(cid, known):
            _notices.tell("*A room stopped to ask a question, and was answered.*\n`%s` ended after %d min with a "
                 "question instead of a result, so it was told that nobody is listening and to decide for "
                 "itself. One answer per room - if it stops again, it needs a person.\n\n_%s_"
                 % (cid[:8], empty_for, closing[:300]), room=cid)
            continue

        if _store.mark_cid(told.get(task)) == cid:
            continue
        if (known.get("cleared") or {}).get(task) == cid[:8]:
            continue                       # the owner cleared this very room: a cleared mark is never made again for the same room
        # retry-by-cause-not-by-timer: what the room LEFT decides, read by `cause.classify_end` after the bridge's look at its tree and from the
        # room's own commits since its start - not from the branch tip. Work that exists, or that the owner threw away, leaves no mark at all; a
        # room whose look is still pending is not judged yet; `empty` and `unknown` mark the task and the next steps (a retry on the next rung, the
        # owner after a second empty) are `rigcore.common.cause.decide`'s, not a timer's. Nothing here tells the owner: they are told by a park.
        verdict = _judge.judge_room(cid, project, branch, _taskfacts.records_epoch(room.get("updated_at")), _judge.goal_row(cid))
        _judge.note_verdict(known, task, project, cid, lane, verdict, _taskfacts.records_epoch(room.get("updated_at")))
    return unreadable


__all__ = ['audit_finished_rooms']
