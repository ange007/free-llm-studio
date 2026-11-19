"""rig/branch-guard, the pre-receive hook of the branch model (2026-11-19): future only fast-forwards, installed only moves to a commit already
in future (rig-ship's rollback commit with `-o rig-rollback` excepted, and logged), main only moves to a commit already in installed (studio) or
future (core); every other ref passes. Tier 1: a real bare repository with the hook installed, pushes from a clone.
"""
import os
import shutil
import subprocess
import types

import pytest

import conftest

GUARD = os.path.join(conftest.REPO_ROOT, "rig", "branch-guard")
pytestmark = pytest.mark.skipif(shutil.which("git") is None or os.name == "nt", reason="needs git and a POSIX file system")


def git(cwd, *args, check=True):
    done = subprocess.run(["git", "-C", str(cwd)] + list(args), capture_output=True, text=True)
    assert done.returncode == 0 or not check, done.stderr
    return done


def commit(work, name):
    (work / "f.txt").write_text(name + "\n", encoding="utf-8")
    git(work, "add", "f.txt")
    git(work, "commit", "-q", "-m", name)
    return git(work, "rev-parse", "HEAD").stdout.strip()


def tip(origin, branch):
    return git(origin, "rev-parse", "refs/heads/" + branch).stdout.strip()


@pytest.fixture
def make(tmp_path, monkeypatch):
    for key in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv("GIT_%s_NAME" % key, "t")
        monkeypatch.setenv("GIT_%s_EMAIL" % key, "t@t")

    def build(model, branches=("future", "installed", "main")):
        origin, work = tmp_path / ("%s.git" % model), tmp_path / ("%s-work" % model)
        git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
        shutil.copy(GUARD, str(origin / "hooks" / "pre-receive"))
        os.chmod(str(origin / "hooks" / "pre-receive"), 0o755)
        if model:
            git(origin, "config", "branchguard.model", model)
        git(origin, "config", "receive.advertisePushOptions", "true")
        git(tmp_path, "clone", "-q", str(origin), str(work))
        one = commit(work, "one")
        git(work, "push", "-q", "origin", *["HEAD:refs/heads/%s" % b for b in branches])     # one push: main is judged with future's new tip
        return types.SimpleNamespace(origin=origin, work=work, one=one)
    return build


def push(w, *specs, options=()):
    return git(w.work, "push", *["-o%s" % o for o in options], "origin", *specs, check=False)


def refused(done, ref, *words):
    lines = [line for line in done.stderr.splitlines() if "branch-guard: REFUSED" in line]
    assert done.returncode != 0 and lines, done.stderr
    assert any(ref in line and "Fix:" in line and 'README.md "Branches"' in line and all(w in line for w in words) for line in lines), lines


def test_future_fast_forwards_and_refuses_a_rewind_and_a_deletion(make):
    w = make("studio")
    two = commit(w.work, "two")
    assert push(w, "HEAD:future").returncode == 0 and tip(w.origin, "future") == two
    refused(push(w, "+%s:refs/heads/future" % w.one), "refs/heads/future", "only fast-forwards")
    refused(push(w, ":refs/heads/future"), "refs/heads/future", "never deleted")
    assert tip(w.origin, "future") == two


def test_installed_moves_only_to_a_commit_already_in_future_or_in_the_same_push(make):
    w = make("studio")
    two = commit(w.work, "two")
    refused(push(w, "HEAD:installed"), "refs/heads/installed", "rig/rig-ship", "not in future")
    assert tip(w.origin, "installed") == w.one
    assert push(w, "HEAD:future", "HEAD:installed").returncode == 0                       # future's new tip holds it
    assert tip(w.origin, "installed") == two
    refused(push(w, "+%s:refs/heads/installed" % w.one), "refs/heads/installed", "only fast-forwards")
    refused(push(w, ":refs/heads/installed"), "refs/heads/installed", "never deleted")


def test_a_rollback_commit_needs_the_rig_rollback_option_and_is_logged(make):
    w = make("studio")
    failed = commit(w.work, "failed ship")
    assert push(w, "HEAD:future").returncode == 0
    rollback = git(w.work, "commit-tree", "%s^{tree}" % w.one, "-p", failed, "-m", "rollback").stdout.strip()   # what rig-ship --rollback builds
    refused(push(w, "%s:refs/heads/installed" % rollback), "refs/heads/installed", "not in future")
    done = push(w, "%s:refs/heads/installed" % rollback, options=["rig-rollback"])
    assert done.returncode == 0 and "rig-rollback" in done.stderr, done.stderr
    assert tip(w.origin, "installed") == rollback
    assert "rig-rollback: refs/heads/installed" in (w.origin / "branch-guard.log").read_text(encoding="utf-8")
    git(w.work, "fetch", "-q", "origin")
    refused(push(w, "+%s:refs/heads/installed" % w.one, options=["rig-rollback"]), "refs/heads/installed", "only fast-forwards")


def test_main_moves_only_to_a_commit_already_installed(make):
    w = make("studio")
    two = commit(w.work, "two")
    assert push(w, "HEAD:future").returncode == 0
    refused(push(w, "HEAD:main"), "refs/heads/main", "rig/release-main", "not in installed")
    assert push(w, "HEAD:installed").returncode == 0 and push(w, "HEAD:main").returncode == 0
    assert tip(w.origin, "main") == two
    refused(push(w, "+%s:refs/heads/main" % w.one), "refs/heads/main", "only fast-forwards")


def test_core_main_moves_only_to_a_commit_in_future_and_installed_is_not_guarded(make):
    w = make("core", branches=("future", "main"))
    two = commit(w.work, "two")
    refused(push(w, "HEAD:main"), "refs/heads/main", "not in future", "tested future commit")
    assert push(w, "HEAD:future").returncode == 0 and push(w, "HEAD:main").returncode == 0
    refused(push(w, "+%s:refs/heads/future" % w.one), "refs/heads/future", "only fast-forwards")
    assert push(w, "+%s:refs/heads/installed" % w.one).returncode == 0                    # no installed in the core's model
    assert tip(w.origin, "main") == two


def test_other_refs_pass_and_a_refusal_rejects_the_whole_push(make):
    w = make("studio")
    two = commit(w.work, "two")
    assert push(w, "HEAD:refs/heads/feat/x").returncode == 0
    assert push(w, "+%s:refs/heads/feat/x" % w.one).returncode == 0                      # a feature branch may be rewritten
    assert push(w, "HEAD:refs/rig/tasks", "%s:refs/tags/v1" % two).returncode == 0
    refused(push(w, "HEAD:refs/heads/feat/y", "HEAD:main"), "refs/heads/main")
    assert git(w.origin, "rev-parse", "-q", "--verify", "refs/heads/feat/y", check=False).returncode != 0


def test_with_no_model_nothing_is_enforced_and_it_says_so(make):
    w = make("")
    commit(w.work, "two")
    assert push(w, "HEAD:future").returncode == 0
    done = push(w, "+%s:refs/heads/future" % w.one)
    assert done.returncode == 0 and "nothing is enforced" in done.stderr
