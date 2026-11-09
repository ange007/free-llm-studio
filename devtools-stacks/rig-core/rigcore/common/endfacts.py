"""`rigcore.common.endfacts` - the git facts `rigcore.common.cause.classify_end` is given about a finished room. The one reader of them.

Everything is read from the repository at `root` with `git -C` (host-safe, no canvas, no network). A fact that cannot be read is None,
never a guess: `classify_end` turns it into `unknown`.
"""
import re
import subprocess
import time

import rigcore.common.basebranch as _basebranch

_SEP, _FIELD = "\x1e", "\x1f"
LOG_LIMIT = 400                          # commits read for one range


def run_git(root, args, timeout=40):
    """`(returncode, stdout)` of `git -C root <args>`; `(None, "")` when git could not be run."""
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root] + list(args), capture_output=True, text=True,
                              timeout=timeout)
    except Exception:                                              # noqa: BLE001 - an unreadable repository is not evidence
        return None, ""
    return done.returncode, done.stdout or ""


def resolve_commit(root, name):
    """The full sha of the commit `name` names, or ""."""
    code, out = run_git(root, ["rev-parse", "--verify", "--quiet", str(name) + "^{commit}"])
    return out.strip() if code == 0 and re.fullmatch(r"[0-9a-f]{40}", out.strip()) else ""


def base_of(root):
    """The project's base branch, by the one rule (`rigcore.common.basebranch`); "" when git cannot say, or the name does not resolve to a commit."""
    name = _basebranch.working_base(lambda args: run_git(root, args))
    return name if name and resolve_commit(root, name) else ""


def commits_in(root, rng):
    """`[{"sha", "author", "paths"}]` of the commits in the git range `rng` (`a..b`), newest first; None when git cannot read it."""
    code, out = run_git(root, ["log", "--max-count=%d" % LOG_LIMIT, "--format=%x1e%H%x1f%an", "--name-only", rng], timeout=90)
    if code != 0:
        return None
    found = []
    for block in out.split(_SEP)[1:]:
        lines = block.split("\n")
        sha, _sep, author = lines[0].partition(_FIELD)
        found.append({"sha": sha.strip(), "author": author.strip(), "paths": [p.strip() for p in lines[1:] if p.strip()]})
    return found


def is_ancestor(root, older, newer):
    code, _out = run_git(root, ["merge-base", "--is-ancestor", older, newer])
    return code == 0


_UNDER_TAG = {}                          # (root, sha) -> (read at, answer): `branch -a --contains` walks every branch, and the open-task list asks it per row
UNDER_TAG_TTL = 600


def only_under_attempt_tag(root, sha):
    """True when `sha` is on no branch and some `attempt/*` tag holds it: work the owner threw away on purpose (`reset_task_branch` tags the old
    head first). Kept for `UNDER_TAG_TTL` seconds per (repository, sha)."""
    now = time.time()
    hit = _UNDER_TAG.get((root, sha))
    if hit and now - hit[0] < UNDER_TAG_TTL:
        return hit[1]
    answer = _only_under_attempt_tag(root, sha)
    _UNDER_TAG[(root, sha)] = (now, answer)
    return answer


def _only_under_attempt_tag(root, sha):
    code, out = run_git(root, ["branch", "-a", "--contains", sha])
    if code != 0 or out.strip():
        return False
    code, out = run_git(root, ["tag", "--contains", sha, "--list", "attempt/*"])
    return code == 0 and bool(out.strip())


def _heads(root, goal_row, cid, start, branch, base):
    names = [str(h) for h in list((goal_row or {}).get("checkpoint_heads") or []) + list((goal_row or {}).get("left_work_heads") or []) if h]
    if cid and len(str(cid)) > 8:
        names.append("refs/rig/best/%s" % cid)
    found, seen = [], set()
    for name in names:
        sha = resolve_commit(root, name)
        if not sha or sha in seen:
            continue
        seen.add(sha)
        if start:
            inside = sha != start and is_ancestor(root, start, sha)
            commits = (commits_in(root, "%s..%s" % (start, sha)) or []) if inside else []
        else:                                    # a room from before `start_head`: only what the live branch holds over the base counts
            live = bool(branch) and bool(base) and is_ancestor(root, sha, branch)
            commits = (commits_in(root, "%s..%s" % (base, sha)) or []) if live else []
        found.append({"sha": sha, "commits": commits, "attempt_only": only_under_attempt_tag(root, sha)})
    return found


def gather_end_facts(root, branch, start_head, goal_row, cid="", is_junk=None, pending=False, ended_at=0.0, now=0.0):
    """The `facts` of `cause.classify_end` for the room `cid` that worked `branch` in the repository at `root`."""
    base = base_of(root)
    exists = None
    repo, _out = run_git(root, ["rev-parse", "--git-dir"])         # a directory that is not a repository (a mount that is down) says nothing about the branch
    if branch and repo == 0:
        code, _out = run_git(root, ["rev-parse", "--verify", "--quiet", "refs/heads/" + branch])
        exists = None if code is None else code == 0
    commits = tip_ahead = None
    if exists:
        if start_head and resolve_commit(root, start_head):
            commits = commits_in(root, "%s..%s" % (start_head, branch))
        if base:
            code, out = run_git(root, ["rev-list", "--count", "%s..%s" % (base, branch)])
            tip_ahead = int(out.strip()) if code == 0 and out.strip().isdigit() else None
    elif exists is False:
        commits, tip_ahead = [], 0
    return {"now": now, "ended_at": ended_at, "pending": pending, "branch_exists": exists, "start_head": start_head or "",
            "commits": commits, "tip_ahead": tip_ahead, "is_junk": is_junk, "heads": _heads(root, goal_row, cid, start_head or "", branch, base)}


def branch_ahead(root, branch):
    """The commits `branch` holds over the project's base (`rev-list --count base..branch`), 0 for a branch that does not exist, None when git
    cannot say. What `cause.decide_end` reads as `branch_ahead`: a room that changed nothing on a branch with work is judged by that work."""
    if not branch:
        return 0
    base = base_of(root)
    if not base:
        return None
    code, out = run_git(root, ["rev-parse", "--verify", "--quiet", "refs/heads/" + str(branch)])
    if code is None:
        return None
    if code != 0:
        return 0
    code, out = run_git(root, ["rev-list", "--count", "%s..%s" % (base, branch)])
    return int(out.strip()) if code == 0 and out.strip().isdigit() else None


def head_of(root, branch):
    """The full sha the branch tip is at, or ""."""
    return resolve_commit(root, branch) if branch else ""


__all__ = ["LOG_LIMIT", "base_of", "branch_ahead", "commits_in", "gather_end_facts", "head_of", "is_ancestor", "only_under_attempt_tag", "resolve_commit", "run_git"]
