"""A waiting fix round on a task that may get no further room does not reserve the free lane (2026-10-15).

Measured: `rig-autodispatch` printed "refusing: the free lane is kept for the fix round(s) waiting for it (89d20f2c, f7144cd6)" while
f7144cd6's task sat in `docs/TASKS/done/`: that round is refused at start by `admission.task_hold_refusal`, so the lane was held for
nothing. The dispatcher now drops such rounds from `ahead` with `admission.task_hold_why`, the predicate the start asks.
"""
import os

import conftest

PROJECT = "demo-proj"
OPEN_FILE = "---\nseverity: low\nacceptance: it passes\n---\n# the task\n"
BLOCKED_FILE = "---\nseverity: low\nacceptance: it passes\nblocked_on: needs a person: two rules contradict\n---\n# the task\n"


def _tasks(tmp_path, autodispatch, name, text, done=False):
    folder = tmp_path / PROJECT / "docs" / "TASKS" / ("done" if done else "")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (name + ".md")).write_text(text, encoding="utf-8")
    autodispatch.PROJECTS_ROOT = str(tmp_path)


def _round(cid, task):
    return {"cid": cid, "task": task, "projects": [PROJECT]}


def test_a_round_on_a_done_task_is_not_ahead(autodispatch, tmp_path):
    _tasks(tmp_path, autodispatch, "closed-1", OPEN_FILE, done=True)
    _tasks(tmp_path, autodispatch, "open-1", OPEN_FILE)
    got = autodispatch.rounds_that_may_start([_round("f7144cd6", "closed-1"), _round("89d20f2c", "open-1")])
    assert [w["cid"] for w in got] == ["89d20f2c"]


def test_a_round_on_a_blocked_task_is_not_ahead_and_an_unreadable_one_is(autodispatch, tmp_path):
    _tasks(tmp_path, autodispatch, "blocked-1", BLOCKED_FILE)
    got = autodispatch.rounds_that_may_start([_round("aa", "blocked-1"), _round("bb", "no-such-file")])
    assert [w["cid"] for w in got] == ["bb"]


def test_the_lane_is_free_for_a_new_task_when_only_a_closed_round_waits(autodispatch, tmp_path):
    from rigcore.common import places
    _tasks(tmp_path, autodispatch, "closed-1", OPEN_FILE, done=True)
    rooms = [{"cid": "r1", "task": "t1", "projects": ["q"], "reviewer": False, "status": "running", "review_of": "", "holds": True,
              "lane": True}]
    waiting = [_round("f7144cd6", "closed-1")]
    assert places.admit(rooms, ["z"], "new", {}, 2, waiting=waiting)["code"] == "fix_first"     # before: the lane is kept
    assert places.admit(rooms, ["z"], "new", {}, 2, waiting=autodispatch.rounds_that_may_start(waiting)) is None
