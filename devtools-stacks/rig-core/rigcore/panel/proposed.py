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
A project whose tree the panel commits nothing in (`held`: the rig's own, held at the installed commit by rig-ship) has its rows read the same way but with no
`ready` and no move: its drafts are decided in the rig's repository. The age is `proposed_on:`, else the day git added the file, else the file's time; the
page marks a draft older than `stale_days` (the setting `STALE_SETTING`) stale.
"""
import calendar
import os
import re
import subprocess
import time

import rigcore.common.checkplan as _plan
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
STALE_SETTING = "tasks.proposal_stale_days"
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


def _added_epochs(root):
    """`{file name: epoch}`: when git last added each file of the project's proposed folder (one `git log` for the folder; a move into it counts as an add).
    The age of a draft that names no `proposed_on:` - its file's time is the last checkout's or sync's, not the proposal's. {} with no history."""
    folder = _taskedit.FOLDER[_taskedit.PROPOSED]
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "log", "--no-renames", "--diff-filter=A", "--format=%x00%at", "--name-only",
                               "--", folder], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return {}
    found, at = {}, None
    for line in done.stdout.splitlines() if done.returncode == 0 else []:
        if line.startswith("\x00"):
            at = int(line[1:]) if line[1:].isdigit() else None
        elif line.strip() and at:
            found.setdefault(line.strip().rsplit("/", 1)[-1], at)     # newest first: the last time it came into the folder
    return found


def read_row(path, project, task, now, root=None, tree=None, added=None, held=False):
    """The row of one proposed task file at `path`, or None when the file cannot be read. `root` is the project's tree (the readiness check reads it; without
    it the row carries no `ready`), `tree` its `taskready.project_tree` when the caller makes many rows of one project. `added`: a function answering when
    git added the file (`_added_epochs`), asked only for a draft with no `proposed_on:`. `held`: the project's tree is one the panel commits nothing in (`taskedit.tree_held`): the row
    carries no `ready` (no room takes it from there) and no move."""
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
    if epoch is None and added:
        epoch = added()
        age_from = "git" if epoch else "file"
    else:
        age_from = "proposed_on" if epoch is not None else "file"
    if age_from == "file":
        try:
            epoch = os.path.getmtime(path)
        except OSError:
            epoch = now
    source = fields.get("source", "").strip() or fields.get("generated_by", "").strip()
    missing = [key for key, ok in (("acceptance", bool(" ".join(fields.get("acceptance", "").split()))), ("severity", bool(severity))) if not ok]
    return {"project": project, "id": task, "title": title or task, "severity": severity, "severity_given": fields.get("severity", "").strip()[:40],
            "priority": given[:20], "source": _scrub.plain(source, SOURCE_LIMIT), "proposed_on": proposed_on[:10] if age_from == "proposed_on" else "",
            "depends_on": _taskedit.depends_ids(meta.get("depends_on")), "parent": _parent(fields, title),
            "summary": _first_paragraph(body[found.end():] if found else body), "age_days": round(max(0.0, now - epoch) / 86400.0, 1),
            "age_from": age_from, "missing": missing, "held": bool(held),
            "ready": _taskedit.finding_rows(_taskready.check_ready(root, meta, body, tree=tree)) if root and not held else []}


def _order(row):
    """Most urgent first, the oldest first within a severity: the order the page starts from."""
    return (_taskfile.severity_rank(row["severity"]), -row["age_days"], row["id"])


def read_project(root, project, now):
    """The proposed tasks of the project whose tree is `root`, in the page's order. A name that is no task id (`README.md`) is not a task."""
    folder = os.path.join(root, *_taskedit.FOLDER[_taskedit.PROPOSED].split("/"))
    names = [name for name in _fs.names(folder, ".md") if _taskedit.ID_RE.match(name[:-3]) and name != "README.md"]
    if not names:
        return []
    rows, tree, held, epochs = [], _taskready.project_tree(root), _taskedit.tree_held(root), []

    def added_of(name):
        def at():
            if not epochs:
                epochs.append(_added_epochs(root))              # once per project, and only when a draft names no date of its own
            return epochs[0].get(name)
        return at

    for name in names:
        row = read_row(os.path.join(folder, name), project, name[:-3], now, root, tree, added_of(name), held)
        if row:
            rows.append(row)
    return sorted(rows, key=_order)


def stale_days():
    """The age in days above which a draft is stale (the setting `STALE_SETTING`; its default when the store cannot be read)."""
    import rigcore.common.settings as _settings
    try:
        return int(_settings.get(STALE_SETTING))
    except Exception:                                           # noqa: BLE001 - an unreadable store is the default
        return int(_settings.BY_KEY[STALE_SETTING].default)


def read_all(projects_root, projects, now=None, stale=None):
    """`{total, projects: [{project, count, held, tasks}], severities, stale_days}`: every project of `projects` (names under `projects_root`) that has a
    proposed task, the project with the most first. `held`: its tree is one the panel commits nothing in (`taskedit.tree_held`, the rig's own)."""
    now = time.time() if now is None else now
    found = []
    with _plan.packs_snapshot():                       # one cold collection: the toolchain manifests are read once for every project's readiness, not once per row's check
        for project in projects:
            rows = read_project(os.path.join(projects_root, *project.split("/")), project, now)
            if rows:
                found.append({"project": project, "count": len(rows), "held": rows[0]["held"], "tasks": rows})
    found.sort(key=lambda entry: (-entry["count"], entry["project"]))
    return {"total": sum(entry["count"] for entry in found), "projects": found, "severities": list(_taskfile.SEVERITIES),
            "stale_days": stale_days() if stale is None else stale}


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


__all__ = ["CACHE_KEY", "STALE_SETTING", "proposed_answer", "proposed_count", "read_all", "read_project", "read_row", "stale_days"]
