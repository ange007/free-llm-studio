"""`rigcore.dispatcher.branches` - what a project's branches and rooms' worktrees changed, read with git and never written: commits ahead of the
working base, the files a room changed (committed, uncommitted and untracked), and whether a task's own evidence paths overlap them.
"""
import io
import os
import subprocess

import rigcore.common.taskfile as _taskfile
import rigcore.dispatcher.knobs as _knobs


def _git_quiet(root, *args, timeout=30):
    """stdout of a read-only git call in `root`, or "" on any failure - never raises, never blocks long."""
    try:
        out = subprocess.run(("git", "-c", "safe.directory=" + root, "-C", root) + args,
                             capture_output=True, text=True, timeout=timeout)
        return out.stdout if out.returncode == 0 else ""
    except Exception:                                                     # noqa: BLE001
        return ""


def _working_base(root):
    """The branch a project's own room branches are judged against - `.freellm/branch` when it names a
    real local branch, else the tree's own checked-out branch (unless it is itself a room's own), else
    master, else main. The same rule review-server's own base_branch()/branch_state() applies, so every
    reader of "did this branch do anything" - and, since rig-autodispatch-2026-09-27-a-project-can-run-
    rooms-in-parallel, "which files did this branch touch" - agrees by construction. Extracted out of
    commits_ahead() so room_branch_files() below does not carry a second, drifting copy of it."""
    base = ""
    try:
        with io.open(os.path.join(root, ".freellm", "branch"), encoding="utf-8") as fh:
            base = "".join((fh.readline() or "").split())
    except OSError:
        base = ""
    if base and not _git_quiet(root, "rev-parse", "--verify", "--quiet", "refs/heads/" + base).strip():
        base = ""
    if not base:
        head = _git_quiet(root, "symbolic-ref", "--quiet", "--short", "HEAD").strip()
        if head and not head.startswith(("task/", "openhands/", "review/")):
            base = head
    if not base:
        for name in ("master", "main"):
            if _git_quiet(root, "rev-parse", "--verify", "--quiet", "refs/heads/" + name).strip():
                base = name
                break
    return base


def commits_ahead(project, branch):
    """How many commits `branch` has that its working base does not, or None when this cannot be told -
    no project, no branch name, or the branch is already gone (typically merged and torn down by
    git_finish_branch(), which is "already counted", not "0 commits").

    Asked of the project's own checkout, never the room's worktree: a room's worktree can already be gone
    by the time this looks (merged and torn down, or cleaned up after a refusal), but git tracks branches
    for the whole repository and the project checkout always has one.
    """
    if not project or not branch:
        return None
    root = os.path.join(_knobs.PROJECTS_ROOT, project)
    if not os.path.isdir(os.path.join(root, ".git")):
        return None
    if not _git_quiet(root, "rev-parse", "--verify", "--quiet", branch).strip():
        return None                                     # gone: merged-and-torn-down, or never existed
    base = _working_base(root)
    if not base:
        return None
    counts = _git_quiet(root, "rev-list", "--left-right", "--count",
                        "%s...%s" % (base, branch)).split()
    if len(counts) == 2 and counts[1].isdigit():
        return int(counts[1])
    return None


def worktree_changed_files(workdir):
    """Uncommitted edits to tracked files, plus untracked files, in a room's own worktree - `git diff
    --name-only HEAD` union `git ls-files --others --exclude-standard` - or None when this worktree
    cannot be trusted (no workdir, `.git` is not a worktree link, or git refuses it), which the caller
    must treat as "overlap not disproved".

    a-running-rooms-uncommitted-edits-escape-the-overlap-guard: a room does not commit while it works -
    the bridge commits its tree only at the ending - so `room_branch_files()`'s old committed-only
    diff showed almost nothing for a room still running, and a second room could start on the very
    files the first was mid-edit on. `workdir` is the canvas's own `/workspace/...` path (the room row's
    own `workdir` field); this host mounts the same tree under PROJECTS_ROOT, the same swap `_working_
    base()`'s callers and review-server's `room_tree()`/`branch_holds_work()` already use."""
    if not workdir:
        return None
    here = workdir.replace("/workspace", _knobs.PROJECTS_ROOT.rstrip("/"), 1)
    if not os.path.isfile(os.path.join(here, ".git")):
        return None                                 # a linked worktree's `.git` is a file, not a directory
    if not _git_quiet(here, "rev-parse", "--is-inside-work-tree", timeout=20).strip():
        return None
    dirty = _git_quiet(here, "diff", "--name-only", "HEAD", timeout=45)
    untracked = _git_quiet(here, "ls-files", "--others", "--exclude-standard", timeout=45)
    return {line.strip() for line in (dirty + "\n" + untracked).splitlines() if line.strip()}


