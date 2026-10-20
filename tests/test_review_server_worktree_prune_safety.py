"""review-server's own `git worktree prune` call sites never drop a registration that is alive under
a DIFFERENT path view than the one this process happens to read the project under.

Task: docs/TASKS/proposed/rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees.md

Evidence (2026-09-29 16:27-16:28 UTC): review-server's task-close path closed pie-js rooms 5c0b134a
and 5ea30d19 just before room 5ef39913 (and 5ea30d19 itself) lost their worktree registrations - a bare,
whole-project `git worktree prune` trusts a registration's recorded absolute path under whatever
filesystem view the pruning process happens to run under (109's own `/mnt/mega`, the application
host's `/opt/data/cloud/mega/Domains`, the canvas container's `/workspace`/`/projects`); a live
worktree recorded under a spelling that view cannot resolve reads as gone and is deregistered, even
though its directory is fully intact under a different view.

`rig-worktree-gc`/`sk-worktree` (docs/TASKS/done, same incident) already fixed their own bare prunes
by scoping every removal to one registration's own path (`git worktree remove --force <that path>`,
proven live to clear an admin entry cleanly even when the directory itself is already gone - no bare
`worktree prune` needed at all). review-server's own four call sites get the same treatment, each one
already isolated to a single, specific worktree it just created or just decided to drop:

- `move_task_file_committed()`'s own `_prune()` (task-close path, ~line 2619): already calls
  `worktree remove --force <merge_checkout>` for its own scratch integration worktree first - the
  trailing bare `worktree prune` right after it is pure collateral risk, deleted outright.
- `_release_worktree()` (~line 4778): after `rm -rf`ing a worktree whose `.git` is too broken for
  `worktree remove` to read, the bare `worktree prune` that used to "clear the now-dangling
  registration" is replaced with a second, scoped `worktree remove --force <path>` naming only that
  worktree's own entry.
- `sweep_initializing_worktrees()` (~line 5740): already calls `worktree remove --force <path>` per
  leaked entry inside its own loop - the bare `worktree prune` run once after the loop is deleted, for
  the same reason as the task-close path.
- `drop_unguarded_room()` (~line 5851): the remote shell script it hands the canvas already runs
  `git worktree remove --force <workdir>` for the one worktree being dropped - the bare
  `git worktree prune` appended after it is dropped from the script text.

No shared rigcore helper for this existed on origin/main when this file was written (checked:
`devtools-stacks/rig-core/rigcore/` has no worktree-prune-safety module), so - like rig-worktree-gc
and sk-worktree - review-server keeps a self-contained fix rather than importing something that does
not exist yet.
"""
import subprocess
import time

import conftest


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _git_allow_fail(root, *args, timeout=30):
    return subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                          capture_output=True, text=True, timeout=timeout)


