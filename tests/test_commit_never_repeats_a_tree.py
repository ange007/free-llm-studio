"""rig-bridge-2026-10-13-a-room-task-file-flips-and-moves-the-head-every-pass.

Two rooms on one branch each saw the other's commit as a reversal in their own tree and committed it back, one
commit per goal-watch pass. `git_commit_task` makes no commit whose tree equals one of the branch's last commits'.
"""
import os
import subprocess
import sys

import conftest


def _git(cwd, *args):
    out = subprocess.run(("git",) + args, cwd=str(cwd), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def _load(root, monkeypatch):
    conftest._purge_rigcore()
    monkeypatch.syspath_prepend(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core"))
    from rigcore import git as g

    def oh_post(path, body):
        out = subprocess.run(conftest.bash_argv(body["command"]), capture_output=True, text=True, timeout=60)
        return {"stdout": out.stdout}

    monkeypatch.setattr(g._canvas, "oh_post", oh_post)
    monkeypatch.setattr(g._records, "task_root", lambda cid, project: str(root))
    monkeypatch.setattr(g._records, "recall_goal", lambda cid: {})
    return g


def test_an_undo_of_the_previous_commit_is_not_committed(tmp_path, monkeypatch):
    root = tmp_path / "p"
    root.mkdir()
    _git(root, "init", "-q", "-b", "task/x")
    _git(root, "config", "user.email", "t@e")
    _git(root, "config", "user.name", "t")
    (root / "f.md").write_text("spec\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    g = _load(root, monkeypatch)

    (root / "f.md").write_text("agent\n", encoding="utf-8")
    assert g.git_commit_task(["p"], "t")[0][1] not in (None, "?")       # a real change commits
    head = _git(root, "rev-parse", "HEAD")

    (root / "f.md").write_text("spec\n", encoding="utf-8")              # the sibling room's stale tree: the undo
    assert g.git_commit_task(["p"], "t") == []
    assert _git(root, "rev-parse", "HEAD") == head

    (root / "f.md").write_text("third\n", encoding="utf-8")             # new work still commits
    assert g.git_commit_task(["p"], "t")[0][1] not in (None, "?")
    assert _git(root, "rev-parse", "HEAD") != head
