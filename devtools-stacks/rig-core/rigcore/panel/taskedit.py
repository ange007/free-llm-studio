"""`rigcore.panel.taskedit` - the owner edits a task file from the panel and moves it between proposed, the queue, done and rejected.

`GET /api/dash/task-edit` (`read`) gives the fields the form shows; `POST` (`apply`) writes them. The text edits keep what they do not touch: a
front-matter field is replaced in place (`taskfile.set_fields`; a new one goes at the end), the title is the `# ` line and the goal is everything
under it, boxes and sections included. A change is ONE commit on the project's working branch through a scratch worktree
(`rigcore.split.commit_files`, authored `owner`), never a push; a move is the old path removed and the new one added in the same commit. The route
refuses while a room works the task (`rigcore.panel.working`) before this runs.

Where a task is: `proposed` is `docs/TASKS/proposed/`, `queue` is `docs/TASKS/`, `done` is `docs/TASKS/done/`, `rejected` is `docs/TASKS/rejected/`
(a file in `done/` whose `status:` says rejected reads as rejected too). The owner's "priority" of a task is its `severity`: the one rank the
dispatcher sorts by.
"""
import os
import re

import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.taskfile as _taskfile
from rigcore import _legacy_panel
from rigcore import split as _split

PROPOSED, QUEUE, DONE, REJECTED = "proposed", "queue", "done", "rejected"
STATES = (QUEUE, PROPOSED, DONE, REJECTED)
FOLDER = {PROPOSED: "docs/TASKS/proposed", QUEUE: "docs/TASKS", DONE: "docs/TASKS/done", REJECTED: "docs/TASKS/rejected"}
CLOSED = (DONE, REJECTED, "superseded")                # what a task's own `status:` says once it is closed
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,150}$")
H1 = re.compile(r"^# (.*)$", re.M)
MAX_TITLE, MAX_GOAL, MAX_NOTE = 200, 60000, 1000
AUTHOR = ("owner", "owner@panel")
STATUS = {"no_task": 404, "duplicate": 409, "commit": 409, "target_exists": 409, "unchanged": 400}


def _say(code, **named):
    """`(refusal body, http status)`: `code` is the page's key for its own words (filled from `values`), `error` the same in the language in effect."""
    return {"ok": False, "code": code, "values": {key: str(value) for key, value in named.items()},
            "error": _i18n.t("panel.taskedit." + code, **named)}, STATUS.get(code, 400)


def where(root, task):
    """`[(state, relative path)]` of every file this task id has in the four places (normally one). A file in `done/` that says `status: rejected` is `rejected`."""
    found = []
    for state in (QUEUE, PROPOSED, DONE, REJECTED):
        rel = "%s/%s.md" % (FOLDER[state], task)
        meta = _taskfile.read_flat(os.path.join(root, *rel.split("/")))[0]
        if meta is None and not os.path.isfile(os.path.join(root, *rel.split("/"))):
            continue
        found.append((REJECTED if state == DONE and str((meta or {}).get("status") or "").strip().lower() == REJECTED else state, rel))
    return found


def _fence(text):
    """`(front matter with its fences, the body after it)`; the first part is "" when the text has no front matter."""
    end = text.find("\n---", 3) if text.startswith("---") else -1
    return (text[:end + 4], text[end + 4:]) if end >= 0 else ("", text)


def title_goal(body):
    """`(title, goal)` of a body: the first `# ` line and everything under it, outer blank lines trimmed."""
    found = H1.search(body)
    return (found.group(1).strip(), body[found.end():].strip("\n")) if found else ("", body.strip("\n"))


def with_title_goal(body, title, goal):
    """`body` with the `# ` line set to `title` and what is under it set to `goal`; a `None` leaves that part as it is."""
    found = H1.search(body)
    if not found:
        under = (body.lstrip("\n") if goal is None else goal).strip("\n")
        return "\n# %s\n" % (title or "") + (("\n" + under + "\n") if under else "")
    rest = body[found.end():] if goal is None else (("\n\n" + goal.strip("\n") + "\n") if goal.strip() else "\n")
    return body[:found.start()] + "# %s" % (found.group(1) if title is None else title) + rest


