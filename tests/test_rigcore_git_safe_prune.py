"""rigcore.git.safe_prune_command (devtools-stacks/rig-core/rigcore/git.py).

rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: bridge.py's own two
worktree call sites (`release_task_worktree`, `drop_empty_branch`) used to end with a bare `git -C
<repo> worktree prune`, run through the canvas's own `execute_bash_command` - exactly the bug 49441df
already fixed for `rig-worktree-gc` (Python) and `sk-worktree` (POSIX shell): it trusts whichever ONE
path view wrote a registration's recorded spelling, and deregisters anything whose spelling that view
cannot resolve, even when the directory is fully intact under a different view. Measured 2026-09-29:
room 5ef39913 (still running at the time) lost its worktree registration and `.git` link this way, and
kontrl-tariff-34's worktree 16e641ba lost its branch the same way, earlier the same day.

`safe_prune_command()` is bridge.py's own version of the same rule - reimplemented as a POSIX shell
script text, because bridge.py's git process for these two call sites never runs locally, only inside
the canvas sandbox. This file proves the generated script behaves identically to sk-worktree's own
`safe_worktree_prune()` (`tests/test_sk_worktree_safe_prune.py`, same three cases): a registration
alive in another view survives, one dead in every view is still cleared, and a locked one is never
touched - run as a real subprocess against a real, throwaway git repository, never a stub.
"""
import os
import shutil
import subprocess
import sys

import conftest

REPO_ROOT = conftest.REPO_ROOT
RIGCORE_PKG_ROOT = os.path.join(REPO_ROOT, "devtools-stacks", "rig-core")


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


