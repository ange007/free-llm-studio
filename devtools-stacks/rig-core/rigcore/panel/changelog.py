"""`rigcore.panel.changelog` - what `GET /api/dash/changelog` answers: what was done, read from each project's git history, for the panel's Changelog page.

Since 2026-10-31 a task lands as ONE squashed commit (`rigcore.merge.squash.message`): the subject is the task's id, then the title when it says more, then
the `rooms:` and `branch:` lines. That is how a commit maps to a task: a single-parent commit whose subject is a task id (`taskfile.TASK_ID_RE`) and whose body
carries a `rooms:` and a `branch:` line. Older history (merge commits, plain commits) is listed too, `kind` "merge" or "plain" with no task. A task's
"what was done" is the one the projects page shows (`dash_tables._parse_done_task`, the rig's Outcome section of its file in `docs/TASKS/done/`).

One `git log` per project per request (kept `CACHE_TTL` seconds through `_legacy_panel.cached`, which stores nothing built while its key was dropped), never one per
row. The branch read is the project's working branch, else main/master; the rig's own tree (`taskedit.tree_held`, detached at the installed commit) is read at HEAD.
Read-only.
"""
import os
import re
import subprocess

import rigcore.common.basebranch as _basebranch
import rigcore.common.clock as _clock
import rigcore.common.taskfile as _taskfile
from rigcore import _legacy_panel
import rigcore.panel.dash_tables as _dash_tables
import rigcore.panel.taskedit as _taskedit

CACHE_KEY = "dash_changelog"
CACHE_TTL = 30
DEFAULT_LIMIT, MAX_LIMIT = 50, 500
SEP, FIELD = "\x1e", "\x1f"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ROOMS_KEY, BRANCH_KEY = "rooms:", "branch:"


def _changelog_git(root, *args):
    """(returncode, stdout) of one git command in `root`; (1, "") when git cannot run."""
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root] + list(args), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return done.returncode, done.stdout


def changelog_branch(root):
    """The ref whose history is the project's: the project's base (`basebranch.working_base`, the one rule: a tree standing on another branch
    still shows its base), else HEAD - a tree on no branch (the rig's own, which rig-ship holds at the installed commit) or no answer."""
    run = _basebranch.subprocess_runner(root)
    if run(["symbolic-ref", "--quiet", "HEAD"])[0] != 0:
        return "HEAD"
    return _basebranch.working_base(run) or "HEAD"


def _kind(parents, subject, body):
    """`task` for the squashed commit of a task (its subject is the id, its body names rooms and branch), `merge` for a merge commit, else `plain`."""
    if len(parents) > 1:
        return "merge"
    lines = [line.strip() for line in body.splitlines()]
    if _taskfile.TASK_ID_RE.match(subject) and any(l.startswith(ROOMS_KEY) for l in lines) and any(l.startswith(BRANCH_KEY) for l in lines):
        return "task"
    return "plain"


def _title(subject, body, kind):
    """What the row says: a task's title (the body's first line, when the message gave one beside the id), else the subject."""
    if kind == "task":
        first = body.strip().splitlines()[0].strip() if body.strip() else ""
        if first and not first.startswith((ROOMS_KEY, BRANCH_KEY)):
            return first
    return subject


def project_changelog(root, project, since="", until="", limit=DEFAULT_LIMIT):
    """The newest `limit` commits of the project's branch inside the dates, newest first: `{project, sha, at, date, kind, task, subject, title, summary}`.
    `since`/`until` are `YYYY-MM-DD` (the whole of `until`'s day counts). [] when the folder is no repository."""
    args = ["log", changelog_branch(root), "-n", str(limit), "--format=%x1e%H%x1f%at%x1f%P%x1f%s%x1f%b"]
    if since:
        args.append("--since=%s 00:00:00" % since)
    if until:
        args.append("--until=%s 23:59:59" % until)
    code, out = _changelog_git(root, *args)
    rows = []
    for chunk in out.split(SEP)[1:] if code == 0 else []:
        sha, at, parents, subject, body = (chunk.split(FIELD, 4) + [""] * 5)[:5]
        subject = subject.strip()
        kind = _kind(parents.split(), subject, body)
        row = {"project": project, "sha": sha, "at": int(at) if at.isdigit() else 0, "date": _clock.owner_day(int(at)) if at.isdigit() else "",
               "kind": kind, "task": subject if kind == "task" else "", "subject": subject, "title": _title(subject, body, kind), "summary": ""}
        if kind == "task":
            done = os.path.join(root, *_taskedit.FOLDER[_taskedit.DONE].split("/"), row["task"] + ".md")
            row["summary"] = _dash_tables._parse_done_task(done)["summary"] if os.path.isfile(done) else ""
        rows.append(row)
    return rows


def all_changelogs(projects_root, projects, project="", since="", until="", limit=DEFAULT_LIMIT):
    """`{rows, count, projects}`: the commits of `project` (or of every project of `projects`) newest first, at most `limit`. `projects`: the names with a history."""
    rows, with_history = [], []
    for name in [project] if project else projects:
        found = project_changelog(os.path.join(projects_root, *name.split("/")), name, since, until, limit)
        if found:
            with_history.append(name)
        rows += found
    rows.sort(key=lambda r: (-r["at"], r["project"]))
    return {"rows": rows[:limit], "count": len(rows[:limit]), "projects": with_history}


def changelog_answer(query):
    """`GET /api/dash/changelog?project=&since=&until=&limit=` for the parsed query (`{name: [value]}`): `(body, status)`. 400 on a bad date, limit or project."""
    import rigcore.panel.stores as _stores

    def one(key):
        return str((query.get(key) or [""])[0]).strip()

    project, since, until, limit = one("project"), one("since"), one("until"), one("limit")
    projects = _stores.project_dirs()
    if project and project not in projects:
        return {"error": "unknown project"}, 400
    if any(d and not DATE_RE.match(d) for d in (since, until)) or (limit and not limit.isdigit()):
        return {"error": "since and until are YYYY-MM-DD, limit a number"}, 400
    count = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))
    key = "%s:%s:%s:%s:%s" % (CACHE_KEY, project, since, until, count)
    return _legacy_panel.cached(key, CACHE_TTL, lambda: all_changelogs(_legacy_panel.PROJECTS_ROOT, projects, project, since, until, count)), 200


__all__ = ["CACHE_KEY", "changelog_branch", "changelog_answer", "all_changelogs", "project_changelog"]
