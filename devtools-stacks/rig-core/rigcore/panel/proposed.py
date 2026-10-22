"""`rigcore.panel.proposed` - what `GET /api/dash/proposed` answers: every proposed task of every project, for the panel's Proposals page.

A proposed task is a file in `<project>/docs/TASKS/proposed/` (`rigcore.panel.taskedit.FOLDER`): a draft the dispatcher never touches until the owner
moves it to the queue. This only READS them, the way the tasks page reads the open ones (the project's canonical tree, through
`rigcore.common.taskfile`); the move to the queue or to rejected is `taskedit.apply`, the owner-commit path the task page already uses. Nothing is
written and nothing is cached across a move: `taskedit.apply` drops the one cache entry (`CACHE_KEY`).

A row carries what the owner needs to decide without opening the file: the id, the title, the severity (`taskfile.severity`, the one rank the
dispatcher sorts by) and the file's own priority word, where it came from, when it was proposed and how old that is, what it waits for, the task it
improves (a `parent:`, or a title that says "Improvements after <task>"), the first paragraph, and `missing`: what the queue would refuse it for
(`taskedit` holds a queued task with no acceptance or no known severity), and `ready`: what the queue's readiness check (`rigcore.common.taskready`, the one door)
says of it - each finding with its sentence in both languages, `note` for a warning that is no refusal; the page's "not ready" mark is any finding that is not a note.
"""
import calendar
import os
import re
import time

import rigcore.common.filestore as _fs
import rigcore.common.scrub as _scrub
import rigcore.common.taskfile as _taskfile
import rigcore.common.taskready as _taskready
from rigcore import _legacy_panel
import rigcore.panel.taskedit as _taskedit

CACHE_KEY = "dash_proposed"
CACHE_TTL = 20
SUMMARY_LIMIT = 280
SOURCE_LIMIT = 80
READ_LIMIT = 60000
DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
H1 = re.compile(r"^#\s+(.+)$", re.M)
# "Improvements after <task>" in a title, in Ukrainian or English (the Ukrainian words are built from their code points: this file carries no user text). The id is what follows, quoted or not.
_IMPROVE = ("improvements?", "".join(chr(code) for code in (0x41f, 0x43e, 0x43a, 0x440, 0x430, 0x449, 0x435, 0x43d, 0x43d, 0x44f)),
            "".join(chr(code) for code in (0x41f, 0x43e, 0x43b, 0x456, 0x43f, 0x448, 0x435, 0x43d, 0x43d, 0x44f)))
_AFTER = ("after", "".join(chr(code) for code in (0x43f, 0x456, 0x441, 0x43b, 0x44f)))
AFTER_RE = re.compile(r"(?iu)(?:%s)\s+(?:%s)\s+[`\"']?([A-Za-z0-9][A-Za-z0-9._-]*)" % ("|".join(_IMPROVE), "|".join(_AFTER)))


def _first_paragraph(body):
    """The first paragraph under the title: its lines joined, markdown and keys taken out, cut at a word. "" when the body says nothing in prose."""
    lines, started = [], False
    for line in str(body or "").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or text.startswith("---"):
            if started:
                break
            continue
        started = True
        lines.append(text)
    return _scrub.plain(" ".join(lines), SUMMARY_LIMIT)


def _proposed_epoch(text):
    """The epoch of a `proposed_on:` date (`YYYY-MM-DD`, at noon UTC), or None when the file names none."""
    found = DATE_RE.match(str(text or "").strip())
    if not found:
        return None
    try:
        return calendar.timegm((int(found.group(1)), int(found.group(2)), int(found.group(3)), 12, 0, 0))
    except (ValueError, OverflowError):
        return None


def _parent(fields, title):
    """The task this one improves: its own `parent:`, else the id a "Improvements after <task>" title names, else ""."""
    named = str(fields.get("parent") or "").strip().strip("\"'")
    if named:
        return named
    found = AFTER_RE.search(title or "")
    return found.group(1) if found else ""


