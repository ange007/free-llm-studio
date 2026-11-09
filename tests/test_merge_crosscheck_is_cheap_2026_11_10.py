"""merge-crosscheck finished inside no budget on 2026-11-10: every unmerged room was re-probed (the bases move many times a day) and one "no" cost
10-50 s on a large history, mostly the squash search (`git show | git patch-id` for up to 300 base commits). Now: a clean `merge-tree` answers by
itself and the patch-id search runs only where it cannot (a conflict), in one `git log -p` pass over the commits that touch the branch's files;
the rooms are asked most recently active first; and a "no" whose base changes since touch none of the branch's files is proved, not re-asked.
Real git repositories throughout.
"""
import calendar
import os
import shutil
import stat
import time
import types

import pytest

import rigcore.common.mergetruth as truth
from test_a_merge_leaves_a_record_of_its_gate import _crosscheck, _git, _repo
from test_merged_from_git_all_routes_2026_10_18 import CREATED, RUN, _probe, _stamp

BASE_CMD = "BASE=master; "
SLUG = "rig-host-2026-11-10-a-task"


def _commit(root, files, message, when="2026-10-05T10:00:00"):
    for name, text in files.items():
        (root / name).write_text(text)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", message, env=_stamp(when))
    return _git(root, "rev-parse", "HEAD")


def _room(root, text="by the room\n", name="x.txt"):
    """master holds x.txt and y.txt; the room's branch changes `name`; master is checked out again. Returns the branch tip."""
    _commit(root, {"x.txt": "x\n", "y.txt": "y\n"}, "x and y", "2026-09-30T10:00:00")
    _git(root, "checkout", "-q", "-b", "task/room")
    _commit(root, {name: text}, "the room", "2026-10-02T10:00:00")
    tip = _commit(root, {"w.txt": "a second commit, so that no single base commit is patch-identical\n"}, "the room again", "2026-10-02T11:00:00")
    _git(root, "checkout", "-q", "master")
    return tip


@pytest.fixture
def git_log(tmp_path, monkeypatch):
    """A `git` in front of the real one that logs every call's arguments; returns a reader of the log."""
    shim = tmp_path / "shim"
    shim.mkdir()
    log = tmp_path / "git-calls.log"
    path = shim / "git"
    path.write_text('#!/bin/sh\necho "$@" >> "%s"\nexec "%s" "$@"\n' % (log, shutil.which("git")))
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", str(shim) + os.pathsep + os.environ["PATH"])
    return lambda: log.read_text().splitlines() if log.exists() else []


def test_the_squash_search_does_not_run_when_merge_tree_answers(tmp_path, git_log):
    root = _repo(tmp_path)
    tip = _room(root)
    _git(root, "merge", "-q", "--squash", "task/room")
    _commit(root, {}, "the operator's squash")
    _commit(root, {"y.txt": "y moved on\n"}, "the base moves on")
    assert _probe(root, {"created": CREATED, "branch": "task/room", "test_head": tip}) == (True, "same")
    calls = git_log()
    assert any("merge-tree" in c for c in calls) and not any(c.startswith("patch-id") for c in calls)


def test_a_no_from_a_clean_merge_tree_runs_no_squash_search_either(tmp_path, git_log):
    root = _repo(tmp_path)
    tip = _room(root)
    assert _probe(root, {"created": CREATED, "branch": "task/room", "test_head": tip}) == (False, "no")
    assert not any(c.startswith("patch-id") for c in git_log())


def test_a_squash_the_base_changed_afterwards_is_found_by_one_patch_id_pass(tmp_path, git_log):
    """merge-tree conflicts (the base changed the squashed lines): the one case it cannot answer. One `git log -p`, no `git show` per commit."""
    root = _repo(tmp_path)
    tip = _room(root)
    _git(root, "merge", "-q", "--squash", "task/room")
    _commit(root, {}, "the operator's squash")
    for n in range(5):
        _commit(root, {"y.txt": "y %d\n" % n}, "noise %d" % n)
    _commit(root, {"x.txt": "the room's line, edited later\n"}, "the base edits the squashed line")
    assert _probe(root, {"created": CREATED, "branch": "task/room", "test_head": tip}) == (True, "same")
    calls = git_log()
    assert not any(" show " in " " + c + " " for c in calls)
    assert sum(c.startswith("patch-id") for c in calls) == 2 and any(" log " in " " + c + " " and " -p" in c for c in calls)


