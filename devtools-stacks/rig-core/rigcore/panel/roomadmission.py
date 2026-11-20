"""`rigcore.panel.roomadmission` - may a room start or be resumed: the holds on a task, the room-run checks and refusals (a merged room, a gone
tree, a lane that is paused), the grants an admission leaves, and the evidence paths a room may change.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). The one reading of "no further
room on this task" stays `rigcore.admission`; this is the panel's side of it. Review-server's own globals are reached lazily through
`_legacy_panel`, inside a function body."""

import os
import time
import urllib.error
import urllib.parse
import urllib.request

import rigcore.admission as _admission
import rigcore.common.attemptrank as _attemptrank
import rigcore.common.config as _config
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.settings as rig_settings
import rigcore.common.taskdone as _taskdone
import rigcore.common.taskfile as _taskfile
import rigcore.gate.tree as _rigcore_tree
import rigcore.git as _rigcore_git
import rigcore.records as _rigcore_records
import rigcore.panel.roomstops as _roomstops
import rigcore.panel.stores as _stores
from rigcore import _legacy_panel
import rigcore.panel.taskrows as _taskrows


# The room states the canvas uses for "this agent has not stopped" - the same list `dispatch_task`
# refuses a second room on. A running agent settles the question whatever git says.
# rig-panel-confirm: `waiting_for_confirmation` added - a room paused on a decision has not stopped
# either, and reading it as anything else here let `dispatch_task` start a second room on the same
# project while the first only waited on an operator's yes or no.
ACTIVE_ROOM = _places.BUSY_FOR_DISPATCH
ROOM_STEP_TTL = 60
ROOM_STEP_TIMEOUT = 5          # the readers below go room after room: a slow canvas must not stall them
ROOM_STEP_DOWN = 30            # after one failed read the others are not tried for this long


def room_last_step(cid, created=""):
    """Epoch of a room's last activity (`places.last_step`, the one reading shared with rigcore.canvas.room_step: the rig's own tag
    writes do not count, and a page without any falls back to its oldest event, not the room's creation). None when the canvas would
    not answer: the age is then unknown and the room holds. Short timeout, no retry, cached a minute per room - None included."""
    key = "room_step:%s" % cid
    now = time.time()
    with _legacy_panel._CACHE_LOCK:
        hit = _legacy_panel._CACHE.get(key)
        if hit and now - hit[0] < ROOM_STEP_TTL:
            return hit[1]
    value = None
    if now >= _legacy_panel._STEP_DOWN[0]:
        try:
            got = _legacy_panel.canvas("/api/conversations/%s/events/search?limit=100&sort_order=TIMESTAMP_DESC" % cid, timeout=ROOM_STEP_TIMEOUT)
            value = _places.last_step(got.get("items") if isinstance(got, dict) else got, created)
        except Exception:                                              # noqa: BLE001
            _legacy_panel._STEP_DOWN[0] = now + ROOM_STEP_DOWN
    with _legacy_panel._CACHE_LOCK:
        _legacy_panel._CACHE[key] = (now, value)
    return value


def room_is_stale(cid, created=""):
    """`places.stale` for a canvas room: nobody is coming back to it, so it must not hold a task or a project. The canvas is read
    only when the answer needs it (not for a room handed over, parked or with a rig step in flight)."""
    return _places.stale(_stores.goal(cid), lambda: room_last_step(cid, created))


def dispatch_room_holds(status, cid, created, merged=False):
    """True while a room in this state still holds whatever it is attached to - a task, a project - for
    dispatch_task()'s guards. Finished, parked, abandoned and errored rooms hold nothing; a silent one
    holds it only while room_is_stale() says otherwise.

    `merged` (rig-autodispatch-2026-09-27-a-merged-or-superseded-room-still-reads-as-holding-it): a
    room the bridge recorded as merged holds nothing either, whatever its own `status` still says -
    `status` alone already caught pie-js-19's room (`finished`), but a room merged while still `idle`
    or `running` - the ordinary shape of a fast merge right after its own last report - must not hold
    either, and nothing checked the tag before this.
    """
    return _places.room_holds(status, merged, status in _places.SILENT_STATES and room_is_stale(cid, created))


# The panel's side of the one start/resume gate (the rule is rigcore.common.places.admit, the bridge's side is
# rigcore.admission). `run` and `continue` are resumes, and canvas-lane-follow and room-outcome-audit resume through
# them: when a lane hold ended, all seven rooms it had parked came back in one second (2026-10-04, "lanes in use: 7
# of 2"). The canvas shows a resumed room as running only some time later, so a room resumed here counts as a lane
# for ADMIT_GRANT_S - the next request in the same burst must see it.
ADMIT_GRANT_S = 120
_ADMIT_GRANTS = {}                                    # cid -> until


