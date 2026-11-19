"""4c / 4e (parity review, I2): a LIVE room's move onto a paid rung never asked the run budget.

`rotate_worker` switched a room onto `last-chance` (after `last_chance_money`, the lane's own daily ceiling) and `switch_for_outage` moved it sideways, and
neither called the run budget the dispatcher asks before a new room: a run over its ceiling went on spending through the rooms it already had. A lane
the gateway lists as free is not asked; any other - the last-chance rung, a `code`/`strong` lane with a PAID tail deployment (`ladder.lane_is_free` is
false when one link of the chain is not free), a peer, an unreadable gateway - is a paid rung: over the ceiling the run is parked and the move is not
made, and a spend that cannot be read holds it. Rooms stay on the base lanes (never a `<lane>-free` variant).
"""
import pytest

import rigcore.common.parked as parked
import rigcore.common.runstate as runstate

ALIAS = "room-abc12345-T"
ROWS = [{"task": "T", "project": "P", "created": 1000.0, "keyed": ALIAS}]
TEXT = "---\ntitle: T\n---\nbody\n"
GOAL = {"task": "T", "project": "P"}


def _row(alias, price_class):
    return {"alias": alias, "price_class": price_class, "state": "ok"}


GATEWAY = [_row("code", "free"), _row("strong", "free"), _row("strong-fb1", "priced"), _row("last-chance", "priced")]


def _post(spend):
    def post(url, token, alias, since, timeout):
        if spend is None:
            return None, "the spend route answered 503"
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[spend, alias]]}, ""
    return post


@pytest.fixture
def world(tmp_path, monkeypatch):
    import rigcore.admission as admission
    import rigcore.lanes as lanes
    for name in ("runs", "goals"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("RIG_GOAL_DIR", str(tmp_path / "goals"))
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.setattr(admission, "task_file_state", lambda project, task, fresh=False: ({}, TEXT, False))
    monkeypatch.setattr(admission._parked, "load_rows", lambda folder: ROWS)
    monkeypatch.setattr(admission._budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    monkeypatch.setattr(lanes._records, "recall_goal", lambda cid: GOAL)
    monkeypatch.setattr(lanes._records, "row_projects", lambda row: ["P"])
    return tmp_path, admission, lanes


def test_a_move_onto_last_chance_is_refused_when_the_run_is_over_budget(world, monkeypatch):
    tmp, admission, lanes = world
    monkeypatch.setattr(admission._budget, "_route_post", _post(4.0))
    why = lanes.paid_switch_hold("cid", "last-chance", GATEWAY)
    assert "run budget of $3.00 reached" in why
    assert parked.read_parks(str(tmp / "goals"))["P/T"]["kind"] == "budget"


def test_a_move_onto_a_paid_rung_is_held_when_the_spend_cannot_be_read(world, monkeypatch):
    _tmp, admission, lanes = world
    monkeypatch.setattr(admission._budget, "_route_post", _post(None))
    assert "could not be read" in lanes.paid_switch_hold("cid", "last-chance", GATEWAY)


def test_a_move_onto_a_paid_rung_proceeds_when_the_run_is_under_budget(world, monkeypatch):
    _tmp, admission, lanes = world
    monkeypatch.setattr(admission._budget, "_route_post", _post(1.0))
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == ""


def test_a_lane_that_is_free_in_every_deployment_is_not_asked(world, monkeypatch):
    _tmp, admission, lanes = world
    reads = []
    monkeypatch.setattr(admission._budget, "_route_post", lambda *a: reads.append(a) or _post(9.0)(*a))
    assert lanes.paid_switch_hold("cid", "code", GATEWAY) == ""
    assert reads == []


def test_a_free_named_lane_with_a_paid_tail_is_a_paid_rung(world, monkeypatch):
    """4e: `strong` lists a free head and a priced `strong-fb1` link; a call can fall through to money, so the rung is asked like a paid one."""
    tmp, admission, lanes = world
    monkeypatch.setattr(admission._budget, "_route_post", _post(4.0))
    assert "run budget" in lanes.paid_switch_hold("cid", "strong", GATEWAY)
    assert lanes.paid_switch_hold("cid", "strong", [_row("strong", "free"), _row("strong-fb1", "free")]) == ""


def test_an_unreadable_gateway_is_not_proof_of_a_free_lane(world, monkeypatch):
    _tmp, admission, lanes = world
    monkeypatch.setattr(admission._budget, "_route_post", _post(4.0))
    assert "run budget" in lanes.paid_switch_hold("cid", "code", [])


def test_no_budget_set_asks_nothing(world, monkeypatch):
    _tmp, admission, lanes = world
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD")
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == ""
    assert runstate.read_run("P", "T") == {}


def test_an_outage_move_onto_a_paid_peer_is_not_made_over_budget(world, monkeypatch):
    _tmp, admission, lanes = world
    monkeypatch.setattr(admission._budget, "_route_post", _post(4.0))
    monkeypatch.setattr(lanes._gateway, "litellm_tiers", lambda *a, **k: GATEWAY)
    monkeypatch.setattr(lanes._room, "conversation_model", lambda cid: "code")
    moved = []
    monkeypatch.setattr(lanes, "switch_and_verify", lambda *a, **k: moved.append(a) or True)
    assert lanes.switch_for_outage("cid", "last-chance", "quota on code") == (False, None)
    assert moved == []
