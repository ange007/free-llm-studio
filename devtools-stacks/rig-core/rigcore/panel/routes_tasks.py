"""`rigcore.panel.routes_tasks` - the POST routes of the task actions (run, hold, edit, fix, add) and of the agent work page, moved out of the review-server's `do_POST` unchanged (see `rigcore.panel.routes`)."""
import os
import time

from rigcore import _legacy_panel as panel
import rigcore.panel.routes as routes


@routes.post_route("/api/dash/task")
def post_task(ctx, data, caller):
    """POST /api/dash/task."""
    held = panel.working_refusal("/api/dash/task", str(data.get("action") or ""), str(data.get("project") or ""), str(data.get("task") or ""))
    if held:
        return ctx._json(*held)
    if str(data.get("action") or "") != "dispatch":
        body, status = panel.task_owner_action(data)
        panel.note_action("task " + str(data.get("action")) + ("" if body.get("ok") else " REFUSED"),
                    "%s/%s" % (data.get("project"), data.get("task")), body, caller=caller)
        return ctx._json(body, status)
    task = str(data.get("task") or "")
    project = str(data.get("project") or "")
    if not task or not project:
        return ctx._json({"ok": False, "error": "which task, in which project?"}, 400)
    # rig-panel-2026-09-27 clause 3: "from scratch" (the owner's explicit restart of a task's branch) has no button yet - reachable today only by
    # naming it explicitly in this same request, never inferred or defaulted on.
    from_scratch = bool(data.get("from_scratch"))
    lane, override = str(data.get("lane") or ""), str(data.get("override") or "")
    if lane or override:
        # The task list's "run" with a lane or "start anyway" (rigcore.panel.rungates): every gate of `dispatch_task` is still asked, the
        # choice and the override go in as arguments. Never ignored: a release without the module refuses rather than run another lane.
        if panel._rigcore_rungates is None:
            return ctx._json({"ok": False, "error": "this rigcore release has no lane choice: " + panel.RIGCORE_CONTROLS_WHY}, 501)
        panel.note_action("run now choice", "%s/%s" % (project, task), "lane=%s override=%s" % (lane or "-", override or "-"), caller=caller)
        body, status = panel._rigcore_rungates.run_now(data)
    else:
        body, status = panel.dispatch_task(task, project, from_scratch=from_scratch)
        if not body.get("ok") and panel._rigcore_rungates is not None:
            body["override"] = panel._rigcore_rungates.override_of(body)      # the owner's "start anyway", where the dispatcher has one
    if data.get("agent_result") is True and body.get("cid"):
        import rigcore.panel.agentwork as _agent_results
        try:
            _agent_results.track(body["cid"], project, body.get("workdir") or "")
        except Exception as error:
            body["result_tracking_error"] = str(error)[:200]
    # rig-autodispatch-2026-09-27-a-refused-dispatch-should-not-hold-back-a-task-nothing-was-
    # wrong-with: this line used to log a bare "dispatch" unconditionally, whether or not
    # `dispatch_task()` actually opened a room - rig-autodispatch's own `recently_dispatched_
    # tasks()` reads `actions.log` for exactly this word and, on a refusal, put a task into a
    # same-task cool-off for a room that was never created (measured 2026-09-27 ~06:40 UTC,
    # one project's task, a "no profile to start with" 502). A refusal is now logged distinctly - the
    # same "REFUSED" suffix `add-task` already uses below - so only an actual dispatch ever
    # matches rig-autodispatch's own pattern.
    panel.note_action(("dispatch" if body.get("ok") else "dispatch REFUSED")
               + (" (from scratch)" if from_scratch else ""),
               "%s/%s" % (project, task), body, caller=caller)
    return ctx._json(body, status)


