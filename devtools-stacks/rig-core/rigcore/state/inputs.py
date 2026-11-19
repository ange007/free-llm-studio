"""`rigcore.state.inputs` - every input of the state model, read once per build into one JSON-able bundle.

`gather_inputs(env, prev, cache)` is the only reader of the model. It asks the existing readers (the canvas list, the goal records, the
task files, the parks and holds, the cards, git) and writes nothing: the readers it calls are the ones the pages used, minus their
writes (`owner_hold_detail(..., write=False)`, no `record_outcome`, no `close_task_on_verdict`). Each source is stamped `{at, ok, error, n}`;
a source that fails keeps its last good value (from `prev`) with its old stamp, so one stalled read never empties a page.

The bundle holds no secret: goal records and conversations are copied through a whitelist, and free text is scrubbed on the way in.
`env.canvas_get` and `env.git` are injectable, so a test feeds the same function a directory tree and a stub canvas.

Bundle (`state.VERSION`):

    at, inputs: {name: {at, ok, error, n}}
    rooms: [room row]            one per canvas conversation (the shape `/api/dash/rooms` gives, trimmed to what the model reads)
    goals: {cid: goal view}      the whitelisted fields of the records of the rooms above and of every open task
    projects: {project: {readable, tasks: [row], done_n, stop, automerge, parallel: [limit, safe],
                         git: {readable, name, sha, on_base, staged, open: [ids], done: [ids], reopened: {task: epoch},
                               refs: {heads: {branch: sha}, ahead: {branch: n}, attempts: {tag: sha}}}}}
    owner_hold: {"project/task": {kind, reason}}   edits: {"project/task": the owner's last edit of the brief, epoch}
    audit: {held, held_gave_up}                    the room-outcome-audit's holds
    cards: {cid: {kind, at, touched_at}}           the cards still open
    asks: {cid: ask}  decisions: {cid: pending}  limits  settings  dispatch: {at, rc, decision, code, verdicts: {"p/t": [category, code]}, ledger: [cid8]}
"""
import json
import os
import re
import time
import types
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import rigcore.common.basebranch as _basebranch
import rigcore.common.config as _config
import rigcore.common.editsig as _editsig
import rigcore.common.endfacts as _endfacts
import rigcore.common.filestore as _fs
import rigcore.common.holds as _holds
import rigcore.common.lastevent as _lastevent
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.projectlist as _projectlist
import rigcore.common.projectmode as _projectmode
import rigcore.common.roomburn as _roomburn
import rigcore.common.scrub as _scrub
import rigcore.common.settings as _settings
import rigcore.common.taskfile as _taskfile
import rigcore.panel.decisions as _decisions
import rigcore.panel.inbox as _inbox
import rigcore.panel.stages as _stages
import rigcore.panel.states as _states
import rigcore.state as _state

CANVAS_TIMEOUT = 30
GIT_TIMEOUT = 25
REOPEN_COMMITS = 3000             # the newest commits whose added or renamed task files say when a task last entered the open folder
TASK_READ = 60000                 # characters of a task file read (the boxes are spread through the body)
PROJECT_WORKERS = 4
ROOM_WORKERS = 8

# What a goal record gives the model, and nothing else: a record carries findings, prompts and keys' aliases the model never reads.
GOAL_KEEP = ("task", "project", "branch", "created", "review_of", "inherit_of", "conflict_of", "task_of", "superseded_by", "owner_started",
             "merged", "merged_git", "merged_head", "parked", "handed_over", "task_parked", "stall_gave_up", "abandoned", "ceiling_cut",
             "retired", "closed", "ending", "review_verdict", "review_head", "review_ok", "review_ok_head", "review_rounds", "review_cid",
             "auto_fix_rounds", "check_expect", "check_state", "check_green", "check_cause", "merge_ok", "test_green", "test_head", "merge_asked",
             "left_work_state", "left_work_at", "updated", "validate_ok", "validate_overruled", "review_overruled", "review_strength", "review_second",
             "review_second_head", "automerge_at", "automerge_stopped")
GOAL_TEXT = ("merge_why", "check_line")                                    # kept scrubbed and cut: a human sentence the gate wrote
GOAL_DICTS = ("operator_stopped", "rig_step", "automerge_blocked", "paused_by")   # kept as `{at, why/until/key}` with their text scrubbed
CARD_OPEN = "open"


