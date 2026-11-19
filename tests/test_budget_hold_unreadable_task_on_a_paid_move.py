"""LOW 4 (parity review): `admission.budget_hold` answered "" when the task file could not be read through the canvas shell - fail-open, the one case where
a move onto a PAID rung (`lanes.paid_switch_hold`) spent unbudgeted. With a budget set, an unreadable task now holds a move known to be paid (B3: money
that cannot be read is not a yes); an unset budget, a free lane or a start that is not known to be paid keep today's behaviour."""
import pytest

GATEWAY = [{"alias": "code", "price_class": "free", "state": "ok"}, {"alias": "last-chance", "price_class": "priced", "state": "ok"}]


@pytest.fixture
def world(tmp_path, monkeypatch):
    import rigcore.admission as admission
    import rigcore.lanes as lanes
    for name in ("runs", "goals"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("RIG_GOAL_DIR", str(tmp_path / "goals"))
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.setattr(admission, "task_file_state", lambda project, task, fresh=False: (None, "", False))     # the shell could not be asked
    monkeypatch.setattr(lanes._records, "recall_goal", lambda cid: {"task": "T", "project": "P"})
    monkeypatch.setattr(lanes._records, "row_projects", lambda row: ["P"])
    return admission, lanes


def test_an_unreadable_task_holds_a_move_onto_a_paid_rung(world):
    _admission, lanes = world
    assert "task file could not be read" in lanes.paid_switch_hold("cid", "last-chance", GATEWAY)


def test_an_unreadable_task_does_not_hold_a_free_lane(world):
    _admission, lanes = world
    assert lanes.paid_switch_hold("cid", "code", GATEWAY) == ""


def test_an_unreadable_task_holds_nothing_without_a_budget_or_a_known_paid_move(world, monkeypatch):
    admission, lanes = world
    assert admission.budget_hold(["P"], "T") == ""                           # a start not known to be paid: today's behaviour
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD")
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == ""        # no budget: I10, nothing read
