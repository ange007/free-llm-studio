"""`rigcore.panel.pageactions` - what the page routes of the panel call: the inbox, projects and now answers, the task page answer, the
lists of held and parked tasks, the task split job, and the owner's hold, release and park actions on a task or a project.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). Review-server keeps the
routing table and the token check; each route calls one function here. The pages' own rules live in `rigcore.panel.{inbox,now,
projects,taskpage,taskfile}`, this is the wiring between them and review-server's caches and files."""

import os
import threading
import time

import rigcore.common.basebranch as _basebranch
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.holds as _holds
import rigcore.common.ownerstarts as _ownerstarts
import rigcore.common.parkclose as _parkclose
import rigcore.common.parked as _parked
import rigcore.common.projectmode as _projectmode
import rigcore.common.settings as rig_settings
import rigcore.common.taskdone as _taskdone
import rigcore.common.taskfile as _taskfile
import rigcore.git as _rigcore_git
import rigcore.admission as _admission
import rigcore.merge.breaker as _breaker
import rigcore.panel.roomadmission as _roomadmission
import rigcore.panel.dash_rooms as _dash_rooms
import rigcore.panel.dash_tables as _dash_tables
import rigcore.panel.dispatching as _dispatching
import rigcore.panel.proposed as _proposed
import rigcore.panel.rooms as _rooms
import rigcore.panel.roomstops as _roomstops
import rigcore.panel.states as _states
import rigcore.panel.stores as _stores
import rigcore.panel.taskfix as _taskfix
import rigcore.panel.taskrows as _taskrows
import rigcore.panel.throughput as _throughput
from rigcore import _legacy_panel


def bridge_asks():
    """The questions the bridge holds open for rooms, `{conversation id: question}` (rigcore.panel.inbox reads its
    state file). {} when the bridge has no state here."""
    try:
        return _legacy_panel._rigcore_inbox.asks_from_state(_stores.bridge_state())
    except Exception:                                              # noqa: BLE001 - no bridge, no questions
        return {}


def deciding_now():
    """`{room id: decision being carried out}` (rigcore.panel.decisions): every page that states a task's state reads it."""
    return _legacy_panel._rigcore_decisions.pending_all(_legacy_panel.REVIEW_DIR) if _legacy_panel._rigcore_decisions else {}


def owner_starts_now():
    """`ownerstarts.by_target`: the owner's starts that wait for a free lane (or that the door refused when their lane came), for the inbox."""
    try:
        return _ownerstarts.by_target(_legacy_panel.STATE_DIR)
    except Exception:                                          # noqa: BLE001 - an unreadable queue costs the line, never the inbox
        return {}


def refusals_now():
    """`{room id: refusal}`: the owner's refused actions their cards still show (`rigcore.panel.decisions.refusals_all`), for the inbox."""
    if not _legacy_panel._rigcore_decisions:
        return {}
    try:
        return _legacy_panel._rigcore_decisions.refusals_all(_legacy_panel.REVIEW_DIR, _stores.goal)
    except Exception as error:                                 # noqa: BLE001 - an unread result costs its red line, never the inbox
        _legacy_panel.note_action("decision results NOT read", "-", str(error)[:160])
        return {}


def room_limits_now():
    """The rig's room limits (`states.room_limits` of the policy's `panel:` block), what `/api/now` judges a quiet or stuck room by: every page that states
    a task reads it, so the inbox, projects and the task page say what Now says of a room that says it runs and has said nothing for a day."""
    try:
        return _states.room_limits(_legacy_panel._rigcore_now.read_policy(_legacy_panel.MIRROR))
    except Exception:                                          # noqa: BLE001 - no policy is the default limits
        return None


def inbox_task_closed(project, task):
    """"" or why: the task's file is in docs/TASKS/done/ on the project's base branch or gone from it (`rigcore.common.taskdone`,
    the probe the dispatch and resume gate asks). Asked for a card whose task is not an open row; a minute's answer is kept."""
    def probe():
        try:
            state, why = _rigcore_git.task_done_check(project, task, "", root=os.path.join(_legacy_panel.PROJECTS_ROOT, project))
        except Exception:                                      # noqa: BLE001 - a probe that fails closes nothing
            return ""
        return why if state in _taskdone.CLOSED else ""
    return _legacy_panel.cached("inbox_closed:%s/%s" % (project, task), 60, probe)