def panel_task_done_refusal(projects, task, replaces="", reviewer=False, branch="", merged=False):
    """None when `task` is not done on the project's base branch, else a refusal dict (`code` task_done, `error`). The panel's
    side of `rigcore.common.taskdone`: it reads the project's repository on this host (PROJECTS_ROOT), where the bridge asks the
    canvas shell. A reviewer or resolver, and a room whose own work is merged (it is the one that closed the task), are exempt;
    so is a room whose own `branch` the base already contains (`taskdone.OWN`)."""
    project = next((p for p in (projects or []) if p), "")
    if reviewer or merged or not project or not task:
        return None
    try:
        state, why = _rigcore_git.task_done_check(project, task, branch, root=os.path.join(_legacy_panel.PROJECTS_ROOT, project))
    except Exception:                                          # noqa: BLE001 - a probe that fails stops nothing
        return None
    if state not in _taskdone.CLOSED:
        return None
    return {"code": "task_done", "project": project, "limit": 0, "rooms": [{"cid": "", "status": "task done"}],
            "error": _taskdone.task_sentence(project, task, why, state)}


def recommended_of_tasks(tasks_wanted):
    """`{task: cid}`: the attempt `pick_recommended_attempt` names among the records of each task in `tasks_wanted` (the card the owner
    sees for it), for `rigcore.admission.fix_round_startable`. Only the records of those tasks are measured, not the whole list
    `tasks()` builds; a task with one attempt needs no ranking and is left out."""
    if not tasks_wanted:
        return {}
    group_of = {}
    for args in _legacy_panel.raw_rows():
        row = args[1]
        if row.get("task") in tasks_wanted and not row.get("review_of"):
            group_of.setdefault(row["task"], []).append(args)
    return {task: _attemptrank.pick_recommended_attempt([_taskrows.item_of(*args) for args in group])["cid"]
            for task, group in group_of.items() if len(group) > 1}


def admit_room(projects, task, replaces="", reviewer=False, owner=False, recommended_cid="", items=None, branch="", merged=False):
    """None when a room may start or resume now, else places.admit's refusal dict plus `error` (one English sentence).
    A canvas that cannot be read refuses nothing: the call that follows needs the same canvas and fails by itself.
    A task already done on the base branch is refused first (`panel_task_done_refusal`) - every dispatch, `run` and `continue` comes here."""
    done = panel_task_done_refusal(projects, task, replaces, reviewer, branch, merged)
    if done:
        return done
    if items is None:
        try:
            items = _legacy_panel.canvas_rooms(timeout=45)
        except Exception:                                          # noqa: BLE001
            return None
    now = time.time()
    for key in [k for k, until in _ADMIT_GRANTS.items() if until <= now]:
        _ADMIT_GRANTS.pop(key, None)
    rows = []
    for room in items:
        cid = str(room.get("id") or "")
        status = str(room.get("execution_status") or "")
        row = _places.room_row(room, status in _places.SILENT_STATES and bool((room.get("tags") or {}).get("project")
                                                                              or (room.get("tags") or {}).get("projects"))
                               and room_is_stale(cid, str(room.get("created_at") or "")))
        if cid in _ADMIT_GRANTS:
            row.update(lane=True, holds=True)
        if recommended_cid and row["task"] == task and cid[:8] != recommended_cid:
            row["holds"] = False                       # superseded: not this task's recommended attempt
        if row["holds"] and _legacy_panel.room_holds_nothing_why(cid, room):
            row["holds"] = False                       # its card is over, its task is in done/ or its tree is gone: nothing left to do there
        rows.append(row)
    waiting = []
    if not (replaces or reviewer or owner):                    # finishing reviewed work comes before a new room
        try:
            waiting = [w for w in _parked.waiting_rounds(_parked.load_rows(_legacy_panel.SNAP_DIR))
                       if not _admission.room_holds_nothing_why(_legacy_panel._rigcore_records.peek_goal(w["cid"], _legacy_panel.SNAP_DIR) or {}, None,
                                                                        next(iter(w.get("projects") or []), ""), w.get("task") or "", "", _legacy_panel.PROJECTS_ROOT)]
            recommended = recommended_of_tasks({w["task"] for w in waiting if w.get("task")})
            policy = rig_settings.projects()                   # the places counted below, the very rows `admit` is given
            waiting = [w for w in waiting if _admission.fix_round_startable(w, recommended, root=_legacy_panel.PROJECTS_ROOT, rooms=rows, policy=policy)[0]]
            waiting = _admission.fix_rounds_that_reserve(waiting, rows)         # a round of a long-idle room runs when a lane frees, it keeps none
        except Exception:                                      # noqa: BLE001
            waiting = []
    refusal = _places.admit(rows, projects, task, rig_settings.projects(), rig_settings.get("rooms.max_running"),
                            rig_settings.get("rooms.count_reviewers"), replaces=replaces, reviewer=reviewer, owner=owner,
                            waiting=waiting)
    if not refusal:
        return None
    named, code, first = _places.named(refusal), refusal["code"], refusal["rooms"][0]
    first.setdefault("status", "waiting for a lane")
    if code == "fix_first":
        refusal["error"] = ("the free lane is needed by the fix round(s) waiting for it (%s): finishing reviewed work "
                            "comes before a new task" % named)
    elif code == "full":
        refusal["error"] = "the rig's lanes are full: %d of %d are working (%s)" % (len(refusal["rooms"]), refusal["limit"], named)
    elif code == "on_it":
        refusal["error"] = "room %s is already on it (%s)" % (str(first["cid"])[:8], first["status"])
    elif code == "limit":
        refusal["error"] = "room(s) %s already working in %s (limit %d)" % (named, refusal["project"], refusal["limit"])
    else:
        refusal["error"] = ("room %s is already working in %s (%s) - not marked parallel-safe"
                            % (str(first["cid"])[:8], refusal["project"], first["status"]))
    return refusal


