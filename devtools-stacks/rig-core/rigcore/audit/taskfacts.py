"""`rigcore.audit.taskfacts` - What the audit can tell about a task and its branch without asking a room: whether the branch holds a commit over the base, whether it changed the task file, whether
the task's directory can be read at all, which project a task id belongs to, and whether the rig closed it out itself.

Every answer is three-valued where it can be: `None` is "could not be read", never read as "empty" or "untouched" by any caller."""
import glob
import io
import os
import re
import subprocess

import rigcore.audit.config as _config
import rigcore.audit.deps as _deps
import rigcore.common.basebranch as _basebranch
import rigcore.common.taskfile as _taskfile

_endfacts = _deps._endfacts


def _base_of(run):
    """The project's base branch by the one rule (`rigcore.common.basebranch`), through this module's own `run(args)` (a CompletedProcess, or None
    when git could not run); None when it cannot be told - never a guess."""
    def ask(args):
        done = run(args)
        return (None, "") if done is None else (done.returncode, done.stdout or "")
    return _basebranch.working_base(ask) or None


def started(room):
    """Epoch of `created_at`, which the canvas returns as `2026-09-07T19:10:29.731368Z`."""
    stamp = str(room.get("created_at") or "").replace("Z", "+00:00")
    try:
        import datetime
        return datetime.datetime.fromisoformat(stamp).timestamp()
    except ValueError:
        return 0


def records_epoch(stamp):
    """Epoch of a canvas timestamp, or None."""
    return started({"created_at": stamp}) or None


def task_branch_empty(project, branch):
    """Whether `branch` holds no commit over the project's own default branch. None means unknown.

    Mirrors `studio-bridge/bridge.py`'s `branch_is_empty()`/`branch_load()`, without needing anything of
    bridge.py's own state: canvas already writes the task's branch onto the room's own `tags.branch`
    (confirmed live, room `895df49c`: `"branch": "task/components-pie-js-pie-js-14-...-895df49c"`), so
    the caller passes that straight through rather than this file re-deriving `branch_name()`'s slug
    (title-dependent, and this file never sees the room's title). A branch is a repository-wide ref, so
    the shared checkout (`PROJECTS`, not canvas's own `/projects`
    mount) answers this regardless of which worktree, if any, currently has the branch checked out.
    """
    if not project or not branch:
        return None
    import subprocess
    root = os.path.join(_config.PROJECTS, project)
    if not os.path.isdir(root):
        return None           # the project itself is not there - unknown, not "the branch is empty"

    def run(args):
        try:
            return subprocess.run(
                ["git", "-c", "safe.directory=" + root, "-C", root] + args,
                capture_output=True, text=True, timeout=30)
        except Exception:                                        # noqa: BLE001
            return None

    # `rev-parse --git-dir` first: on a directory that exists but is not a repository (or one `-C`
    # cannot even enter), a branch-existence probe would fail the same way a truly-never-created branch
    # does, and conflating the two would read "cannot tell" as "empty" - the opposite of report-don't-guess.
    repo_check = run(["rev-parse", "--git-dir"])
    if repo_check is None or repo_check.returncode != 0:
        return None
    exists = run(["rev-parse", "--verify", "--quiet", branch])
    if exists is None:
        return None
    if exists.returncode != 0:
        return True          # never created - nothing to hold, same reading as bridge.py's "NEMAE"
    base = _base_of(run)
    if base is None:
        return None           # no base branch told - unknown, not "empty"
    counted = run(["rev-list", "--count", "%s..%s" % (base, branch)])
    if counted is None or counted.returncode != 0:
        return None
    out = (counted.stdout or "").strip()
    return out.isdigit() and int(out) == 0


