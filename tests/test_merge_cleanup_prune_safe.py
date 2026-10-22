"""rigcore.merge.finish/conflicts's own worktree-prune call sites -
rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees.

These four bare `git worktree prune` calls were found only after the fact: the task that named
bridge.py's own two call sites (`release_task_worktree`, `drop_empty_branch` - see
`test_release_task_worktree_safe_prune.py`) predates steps 05/06 of the rig-core split, which moved
`git_finish_branch` and the conflict-resolution path out of bridge.py and into
`rigcore.merge.finish`/`rigcore.merge.conflicts` before this session started. Both modules run on
`canon` - a project's whole worktree registry, shared with every other room's own worktree, not just
the merge's own scratch checkout - so the same cross-view risk applies: `git_finish_branch`'s own
post-merge cleanup and `_cleanup_merged_branch`'s own (used by the conflict-resolver path) each ran a
bare `git worktree prune` on `canon` right after releasing their own scratch worktree, which could
deregister an unrelated, still-live room's worktree recorded under a foreign path spelling - the same
incident shape 5ef39913 and kontrl-tariff-34's 16e641ba actually hit.

This file proves `_cleanup_merged_branch` (`rigcore.merge.conflicts`, the simpler, directly-callable
of the two functions changed) no longer does this: a `busy` room's worktree, registered under a
foreign spelling but alive under a known view, survives a cleanup that releases a *different* room's
own worktree in the same project. `git_finish_branch` shares the identical `_prune_merge_worktree`
shape (finish.py) and `apply_conflict_patch` shares conflicts.py's own closure - both call
`rigcore.git.safe_prune_command` the same way, proven directly in `test_rigcore_git_safe_prune.py`.
"""
import subprocess

import conftest

REPO_ROOT = conftest.REPO_ROOT
RIGCORE_PKG_ROOT = conftest.RIGCORE_PKG_ROOT


def _p(path):
    return str(path).replace("\\", "/")


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _real_bash(command, timeout=90):
    got = subprocess.run(conftest.bash_argv(command), capture_output=True,
                         encoding="utf-8", errors="replace", timeout=timeout)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_bytes(b"hi\n")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")


def _add_worktree(project_root, dest, branch):
    dest.parent.mkdir(parents=True, exist_ok=True)
    _git(project_root, "worktree", "add", "-b", branch, str(dest), "master")
    return dest


def _admin_gitdir_for(project_root, worktree_dir):
    """See test_release_task_worktree_safe_prune.py's own docstring for why this cannot simply
    assume `.git/worktrees/<project leaf>`: two worktrees under the same leaf name collide on git's
    default admin-dir name."""
    admin_root = project_root / ".git" / "worktrees"
    target = str(worktree_dir).replace("\\", "/").rstrip("/")
    for entry in admin_root.iterdir():
        gitdir_file = entry / "gitdir"
        if not gitdir_file.is_file():
            continue
        recorded = gitdir_file.read_text(encoding="utf-8").strip().replace("\\", "/").rstrip("/")
        if recorded.endswith("/.git"):
            recorded = recorded[:-len("/.git")]
        if recorded == target:
            return gitdir_file
    raise AssertionError("no admin gitdir found for %r" % worktree_dir)


def _load_conflicts(tmp_path, env):
    """`rigcore.merge.conflicts`, reached the same way bridge.py itself reaches it (`from
    rigcore.merge.conflicts import *` runs near the top of bridge.py) - loading the bridge first is
    what actually calls `rigcore._legacy.bind(globals())`; `_cleanup_merged_branch` still reads one
    bridge-only global (`WORKTREE_ROOT_WAS`) through `_legacy` (it has not moved yet), so importing
    `rigcore.merge.conflicts` on its own, unbound, fails exactly the way a real, never-yet-run bridge
    process never would."""
    import importlib
    conftest.load_bridge(tmp_path, env=env)
    return importlib.import_module("rigcore.merge.conflicts")