def room_run_check(cid, info, operator):
    """`(code, why)`: `("", "")` when the room may run, else `no_tree` (its working directory is gone) or `ended` (its card is over)
    with the sentence. THE panel-side read of `rigcore.gate.tree.room_may_run`: the resume endpoints, the answer endpoint and the
    inbox's `on`/`off` of its actions all ask it, so a button is off exactly when the endpoint it calls would refuse. The working
    directory is the canvas record's, else the goal record's tree and project; it is read on this host's disk, never repaired."""
    tags = info.get("tags") or {}
    where = str(((info.get("workspace") or {}).get("working_dir")) or tags.get("workdir") or "")
    try:
        held = (_legacy_panel._rigcore_records.peek_goal(cid, _legacy_panel.SNAP_DIR) if _legacy_panel._rigcore_records is not None else None) or {}
        if not where and held.get("worktree") and held.get("projects"):
            # `<tree>/<leaf>`, never `<tree>/<project>`: for components/* and libs/* the latter names a directory that never existed, and the
            # inbox greyed out "continue" as "its tree is gone" on rooms whose tree stood (2026-10-25: d793857c, 6d1c6ec6)
            where = _rigcore_records.tree_checkout(str(held["worktree"]), str(held["projects"][0]))
        where = _config.canvas_to_host(where, _legacy_panel.PROJECTS_ROOT)
        ok, why = _rigcore_tree.room_may_run(cid, held, tags, operator=operator, local_dir=where)
    except Exception:                                          # noqa: BLE001 - a check that cannot read refuses nothing
        return "", ""
    if ok:
        return "", ""
    return ("no_tree" if "is gone" in why else "ended"), why


def room_run_refusal(cid, info, caller=None):
    """None when the room's card is open and its tree is there, else a refusal dict (`code` ended or tree, `error`). The panel's
    side of `rigcore.gate.tree.room_may_run`, the one predicate every resume asks (the bridge asks it through `admission`):
    this is the endpoint rig-autodispatch, room-outcome-audit and canvas-lane-follow all POST to, so one check here covers
    them. A person's own click skips the card reading (their call), never the tree one. Read on this host's disk, no repair."""
    code, why = room_run_check(cid, info, operator=not _roomstops._is_automatic(caller))
    return {"code": "tree" if code == "no_tree" else "ended", "error": why} if code else None


def ask_room_refusal(cid, caller=None):
    """None when an answer can reach the room (it is working, or may be resumed), else `{code, error}`: the room's conversation is
    gone, its tree is gone or its card is over. The answer endpoint's side of `room_run_check`."""
    try:
        info = _legacy_panel.canvas("/api/conversations/%s" % cid, timeout=30)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {"code": "room_gone", "error": "this room's own conversation is gone: nobody can read the answer"}
        return None
    except Exception:                                          # noqa: BLE001 - a canvas that cannot be read refuses nothing
        return None
    if str(info.get("execution_status") or "") in ("running", "idle", "waiting_for_confirmation"):
        return None
    return room_run_refusal(cid, info, caller)


def admit_existing_room(cid, info, caller=None):
    """admit_room for a room that exists (`info` is its canvas record): the question `run` and `continue` ask. A room that may
    not run at all (`room_run_refusal`: its card is over, its tree is gone) is refused before any lane is considered."""
    refusal = room_run_refusal(cid, info, caller)
    if refusal:
        return refusal
    tags = info.get("tags") or {}
    projects = [p for p in str(tags.get("projects") or tags.get("project") or "").split(",") if p]
    merged = _mergetruth.tags_merged(tags)
    return admit_room(projects, str(tags.get("task") or ""), replaces=cid, reviewer=bool(tags.get("reviewof")),
                      branch=str(tags.get("branch") or ""), merged=merged)


# rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel: the "evidence paths" of a task (what the
# overlap check compares) are read by `taskfile.evidence_paths`, shared with rig-autodispatch.
def task_evidence_paths(project, task):
    """Path-like tokens named in a task file's own `evidence:` field and its title - [] when the file
    is unreadable or names none, which the caller must treat as "an unknown overlap", never as "no
    overlap" (rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel's own rule: "a task with
    no evidence paths counts as overlap"). Also its `files:`, and a split stage with none of its own inherits its
    parent's (`taskfile.evidence_paths`, the one reader review-server and rig-autodispatch share)."""
    return _taskfile.evidence_paths(os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS"), task)


def _path_overlaps(a, b):
    """True when path `a` and path `b` name the same file, or one is a directory the other sits under -
    either direction, since an evidence path may be a whole directory and a changed file a leaf under it."""
    a, b = str(a).strip("/"), str(b).strip("/")
    if not a or not b:
        return False
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def _room_worktree_changed_files(workdir):
    """Uncommitted edits to tracked files, plus untracked files, in a room's own worktree - `git diff
    --name-only HEAD` union `git ls-files --others --exclude-standard` - or None when this worktree
    cannot be trusted (no workdir, `.git` is not a worktree link, or git refuses it), which the caller
    must treat as "overlap not disproved".

    a-running-rooms-uncommitted-edits-escape-the-overlap-guard: a room does not commit while it works -
    the bridge commits its tree only at the ending - so `branch_changed_files()`'s old committed-only
    diff showed almost nothing for a room still running, and a second room could start on the very
    files the first was mid-edit on. `workdir` is the canvas's own `/workspace/...` tag; this host
    mounts the same tree under PROJECTS_ROOT - the same swap `branch_holds_work()` and `room_tree()`
    already use for the same reason."""
    if not workdir:
        return None
    here = _config.canvas_to_host(workdir, _legacy_panel.PROJECTS_ROOT)
    if not os.path.isfile(os.path.join(here, ".git")):
        return None                                 # a linked worktree's `.git` is a file, not a directory
    if not _legacy_panel.git_ok_in(here, "rev-parse", "--is-inside-work-tree", timeout=20):
        return None
    dirty = _legacy_panel.git_in(here, "diff", "--name-only", "HEAD", timeout=45)
    untracked = _legacy_panel.git_in(here, "ls-files", "--others", "--exclude-standard", timeout=45)
    return {line.strip() for line in (dirty + "\n" + untracked).splitlines() if line.strip()}


def branch_changed_files(project, branch, workdir=""):
    """The union of `git diff --name-only <base>..<branch>` in the project's own checkout and, when
    `workdir` names a room still working, its own worktree's uncommitted and untracked files. None when
    this cannot be told - no branch, no base, or `workdir` names a worktree that cannot be trusted -
    which the caller must treat as "overlap not disproved", never as "no files change".

    Prefers `git diff --name-only $(git merge-base <base> <branch>)..<branch>`, so a base that has moved
    on since the branch was cut does not pull in files the branch never touched; falls back to the
    plain two-dot range (`<base>..<branch>`) when `merge-base` itself fails."""
    if not project or not branch:
        return None
    if not _legacy_panel.git_ok(project, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch):
        return None
    base = _legacy_panel.base_branch(project)
    if not base or not _legacy_panel.git_ok(project, "rev-parse", "--verify", "--quiet", "refs/heads/" + base):
        return None
    merge_base = _legacy_panel.git(project, "merge-base", base, branch, timeout=30).strip()
    if merge_base:
        out = _legacy_panel.git(project, "diff", "--name-only", "%s..%s" % (merge_base, branch), timeout=45)
    else:
        out = _legacy_panel.git(project, "diff", "--name-only", "%s..%s" % (base, branch), timeout=45)
    changed = {line.strip() for line in out.splitlines() if line.strip()}
    if workdir:
        worktree_changed = _room_worktree_changed_files(workdir)
        if worktree_changed is None:
            return None                             # unreadable/broken worktree: overlap not disproved
        changed |= worktree_changed
    return sorted(changed)


__all__ = ['ACTIVE_ROOM', 'ADMIT_GRANT_S', 'ROOM_STEP_DOWN', 'ROOM_STEP_TIMEOUT', 'ROOM_STEP_TTL', '_ADMIT_GRANTS', '_path_overlaps', '_room_worktree_changed_files', 'admit_existing_room', 'admit_room', 'ask_room_refusal', 'branch_changed_files', 'dispatch_room_holds', 'panel_task_done_refusal', 'recommended_of_tasks', 'room_is_stale', 'room_last_step', 'room_run_check', 'room_run_refusal', 'task_evidence_paths']