def _init_project(projects_root, project="demo-proj"):
    root = projects_root / project
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")
    (root / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
    return root


def _write_and_commit_task(root, task_id):
    path = root / "docs" / "TASKS" / (task_id + ".md")
    path.write_text(
        "---\nid: %s\nproject: demo-proj\nsource: owner\nseverity: minor\n"
        "acceptance: \"it works\"\ngenerated_by: test\nproposed_on: 2026-09-27\n---\n\n# %s\n"
        % (task_id, task_id), encoding="utf-8")
    _git(root, "add", "docs/TASKS/%s.md" % task_id)
    _git(root, "commit", "-q", "-m", "task: %s" % task_id)
    return path


def _add_worktree(root, leaf, branch, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    _git(root, "worktree", "add", "-b", branch, str(dest), "master")
    return dest


def _rewrite_admin_gitdir_to_foreign_spelling(root, dest, foreign_prefix):
    """Simulate a registration written by a DIFFERENT path view than the one this test process reads
    the project under - the exact shape the live incident measured: `git worktree add` run under one
    host's mount records that host's own absolute spelling, unreadable from another host's.

    `dest` is the worktree directory `_add_worktree()` just created - the admin entry is found by
    matching its recorded `gitdir` content against `dest`'s own `.git` file, never by name: two
    worktrees added under the same leaf (e.g. two projects both named `demo-proj`) get admin
    directories named `demo-proj` and `demo-proj1` by git itself, so guessing the name by the leaf
    alone silently rewrites the WRONG worktree's registration."""
    dest_gitfile = str(dest / ".git").replace("\\", "/")
    worktrees_admin = root / ".git" / "worktrees"
    hits = []
    for entry in worktrees_admin.iterdir():
        gitdir = entry / "gitdir"
        if not gitdir.is_file():
            continue
        recorded = gitdir.read_text(encoding="utf-8").strip().replace("\\", "/")
        if recorded == dest_gitfile:
            hits.append(gitdir)
    assert len(hits) == 1, (
        "expected exactly one admin entry recording %r, found %d (%s) - admin entries: %s"
        % (dest_gitfile, len(hits), hits, sorted(p.name for p in worktrees_admin.iterdir())))
    hits[0].write_text(foreign_prefix + "/.git\n", encoding="utf-8")


# --------------------------------------------------------------------------------------------------
# 1. move_task_file_committed()'s own _prune() (task-close path)
# --------------------------------------------------------------------------------------------------

def test_task_close_prune_never_deletes_a_live_registration_in_another_view(review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_and_commit_task(root, "demo-a")

    # A second, live, currently-busy worktree - registered by "a different host's own view", the same
    # way the real incident's 5ef39913/5ea30d19 worktrees were recorded by the application host's own
    # CANON_ROOT spelling while review-server's task-close ran under 109's PROJECTS_ROOT.
    busy_dir = _add_worktree(root, "demo-proj",
                             "task/demo-busy", projects_root / ".worktrees" / "busy" / "demo-proj")
    (busy_dir / "wip.txt").write_text("still being written\n", encoding="utf-8")
    foreign = "/opt/data/cloud/mega/Domains/.worktrees/busy-cid/demo-proj"
    _rewrite_admin_gitdir_to_foreign_spelling(root, busy_dir, foreign)

    before_listing = _git(root, "worktree", "list", "--porcelain")
    assert foreign in before_listing

    done_rel, why = rs.move_task_file_committed(
        "demo-proj", "demo-a", "file: demo-a merged, task moved to done/",
        name="agent", email="agent@local")

    assert done_rel == "docs/TASKS/done/demo-a.md", why
    assert (root / "docs" / "TASKS" / "done" / "demo-a.md").is_file()

    after_listing = _git(root, "worktree", "list", "--porcelain")
    assert foreign in after_listing, (
        "the busy worktree's own registration must survive the task-close prune - got:\n%s"
        % after_listing)
    assert busy_dir.is_dir(), "busy's directory must survive untouched"
    assert "task/demo-busy" in _git(root, "branch", "--list", "task/*")


# --------------------------------------------------------------------------------------------------
# 2. _release_worktree()
# --------------------------------------------------------------------------------------------------

def test_release_worktree_removes_only_its_own_registration(review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)

    broken_dir = _add_worktree(root, "demo-proj",
                               "task/demo-broken", projects_root / ".worktrees" / "broken" / "demo-proj")
    # Break it the way pie-js-15's 0c6429f5 was broken: `.git` replaced by a plain directory, so
    # `git worktree remove --force` refuses ("is not a .git file") and falls through to rm -rf + a
    # registration cleanup.
    dot_git = broken_dir / ".git"
    _git_allow_fail(root, "worktree", "unlock", str(broken_dir))
    import shutil
    if dot_git.is_file():
        dot_git.unlink()
    dot_git.mkdir()

    busy_dir = _add_worktree(root, "demo-proj",
                             "task/demo-busy", projects_root / ".worktrees" / "busy" / "demo-proj")
    (busy_dir / "wip.txt").write_text("still being written\n", encoding="utf-8")
    foreign = "/opt/data/cloud/mega/Domains/.worktrees/busy-cid/demo-proj"
    _rewrite_admin_gitdir_to_foreign_spelling(root, busy_dir, foreign)

    ok, why = rs._release_worktree(str(root), str(broken_dir))

    assert ok, why
    listing = _git(root, "worktree", "list", "--porcelain")
    assert str(broken_dir).replace("\\", "/") not in listing.replace("\\", "/")
    assert foreign in listing, (
        "the busy worktree's own registration must survive _release_worktree()'s own cleanup - got:\n%s"
        % listing)
    assert busy_dir.is_dir(), "busy's directory must survive untouched"
    assert "task/demo-busy" in _git(root, "branch", "--list", "task/*")


# --------------------------------------------------------------------------------------------------
# 3. sweep_initializing_worktrees()
# --------------------------------------------------------------------------------------------------

def _canvas_says_404(rs):
    """The canvas answers 404 for every conversation: `stop_room_before_removal` reads "no such room" as stopped, a confirmed answer."""
    import urllib.error

    def canvas(path, timeout=0):
        raise urllib.error.HTTPError(path, 404, "Not Found", {}, None)
    rs.canvas = canvas
    rs.interrupt_room = lambda cid, timeout=0: 404


def test_sweep_initializing_worktrees_keeps_a_tree_whose_room_the_canvas_cannot_confirm_stopped(review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    rs.PROJECTS_ROOT = str(projects_root)
    root = _init_project(projects_root)
    leaked_dir = _add_worktree(root, "demo-proj", "openhands/leaked-cid", projects_root / ".worktrees" / "leaked-cid" / "demo-proj")
    _git(root, "worktree", "lock", str(leaked_dir), "--reason", "initializing")
    old = time.time() - (rs.WORKTREE_LEAK_AGE + 30)
    import os
    os.utime(leaked_dir, (old, old))
    rs.stop_room_before_removal = lambda cid, **kw: False
    assert rs.sweep_initializing_worktrees("demo-proj") == []
    assert leaked_dir.is_dir() and "openhands/leaked-cid" in _git(root, "worktree", "list", "--porcelain")


def test_sweep_initializing_worktrees_never_bare_prunes(review_server, tmp_path):
    rs = review_server
    projects_root = tmp_path / "projects"
    rs.PROJECTS_ROOT = str(projects_root)
    root = _init_project(projects_root)

    leaked_dir = _add_worktree(root, "demo-proj",
                               "openhands/leaked-cid",
                               projects_root / ".worktrees" / "leaked-cid" / "demo-proj")
    _git(root, "worktree", "lock", str(leaked_dir), "--reason", "initializing")
    # Old enough that sweep_initializing_worktrees() treats it as leaked, not merely slow.
    old = time.time() - (rs.WORKTREE_LEAK_AGE + 30)
    import os
    os.utime(leaked_dir, (old, old))

    busy_dir = _add_worktree(root, "demo-proj",
                             "task/demo-busy", projects_root / ".worktrees" / "busy" / "demo-proj")
    (busy_dir / "wip.txt").write_text("still being written\n", encoding="utf-8")
    foreign = "/opt/data/cloud/mega/Domains/.worktrees/busy-cid/demo-proj"
    _rewrite_admin_gitdir_to_foreign_spelling(root, busy_dir, foreign)

    _canvas_says_404(rs)          # the leaked create's conversation does not exist: nothing references its tree (rig-room-2026-10-19)
    removed = rs.sweep_initializing_worktrees("demo-proj")

    assert [p.replace("\\", "/") for p in removed] == [str(leaked_dir).replace("\\", "/")], removed
    listing = _git(root, "worktree", "list", "--porcelain")
    assert foreign in listing, (
        "the busy worktree's own registration must survive the leaked-worktree sweep - got:\n%s"
        % listing)
    assert busy_dir.is_dir(), "busy's directory must survive untouched"
    assert "task/demo-busy" in _git(root, "branch", "--list", "task/*")


# --------------------------------------------------------------------------------------------------
# 4. drop_unguarded_room()'s own remote script text
# --------------------------------------------------------------------------------------------------

def test_drop_unguarded_room_script_never_bare_prunes(review_server):
    rs = review_server
    captured = {}

    def fake_post_json(url, body, timeout=60):
        captured["script"] = body.get("command", "")
        return {"stdout": "TREE:gone\n", "stderr": ""}

    rs.post_json = fake_post_json
    rs.room_keys = None

    said = rs.drop_unguarded_room(
        "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "demo-proj",
        "/workspace/demo-proj/.worktrees/aaaaaaaa/demo-proj", [], keyed=False)

    assert "script" in captured, said
    assert "worktree prune" not in captured["script"], (
        "the remote script must never run a bare, whole-project `git worktree prune` - got:\n%s"
        % captured["script"])
    assert "worktree remove --force" in captured["script"], captured["script"]
