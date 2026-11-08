"""The gate's fail-to-pass scratch trees (`f2p-<cid8>`) do not outlive their run.

2026-11-08: 203 of them (7.4 GB) sat under the app host's .worktrees, the disk 87 % full. The gate removes its tree with `git worktree remove`
from the agent server (uid 10001 over NFS), which stops at the first file a test run made as root and leaves the registration; sk-run's tree-rm
then refused a registered tree, and sk-worktree's gc judged the leftover as a room's tree holding "uncommitted changes" and kept it.
"""
import os
import subprocess
import time

import conftest
from test_sk_run_gate import host, sk  # noqa: F401  (the sk-run harness and its fixture)

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-worktree")


def _git(cwd, *args):
    out = subprocess.run(("git", "-c", "user.email=t@example.com", "-c", "user.name=t") + args, cwd=str(cwd), capture_output=True,
                         text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout


def _repo(path):
    _git(path, "init", "-q", "-b", "master")
    (path / "README.md").write_text("x\n")
    _git(path, "add", "README.md")
    _git(path, "commit", "-q", "-m", "init")


def _registered(repo, tree):
    return ("worktree %s" % tree) in _git(repo, "worktree", "list", "--porcelain")


def test_tree_rm_deregisters_a_gate_scratch_tree_but_still_refuses_a_rooms(host):  # noqa: F811
    repo = host / "projects" / "kontrl"
    _repo(repo)
    scratch = host / "projects" / ".worktrees" / "f2p-abcd1234" / "kontrl"
    room = host / "projects" / ".worktrees" / "beef0001-0000" / "kontrl"
    for tree in (scratch, room):
        tree.parent.mkdir(parents=True)
        _git(repo, "worktree", "add", "-q", "--detach", str(tree), "master")
    rc, out, err = sk(host, "tree-rm kontrl --in=f2p-abcd1234")
    assert rc == 0 and "removed: %s" % scratch in out, out + err
    assert not scratch.exists() and not _registered(repo, scratch)
    rc, out, err = sk(host, "tree-rm kontrl --in=beef0001-0000")
    assert rc == 2 and "still a registered worktree" in err, "a room's registered tree stays out of reach"
    assert room.exists() and _registered(repo, room)


def _age(path, hours):
    t = time.time() - hours * 3600
    for dirpath, dirnames, filenames in os.walk(str(path)):
        for name in dirnames + filenames:
            p = os.path.join(dirpath, name)
            if not os.path.islink(p):
                os.utime(p, (t, t))
    os.utime(str(path), (t, t))


def test_gc_removes_a_stale_gate_scratch_tree_and_keeps_a_fresh_one_and_a_rooms_work(tmp_path):
    canon = tmp_path / "Domains"
    proj = canon / "components" / "libx"
    proj.mkdir(parents=True)
    _repo(proj)
    root = canon / ".worktrees"
    trees = {}
    for key in ("f2p-stale001", "f2p-fresh002", "cafe0003"):
        tree = root / key / "libx"
        tree.parent.mkdir(parents=True)
        _git(proj, "worktree", "add", "-q", "--detach", str(tree), "master")
        (tree / "dirty.txt").write_text("work\n")
        trees[key] = tree
    _age(trees["f2p-stale001"], 7)
    _age(trees["cafe0003"], 7)
    roster = root / ".live-rooms"
    roster.write_text("asof=%d\n" % (time.time() + 60))
    (tmp_path / "stacks").mkdir()
    env = dict(os.environ)
    env.update({"SK_ROOT": str(root), "SK_CANON": str(canon), "SK_STACKS": str(tmp_path / "stacks"), "SK_ROSTER": str(roster),
                "SK_KEPT": str(root / ".kept-trees"), "WORKTREE_PATH_ALIASES": str(tmp_path / "noalias"), "SK_LIB": os.path.dirname(SCRIPT)})
    out = subprocess.run(conftest.bash_argv("bash %s gc" % SCRIPT.replace("\\", "/")), env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    assert not (root / "f2p-stale001").exists(), out.stdout
    assert not _registered(proj, trees["f2p-stale001"]), "its registration goes with it"
    assert (trees["f2p-fresh002"] / "dirty.txt").is_file(), "a scratch tree a gate run may still be using is left"
    assert (trees["cafe0003"] / "dirty.txt").read_text() == "work\n", "a room's tree with work is kept, as before"