def host_env(**override):
    """The paths and doors of this host, as review-server and the host scripts resolve them (`/etc/rig.conf`, then the environment, then the default).
    `override` replaces any name: a test names its own directories and its own `canvas_get` / `git`."""
    root = _config.projects_root()
    snap = _config.goal_dir()
    panel = os.environ.get("PANEL_STATE", "/var/lib/review-server")
    env = {"root": root, "snap": snap, "reviews": os.environ.get("REVIEW_DIR", _config.bridge_dir("data", "reviews")), "panel_state": panel,
           "bridge_state": os.environ.get("BRIDGE_STATE", _config.bridge_dir("data", "state.json")),
           "dispatch_state": os.environ.get("AUTODISPATCH_STATE", "/var/lib/rig-autodispatch"),
           "mirror": _config.litellm_mirror(),
           "canvas": _config.rig_setting("CANVAS_URL", "http://localhost:8000").rstrip("/"),
           "canvas_get": None, "git": _endfacts.run_git, "now": time.time}
    env.update(override)
    env = types.SimpleNamespace(**env)
    if env.canvas_get is None:
        env.canvas_get = lambda path, timeout=CANVAS_TIMEOUT: _canvas_fetch(env.canvas, path, timeout)
    return env


def _canvas_fetch(base, path, timeout):
    request = urllib.request.Request(base + path, headers={"User-Agent": "rig-state"})
    session = _config.canvas_session_key()
    if session:
        request.add_header("X-Session-API-Key", session)
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return json.loads(answer.read().decode("utf-8"))


def _beat(env):
    """Tell the producer that the build is still moving (`producer.run_producer` puts `env.beat`; a test or `--once` has none): it pings systemd's watchdog
    when the last ping is old enough. A pass that is slow but moving (a project's git over a loaded NFS) is not a hang; one that stops moving is."""
    beat = getattr(env, "beat", None)
    if beat:
        beat()


def _source(name, fn, prev, now, sources, env=None):
    """Run one reader. Its stamp goes to `sources`; a failure returns the last good value of `prev` (or the reader's empty one). Either way the build moved: `env` beats."""
    try:
        value = fn()
        sources[name] = {"at": now, "ok": True, "error": "", "n": _count(value)}
        return value
    except Exception as error:                                   # noqa: BLE001 - one dead source must not stop the build
        old = ((prev or {}).get("inputs") or {}).get(name) or {}
        sources[name] = {"at": old.get("at") or 0, "ok": False, "error": "%s: %s" % (type(error).__name__, str(error)[:160]), "n": old.get("n") or 0}
        return None
    finally:
        _beat(env)


def _count(value):
    try:
        return len(value)
    except TypeError:
        return 1


# ------------------------------------------------------------------------------------------------------ canvas rooms


def _events(env, cid, limit, extra=""):
    got = env.canvas_get("/api/conversations/%s/events/search?limit=%d&sort_order=TIMESTAMP_DESC%s" % (cid, limit, extra), 25)
    return got.get("items") if isinstance(got, dict) else got


def _fail_of(env, cid):
    """What the canvas says killed the room: `{code, detail, kind, retryable}` ({} when it did not end on an error). The reading of `panel.rooms.room_fail`."""
    event = _lastevent.last_event(_events(env, cid, 30))      # 30: far enough past the rig's tag writes to reach a host stop (`common.hoststop`)
    restart = isinstance(event, dict) and str(event.get("kind")) == "AgentErrorEvent" and _scrub.fail_kind(event.get("error")) == "restart"
    if not isinstance(event, dict) or (str(event.get("kind")) != "ConversationErrorEvent" and not restart):
        return {}
    mark = event.get("classification") if isinstance(event.get("classification"), dict) else {}
    detail = " ".join(str(event.get("detail") or event.get("error") or "").split())[:240]
    return {"code": str(event.get("code") or event.get("kind") or ""), "detail": _scrub.scrub(detail, 240),
            "kind": _scrub.fail_kind("%s %s" % (event.get("code"), detail)), "retryable": True if restart else mark.get("retryable")}


def _pending_of(env, cid):
    """What a room waiting for a confirmation waits on (the last action it took)."""
    items = _events(env, cid, 25, "&kind__eq=ActionEvent") or []
    actions = [e for e in items if isinstance(e, dict) and e.get("kind") == "ActionEvent"]
    if not actions:
        return ""
    action = actions[0].get("action") if isinstance(actions[0].get("action"), dict) else {}
    name = actions[0].get("tool_name") or action.get("kind") or ""
    return _scrub.scrub("%s %s" % (name, action.get("command") or action.get("path") or ""), 160)


