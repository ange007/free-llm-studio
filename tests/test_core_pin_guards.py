# -*- coding: utf-8 -*-
"""The guards an independent review asked for before the core is pinned into the rig (docs/research/2026-10-18-core-as-a-dependency-design.md, section 7).

1. rig-ship refuses, before it reads or writes anything, a commit that does not contain `installed` (and its `--from` base): a branch cut
   before a newer ship would write the older files back over it. Proved on the pure rule, through main() with a fake git, and end to end
   against a real repository with the real Git class.
2. core.pin: `<sha>:core` without a core.pin is refused (a rollback removes both and still passes); the pinned commit is looked up in the
   core repository, its tree must be the tree core.pin names, and it must be on the core's origin/main unless `--allow-unmerged-core`.
3. rig/core-pin --rehearse hands that flag on to rig-ship when it was given --allow-unmerged.
"""
import os
import shutil
import subprocess
import types

import pytest

import conftest
from test_rig_ship import (BASE_SHA, CORE_COMMIT, CORE_TOOL, CORE_TREE, NEW_SHA, OLD_TOOL, PIN_TEXT, FakeGit, _live_is, _plan_of, rs, run_main)

GIT = pytest.mark.skipif(shutil.which("git") is None or os.name == "nt", reason="needs git and a POSIX file system")
OTHER = "d" * 40


# ---- 1. the commit must contain what is live

def test_the_ancestry_rule_names_what_is_missing_and_the_way_out():
    assert rs.ancestry_refusal(True, True, "b" * 40, "i" * 40, "c" * 40) == ""
    why = rs.ancestry_refusal(True, False, "b" * 40, "i" * 40, "c" * 40)
    assert "installed (iiiiiiii) is not an ancestor of cccccccc" in why and "git rebase installed" in why and "older versions" in why
    assert "the base (bbbbbbbb)" in rs.ancestry_refusal(False, True, "b" * 40, "i" * 40, "c" * 40)


class Ancestry(FakeGit):
    """FakeGit whose `merge-base --is-ancestor <old> <sha>` says no for the refs in `not_ancestors`."""

    def __init__(self, *a, not_ancestors=(), **k):
        super().__init__(*a, **k)
        self.not_ancestors, self.asked = set(not_ancestors), []

    def run(self, *args, check=True, input=None):
        if args[0] == "merge-base":
            self.asked.append(args)
            return types.SimpleNamespace(returncode=1 if args[2] in self.not_ancestors else 0, stdout=b"", stderr=b"")
        return super().run(*args, check=check, input=input)


def _a_tool_change():
    blobs = {(BASE_SHA, OLD_TOOL): b"tool\n", (NEW_SHA, OLD_TOOL): b"new\n"}
    return [("M", OLD_TOOL)], blobs


@pytest.mark.parametrize("argv", (["NEW", "--dry-run"], ["NEW", "--yes"]))
def test_a_commit_that_does_not_contain_installed_is_refused_before_any_host_is_asked(monkeypatch, capsys, argv):
    changes, blobs = _a_tool_change()
    git = Ancestry(changes, blobs, not_ancestors=[BASE_SHA])         # installed = BASE_SHA: a newer ship that the branch lacks
    # run_main fails the test when a host is asked (live_md5s, live_core_pin) or record() is called; Transport is never used either
    rc = run_main(monkeypatch, git, argv)
    out = capsys.readouterr().out
    assert rc == 2 and "REFUSED - nothing was touched" in out and "git rebase installed" in out and "PLAN" not in out
    assert git.asked and all(a[:2] == ("merge-base", "--is-ancestor") for a in git.asked)


def test_a_record_only_batch_and_a_pin_batch_are_refused_the_same_way(monkeypatch, capsys):
    assert run_main(monkeypatch, Ancestry([], {}, not_ancestors=[BASE_SHA]), ["NEW", "--yes"]) == 2
    git = Ancestry([("A", CORE_TOOL)], {(NEW_SHA, "core.pin"): PIN_TEXT}, not_ancestors=[BASE_SHA], trees={(NEW_SHA, "core"): CORE_TREE})
    assert run_main(monkeypatch, git, ["NEW", "--yes"]) == 2
    assert "not an ancestor" in capsys.readouterr().out


