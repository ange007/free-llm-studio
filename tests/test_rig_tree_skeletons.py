"""devtools-stacks/host-scripts/rig-tree-skeletons - rig-bridge-2026-09-30-a-released-worktree-comes-back-
as-an-empty-git-init, the sweep half.

Measured 2026-09-30 on the app host: 43 `.worktrees/<cid>/<project>/.git` directories that are bare
`git init` skeletons (born at 05:16, 08:01-08:02 and 11:37, the times the canvas restarted or a
reviewer was started in a released path). The sweep must list exactly those - and nothing that a
canonical repository knows, nothing that holds a commit, a ref or any file - and it must change nothing
without `--apply`. Run against real throwaway git repositories, never stubs.
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

import pytest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "devtools-stacks", "host-scripts", "rig-tree-skeletons")


def _load():
    loader = importlib.machinery.SourceFileLoader("rig_tree_skeletons_under_test", SCRIPT)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=*", "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _skeleton(path, node_modules=True):
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True, capture_output=True)
    if node_modules:
        try:
            os.symlink("../../../elsewhere/node_modules", str(path / "node_modules"))
        except (OSError, NotImplementedError):
            pass


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "Domains"
    repo = root / "components" / "pie-js"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "master")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_bytes(b"a\n")
    _git(repo, "add", "a.txt")
    _git(repo, "commit", "-q", "-m", "init")
    _git(repo, "branch", "task/live")
    wt = root / ".worktrees"
    live = wt / "11111111-aaaa" / "pie-js"
    live.parent.mkdir(parents=True)
    _git(repo, "worktree", "add", str(live), "task/live")
    return root, repo, wt



def test_lists_skeletons_and_only_skeletons(tree):
    root, repo, wt = tree
    mod = _load()
    _skeleton(wt / "22222222-bbbb" / "vicus")
    _skeleton(wt / "33333333-cccc" / "poster-gen", node_modules=False)
    with_file = wt / "44444444-dddd" / "vicus"
    _skeleton(with_file)
    (with_file / "notes.txt").write_text("keep me\n", encoding="utf-8")
    with_commit = wt / "55555555-eeee" / "vicus"
    _skeleton(with_commit)
    _git(with_commit, "config", "user.email", "t@example.com")
    _git(with_commit, "config", "user.name", "t")
    _git(with_commit, "commit", "-q", "--allow-empty", "-m", "history")
    scratch = wt / "_merge-abc" / "pie-js"
    _skeleton(scratch)

    found, skipped = mod.scan(str(root))
    assert sorted(i["cid"] for i in found) == ["22222222-bbbb", "33333333-cccc"]
    left = sorted(os.path.basename(os.path.dirname(s["path"])) for s in skipped)
    assert left == ["44444444-dddd", "55555555-eeee"]
    assert all(i["uid"] == os.stat(i["path"]).st_uid for i in found)


def test_a_registered_worktree_is_never_listed(tree):
    root, repo, wt = tree
    found, _skipped = _load().scan(str(root))
    assert found == []
    assert (wt / "11111111-aaaa" / "pie-js" / ".git").is_file()


def test_dry_run_changes_nothing_and_says_so(tree, capsys):
    root, repo, wt = tree
    mod = _load()
    _skeleton(wt / "22222222-bbbb" / "vicus")
    assert mod.main(["--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "1 skeleton(s)" in out and "22222222-bbbb" in out
    assert "nothing was changed" in out
    assert (wt / "22222222-bbbb" / "vicus" / ".git").is_dir()


def test_apply_removes_the_skeleton_and_the_empty_room_dir_and_nothing_else(tree):
    root, repo, wt = tree
    mod = _load()
    _skeleton(wt / "22222222-bbbb" / "vicus")
    keep = wt / "33333333-cccc" / "vicus"
    _skeleton(keep)
    (keep / "notes.txt").write_text("keep me\n", encoding="utf-8")
    assert mod.main(["--root", str(root), "--apply"]) == 0
    assert not (wt / "22222222-bbbb").exists()
    assert (keep / "notes.txt").is_file() and (keep / ".git").is_dir()
    assert (wt / "11111111-aaaa" / "pie-js" / ".git").is_file()
    assert "task/live" in _git(repo, "branch", "--list", "task/*")
    assert "11111111-aaaa" in _git(repo, "worktree", "list", "--porcelain")


def test_apply_rechecks_before_removing(tree):
    root, repo, wt = tree
    mod = _load()
    victim = wt / "22222222-bbbb" / "vicus"
    _skeleton(victim)
    found, _ = mod.scan(str(root))
    (victim / "late.txt").write_text("appeared after the scan\n", encoding="utf-8")
    ok, note = mod.remove(found[0])
    assert ok is False and "no longer a skeleton" in note
    assert (victim / "late.txt").is_file() and (victim / ".git").is_dir()