def _room_extra(env, cache, conv, status):
    """`(fail, pending, last_step)` of one room, asked only when the status says they exist and cached by `(cid, updated_at)`."""
    cid, stamp = str(conv.get("id") or ""), str(conv.get("updated_at") or "")
    memo = cache.setdefault("room_extra", {})
    hit = memo.get(cid)
    if hit and hit[0] == stamp and hit[1] == status:
        return hit[2]
    fail, pending, step = {}, "", None
    try:
        if status in ("error", "stuck"):
            fail = _fail_of(env, cid)
        if status == "waiting_for_confirmation":
            pending = _pending_of(env, cid)
        if status in _places.SILENT_STATES + ("error",):
            step = _places.last_step(_events(env, cid, 100), conv.get("created_at") or "")
    except Exception:                                            # noqa: BLE001 - not cached: asked again next build
        return fail, pending, step
    memo[cid] = (stamp, status, (fail, pending, step))
    if len(memo) > 1500:
        memo.clear()
    return fail, pending, step


def _canvas_items(env):
    """Every conversation the canvas lists (`places.every_room`, the one room list the pages read too)."""
    return _places.every_room(lambda params: env.canvas_get("/api/conversations/search?" + urllib.parse.urlencode(params), CANVAS_TIMEOUT))


def _tag_on(tags, key):
    return str(tags.get(key) or "").strip().lower() in _places.TRUE_TAGS


def _tag_count(value):
    return int(value) if str(value or "").isdigit() else 0


def _origin(cid, tags, goal, ledger):
    """Who opened the room: `owner` (its record says so, or nothing the rig does names it), `rig` (the dispatcher's ledger, or a lineage the bridge wrote:
    an heir, a reviewer, a fix round), `panel` (a panel dispatch no ledger remembers any more)."""
    if goal.get("owner_started"):
        return "owner"
    if cid[:8] in ledger or any(goal.get(k) for k in ("inherit_of", "task_of", "review_of", "conflict_of")) or tags.get("inheritof") or tags.get("reviewof"):
        return "rig"
    return "panel" if tags.get("source") == "panel-dispatch" else "owner"


def _room_row(env, cache, conv, goal, audit, ledger):
    tags = {str(k): str(v) for k, v in (conv.get("tags") or {}).items()} if isinstance(conv.get("tags"), dict) else {}
    cid, status = str(conv.get("id") or ""), str(conv.get("execution_status") or "").lower()
    fail, pending, step = _room_extra(env, cache, conv, status)
    projects = _places.room_projects(tags.get("project"), tags.get("projects"))
    review_of = tags.get("reviewof") or str(goal.get("review_of") or "")
    task = tags.get("task") or ""
    held = (audit.get("held") or {}).get(cid) or {}
    kind = _places.room_kind(tags, goal)
    return {"cid": cid, "kind": kind, "project": tags.get("project") or (projects[0] if projects else ""), "projects": projects, "task": task,
            "review_of": review_of, "of": review_of or str(goal.get("conflict_of") or ""), "status": status, "queue": _queue_of(conv), "created": str(conv.get("created_at") or ""),
            "updated": str(conv.get("updated_at") or conv.get("created_at") or ""), "last_step": step,
            "workdir": str((conv.get("workspace") or {}).get("working_dir") or tags.get("workdir") or ""), "branch": tags.get("branch") or "",
            "parent": str(conv.get("parent_conversation_id") or "") or tags.get("inheritof") or "", "inherit_of": tags.get("inheritof") or str(goal.get("inherit_of") or ""),
            "origin": _origin(cid, tags, goal, ledger), "has_goal": bool(goal),
            "merged": _mergetruth.tags_merged(tags) or _mergetruth.is_merged(goal), "merge_ok": _tag_on(tags, "mergeok"), "merge_why": _scrub.scrub(tags.get("mergewhy"), 200),
            "merge_code": str(tags.get("mergecode") or ""),
            "reviewed": _tag_on(tags, "reviewok"), "carried_ok": _tag_on(tags, "carriedok"), "check_state": tags.get("checkstate") or "",
            "check_line": _scrub.scrub(tags.get("checkline"), 200), "outcome": tags.get("outcome") or "", "outcome_note": _scrub.scrub(tags.get("outcomenote"), 200),
            "fail_code": fail.get("code") or "", "fail_kind": fail.get("kind") or "", "fail_retryable": fail.get("retryable"), "pending_action": pending,
            "auto_fix_rounds": _tag_count(tags.get("autofixrounds")), "review_rounds": _tag_count(tags.get("reviewrounds")), "review_cid": tags.get("reviewcid") or "",
            "review_verdict": tags.get("reviewverdict") or "", "held": cid in (audit.get("held") or {}), "held_attempts": int(held.get("attempts") or 0),
            "held_gave_up": cid in (audit.get("held_gave_up") or {})}


