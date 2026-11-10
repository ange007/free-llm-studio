"""`rigcore.common.treekeep` - may this room's worktree be removed? Host-safe, pure, no model.

rig-room-2026-10-19-a-room-loses-its-worktree-while-it-runs: a tree went under a conversation that still stood in it (room d6eb44ce,
2026-10-14: `Stale file handle`). Every remover that decides "this room is gone or idle" asks THIS reading of the room's live canvas status,
never a timestamp, a roster written minutes ago or a status read at the start of a long pass:

- a room that is `running` (or `idle`, `stuck`, `waiting_for_confirmation`: it holds its place and may write at any moment) keeps its tree;
- a room that is `paused` while its successor is still pending (an heir exists, is not over, and the predecessor's record does not yet say
  `handed_over`) keeps its tree: the heir is being put on the predecessor's branch;
- a status the canvas did not give ("" or unreadable) is not "gone": the tree stays. Only a clean 404 (`None`) is gone.

A removal of a tree that a conversation still references (the canvas knows the room, in whatever state) is said in one line (`removal_line`,
prefix `tree-removal:`), so the journal answers "who removed it, and what did it know about the room".
"""
import fnmatch
import os

import rigcore.common.places as _places

GONE = None                                          # `status` for "the canvas answered 404": no conversation references the tree
HELD_STATES = tuple(_places.HOLD_STATES) + tuple(_places.RELEASED_STATES)     # running, starting, idle, waiting_for_confirmation, and stuck: it holds no place but keeps its tree
OVER_STATES = _places.ENDED_STATES    # an heir in one of these is not a successor that is pending
PREFIX = "tree-removal:"


def pending_heir(cid, rooms, goals):
    """The short id of the room that is the pending successor of `cid` (a live conversation whose record says `inherit_of` it), else "".
    `rooms` are canvas search items, `goals` is `{cid: goal record}`. "Pending" ends when the predecessor's own record says it is handed
    over, parked or given up on (`places.abandoned`) or over (`places.ended_reason`)."""
    goals = goals or {}
    mine = _places._short_id(cid)
    held = {_places._short_id(key): row for key, row in goals.items()}.get(mine) or {}
    if _places.abandoned(held) or _places.ended_reason(held):
        return ""
    for room in rooms or []:
        heir = _places._short_id(room.get("id"))
        if not heir or heir == mine or str(room.get("execution_status") or "") in OVER_STATES:
            continue
        row = goals.get(str(room.get("id") or "")) or {}
        if _places._short_id(row.get("inherit_of")) == mine:
            return heir
    return ""


def keep_why(status, heir="", states=HELD_STATES):
    """"" when the tree may go, else the reason it stays. `status` is the live `execution_status` (`None`: the canvas says the room is gone;
    "": it said nothing usable). `heir` is `pending_heir`'s answer for a caller that has the room list; a caller without one passes "".
    `states` are the statuses that keep a tree: every state that holds its place by default (a gc, which does not know why a room is idle),
    `places.LANE_STATES` (running only) for a sweep whose whole purpose is to end rooms that have gone quiet."""
    if status is GONE:
        return ""
    status = str(status or "").strip().lower()
    if not status:
        return "the canvas gave no status for the room - not read as gone"
    if status in states:
        return "the room is %s" % status
    if status == "paused" and heir:
        return "the room is paused and its heir %s is still pending" % heir
    return ""


INSTALL_ONLY = ("node_modules",)                     # what a tree may hold untracked that no removal loses: a dependency install


