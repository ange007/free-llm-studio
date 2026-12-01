"""`rigcore.panel.taskedit` - the owner edits a task file from the panel and moves it between proposed, the queue, done and rejected.

`GET /api/dash/task-edit` (`read`) gives the fields the form shows; `POST` (`apply`) writes them. The text edits keep what they do not touch: a
front-matter field is replaced in place (`taskfile.set_fields`; a new one goes at the end), the title is the `# ` line and the goal is everything
under it, boxes and sections included. The fields a room verifies its work by are edited here too (2026-11-02: two agents could fix 7 of 45
not-ready drafts through a door without them, most findings being in `evidence`): `evidence` (a list), `files`, `check`; the answer says what the readiness check reads in the file as written. A change is ONE commit - on the project's working branch through a scratch worktree (`rigcore.split.commit_files`, authored `owner`) until the project is cut over, and in the task store (`rigcore.common.taskstore`, design C1) after it, with the blob the form was built from as the expected one. Never a push; a move is the old path removed and the new one added in the same commit. The route refuses while a room works the task (`rigcore.panel.working`) before this runs.

Where a task is: `proposed` is `docs/TASKS/proposed/`, `queue` is `docs/TASKS/`, `done` is `docs/TASKS/done/`, `rejected` is `docs/TASKS/rejected/`
(a file in `done/` whose `status:` says rejected reads as rejected too). The owner's "priority" of a task is its `severity`: the one rank the
dispatcher sorts by.

A move INTO the queue is the one door the readiness check guards (`rigcore.common.taskready`, owner 2026-10-23): the file as it would be written is checked, a
task a room could not carry out alone is refused (`not_ready`, every reason in the language in effect, `findings` in both), a note (`needs_split`) is only
told, and the owner's `anyway` is the one way past - written in the commit. `read_form` and the Proposals list carry the same findings (`ready`).
"""
import os
import re

import rigcore.common.checkplan as _plan
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.taskfile as _taskfile
import rigcore.common.taskready as _taskready
import rigcore.common.taskstore as _taskstore
from rigcore import _legacy_panel
from rigcore import split as _split

PROPOSED, QUEUE, DONE, REJECTED = "proposed", "queue", "done", "rejected"
STATES = (QUEUE, PROPOSED, DONE, REJECTED)
FOLDER = {PROPOSED: "docs/TASKS/proposed", QUEUE: "docs/TASKS", DONE: "docs/TASKS/done", REJECTED: "docs/TASKS/rejected"}
CLOSED = (DONE, REJECTED, "superseded")                # what a task's own `status:` says once it is closed
ID_RE = _taskfile.TASK_ID_RE                                 # the one id rule (`taskfile.is_task_id`)
H1 = re.compile(r"^# (.*)$", re.M)
MAX_TITLE, MAX_GOAL, MAX_NOTE = 200, 60000, 1000
MAX_ITEMS, MAX_ITEM = 40, 2000                         # evidence items / files, and the characters of one item or of the `check` line
SAFE_PATH = re.compile(r"^[A-Za-z0-9_.@+-][A-Za-z0-9_.@+/-]*$")      # a `files` entry: a project-relative path, never absolute
AUTHOR = ("owner", "owner@panel")
STATUS = {"no_task": 404, "duplicate": 409, "commit": 409, "target_exists": 409, "unchanged": 400, "not_ready": 422, "id_taken": 409, "held": 409,
          "not_draft": 409, "fix_unavailable": 502, "fix_unreadable": 502, "fix_none": 422, "stale": 409}
_BLOB_RE = re.compile(r"^[0-9a-f]{40}$")


def _say(code, **named):
    """`(refusal body, http status)`: `code` is the page's key for its own words (filled from `values`), `error` the same in the language in effect."""
    return {"ok": False, "code": code, "values": {key: str(value) for key, value in named.items()},
            "error": _i18n.t("panel.taskedit." + code, **named)}, STATUS.get(code, 400)