def test_a_base_that_is_not_an_ancestor_is_refused_too(monkeypatch, capsys):
    changes, blobs = _a_tool_change()
    git = Ancestry(changes, blobs, not_ancestors=["e" * 40])
    git.rev = lambda ref: {"installed": BASE_SHA, "NEW": NEW_SHA, "old": "e" * 40}.get(ref, ref)
    assert run_main(monkeypatch, git, ["NEW", "--from", "old", "--dry-run"]) == 2
    assert "the base (eeeeeeee) is not an ancestor" in capsys.readouterr().out


def test_a_commit_that_contains_installed_goes_on_to_the_plan(monkeypatch, capsys):
    changes, blobs = _a_tool_change()
    rc = run_main(monkeypatch, Ancestry(changes, blobs), ["NEW", "--dry-run"], live=_live_is(b"tool\n"))
    assert rc == 0 and "PLAN" in capsys.readouterr().out


@GIT
def test_end_to_end_a_branch_cut_before_a_newer_ship_is_refused_until_it_is_rebased_on_installed(tmp_path, monkeypatch, capsys):
    repo = str(tmp_path / "rig")
    env = dict(os.environ, HOME=str(tmp_path), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@localhost", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@localhost")

    def git(*args):
        done = subprocess.run(["git", "-C", repo] + list(args), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        assert done.returncode == 0, done.stdout.decode()
        return done.stdout.decode().strip()

    def commit(name, text, message):
        with open(os.path.join(repo, name), "w", encoding="utf-8") as fh:
            fh.write(text)
        git("add", "-A")
        git("commit", "-q", "-m", message)
        return git("rev-parse", "HEAD")

    os.makedirs(repo)
    git("init", "-q", "-b", "main")
    commit("notes.md", "one\n", "first")
    git("branch", "installed")
    git("checkout", "-q", "-b", "feature")
    feature = commit("feature.md", "feature\n", "the branch's own work")
    git("checkout", "-q", "installed")
    fix = commit("gateway-fix.md", "a newer fix, shipped meanwhile\n", "a newer ship")           # installed moved on after the branch was cut
    git("checkout", "-q", "feature")

    monkeypatch.setattr(rs, "repo_root", lambda: repo)
    monkeypatch.setattr(rs, "live_md5s", lambda *a, **k: pytest.fail("a host was asked"))
    monkeypatch.setattr(rs, "stack_env_step", lambda *a, **k: "ok")      # the dry run's look at CT 109's .env files: no host here
    monkeypatch.setattr(rs, "spend_window_step", lambda *a, **k: "ok")
    assert rs.main([feature, "--dry-run"]) == 2
    out = capsys.readouterr().out
    assert "installed (%s) is not an ancestor of %s" % (fix[:8], feature[:8]) in out and "git rebase installed" in out
    git("rebase", "-q", "installed")                            # the hint: put the branch on top of installed, no merge commit
    rebased = git("rev-parse", "HEAD")
    origin = str(tmp_path / "origin.git")                       # branch model: a commit ships once it is on origin/future
    git("init", "-q", "--bare", origin)
    git("remote", "add", "origin", origin)
    git("push", "-q", "origin", "%s:refs/heads/future" % rebased)
    assert rs.main([rebased, "--dry-run"]) == 0                   # a docs-only batch: nothing to put on a host, and no ancestry complaint
    assert "not an ancestor" not in capsys.readouterr().out
    assert git("rev-parse", "installed") == fix                   # a dry run moves nothing


# ---- 2. the pin

def test_a_core_without_a_core_pin_is_refused_and_a_rollback_that_removes_both_is_not():
    assert rs.pin_refusal(None, CORE_TREE).startswith("this commit has core/ (tree %s) but no core.pin" % CORE_TREE[:12])
    assert rs.pin_refusal(None, None) == ""
    assert "rig/core-pin" in rs.pin_refusal(None, CORE_TREE)


def test_main_refuses_a_core_without_a_pin_before_any_host_is_asked(monkeypatch, capsys):
    git = FakeGit([("A", CORE_TOOL)], {(NEW_SHA, CORE_TOOL): b"tool\n"}, trees={(NEW_SHA, "core"): CORE_TREE})
    for argv in (["NEW", "--dry-run"], ["NEW", "--yes"]):
        assert run_main(monkeypatch, git, argv) == 2
        assert "has core/ (tree %s) but no core.pin" % CORE_TREE[:12] in capsys.readouterr().out
    git = FakeGit([], {}, trees={(NEW_SHA, "core"): CORE_TREE})                         # a record-only batch too
    assert run_main(monkeypatch, git, ["NEW", "--yes"]) == 2


def test_a_rollback_that_removes_core_and_the_pin_is_not_stopped_by_the_pin_guards(monkeypatch, capsys):
    blobs = {(BASE_SHA, CORE_TOOL): b"tool\n", (NEW_SHA, OLD_TOOL): b"tool\n"}
    git = FakeGit([("D", CORE_TOOL), ("A", OLD_TOOL)], blobs)                           # no core/ and no core.pin at the commit
    rc = run_main(monkeypatch, git, ["NEW", "--dry-run"], live=_live_is(b"tool\n"), core_repo=lambda c: pytest.fail("the core was asked"))
    assert rc == 0 and "REFUSED" not in capsys.readouterr().out


def repo(reachable=True, tree=CORE_TREE, on_main=True):
    return rs.CoreRepo(reachable, "/core", tree if reachable else None, on_main if reachable else None)


def test_the_commit_in_the_core_repository_must_be_the_tree_the_pin_names():
    assert rs.pin_refusal(PIN_TEXT, CORE_TREE, repo()) == ""
    why = rs.pin_refusal(PIN_TEXT, CORE_TREE, repo(tree="9" * 40))
    assert "whose tree is %s, not the %s it names" % ("9" * 12, CORE_TREE[:12]) in why and "rig/core-pin" in why
    assert "not in the core checkout /core" in rs.pin_refusal(PIN_TEXT, CORE_TREE, repo(tree=None)) and "git fetch" in rs.pin_refusal(
        PIN_TEXT, CORE_TREE, repo(tree=None))
    # the flag waives where the commit is, never what it is
    assert rs.pin_refusal(PIN_TEXT, CORE_TREE, repo(tree="9" * 40), allow_unmerged=True) != ""
    assert rs.pin_refusal(PIN_TEXT, CORE_TREE, repo(tree=None), allow_unmerged=True) != ""


def test_a_commit_that_is_not_on_the_cores_main_is_refused_unless_allowed():
    why = rs.pin_refusal(PIN_TEXT, CORE_TREE, repo(on_main=False))
    assert "is not on origin/main of the core" in why and "--allow-unmerged-core" in why and CORE_COMMIT[:12] in why
    assert rs.pin_refusal(PIN_TEXT, CORE_TREE, repo(on_main=False), allow_unmerged=True) == ""
    assert "no origin/main" in rs.pin_refusal(PIN_TEXT, CORE_TREE, repo(on_main=None))
    assert rs.pin_refusal(PIN_TEXT, CORE_TREE, repo(on_main=None), allow_unmerged=True) == ""


def test_with_no_core_checkout_here_the_pin_cannot_be_checked_and_only_the_flag_lets_it_through():
    why = rs.pin_refusal(PIN_TEXT, CORE_TREE, repo(reachable=False))
    assert "core repository not found at /core" in why and "--allow-unmerged-core" in why
    assert rs.pin_refusal(PIN_TEXT, CORE_TREE, repo(reachable=False), allow_unmerged=True) == ""


def test_the_pure_pin_checks_come_before_the_core_repository_is_asked(monkeypatch, capsys):
    blobs = {(NEW_SHA, "core.pin"): PIN_TEXT, (NEW_SHA, CORE_TOOL): b"tool\n"}
    git = FakeGit([("A", CORE_TOOL)], blobs, trees={(NEW_SHA, "core"): "9" * 40})
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"], core_repo=lambda c: pytest.fail("the core was asked")) == 2
    assert "core/ is tree %s" % ("9" * 12) in capsys.readouterr().out


def _pin_batch():
    blobs = {(BASE_SHA, OLD_TOOL): b"tool\n", (NEW_SHA, CORE_TOOL): b"tool\n", (NEW_SHA, "core.pin"): PIN_TEXT}
    return FakeGit([("A", CORE_TOOL), ("D", OLD_TOOL)], blobs, trees={(NEW_SHA, "core"): CORE_TREE})


def test_main_asks_the_core_for_the_pinned_commit_and_stops_on_each_breach(monkeypatch, capsys):
    asked = []

    def core(commit):
        asked.append(commit)
        return rs.CoreRepo(True, "/core", "9" * 40, True)

    assert run_main(monkeypatch, _pin_batch(), ["NEW", "--dry-run"], core_repo=core) == 2
    assert asked == [CORE_COMMIT] and "whose tree is %s" % ("9" * 12) in capsys.readouterr().out
    assert run_main(monkeypatch, _pin_batch(), ["NEW", "--dry-run"], core_repo=lambda c: repo(on_main=False)) == 2
    assert "is not on origin/main of the core" in capsys.readouterr().out
    assert run_main(monkeypatch, _pin_batch(), ["NEW", "--yes"], core_repo=lambda c: repo(reachable=False)) == 2
    assert "core repository not found" in capsys.readouterr().out


def test_the_allow_unmerged_core_flag_lets_an_integration_pin_plan_and_a_sound_one_needs_no_flag(monkeypatch, capsys):
    pin_live = lambda tr, tolerant=False: "0" * 40                                      # noqa: E731
    argv = ["NEW", "--dry-run"]
    assert run_main(monkeypatch, _pin_batch(), argv, live=_live_is(b"tool\n"), pin_live=pin_live, core_repo=lambda c: repo(on_main=False)) == 2
    capsys.readouterr()
    rc = run_main(monkeypatch, _pin_batch(), argv + ["--allow-unmerged-core"], live=_live_is(b"tool\n"), pin_live=pin_live,
                  core_repo=lambda c: repo(on_main=False))
    assert rc == 0 and _plan_of(capsys.readouterr().out)[("104", rs.CORE_PIN_LIVE)] == "write"
    assert run_main(monkeypatch, _pin_batch(), argv, live=_live_is(b"tool\n"), pin_live=pin_live) == 0      # on main, tree equal: no flag


@GIT
class TestCoreRepoFacts:
    """`core_repo_facts` against real repositories: a bare origin, a core checkout, and the way rig/core-pin finds that checkout."""

    @pytest.fixture
    def world(self, tmp_path, monkeypatch):
        self.env = dict(os.environ, HOME=str(tmp_path), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t",
                        GIT_AUTHOR_EMAIL="t@localhost", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@localhost")
        self.origin, self.core = str(tmp_path / "origin.git"), str(tmp_path / "core")
        self.git(".", "init", "-q", "--bare", "-b", "main", self.origin)
        self.git(".", "init", "-q", "-b", "main", self.core)
        self.git(self.core, "remote", "add", "origin", self.origin)
        monkeypatch.setenv("CORE_PIN_REPO", self.core)
        monkeypatch.delenv("CORE_PIN_MAIN", raising=False)
        return self

    def git(self, cwd, *args):
        done = subprocess.run(["git", "-C", cwd] + list(args), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        assert done.returncode == 0, done.stdout.decode()
        return done.stdout.decode().strip()

    def commit(self, name, text):
        with open(os.path.join(self.core, name), "w", encoding="utf-8") as fh:
            fh.write(text)
        self.git(self.core, "add", "-A")
        self.git(self.core, "commit", "-q", "-m", name)
        return self.git(self.core, "rev-parse", "HEAD")

    def test_a_commit_on_origin_main_is_on_main_with_its_tree(self, world):
        first = world.commit("a", "1\n")
        world.git(world.core, "push", "-q", "origin", "main")
        got = rs.core_repo_facts(first)
        assert got == rs.CoreRepo(True, world.core, world.git(world.core, "rev-parse", first + "^{tree}"), True)

    def test_a_commit_on_an_unmerged_branch_is_not_on_main(self, world):
        world.commit("a", "1\n")
        world.git(world.core, "push", "-q", "origin", "main")
        world.git(world.core, "checkout", "-q", "-b", "dev")
        dev = world.commit("b", "2\n")
        got = rs.core_repo_facts(dev)
        assert got.reachable and got.on_main is False and got.tree == world.git(world.core, "rev-parse", dev + "^{tree}")
        world.git(world.core, "push", "-q", "origin", "dev:main")                                  # merged and pushed: now it is on main
        assert rs.core_repo_facts(dev).on_main is True

    def test_a_local_commit_that_was_never_pushed_is_not_on_origin_main(self, world):
        world.commit("a", "1\n")
        world.git(world.core, "push", "-q", "origin", "main")
        ahead = world.commit("b", "2\n")                                                          # on local main, not on origin/main
        assert rs.core_repo_facts(ahead).on_main is False

    def test_an_unknown_commit_has_no_tree_and_a_checkout_without_origin_main_has_no_answer(self, world):
        first = world.commit("a", "1\n")
        got = rs.core_repo_facts(first)                                                           # nothing pushed: no origin/main yet
        assert got.reachable and got.tree and got.on_main is None
        assert rs.core_repo_facts(OTHER).tree is None and rs.core_repo_facts(OTHER).on_main is None

    def test_main_is_origin_main_unless_core_pin_main_names_another_ref(self, world, monkeypatch):
        first = world.commit("a", "1\n")
        world.git(world.core, "branch", "release")
        assert rs.core_repo_facts(first).on_main is None
        monkeypatch.setenv("CORE_PIN_MAIN", "release")
        assert rs.core_repo_facts(first).on_main is True

    def test_a_missing_checkout_is_not_reachable_and_the_default_is_the_one_rig_core_pin_uses(self, world, monkeypatch, tmp_path):
        monkeypatch.setenv("CORE_PIN_REPO", str(tmp_path / "nowhere"))
        assert rs.core_repo_facts(OTHER) == rs.CoreRepo(False, str(tmp_path / "nowhere"), None, None)
        monkeypatch.delenv("CORE_PIN_REPO")
        monkeypatch.setenv("HOME", str(tmp_path))
        assert rs.core_repo_facts(OTHER).where == str(tmp_path / "Domains" / "free-llm")


# ---- 3. the rehearsal passes the flag on

@pytest.mark.skipif(shutil.which("git") is None or shutil.which("bash") is None or os.name == "nt", reason="needs git, bash and POSIX")
def test_a_rehearsal_of_an_integration_pin_tells_rig_ship_to_allow_it(tmp_path):
    from test_core_pin_tool import World
    world = World(tmp_path)
    stub = tmp_path / "rig-ship-stub"
    stub.write_text('#!/bin/sh\necho "ARGS $*" | sed "s/^ARGS [0-9a-f]* /ARGS /"\nexit 7\n', encoding="utf-8")
    stub.chmod(0o755)
    env = {"CORE_PIN_RIG_SHIP": str(stub)}
    rc, out = world.pin(world.first, "--rehearse", "--from", "main", extra_env=env)
    assert rc == 7 and "ARGS --from main --dry-run" in out and "--allow-unmerged-core" not in out
    rc, out = world.pin(world.first, "--rehearse", "--from", "main", "--allow-unmerged", extra_env=env)
    assert rc == 7 and "ARGS --from main --dry-run --allow-unmerged-core" in out
