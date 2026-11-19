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


def _tr(sha):
    def pipe(host, script, producer):
        producer.stdout.read()
        producer.wait()
        return 0, sha[:7] + "\n"
    return types.SimpleNamespace(pipe=pipe)


def _tip(origin, branch):
    return _g(origin, "rev-parse", "refs/heads/" + branch).decode().strip()


@needs_posix
def test_the_record_step_moves_installed_and_never_main(tmp_path):
    origin, repo, one, two = _world(tmp_path)
    got = rs.record(rs.Git(str(repo)), two, one, _tr(two))
    assert got["push"] == "ok" and "main" not in got and not rs.record_failures(got), got
    assert _tip(origin, "installed") == two and _tip(origin, "main") == one
    assert _g(repo, "rev-parse", "main").decode().strip() == one


@needs_posix
def test_a_rollback_record_pushes_with_the_rollback_option_and_the_hook_takes_it(tmp_path, capsys):
    origin, repo, one, two = _world(tmp_path)                       # two: the failed ship (on future); installed is still one
    rollback = _g(repo, "commit-tree", "%s^{tree}" % one, "-p", two, "-m", "rollback").decode().strip()
    got = rs.record(rs.Git(str(repo)), rollback, two, _tr(rollback))
    assert got["push"] == "ok", got
    assert "-o rig-rollback" in capsys.readouterr().out
    assert _tip(origin, "installed") == rollback and _tip(origin, "main") == one
    assert "rig-rollback" in (origin / "branch-guard.log").read_text(encoding="utf-8")