def _queue_of(conv):
    asked = str((((conv.get("agent") or {}).get("llm") or {}).get("model")) or "")
    return asked.split("/", 1)[1] if asked.startswith("litellm_proxy/") else asked


# ----------------------------------------------------------------------------------------------------- goal records


def _goal_rows(env, cache):
    """`[(cid, record)]` of every goal record. A file is parsed again only when its size or mtime moved (a thousand records are read each build otherwise)."""
    memo, seen, rows = cache.setdefault("goals", {}), set(), []
    try:
        entries = sorted(os.scandir(env.snap), key=lambda e: e.name)
    except OSError as error:
        raise OSError("the goal-records folder is unreadable: %s" % error)
    for entry in entries:
        if not entry.name.endswith(".goal.json"):
            continue
        cid = entry.name[:-len(".goal.json")]
        try:
            stat = entry.stat()
        except OSError:
            continue
        seen.add(cid)
        stamp = (stat.st_mtime_ns, stat.st_size)
        hit = memo.get(cid)
        if not hit or hit[0] != stamp:
            row, status = _fs.read_status(entry.path, None, dict)
            if status != "ok":
                continue
            hit = memo[cid] = (stamp, dict(row, _written_at=stat.st_mtime))      # when the record was last written: the ranking's recency
        rows.append((cid, hit[1]))
    for cid in set(memo) - seen:
        memo.pop(cid, None)
    return rows


def _goal_view(row):
    """The whitelisted fields of one goal record, text scrubbed."""
    out = {key: row[key] for key in GOAL_KEEP if key in row and (row[key] is None or isinstance(row[key], (str, int, float, bool)))}
    out.update({key: _scrub.scrub(row[key], 200) for key in GOAL_TEXT if row.get(key)})
    out["projects"] = sorted(_parked._projects_of(row))
    out["merged_at"] = max([float(r.get("at") or 0) for r in row.get("merge_records") or [] if isinstance(r, dict)] or [0.0])
    out["check_cmd"] = bool(row.get("check_cmd"))
    out["review_findings"] = len([f for f in row.get("review_findings") or [] if isinstance(f, dict)])
    for key in GOAL_DICTS:
        value = row.get(key)
        if key == "rig_step" and isinstance(value, dict):             # {kind: {at, until}}: the model reads only whether a step is in flight
            out[key] = {k: {"until": float(v.get("until") or 0)} for k, v in value.items() if isinstance(v, dict)}
        elif isinstance(value, dict):
            out[key] = {k: (_scrub.scrub(v, 160) if isinstance(v, str) else v) for k, v in value.items() if isinstance(v, (str, int, float, bool))}
    out["fix_coming"] = _fix_coming(row)
    out["written_at"] = float(row.get("_written_at") or 0)        # the record's mtime: the recency `attemptrank` ranks by, as the panel reads it
    return out


def _fix_coming(row):
    """True when the rig itself runs the next round of a room whose review returned changes (`parked.auto_round_coming`); the model adds only "is it the holder"."""
    try:
        return bool(row.get("review_verdict") == "changes" and _parked.auto_round_coming(row, True))
    except Exception:                                            # noqa: BLE001 - unknown is not "the rig will do it"
        return False


# ------------------------------------------------------------------------------------------------- projects and git


def _project_dirs(env):
    """The projects that keep tasks (`panel.stores.project_dirs`: under the root, `libs/` and `components/`): a `docs/TASKS` folder, or the store's
    ref while the copy is missing (`taskfile.is_task_project`, the one predicate)."""
    names = _projectlist.list_projects(env.root, with_containers=True)           # the one definition of a project directory
    return [p for p in names if _taskfile.is_task_project(os.path.join(env.root, p))]