def branch_touched_task_file(project, branch, rel_path):
    """Whether `branch` itself changed `rel_path` (`docs/TASKS/<task>.md`) relative to its own working
    base - `git diff --quiet <base> <branch> -- <rel_path>`, which answers both "does `git log
    <base>..<branch> -- <rel_path>` show a commit" and "does the branch's version differ from base" in
    one call (a file changed and then changed back would still read as touched under either wording).

    rig-autodispatch-2026-09-27-21-tasks-excluded-by-an-uncleared-mark-that-never-checked-the-branch: a
    room works in its own branch/worktree and never touches the main checkout - `main()`'s old "touched"
    check (`os.path.getmtime` on the main checkout's copy) read almost every finished room as having
    written nothing, `pie-js-12`'s `d7f3fbf3` (3+ commits, a write-up included) among them. This is the
    other half of "touched": did the room's own branch write the file, regardless of what the main
    checkout shows.

    None means unread - no project, no branch, the branch never resolves, or neither default base name
    resolves - and is never read as "not touched" by any caller.
    """
    if not project or not branch:
        return None
    root = os.path.join(_config.PROJECTS, project)
    if not os.path.isdir(root):
        return None

    def run(args):
        try:
            return subprocess.run(
                ["git", "-c", "safe.directory=" + root, "-C", root] + args,
                capture_output=True, text=True, timeout=30)
        except Exception:                                        # noqa: BLE001
            return None

    repo_check = run(["rev-parse", "--git-dir"])
    if repo_check is None or repo_check.returncode != 0:
        return None
    exists = run(["rev-parse", "--verify", "--quiet", branch])
    if exists is None or exists.returncode != 0:
        return None            # never created, or unreadable - task_branch_empty() covers "never created"
    base = _base_of(run)
    if base is None:
        return None
    rev = _taskfile.place_rev(root, base)                  # the base until the project is cut over, then the store (the file as the owner left it)
    if _taskfile.uses_store(rev) and not _taskfile.rev_resolves(root, rev):
        return None                                        # no store to compare with: unread, never "not touched"
    diff = run(["diff", "--quiet", rev, branch, "--", rel_path])
    if diff is None or diff.returncode not in (0, 1):
        return None             # 2+ is a git error (bad path, ...), not an answer either way
    return diff.returncode == 1


def project_tasks_readable(project, cache):
    """Whether this project's `docs/TASKS` tree has anything in it at all, cached per run.

    A bare `FileNotFoundError`/`OSError` on one task's own path is ambiguous on purpose: it is what a
    closed task looks like (the file moved to `done/` or was deleted), and it is *also* what an empty
    directory under a stalled mount looks like - `rig-host-32`, 2026-09-12: a bind-mount left over a
    timed-out NFS mount presented every project's `docs/TASKS` as an empty, but perfectly listable,
    directory, and this tool read that as 114 rooms' tasks having been "closed". `os.listdir` alone
    cannot tell the two apart. The signal that can is whether the tree has *anything* in it at all - a
    project that has ever had a task filed has entries under `proposed/` and/or `done/`, so a tree with
    nothing anywhere under it means the read did not really work, not that every task ever filed there
    was closed.
    """
    if project in cache:
        return cache[project]
    root = os.path.join(_config.PROJECTS, project, "docs", "TASKS")
    healthy, why = False, "empty"
    try:
        for sub in os.listdir(root):
            subpath = os.path.join(root, sub)
            try:
                if os.path.isdir(subpath) and os.listdir(subpath):
                    healthy, why = True, ""
                    break
            except OSError:
                continue
    except OSError as error:
        healthy, why = False, error.__class__.__name__
    cache[project] = (healthy, why)
    return healthy, why


def project_tasks_listable():
    """False when the projects root cannot be listed at all: a mount that is down must not read as "every task was closed"."""
    try:
        return bool(os.listdir(_config.PROJECTS))
    except OSError:
        return False


TASK_ID_PREFIX_RE = re.compile(r"^(.+?-\d+[a-z]?)(?:-|$)")