def test_cleanup_merged_branch_never_drops_a_registration_alive_in_another_view(tmp_path, monkeypatch):
    """`target` is the room whose worktree `_cleanup_merged_branch` is releasing (its own merge just
    landed). `busy` is a different, unrelated room's worktree in the SAME project, recorded under a
    foreign path spelling (`/opt/data/cloud/mega/Domains/...`, the live incident's own recorded
    prefix). Before this fix, the trailing bare `git worktree prune` this cleanup ran on `canon` (the
    whole project's registry) would have deregistered `busy` as collateral damage - exactly
    5ef39913's own incident shape, just reached from the merge/conflict path instead of
    `release_task_worktree`. After this fix, `busy` must survive."""
    projects_root = tmp_path / "projects"
    project = "demo"
    project_root = projects_root / project
    _init_repo(project_root)
    worktrees_root = projects_root / ".worktrees"

    target_cid = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    target_dir = _add_worktree(project_root, worktrees_root / target_cid / project, "task/demo-target")

    busy_cid = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    busy_dir = _add_worktree(project_root, worktrees_root / busy_cid / project, "task/demo-busy")
    (busy_dir / "wip.txt").write_text("still being written\n", encoding="utf-8")
    busy_admin_gitdir = _admin_gitdir_for(project_root, busy_dir)
    busy_foreign = "/opt/data/cloud/mega/Domains/.worktrees/%s/%s" % (busy_cid, project)
    busy_admin_gitdir.write_text(busy_foreign + "\n", encoding="utf-8")

    monkeypatch.setenv("RIG_BRIDGE_PRUNE_VIEW_ROOTS", _p(projects_root))

    conflicts = _load_conflicts(tmp_path, {
        "CANON_ROOT": _p(projects_root),
        "CANVAS_PROJECT_ROOT": _p(projects_root),
        "WORKTREE_ROOT": "/workspace/.worktrees",                     # the row below spells the canvas way; WORKTREE_ROOT follows CANVAS_PROJECT_ROOT unless named
    })
    conflicts._records.recall_goal = lambda cid: {"worktree": "/workspace/.worktrees/%s" % target_cid}
    conflicts._records.save_goal = lambda cid, row: None
    conflicts._canvas.oh_post = lambda path, body: _real_bash(body["command"], body.get("timeout") or 90)
    # the merged room is reported stopped: the stop before the removal is confirmed (rig-room-2026-10-19)
    conflicts._canvas.agent_control = lambda cid, action: None
    conflicts._canvas.oh_get = lambda path, **kw: {"execution_status": "paused"}

    conflicts._cleanup_merged_branch(
        target_cid, project, str(project_root), "task/demo-target",
        head_now="deadbeef", master_commit="cafefeed")

    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert "task/demo-target" not in listing, (
        "target's own worktree must be released - got:\n%s" % listing)
    assert busy_foreign in listing, (
        "busy's registration (a different, unrelated room) must survive - got:\n%s" % listing)
    assert busy_dir.is_dir(), "busy's own directory must survive untouched"
    assert "task/demo-busy" in _git(project_root, "branch", "--list", "task/*")


def test_cleanup_merged_branch_keeps_the_tree_when_the_stop_is_not_confirmed(tmp_path, monkeypatch):
    """rig-room-2026-10-19: a room the canvas still reports running after the stop keeps its tree; the work has landed, `rig-worktree-gc`
    takes the tree once the room is not working. The branch delete still runs (and refuses while a tree holds it)."""
    projects_root = tmp_path / "projects"
    project_root = projects_root / "demo"
    _init_repo(project_root)
    target_cid = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    target_dir = _add_worktree(project_root, projects_root / ".worktrees" / target_cid / "demo", "task/demo-target")
    monkeypatch.setenv("RIG_BRIDGE_PRUNE_VIEW_ROOTS", _p(projects_root))
    conflicts = _load_conflicts(tmp_path, {"CANON_ROOT": _p(projects_root), "CANVAS_PROJECT_ROOT": _p(projects_root)})
    conflicts._records.recall_goal = lambda cid: {"worktree": "/workspace/.worktrees/%s" % target_cid}
    conflicts._records.save_goal = lambda cid, row: None
    conflicts._canvas.oh_post = lambda path, body: _real_bash(body["command"], body.get("timeout") or 90)
    conflicts._canvas.stop_before_removal = lambda cid, wait_s=10.0, children=True, who="": False
    conflicts._cleanup_merged_branch(target_cid, "demo", str(project_root), "task/demo-target", head_now="deadbeef", master_commit="cafefeed")
    assert target_dir.is_dir() and "task/demo-target" in _git(project_root, "worktree", "list", "--porcelain")