def _task_row(project, name, path, ids, burn):
    try:
        age = (time.time() - os.path.getmtime(path)) / 86400.0
    except OSError:
        age = 0
    body = _fs.read_text(path, TASK_READ)
    meta, rest = _taskfile.parse(body)
    flat = _taskfile.flat(meta) if meta is not None else {}
    field = lambda key: str(flat.get(key) or "").strip()
    task_id = name[:-3]
    stated = field("parent")
    inferred = "" if stated else _inferred_parent(task_id, ids)
    given = (meta or {}).get("assumptions") if isinstance(meta, dict) else None
    assumptions = [" ".join(str(a).split())[:200] for a in given if str(a).strip()] if isinstance(given, list) else []
    words = " ".join(" ".join(line for line in rest.splitlines() if not line.startswith("#")).split())
    return {"id": task_id, "severity": _taskfile.severity(field("severity")) or field("severity") or "?", "age": round(age, 1),
            "todo": body.count("- [ ]"), "boxes": body.count("- ["), "words": len(body.split()), "about": _scrub.scrub(words.split(". ")[0], 200),
            "parent_task": stated or inferred, "parent_inferred": bool(inferred), "depends_on": field("depends_on"), "carried_from": field("carried_from"),
            "rejected_deps": _taskfile.rejected_deps(os.path.dirname(path), field("depends_on")),
            "blocked_on": field("blocked_on"), "kind": field("kind"), "assumptions": assumptions,
            "cleared_on": _taskfile.field(body, "cleared_on"), "rooms_opened": burn.get((project, task_id), {}).get("opened", 0),
            "empty_rooms": burn.get((project, task_id), {}).get("empty", 0)}


_SUFFIX = re.compile(r"^(.*-\d+)[a-z]$")


def _inferred_parent(task_id, ids):
    hit = _SUFFIX.match(task_id or "")
    return hit.group(1) if hit and hit.group(1) in ids else ""


def _ask_vcs(env, root, args, timeout=GIT_TIMEOUT):
    code, out = env.git(root, list(args), timeout)
    return code, out


BASE_NAME_TTL = 60            # seconds a project's base branch is remembered between builds


def _base_name(env, cache, root, project):
    """The project's base branch: the one rule of `rigcore.common.basebranch` (the project's own `.freellm/branch`, the main tree's own branch,
    master, main), asked through `env.git`. It used to look at `main` then `master` alone, so a project worked on `future` was measured against
    a branch the owner does not use. The answer can change (the owner checks another branch out, edits the declaration), so the memo holds for a
    minute, not for the life of the process."""
    memo, now = cache.setdefault("base_name", {}), time.time()
    hit = memo.get(project)
    if hit and now - hit[1] < BASE_NAME_TTL:
        return hit[0]
    name = _basebranch.working_base(lambda args: _ask_vcs(env, root, args))
    if name:
        memo[project] = (name, now)
    return name or ""