def room_branch_files(project, branch, workdir=""):
    """rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel: the union of the branch's
    committed diff and, when `workdir` names a room still working, its own worktree's uncommitted and
    untracked files - None when this cannot be told (no project, no branch, no base this can resolve,
    or `workdir` names a worktree that cannot be trusted), which the caller must treat as "overlap not
    disproved", never as "no files change".

    The committed diff prefers `git diff --name-only $(git merge-base <base> <branch>)..<branch>`, so a
    base that has moved on since the branch was cut does not pull in files the branch never touched;
    the plain two-dot range (`<base>..<branch>`) is the fallback when `merge-base` itself fails."""
    if not project or not branch:
        return None
    root = os.path.join(_knobs.PROJECTS_ROOT, project)
    if not os.path.isdir(os.path.join(root, ".git")):
        return None
    if not _git_quiet(root, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch).strip():
        return None
    base = _working_base(root)
    if not base:
        return None
    merge_base = _git_quiet(root, "merge-base", base, branch, timeout=30).strip()
    if merge_base:
        out = _git_quiet(root, "diff", "--name-only", "%s..%s" % (merge_base, branch), timeout=45)
    else:
        out = _git_quiet(root, "diff", "--name-only", "%s..%s" % (base, branch), timeout=45)
    changed = {line.strip() for line in out.splitlines() if line.strip()}
    if workdir:
        worktree_changed = worktree_changed_files(workdir)
        if worktree_changed is None:
            return None                             # unreadable/broken worktree: overlap not disproved
        changed |= worktree_changed
    return sorted(changed)


def paths_overlap(a, b):
    """Mirrors review-server's own _path_overlaps(): True when path `a` and path `b` name the same
    file, or one is a directory the other sits under, either direction."""
    a, b = str(a).strip("/"), str(b).strip("/")
    if not a or not b:
        return False
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def task_named_paths(project, task):
    """Path-like tokens named in a task file's own `evidence:` field and its title - [] when the file
    is unreadable or names none, which the caller must treat as "an unknown overlap", never as "no
    overlap" (this task's own rule: "a task with no evidence paths counts as overlap"). Also its `files:`, and a
    split stage with none of its own inherits its parent's: `taskfile.evidence_paths`, shared with review-server."""
    return _taskfile.evidence_paths(os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS"), task)


def holding_overlap(project, task, holding):
    """The sentence when `task`'s own files may overlap what the rooms already in the project change, else "": an unknown overlap
    (no evidence path, or a room whose changed files cannot be read) counts as one. A reviewer room never writes, so it is no
    overlap at all, whatever can be read of it (2026-10-14: a reviewer's unread files shut every pie-js task)."""
    holding = [entry for entry in (holding or []) if not entry.get("reviewer")]
    if not holding:
        return ""
    # A room already working THIS task is no overlap to measure: the task is taken. The task row's own `room` may not name it yet (the panel's
    # listing lags a just-opened room), and a second dispatch is then refused by the endpoint with a 409 (2026-10-20 22:17, pie-js-30-s3:
    # room 433bdfc1 opened at 22:14, the next tick tried the same task again).
    same = next((entry for entry in holding if task and str(entry.get("task") or "") == str(task)), None)
    if same:
        return "room %s is on it" % (str(same.get("cid") or "?")[:8])
    # project_usable() has already checked the limit and the parallel-safe flag; what is left is
    # whether *this* task's own files are disjoint from what the rooms already there are changing.
    task_paths = task_named_paths(project, task)
    if not task_paths:
        return ("no evidence file path is named in its evidence or title - an unknown "
                "overlap counts as one while %s already work%s in %s"
                % (", ".join(entry["cid"][:8] for entry in holding), "" if len(holding) == 1 else "s", project))
    for entry in holding:
        changed = room_branch_files(project, entry.get("branch") or "", entry.get("workdir") or "")
        if changed is None:
            return "room %s's changed files could not be read - an unknown overlap counts as one" % str(entry.get("cid") or "?")[:8]
        hit = sorted({f for f in changed for p in task_paths if paths_overlap(p, f)})
        if hit:
            return "room %s already changes %s" % (str(entry.get("cid") or "?")[:8], ", ".join(hit[:6]))
    return ""


__all__ = ['_git_quiet', '_working_base', 'commits_ahead', 'holding_overlap', 'paths_overlap', 'room_branch_files', 'task_named_paths', 'worktree_changed_files']
