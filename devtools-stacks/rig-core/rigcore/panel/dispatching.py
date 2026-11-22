"""`rigcore.panel.dispatching` - the panel's dispatch of a task to a room (`dispatch_task`), the lane a task would run on, the lanes an
agent may switch itself to, and the per-room gateway key actions (`room_key_action`, `room_switch_action`, `rekey_before_resume`).

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). `dispatch_task` builds the room
through `rigcore.dispatch` (the one room builder); everything else it needs from review-server (`canvas`, `post_json`, `git`, ...) is
reached lazily through `_legacy_panel`, inside a function body."""

import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse

from rigcore import outcome as _outcome
import rigcore.common.basebranch as _basebranch
import rigcore.common.config as _dispatch_config
import rigcore.common.filestore as _fs
import rigcore.common.handover_note as _handover_note
import rigcore.common.parked as _parked
import rigcore.panel.taskclose as _taskclose
import rigcore.dispatch as _dispatch
import rigcore.gateway as _gateway
import rigcore.lanes as _lanes
import rigcore.panel.dash_tables as _dash_tables
import rigcore.panel.roomguard as _roomguard
import rigcore.panel.roomsweeps as _roomsweeps
import rigcore.panel.worktrees as _worktrees
import rigcore.room as _rigcore_room
from rigcore import _legacy_panel
from rigcore import canvas as _canvas
import rigcore.panel.brief as _brief
import rigcore.panel.roomstops as _roomstops
import rigcore.panel.rooms as _rooms
import rigcore.panel.pageactions as _pageactions
import rigcore.panel.attemptlane as _attemptlane
import rigcore.mechtrail as _mechtrail
import rigcore.common.attempts as _attempts


def refused_by(gate, error, status=409, **extra):
    """`(body, status)` of a refused dispatch. `gate` names which question said no (`rigcore.panel.rungates.GATES`): the page words it and, where the
    dispatcher has an owner override for it, offers "start anyway" (`override`); a refusal that has no `gate` is a later, infrastructure one."""
    return dict({"ok": False, "error": error, "gate": gate}, **extra), status


def clear_task(project, task, label):
    """The owner's "clear": a `cleared_on:` line in the task file (`taskfile.edit` `clear`, used once) and the audit mark dropped. `(sha, why)`, sha ""
    when nothing was written. The write of "start anyway" (`rungates.run_now`) and "from a clean base" (`dispatch_task`), the same as the card's "clear"."""
    if _legacy_panel._rigcore_taskfile is None:
        return "", "rigcore.panel.taskfile is not installed on this host"
    sha, said = _legacy_panel._rigcore_taskfile.edit(os.path.join(_legacy_panel.PROJECTS_ROOT, project), "clear", task, _legacy_panel.PROJECTS_ROOT,
                                                     time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()))
    _taskclose.clear_audit_mark("", task)
    _legacy_panel.note_action(label, "%s/%s" % (project, task), "cleared_on written %s" % sha[:8] if sha else said)
    return sha or "", said


def dispatch_gate(project, task):
    """`(body, 200)` of `GET /api/dash/dispatch-gate`: `{"ok": True}` when no room holds the way, else the refusal `dispatch_task` would answer from
    its places check (`roomguard.dispatch_project_guard`: the lanes, the lane kept for a fix round, the project's places, a room on the task) with
    its `code`, `error` and `blocked_by`, `ok` False. It reads, it starts nothing, and it is the same call the dispatch makes, so rig-autodispatch
    asking it first is not a second copy of the rule: it sends no POST that this answer already refuses."""
    row = next((item for item in ((_dash_tables.dash_tasks().get(project) or {}).get("open") or []) if item["id"] == task), None)
    denied = _roomguard.dispatch_project_guard(project, task, str((row or {}).get("recommended_cid") or ""))
    return ({"ok": True} if denied is None else dict(denied, ok=False, gate="room")), 200


class _Dispatch:
    """What `dispatch_task` hands from phase to phase (`_preflight`, `_open_room`, `_tag_and_brief`): the call's own arguments, then what each
    phase leaves for the next. Like `_Poll` in `rigcore.loop`: a phase reads what it needs at its top and writes back what the next one reads."""

    def __init__(self, task, project, from_scratch, lane_choice, owner):
        self.task, self.project, self.from_scratch, self.lane_choice, self.owner = task, project, from_scratch, lane_choice, owner
        self.row, self.task_path, self.carried, self.freed = None, "", None, ""
        self.boxes, self.branch, self.branch_why, self.guard, self.keep, self.key_why, self.keyed = "", "", "", None, {}, "", ""
        self.lane, self.lane_rule, self.lane_why, self.profile_name, self.workdir = "", "", "", "", ""


