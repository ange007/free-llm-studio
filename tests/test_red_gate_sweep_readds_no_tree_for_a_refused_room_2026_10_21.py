"""rig-worktree-2026-10-21: the red-gate sweep re-adds a room's tree only for a room that will really get a round.

Measured 2026-10-19..21 on CT 109: 13 old rooms (066654c0, 50047881, a1714b72, ...) had their tree re-added by `git worktree add` ~45 times each in 48 h,
each hour, and `rig-worktree-gc` removed it each hour ("broken" / "room gone, branch fully committed") and saved a salvage tarball. The hourly
`sweeps.red_gate_candidates` asked `room_may_run` (which repairs a released tree from its branch) BEFORE `_round_ready`, whose own refusals - "not the
recommended attempt", "already done on the base", the conversation gone - then said no a line later. The order is now: the cheap `ended_reason`, then
`_round_ready` (which repairs the tree itself when everything else says go), then `room_may_run`. Stubbed at the module boundary: no canvas, no git."""
import importlib

import conftest  # noqa: F401
import pytest

ROOM = "13131313-aaaa-bbbb-cccc-000000000001"


@pytest.fixture
def sweeps(monkeypatch):
    sw = importlib.import_module("rigcore.review.sweeps")
    row = {"branch": "task/x-13131313", "task": "t-1", "worktree": "/workspace/.worktrees/" + ROOM, "projects": ["components/pie-js"]}
    monkeypatch.setattr(sw._records, "iter_goals", lambda: [(ROOM, dict(row))])
    monkeypatch.setattr(sw._cause, "red_gate_reason", lambda r: ["the task check is red"])
    monkeypatch.setattr(sw._fixbudget, "spent", lambda r, kind: False)
    monkeypatch.setattr(sw._revredgate, "red_gate_key", lambda r: "k")
    monkeypatch.setattr(sw, "recommended_attempt_cids", lambda: {})
    monkeypatch.setattr(sw, "calls", [], raising=False)
    monkeypatch.setattr(sw._tree, "room_may_run", lambda cid, r=None, *a, **k: (sw.calls.append("may_run"), (True, ""))[1])
    return sw


def test_a_room_whose_round_is_refused_never_has_its_tree_touched(sweeps, monkeypatch):
    monkeypatch.setattr(sweeps, "_round_ready", lambda cid, row, rec: (sweeps.calls.append("round_ready"), (False, ""))[1])
    assert sweeps.red_gate_candidates() == []
    assert sweeps.calls == ["round_ready"], "room_may_run (the tree repair) must not run for a room that is refused anyway"


def test_a_room_that_will_get_a_round_has_its_tree_read_after_the_checks(sweeps, monkeypatch):
    monkeypatch.setattr(sweeps, "_round_ready", lambda cid, row, rec: (sweeps.calls.append("round_ready"), (True, ""))[1])
    got = sweeps.red_gate_candidates()
    assert [c[0] for c in got] == [ROOM] and sweeps.calls == ["round_ready", "may_run"]


def test_a_room_whose_work_is_over_is_skipped_before_anything_is_read(sweeps, monkeypatch):
    monkeypatch.setattr(sweeps._records, "iter_goals", lambda: [(ROOM, {"branch": "b", "task": "t-1", "closed": "true", "worktree": "/w"})])
    monkeypatch.setattr(sweeps, "_round_ready", lambda *a: (sweeps.calls.append("round_ready"), (True, ""))[1])
    assert sweeps.red_gate_candidates() == [] and sweeps.calls == []


def test_a_room_that_may_not_run_after_the_checks_is_still_refused(sweeps, monkeypatch):
    monkeypatch.setattr(sweeps, "_round_ready", lambda *a: (True, ""))
    monkeypatch.setattr(sweeps._tree, "room_may_run", lambda cid, r=None, *a, **k: (False, "its tree is gone"))
    assert sweeps.red_gate_candidates() == []
