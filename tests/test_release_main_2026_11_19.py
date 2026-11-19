"""rig/release-main (2026-11-19, README.md "Branches"): main, the release line, moves only to a commit already in origin/installed and only
forward; dry by default, `--yes` pushes. Tier 1: a real origin running the real branch-guard hook, the tool run as a process in a clone.
"""
import os
import shutil
import subprocess
import sys
import types

import pytest

import conftest

TOOL = os.path.join(conftest.REPO_ROOT, "rig", "release-main")
GUARD = os.path.join(conftest.REPO_ROOT, "rig", "branch-guard")
pytestmark = pytest.mark.skipif(shutil.which("git") is None or os.name == "nt", reason="needs git and a POSIX file system")


def git(cwd, *args):
    done = subprocess.run(["git", "-C", str(cwd)] + list(args), capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def commit(work, name):
    (work / "f.txt").write_text(name + "\n", encoding="utf-8")
    git(work, "add", "f.txt")
    git(work, "commit", "-q", "-m", name)
    return git(work, "rev-parse", "HEAD")


@pytest.fixture
def world(tmp_path, monkeypatch):
    """origin: main = one, installed = two, future = three (each the child of the one before); the clone `work` at three."""
    for key in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv("GIT_%s_NAME" % key, "t")
        monkeypatch.setenv("GIT_%s_EMAIL" % key, "t@t")
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    shutil.copy(GUARD, str(origin / "hooks" / "pre-receive"))
    os.chmod(str(origin / "hooks" / "pre-receive"), 0o755)
    git(origin, "config", "branchguard.model", "studio")
    git(tmp_path, "clone", "-q", str(origin), str(work))
    one = commit(work, "one")
    git(work, "push", "-q", "origin", "HEAD:future", "HEAD:installed", "HEAD:main")
    two = commit(work, "two")
    git(work, "push", "-q", "origin", "HEAD:future", "HEAD:installed")
    three = commit(work, "three")
    git(work, "push", "-q", "origin", "HEAD:future")
    return types.SimpleNamespace(origin=origin, work=work, one=one, two=two, three=three)


def run(w, *args):
    done = subprocess.run([sys.executable, "-I", TOOL] + list(args), cwd=str(w.work), capture_output=True, text=True)
    return done.returncode, done.stdout


def main_of(w):
    return git(w.origin, "rev-parse", "refs/heads/main")


def test_without_yes_it_only_says_what_it_would_push(world):
    rc, out = run(world, world.two)
    assert rc == 0 and "would move origin/main" in out and "nothing pushed" in out
    assert main_of(world) == world.one


def test_with_yes_main_moves_to_a_deployed_commit(world):
    rc, out = run(world, world.two, "--yes")
    assert rc == 0 and "moved origin/main" in out, out
    assert main_of(world) == world.two
    rc, out = run(world, world.two, "--yes")
    assert rc == 0 and "nothing to do" in out


def test_a_commit_not_yet_deployed_is_refused(world):
    rc, out = run(world, world.three, "--yes")
    assert rc == 2 and "REFUSED" in out and "not in origin/installed" in out and "rig/rig-ship" in out
    assert main_of(world) == world.one


def test_a_main_that_is_not_an_ancestor_is_refused(world):
    off = git(world.work, "commit-tree", "%s^{tree}" % world.one, "-m", "an unrelated root")
    git(world.work, "push", "-q", "origin", "%s:refs/heads/side" % off)
    git(world.origin, "update-ref", "refs/heads/main", off)              # a main off the line (set behind the hook's back)
    rc, out = run(world, world.two, "--yes")
    assert rc == 2 and "only fast-forwards" in out
    assert main_of(world) == off


def test_an_unknown_commit_is_a_usage_error(world):
    rc, out = run(world, "no-such-ref")
    assert rc == 4 and "no commit" in out
