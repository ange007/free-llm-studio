"""B11 (F1-F5 review): a same-day clearance for ANOTHER park lifted the budget park for good.

`budget._lifted_by_owner` compared the park with the raw `cleared_on` of the task file. A value is used ONCE (`editsig.cleared_used`: dated when it
first reached the rig): a clearance the owner wrote for an earlier park, and the rig saw before this budget park was made, lifts nothing made after it.
"""
import time

import pytest

import rigcore.budget as budget
import rigcore.common.editsig as editsig
import rigcore.common.parked as parked
import rigcore.common.runstate as runstate

ALIAS = "room-abc12345-T"


@pytest.fixture
def world(tmp_path, monkeypatch):
    for name in ("runs", "goals"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("RIG_GOAL_DIR", str(tmp_path / "goals"))
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    tasks = tmp_path / "tree" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    (tasks / "T.md").write_text("---\ntitle: T\ncleared_on: 2099-01-01\n---\nbody\n", encoding="utf-8")
    monkeypatch.setattr(budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    runstate.note_route("P", "T", "---\ntitle: T\n---\nbody\n", lane="code")
    return tmp_path


def _post(url, token, alias, since, timeout):
    return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[4.0, alias]]}, ""


def _check(world):
    rows = [{"task": "T", "project": "P", "created": 1000.0, "keyed": ALIAS}]
    return budget.over_budget("P", "T", rows, runstate.read_run("P", "T"), root=str(world / "tree"), post=_post)


def test_a_clearance_the_rig_saw_before_the_budget_park_does_not_lift_it(world):
    goals = str(world / "goals")
    # the owner's `cleared_on` reached the rig long ago (for another park of this task) ...
    assert editsig.cleared_used(goals, "P", "T", "2099-01-01", now=500.0) == 500.0
    # ... and the run's budget park is made later: the old clearance is used up and must not lift it
    parked.park(goals, "P", "T", "budget", "run budget of $3.00 reached: $3.50 spent", now=time.time())
    is_parked, _line = _check(world)
    assert is_parked is True
    assert runstate.read_run("P", "T")["status"] == "parked"


def test_a_clearance_first_seen_after_the_budget_park_lifts_it(world):
    goals = str(world / "goals")
    parked.park(goals, "P", "T", "budget", "run budget of $3.00 reached: $3.50 spent", now=time.time())
    assert _check(world) == (False, "")                          # the owner's word, first seen now: the run goes on
    assert runstate.read_run("P", "T")["status"] == "running"
