"""safe_worktree_prune() (devtools-stacks/app-host-scripts/sk-worktree).

rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: the tree this rig
manages is read under at least three prefixes - the devtools host's own mount (`/mnt/mega`), the
application host's own (`/opt/data/cloud/mega/Domains`, what `git worktree add` run there records),
and the canvas container's (`/workspace`, `/projects` - already made equivalent to `$CANON` by
`ensure_path_aliases()`, but only for those two). `sk-worktree gc`'s own trailing `git -C "$projdir"
worktree prune` used to be bare, trusting git's own existence check against whatever ONE spelling a
registration happened to hold - wrong exactly when that spelling is a view this host does not run
under. Measured live 2026-09-29: room 5ef39913's still-running components/pie-js worktree, registered
by the application host, was deregistered by a prune that ran from the devtools host's own view
during a *different* pie-js room's task-close - the directory was never gone in any view, only
unreadable from the view that ran the prune.

Run as a real subprocess against a real, throwaway git repository (never a stub): `sk-worktree` is
sourced as a library (its own top level, with `$1` set to `''`, does nothing but define functions and
fall through to `usage`) and `safe_worktree_prune` is called directly - the same technique
test_project_dir_perms_guard.py uses to exercise a script's real logic without its production side
effects (docker, systemd, MEGA).
"""
import os
import subprocess

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-worktree")


def _git(cwd, *args, timeout=30):
    out = subprocess.run(("git",) + args, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")


def _add_worktree(project_root, dest, branch):
    dest.parent.mkdir(parents=True, exist_ok=True)
    _git(project_root, "worktree", "add", "-b", branch, str(dest), "master")
    return dest


def _sh_quote(value):
    return "'" + str(value).replace("'", "'\\''") + "'"


def _run_safe_prune(project_root, view_roots):
    """Source sk-worktree as a library and call `safe_worktree_prune` directly against
    `project_root`, with `PRUNE_VIEW_ROOTS` reassigned after sourcing - a plain shell variable, the
    same override point production reaches through `SK_PRUNE_VIEW_ROOTS`."""
    script = "source %s '' >/dev/null 2>&1; PRUNE_VIEW_ROOTS=%s; safe_worktree_prune %s" % (
        _sh_quote(SCRIPT), _sh_quote(view_roots), _sh_quote(str(project_root)))
    out = subprocess.run(conftest.bash_argv(script), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "safe_worktree_prune failed (rc=%s):\nstdout: %s\nstderr: %s" % (
        out.returncode, out.stdout, out.stderr)


def test_safe_prune_never_deletes_a_live_registration_recorded_in_another_view(tmp_path):
    """`busy`'s admin `gitdir` is rewritten to a foreign absolute prefix nothing in this sandbox
    ever created (`/opt/data/cloud/mega/Domains/...`, the live incident's own recorded spelling),
    simulating a registration written by a different host's path view - but its real directory is
    still fully intact under the view this call is told to scan (`view_roots` names the real
    project parent, the same way production names every host's own mount). It must survive."""
    project_root = tmp_path / "projects" / "demo"
    _init_repo(project_root)
    worktrees_root = tmp_path / "projects" / ".worktrees"

    busy_cid = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
    busy_dir = _add_worktree(project_root, worktrees_root / busy_cid / "demo", "task/demo-busy")
    (busy_dir / "wip.txt").write_text("still being written\n", encoding="utf-8")
    busy_admin_gitdir = project_root / ".git" / "worktrees" / "demo" / "gitdir"
    assert busy_admin_gitdir.is_file()
    busy_foreign = "/opt/data/cloud/mega/Domains/.worktrees/%s/demo" % busy_cid
    busy_admin_gitdir.write_text(busy_foreign + "\n", encoding="utf-8")

    _run_safe_prune(project_root, "%s /some/other/unrelated/view" % (tmp_path / "projects"))

    assert busy_dir.is_dir(), "busy's own directory must survive untouched"
    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert busy_foreign in listing, (
        "busy's registration must still exist after safe_worktree_prune() - got:\n%s" % listing)
    assert "task/demo-busy" in _git(project_root, "branch", "--list", "task/*")
    assert _git(busy_dir, "rev-parse", "--abbrev-ref", "HEAD").strip() == "task/demo-busy"


def test_safe_prune_still_clears_a_registration_dead_in_every_view(tmp_path):
    """The flip side: `dead`'s directory is removed out from under git entirely (genuinely gone,
    not merely misspelled) and its admin `gitdir` is rewritten to the same kind of foreign,
    nowhere-resolvable prefix. The fix must not turn into "never prune anything" - this one must
    still be cleared, the same outcome the old bare `git worktree prune` reached for it."""
    project_root = tmp_path / "projects" / "demo"
    _init_repo(project_root)
    worktrees_root = tmp_path / "projects" / ".worktrees"

    dead_cid = "12121212-1212-1212-1212-121212121212"
    dead_dir = _add_worktree(project_root, worktrees_root / dead_cid / "demo", "task/demo-dead")
    admin_gitdir_file = project_root / ".git" / "worktrees" / "demo" / "gitdir"
    foreign_spelling = "/opt/data/cloud/mega/Domains/.worktrees/%s/demo" % dead_cid
    admin_gitdir_file.write_text(foreign_spelling + "\n", encoding="utf-8")
    import shutil
    shutil.rmtree(dead_dir)   # gone everywhere - not merely misspelled

    _run_safe_prune(project_root, "%s /some/other/unrelated/view" % (tmp_path / "projects"))

    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert "demo-dead" not in listing and foreign_spelling not in listing, (
        "a registration dead in every view must still be cleared - got:\n%s" % listing)


def test_safe_prune_never_touches_a_locked_worktree(tmp_path):
    """`git worktree lock` is the rig's own signal an agent may still be standing in a tree - the
    same signal `rig-worktree-gc`'s own `judge()` refuses on. A locked entry must be left alone even
    when its recorded spelling would otherwise look dead in every view."""
    project_root = tmp_path / "projects" / "demo"
    _init_repo(project_root)
    worktrees_root = tmp_path / "projects" / ".worktrees"

    cid = "33333333-3333-3333-3333-333333333333"
    locked_dir = _add_worktree(project_root, worktrees_root / cid / "demo", "task/demo-locked")
    _git(project_root, "worktree", "lock", str(locked_dir))
    admin_gitdir_file = project_root / ".git" / "worktrees" / "demo" / "gitdir"
    foreign_spelling = "/opt/data/cloud/mega/Domains/.worktrees/%s/demo" % cid
    admin_gitdir_file.write_text(foreign_spelling + "\n", encoding="utf-8")

    _run_safe_prune(project_root, "/some/other/unrelated/view")

    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert foreign_spelling in listing, "a locked worktree must never be pruned - got:\n%s" % listing
    assert locked_dir.is_dir()