def _run_safe_prune(project_root, view_roots):
    """Import `rigcore.git` fresh (this checkout's own copy, `RIGCORE_PKG_ROOT` first on `sys.path`
    the same way `conftest.load_bridge` puts it there for every other test) and run the generated
    `safe_prune_command()` text through a real shell - the same round trip bridge.py itself performs
    via `oh_post("/bash/execute_bash_command", ...)`, just without the canvas hop in between."""
    conftest._purge_rigcore()
    script = (
        "import sys\n"
        "sys.path.insert(0, %r)\n"
        "from rigcore import git as _rigcore_git\n"
        "sys.stdout.write(_rigcore_git.safe_prune_command(%r, view_roots=%r))\n"
    ) % (RIGCORE_PKG_ROOT, str(project_root), tuple(view_roots))
    gen = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=30)
    assert gen.returncode == 0, "generating safe_prune_command failed: %s" % gen.stderr
    out = subprocess.run(conftest.bash_argv(gen.stdout), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "safe_prune_command failed (rc=%s):\nstdout: %s\nstderr: %s" % (
        out.returncode, out.stdout, out.stderr)


def test_safe_prune_never_deletes_a_live_registration_recorded_in_another_view(tmp_path):
    """`busy`'s admin `gitdir` is rewritten to a foreign absolute prefix nothing in this sandbox ever
    created (`/opt/data/cloud/mega/Domains/...`, the live incident's own recorded spelling), simulating
    a registration written by a different host's path view - but its real directory is still fully
    intact under the view this call is told to scan (`view_roots` names the real project parent, the
    same way production names every host's own mount). It must survive."""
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

    _run_safe_prune(project_root, (str(tmp_path / "projects"), "/some/other/unrelated/view"))

    assert busy_dir.is_dir(), "busy's own directory must survive untouched"
    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert busy_foreign in listing, (
        "busy's registration must still exist after safe_prune_command() - got:\n%s" % listing)
    assert "task/demo-busy" in _git(project_root, "branch", "--list", "task/*")
    assert _git(busy_dir, "rev-parse", "--abbrev-ref", "HEAD").strip() == "task/demo-busy"


def test_a_bare_worktree_prune_would_have_dropped_this_same_registration(tmp_path):
    """Proves the bug bridge.py's two call sites actually had, on the exact fixture
    `test_safe_prune_never_deletes_a_live_registration_recorded_in_another_view` above proves the fix
    for: a bare `git worktree prune` (what `release_task_worktree`/`drop_empty_branch` ran before this
    fix) drops `busy`'s registration outright, because it only ever checks the one, foreign spelling -
    it never had a `view_roots` concept to fall back to. This is 5ef39913's own incident shape."""
    project_root = tmp_path / "projects" / "demo"
    _init_repo(project_root)
    worktrees_root = tmp_path / "projects" / ".worktrees"

    busy_cid = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
    busy_dir = _add_worktree(project_root, worktrees_root / busy_cid / "demo", "task/demo-busy")
    (busy_dir / "wip.txt").write_text("still being written\n", encoding="utf-8")
    busy_admin_gitdir = project_root / ".git" / "worktrees" / "demo" / "gitdir"
    busy_foreign = "/opt/data/cloud/mega/Domains/.worktrees/%s/demo" % busy_cid
    busy_admin_gitdir.write_text(busy_foreign + "\n", encoding="utf-8")

    _git(project_root, "worktree", "prune", "-v")

    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert busy_foreign not in listing, (
        "a bare `git worktree prune` was expected to drop busy's registration - got:\n%s" % listing)
    assert busy_dir.is_dir(), "busy's own directory is untouched - only the admin entry is gone"


def test_safe_prune_still_clears_a_registration_dead_in_every_view(tmp_path):
    """The flip side: `dead`'s directory is removed out from under git entirely (genuinely gone, not
    merely misspelled) and its admin `gitdir` is rewritten to the same kind of foreign, nowhere-
    resolvable prefix. The fix must not turn into "never prune anything" - this one must still be
    cleared, the same outcome the old bare `git worktree prune` reached for it."""
    project_root = tmp_path / "projects" / "demo"
    _init_repo(project_root)
    worktrees_root = tmp_path / "projects" / ".worktrees"

    dead_cid = "12121212-1212-1212-1212-121212121212"
    dead_dir = _add_worktree(project_root, worktrees_root / dead_cid / "demo", "task/demo-dead")
    admin_gitdir_file = project_root / ".git" / "worktrees" / "demo" / "gitdir"
    foreign_spelling = "/opt/data/cloud/mega/Domains/.worktrees/%s/demo" % dead_cid
    admin_gitdir_file.write_text(foreign_spelling + "\n", encoding="utf-8")
    shutil.rmtree(dead_dir)   # gone everywhere - not merely misspelled

    _run_safe_prune(project_root, (str(tmp_path / "projects"), "/some/other/unrelated/view"))

    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert "demo-dead" not in listing and foreign_spelling not in listing, (
        "a registration dead in every view must still be cleared - got:\n%s" % listing)


def test_safe_prune_never_touches_a_locked_worktree(tmp_path):
    """`git worktree lock` is the rig's own signal an agent may still be standing in a tree. A locked
    entry must be left alone even when its recorded spelling would otherwise look dead in every view."""
    project_root = tmp_path / "projects" / "demo"
    _init_repo(project_root)
    worktrees_root = tmp_path / "projects" / ".worktrees"

    cid = "33333333-3333-3333-3333-333333333333"
    locked_dir = _add_worktree(project_root, worktrees_root / cid / "demo", "task/demo-locked")
    _git(project_root, "worktree", "lock", str(locked_dir))
    admin_gitdir_file = project_root / ".git" / "worktrees" / "demo" / "gitdir"
    foreign_spelling = "/opt/data/cloud/mega/Domains/.worktrees/%s/demo" % cid
    admin_gitdir_file.write_text(foreign_spelling + "\n", encoding="utf-8")

    _run_safe_prune(project_root, ("/some/other/unrelated/view",))

    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert foreign_spelling in listing, "a locked worktree must never be pruned - got:\n%s" % listing
    assert locked_dir.is_dir()


def test_prune_view_roots_defaults_match_the_rigs_known_spellings():
    """`VIEW_ROOTS_DEFAULT`/`prune_view_roots()` is `config.view_roots()`: the four spellings of 49441df first, then every alias of the
    projects root (design 2026-10-25: the root rename keeps the old spellings valid). sk-worktree and rig-worktree-gc read the same list
    from `rigconf.view_roots()` (tests/test_projects_root_one_place.py holds the two owners equal)."""
    sys.path.insert(0, RIGCORE_PKG_ROOT)
    conftest._purge_rigcore()
    from rigcore import git as _rigcore_git
    import rigcore.common.config as _cfg
    assert _rigcore_git.VIEW_ROOTS_DEFAULT[:4] == (
        "/workspace", "/projects", "/opt/data/cloud/mega/Domains", "/mnt/mega")
    assert set(_cfg.ROOT_ALIASES) <= set(_rigcore_git.VIEW_ROOTS_DEFAULT)
    assert _rigcore_git.prune_view_roots() == _rigcore_git.VIEW_ROOTS_DEFAULT


def test_prune_view_roots_overridable_by_env(monkeypatch):
    """The same override point sk-worktree's own `SK_PRUNE_VIEW_ROOTS` and rig-worktree-gc's own
    `RIG_WORKTREE_GC_VIEW_ROOTS` already give (49441df) - so a test, or a host gaining a new view,
    never needs to patch source to prove or extend this."""
    sys.path.insert(0, RIGCORE_PKG_ROOT)
    conftest._purge_rigcore()
    from rigcore import git as _rigcore_git
    monkeypatch.setenv("RIG_BRIDGE_PRUNE_VIEW_ROOTS", "/a /b/c")
    assert _rigcore_git.prune_view_roots() == ("/a", "/b/c")
