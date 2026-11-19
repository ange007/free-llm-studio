# -*- coding: utf-8 -*-
"""rig/rig-ship under the branch model (2026-11-19, README.md "Branches"): a commit ships only once it is on origin/future (fetched first;
refused before any host is read, dry runs too), a rollback commit excepted; the record step moves `installed` and never `main`, and a
rollback's push carries `-o rig-rollback`, the one way the server hook (rig/branch-guard) lets `installed` off `future`.

Tier 1: the FakeGit of test_rig_ship for the refusals; a real origin with the real hook installed for the record step.
"""
import os
import shutil
import subprocess
import types

import pytest

import conftest
from test_rig_ship import NEW_SHA, FakeGit, _g, rs, run_main

GUARD = os.path.join(conftest.REPO_ROOT, "rig", "branch-guard")
needs_posix = pytest.mark.skipif(shutil.which("git") is None or os.name == "nt", reason="needs git and a POSIX file system")


def test_a_commit_not_on_future_is_refused_before_any_host_is_asked_dry_run_too(monkeypatch, capsys):
    for argv in (["NEW", "--dry-run"], ["NEW", "--yes"]):
        git = FakeGit([], {})
        git.on_future = False
        rc = run_main(monkeypatch, git, argv)                        # run_main fails the test when a host is asked or record() is called
        out = capsys.readouterr().out
        assert rc == 2 and "REFUSED - nothing was touched" in out and "is not on origin/future" in out and "git push origin future" in out


def test_an_origin_that_cannot_be_fetched_refuses_the_ship(monkeypatch, capsys):
    git = FakeGit([], {})
    git.fetch_rc = 128
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"]) == 2
    assert "could not fetch `future` from origin" in capsys.readouterr().out


def test_a_rollback_commit_and_installed_itself_pass_without_asking_origin():
    asked = []

    class Rollback(FakeGit):
        def run(self, *args, check=True, input=None):
            asked.append(args[0])
            return super().run(*args, check=check, input=input)
    git = Rollback([], {}, rollback=True)
    git.on_future = False
    assert rs.future_refusal(git, NEW_SHA, "b" * 40) == ""            # its tree is installed's: on no development line by design
    assert rs.future_refusal(FakeGit([], {}), "b" * 40, "b" * 40) == ""
    assert asked == []


def test_a_commit_on_future_passes_the_check():
    assert rs.future_refusal(FakeGit([], {}), NEW_SHA, "b" * 40) == ""


# ---- the record step against a real origin that runs the real hook