def finding_rows(found):
    """The findings of `taskready.check_ready` as the page and the MCP read them: each with `note` (a warning, not a refusal) and its sentence in both
    languages (`text`), so one answer serves whichever language the reader has picked."""
    both = {language: dict(_i18n.catalogue("en"), **_i18n.catalogue(language)) for language in ("en", "uk")}
    return [dict(item, note=item["code"] in _taskready.WARNINGS,
                 text={language: _taskready.describe_findings([item], both[language])[0] for language in both}) for item in found or []]


def refuse_not_ready(found):
    """`(refusal body, http status)` for the findings `found` of `taskready.check_ready`: every reason in the language in effect (`error`), the page's own key
    (`code`), and ALL the findings (`findings`: the refusals and the notes, each with its sentence in both languages). The one answer of every door of the queue."""
    reasons = " ".join(_i18n.t("panel.taskready." + item["code"], **item["detail"]) for item in _taskready.refusals(found))
    answer, status = _say("not_ready", reasons=reasons)
    return dict(answer, findings=finding_rows(found)), status


def readiness(root, text, tree=None):
    """`finding_rows` of a task file's text in the project at `root`: what the queue would say about it (`taskready`, the one check)."""
    return finding_rows(_taskready.check_ready_text(root, text, tree=tree))


def tree_held(root):
    """Whether this door can never commit in the tree at `root`: a git checkout that stands on no working branch (`split.working_branch`) - the rig's own
    tree, which rig-ship holds at the installed commit. Its tasks are moved in the rig's repository (rig-ops `proposal_decide`) and shipped; asked first, so
    a press there is told that at once instead of after the readiness question and a failed commit (2026-11-02: 205 of 381 drafts were there)."""
    return os.path.isdir(os.path.join(root, ".git")) and not _split.working_branch(root)


def where(root, task):
    """`[(state, relative path)]` of every file this task id has in the four places (normally one). A file in `done/` that says `status: rejected` is `rejected`."""
    found = []
    for state in (QUEUE, PROPOSED, DONE, REJECTED):
        rel = "%s/%s.md" % (FOLDER[state], task)
        meta = _taskfile.read_flat(os.path.join(root, *rel.split("/")))[0]
        if meta is None and not os.path.isfile(os.path.join(root, *rel.split("/"))):
            continue
        found.append((REJECTED if _taskfile.closing_status((meta or {}).get("status")) else state, rel))      # `taskfile.place_of`'s rule, per file
    return found


_fence = _taskfile.fence          # `(front matter with its fences, the body after it)`: the one fence rule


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


depends_ids = _taskfile.depends_ids          # the one reading of a `depends_on` value: the dispatcher's hold and the panel's row share it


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
    """`(answer, http status)`: the task as the edit form shows it.

    A cut-over project reads its task files from the store (`taskfile.place_rev`), and the answer carries `blob`: the blob of the file this
    form was built from. `apply` sends it back, so an edit made on a form that went stale is refused by name instead of silently overwriting
    what changed meanwhile (design C1). A project that is not cut over reads the branch, and carries no blob."""
    if project not in _legacy_panel.known_projects() or not ID_RE.match(str(task or "")):
        return _say("bad_ref")
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    found = where(root, task)
    if not found:
        return _say("no_task")
    state, rel = found[0]
    store = _taskfile.cut_over(root)
    blob, text = (_taskstore.store_read(root, rel) if store else ("", ""))
    if not text:
        blob, text = "", _taskfile.read_task(os.path.join(root, *rel.split("/")), 10 ** 7)[1]
    meta = _taskfile.parse(text)[0] or {}
    flat = _taskfile.flat(meta)
    title, goal = title_goal(_fence(text)[1])
    return {"ok": True, "project": project, "task": task, "state": state, "path": rel, "title": title, "goal": goal,
            "acceptance": flat.get("acceptance", ""), "evidence": evidence_items(meta.get("evidence")), "files": file_items(meta.get("files")),
            "check": " ".join(str(flat.get("check") or "").split()),
            "severity": _taskfile.severity(meta.get("severity")), "depends_on": depends_ids(meta.get("depends_on")),
            "status": flat.get("status", ""), "front_matter": bool(_fence(text)[0]), "severities": list(_taskfile.SEVERITIES), "states": list(STATES),
            "others": sorted(_known_ids(root) - {task}), "duplicate": [s for s, _r in found[1:]], "ready": readiness(root, text),
            "blob": blob or ""}, 200