@routes.post_route("/api/dash/task-hold")
def post_task_hold(ctx, data, caller):
    """POST /api/dash/task-hold."""
    # rig-panel-2026-09-27-tasks-that-need-a-person: the actions a task room-outcome-audit
    # excluded, or whose checklist is fully ticked, offers on /tasks and in the review list -
    # "clear the mark and try again" (the same thing a room's own "run"/"continue"
    # action already does, offered here too because the room that earned the mark may already
    # be gone) and "close as done" (the owner's own decision, never a room's outcome).
    # "open the task file" needs no server action at all - `/api/dash/task`'s own `raw` field
    # already carries the whole file, opened client-side.
    project = str(data.get("project") or "")
    task = str(data.get("task") or "")
    action = str(data.get("action") or "")
    if not project or not task:
        return ctx._json({"ok": False, "error": "which task, in which project?"}, 400)
    held = panel.working_refusal("/api/dash/task-hold", action, project, task)
    if held:
        return ctx._json(*held)
    if action == "clear":
        # retry-by-cause: the owner's lever for a park and for the per-day cap is a `cleared_on:` line in the task file, used ONCE (the first
        # tick that sees the value dates it: `editsig.cleared_used`); an unreadable-room mark is dropped as before
        cleared = panel.clear_audit_mark("", task)
        sha, why = ("", "rigcore.panel.taskfile is not installed here") if panel._rigcore_taskfile is None else panel._rigcore_taskfile.edit(
            os.path.join(panel.PROJECTS_ROOT, project), "clear", task, panel.PROJECTS_ROOT, time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()))   # a full timestamp: usable more than once a day
        panel._CACHE.pop("dash_tasks", None)
        panel._CACHE.pop("tasks", None)
        panel.note_action("task cleared" if (cleared or sha) else "task NOT cleared",
                   "%s/%s" % (project, task), ", ".join(cleared + ([("cleared_on written " + sha[:8])] if sha else [])) or why or "nothing to clear",
                   caller=caller)
        if cleared or sha:
            panel._nudge.schedule_pass("task cleared")
        return ctx._json({"ok": True, "cleared": cleared, "cleared_on": sha[:12], "note": why if not sha else ""})
    if action == "close":
        target, why = panel.close_task_by_hand(project, task, str(data.get("note") or ""))
        panel._CACHE.pop("dash_tasks", None)
        panel._CACHE.pop("tasks", None)
        panel.note_action("task closed by hand" if target else "task NOT closed",
                   "%s/%s" % (project, task), why, caller=caller)
        return ctx._json({"ok": bool(target), "error": "" if target else why})
    return ctx._json({"ok": False, "error": "action must be clear or close"}, 400)


@routes.post_route("/api/dash/task-edit")
def post_task_edit(ctx, data, caller):
    """POST /api/dash/task-edit."""
    # The owner edits a task file or moves it between proposed, the queue, done and rejected (rigcore.panel.taskedit): one commit in the project's
    # own tree, never a push. Not while a room works the task. What is logged is the outcome, never the text of the file.
    held = panel.working_refusal("/api/dash/task-edit", "", str(data.get("project") or ""), str(data.get("task") or ""))
    if held:
        return ctx._json(*held)
    if panel._rigcore_taskedit is None:
        return ctx._json({"ok": False, "error": "this rigcore release has no task editor: " + panel.RIGCORE_CONTROLS_WHY}, 501)
    body, status = panel._rigcore_taskedit.apply(data)
    panel.note_action("task-edit" + ("" if body.get("ok") else " REFUSED"), "%s/%s" % (data.get("project"), data.get("task")),
                {key: body.get(key) for key in ("ok", "code", "state", "moved", "changed", "commit") if key in body}, caller=caller)
    if body.get("ok"):
        panel._nudge.schedule_pass("task edited")
    return ctx._json(body, status)


@routes.post_route("/api/dash/agent-work")
def post_agent_work(ctx, data, caller):
    """POST /api/dash/agent-work."""
    import rigcore.panel.agentwork as agentwork
    return ctx._json(*agentwork.agentwork_answer(data))


@routes.post_route("/api/dash/task-fix-suggest")
def post_task_fix_suggest(ctx, data, caller):
    """POST /api/dash/task-fix-suggest."""
    # "Suggest a fix" for a not-ready draft (rigcore.panel.taskfix): the lead lane drafts an edit the readiness check passes, checked again here.
    # Writes nothing; the owner's "apply" is the task-edit door above. Logged with its outcome, never the text.
    if panel._rigcore_taskfix is None:
        return ctx._json({"ok": False, "error": "this rigcore release cannot suggest a fix: " + panel.RIGCORE_TASKFIX_WHY}, 501)
    body, status = panel._rigcore_taskfix.suggest(data)
    panel.note_action("task-fix-suggest" + ("" if body.get("ok") else " REFUSED"), "%s/%s" % (data.get("project"), data.get("task")),
                {key: body.get(key) for key in ("ok", "code", "changed", "ready") if key in body}, caller=caller)
    return ctx._json(body, status)


@routes.post_route("/api/dash/add-task")
def post_add_task(ctx, data, caller):
    """POST /api/dash/add-task."""
    # rig-panel-2026-09-27-tasks-page-owns-automation-and-adding-tasks clause 2: the owner's
    # own task, written and committed exactly like an existing one.
    body, status = panel.add_task_write(data)
    panel.note_action("add-task" + ("" if body.get("ok") else " REFUSED"),
               "%s/%s" % (str(data.get("project") or ""), body.get("id") or str(data.get("title") or "")),
               body, caller=caller)
    if body.get("ok") and not body.get("dry_run"):      # a dry run writes nothing: there is nothing to wake the dispatcher for
        panel._nudge.schedule_pass("task added")
    return ctx._json(body, status)