def _git_status(tree):
    """`(returncode, stdout)` of `git status --porcelain` in `tree`, read as root from a systemd service: `safe.directory=*`, because the
    tree belongs to the canvas user and a service has no `$HOME` (without it git answers 128 "dubious ownership" for every room tree)."""
    import subprocess
    done = subprocess.run(["git", "-c", "safe.directory=*", "-C", tree, "status", "--porcelain"], capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout or ""


def is_junk(path, patterns):
    """True when `path` (a porcelain path, a trailing slash for a directory) is generated, by one of `patterns` (gitignore-style lines: the rig's
    hygiene junk list, `rigcore.git.HYGIENE_JUNK_DEFAULT` and a project's own lines - passed in, this layer imports no git module). A pattern with
    no slash matches any one component of the path; one with a slash matches as a path fragment; `!` lines are not patterns."""
    path = str(path or "").strip().strip('"').rstrip("/")
    if not path:
        return False
    parts = path.split("/")
    for pattern in patterns or ():
        pattern = str(pattern).strip().rstrip("/")
        if not pattern or pattern.startswith("!"):
            continue
        if "/" in pattern:
            if ("/" + pattern + "/") in ("/" + path + "/") or fnmatch.fnmatchcase(path, pattern):
                return True
        elif any(fnmatch.fnmatchcase(part, pattern) for part in parts):
            return True
    return False


def real_changes(porcelain, junk=INSTALL_ONLY):
    """The `git status --porcelain` lines of `porcelain` that are work: everything except an UNTRACKED path that `junk` (patterns) says is generated.
    A tracked file that matches a pattern (a committed `*.log` edited) is work."""
    return [line for line in porcelain.splitlines()
            if line.strip() and not (line.startswith(("??", "!!")) and is_junk(line[3:], junk))]


def holds_work(tree, status=None, junk=INSTALL_ONLY):
    """True when removing the worktree `tree` could lose work: a change or an untracked file git reports, or a tree git cannot read that
    holds files. Not work: a tree that is gone, an untracked path `junk` says is generated (default `INSTALL_ONLY`: a dependency install), a
    directory with no `.git` that holds only such an install or nothing. `status(tree)` is `(returncode, porcelain)`, `_git_status` by default.
    2026-10-25: the sweeps ran `git status` without `safe.directory` and read every room tree as "uncommitted work" - 34 rooms skipped, none ended."""
    if not tree or not os.path.isdir(tree):
        return False
    if not os.path.exists(os.path.join(tree, ".git")):
        try:
            names = os.listdir(tree)
        except OSError:
            return True                                  # cannot look: keep it
        return any(not is_junk(name, junk) for name in names)
    try:
        code, out = (status or _git_status)(tree)
    except Exception:                                    # noqa: BLE001 - unreadable counts as holding work
        return True
    if code != 0:
        return True
    return bool(real_changes(out, junk))


CLEAN, WORK, BROKEN, GONE_TREE = "clean", "work", "broken", "gone"


def _git_run(tree, *args):
    import subprocess
    done = subprocess.run(["git", "-c", "safe.directory=*", "-C", tree] + list(args), capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout or ""


def tree_reading(tree, junk=INSTALL_ONLY, git=None):
    """`(kind, lines)` for the worktree `tree`: `gone` (no directory), `clean` (nothing but generated files), `work` (`lines` are the porcelain lines
    that are real work) or `broken` (git cannot read it, its HEAD is unreadable or empty, or every tracked file is missing - 2026-10-26: two trees whose
    HEAD lacked the project's files showed every file as untracked; `lines` are what git said, or the directory names without a `.git`). A broken tree
    cannot be saved as a patch, only as a tar. `git(tree, *args)` is `(returncode, stdout)`, `_git_run` by default."""
    if not tree or not os.path.isdir(tree):
        return GONE_TREE, []
    git = git or _git_run
    if not os.path.exists(os.path.join(tree, ".git")):
        try:
            names = [name for name in os.listdir(tree) if not is_junk(name, junk)]
        except OSError:
            return BROKEN, []
        return (BROKEN, names) if names else (CLEAN, [])
    try:
        code, out = git(tree, "status", "--porcelain")
        if code != 0:
            return BROKEN, [out.strip()[:200]] if out.strip() else []
        lines = real_changes(out, junk)
        if not lines:
            return CLEAN, []
        if git(tree, "rev-parse", "--verify", "-q", "HEAD")[0] != 0 or not git(tree, "ls-tree", "-r", "--name-only", "HEAD")[1].strip():
            return BROKEN, lines                         # no readable commit, or one that holds no file
        tracked, missing = git(tree, "ls-files")[1].split("\n"), git(tree, "ls-files", "--deleted")[1].split("\n")
        if [name for name in tracked if name] and len([name for name in tracked if name]) == len([name for name in missing if name]):
            return BROKEN, lines                         # every tracked file is gone from the directory
    except Exception:                                    # noqa: BLE001 - unreadable is not clean
        return BROKEN, []
    return WORK, lines


def removal_text(who, cid, status, path, why=""):
    """What a `tree-removal:` line says (without the prefix, for a logger that adds its own): a removal of the tree `path` of room `cid` that
    a conversation still references (`status` is not `None`): who removes it, what the canvas says the room is, and why that does not
    stop the removal."""
    return "%s room %s (%s) - %s%s" % (who, _places._short_id(cid), status if status else "no status", path, " - %s" % why if why else "")


def removal_line(who, cid, status, path, why=""):
    """`removal_text` with the prefix: one grep (`tree-removal:`) over every remover's journal answers "who took this tree"."""
    return "%s %s" % (PREFIX, removal_text(who, cid, status, path, why))


__all__ = ['BROKEN', 'CLEAN', 'GONE', 'GONE_TREE', 'HELD_STATES', 'INSTALL_ONLY', 'OVER_STATES', 'PREFIX', 'WORK', 'holds_work', 'is_junk', 'keep_why', 'pending_heir', 'real_changes', 'removal_line', 'removal_text', 'tree_reading']