def _world(tmp_path):
    """origin.git (branch-guard, model studio) with future = two, installed = main = one; the work repo detached at one, its `installed` = one."""
    origin, repo = tmp_path / "origin.git", tmp_path / "repo"
    _g(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    shutil.copy(GUARD, str(origin / "hooks" / "pre-receive"))
    os.chmod(str(origin / "hooks" / "pre-receive"), 0o755)
    _g(origin, "config", "branchguard.model", "studio")
    _g(origin, "config", "receive.advertisePushOptions", "true")
    repo.mkdir()
    _g(repo, "init", "-q", "-b", "work")
    (repo / "a.txt").write_text("1\n")
    _g(repo, "add", "-A")
    _g(repo, "commit", "-qm", "one")
    one = _g(repo, "rev-parse", "HEAD").decode().strip()
    (repo / "a.txt").write_text("2\n")
    _g(repo, "commit", "-qam", "two")
    two = _g(repo, "rev-parse", "HEAD").decode().strip()
    _g(repo, "remote", "add", "origin", str(origin))
    _g(repo, "push", "-q", "origin", "%s:refs/heads/future" % two, "%s:refs/heads/installed" % one, "%s:refs/heads/main" % one)
    _g(repo, "branch", "installed", one)
    _g(repo, "branch", "main", one)
    _g(repo, "checkout", "-q", "--detach", one)
    return origin, repo, one, two


def _tr(sha, keep=None):
    def pipe(host, script, producer):
        data = producer.stdout.read()
        producer.wait()
        if keep is not None:
            keep.write_bytes(data)
        return 0, sha[:7] + "\n"
    return types.SimpleNamespace(pipe=pipe)


def _tip(origin, branch):
    return _g(origin, "rev-parse", "refs/heads/" + branch).decode().strip()


@needs_posix
def test_the_record_step_moves_installed_and_never_main_and_carries_future_to_ct109(tmp_path):
    origin, repo, one, two = _world(tmp_path)
    bundle = tmp_path / "sent.bundle"
    got = rs.record(rs.Git(str(repo)), two, one, _tr(two, keep=bundle))
    assert got["push"] == "ok" and "main" not in got and not rs.record_failures(got), got
    assert _tip(origin, "installed") == two and _tip(origin, "main") == one
    assert _g(repo, "rev-parse", "main").decode().strip() == one
    heads = _g(repo, "bundle", "list-heads", str(bundle)).decode().split()
    assert "refs/heads/installed" in heads and "refs/remotes/origin/future" in heads      # CT 109's kit tree keeps a local future from it


# ---- CT 109's kit tree (the app host's canonical tree of this repository): detached at the deployed commit, a local future that follows origin

def _kit(tmp_path, checked_out_installed=True):
    """src: one -> two (installed after the ship) -> three (origin/future, unshipped). mega: the kit tree at one, `installed` checked out as it
    stood before 2026-11-19. -> (src, mega, one, two, three, script)"""
    src, mega = tmp_path / "src", tmp_path / "mega"
    src.mkdir()
    _g(src, "init", "-q", "-b", "work")
    shas = []
    for n in ("one", "two", "three"):
        (src / "a.txt").write_text(n + "\n")
        _g(src, "add", "-A")
        _g(src, "commit", "-qm", n)
        shas.append(_g(src, "rev-parse", "HEAD").decode().strip())
    one, two, three = shas
    _g(src, "branch", "installed", two)
    _g(src, "update-ref", "refs/remotes/origin/future", three)
    mega.mkdir()
    _g(mega, "init", "-q", "-b", "installed")
    _g(mega, "fetch", "-q", str(src), one)
    _g(mega, "reset", "-q", "--hard", "FETCH_HEAD")
    if not checked_out_installed:
        _g(mega, "checkout", "-q", "--detach")
    old_checkout = rs.MEGA_CHECKOUT
    rs.MEGA_CHECKOUT = str(mega)
    try:
        script = rs.script_record_109().replace("/root/inst.bundle", str(tmp_path / "inst.bundle"))
    finally:
        rs.MEGA_CHECKOUT = old_checkout
    return src, mega, one, two, three, script


def _run_record_109(tmp_path, src, one, script):
    data = subprocess.run(["git", "-C", str(src), "bundle", "create", "-", "installed", "refs/remotes/origin/future", "--not", one],
                          check=True, capture_output=True).stdout
    done = subprocess.run(conftest.bash_argv(script), input=data, capture_output=True, cwd=str(tmp_path), timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.decode().strip().splitlines()


@needs_posix
def test_the_kit_tree_is_detached_at_the_shipped_commit_and_gets_a_local_future_that_follows_origin(tmp_path):
    src, mega, one, two, three, script = _kit(tmp_path)
    lines = _run_record_109(tmp_path, src, one, script)
    assert lines[-1] == two[:len(lines[-1])]
    assert subprocess.run(["git", "-C", str(mega), "symbolic-ref", "-q", "HEAD"], capture_output=True).returncode != 0, "detached"
    assert _g(mega, "rev-parse", "HEAD").decode().strip() == two == _g(mega, "rev-parse", "installed").decode().strip()
    assert _g(mega, "rev-parse", "future").decode().strip() == three, "the base the dispatcher reads exists and is origin's"
    assert _g(mega, "config", "branch.future.merge").decode().strip() == "refs/heads/future"
    assert _g(mega, "diff", "--cached", "--name-only", "HEAD").decode().strip() == "", "the index is the deployed commit, not future"
    assert "local future -> %s" % three[:7] in "\n".join(lines)


@needs_posix
def test_a_local_future_holding_a_rig_merge_is_left_and_named_with_the_push_that_publishes_it(tmp_path):
    src, mega, one, two, three, script = _kit(tmp_path, checked_out_installed=False)
    _g(mega, "fetch", "-q", str(src), three)
    merged = _g(mega, "commit-tree", "FETCH_HEAD^{tree}", "-p", "FETCH_HEAD", "-m", "a rig merge").decode().strip()
    _g(mega, "update-ref", "refs/heads/future", merged)
    lines = _run_record_109(tmp_path, src, one, script)
    assert _g(mega, "rev-parse", "future").decode().strip() == merged and _g(mega, "rev-parse", "HEAD").decode().strip() == two
    ahead = [ln for ln in lines if ln.startswith("FUTURE-AHEAD")]
    assert ahead and "1 commit(s)" in ahead[0] and "push origin future" in ahead[0]


@needs_posix
def test_a_rollback_record_pushes_with_the_rollback_option_and_the_hook_takes_it(tmp_path, capsys):
    origin, repo, one, two = _world(tmp_path)                       # two: the failed ship (on future); installed is still one
    rollback = _g(repo, "commit-tree", "%s^{tree}" % one, "-p", two, "-m", "rollback").decode().strip()
    got = rs.record(rs.Git(str(repo)), rollback, two, _tr(rollback))
    assert got["push"] == "ok", got
    assert "-o rig-rollback" in capsys.readouterr().out
    assert _tip(origin, "installed") == rollback and _tip(origin, "main") == one
    assert "rig-rollback" in (origin / "branch-guard.log").read_text(encoding="utf-8")