def _refs(env, root, base):
    """`(heads, ahead, attempts)` in ONE `for-each-ref`: branch heads, how far each is ahead of the base, and the `attempt/` tags (work the owner threw away)."""
    fmt = "%(refname) %(objectname) %(ahead-behind:refs/heads/" + base + ")"
    code, out = _ask_vcs(env, root, ["for-each-ref", "--format=" + fmt, "refs/heads", "refs/tags/attempt"], 60)
    if code is None or code != 0:
        raise RuntimeError("for-each-ref failed in %s" % os.path.basename(root))
    heads, ahead, attempts = {}, {}, {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        ref, sha = parts[0], parts[1]
        if ref.startswith("refs/heads/"):
            heads[ref[len("refs/heads/"):]] = sha
            if len(parts) >= 3 and parts[2].isdigit():
                ahead[ref[len("refs/heads/"):]] = int(parts[2])
        elif ref.startswith("refs/tags/"):
            attempts[ref[len("refs/tags/"):]] = sha
    return heads, ahead, attempts


def _rev_commit(env, root, rev):
    """The commit a revision `taskfile.place_rev` / `history_rev` named is at: `rev` itself when it is the base's sha the caller holds, the store's
    tip when it is the store. A store that does not resolve raises: this project's task facts are unknown (never "no tasks")."""
    if not _taskfile.uses_store(rev):
        return rev
    code, out = _ask_vcs(env, root, ["rev-parse", "--verify", "--quiet", rev + "^{commit}"])
    if code != 0 or not str(out).strip():
        raise RuntimeError("the task store %s is missing in %s" % (rev, os.path.basename(root)))
    return str(out).strip()


def _on_base(env, cache, root, base, sha):
    """The task files the base commit holds (the store's tip once the project is cut over: `taskfile.place_rev`), `{"open": [...], "done": [...],
    "rejected": [...]}` (`git ls-tree`, kept per revision)."""
    sha = _rev_commit(env, root, _taskfile.place_rev(root, sha))
    key = (root, sha)
    memo = cache.setdefault("ls_tree", {})
    if key not in memo:
        code, out = _ask_vcs(env, root, ["ls-tree", "-r", "--name-only", sha, "--", "docs/TASKS/"], 60)
        if code is None or code != 0:
            raise RuntimeError("ls-tree failed in %s" % os.path.basename(root))
        found = {"open": [], "done": [], "rejected": []}
        for path in out.splitlines():
            if path.startswith("docs/TASKS/done/") and path.endswith(".md") and path.count("/") == 3:
                found["done"].append(path[len("docs/TASKS/done/"):-3])
            elif path.startswith("docs/TASKS/rejected/") and path.endswith(".md") and path.count("/") == 3:
                found["rejected"].append(path[len("docs/TASKS/rejected/"):-3])
            elif path.startswith("docs/TASKS/") and path.endswith(".md") and path.count("/") == 2:
                found["open"].append(path[len("docs/TASKS/"):-3])
        if len(memo) > 60:
            memo.clear()
        memo[key] = found
    return memo[key]


def _reopened(env, cache, root, sha):
    """`{task: epoch}`: when each task file last entered the open folder of the base (added, or moved back from `done/`), read from the history
    at `taskfile.history_rev` (the base's own until the project's history is read from the store)."""
    sha = _rev_commit(env, root, _taskfile.history_rev(root, sha))
    key = (root, sha)
    memo = cache.setdefault("reopen", {})
    if key not in memo:
        code, out = _ask_vcs(env, root, ["log", "--diff-filter=AR", "--name-only", "--format=%x01%ct", "-n", str(REOPEN_COMMITS), sha, "--", ":(glob)docs/TASKS/*.md"], 90)
        if code is None or code != 0:
            raise RuntimeError("git log failed in %s" % os.path.basename(root))
        found, stamp = {}, 0.0
        for line in out.splitlines():
            if line.startswith("\x01"):
                stamp = float(line[1:] or 0)
            elif line.startswith("docs/TASKS/") and line.endswith(".md"):
                found.setdefault(line[len("docs/TASKS/"):-3], stamp)
        if len(memo) > 60:
            memo.clear()
        memo[key] = found
    return memo[key]


def _project_git(env, cache, project, want):
    """The git facts of one project's canonical checkout, `{base, refs, on_base, staged, open, done, reopened}`; `{"readable": False}` when git did not answer."""
    root = os.path.join(env.root, project)
    base = _base_name(env, cache, root, project)
    if not base:
        return {"readable": False, "name": "", "why": "no base branch found"}
    heads, ahead, attempts = _refs(env, root, base)
    sha = heads.get(base, "")
    if not sha:
        return {"readable": False, "name": base, "why": "the base has no head"}
    code, head = _ask_vcs(env, root, ["symbolic-ref", "-q", "--short", "HEAD"])
    staged, _out = _ask_vcs(env, root, ["diff", "--cached", "--quiet"])
    files = _on_base(env, cache, root, base, sha)
    return {"readable": True, "name": base, "sha": sha, "on_base": code == 0 and head.strip() == base, "staged": staged == 1,
            "open": [t for t in files["open"] if t in want], "done": [t for t in files["done"] if t in want],
            "rejected": [t for t in files["rejected"] if t in want],
            "reopened": {t: at for t, at in _reopened(env, cache, root, sha).items() if t in want},
            "refs": {"heads": {b: s for b, s in heads.items() if b in want or b == base}, "ahead": {b: n for b, n in ahead.items() if b in want},
                     "attempts": attempts}}


def _project_entry(env, cache, project, burn, now, want):
    tasks_dir = os.path.join(env.root, project, "docs", "TASKS")
    names = _fs.names(tasks_dir, ".md")
    ids = {n[:-3] for n in names}
    entry = {"readable": os.path.isdir(tasks_dir), "tasks": [_task_row(project, n, os.path.join(tasks_dir, n), ids, burn) for n in names],
             "done_n": len(_fs.names(os.path.join(tasks_dir, "done"), ".md"))}
    carriers = _stages.carriers(entry["tasks"])
    for row in entry["tasks"]:
        row["carried_by"] = carriers.get(row["id"], [])
    entry["stop"] = _project_stop(env, project, now)
    try:
        entry["git"] = _project_git(env, cache, project, want | ids | {r["parent_task"] for r in entry["tasks"]})
    except Exception as error:                                   # noqa: BLE001 - this project's facts are unknown, the others' are not
        entry["git"] = {"readable": False, "name": "", "error": True, "why": "%s: %s" % (type(error).__name__, str(error)[:120])}
    _beat(env)
    return entry


def _project_stop(env, project, now):
    """`{code, who, why}` when the rig opens no room here by itself, else None - the panel's own answer (`common.projectmode.why_no_room`), so the two agree."""
    return _projectmode.why_no_room(project, env.snap, now=now)


def _owner_holds(env, projects, rows, now):
    """`{"project/task": {kind, reason}}` of the tasks the owner must act on (`parked.owner_hold_detail`, read only): parks, caps, the ladder, rejected rooms."""
    parks, out = _parked.read_parks(env.snap), {}
    for project, entry in projects.items():
        for task in entry["tasks"]:
            try:
                cleared = _editsig.cleared_used(env.snap, project, task["id"], task.get("cleared_on"), now, write=False)
                kind, why = _parked.owner_hold_detail(rows, parks, project, task["id"], cleared, env.root, folder=env.snap, now=now, write=False)
            except Exception:                                    # noqa: BLE001 - a store that cannot be read puts no hold on the card
                kind, why = "", ""
            if kind:
                out["%s/%s" % (project, task["id"])] = dict({"kind": kind, "reason": _scrub.scrub(why, 300)}, **_parked.wait_fields(kind, rows, project, task["id"], now))
    return out


# --------------------------------------------------------------------------------------------- the other small stores


def _cards(env, wanted):
    """`{cid: {kind, at, touched_at}}` for the cards still open (`cards/<cid>.json`, `card.state == "open"`), for the rooms in `wanted`."""
    out, folder = {}, os.path.join(env.snap, "cards")
    for cid in sorted(wanted):
        card = (_fs.read_json(os.path.join(folder, cid + ".json"), {}, dict).get("card") or {})
        if str(card.get("state") or "") == CARD_OPEN:
            at = _iso_epoch(card.get("at"))
            out[cid] = {"kind": str(card.get("kind") or ""), "at": at, "touched_at": max(at, _iso_epoch(card.get("resolved_at")))}
    return out


def _iso_epoch(text):
    return _places.epoch(text) or 0.0


def _audit(env):
    """`room-outcome-audit`'s own store: which rooms it holds and which it gave up on."""
    data = _fs.read_json(os.path.join(env.panel_state, "room-audit.json"), {}, dict)
    judged = {task: {k: _scrub.scrub(v, 200) for k, v in (row or {}).items() if k in ("cid", "kind", "next", "claim")}
              for task, row in (data.get("judged") or {}).items() if isinstance(row, dict)}
    told = {task: {k: _scrub.scrub(v, 200) for k, v in (row or {}).items() if k in ("cid", "kind", "claim")}
            for task, row in (data.get("told") or {}).items() if isinstance(row, dict)}
    return {"held": data.get("held") or {}, "held_gave_up": data.get("held_gave_up") or {}, "judged": judged, "told": told}


def _policy(env):
    """`(limits, settings, per-project policy)`: the stuck and quiet minutes, the lane limits, each project's level and room limit."""
    block = _fs.read_yaml(os.path.join(env.mirror, "providers.yaml"), {})
    out = {}
    for project, raw in _settings.projects().items():
        limit, safe = _places.parallel_of(raw)
        out[project] = {"automerge": project in _projectmode.automerging({project: raw}, env.snap), "parallel": [limit, safe]}   # a paused project merges nothing by itself
    return (_states.room_limits(block), {"max_running": _settings.get("rooms.max_running"), "count_reviewers": bool(_settings.get("rooms.count_reviewers"))}, out)


def _dispatcher(env):
    """What the dispatcher's last pass said (`last.json`: its decision and, from step 3, its complete `verdicts` map) and the rooms it opened (`state.json`)."""
    last = _fs.read_json(os.path.join(env.dispatch_state, "last.json"), {}, dict)
    ledger = [str(d.get("cid") or "")[:8] for d in (_fs.read_json(os.path.join(env.dispatch_state, "state.json"), {}, dict).get("dispatched") or []) if isinstance(d, dict)]
    return {"at": float(last.get("at") or 0), "rc": last.get("rc"), "mode": str(last.get("mode") or ""), "decision": str(last.get("decision") or ""),
            "code": str(last.get("code") or ""), "verdicts": last.get("verdicts") if isinstance(last.get("verdicts"), dict) else None,
            "eligible": [e for e in (last.get("eligible") or []) if isinstance(e, dict)][:8], "ledger": [c for c in ledger if c]}


# ---------------------------------------------------------------------------------------------------------- the pass


def gather_inputs(env, prev=None, cache=None, now=None):
    """The bundle of one build. `prev` is the last bundle (a failed source keeps its value), `cache` the producer's memo of git and canvas answers."""
    cache = {} if cache is None else cache
    now = env.now() if now is None else now
    sources, prev = {}, prev or {}
    previous = lambda name, empty: prev.get(name) if prev.get(name) is not None else empty
    started = time.time()
    rows = _source("goal_records", lambda: _goal_rows(env, cache), prev, now, sources, env)
    full = [dict(row, _cid=cid) for cid, row in (rows or [])]
    audit = _source("audit", lambda: _audit(env), prev, now, sources, env) or previous("audit", {"held": {}, "held_gave_up": {}})
    dispatch = _source("dispatcher", lambda: _dispatcher(env), prev, now, sources, env) or previous("dispatch", {"at": 0, "verdicts": None, "ledger": []})
    items = _source("canvas", lambda: _canvas_items(env), prev, now, sources, env)
    goals_by_cid = {cid: row for cid, row in (rows or [])}
    ledger = set(dispatch.get("ledger") or [])
    if items is None:
        rooms = previous("rooms", [])
    else:                                                          # a room's failure, pending question and last step are separate reads: asked side by side
        with ThreadPoolExecutor(max_workers=ROOM_WORKERS) as pool:
            def room_of(item):
                row = _room_row(env, cache, item, goals_by_cid.get(str(item.get("id") or "")) or {}, audit, ledger)
                _beat(env)
                return row
            rooms = list(pool.map(room_of, items))
    burn = _roomburn.of_task(env.snap)
    # what git is asked about, besides the open files: the tasks and the branches a record or a room names
    want = ({str(row.get("task") or "") for _cid, row in (rows or [])} | {r["task"] for r in rooms}
            | {str(row.get("branch") or "") for _cid, row in (rows or [])} | {r["branch"] for r in rooms}) - {""}

    def read_projects():
        names = _project_dirs(env)
        with ThreadPoolExecutor(max_workers=PROJECT_WORKERS) as pool:
            return dict(zip(names, pool.map(lambda p: _project_entry(env, cache, p, burn, now, want), names)))
    projects = _source("projects", read_projects, prev, now, sources, env)
    projects = projects if projects is not None else previous("projects", {})
    for project, entry in projects.items():                         # a project whose git failed is an input error; one with no base branch is only unreadable
        if (entry.get("git") or {}).get("error"):
            sources["git:" + project] = {"at": 0, "ok": False, "error": str(entry["git"].get("why") or ""), "n": 0}
    holds = _source("holds", lambda: _owner_holds(env, projects, full, now), prev, now, sources, env)
    edits = _source("edits", lambda: {k: float(v.get("owner_edit_at") or 0) for k, v in _editsig.read_sig_store(env.snap).items()
                                      if isinstance(v, dict) and v.get("owner_edit_at")}, prev, now, sources, env)
    wanted = {r["cid"] for r in rooms}
    cards = _source("cards", lambda: _cards(env, wanted), prev, now, sources, env)
    asks = _source("asks", lambda: _inbox.asks_from_state(_fs.read_json(env.bridge_state, {}, dict)), prev, now, sources, env)
    decisions = _source("decisions", lambda: _decisions.pending_all(env.reviews, now), prev, now, sources, env)
    policy = _source("policy", lambda: _policy(env), prev, now, sources, env)
    limits, settings, per_project = policy if policy else (previous("limits", _states.room_limits({})), previous("settings", {}), {})
    for project, entry in projects.items():
        entry.update(per_project.get(project) or {"automerge": False, "parallel": [1, False]})
    open_tasks = {(p, t["id"]) for p, e in projects.items() for t in e["tasks"]}
    goals = {cid: _goal_view(row) for cid, row in (rows or [])
             if cid in wanted or any((project, str(row.get("task") or "")) in open_tasks for project in _parked._projects_of(row))}
    bundle = {"version": _state.VERSION, "at": now, "gather_s": round(time.time() - started, 2), "inputs": sources, "rooms": rooms, "goals": goals,
              "projects": projects, "owner_hold": previous("owner_hold", {}) if holds is None else holds,
              "edits": previous("edits", {}) if edits is None else edits, "cards": previous("cards", {}) if cards is None else cards,
              "asks": previous("asks", {}) if asks is None else asks, "decisions": previous("decisions", {}) if decisions is None else decisions,
              "limits": limits, "settings": settings, "dispatch": dispatch, "audit": audit}
    bundle["inputs_ok"] = all(s["ok"] for s in sources.values())
    return clean_bundle(bundle)


def clean_bundle(bundle):
    """The bundle with nothing a key or a token looks like left in it: `scrub.mask_known` over its JSON text (a bot token, a long `sk-` key)."""
    text = json.dumps(bundle, ensure_ascii=False, sort_keys=True, default=str)
    masked = _scrub.mask_known(text)
    return json.loads(masked) if masked != text else bundle
