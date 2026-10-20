"""Finishing reviewed work beats starting new work, and the lane count never passes `rooms.max_running`.

2026-10-10 20:30..22:57: the review fix-round sweep skipped rounds 30 times ("лейни зайняті: 4 з 3") while
rig-autodispatch kept opening NEW tasks in every lane that freed. The 4 of 3 was a grant counted beside its room: a fix
round's grant named the room it replaced (an errored one), and the heir it had started was listed running as well.
"""
import time

import pytest

import conftest
from test_one_start_gate import _conv, _places, _row, gate  # noqa: F401  (the gate fixture)


def _waiting(cid="aa", task="fix-me"):
    return {"cid": cid, "task": task, "projects": ["p"]}


def test_a_new_task_is_refused_while_a_fix_round_would_need_the_free_lane():
    p = _places()
    rooms = [_row("r1", "t1"), _row("r2", "t2")]
    assert p.admit(rooms, ["q"], "new", {}, 3) is None                                  # one lane free, nobody waits
    refusal = p.admit(rooms, ["q"], "new", {}, 3, waiting=[_waiting()])
    assert refusal["code"] == "fix_first" and [w["cid"] for w in refusal["rooms"]] == ["aa"]
    assert p.named(refusal) == "aa"


def test_a_free_lane_beyond_the_waiting_rounds_still_serves_a_new_task():
    p = _places()
    assert p.admit([_row("r1", "t1")], ["q"], "new", {}, 3, waiting=[_waiting()]) is None


def test_the_fix_round_itself_a_continuation_a_reviewer_and_the_owner_pass():
    p = _places()
    rooms = [_row("r1", "t1"), _row("r2", "t2")]
    waiting = [_waiting()]
    assert p.admit(rooms, ["q"], "fix-me", {}, 3, waiting=waiting) is None              # the waiting round's own task
    assert p.admit(rooms, ["q"], "x", {}, 3, replaces="aa", waiting=waiting) is None    # a heir / round continues a room
    assert p.admit(rooms, ["q"], "x", {}, 3, reviewer=True, waiting=waiting) is None
    assert p.admit(rooms, ["q"], "x", {}, 3, owner=True, waiting=waiting) is None


def test_full_lanes_are_still_reported_as_full():
    p = _places()
    rooms = [_row("r1", "t1"), _row("r2", "t2")]
    assert p.admit(rooms, ["q"], "new", {}, 2, waiting=[_waiting()])["code"] == "full"


def test_awaiting_rounds_of_every_project_are_collected():
    from rigcore.common import parked
    now = time.time()
    row = {"_cid": "c1", "task": "t", "project": "p", "branch": "b", "review_verdict": "changes",
           "review_findings": [{"what": "x"}], "review_rounds_history": [{"at": now - 60}]}
    other = dict(row, _cid="c2", task="u", project="q", review_verdict="approved")
    got = parked.waiting_rounds([row, other], now)
    assert [w["cid"] for w in got] == ["c1"]


def test_a_started_room_is_one_lane_not_the_replaced_room_plus_its_heir(gate):  # noqa: F811
    admission, world = gate
    world["max"] = 3
    world["rooms"] = [_conv("old-1", "p", "t", "error"), _conv("r2", "q", "t2"), _conv("r3", "s", "t3")]
    ok, _why = admission.may_start(["p"], "t", replaces="old-1", cid="heir-1")
    assert ok
    # the heir is listed running; the replaced room is still on the list: still exactly three lanes
    world["rooms"].append(_conv("heir-1", "p", "t", "running"))
    lanes = [r for r in admission.rooms("t") if r.get("lane")]
    assert sorted(r["cid"] for r in lanes) == ["heir-1", "r2", "r3"]
    assert admission.may_start(["z"], "new")[0] is False


def test_a_started_room_not_yet_listed_holds_its_lane_whatever_its_task_holds(gate):  # noqa: F811
    admission, world = gate
    world["max"] = 2
    world["rooms"] = [_conv("parent", "p", "t", "idle")]                                # same task, a holder, not a lane
    assert admission.may_start(["p"], "t", reviewer=True, cid="rev-1", owner=True)[0] is True
    assert admission.may_start(["q"], "n1", cid="n1")[0] is True
    assert admission.may_start(["r"], "n2", cid="n2")[0] is False                       # reviewer + n1 fill the two lanes


def test_a_new_start_waits_for_a_waiting_round_through_the_gate(gate, monkeypatch):  # noqa: F811
    admission, world = gate
    world["max"] = 2
    world["rooms"] = [_conv("r1", "p", "t1")]
    monkeypatch.setattr(admission, "rounds_waiting", lambda: [_waiting()])
    ok, why = admission.may_start(["q"], "new")
    assert not ok and "aa" in why
    assert admission.may_start(["q"], "fix-me", replaces="aa")[0] is True


def test_a_stuck_room_waiting_for_its_fix_round_stops_holding_the_lane_past_the_hold_limit():
    p = _places()
    now = 1_000_000.0
    limit = p.HOLD_SILENT_MIN * 60
    rows = {"aa": {"status": "stuck", "last_step": now - limit - 60},          # silent past the hold limit
            "bb": {"status": "stuck", "last_step": now - 60},                  # stuck but stepped a minute ago
            "cc": {"status": "running", "last_step": now - limit - 60}}        # a running room is never released
    waiting = [_waiting("aa"), _waiting("bb"), _waiting("cc"), _waiting("dd")]  # dd: no row, stays waited for
    kept = p.still_waited_for(waiting, rows, lambda cid: {}, now)
    assert [w["cid"] for w in kept] == ["bb", "cc", "dd"]
    rooms = [_row("r1", "t1"), _row("r2", "t2")]
    assert p.admit(rooms, ["q"], "new", {}, 3, waiting=waiting)["code"] == "fix_first"
    assert p.admit(rooms, ["q"], "new", {}, 3, waiting=p.still_waited_for(waiting[:1], rows, lambda cid: {}, now)) is None
    # an errored or paused room follows the same rule; a handed-over one is released at once
    rows.update(aa={"status": "error", "last_step": now - limit - 1}, bb={"status": "paused", "last_step": now})
    assert [w["cid"] for w in p.still_waited_for(waiting[:2], rows, lambda cid: {"handed_over": True} if cid == "bb" else {}, now)] == []