def read_row(path, project, task, now, root=None, tree=None):
    """The row of one proposed task file at `path`, or None when the file cannot be read. `root` is the project's tree (the readiness check reads it; without
    it the row carries no `ready`), `tree` its `taskready.project_tree` when the caller makes many rows of one project."""
    meta, text = _taskfile.read_task(path, READ_LIMIT)
    if text == "" and meta is None:
        return None
    meta = meta or {}
    fields = _taskfile.flat(meta)
    body = _taskfile.split(text)[1]
    found = H1.search(body)
    title = " ".join(found.group(1).split()) if found else ""
    severity = _taskfile.severity(meta.get("severity"))
    given = fields.get("priority", "").strip()
    proposed_on = fields.get("proposed_on", "").strip()
    epoch = _proposed_epoch(proposed_on)
    from_file = epoch is None
    if from_file:
        try:
            epoch = os.path.getmtime(path)
        except OSError:
            epoch = now
    source = fields.get("source", "").strip() or fields.get("generated_by", "").strip()
    missing = [key for key, ok in (("acceptance", bool(" ".join(fields.get("acceptance", "").split()))), ("severity", bool(severity))) if not ok]
    return {"project": project, "id": task, "title": title or task, "severity": severity, "severity_given": fields.get("severity", "").strip()[:40],
            "priority": given[:20], "source": _scrub.plain(source, SOURCE_LIMIT), "proposed_on": proposed_on[:10] if not from_file else "",
            "depends_on": _taskedit.depends_ids(meta.get("depends_on")), "parent": _parent(fields, title),
            "summary": _first_paragraph(body[found.end():] if found else body), "age_days": round(max(0.0, now - epoch) / 86400.0, 1),
            "age_from": "file" if from_file else "proposed_on", "missing": missing,
            "ready": _taskedit.finding_rows(_taskready.check_ready(root, meta, body, tree=tree)) if root else []}


def _order(row):
    """Most urgent first, the oldest first within a severity: the order the page starts from."""
    return (_taskfile.severity_rank(row["severity"]), -row["age_days"], row["id"])


def read_project(root, project, now):
    """The proposed tasks of the project whose tree is `root`, in the page's order. A name that is no task id (`README.md`) is not a task."""
    folder = os.path.join(root, *_taskedit.FOLDER[_taskedit.PROPOSED].split("/"))
    rows, tree = [], _taskready.project_tree(root)
    for name in _fs.names(folder, ".md"):
        if not _taskedit.ID_RE.match(name[:-3]) or name == "README.md":
            continue
        row = read_row(os.path.join(folder, name), project, name[:-3], now, root, tree)
        if row:
            rows.append(row)
    return sorted(rows, key=_order)


def read_all(projects_root, projects, now=None):
    """`{total, projects: [{project, count, tasks}], severities}`: every project of `projects` (names under `projects_root`) that has a proposed task,
    the project with the most first."""
    now = time.time() if now is None else now
    found = []
    for project in projects:
        rows = read_project(os.path.join(projects_root, *project.split("/")), project, now)
        if rows:
            found.append({"project": project, "count": len(rows), "tasks": rows})
    found.sort(key=lambda entry: (-entry["count"], entry["project"]))
    return {"total": sum(entry["count"] for entry in found), "projects": found, "severities": list(_taskfile.SEVERITIES)}


def proposed_answer():
    """`GET /api/dash/proposed`: `read_all` over every project this host knows, kept for `CACHE_TTL` seconds. Read-only."""
    import rigcore.panel.stores as _stores
    return _legacy_panel.cached(CACHE_KEY, CACHE_TTL, lambda: read_all(_legacy_panel.PROJECTS_ROOT, _stores.project_dirs()))


def proposed_count():
    """How many tasks are proposed in all: the nav badge (`/api/now`'s `proposed`). 0 when they cannot be read."""
    try:
        return int(proposed_answer().get("total") or 0)
    except Exception:                                           # noqa: BLE001 - a badge is not worth a failed page
        return 0


__all__ = ["CACHE_KEY", "proposed_answer", "proposed_count", "read_all", "read_project", "read_row"]