def inbox_room_run(cid):
    """`(code, why)` for the inbox: may this room run (`room_run_check`)? A person's click: its card being over does not stop it."""
    return _roomadmission.room_run_check(cid, {"workspace": {"working_dir": _legacy_panel.room_workdirs().get(cid, "")}}, operator=True)


def task_dispatch_hold_detail(project, task):
    """`(kind, sentence)` why no room may be started on the task by hand, else `("", "")`: the dispatcher's own reading of the same file - blocked, a
    decision asked of a person, parked for the owner (`admission.task_hold_detail`, which asks `parked` and `taskfile.person_hold`)."""
    text = _fs.read_text(os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS", task + ".md"), 200000, None)
    if text is None:
        return "", ""
    meta, _body = _taskfile.parse(text)
    fields = _taskfile.flat(meta) if meta is not None else {}
    try:
        return _admission.task_hold_detail(project, task, fields, False, {}, _parked.read_parks(_legacy_panel.SNAP_DIR), _parked.load_rows(_legacy_panel.SNAP_DIR), text,
                                           _taskfile.parent_in_done(os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS"), fields, task))
    except Exception:                                          # noqa: BLE001 - records that cannot be read hold nothing
        return "", ""


def task_dispatch_hold(project, task):
    """"" or why no room may be started on the task by hand (the sentence of `task_dispatch_hold_detail`)."""
    return task_dispatch_hold_detail(project, task)[1]


def inbox_gates():
    """What the inbox's rules ask of this host (`rigcore.panel.inbox`): the task, the room and the dispatch questions."""
    return {"task_closed": inbox_task_closed, "room_run": inbox_room_run, "dispatch_hold": task_dispatch_hold}


def inbox_say_closed(closed):
    """One line on the room's card for each question the inbox stopped showing because its task is done, told once per room."""
    if not closed:
        return
    told = _fs.read_json(_legacy_panel.INBOX_CLOSED_TOLD, {}, dict)
    for item in closed:
        if item["room"] in told:
            continue
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        notes = list(_stores.card(item["room"]).get("notes") or [])
        notes.append({"at": now, "sent": False, "text": "Question closed by the panel: task %s is already done (%s)."
                      % (item["task"], str(item["why"])[:160])})
        try:
            _roomstops._outofsteps_card_write(item["room"], {"notes": notes[-20:]})
        except Exception as error:                             # noqa: BLE001 - the card is not worth a failed page
            _legacy_panel.note_action("inbox card note NOT written", item["room"][:8], str(error)[:120])
            continue
        told[item["room"]] = now
        _legacy_panel.note_action("inbox question closed", item["room"][:8], "%s/%s: %s" % (item["project"], item["task"], item["why"]))
    _fs.write_json(_legacy_panel.INBOX_CLOSED_TOLD, told, ensure_ascii=False, indent=1)


def automerging_now():
    """The projects that merge green work by themselves right now: level `auto-merge` and not paused or held (`common.projectmode.automerging`) - what the
    inbox, the projects page, `/api/now` and the task page read, so none of them promises an automatic merge that a pause has stopped."""
    return _projectmode.automerging(rig_settings.projects(), _legacy_panel.SNAP_DIR)


def rooms_stale_mark(answer):
    """Put the rooms table's stale mark (`stale`, `age_s`, `rooms_error`) on a page answer built from it: the canvas did not answer
    and the rows are the last good ones. A fresh table leaves the answer as it is."""
    rooms = _dash_rooms.dash_rooms() or {}
    if rooms.get("stale") and isinstance(answer, dict):
        answer["stale"], answer["age_s"], answer["rooms_error"] = True, rooms.get("age_s", 0), str(rooms.get("error") or "")
    return answer


def panel_inbox():
    """`GET /api/inbox`: the items whose next actor is the owner (rigcore.panel.inbox). Route wiring only."""
    if _legacy_panel._rigcore_inbox is None:
        return {"error": "rigcore.panel.inbox is not installed on this host: " + _legacy_panel.RIGCORE_NOW_WHY}
    answer = _legacy_panel._rigcore_inbox.inbox_answer(
        _dash_tables.dash_tasks(), bridge_asks(), (_dash_rooms.dash_rooms() or {}).get("rows"),
        automerging_now(), deciding=deciding_now(), gates=inbox_gates(), limits=room_limits_now(), extra=owner_pack_cards() + owner_sync_cards(),
        refusals=refusals_now(), starts=owner_starts_now())
    inbox_say_closed(answer.get("closed"))
    return rooms_stale_mark(answer)


def owner_pack_cards():
    """The owner's toolchain pack cards (rigcore.panel.packforms): a candidate checked green, to admit or not. [] when the module is not here."""
    try:
        import rigcore.panel.packforms as _packforms
        return _packforms.pack_inbox_cards()
    except Exception as error:                                 # noqa: BLE001 - a broken pack store costs its own cards, never the inbox
        _legacy_panel.note_action("pack cards NOT read", "-", str(error)[:160])
        return []


def owner_sync_cards():
    """The owner's sync conflict cards (rigcore.panel.projsync): a bisync unit with files changed on both sides. [] when the module is not here."""
    try:
        import rigcore.panel.projsync as _projsync
        return _projsync.sync_inbox_cards()
    except Exception as error:                                 # noqa: BLE001 - an app host that does not answer costs its own cards, never the inbox
        _legacy_panel.note_action("sync cards NOT read", "-", str(error)[:160])
        return []


def panel_projects():
    """`GET /api/projects`: every project with its open tasks by state (rigcore.panel.projects). Route wiring only: the
    states and the counts are the inbox's own (`inbox_answer`), asked once with the same sources `panel_inbox` reads."""
    if _legacy_panel._rigcore_projects is None:
        return {"error": "rigcore.panel.projects is not installed on this host: " + _legacy_panel.RIGCORE_PROJECTS_WHY}
    return rooms_stale_mark(_legacy_panel._rigcore_projects.projects_answer(
        _dash_tables.dash_tasks(), bridge_asks(), (_dash_rooms.dash_rooms() or {}).get("rows"), automerging_now(),
        deciding=deciding_now(), holds=task_holds_listed(), limits=room_limits_now()))


NOW_FILE = "panel-now.json"      # the last good Now answer, in the goal-records folder: what a restarted panel serves while it builds the first one
NOW_MAX_AGE_S = 6 * 3600         # an older file is not served: the rig it describes is gone


def _now_path():
    return os.path.join(_legacy_panel.SNAP_DIR, NOW_FILE)


def _keep_now(answer):
    """Write the answer of a finished build for the next start; a failed or half answer (an `error` key) is never kept."""
    if isinstance(answer, dict) and not answer.get("error"):
        try:
            _fs.write_json(_now_path(), answer, default=str)
        except (OSError, TypeError, ValueError):
            pass
    return answer


def seed_now_from_disk():
    """Put the last kept Now answer into the panel's warm cache as an expired entry, so the first `/api/now` after a restart is answered at once
    (stale) while the build runs behind it (`cached_warm`). A cold build is 60-70 s on CT 109 (a goal-record read, ~570 git questions on NFS and ~270
    canvas counts per room, measured 2026-11-10) and every ship's own post-check asks for it first. True when something was seeded."""
    path = _now_path()
    try:
        stamp = os.stat(path).st_mtime
    except OSError:
        return False
    if time.time() - stamp > NOW_MAX_AGE_S:
        return False
    value, status = _fs.read_status(path, None, dict)
    if status != "ok" or value.get("error"):
        return False
    with _legacy_panel._CACHE_LOCK:
        if _legacy_panel._CACHE.get("panel_now"):
            return False
        _legacy_panel._CACHE["panel_now"] = (stamp, value)
    return True


def panel_now():
    """`GET /api/now`: what the rig is doing, from the sources the other pages already read (rigcore.panel.now).

    Route wiring only: the sources are handed over as callables, so one that fails costs its own part of the
    answer. Served stale-while-refreshing for 15 s, because every page's badges ask for it.
    """
    if _legacy_panel._rigcore_now is None:
        return {"error": "rigcore.panel.now is not installed on this host: " + _legacy_panel.RIGCORE_NOW_WHY}
    def build():
        answer = _legacy_panel._rigcore_now.now_answer(
            {"rooms": _dash_rooms.dash_rooms, "tasks": _dash_tables.dash_tasks, "queues": _dash_tables.dash_queues, "health": _throughput.dash_health,
             "units": _legacy_panel._rigcore_now.failed_units_here, "marks": _throughput.throughput_audit_marks,
             "asks": bridge_asks, "deciding": deciding_now, "automerge": lambda: automerging_now(),
             "dispatches": lambda: _throughput.throughput_actions_log_dispatches(1),
             "goals": lambda: _rooms.cause_stores()[0],            # the goal records, read once per 5 s: the merges auto-merge has scheduled
             "packcards": owner_pack_cards},                              # the toolchain packs to admit: counted on the badge as the inbox counts them
            _legacy_panel.MIRROR, _legacy_panel.AUTODISPATCH_STATE)
        if isinstance(answer, dict):                                  # `proposed`: the top bar's badge on the Proposals page. Read here, in the build, not per request: its read is
            answer = dict(answer, proposed=_proposed.proposed_count())    # ~5 s once its own cache lapses, and every request after that paid it (2026-11-10)
        return _keep_now(answer)
    answer = _legacy_panel.cached_warm("panel_now", 15, build)
    return dict(answer, holds=task_holds_listed()) if isinstance(answer, dict) else answer


def task_holds_listed():
    """`[{project, task, who, why, since, until, text}]` of the tasks somebody took by hand and has not given back, soonest end first - what `/api/now`
    shows ("taken by <who> until HH:MM UTC - <why>", in the language in effect) and the MCP tool `task_holds` reads. Read afresh (a small file): a release must show at once."""
    held = _holds.read_holds(_legacy_panel.SNAP_DIR)
    return [dict(entry, text=_holds.sentence(entry)) for entry in sorted(held.values(), key=lambda e: float(e.get("until") or 0))]


def task_parks_listed(include_closed=False):
    """`[{project, task, kind, why, cid, branch, at, active, holds, reason, closed, closed_why, closed_at}]`, newest park first - what
    `/api/dash/task-parks` and the MCP tool `parks` read (`rigcore.common.parkclose.list_parks`). `active` is true while the park is what holds
    the task: a park the owner lifted stays in the list as `active: false`; a park whose task is done or gone is `closed` and listed only with
    `include_closed` (`?include_closed=1`). Read-only: nothing is written."""
    return _parkclose.list_parks(_legacy_panel.SNAP_DIR, _legacy_panel.PROJECTS_ROOT, include_closed)


def _task_ref_ok(project, task):
    parts = str(project or "").strip("/").split("/")
    return (1 <= len(parts) <= 2 and all(p not in ("", ".", "..") for p in parts)
            and bool(task) and task == os.path.basename(task) and task not in (".", ".."))


def _room_ref(asked):
    """What a room link names (rigcore.panel.roomref): the room whose task the page opens, the reviewer it came from, or
    why it cannot be resolved. The goal records and the canvas's rows are the two sources of room ids."""
    goal_cids = [n[: -len(".goal.json")] for n in _fs.names(_legacy_panel.SNAP_DIR, ".goal.json")]
    return _legacy_panel._rigcore_roomref.resolve(
        asked, goal_cids, (_dash_rooms.dash_rooms() or {}).get("rows") or [],
        _stores.goal)


def working_rows():
    """The conversations as `rigcore.panel.working` reads them, fresh from the canvas (not the 30 s `dash_rooms` cache: a refusal must see
    a room that started a moment ago)."""
    items = _legacy_panel.canvas_rooms(timeout=30)
    return [{"cid": str(i.get("id") or ""), "status": str(i.get("execution_status") or ""), "project": str((i.get("tags") or {}).get("project") or ""),
             "task": str((i.get("tags") or {}).get("task") or (i.get("title") or "")[:60]), "review_of": str((i.get("tags") or {}).get("reviewof") or "")}
            for i in items]


def task_page_answer(query):
    """`GET /api/dash/task-page?cid=` or `?project=&task=`: (answer, http status)."""
    if _legacy_panel._rigcore_taskpage is None:
        return {"error": "rigcore.panel.taskpage is not installed on this host: " + _legacy_panel.RIGCORE_TASK_WHY}, 501
    one = lambda name: str((query.get(name) or [""])[0])                # noqa: E731
    project, task, cid, reviewer = one("project"), one("task"), one("cid"), ""
    if cid:
        ref = _room_ref(cid)
        if ref["code"]:                       # the page words this in Ukrainian from `code`; `error` is for a script
            named = (ref["reviewer"] or ref["cid"] or cid)[:8]
            return {"error": "no task for this room (%s)" % ref["code"], "code": ref["code"], "room": named}, (
                400 if ref["code"] == "bad_ref" else 404)
        project, task, cid, reviewer = ref["project"], ref["task"], ref["cid"], ref["reviewer"]
    if not _task_ref_ok(project, task):
        return {"error": "which task, in which project?", "code": "no_ref", "room": ""}, 400
    entry = _dash_tables.dash_tasks().get(project) or {}
    rows = entry.get("open") or []
    row = next((r for r in rows if r["id"] == task), {})
    rooms = [r for r in (_dash_rooms.dash_rooms() or {}).get("rows") or [] if r.get("task") == task and (r.get("project") or "") == project]
    current = cid or _legacy_panel._rigcore_taskpage.default_room(row, rooms) or (_legacy_panel.latest_attempt(task) if not rooms else "")
    ids = {r.get("room_id") for r in rooms} | {current}
    goals = {i: _stores.goal(i) for i in ids if i}
    card = _stores.card(current) if current else {}
    live = (_dash_rooms.dash_rooms() or {}).get("rows")
    page = _legacy_panel._rigcore_taskpage.task_page(
        project, task, row, rooms, goals, card, rows, [d.get("id") for d in entry.get("done_recent") or []],
        project in (automerging_now() if _legacy_panel._rigcore_inbox else ()), bridge_asks(), current,
        _taskrows.load_draft(current) if current else {}, _legacy_panel._rigcore_decisions.pending(_legacy_panel.REVIEW_DIR, current) if current else None, reviewer,
        inbox_gates(), _legacy_panel._rigcore_working.task_working(live, project, task), limits=room_limits_now(),
        writing=_legacy_panel._rigcore_working.task_working(live, project, task, writers_only=True),
        refusals={i: got for i in goals for got in [_legacy_panel._rigcore_decisions.last_refusal(_legacy_panel.REVIEW_DIR, i, goals[i])] if got}
        if _legacy_panel._rigcore_decisions else None)
    page["held"] = hold_of(project, task)
    page["fix"] = _taskfix.offer(project, task)                     # "suggest a fix": a draft the readiness check refuses, in a tree the panel commits in
    page["queued"] = _legacy_panel._rigcore_inbox.starts_of(owner_starts_now(), project, task, current) if _legacy_panel._rigcore_inbox else None
    return page, 200


def hold_of(project, task):
    """What holds the task by hand, for the page's Pause/Resume: `{scope: "task"|"project", who, why, since, until, text}` (the task's own hold, else its
    project's - `rigcore.common.holds.active`'s order), or None. Resume on the page gives back the hold of this `scope`."""
    held = _holds.read_holds(_legacy_panel.SNAP_DIR)
    for scope, key in (("task", "%s/%s" % (project, task)), ("project", "%s/%s" % (project, _holds.PROJECT))):
        if key in held:
            return dict({k: held[key].get(k) for k in ("who", "why", "since", "until")}, scope=scope, text=_holds.sentence(held[key]),
                        **({"indefinite": True} if _holds.is_indefinite(held[key]) else {}))
    return None


_SPLIT_JOBS = {}


def task_split_start(project, task):
    """The owner asks for the split again: it runs in a thread (a model call takes minutes), `/api/dash/task-job`
    tells how it went. One job per task at a time."""
    key = "%s/%s" % (project, task)
    job = _SPLIT_JOBS.get(key)
    if job and job["state"] == "running":
        return job
    job = _SPLIT_JOBS[key] = {"id": "%d-%s" % (int(time.time() * 1000), os.urandom(3).hex()), "state": "running",
                              "status": "", "why": "", "stages": []}

    def run():
        try:
            out = _legacy_panel._rigcore_taskfile.resplit(
                os.path.join(_legacy_panel.PROJECTS_ROOT, project), project, task,
                lambda system, user: _legacy_panel._rigcore_split.gateway_complete(_legacy_panel.LITELLM, _legacy_panel.litellm_key(), system, user, task=task),
                _legacy_panel.PROJECTS_ROOT, time.strftime("%Y-%m-%d", time.gmtime()))
            job.update(state="done", status=out["status"], why=str(out.get("why") or "")[:300], stages=out.get("stages") or [])
        except Exception as error:                                 # noqa: BLE001
            job.update(state="failed", status="failed", why=str(error)[:200])
        _legacy_panel._CACHE.pop("dash_tasks", None)
    threading.Thread(target=run, daemon=True, name="split-%s" % task).start()
    return job


def _flag(value):
    """A request's true/false field, which a script may send as the text `true`, `1` or `yes`."""
    return value if isinstance(value, bool) else str(value or "").lower() in ("1", "true", "yes")


def task_hold_action(action, project, task, data):
    """`POST /api/dash/task` `hold` (project, task, who, hours, why; `indefinite` for a pause with no end of its own) / `release` (project, task): a person
    or an agent takes a task by hand and gives it back (`rigcore.common.holds`). A held task gets no room from the dispatcher or the bridge and its running
    rig rooms are paused (`review.parkhold`). Allowed while a room works the task - that is what it is for. (answer, http status)."""
    if action == "release":
        was = _holds.give_back(_legacy_panel.SNAP_DIR, project, task)
        _legacy_panel._CACHE.pop("dash_tasks", None)
        _legacy_panel._CACHE.pop("cause_stores", None)
        return {"ok": True, "released": was}, 200
    entry, why = _holds.hold(_legacy_panel.SNAP_DIR, project, task, data.get("who"), data.get("why"), data.get("hours"), indefinite=_flag(data.get("indefinite")))
    _legacy_panel._CACHE.pop("dash_tasks", None)
    if not entry:
        return {"ok": False, "error": why}, (400 if why.startswith(("who", "which")) else 409)
    return {"ok": True, "hold": entry, "until_text": _holds.until_text(entry), "sentence": _holds.sentence(entry)}, 200


def _project_hold_extra(data):
    """`pause_rooms`, and `except`: the tasks (with their stages and follow-ups) the project hold lets through (`holds.exempt`)."""
    extra = {"pause_rooms": _flag(data.get("pause_rooms"))}
    let = data.get("except")
    let = [let] if isinstance(let, str) else let
    if isinstance(let, list) and any(str(t).strip() for t in let):
        extra["except"] = [str(t).strip()[:200] for t in let if str(t).strip()][:20]
    return extra


def project_hold_action(data):
    """`POST /api/dash/project` `hold` (project, who, hours, why, pause_rooms; `indefinite` for "until I resume", which never writes the project's automation
    level) / `release` (project): stop a whole project - the same hold as a task's
    (`rigcore.common.holds`, task `*`): no gate opens a room in it, and with `pause_rooms` the rig's rooms already running there are paused too
    (`review.parkhold`). A brake: allowed while rooms run. `automerge_reset` (project, who) resets the project's auto-merge breaker
    (`rigcore.merge.breaker`: it tripped when the base went red after an automatic merge, or the owner reverted one); `reset: null` says there
    was none. (answer, http status)."""
    action, project = str(data.get("action") or ""), str(data.get("project") or "")
    if action not in ("hold", "release", "automerge_reset", "to_base"):
        return {"ok": False, "error": "action must be hold, release, automerge_reset or to_base"}, 400
    if not _task_ref_ok(project, "*"):
        return {"ok": False, "error": "which project?"}, 400
    if action == "to_base":
        # the owner's "return the base" for a main tree left on another branch (`dispatcher.eligibility.canon_off_base_hold`): never loses
        # work - a tree with uncommitted changes is refused and named (`basebranch.back_to_base`)
        if project not in _legacy_panel.known_projects():
            return {"ok": False, "error": "no project %s on this rig" % project}, 404
        done, words = _basebranch.back_to_base(os.path.join(_config.projects_root(), project))
        return ({"ok": True, "said": words}, 200) if done else ({"ok": False, "error": words}, 409)
    if action == "automerge_reset":
        return {"ok": True, "reset": _breaker.breaker_reset(_legacy_panel.SNAP_DIR, project, who=str(data.get("who") or "panel"))}, 200
    _legacy_panel._CACHE.pop("dash_tasks", None)
    if action == "release":
        return {"ok": True, "released": _holds.give_back(_legacy_panel.SNAP_DIR, project, _holds.PROJECT)}, 200
    if project not in _legacy_panel.known_projects():
        return {"ok": False, "error": "no project %s on this rig" % project}, 404
    entry, why = _holds.hold(_legacy_panel.SNAP_DIR, project, _holds.PROJECT, data.get("who"), data.get("why"), data.get("hours"),
                             extra=_project_hold_extra(data), indefinite=_flag(data.get("indefinite")))
    if not entry:
        return {"ok": False, "error": why}, (400 if why.startswith(("who", "which")) else 409)
    return {"ok": True, "hold": entry, "until_text": _holds.until_text(entry), "sentence": _holds.sentence(entry)}, 200


def task_owner_action(data):
    """`POST /api/dash/task` for everything but `dispatch`: split again, run whole, record a decision or send back (a
    note), change an assumption; take a task by hand (`hold`) and give it back (`release`). (answer, http status)."""
    action, project, task = str(data.get("action") or ""), str(data.get("project") or ""), str(data.get("task") or "")
    if action not in ("split", "whole", "note", "assume", "hold", "release"):
        return {"ok": False, "error": "action must be dispatch, split, whole, note, assume, hold or release"}, 400
    if not _task_ref_ok(project, task):
        return {"ok": False, "error": "which task, in which project?"}, 400
    if action in ("hold", "release"):
        return task_hold_action(action, project, task, data)
    if _legacy_panel._rigcore_taskfile is None:
        return {"ok": False, "error": "rigcore.panel.taskfile is not installed on this host: " + _legacy_panel.RIGCORE_TASK_WHY}, 501
    if action == "split":
        job = task_split_start(project, task)
        return {"ok": True, "pending": job["id"]}, 200
    sha, why = _legacy_panel._rigcore_taskfile.edit(os.path.join(_legacy_panel.PROJECTS_ROOT, project), project, action, task, _legacy_panel.PROJECTS_ROOT,
                                      time.strftime("%Y-%m-%d", time.gmtime()), index=data.get("index"),
                                      text=data.get("text"), reopen=bool(data.get("reopen")))
    _legacy_panel._CACHE.pop("dash_tasks", None)
    if not sha:
        return {"ok": False, "error": why}, 409
    out = {"ok": True, "commit": sha[:12]}
    if action == "whole":
        body, status = _dispatching.dispatch_task(task, project)
        if not body.get("ok"):         # `code` goes on: a full rig is the owner-start door's to queue (`common.ownerstarts`), as a plain dispatch
            return {"ok": False, "cleared": True, "code": body.get("code") or "", "error": "the split mark is gone, but the dispatch was refused: %s"
                    % body.get("error")}, status
        out["dispatched"] = True
    return out, 200


__all__ = ['_SPLIT_JOBS', '_room_ref', '_task_ref_ok', 'bridge_asks', 'deciding_now', 'inbox_gates', 'inbox_room_run', 'inbox_say_closed', 'inbox_task_closed', 'owner_pack_cards', 'panel_inbox', 'panel_now', 'panel_projects', 'room_limits_now', 'rooms_stale_mark', 'project_hold_action', 'task_dispatch_hold', 'task_hold_action', 'task_holds_listed', 'task_owner_action', 'task_page_answer', 'task_parks_listed', 'task_split_start', 'working_rows']
