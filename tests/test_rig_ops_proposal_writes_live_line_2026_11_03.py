"""rig-ops `proposal_edit` / `proposal_decide` write where the checker reads (2026-11-03), under the branch model (2026-11-19).

2026-11-03: five readiness rewrites pushed to origin/main alone were invisible to `task_check` for minutes: the panel reads the canonical tree,
which follows the branch `installed`. Since the branch model (README.md "Branches": every change lands on `future`, `installed` moves only
through rig-ship, `main` only through rig/release-main) the tools commit on top of origin/future in a temp worktree, push it to future, and -
when future held nothing unshipped - record it through rig-ship's own record step (`rig/rig-ship <sha> --yes`, the docs-only path that moves
`installed` and refreshes the checkouts). With unshipped work on future the edit waits there for the next ship: a task edit never ships
someone else's work. Reads come from origin/future. Tier 1: real git repositories (an origin, the checkout), and a stand-in `rig/rig-ship`
that moves `installed` as the record step does and logs how it was called.
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

import conftest

RIG_OPS = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py")
PID = "t-1"
PATH = "docs/TASKS/proposed/%s.md" % PID
OLD = "---\nid: t-1\nevidence:\n  - x\nacceptance: a\n---\n\n# T\n\nold\n"
NEW = OLD.replace("old", "new")
SHIP = """#!/bin/bash
echo "$@" > "$SHIP_LOG"
[ -n "$SHIP_EXIT" ] && exit "$SHIP_EXIT"
git branch -f installed "$1" && git push -q origin installed
"""


def git(cwd, *args):
    done = subprocess.run(["git", "-C", str(cwd)] + list(args), capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.fixture
def ops(monkeypatch):
    class FastMCP:
        def __init__(self, *a, **k):
            pass

        def tool(self, *a, **k):
            return lambda fn: fn
    fake = types.ModuleType("mcp.server.fastmcp")
    fake.FastMCP = FastMCP
    for name in ("mcp", "mcp.server", "mcp.server.auth"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    _stub = type("_Stub", (), {"__init__": lambda self, *a, **k: None})
    provider = types.ModuleType("mcp.server.auth.provider")
    provider.TokenVerifier, provider.AccessToken = _stub, _stub
    monkeypatch.setitem(sys.modules, "mcp.server.auth.provider", provider)
    settings = types.ModuleType("mcp.server.auth.settings")
    settings.AuthSettings = _stub
    monkeypatch.setitem(sys.modules, "mcp.server.auth.settings", settings)
    monkeypatch.setitem(sys.modules, "mcp.server.fastmcp", fake)
    loader = importlib.machinery.SourceFileLoader("rig_ops_live_line_test", RIG_OPS)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_ops_live_line_test", loader))
    loader.exec_module(module)
    return module


@pytest.fixture
def world(tmp_path, monkeypatch, ops):
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    for key in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv("GIT_%s_NAME" % key, "t")
        monkeypatch.setenv("GIT_%s_EMAIL" % key, "t@t")
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(work))
    (work / "docs" / "TASKS" / "proposed").mkdir(parents=True)
    (work / "rig").mkdir()
    (work / PATH).write_text(OLD, encoding="utf-8", newline="\n")
    (work / "rig" / "rig-ship").write_text(SHIP, encoding="utf-8", newline="\n")
    os.chmod(str(work / "rig" / "rig-ship"), 0o755)
    git(work, "add", "-A")
    git(work, "update-index", "--chmod=+x", "rig/rig-ship")
    git(work, "commit", "-q", "-m", "base")
    git(work, "push", "-q", "origin", "main", "main:future", "main:installed")
    git(work, "branch", "installed")
    monkeypatch.setattr(ops, "REPO_ROOT", Path(str(work)))
    monkeypatch.setenv("SHIP_LOG", str(tmp_path / "ship.log"))
    monkeypatch.delenv("SHIP_EXIT", raising=False)
    return types.SimpleNamespace(origin=origin, work=work, log=tmp_path / "ship.log", base=git(work, "rev-parse", "installed"), tmp=tmp_path)


def other_commit_on_future(world, name="x.txt"):
    other = world.tmp / "other"
    git(world.tmp, "clone", "-q", "-b", "future", str(world.origin), str(other))
    (other / name).write_text("x", encoding="utf-8")
    git(other, "add", name)
    git(other, "commit", "-q", "-m", "unshipped work")
    git(other, "push", "-q", "origin", "future")
    return git(other, "rev-parse", "HEAD")


def test_an_edit_lands_on_future_and_is_recorded_through_rig_ship_when_nothing_else_waits(ops, world):
    answer = ops.proposal_edit(PID, NEW, "readiness: t-1")
    assert answer.get("recorded") is True and "_error" not in answer, answer
    live = git(world.work, "rev-parse", "installed")
    assert live == answer["commit"] != world.base
    assert git(world.work, "rev-parse", "installed^") == world.base, "the edit sits on top of the line"
    assert git(world.work, "show", "installed:" + PATH).replace("\r", "") == NEW.strip()
    assert git(world.origin, "rev-parse", "future") == live and git(world.origin, "rev-parse", "installed") == live
    assert git(world.origin, "rev-parse", "main") == world.base, "main is the release line: a task edit never moves it"
    assert world.log.read_text().split() == [live, "--yes"], "the record step is rig-ship's own, asked for this commit"


def test_a_promotion_moves_the_file_on_future_and_live(ops, world):
    answer = ops.proposal_decide(PID, "promote", "")
    assert answer.get("recorded") is True, answer
    assert git(world.work, "show", "installed:docs/TASKS/%s.md" % PID).replace("\r", "") == OLD.strip()
    assert git(world.work, "ls-tree", "--name-only", "installed", "docs/TASKS/proposed/") == ""
    assert git(world.work, "rev-parse", "installed") == answer["commit"] == git(world.origin, "rev-parse", "future")
    assert answer["to"] == "docs/TASKS/%s.md" % PID


def test_a_refused_record_says_so_with_the_commit_and_leaves_it_on_future(ops, world, monkeypatch):
    monkeypatch.setenv("SHIP_EXIT", "8")
    answer = ops.proposal_edit(PID, NEW, "readiness: t-1")
    assert "_error" in answer and answer["commit"] and "rig/rig-ship %s --yes" % answer["commit"] in answer["_error"]
    assert git(world.work, "rev-parse", "installed") == world.base
    assert git(world.origin, "rev-parse", "future") == answer["commit"]


def test_with_unshipped_work_on_future_the_edit_waits_there_and_nothing_ships(ops, world):
    pending = other_commit_on_future(world)
    answer = ops.proposal_edit(PID, NEW, "readiness: t-1")
    assert answer.get("recorded") is False and "_error" not in answer and "next rig-ship" in answer["note"], answer
    assert git(world.origin, "rev-parse", "future") == answer["commit"]
    assert git(world.work, "rev-parse", "%s^" % answer["commit"]) == pending, "on top of future, the unshipped work below it"
    assert git(world.origin, "rev-parse", "installed") == world.base and not world.log.exists()


def test_reads_come_from_origin_future(ops, world):
    other = world.tmp / "reader"
    git(world.tmp, "clone", "-q", "-b", "future", str(world.origin), str(other))
    (other / PATH).write_text(NEW, encoding="utf-8", newline="\n")
    git(other, "commit", "-q", "-am", "edited elsewhere")
    git(other, "push", "-q", "origin", "future")
    got = ops.proposal(PID)
    assert got["text"].replace("\r", "") == NEW and got["state"] == "proposed"
