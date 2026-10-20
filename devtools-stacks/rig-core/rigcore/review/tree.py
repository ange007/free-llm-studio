"""`rigcore.review.tree` - a reviewer reads the branch from a tree of its own, never from a project's main tree.

rig-canvas-2026-10-10-a-reviewer-checkout-half-switches-the-main-tree. A reviewer started with no task tree (a task
that worked in the canonical tree, or a record with no directory) got the project's main tree as its working
directory (`dispatch.canvas_working_dir`, or the parent's directory), and one `git checkout <branch>` there switched
the index and files of the tree every merge starts from. A reviewer now stands in `<CANON_ROOT>/.worktrees/rev-<id>/
<leaf>`, a checkout of the branch made for it; the task's own tree is used when there is one.
"""
import shlex

import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
from rigcore import canvas as _canvas
from rigcore import git as _git
from rigcore import records as _records

SCRIPT = r'''p=@P@; r=@R@; b=@B@
if [ -f "$p/.git" ] && git -C "$p" rev-parse HEAD >/dev/null 2>&1; then echo RIG_TREE:healthy; exit 0; fi
git -C "$r" rev-parse --verify --quiet "refs/heads/$b" >/dev/null 2>&1 || { echo "RIG_TREE:refused:branch $b is not in $r"; exit 0; }
[ -e "$p" ] && { rmdir "$p" 2>/dev/null || { echo "RIG_TREE:refused:$p exists and is not a checkout"; exit 0; }; }
mkdir -p "$(dirname "$p")"
out=$(git -C "$r" worktree add -f -f "$p" "$b" 2>&1) && echo RIG_TREE:made \
  || echo "RIG_TREE:refused:$(printf %s "$out" | tail -n 2 | tr '\n' ' ')"'''


def is_own_tree(path):
    """Whether `path` is inside a room's tree under `.worktrees/` (not a project's main tree)."""
    return bool(path) and _git._tree_of(path) is not None


def script(repo, path, branch, lock=""):
    q = shlex.quote
    return "(\n" + SCRIPT.replace("@P@", q(path)).replace("@R@", q(repo)).replace("@B@", q(branch)) + "\n)" \
        + (_git.lock_tree_script(repo, path, lock) if lock else "")


def _host(cid, project):
    return "%s/.worktrees/rev-%s/%s" % (_config.CANON_ROOT.rstrip("/"), str(cid)[:8], _records.tree_leaf(project))


def release(cid, projects):
    """Unlock the reviewer's own tree of reviewed room `cid` once its reviewer is retired, so the worktree sweep may
    remove it (`ensure` locks it). Best effort: a tree that stays locked is only a leftover directory."""
    project = (projects or [None])[0]
    if not project or not _records.tree_leaf(project):
        return False
    try:
        _canvas.oh_post("/bash/execute_bash_command",
                        {"command": _git.unlock_tree_script(_records.project_on_host(project), _host(cid, project)).strip(),
                         "timeout": 60})
    except Exception:                                             # noqa: BLE001
        return False
    return True


def ensure(cid, projects, branch):
    """(directory, why): a checkout of `branch` of the reviewed room's first project, made for reviewer `cid`.

    An unreadable answer is a refusal: unlike a task tree that merely needs repair, falling back to the main
    tree is exactly what this module exists to prevent."""
    project = (projects or [None])[0]
    leaf = _records.tree_leaf(project)
    if not project or not leaf or not branch:
        return "", _i18n.t("review.tree.no_source", project=project or "?", branch=branch or "?")
    host = _host(cid, project)
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                              {"command": script(_records.project_on_host(project), host, branch,
                                                 lock="reviewer of %s" % str(cid)[:8]), "timeout": 180}) or {}
    except Exception as e:                                        # noqa: BLE001
        return "", _i18n.t("review.tree.not_made", error=str(e)[:80])
    marks = [l for l in str(out.get("stdout") or out.get("output") or "").splitlines() if l.startswith("RIG_TREE:")]
    said = marks[-1][len("RIG_TREE:"):] if marks else ""
    if said in ("healthy", "made"):
        return _records.worktree_here(host), ""
    return "", _i18n.t("review.tree.refused", host=host,
                       said=(said[len("refused:"):] if said.startswith("refused:") else _i18n.t("review.tree.no_answer"))[:200])
