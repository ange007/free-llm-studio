"""release_task_worktree()'s own worktree-cleanup call (bridge.py) -
rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees.

Measured 2026-09-29: room 5ef39913 (still running) lost its worktree registration and `.git` link
because a bare `git worktree prune`, run from a different room's release/close path in the same
minute, deregistered it - its own admin entry was recorded under a path spelling that pruning process
could not resolve, even though the directory was intact under another view. `release_task_worktree`
was one of bridge.py's own two bare-prune call sites (the other is `drop_empty_branch`, same fix,
same `rigcore.git.safe_prune_command`).

This test proves the WIRING, not just the shared shell logic (that is
`tests/test_rigcore_git_safe_prune.py`'s job): `release_task_worktree` releases one predecessor's own
worktree (`target`) while a different, unrelated room's worktree (`busy`) sits registered under a
foreign path spelling in the same project - the same shape as the live incident, where one room's
release/close swept up another room's still-live registration as collateral damage. Run end to end
against a real, throwaway git repository - `bridge.py`'s only I/O seam for git is
`oh_post("/bash/execute_bash_command", {...})`, wired here to run the exact command through a real
`bash`, the same technique `test_git_finish_branch_safe_merge.py` already uses for the same reason.
"""
import subprocess

import conftest


def _p(path):
    """A path as bridge.py must see it: forward-slashed, regardless of the host OS."""
    return str(path).replace("\\", "/")


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _real_bash(body):
    """The stand-in for the real OpenHands `/bash/execute_bash_command` - runs the exact command
    through a real `bash`, the same technique `test_git_finish_branch_safe_merge.py`'s own
    `_real_bash` uses."""
    got = subprocess.run(conftest.bash_argv(body["command"]), capture_output=True,
                         encoding="utf-8", errors="replace", timeout=body.get("timeout") or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "core.autocrlf", "false")
    (root / "README.md").write_bytes(b"hi\n")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")


def _add_worktree(project_root, dest, branch):
    dest.parent.mkdir(parents=True, exist_ok=True)
    _git(project_root, "worktree", "add", "-b", branch, str(dest), "master")
    return dest


def _admin_gitdir_for(project_root, worktree_dir):
    """`.git/worktrees/<name>/gitdir` for `worktree_dir` - never assumed to be named after the
    worktree's own leaf directory: two worktrees added under the same leaf name (`.../demo`, as
    `target` and `busy` both are here, each under its own `<cid>/demo` parent) collide on git's
    default admin-dir name and git disambiguates the second one (`demo1`, ...) itself. Found instead
    by reading every `.git/worktrees/*/gitdir` file and matching its own recorded path."""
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
    raise AssertionError("no admin gitdir found for %r under %r" % (worktree_dir, admin_root))


def test_release_task_worktree_never_drops_a_registration_alive_in_another_view(tmp_path, monkeypatch):
    """`target` is the predecessor whose worktree `release_task_worktree` is explicitly asked to let
    go of. `busy` is a different, unrelated room's worktree, recorded under a foreign path spelling
    (`/opt/data/cloud/mega/Domains/...`, the live incident's own recorded prefix) that this test's own
    fixture never created - but its real directory sits under `projects_root`, which
    `RIG_BRIDGE_PRUNE_VIEW_ROOTS` names as a known view here (the same override point production
    reaches through the same env var). Before this fix, the trailing bare `git worktree prune` this
    call used to run would have deregistered `busy` as collateral damage - see
    `test_rigcore_git_safe_prune.py::test_a_bare_worktree_prune_would_have_dropped_this_same_
    registration` for that half of the proof, on the identical fixture shape. After this fix, `busy`
    must survive while `target` is still fully released."""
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

    # The same override point production reaches through this exact env var - here it points at the
    # real fixture root, so `busy`'s directory (which really exists under `projects_root`) resolves as
    # "alive" the same way a second real mount would in production.
    monkeypatch.setenv("RIG_BRIDGE_PRUNE_VIEW_ROOTS", _p(projects_root))

    module, router = conftest.load_bridge(tmp_path, env={
        "CANON_ROOT": _p(projects_root),
        "CANVAS_PROJECT_ROOT": _p(projects_root),
        "WORKTREE_ROOT": "/workspace/.worktrees",                     # the row below spells the canvas way; WORKTREE_ROOT follows CANVAS_PROJECT_ROOT unless named
    })
    router.routes["oh_post:/bash/execute_bash_command"] = _real_bash
    router.routes["oh_get:/conversations/%s" % target_cid] = {"execution_status": "paused"}      # the stop before the release reads back a room that is not running

    row = {"worktree": "/workspace/.worktrees/%s" % target_cid}
    ok = module.release_task_worktree(target_cid, row, [project])
    assert ok is True, "release_task_worktree must confirm target's own worktree is gone"

    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert "task/demo-target" not in listing, (
        "target's own worktree must be released - got:\n%s" % listing)
    assert busy_foreign in listing, (
        "busy's registration (a different, unrelated room) must survive - got:\n%s" % listing)
    assert busy_dir.is_dir(), "busy's own directory must survive untouched"
    assert "task/demo-busy" in _git(project_root, "branch", "--list", "task/*")
