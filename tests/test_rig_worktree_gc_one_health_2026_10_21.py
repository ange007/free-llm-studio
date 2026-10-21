"""rig-worktree-2026-10-21: `rig-worktree-gc` and `restore_tree_script` call a tree broken by the same rule, and the GC reads it as the manager does.

Measured on CT 109: 13 old rooms had their tree re-added by the bridge ~45 times each in 48 h and removed by `rig-worktree-gc` every hour as "broken
(git cannot read it)" - 757 such verdicts in two days, a salvage tarball each. The trees were not broken. A systemd service has no `$HOME`, so git never
read `/root/.gitconfig` (`safe.directory = *`); the trees belong to uid 10001 (the canvas user), the GC runs as root, and git answered "detected dubious
ownership" to every `rev-parse`. By hand (with `$HOME`) the same tree read healthy. Now every git call of the GC carries `-c safe.directory=*`, the health
rule is the restore's own (`.git` is a file and HEAD resolves), a tree the rig re-added a moment ago is not removed at once, and a salvage never overwrites
an earlier one. (The ownership itself cannot be made in a test run by one user: the argv is what is pinned.)"""
import importlib
import os
import subprocess
import time

import conftest

from test_rig_worktree_gc import _add_worktree, _git, _init_repo, _load, _projects_root, _worktrees_root

CID = "77777777-7777-7777-7777-777777777777"


def test_every_git_call_of_the_gc_carries_safe_directory(tmp_path, monkeypatch):
    module = _load(tmp_path)
    seen = []
    real = subprocess.run
    monkeypatch.setattr(module.subprocess, "run", lambda argv, *a, **k: (seen.append(list(argv)), real(argv, *a, **k))[1])
    module._git("rev-parse", "HEAD", cwd=str(tmp_path))
    assert seen[0][:3] == ["git", "-c", "safe.directory=*"] and seen[0][3:] == ["rev-parse", "HEAD"]


def test_the_gc_and_the_restore_script_share_one_definition_of_healthy(tmp_path):
    module = _load(tmp_path)
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    git = importlib.import_module("rigcore.git")
    assert tuple(module.TREE_HEALTH_ARGS) == tuple(git.TREE_HEALTH_ARGS) == ("rev-parse", "HEAD")
    script = git.restore_tree_script("/r/proj", "/r/.worktrees/x/proj", "task/b")
    assert "if [ -f \"$p/.git\" ] && git -c 'safe.directory=*' -C \"$p\" rev-parse HEAD >/dev/null 2>&1; then" in script


def test_a_healthy_tree_is_judged_by_its_status_without_home_or_a_global_config(tmp_path, monkeypatch):
    """No `$HOME`, no global config: the clean tree of a finished room is `remove-registration`, never `salvage-remove` / "broken"."""
    module = _load(tmp_path)
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    d = _add_worktree(project_root, CID, "demo", "task/demo-7", _worktrees_root(tmp_path))
    module.conversation_status = lambda c: "finished"
    monkeypatch.delenv("HOME", raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    assert module.tree_healthy(str(d)) is True
    rows = module.run(apply_=False)
    assert rows[0]["decision"] == "remove-registration", rows


def test_a_git_init_skeleton_and_a_dangling_link_are_not_healthy(tmp_path):
    module = _load(tmp_path)
    skeleton = tmp_path / "skeleton"
    skeleton.mkdir()
    subprocess.run(["git", "init", "-q", str(skeleton)], check=True, capture_output=True)
    assert module.tree_healthy(str(skeleton)) is False                       # `.git` is a directory: the restore moves it aside too
    dangling = tmp_path / "dangling"
    dangling.mkdir()
    (dangling / ".git").write_text("gitdir: /nowhere/.git/worktrees/x\n", encoding="utf-8")
    assert module.tree_healthy(str(dangling)) is False


def test_a_tree_the_rig_re_added_a_moment_ago_is_kept_and_an_old_one_goes(tmp_path):
    module = _load(tmp_path, env={"RIG_WORKTREE_GC_RESTORED_GRACE_S": "21600"})
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    d = _add_worktree(project_root, CID, "demo", "task/demo-7", _worktrees_root(tmp_path))
    module.conversation_status = lambda c: "finished"
    rows = module.run(apply_=True)
    assert rows[0]["decision"] == "skip" and "re-added by the rig" in rows[0]["why"] and d.is_dir()
    old = time.time() - 7 * 3600
    os.utime(str(d / ".git"), (old, old))
    rows = module.run(apply_=True)
    assert rows[0]["decision"] == "remove-registration" and rows[0]["removed"] is True and not d.exists()


def test_a_dirty_tree_is_kept_whatever_its_age(tmp_path):
    module = _load(tmp_path)
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    d = _add_worktree(project_root, CID, "demo", "task/demo-7", _worktrees_root(tmp_path))
    (d / "work.txt").write_text("not committed\n", encoding="utf-8")
    module.conversation_status = lambda c: "finished"
    rows = module.run(apply_=True)
    assert rows[0]["decision"] == "keep" and (d / "work.txt").is_file()


def test_a_salvage_never_overwrites_an_earlier_one(tmp_path):
    module = _load(tmp_path)
    tree = tmp_path / "t" / "demo"
    tree.mkdir(parents=True)
    (tree / "a.txt").write_text("first\n", encoding="utf-8")
    first, _ = module.salvage(str(tree), CID, "demo", True)
    (tree / "a.txt").write_text("second\n", encoding="utf-8")
    second, _ = module.salvage(str(tree), CID, "demo", True)
    assert first.endswith("salvage-gc-77777777-demo.tgz") and second != first
    assert os.path.isfile(first) and os.path.isfile(second)