def _preflight(d):
    """The holds and guards before a room exists (the pause, the task row, the task's hold, the lane choice, the carried stage-0 head, the hygiene
    of a finished room that left nothing, the ticked boxes, the onbase check, the project guard, the preflight, the origin check, the shapes
    refresh): the refusal `(body, status)` or None. What the later phases read (`row`, `task_path`, `carried`, `freed`) is left on `d`."""
    task, project, from_scratch, lane_choice, owner = d.task, d.project, d.from_scratch, d.lane_choice, d.owner
    held = _legacy_panel.lane_pause()
    if held:
        left = int((int(held["until"]) - time.time()) // 60)
        return refused_by("paused", "the gateway has no lane that answers - %d min to the reset" % left)

    # Read the tasks fresh: the audit deletes an empty room and dispatches in the same second, and a
    # two-minute-old cache would still show that room as holding the task.
    _legacy_panel._CACHE.pop("dash_tasks", None)
    rows = (_dash_tables.dash_tasks().get(project) or {}).get("open") or []
    row = ([item for item in rows if item["id"] == task] or [None])[0]
    if not row:
        return refused_by("task", "no open task file %s in %s" % (task, project), 404)
    # The dispatcher's own rules for a task a room may not be started on (`task_dispatch_hold`): blocked, a decision asked of a
    # person, parked for the owner. `from_scratch` is the owner's explicit override of a given-up task and is not asked.
    if not from_scratch:
        kind, held = _pageactions.task_dispatch_hold_detail(project, task)
        if held:
            return refused_by("hold", held, code="held", kind=kind)
    if lane_choice:
        offered = agent_lanes(_gateway.litellm_tiers(_legacy_panel.LITELLM, _legacy_panel.litellm_key()))[0]
        if lane_choice not in offered:
            return refused_by("lane", "lane %s is not one a room may be started on (%s)" % (lane_choice[:40], ", ".join(offered) or "none offered"))
    freed = ""
    task_path = os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS", task + ".md")
    # The last stage of a split takes the approved stage-0 head in, whatever the start. Without a known head that still exists it does not
    # start at all (no room is made, so nothing is dropped and nothing loops): the dispatcher holds it on `depends_on`.
    carried = _worktrees.carried_base(project, task)
    if carried and carried["refusal"]:
        _legacy_panel.note_action("dispatch REFUSED: stage-0 test unknown", "%s/%s" % (project, task), carried["refusal"])
        return refused_by("carry", carried["refusal"][:300])
    # Best-effort hygiene, never a gate any more: a room that reached a terminal state and left
    # literally no trace is litter, not a reason to refuse - see dispatch_project_guard() below for
    # what actually blocks a dispatch now. `room_left_nothing()` already restricts itself to
    # finished/error/stopped, so nothing here has to repeat that judgement.
    if row.get("room") and str(row["room"].get("status") or "") in ("finished", "error", "stopped"):
        held_by = str(row["room"].get("cid") or "")
        # The row carries the short id; the API wants the whole one.
        full = held_by
        try:
            for room in _legacy_panel.canvas_rooms(timeout=45):
                if str(room.get("id") or "").startswith(held_by):
                    full = str(room["id"])
                    break
        except Exception:                                          # noqa: BLE001
            full = held_by
        if len(full) > 12 and _worktrees.room_left_nothing(full, task_path):
            try:
                import rigcore.panel.agentwork as agentwork
                with agentwork.deletion_guard(full):
                    agentwork.before_delete(full)
                    _canvas.status_or_raise(_canvas.request("delete", "/conversations/" + full, timeout=60))
                freed = ("room %s was finished and had left nothing - deleted, and the task dispatched "
                         "again" % held_by)
                # Its key goes with it. A key that outlives its room is a second problem, not a solved
                # one: it can still spend, and nothing would ever come back for it.
                if _legacy_panel.room_keys is not None:
                    try:
                        gone = _legacy_panel.room_keys.revoke(full)
                        if gone:
                            _legacy_panel.note_action("room key revoked", full[:8], gone)
                    except Exception as error:                     # noqa: BLE001
                        _legacy_panel.note_action("room key NOT revoked", full[:8], str(error)[:160])
            except Exception as error:                             # noqa: BLE001 - hygiene only, never a refusal
                _legacy_panel.note_action("room NOT deleted (hygiene)", held_by, str(error)[:120])
    if row.get("boxes") and not row.get("todo"):
        return refused_by("ticked", "every box in that file is ticked - it wants a verdict, not a room")
    # The same rule rig-autodispatch obeys (rigcore.onbase, static half: no ServerKit run on this path): a check that
    # cannot be measured is refused before a room is spent on it, with the reason.
    if _legacy_panel._onbase is not None:
        said = _fs.read_text(task_path, 200000, None)
        check_code, check_why = "", ""
        if said is not None:
            check_code, check_why, _mark = _legacy_panel._onbase.dispatch_verdict(project, os.path.join(_legacy_panel.PROJECTS_ROOT, project), said, None,
                                                                    run=False)
        if check_code:
            return refused_by("check", check_why, hold=check_code)
    # rig-dispatch-2026-09-27-the-guard-blocks-on-a-finished-room /
    # rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel: one guard, replacing both the old
    # "room already on it" check above (which used to refuse on ANY room ever tagged with this task,
    # finished or not) and the old one-room-per-project loop below it (which never allowed a second room
    # in a project at all). See dispatch_project_guard()'s own docstring.
    denied = _roomguard.dispatch_project_guard(project, task, str(row.get("recommended_cid") or ""), owner=owner)
    if denied is not None:
        return dict(denied, gate="room"), 409

    # Before asking the canvas for a room: can this project hold one at all? `repo_can_branch` is the
    # blocking half of this and is unchanged; the rest is reported rather than enforced, because a missing
    # guard or a missing docs/TASKS spoils a room's work without making the room impossible.
    blocking, warnings = _worktrees.room_preflight(project)
    if blocking:
        return refused_by("preflight", blocking[0], preflight=blocking + warnings)
    for note in warnings:
        _legacy_panel.note_action("dispatch preflight", project, note)

    # rig-canvas-71: this call always sends `"worktree": True` below, and the vendored resolver that
    # answers it prefers `origin/<default>` unconditionally whenever `origin/HEAD` resolves as a
    # symbolic ref - which for this rig is routinely a fossil, not the source of truth. Make git's own
    # state agree with what is actually current before the request goes out, not after: this is the
    # one moment the check is needed and its cost (a `git fetch`, a couple `git log` calls) is spent
    # right here rather than on every room regardless of whether it asks for a tree.
    if _legacy_panel.rig_origin is not None:
        try:
            origin_check = _legacy_panel.rig_origin.check_and_fix(os.path.join(_legacy_panel.PROJECTS_ROOT, project))
        except Exception as error:                                 # noqa: BLE001 - a git surprise must
            origin_check = {"action": "error", "reason": str(error)[:200]}  # not block dispatch
        _legacy_panel.note_action("origin-check", project, "%s: %s" % (
            origin_check.get("action"), str(origin_check.get("reason") or "")[:160]))
        if origin_check.get("action") == "refuse_diverged":
            return refused_by("origin", "won't dispatch: %s" % origin_check["reason"])
    else:
        _legacy_panel.note_action("origin-check SKIPPED", project, _legacy_panel.RIG_ORIGIN_WHY or "rig_origin not installed")

    # The one moment on this host that knows a room is about to exist, which is why the refresh is
    # here and not on a timer: what the room is given describes the workspace as it is now. Bounded
    # and never fatal - see `refresh_shapes`.
    shapes_ok, shapes_detail = _roomsweeps.refresh_shapes("dispatch %s/%s" % (project, task))
    _legacy_panel.note_action("shapes refreshed" if shapes_ok else "shapes NOT refreshed",
                "%s/%s" % (project, task), shapes_detail)
    d.row, d.task_path, d.carried, d.freed = row, task_path, carried, freed
    return None


def _open_room(d):
    """The room's creation: the agent profile, the lane freed by hygiene, the guard, the destructive `from_scratch` reset, the room spec, the
    canvas create with its retries, the lane and key notes and the canvas's own record of the room. The created conversation id, or the refusal
    `(body, status)`. What the next phase reads (`boxes`, `branch`, `branch_why`, `guard`, `keep`, `key_why`, `keyed`, `lane`, `lane_rule`,
    `lane_why`, `profile_name`, `workdir`) is left on `d`."""
    task, project, from_scratch, lane_choice = d.task, d.project, d.from_scratch, d.lane_choice
    row, task_path, freed = d.row, d.task_path, d.freed
    # One choice of an agent profile (`rigcore.dispatch.profile_for`), from the same data the bridge's rooms use: the task file's own
    # `tools:`, the project's stack, what the project published (`.rig/deploy`) and what ServerKit serves. A name the canvas does not
    # offer degrades to `default`, then to its active profile (`resolve_agent_profile`); only a canvas that names none is a refusal.
    shape = _roomsweeps.published_shape(project)
    served, _served_note = _roomsweeps.serverkit_serves(project)
    chosen, chosen_why = _dispatch.profile_for("task", project, _brief.task_front(task_path)[0], shape=shape, served=served)
    profile, profile_name, profile_why = _dispatch.resolve_agent_profile(chosen)
    if not profile:
        return {"ok": False, "error": "no profile to start with: %s" % profile_why[:120]}, 502
    _legacy_panel.note_action("agent profile chosen", "%s/%s" % (project, task),
                "%s - %s: %s%s" % (profile_name, project, chosen_why, (" (%s)" % profile_why) if profile_why else ""))

    if freed:
        # Fresh again: the room that held it is gone.
        _legacy_panel._CACHE.pop("dash_tasks", None)
    boxes = (" - %d of its %d boxes are still unchecked"
             % (row["todo"], row["boxes"])) if row.get("todo") else ""
    # The guard goes with the room, or the room does not go: a room with no pre_tool_use guard can write into the project's main tree.
    guard = _dispatch.canvas_hooks()
    if guard is None:
        return {"ok": False, "error": ("won't dispatch a room with no pre_tool_use guard: %s cannot be read or has no pre_tool_use hook"
                                       % _worktrees.HOOKS_SOURCE)[:160]}, 409
    # The destructive step is last: every refusal above (guard, preflight, origin, hooks, profile) has passed, so a refused
    # "з нуля" request leaves the branch, its worktree and the tag list exactly as they were.
    if from_scratch:
        # "from a clean base" is the owner's start past the task's hold: what the owner's "clear" lifts is lifted with it (one `cleared_on`), so the
        # new room's fix rounds and the parked-rooms sweep read the same answer the dispatch did; a hold no `cleared_on` lifts stays, and the room is
        # the owner's own (`owner_started` below)
        kind, _held = _pageactions.task_dispatch_hold_detail(project, task)
        if kind and kind not in _parked.NO_CLEAR:
            sha, said = clear_task(project, task, "task cleared (from a clean base)")
            if not sha:
                return {"ok": False, "error": "from a clean base refused: the task file could not be cleared: %s" % said}, 409
        reset_ok, reset_note = _worktrees.reset_task_branch(project, task)
        _legacy_panel.note_action("з нуля" if reset_ok else "з нуля NOT done", "%s/%s" % (project, task), reset_note)
        if not reset_ok:
            return {"ok": False, "error": "\"з нуля\" не пройшло: %s" % reset_note}, 409

    # The room is a spec (`rigcore.dispatch.room_spec`): its profile, its standing instruction (beside the profile, never instead of it),
    # its lane (the task's first rung, else the profile's own), its step limit, its own key and its spend header are decided there, the
    # same for every room the rig makes. The brief is deliberately NOT in the create body: `conversation_service.start_conversation`
    # ends with `send_message(message, True)` whatever `initial_message.run` says, and `switch_llm` is first-write-wins per `usage_id`, so
    # a key installed after the room's first call would silently do nothing. The room is created idle; its lane, key and header are
    # installed; then it is told what the work is.
    lane, lane_why, lane_rule = _attemptlane.attempt_lane_rule(project, task, task_path)
    if lane_choice:
        lane, lane_why, lane_rule = lane_choice, "the lane the owner chose (the task's own rung was %s)" % (lane or "the profile's own lane"), ""
    _legacy_panel.note_action("first rung", "%s/%s" % (project, task), "%s - %s" % (lane or "the profile's own lane", lane_why))
    spec = _dispatch.room_spec(
        "task", "", [project], task=task, agent_profile=profile_name, profile_id=profile, lane=lane, native_tree=True,
        hook_config=guard, key=True, key_required=True, tags={"source": "panel-dispatch", "task": task, "project": project})
    # The canvas cuts the room's worktree itself, under a 30 s timeout of its own; a slow tree makes the create a 5xx and leaves a locked
    # worktree behind. `create_room` retries a 5xx (CREATE_ATTEMPTS), and `sweep_initializing_worktrees` clears what the last attempt
    # leaked before each try. A 4xx is the canvas refusing deliberately.
    def canvas_post(path, body):
        return _legacy_panel.post_json(_legacy_panel.CANVAS + "/api" + path, body, timeout=240)

    def canvas_get(path):
        return _legacy_panel.canvas("/api" + path, timeout=60)
    try:
        created = _dispatch.create_room(
            spec, post=canvas_post, get=canvas_get, keys=_legacy_panel.room_keys, on_retry=lambda attempt: _roomsweeps.sweep_initializing_worktrees(project),
            # ...and the canvas is asked whether it kept the guard - in what it stored (`room_guard_stored`), not in `GET`'s
            # `hook_config`, which is empty for every room until its first message. No guard, no room.
            verify=lambda new_cid: _roomguard.room_guard_stored(new_cid, guard), verify_landed=True)
    except _dispatch.RoomRefused as refused:
        if refused.kind == "key":
            # A keyless room is not a lesser room, it is an unaccountable one - no budget of its own, no rpm limit, and no spend row that
            # names it. `mint` has already retried the generate six times, so the gateway is genuinely unreachable.
            _roomsweeps.drop_room(refused.cid, refused.why)
            return {"ok": False, "error": refused.why[:200]}, 502
        gone = _roomguard.drop_unguarded_room(refused.cid, project, "", [], False)
        _legacy_panel.note_action("room REFUSED: no pre_tool_use guard", "%s/%s" % (project, task),
                    "%s: %s - %s" % (str(refused.cid)[:8], refused.why, gone))
        return {"ok": False, "cid": refused.cid,
                "error": ("won't run a room the canvas stored no guard for: %s (%s)" % (refused.why, gone))[:300]}, 409
    except Exception as error:                                     # noqa: BLE001
        status = getattr(error, "code", None)
        return {"ok": False, "error": ("HTTP Error %s: %s" % (status, getattr(error, "reason", "")) if status else str(error))[:140]}, 502
    cid = str(created.get("id") or "")
    if not cid:
        return {"ok": False, "error": "the canvas created a room and did not say which"}, 502
    keyed, key_why = created.get("keyed") or "", created.get("key_why") or ""
    if not lane_choice and lane and str(lane_why).startswith(_attemptlane.FINAL_WHY):
        try:                                                       # the one final room of a burned task: counted once per version of the file
            _parked.note_final(_legacy_panel.SNAP_DIR, project, task, _parked.task_version(_legacy_panel.SNAP_DIR, project, task), lane, lane_why,
                               room=cid, tried=_parked.tried_before(_legacy_panel.SNAP_DIR, _legacy_panel.PROJECTS_ROOT, project, task))
        except Exception as error:                                 # noqa: BLE001 - the room stands; the cap is read from the next record
            _legacy_panel.note_action("final attempt NOT recorded", cid[:8], str(error)[:120])
    if created.get("rig_lane"):
        _legacy_panel.note_action("room lane", cid[:8], "%s - %s" % (created["rig_lane"], lane_why))
    if keyed:
        _legacy_panel.note_action("room key minted", cid[:8], keyed)
    else:
        _legacy_panel.note_action("room key NOT minted", cid[:8], key_why)

    workdir, branch, was = "", "", {}
    branch_why = "the canvas reported no working directory"
    try:
        info = _legacy_panel.canvas("/api/conversations/%s" % cid, timeout=60)
        workdir = str(((info.get("workspace") or {}).get("working_dir")) or "")
        was = {str(k): str(v) for k, v in (info.get("tags") or {}).items()}
    except Exception:                                              # noqa: BLE001 - the room exists either way
        workdir = ""
    keep = dict(was)
    d.boxes, d.branch, d.branch_why, d.guard, d.keep, d.key_why, d.keyed = boxes, branch, branch_why, guard, keep, key_why, keyed
    d.lane, d.lane_rule, d.lane_why, d.profile_name, d.workdir = lane, lane_rule, lane_why, profile_name, workdir
    return cid


def _tag_and_brief(d, cid):
    """What follows the room's creation: the bridge's plural tags and the spend attribution on the room, the branch (continued, or renamed from
    the native one) and the carried stage-0 head, the room's tags, the brief and its findings, the goal record, the first message, the guard
    check, the run, and the answer `(body, status)` of the whole dispatch."""
    task, project, from_scratch = d.task, d.project, d.from_scratch
    task_path, carried = d.task_path, d.carried
    boxes, branch, branch_why, guard, keep, key_why, keyed = d.boxes, d.branch, d.branch_why, d.guard, d.keep, d.key_why, d.keyed
    lane, lane_rule, lane_why, profile_name, workdir = d.lane, d.lane_rule, d.lane_why, d.profile_name, d.workdir
    # The bridge's own plural spelling, which is what its `tags_recall`/`row_projects` read for a room
    # that has no goal record of its own - and a panel dispatch writes none. Without it
    # `merge_allowed`'s docs-only escape has no project to look a diff up in, so the gate would answer
    # "no run recorded" for every panel-dispatched room whatever the review said (rig-panel-34 (c)).
    keep["projects"] = project[:256]
    # Whether this room can be traced in the spend log, on the room itself. An unattributed room is a
    # fact about the run, and the alternative is a page that cannot tell "cost nothing" from "cost is
    # unknown".
    keep["keyed"] = (keyed or ("no: " + key_why))[:256]
    # rig-canvas-25: rename the native branch before any agent activity - the conversation is
    # still idle here (no `initial_message` went into the create body above, and `run` is not
    # said until the very end of this function), so nothing has committed and no agent has taken
    # a step in this tree yet. Skipped on the shared canonical checkout (own_checkout False) and
    # on anything that is not a real linked worktree (rig-canvas-19's own two failure modes).
    native_branch = ""
    continued_branch = ""
    fresh_branch = ""
    carried_in = False
    fresh_base, base_line = None, ""
    if workdir and _worktrees.own_checkout(workdir, project):
        host_dir = _dispatch_config.canvas_to_host(workdir, _legacy_panel.PROJECTS_ROOT)
        # A real linked worktree's `.git` is a file holding a gitdir pointer. rig-canvas-19's
        # empty-.git failure mode is a directory (a bare `git init`, disconnected from anything) -
        # `isfile` tells the two apart without guessing.
        if os.path.isdir(host_dir) and os.path.isfile(os.path.join(host_dir, ".git")):
            # rig-canvas-25 (follow-up): the worktree the canvas container just cut points at
            # itself using ITS OWN absolute path, which this host cannot resolve - fixed before
            # asking git anything about it.
            _worktrees.worktree_fix_pointer(host_dir, project)
            try:
                current = subprocess.run(
                    ["git", "-c", "safe.directory=" + host_dir, "-C", host_dir,
                     "branch", "--show-current"],
                    capture_output=True, text=True, timeout=20)
                native_branch = (current.stdout or "").strip()
            except Exception:                                      # noqa: BLE001
                native_branch = ""
            if native_branch:
                # rig-panel-2026-09-27 (owner rule): one branch per task. A still-open previous
                # attempt's branch is continued here, in this fresh worktree, exactly like a
                # hand-over - never a second branch for the same task. Only when there is none
                # does this fall back to today's behaviour: mint `rig_branch_name()` and rename
                # the fresh native branch to it.
                # a-re-dispatched-task-inherits-the-broken-branch: an earlier attempt that ended badly
                # is not continued - a new branch name, cut from the working branch or a better checkpoint.
                # "from a clean base" already reset the task's branch to the base: it is continued as it is, never a checkpoint of the abandoned head
                # (rig-panel-2026-10-26-scratch-does-not-start-from-base: f9ace640 started from 7da63aad's checkpoint).
                fresh_base = None if from_scratch else _worktrees.redispatch_base(project, task)
                if fresh_base:
                    continued_branch, continue_note, continue_refusal = "", "", fresh_base["refusal"]
                else:
                    continued_branch, continue_note, continue_refusal = _worktrees.continue_task_branch(
                        project, task, host_dir, native_branch, cid)
                if continue_refusal:
                    # rig-panel-2026-09-27-pie-js-15-got-a-third-branch: a branch DOES exist for
                    # this task and could not be handed to this room - never minting a second one
                    # instead (that is exactly what dispatched a third branch for pie-js-15). The
                    # room the canvas already created is dropped rather than left running on a
                    # branch nobody asked for.
                    gone = _roomguard.drop_unguarded_room(cid, project, workdir, [native_branch], bool(keyed))
                    _legacy_panel.note_action("dispatch REFUSED: could not continue existing branch",
                                "%s/%s" % (project, task), "%s - %s" % (continue_refusal, gone))
                    _roomstops.rig_notify_rooms("%s/%s: %s (room %s dropped: %s)"
                                     % (project, task, continue_refusal, cid[:8], gone))
                    return {"ok": False, "cid": cid, "error": continue_refusal[:300]}, 409
                if continued_branch:
                    _legacy_panel.note_action("room branch continues prior attempt", cid[:8], continue_note)
                else:
                    nice = fresh_branch = _worktrees.rig_branch_name(project, task, cid)
                    try:
                        renamed = subprocess.run(
                            ["git", "-c", "safe.directory=" + host_dir, "-C", host_dir,
                             "branch", "-m", native_branch, nice],
                            capture_output=True, text=True, timeout=20)
                        if renamed.returncode != 0:
                            _legacy_panel.note_action("room branch NOT renamed", cid[:8],
                                        (renamed.stderr or "").strip()[:160])
                    except Exception as error:                          # noqa: BLE001
                        _legacy_panel.note_action("room branch NOT renamed", cid[:8], str(error)[:160])
            if continued_branch:
                # The tree is deliberately left exactly where `continue_task_branch()` put it -
                # `repoint_to_working_branch()` resets to the project's base, which would throw
                # away the one thing continuing the branch was for.
                _legacy_panel.note_action("room base", cid[:8],
                            "left on the continued branch %s, not repointed" % continued_branch)
            else:
                # a-room-is-cut-from-the-working-branch: before the brief, while nothing has run here.
                start = fresh_base
                _legacy_panel.note_action("room base", cid[:8], _legacy_panel.repoint_to_working_branch(
                    project, workdir, cid, ref=(start or {}).get("ref") if (start or {}).get("kind") == "best" else None))
                if start:
                    keep["basenote"] = _legacy_panel.tag_fit(start["line"])
                    base_line = start["line"]
                    _legacy_panel.note_action("room base choice", cid[:8], base_line)
                    _roomstops.rig_notify_rooms("%s/%s: %s" % (project, task, base_line))
            if carried:
                # whatever the tree was started from (the base, a checkpoint, a continued branch): the approved stage-0 head goes in
                state, merge_note = _worktrees.merge_stage0_head(workdir, carried["sha"])
                _legacy_panel.note_action("room stage-0 test", cid[:8], merge_note)
                if state in ("conflict", "fault"):
                    return _worktrees.hold_stage0_carry(project, task, cid, workdir, [] if continued_branch else [fresh_branch or native_branch], bool(keyed),
                                             "the approved stage-0 test of %s cannot be merged into the branch of %s: %s" % (
                                                 task, project, merge_note), fault=state == "fault")
                carried_in = True
                base_line = (base_line + "\n" if base_line else "") + carried["line"]
                keep["basenote"] = _legacy_panel.tag_fit(base_line)
                _roomstops.rig_notify_rooms("%s/%s: %s" % (project, task, carried["line"]))
        else:
            _legacy_panel.note_action("room worktree looks empty", cid[:8],
                        "%s has no .git file of its own - rig-canvas-19's own failure mode; "
                        "branch left unrenamed" % host_dir)
    if carried and not carried_in:                  # no tree of its own to merge into: the room would run without the test it is measured by
        return _worktrees.hold_stage0_carry(project, task, cid, workdir, [], bool(keyed), "the room of %s has no tree of its own to merge the stage-0 test into" % task, fault=True)
    if workdir:
        # Asked of git rather than assumed from the documented shape: the branch is the thing a review
        # will merge, and a guess about it is worse than an empty field.
        branch, branch_why = _roomguard.worktree_branch_why(project, workdir)
        # rig-panel-2026-09-24-an-unguarded-panel-room-does-not-run
        # The listing missed it (f148b92e, 2026-09-23 21:20): ask the tree itself, the way the rename
        # above did, and say what the listing held - a room without this tag never reaches its ending.
        if not branch and _worktrees.own_checkout(workdir, project):
            tree_dir = _dispatch_config.canvas_to_host(workdir, _legacy_panel.PROJECTS_ROOT)
            try:
                asked = subprocess.run(["git", "-c", "safe.directory=" + tree_dir, "-C", tree_dir,
                                        "branch", "--show-current"],
                                       capture_output=True, text=True, timeout=20)
                branch = (asked.stdout or "").strip() if asked.returncode == 0 else ""
                if not branch:
                    branch_why += "; the tree itself named no branch either (%s)" % (
                        (asked.stderr or "").strip()[:100] or "detached")
            except Exception as error:                              # noqa: BLE001
                branch_why += "; the tree could not be asked (%s)" % str(error)[:100]
            _legacy_panel.note_action("room branch %s" % ("from its tree" if branch else "UNKNOWN"), cid[:8],
                        "%s%s" % (branch_why, (" - tagged %s" % branch) if branch else ""))
        keep["workdir"] = workdir[:256]
        if branch:
            keep["branch"] = branch[:256]
    if native_branch:
        keep["nativebranch"] = native_branch[:256]
    try:
        _legacy_panel.post_json(_legacy_panel.CANVAS + "/api/conversations/%s" % cid, {"tags": keep}, method="PATCH", timeout=30)
    except Exception:                                              # noqa: BLE001 - a tag is not worth failing on
        pass

    # rig-canvas-39: the brief is assembled here rather than before the create call, because the two
    # facts it was missing - this room's own working directory and the branch in it - are only known
    # once the canvas has answered and the rename above has run. Nothing else moves with it: the brief
    # was never in the create body (see the comment there) and is not sent until the statement below.
    # The task's findings go to every room of it, not only to an heir of the same branch: the review's open findings on the task's
    # last rejected room, verbatim (`parked.carried_findings`), of the rooms made since the brief last changed. A fresh attempt that was told
    # none of them repeated them (2026-10-10).
    goals, snap = [], _legacy_panel.SNAP_DIR
    try:
        goals = _parked.load_rows(snap)
        carried, source = _parked.carried_findings(goals, project, task, since=_parked.brief_since(snap, project, task))
    except Exception as error:                                     # noqa: BLE001 - the brief goes either way
        carried, source = [], None
        _legacy_panel.note_action("room brief: earlier findings NOT read", cid[:8], str(error)[:160])
    own = bool(carried) and bool(continued_branch) and str(source.get("branch") or "") == continued_branch
    # A room on a branch that already holds work (an heir, a fix round, a resumed task) is told so FIRST, right after WORKDIR: the branch's
    # commits and files, what the review asked and what is left - not the brief of an empty branch with the findings at its very end
    # (room 3059ae98, 2026-10-22: 281 actions, 0 edits). An empty branch has nothing to say: the brief is the same as ever.
    held = ""
    if continued_branch:
        work = _basebranch.branch_work(_basebranch.subprocess_runner(host_dir))
        if work is None or work["ahead"]:
            held = _handover_note.branch_holds(continued_branch, work, carried if own else (), (source or {}).get("_cid") or "")
    brief = _brief.worker_brief(task, project, workdir, branch, task_path, profile_name, boxes, carried=held) + _brief.brief_language()
    if base_line:
        brief += "\n\n" + base_line
    # a branch continued because its red gate's fix round never ran (`worktrees.redispatch_base`, which notes it): the room is told what is red on it first
    red = _worktrees.red_gate_carry(project, task, continued_branch, goals) if continued_branch else ""
    if red:
        brief += "\n\n" + red
    if carried and not (own and held):
        brief += "\n\n" + _handover_note.attempt_sections(carried, source.get("_cid") or "", continued=own)
    if carried:
        _legacy_panel.note_action("room brief carries earlier findings", cid[:8],
                    "%d from %s%s" % (len(carried), str(source.get("_cid") or "?")[:8], " (same branch)" if own else ""))
    if held:
        _legacy_panel.note_action("room brief says what the branch holds", cid[:8], "branch %s" % continued_branch)
    # A goal record, so the bridge's goal watch redrives this room when it stops with an open plan - the way it does every room the bridge
    # makes and every heir of this panel's rooms (a panel room was never redriven: it had a brief and no goal). The record is made from the
    # room's own tags first (`recall_goal` persists them when no file exists), so the objective is added to a record that already knows its
    # branch and task, never to a bare one that would hide them.
    if _legacy_panel._rigcore_records is not None and os.path.isdir(_dispatch_config.SNAP_DIR):
        try:
            _legacy_panel._rigcore_records.recall_goal(cid)
            _legacy_panel._rigcore_records.remember_goal(cid, brief, [project])
            marks = _brief.outcome_marks(task_path)                 # the task's complexity and whether it was planned, kept beside the room's outcome
            if from_scratch:
                # the owner's own start, past the task's hold (the gate above did not ask it): the parked-rooms sweep leaves it running
                # (`review.parkhold._own_work`), the same as a room the owner opened by hand
                marks = dict(marks or {}, owner_started=True)
            if marks:
                _legacy_panel._rigcore_records.update_goal(cid, lambda row: row.update(marks), light=True)
        except Exception as error:                                 # noqa: BLE001 - the room runs either way
            _legacy_panel.note_action("room goal NOT recorded", cid[:8], str(error)[:160])
    else:
        _legacy_panel.note_action("room goal NOT recorded", cid[:8], "no goal-records directory here (RUN_SNAP_DIR in /etc/rig.conf names it)")
    note_mechanisms_of_start(cid, project, task, lane, lane_why, lane_rule)
    _roomguard.stamp_start_head(cid, project, workdir, branch)
    # Last, because everything above has to be true before the agent takes a step. The brief goes in
    # with `run: false` first: that first message is what wires the hooks into the room's live state
    # (`_ensure_plugins_loaded`), so it is the first moment the guard can be seen in force - and the room
    # has still not taken a step. Only then is it told to run.
    # rig-panel-2026-09-24-an-unguarded-panel-room-does-not-run
    try:
        _legacy_panel.post_json(_legacy_panel.CANVAS + "/api/conversations/%s/events" % cid,
                  {"role": "user", "content": [{"type": "text", "text": brief}], "run": False},
                  timeout=240)
    except Exception as error:                                     # noqa: BLE001
        return {"ok": False, "cid": cid, "url": _rooms.CANVAS_UI % cid,
                "error": "room %s was created%s but would not take its brief: %s - it is idle, and "
                         "'continue' on the rooms page will start it"
                         % (cid[:8], " and keyed" if keyed else "", str(error)[:120])}, 502
    unguarded = _roomguard.room_guard_wired(cid, guard)
    if unguarded:
        gone = _roomguard.drop_unguarded_room(cid, project, workdir, [branch, native_branch], bool(keyed))
        _legacy_panel.note_action("room REFUSED: no pre_tool_use guard", "%s/%s" % (project, task),
                    "%s: %s - %s" % (cid[:8], unguarded, gone))
        return {"ok": False, "cid": cid,
                "error": ("won't run a room whose guard is not in force: %s (%s)"
                          % (unguarded, gone))[:300]}, 409
    try:
        _legacy_panel.post_json(_legacy_panel.CANVAS + "/api/conversations/%s/run" % cid, {}, timeout=60)
    except urllib.error.HTTPError as error:
        if error.code != 409:                                      # 409 = already running, which is the goal
            return {"ok": False, "cid": cid, "url": _rooms.CANVAS_UI % cid,
                    "error": "room %s took its brief but would not start: HTTP %s - it is idle, and "
                             "'continue' on the rooms page will start it" % (cid[:8], error.code)}, 502
    except Exception as error:                                     # noqa: BLE001
        return {"ok": False, "cid": cid, "url": _rooms.CANVAS_UI % cid,
                "error": "room %s took its brief but would not start: %s - it is idle, and "
                         "'continue' on the rooms page will start it" % (cid[:8], str(error)[:120])}, 502

    _legacy_panel._CACHE.pop("dash_tasks", None)
    _legacy_panel._CACHE.pop("dash_rooms", None)
    _roomguard.note_room_opened(cid, project, task)
    # rig-core-2026-09-29-step-31: bridge.py and review-server now import OUTCOME_TOOL_SPEC from the
    # one copy rigcore.outcome holds, so there is nothing left for the two to drift apart on - kept as
    # a constant "" (never a deleted key) so a caller reading /api/dash/... sees no shape change.
    return {"ok": True, "cid": cid, "url": _rooms.CANVAS_UI % cid,
            "workdir": workdir, "branch": branch, "branch_why": "" if branch else branch_why,
            "base": base_line,
            "keyed": keyed, "keyed_why_not": key_why,
            "outcome_tool": _outcome.OUTCOME_TOOL, "outcome_tool_drift": "",
            "worktree": _worktrees.own_checkout(workdir, project)}, 200



def dispatch_task(task, project, from_scratch=False, lane_choice="", owner=False):
    """Start one room on one task file. Returns (payload, http status).

    `from_scratch`: the owner's own "з нуля" (clause 3) - never set by anything but an explicit
    request. It does not mint a second branch: `reset_task_branch()` tags the existing one's head
    (never dropping it) and resets it to base, so the ordinary continue-the-branch path below
    still finds and hands out the very same name, now empty.

    `lane_choice`: a lane the owner picked (one of `agent_lanes`, never a paid one); "" leaves the choice to the task's own rung. `owner`: the
    owner's explicit start, which `places.admit` lets past the fix rounds waiting for a lane (`fix_first`) and nothing else.
    """
    d = _Dispatch(task, project, from_scratch, lane_choice, owner)
    refusal = _preflight(d)
    if refusal is not None:
        return refusal

    cid = _open_room(d)
    if isinstance(cid, tuple):
        return cid
    return _tag_and_brief(d, cid)


def profile_lane(profile_id):
    """The lane (`llm_profile_ref`) the agent profile with this id runs on, or ""."""
    try:
        got = _legacy_panel.canvas("/api/agent-profiles", timeout=45)
    except Exception:                                              # noqa: BLE001
        return ""
    for row in (got.get("profiles") or []):
        if str(row.get("id") or "") == str(profile_id):
            return str(row.get("llm_profile_ref") or "").strip()
    return ""


def note_mechanisms_of_start(cid, project, task, lane, lane_why, lane_rule):
    """What decided this room's start, written on its record once it exists (`rigcore.mechtrail`; never changes the start): the loop guard that raised its first rung
    (`attempts.SAME_END`, with the actions-log line) and a whole-first routing of its task (the line was written where the dispatcher decided it, `log` off here)."""
    try:
        if lane_rule == _attempts.SAME_END:
            _mechtrail.fire(_mechtrail.SAME_END, cid, "%s: %s" % (lane or "-", str(lane_why)[:160]))
        whole = _mechtrail.plan_says_whole_first(os.environ.get("AUTODISPATCH_PLAN_DIR", os.path.join(_legacy_panel.STATE_DIR, "plans")), task)
        if whole:
            _mechtrail.fire(_mechtrail.WHOLE_FIRST, cid, "%s/%s: %s" % (project, task, whole), log=False)
    except Exception as error:                                     # noqa: BLE001 - the room starts either way
        _legacy_panel.note_action("room start not traced", str(cid)[:8], str(error)[:120])


def dispatch_lane_for(project="", task=""):
    """(lane, why): the lane a room dispatched on this task would run on - read from the same decisions `dispatch_task` builds its spec
    from: the task's first rung (`first_rung_lane`), else the lane of the agent profile the room would be built from
    (`rigcore.dispatch.profile_for`). With no task named, the canvas's active profile. ("", why) when it cannot be told - and an
    unknown lane is a refusal for the budget gate that asks, which costs nothing."""
    path = os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS", task + ".md") if (project and task) else ""
    if path:
        lane, why = _attemptlane.attempt_lane(project, task, path)
        if lane:
            return lane, why
        served, _note = _roomsweeps.serverkit_serves(project)
        chosen, _chosen_why = _dispatch.profile_for("task", project, _brief.task_front(path)[0], shape=_roomsweeps.published_shape(project), served=served)
        profile_id, name, _why = _dispatch.resolve_agent_profile(chosen)
    else:
        offered, profile_id = _dispatch.agent_profiles(fresh=True)
        name = ([n for n, ident in offered.items() if ident == profile_id] or [str(profile_id)[:8]])[0]
    if not profile_id:
        return "", "the canvas names no agent profile to build the room from"
    lane = profile_lane(profile_id)
    if lane:
        return lane, "the lane of agent profile %r" % name
    return "", "agent profile %r names no llm_profile_ref, so which lane its rooms would call is unknown" % name


def agent_lanes(rows):
    """(the lanes an agent may switch itself to, the paid ones it may with `allow_paid`): the lanes this rig's canvas has a profile for
    (`CANVAS_LANES`) that the gateway lists, and the gateway's own paid lanes. The pay-as-you-go last-chance lane is neither: the
    automatic ladder (code, strong, split, park) never reaches it, so an agent cannot ask for it either; it is reached only by an explicit
    switch (`dispatch.provision_room(lane="last-chance")`, which takes the rung key)."""
    last = _legacy_panel._ladder.LAST_CHANCE_LANE
    listed = {str(row.get("alias") or "") for row in rows}
    # a lane is paid when ANY deployment behind it costs - its `-fbN` fallback links included (`code-fb1` costing makes `code` paid): judged per base lane
    base = _legacy_panel._ladder.base_lane
    paid = sorted(b for b in {base(a) for a in listed} if b != last and any(r.get("costs") and base(r.get("alias")) == b for r in rows))
    lanes = [lane for lane in (_legacy_panel.rigconf.get("CANVAS_LANES", "") or "").split()
             if lane != last and lane not in paid and (not rows or lane in listed)]
    return lanes, paid


def lanes_answer():
    """`GET /api/dash/lanes`: what `conversation-mcp`'s `switch_model` offers an agent - read from the gateway and this rig's own lane list,
    not written into the tool."""
    lanes, paid = agent_lanes(_gateway.litellm_tiers(_legacy_panel.LITELLM, _legacy_panel.litellm_key()))
    return {"lanes": lanes, "paid": paid}


ROOM_KEY_MINT_SECONDS = 12.0     # the mint on the bridge's route: `room_keys.mint` retries up to six times and can run for minutes
ROOM_KEY_DEADLINE = 17.0         # the whole route, under the caller's own wait (`rigcore.dispatch.ROOM_KEY_WAIT`, 20 s)


class BoundedKeys:
    """A `room_keys`-like object whose `mint` gives up after `seconds`. A mint that ends after that is revoked by the thread that made it:
    the caller has already been told "no key" and starts the room on the shared key, so a key minted later would belong to nobody."""
    def __init__(self, keys, seconds):
        self.keys, self.seconds = keys, seconds
        self._lock = threading.Lock()
        self._gave_up = False

    def mint(self, cid, task="", project=""):
        box = {}

        def run():
            try:
                got = self.keys.mint(cid, task, project)
            except Exception as error:                             # noqa: BLE001
                box["error"] = error
                return
            with self._lock:
                if not self._gave_up:
                    box["got"] = got
                    return
            try:
                self.keys.revoke(cid)                              # late: nobody will use it
            except Exception:                                      # noqa: BLE001
                pass
        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        worker.join(self.seconds)
        with self._lock:
            if "got" not in box and "error" not in box:
                self._gave_up = True
                raise TimeoutError("the gateway minted no key within %d s" % int(self.seconds))
        if "error" in box:
            raise box["error"]
        return box["got"]

    def remember(self, *args, **kwargs):
        return self.keys.remember(*args, **kwargs)

    def revoke(self, *args, **kwargs):
        return self.keys.revoke(*args, **kwargs)


def room_key_action(data):
    """`POST /api/dash/room-key` (the bridge, whose container holds no management token): put a room it created idle on its own gateway
    key, its lane and the rig's spend header, with the same `provision_room` the panel's own rooms go through. The key never leaves this
    host: it is minted here, installed by one `switch_llm` here, and kept in the canvas's profile store. Body: cid, lane, task, project."""
    cid = str(data.get("cid") or "")
    if not re.fullmatch(r"[0-9a-fA-F-]{32,36}", cid):
        return {"ok": False, "error": "a room id is needed"}, 400
    lane = str(data.get("lane") or "")
    if lane and _legacy_panel._ladder.base_lane(lane) == _legacy_panel._ladder.LAST_CHANCE_LANE:
        return {"ok": False, "error": "the pay-as-you-go lane is not a room's to ask for: it is reached only by an explicit switch, never by the automatic ladder"}, 400
    if _legacy_panel.room_keys is None:
        return {"ok": False, "error": _legacy_panel.ROOM_KEYS_WHY or "room_keys is not installed on this host"}, 503
    if cid.replace("-", "")[:8] in _legacy_panel.room_keys.by_room():
        return {"ok": True, "keyed": "already keyed", "lane": lane, "key_why": ""}, 200
    # The caller (`rigcore.dispatch.request_room_key`) waits ROOM_KEY_WAIT (20 s) and then starts the room on the shared key. This route
    # must be finished - or have given up - before that: a mint that ends after the caller left must neither switch the room (it has
    # started) nor leave a key behind.
    deadline = time.monotonic() + ROOM_KEY_DEADLINE
    keys = BoundedKeys(_legacy_panel.room_keys, ROOM_KEY_MINT_SECONDS)

    def switch_post(path, body):
        if path.rstrip("/").rsplit("/", 1)[-1] == "switch_llm" and time.monotonic() > deadline:     # the one call that changes the room's LLM
            raise TimeoutError("the caller stopped waiting; the room stays on the shared key")
        return _legacy_panel.post_json(_legacy_panel.CANVAS + "/api" + path, body, timeout=max(5, min(90, int(deadline - time.monotonic()) + 5)))
    try:
        done = _dispatch.provision_room(
            cid, lane, str(data.get("task") or ""), str(data.get("project") or ""), keys=keys, key_required=True,
            get=lambda path: _legacy_panel.canvas("/api" + path, timeout=15),
            post=switch_post, verify_landed=True)
    except _dispatch.RoomRefused as refused:
        return {"ok": False, "error": refused.why[:200]}, 502
    except Exception as error:                                     # noqa: BLE001
        return {"ok": False, "error": str(error)[:200]}, 502
    return dict(done, ok=True), 200


def rekey_before_resume(cid, info):
    """Before a room is resumed: if the gateway no longer holds a key for it (revoked or reaped while it sat in
    `error`), mint one and switch the room onto it with the same `provision_room` a new room goes through.
    "" when nothing was needed or it worked, else the reason. Measured 2026-10-10: cef83df6 was resumed twice
    on its revoked key and ended `LLMAuthenticationError` within seconds each time."""
    if _legacy_panel.room_keys is None:
        return ""
    try:
        held = cid.replace("-", "")[:8] in _legacy_panel.room_keys.by_room()
    except Exception as error:                                     # noqa: BLE001 - a gateway that does not answer is a refusal, not a dropped connection
        return "the gateway is not answering, so the room's key could not be checked and the resume is refused: %s" % str(error)[:160]
    if held:
        return ""
    tags = info.get("tags") or {}
    try:
        _dispatch.provision_room(
            cid, "", str(tags.get("task") or ""), str(tags.get("project") or ""),
            keys=BoundedKeys(_legacy_panel.room_keys, ROOM_KEY_MINT_SECONDS), key_required=True,
            get=lambda path: _legacy_panel.canvas("/api" + path, timeout=15),
            post=lambda path, body: _legacy_panel.post_json(_legacy_panel.CANVAS + "/api" + path, body, timeout=90), verify_landed=True)
    except Exception as error:                                     # noqa: BLE001 - said, and the resume is refused
        return "the room has no live gateway key and a new one could not be put on it: %s" % str(error)[:160]
    return ""


def run_budget_action(data):
    """`POST /api/run-budget` (the bridge, whose container reads neither `/etc/rig.conf`, the runs dir nor the spend token): the run budget's
    answer for a start or a move on `task`, from the one place that can read it. Body: project, task, next_lane, paid, readonly. Answer
    `{ok, hold, reason, budget_on}`: `budget_on` false when the knob is unset on this host (nothing is read or written: the bridge then behaves as
    before). It is `admission.budget_hold_local` - the same `budget.admit_run` every room-opening path asks - so the run record is started here when none
    exists (never when `readonly`) and a run at the ceiling is parked; no other store is written. `paid` says the rung is known to be paid (an
    unreadable spend or task file then holds it, B3); `next_lane` is only echoed by the bridge's cache key. A `probe` asks only whether a budget is set
    (`budget.configured` on the bridge): `{hold: false, budget_on}`, nothing read or written."""
    import rigcore.budget as _budget
    if data.get("probe"):
        return {"ok": True, "hold": False, "reason": "", "budget_on": bool(_budget.is_on())}, 200
    project, task = str(data.get("project") or ""), str(data.get("task") or "")
    if not (re.fullmatch(r"[A-Za-z0-9._-]{1,120}", project) and re.fullmatch(r"[A-Za-z0-9._-]{1,200}", task)):
        return {"ok": False, "error": "a project and a task name are needed"}, 400
    if not _budget.is_on():
        return {"ok": True, "hold": False, "reason": "", "budget_on": False}, 200
    paid, readonly = bool(data.get("paid")), bool(data.get("readonly"))
    why = _legacy_panel._admission.budget_hold_local([project], task, lane_free=(lambda lane: False) if paid else None, paid=paid, readonly=readonly,
                                                         lane=str(data.get("next_lane") or ""))      # an unreadable spend log is judged by the lane the caller asks for, not the run record's next rung
    return {"ok": True, "hold": bool(why), "reason": str(why or "")[:400], "budget_on": True}, 200


def room_switch_action(data):
    """`POST /api/dash/room-switch` (`conversation-mcp`'s `switch_model`): move a running room to a lane the rig offers an agent, with the
    one switch every lane change goes through - the room's own key, the same SDK retry settings, a read-back - and recorded in the
    room's `model_switches` like the ladder's own. Body: cid, lane, reason, allow_paid."""
    cid = str(data.get("cid") or "")
    lane = _legacy_panel._ladder.base_lane(data.get("lane") or "")
    if not re.fullmatch(r"[0-9a-fA-F-]{32,36}", cid):
        return {"ok": False, "error": "a room id is needed"}, 400
    rows = _gateway.litellm_tiers(_legacy_panel.LITELLM, _legacy_panel.litellm_key())
    lanes, paid = agent_lanes(rows)
    costs = lane in paid                                                  # a lane with any paid `-fbN` link is in `paid` (`agent_lanes`)
    if costs and not data.get("allow_paid"):
        return {"ok": False, "error": "%s is a paid lane; pass allow_paid=True if it is really needed, and tell the user that this spends "
                                      "money" % lane}, 400
    if lane not in lanes and lane not in paid:
        return {"ok": False, "error": "unknown lane %r; available: %s" % (lane, ", ".join(lanes))}, 400
    if costs or not _legacy_panel._ladder.lane_is_free(rows, lane):       # the agent moves its own room onto money: the run's budget decides first (it holds, never asks)
        held = _lanes.paid_switch_hold(cid, lane, rows=rows)
        if held:
            return {"ok": False, "held": True, "error": "the run budget holds this switch: %s" % held}, 409
    was = _legacy_panel._ladder.base_lane(_rigcore_room.conversation_model(cid)) or "?"
    if not _lanes.switch_and_verify(cid, lane, key=_legacy_panel.litellm_key()):
        return {"ok": False, "error": "the switch to %s did not take" % lane}, 502
    try:
        _lanes.record_switch(cid, was, lane, str(data.get("reason") or "")[:200], "agent")
    except Exception as error:                                     # noqa: BLE001 - the record never blocks the move
        _legacy_panel.note_action("room switch NOT recorded", cid[:8], str(error)[:160])
    return {"ok": True, "lane": lane, "was": was}, 200


__all__ = ['BoundedKeys', 'ROOM_KEY_DEADLINE', 'ROOM_KEY_MINT_SECONDS', 'agent_lanes', 'clear_task', 'dispatch_gate', 'dispatch_lane_for', 'dispatch_task', 'lanes_answer', 'profile_lane', 'rekey_before_resume', 'room_key_action', 'room_switch_action', 'run_budget_action']