def evidence_items(value):
    """The items of an `evidence` value as the door writes them: a list (or one item per line of a text), each item on one line, empty ones dropped."""
    items = value if isinstance(value, (list, tuple)) else str(value or "").splitlines()
    return [text for text in (" ".join(str(item or "").split()) for item in items) if text]


def file_items(value):
    """The paths of a `files` value: a list, or a text separated by commas or spaces (`checkplan.file_list`, the shape the stages already use)."""
    return _plan.file_list(" ".join(str(item) for item in value) if isinstance(value, (list, tuple)) else value)


def _brief_changes(data, meta):
    """The part of `_field_changes` for what a room is handed to verify the work by: `evidence`, `files`, `check`. Each is written the way
    `taskfile.lines` writes a field (the one writer): `evidence` a list, `files` in the shape the file already has (a text separated by commas when it has
    none), `check` one line; an empty value removes the field."""
    out = {}
    if "evidence" in data:
        wanted = evidence_items(data.get("evidence"))
        if len(wanted) > MAX_ITEMS or any(len(item) > MAX_ITEM for item in wanted):
            return {}, ("bad_evidence", {"limit": MAX_ITEMS, "chars": MAX_ITEM})
        if wanted != evidence_items(meta.get("evidence")):
            out["evidence"] = wanted or None
    if "files" in data:
        wanted = file_items(data.get("files"))
        if len(wanted) > MAX_ITEMS or any(not SAFE_PATH.match(path) or ".." in path.split("/") for path in wanted):
            return {}, ("bad_files", {"limit": MAX_ITEMS})
        if wanted != file_items(meta.get("files")):
            out["files"] = (wanted if isinstance(meta.get("files"), list) else ", ".join(wanted)) or None
    if "check" in data:
        check = " ".join(str(data.get("check") or "").split())
        if len(check) > MAX_ITEM:
            return {}, ("bad_check", {"chars": MAX_ITEM})
        if check != " ".join(str(_taskfile.flat(meta).get("check") or "").split()):
            out["check"] = check or None
    return out, None


def _field_changes(data, meta, root, task):
    """`({front matter field: value}, None)` the request changes, or `({}, (code, named))` for the first thing wrong. A field the request does not carry is not looked at."""
    out, refused = _brief_changes(data, meta)
    if refused:
        return {}, refused
    flat = _taskfile.flat(meta)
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


def fields_text(root, task, text, data):
    """`(new text, [changed fields], None)`: the task file's `text` with the front-matter fields of `data` set as `apply` would write them (`acceptance`,
    `severity`, `depends_on`, `evidence`, `files`, `check`), or `(text, [], (code, named))` for the first thing wrong. Pure apart from reading the
    project's task ids; the "suggest a fix" draft (`rigcore.panel.taskfix`) is made by it, so what the owner applies is exactly what was shown."""
    meta = _taskfile.parse(text)[0] or {}
    changes, refused = _field_changes(data, meta, root, task)
    if refused:
        return text, [], refused
    if changes and not _fence(text)[0]:
        return text, [], ("no_front", {})
    return (_taskfile.set_fields(text, changes) if changes else text), sorted(changes), None


