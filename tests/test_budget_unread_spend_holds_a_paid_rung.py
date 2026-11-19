"""B3 (F1-F5 review, I10): a failed spend read opened the room anyway.

With `AUTODISPATCH_RUNS_BUDGET_USD` set, a read that did not stand (no route, a 503, the tick's deadline) used to be recorded and then ignored: the
room opened, paid, with the budget unchecked. Now, when the next rung is not proven free, the room is HELD for this tick with the reason stated
(nothing is parked: the read is no evidence of an overspend); a free rung proceeds as before; and a read that stands is unchanged.
"""
import pytest

import rigcore.budget as budget
import rigcore.common.parked as parked
import rigcore.common.runstate as runstate

ALIAS = "room-abc12345-T"
ROWS = [{"task": "T", "project": "P", "created": 1000.0, "keyed": ALIAS}]
FREE = {"code"}


def lane_free(lane):
    return lane in FREE


@pytest.fixture
def world(tmp_path, monkeypatch):
    for name in ("runs", "goals"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("RIG_GOAL_DIR", str(tmp_path / "goals"))
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.setattr(budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    return tmp_path


def _record(lane="strong"):
    runstate.note_route("P", "T", "---\ntitle: T\n---\nbody\n", lane=lane)
    return runstate.read_run("P", "T")


def _broken(url, token, alias, since, timeout):
    return None, "the spend route answered 503"


def _fine(url, token, alias, since, timeout):
    return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[1.0, alias]]}, ""


def test_a_failed_read_holds_a_room_whose_next_rung_is_paid(world):
    cur = _record("strong")
    is_parked, hold = budget.over_budget("P", "T", ROWS, cur, post=_broken, lane_free=lane_free)
    assert is_parked is False
    assert "could not be read" in hold and "503" in hold and "lane strong" in hold
    assert "P/T" not in parked.read_parks(str(world / "goals"))          # held, not parked: the read proved nothing


def test_a_failed_read_lets_a_free_rung_through(world):
    cur = _record("code")
    assert budget.over_budget("P", "T", ROWS, cur, post=_broken, lane_free=lane_free) == (False, "")


def test_the_ladders_next_rung_outranks_the_plans_lane(world):
    cur = _record("code")
    runstate.refresh_run("P", "T", rows=[{"task": "T", "project": "P", "created": 1.0, "model_failures": {"code": 1},
                                       "ladder_state": {"rung": "strong", "lane": "strong", "why": "x", "rejections": 1, "at": 1.0}}],
                     root="", task_done=False)
    cur = runstate.read_run("P", "T")
    assert cur["next"]["lane"] == "strong"
    assert budget.over_budget("P", "T", ROWS, cur, post=_broken, lane_free=lane_free)[1]


def test_a_lane_that_is_not_named_is_not_proven_free(world):
    cur = _record("")
    assert budget.over_budget("P", "T", ROWS, cur, post=_broken, lane_free=lane_free)[1]


def test_no_route_to_the_spend_log_holds_a_paid_rung_too(world, monkeypatch):
    monkeypatch.setattr(budget, "_spend_route", lambda: (None, None))
    assert "no route" in budget.over_budget("P", "T", ROWS, _record("strong"), lane_free=lane_free)[1]
    assert budget.over_budget("P", "T", ROWS, _record("code"), lane_free=lane_free) == (False, "")


def test_a_read_that_stands_holds_nothing_even_on_a_paid_rung(world):
    assert budget.over_budget("P", "T", ROWS, _record("strong"), post=_fine, lane_free=lane_free) == (False, "")


def test_a_caller_that_cannot_tell_free_from_paid_holds_nothing(world):
    assert budget.over_budget("P", "T", ROWS, _record("strong"), post=_broken) == (False, "")


def test_a_lane_check_that_raises_is_read_as_paid(world):
    def boom(lane):
        raise RuntimeError("gateway down")
    assert budget.over_budget("P", "T", ROWS, _record("code"), post=_broken, lane_free=boom)[1]


def _before_room(world, monkeypatch, lane):
    import rigcore.dispatcher.scouting as scouting
    root = world / "tree"
    (root / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "TASKS" / "T.md").write_text("---\ntitle: T\n---\nbody\n", encoding="utf-8")
    said = []
    monkeypatch.setattr(scouting._taskstate, "run_read", lambda what: ROWS if what == "rows" else {})
    monkeypatch.setattr(scouting._parked, "stage_depth", lambda root, project, task, text=None: None)
    monkeypatch.setattr(scouting, "triage_ready", lambda: False)
    monkeypatch.setattr(scouting._knobs, "RUNS_MODE", "on")
    monkeypatch.setattr(scouting._explain, "say_line", said.append)
    monkeypatch.setattr(scouting._laneread, "router_lane_is_free", lambda l: (l in FREE, "test"))
    held_budget = scouting._budget
    monkeypatch.setattr(held_budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    monkeypatch.setattr(held_budget, "_route_post", _broken)
    scouting._runstate._LAST_SAYED.clear()
    scouting._runstate.note_route("P", "T", "---\ntitle: T\n---\nbody\n", lane=lane)
    return scouting, root, said


def test_before_room_holds_a_paid_rung_when_the_read_failed_and_says_why(world, monkeypatch):
    scouting, root, said = _before_room(world, monkeypatch, "strong")
    assert scouting.before_room("P", "T", str(root), {}, True, False) == (False, False)
    assert any("could not be read" in line for line in said)
    assert "P/T" not in parked.read_parks(str(world / "goals"))


def test_before_room_opens_a_free_rung_when_the_read_failed(world, monkeypatch):
    scouting, root, said = _before_room(world, monkeypatch, "code")
    assert scouting.before_room("P", "T", str(root), {}, True, False) == (True, False)