def depends_ids(value):
    """The task ids a `depends_on` value names (a list, or a string split on commas and spaces), in order, without repeats."""
    items = value if isinstance(value, (list, tuple)) else str(value or "").replace(",", " ").split()
    return list(dict.fromkeys(str(item).strip() for item in items if str(item).strip()))


def _known_ids(root):
    """Every task id the project has in any of the four places."""
    return {name[:-3] for state in STATES for name in _fs.names(os.path.join(root, *FOLDER[state].split("/")), ".md")}


def _deps_of(root, task):
    found = where(root, task)
    meta = _taskfile.read_task(os.path.join(root, *found[0][1].split("/")))[0] if found else None
    return depends_ids((meta or {}).get("depends_on"))


def _waits_on_itself(root, task, wanted):
    """True when a chain of `depends_on` from `wanted` leads back to `task`: two tasks that would wait for each other for good."""
    seen, stack = set(), list(wanted)
    while stack:
        current = stack.pop()
        if current == task:
            return True
        if current not in seen:
            seen.add(current)
            stack.extend(_deps_of(root, current))
    return False


def read_form(project, task):
    """`(answer, http status)`: the task as the edit form shows it."""
    if project not in _legacy_panel.known_projects() or not ID_RE.match(str(task or "")):
        return _say("bad_ref")
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    found = where(root, task)
    if not found:
        return _say("no_task")
    state, rel = found[0]
    meta, text = _taskfile.read_task(os.path.join(root, *rel.split("/")), 10 ** 7)
    meta = meta or {}
    flat = _taskfile.flat(meta)
    title, goal = title_goal(_fence(text)[1])
    return {"ok": True, "project": project, "task": task, "state": state, "path": rel, "title": title, "goal": goal,
            "acceptance": flat.get("acceptance", ""), "severity": _taskfile.severity(meta.get("severity")), "depends_on": depends_ids(meta.get("depends_on")),
            "status": flat.get("status", ""), "front_matter": bool(_fence(text)[0]), "severities": list(_taskfile.SEVERITIES), "states": list(STATES),
            "others": sorted(_known_ids(root) - {task}), "duplicate": [s for s, _r in found[1:]]}, 200


def _field_changes(data, meta, root, task):
    """`({front matter field: value}, None)` the request changes, or `({}, (code, named))` for the first thing wrong. A field the request does not carry is not looked at."""
    out, flat = {}, _taskfile.flat(meta)
    if "acceptance" in data and " ".join(str(data.get("acceptance") or "").split()) != " ".join(str(flat.get("acceptance") or "").split()):
        acceptance = " ".join(str(data.get("acceptance") or "").split())
        if not acceptance:
            return {}, ("no_acceptance", {})
        out["acceptance"] = acceptance
    if "severity" in data and str(data.get("severity") or "") != _taskfile.severity(meta.get("severity")):
        severity = _taskfile.severity(data.get("severity"))
        if not severity:
            return {}, ("bad_severity", {"values": ", ".join(_taskfile.SEVERITIES)})
        out["severity"] = severity
    if "depends_on" in data and depends_ids(data.get("depends_on")) != depends_ids(meta.get("depends_on")):
        wanted = depends_ids(data.get("depends_on"))
        unknown = [item for item in wanted if item not in _known_ids(root)]
        if task in wanted:
            return {}, ("self_depends", {})
        if unknown:
            return {}, ("unknown_depends", {"names": ", ".join(unknown[:5])})
        if _waits_on_itself(root, task, wanted):
            return {}, ("cycle", {})
        out["depends_on"] = (wanted if isinstance(meta.get("depends_on"), list) else ", ".join(wanted)) or None     # the shape the file already has
    return out, None