def find_project_for_task(task):
    """The project directory under PROJECTS whose `docs/TASKS` holds `<task>.md`, or None.

    A mark on disk names a task id and a cid, never the project: task ids are unique across the whole tree by this rig's own convention. Bounded to three
    levels deep (`kontrl`, `components/pie-js`, and one spare level) so this is a handful of directory listings, never a walk of every repository's own
    tree (node_modules and all) - the failure mode `rig-host-32` measured on a stalled NFS mount.
    """
    fname = task + ".md"
    hits = []
    for depth in (1, 2, 3):
        hits.extend(glob.glob(os.path.join(_config.PROJECTS, *(["*"] * depth), "docs", "TASKS", fname)))
    for hit in sorted(hits):
        project = os.path.relpath(os.path.dirname(os.path.dirname(os.path.dirname(hit))), _config.PROJECTS)
        if project.split(os.sep, 1)[0] == ".worktrees":
            continue                                   # a room's own copy, not the project
        if os.path.isdir(os.path.join(_config.PROJECTS, project, ".git")):
            return project
    return None


def task_is_done(task):
    """True when `docs/TASKS/done/<task>.md` exists in some project."""
    return any(glob.glob(os.path.join(_config.PROJECTS, *(["*"] * depth), "docs", "TASKS", "done", task + ".md")) for depth in (1, 2, 3))


def task_id_prefix(task):
    """The short, never-truncated lead of a task id - `pie-js-14` out of `pie-js-14-the-layer-model-question` - the one substring a branch name never
    truncates (only the title half past it is ever shortened), so it is the one safe to glob for. The whole id when it has no number."""
    match = TASK_ID_PREFIX_RE.match(task or "")
    return match.group(1) if match else (task or "")


def branches_by_naming_rule(project, task, cid):
    """Every branch the task's naming rule could have produced (`task/<project-slug>-<task-id-prefix>-<cid8>`, globbed, not reconstructed), the one whose
    own `-<cid8>` suffix matches `cid` first. [] when there is none or git cannot say."""
    root = os.path.join(_config.PROJECTS, project or "")
    if not project or not os.path.isdir(os.path.join(root, ".git")):
        return []
    code, out = _endfacts.run_git(root, ["for-each-ref", "--format=%(refname:short)", "refs/heads/task/*" + task_id_prefix(task) + "*"]) if _endfacts else (None, "")
    names = [line.strip() for line in out.splitlines() if line.strip()] if code == 0 else []
    cid8 = str(cid or "")[:8]
    exact = [name for name in names if cid8 and name.endswith("-" + cid8)]
    return exact + [name for name in names if name not in exact]


OUTCOME_MARKER = "## Outcome (rig,"     # bridge.py's own marker for a task the rig itself closed out


def task_has_rig_outcome(project, task):
    """True when this task's own file - open or already moved to `docs/TASKS/done/` - carries the rig's
    own `## Outcome (rig, <date>)` section (bridge.py, since b964e40): the rig closed this task out on
    its own account, so a room that also finished without writing a closing note into it is not the
    owner's problem to read about - the `committed_no_writeup` `tell()` call below reads `severity="info"`
    off this instead of its default "warning" when it is true."""
    for rel in (os.path.join("docs", "TASKS", task + ".md"),
                os.path.join("docs", "TASKS", "done", task + ".md")):
        try:
            with io.open(os.path.join(_config.PROJECTS, project, rel), encoding="utf-8") as fh:
                if OUTCOME_MARKER in fh.read():
                    return True
        except OSError:
            continue
    return False


__all__ = ['OUTCOME_MARKER', 'TASK_ID_PREFIX_RE', 'branch_touched_task_file', 'branches_by_naming_rule', 'find_project_for_task', 'project_tasks_listable', 'project_tasks_readable', 'records_epoch', 'started', 'task_branch_empty', 'task_has_rig_outcome', 'task_id_prefix', 'task_is_done']