def test_the_budget_goes_to_the_most_recently_active_room_first(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    module = _crosscheck(tmp_path, monkeypatch, root, [])
    calls = []
    monkeypatch.setattr(module._truth, "merged_in_git", lambda row, root, run, base_cmd, slug="", cid="": calls.append(cid) or (False, "no"))
    ticks = iter([0, 0.5, 5])                                   # the budget (1 s) lets exactly one probe through
    monkeypatch.setattr(module, "time", types.SimpleNamespace(time=time.time, strptime=time.strptime, monotonic=lambda: next(ticks)))
    goals = {name: {"projects": [root.name], "branch": "task/" + name, "created": "2026-10-01T10:00:00", "test_at": stamp}
             for name, stamp in (("old", "2026-10-02T10:00:00"), ("new", "2026-11-09T22:00:00"), ("mid", "2026-11-01T10:00:00"))}
    module.reconcile(goals, False, budget=1)
    assert calls == ["new"] and module.STATS["probed"] == 1 and module.STATS["left"] == 2


def _row(tip, **extra):
    return dict({"branch": "task/room", "created": CREATED, "test_head": tip}, **extra)


def _memo(root, row):
    state, holds = truth.no_check(row, str(root), RUN, BASE_CMD, None, row.get("task", ""))
    assert holds is False and state
    return dict(state, at=calendar.timegm((2026, 10, 1, 0, 0, 0)))


def test_a_no_stands_while_the_base_changes_none_of_the_branchs_files(tmp_path):
    root = _repo(tmp_path)
    tip = _room(root)
    row = _row(tip)
    memo = _memo(root, row)
    assert truth.no_check(row, str(root), RUN, BASE_CMD, memo)[1] is True                   # the base did not move at all
    _commit(root, {"y.txt": "y moved\n", "z.txt": "z\n"}, "the base moves elsewhere")
    state, holds = truth.no_check(row, str(root), RUN, BASE_CMD, memo)
    assert holds is True and state["base"] != memo["base"]
    assert _probe(root, row) == (False, "no")                                               # the proof agrees with the probe it replaces


@pytest.mark.parametrize("move", ["touch", "squash", "delete_dir"])
def test_a_no_is_asked_again_when_the_base_touches_the_branchs_files(tmp_path, move):
    root = _repo(tmp_path)
    _commit(root, {"x.txt": "x\n", "y.txt": "y\n"}, "x and y", "2026-09-30T10:00:00")
    (root / "d").mkdir()
    _commit(root, {"d/a.txt": "a\n"}, "a directory", "2026-09-30T11:00:00")
    _git(root, "checkout", "-q", "-b", "task/room")
    tip = _commit(root, {"d/new.txt": "n\n", "x.txt": "by the room\n"}, "the room", "2026-10-02T10:00:00")
    _git(root, "checkout", "-q", "master")
    row = _row(tip)
    memo = _memo(root, row)
    if move == "touch":
        _commit(root, {"x.txt": "the base's own change\n"}, "the base edits x")
    elif move == "squash":
        _git(root, "merge", "-q", "--squash", "task/room")
        _commit(root, {}, "the squash")
    else:
        _git(root, "mv", "d/a.txt", "e.txt")
        _commit(root, {}, "the base empties d")
    assert truth.no_check(row, str(root), RUN, BASE_CMD, memo)[1] is False


def test_a_no_is_asked_again_when_a_close_commit_came_or_the_branch_moved(tmp_path):
    root = _repo(tmp_path)
    tip = _room(root)
    row = _row(tip, task=SLUG)
    memo = _memo(root, row)
    _commit(root, {"z.txt": "z\n"}, "file: %s merged, task moved to done/" % SLUG)
    assert truth.no_check(row, str(root), RUN, BASE_CMD, memo, SLUG)[1] is False
    root2 = _repo(tmp_path, "two")
    tip2 = _room(root2)
    memo2 = _memo(root2, _row(tip2))
    _git(root2, "checkout", "-q", "task/room")
    _commit(root2, {"x.txt": "one more commit\n"}, "the room goes on")
    _git(root2, "checkout", "-q", "master")
    assert truth.no_check(_row(tip2), str(root2), RUN, BASE_CMD, memo2)[1] is False


def test_reconcile_skips_a_proved_no_and_writes_the_state_back(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    tip = _room(root)
    module = _crosscheck(tmp_path, monkeypatch, root, [])
    calls = []
    monkeypatch.setattr(module._truth, "merged_in_git", lambda row, root, run, base_cmd, slug="", cid="": calls.append(cid) or (False, "no"))
    written = {}
    monkeypatch.setattr(module._records, "update_goal", lambda cid, fn, **kw: written.setdefault(cid, fn))
    row = {"projects": [root.name], "branch": "task/room", "created": "2026-10-01T10:00:00", "test_head": tip}
    assert module.reconcile({"cid-1": row}, True) == [] and calls == ["cid-1"]              # the first night: asked, the state is kept
    memo = {}
    written["cid-1"](memo)
    assert memo["crosscheck_no"]["tip"] == tip and memo["crosscheck_no"]["base"]
    row["crosscheck_no"] = memo["crosscheck_no"]
    _commit(root, {"y.txt": "y moved\n"}, "the base moves elsewhere")
    assert module.reconcile({"cid-1": row}, False) == [] and calls == ["cid-1"] and module.STATS["skipped_proved"] == 1
    _commit(root, {"x.txt": "the base edits x\n"}, "the base edits the branch's file")
    module.reconcile({"cid-1": row}, False)
    assert calls == ["cid-1", "cid-1"]