def apply(data):
    """`(answer, http status)`: write the edit (`project`, `task`, and any of `title`, `goal`, `acceptance`, `severity`, `depends_on`) and/or the move
    (`to`: proposed, queue, done or rejected; `note`: the reason a rejection needs, the outcome a closing may carry). One commit."""
    project, task = str(data.get("project") or ""), str(data.get("task") or "")
    if project not in _legacy_panel.known_projects() or not ID_RE.match(task):
        return _say("bad_ref")
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    found = where(root, task)
    if not found:
        return _say("no_task")
    if len(found) > 1:
        return _say("duplicate", names=", ".join("%s (%s)" % (state, rel) for state, rel in found))
    state, rel = found[0]
    meta, text = _taskfile.read_task(os.path.join(root, *rel.split("/")), 10 ** 7)
    meta = meta or {}
    target = str(data.get("to") or state)
    if target not in STATES:
        return _say("bad_target", values=", ".join(STATES))
    title, goal = data.get("title"), data.get("goal")
    was_title, was_goal = title_goal(_fence(text)[1])
    if title is not None:
        title = " ".join(str(title).split())
        if not title or len(title) > MAX_TITLE:
            return _say("bad_title", limit=MAX_TITLE)
        title = None if title == was_title else title
    if goal is not None:
        goal = str(goal).replace("\r\n", "\n")
        if len(goal) > MAX_GOAL:
            return _say("bad_goal", limit=MAX_GOAL)
        goal = None if goal.strip("\n") == was_goal else goal
    changes, refused = _field_changes(data, meta, root, task)
    if refused:
        return _say(refused[0], **refused[1])
    flat = _taskfile.flat(meta)
    note = " ".join(str(data.get("note") or "").split())[:MAX_NOTE]
    if target == REJECTED and state != REJECTED and not note:
        return _say("need_reason")
    if target == QUEUE:                                       # the dispatcher holds a queued task with no acceptance or an unknown severity: refuse it here instead
        if not str(changes.get("acceptance") or flat.get("acceptance") or "").strip():
            return _say("no_acceptance")
        if not _taskfile.severity(changes.get("severity") or meta.get("severity")):
            return _say("bad_severity", values=", ".join(_taskfile.SEVERITIES))
    if target in (DONE, REJECTED):
        if target != state:
            changes["status"] = target
        if note:
            changes["outcome"] = note
    elif target != state and str(flat.get("status") or "").lower() in CLOSED:
        changes.update(status=None, outcome=None)               # taken back out of its closing: it is open again
    head, body = _fence(text)
    if changes and not head:
        return _say("no_front")
    new = _taskfile.set_fields(text, changes) if changes else text
    if title is not None or goal is not None:
        new_head, new_body = _fence(new)
        new = new_head + with_title_goal(new_body, title, goal)
    new_rel = rel if target == state else "%s/%s.md" % (FOLDER[target], task)
    if new_rel != rel and os.path.exists(os.path.join(root, *new_rel.split("/"))):
        return _say("target_exists", path=new_rel)
    if new == text and new_rel == rel:
        return _say("unchanged")
    message = "task: %s %s by the owner" % (task, ("moved %s -> %s" % (state, target)) if new_rel != rel else "edited")
    sha, why = _split.commit_files(root, _legacy_panel.PROJECTS_ROOT, "owner-edit-%s" % task, {new_rel: new} if new_rel == rel else {rel: None, new_rel: new},
                                   message, author=AUTHOR)
    _legacy_panel._CACHE.pop("dash_tasks", None)
    _legacy_panel._CACHE.pop("dash_proposed", None)             # `rigcore.panel.proposed.CACHE_KEY`: the Proposals page and its badge read the folder this may have changed
    if not sha:
        return _say("commit", why=why[:200])
    return {"ok": True, "commit": sha[:12], "state": target, "path": new_rel, "moved": new_rel != rel,
            "changed": sorted([key for key, value in (("title", title), ("goal", goal)) if value is not None] + list(changes))}, 200


__all__ = ["AUTHOR", "DONE", "FOLDER", "PROPOSED", "QUEUE", "REJECTED", "STATES", "apply", "depends_ids", "read_form", "title_goal", "where", "with_title_goal"]
