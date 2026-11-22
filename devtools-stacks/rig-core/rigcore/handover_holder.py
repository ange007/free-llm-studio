"""`rigcore.handover_holder` - who holds a branch's tree, and the release of an heir's tree: the holder lookup, the hold-ready answer, the registered-path release (moved out of handover.py, statements unchanged)."""
import re
import shlex
import time
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.handover_hold as _hold
from rigcore import git as _git
from rigcore import records as _records


def _registered_heir_paths(repo, key):
    """The paths `git worktree list --porcelain` of `repo` lists for the tree with identity `key`, in the spelling git lists them; None when it cannot be read."""
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": "git -C %s worktree list --porcelain" % shlex.quote(repo), "timeout": 60}) or {}
    except Exception:                                            # noqa: BLE001
        return None
    return None if out.get("exit_code") not in (None, 0) else [line[len("worktree "):].strip() for line in str(out.get("stdout") or "").splitlines()
            if line.startswith("worktree ") and _tree_key(line[len("worktree "):]) == key]


def _repo_spellings(project, path):
    """`project`'s repository spellings to try for the registration listed at `path`; the root `path` stands under (`<root>/.worktrees/...`) goes first."""
    leaf = str(project or "").strip("/")
    roots = list(dict.fromkeys([_config.CANON_ROOT, _config.CANVAS_PROJECT_ROOT] + list(getattr(_config, "ROOT_ALIASES", ()) or ())))
    roots.sort(key=lambda root: not str(path).startswith(root.rstrip("/") + "/.worktrees/"))
    return [r.rstrip("/") + "/" + leaf for r in roots if r]


def release_heir_tree(heir_home, projects):
    """Let go of the dropped heir's own tree (`heir_home`, asked of the canvas BEFORE the room is deleted) and check against `git worktree list` that it is
    gone: its tree outlives its conversation and would refuse the predecessor put back afterwards ("held by another tree"). True when nothing of it is
    registered any more (also when it had no tree). Found by identity (`_tree_key`), removed in the spelling git LISTS it with the repository spelling that
    goes with it (`_repo_spellings`): CT 109 has both `/opt/data/projects/.worktrees/...` and `/workspace/.worktrees/...`, git 2.34 refuses any other pairing."""
    if not heir_home:
        return True
    key = _tree_key(heir_home)
    ok = True
    for project in projects:
        for path in _registered_heir_paths(_records.project_on_host(project), key) or []:
            for repo in _repo_spellings(project, path):
                try:
                    _canvas.oh_post("/bash/execute_bash_command",
                                    {"command": "%s; git -C %s worktree remove --force %s >/dev/null 2>&1; %s"
                                                % (_git.unlock_tree_script(repo, path).strip(), shlex.quote(repo), shlex.quote(path), _git.safe_prune_command(repo)), "timeout": 120})
                except Exception as e:                           # noqa: BLE001
                    _common.log("handover:", "the heir's tree was not released: %s" % str(e)[:80])
                now_listed = _registered_heir_paths(repo, key)
                if now_listed is not None and path not in now_listed:
                    break                                        # gone from git's own registry: the next spelling is not needed
        left = _registered_heir_paths(_records.project_on_host(project), key)
        if left is None or left:
            ok = False
            _common.log("handover:", "the heir's tree is still registered: %s (%s)" % (project, ", ".join(left or [heir_home])))
    return ok


# The delay of a held branch, kept in this process when `handover-branches.json` cannot be written (else a retry on every pass): `{branch: (at, n)}`.
_HELD_LOCAL = {}