def apply(data):
    """`(answer, http status)`: write the edit (`project`, `task`, and any of `title`, `goal`, `acceptance`, `severity`, `depends_on`, `evidence`, `files`,
    `check`) and/or the move (`to`: proposed, queue, done or rejected; `note`: the reason a rejection needs, the outcome a closing may carry). One commit;
    the answer carries what the readiness check says of the file as written (`ready`)."""
    project, task = str(data.get("project") or ""), str(data.get("task") or "")
    if project not in _legacy_panel.known_projects() or not ID_RE.match(task):
        return _say("bad_ref")
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    found = where(root, task)
    if not found:
        return _say("no_task")
    if tree_held(root):
        return _say("held", project=project)
    if len(found) > 1:
        return _say("duplicate", names=", ".join("%s (%s)" % (state, rel) for state, rel in found))
    state, rel = found[0]
    store = _taskfile.cut_over(root)
    _blob, text = (_taskstore.store_read(root, rel) if store else ("", ""))
    if not text:
        _blob, text = "", _taskfile.read_task(os.path.join(root, *rel.split("/")), 10 ** 7)[1]
    meta = _taskfile.parse(text)[0] or {}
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
        for gap in _taskready.queue_gaps({"acceptance": changes.get("acceptance") or flat.get("acceptance"), "severity": changes.get("severity") or meta.get("severity")}):
            return _say(gap, **({"values": ", ".join(_taskfile.SEVERITIES)} if gap == "bad_severity" else {}))      # the readiness check's own codes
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
    changed_fields = sorted(changes)                                    # the field names, before `changes` becomes the write's own map below
    new = _taskfile.set_fields(text, changes) if changes else text
    if title is not None or goal is not None:
        new_head, new_body = _fence(new)
        new = new_head + with_title_goal(new_body, title, goal)
    new_rel = rel if target == state else "%s/%s.md" % (FOLDER[target], task)
    if new_rel != rel and os.path.exists(os.path.join(root, *new_rel.split("/"))):
        return _say("target_exists", path=new_rel)
    if new == text and new_rel == rel:
        return _say("unchanged")
    open_findings = []
    if target == QUEUE and state != QUEUE:                    # the one door of the queue (`taskready`): what the room could not carry out alone is refused, a note is told
        found = _taskready.check_ready_text(root, new)
        open_findings = _taskready.refusals(found)
        if open_findings and not data.get("anyway"):           # the owner's own word ("queue it anyway") is the only way past, and it is written in the commit
            return refuse_not_ready(found)
    message = "task: %s %s by the owner" % (task, ("moved %s -> %s" % (state, target)) if new_rel != rel else "edited")
    if open_findings:
        message += " (queued anyway: %s)" % ", ".join(item["code"] for item in open_findings)
    if _taskfile.cut_over(root):                              # design W1/C1: the store is the one writer, and the form's blob the expected one
        fresh, stored = _taskstore.NEW, _taskstore.store_read(root, rel)
        expected = str(data.get("blob") or "")
        if not _BLOB_RE.match(expected):
            expected = stored[0] or fresh          # a form that carries no blob: the tip is what it is expected at
        changes = {rel: (expected, None), new_rel: (fresh, new)} if new_rel != rel else {rel: (expected, new)}
        sha, why = _taskstore.commit_copy(root, changes, message, author=AUTHOR, project=project)
        if not sha and "changed meanwhile" in why:
            return _say("stale", path=rel if new_rel == rel else "%s -> %s" % (rel, new_rel), why=why)
    else:
        sha, why = _split.commit_files(root, _legacy_panel.PROJECTS_ROOT, "owner-edit-%s" % task, {new_rel: new} if new_rel == rel else {rel: None, new_rel: new},
                                       message, author=AUTHOR)
    _legacy_panel._CACHE.pop("dash_tasks", None)
    _legacy_panel._CACHE.pop("dash_proposed", None)             # `rigcore.panel.proposed.CACHE_KEY`: the Proposals page and its badge read the folder this may have changed
    _legacy_panel._CACHE.pop("panel_now", None)                 # `/api/now` carries the badge (`pageactions.panel_now`, 15 s warm): it must not show the count from before this
    if not sha:
        return _say("commit", why=why[:200])
    return {"ok": True, "commit": sha[:12], "state": target, "path": new_rel, "moved": new_rel != rel,
            "changed": sorted([key for key, value in (("title", title), ("goal", goal)) if value is not None] + changed_fields),
            "ready": readiness(root, new)}, 200


__all__ = ["AUTHOR", "DONE", "FOLDER", "PROPOSED", "QUEUE", "REJECTED", "STATES", "apply", "depends_ids", "evidence_items", "fields_text", "file_items",
           "finding_rows", "read_form", "readiness", "refuse_not_ready", "title_goal", "tree_held", "where", "with_title_goal"]
