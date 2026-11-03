"""rig-ops `proposal_edit` / `proposal_decide` write the live line, not main alone (2026-11-03).

Five readiness rewrites pushed to origin/main were invisible to `task_check` for minutes: the panel reads the canonical tree, which follows the branch
`installed`. The tools now commit on top of `installed` in a temp worktree and record the commit through rig-ship's own record step
(`rig/rig-ship <sha> --yes`, the docs-only path that moves `installed`, pushes it and main and refreshes the checkouts). Tier 1: real git repositories
(an origin, the checkout), and a stand-in `rig/rig-ship` that moves the branches as the record step does and logs how it was called.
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
git branch -f installed "$1" && git push -q origin installed && git push -q origin "$1":main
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
    for name in ("mcp", "mcp.server"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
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
    git(work, "push", "-q", "origin", "main")
    git(work, "branch", "installed")
    git(work, "push", "-q", "origin", "installed")
    monkeypatch.setattr(ops, "REPO_ROOT", Path(str(work)))
    monkeypatch.setenv("SHIP_LOG", str(tmp_path / "ship.log"))
    monkeypatch.delenv("SHIP_EXIT", raising=False)
    return types.SimpleNamespace(origin=origin, work=work, log=tmp_path / "ship.log", base=git(work, "rev-parse", "installed"))


def test_an_edit_is_committed_on_top_of_installed_and_recorded_through_rig_ship(ops, world):
    answer = ops.proposal_edit(PID, NEW, "readiness: t-1")
    assert answer.get("recorded") is True and "_error" not in answer, answer
    live = git(world.work, "rev-parse", "installed")
    assert live == answer["commit"] != world.base
    assert git(world.work, "rev-parse", "installed^") == world.base, "the edit sits on top of the live line"
    assert git(world.work, "show", "installed:" + PATH).replace("\r", "") == NEW.strip()
    assert git(world.origin, "rev-parse", "installed") == live and git(world.origin, "rev-parse", "main") == live
    assert world.log.read_text().split() == [live, "--yes"], "the record step is rig-ship's own, asked for this commit"


def test_a_promotion_moves_the_file_on_the_live_line(ops, world):
    answer = ops.proposal_decide(PID, "promote", "")
    assert answer.get("recorded") is True, answer
    assert git(world.work, "show", "installed:docs/TASKS/%s.md" % PID).replace("\r", "") == OLD.strip()
    assert git(world.work, "ls-tree", "--name-only", "installed", "docs/TASKS/proposed/") == ""
    assert git(world.work, "rev-parse", "installed") == answer["commit"] and answer["to"] == "docs/TASKS/%s.md" % PID


def test_a_refused_record_says_so_with_the_commit_and_moves_nothing(ops, world, monkeypatch):
    monkeypatch.setenv("SHIP_EXIT", "8")
    answer = ops.proposal_edit(PID, NEW, "readiness: t-1")
    assert "_error" in answer and answer["commit"] and "rig/rig-ship %s --yes" % answer["commit"] in answer["_error"]
    assert git(world.work, "rev-parse", "installed") == world.base


def test_a_live_line_origin_has_moved_past_is_not_written_on(ops, world, tmp_path):
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(world.origin), str(other))
    git(other, "checkout", "-q", "installed")
    (other / "x.txt").write_text("x", encoding="utf-8")
    git(other, "add", "x.txt")
    git(other, "commit", "-q", "-m", "shipped elsewhere")
    git(other, "push", "-q", "origin", "installed")
    answer = ops.proposal_edit(PID, NEW, "readiness: t-1")
    assert "_error" in answer and "origin/installed" in answer["_error"]
    assert not world.log.exists()