def hold_ready(row, now=None, cid=None):
    """`handover_hold.ready` for this predecessor, read with the memory of its branch (`handover_hold.branch_record`): a hold or a recent failure of
    another room on the same branch counts too. A LIVE hold set because another tree held the branch (`about_holder`) is lifted once the branch is free
    (one `git worktree list` per such hold; an unreadable list lifts nothing); any other hold lasts its TTL. `cid`: the predecessor (its own tree is not "another")."""
    row, now = row if row is not None else {}, time.time() if now is None else now
    branch = row.get("branch")
    shared = _hold.branch_record(_config.SNAP_DIR, branch)
    ready = _hold.ready(row, now, shared=shared)
    if ready[1] == "held":
        live = [h for h in (row.get("handover_hold"), shared.get("handover_hold")) if _hold.hold_live(h, branch, now)]
        if live and all(_hold.about_holder(h) for h in live):
            _project, path, readable = _branch_holder(cid, row, _records.row_projects(row), branch)
            if readable and not path:
                _hold.branch_update(_config.SNAP_DIR, branch, _hold.lift)
                _HELD_LOCAL.pop(branch, None)
                if row.get("handover_hold") is not None:
                    _hold.lift(row)
                    if cid:
                        _records.save_goal(cid, row)
                return _hold.ready(row, now, shared=_hold.branch_record(_config.SNAP_DIR, branch))
    if ready[0] and branch in _HELD_LOCAL and _HELD_LOCAL[branch][0] + _hold.RETRY_SECONDS > now:
        return False, "wait"                                      # the branch's delay could not be written to its store: kept here
    return ready


def _tree_key(path):
    """A tree's identity across the spellings git may have recorded it under: the host spelling, and the part after `/.worktrees/` (`<id>/<leaf>`) when it has one
    (`git.restore_tree_script` compares the same part). The panel leaves a panel-dispatched room's registration in the canvas spelling (`/workspace/.worktrees/...`)."""
    text = _records.worktree_on_host(str(path or "").strip()).rstrip("/")
    at = text.find("/.worktrees/")
    return text[at + len("/.worktrees/"):] if at >= 0 else text


def _dir_exists(path):
    """False only when the canvas says the directory is not there; an answer that cannot be read is "there" (the holder stays a holder)."""
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": "[ -d %s ] && echo THERE || echo GONE" % shlex.quote(path), "timeout": 30}) or {}
    except Exception:                                            # noqa: BLE001
        return True
    return "GONE" not in str(out.get("stdout") or "")


def other_holder(cid, row, projects, branch):
    """`_branch_holder` without its third answer: `(project, path)`, `("", "")` when there is no holder or it cannot be told."""
    return _branch_holder(cid, row, projects, branch)[:2]


def _branch_holder(cid, row, projects, branch):
    """`(project, path, readable)`: `(project, path)` of a worktree that is NOT the predecessor's own and has `branch` checked out, read from `git worktree list --porcelain`
    (what git itself will refuse the heir's checkout for: `fatal: '<branch>' is already used by worktree at ...`), else `("", "")`.
    "Own" is by identity (`_tree_key`), not by the spelling git lists. A registration whose directory is gone (git marks it `prunable`) is not a holder.
    An answer that cannot be read is not a holder, and is not "free" either: `readable` is False (no hold is lifted on it)."""
    parent_root = _records.worktree_here(row.get("worktree") or ("%s/%s" % (_config.WORKTREE_ROOT, cid)))
    host_parent_root = _records.worktree_on_host(parent_root) if parent_root else ""
    want = "branch refs/heads/%s" % branch
    readable = True
    for project in projects:
        repo = _records.project_on_host(project)
        own = _tree_key(_records.tree_checkout(host_parent_root, project)) if host_parent_root else ""
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                                  {"command": "git -C %s worktree list --porcelain" % repo, "timeout": 60}) or {}
        except Exception:                                        # noqa: BLE001
            readable = False
            continue
        if out.get("exit_code") not in (None, 0):
            readable = False
            continue
        for block in re.split(r"\n\s*\n", str(out.get("stdout") or "")):
            lines = [line.strip() for line in block.splitlines()]
            path = next((line[len("worktree "):].strip() for line in lines if line.startswith("worktree ")), "")
            if (path and want in lines and _tree_key(path) != own and not any(line.split(" ")[0] == "prunable" for line in lines)
                    and _dir_exists(path)):
                return project, path, True
    return "", "", readable


def _room_standing_in(path):
    """The id of the room whose own tree `path` is (its goal record's `worktree`), "" when none says so."""
    try:
        for other, record in _records.iter_goals():
            tree = _records.worktree_on_host(_records.worktree_here(record.get("worktree") or "")) if record.get("worktree") else ""
            if tree and (path == tree or path.startswith(tree.rstrip("/") + "/")):
                return str(other)
    except Exception:                                            # noqa: BLE001
        pass
    return ""
