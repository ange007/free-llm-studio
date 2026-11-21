"""I2 round 3 (the ledger): a room's key is stamped by every room `start_conversation` makes, a finished room's total is kept late and read again, a key outlives its
room's record, every end mark settles, and a room that spanned the run's start is read.

Pinned here (offline, no gateway):
  * `start_conversation` writes `keyed` (`key_state`) into the record of every TASK room it creates (a taskless one only a real key); a room with no stamp is read by
    the alias its key was minted under (`budget._derived_alias`), and one whose alias cannot be told, like a `no: ...` one, makes the read incomplete
  * a rung row of this run's task whose room has no `model_switches` entry still counts (a heir moved to last-chance without one)
  * a deleted reviewer record or a swept room record does not drop its key's spend (`usage.known`)
  * a family with more than MAX_ALIASES handed-over / superseded / abandoned rooms completes (`places.OVER_FLAGS`)
  * a finished room's total is kept only after `SETTLE_GRACE_S`, and read again after `SETTLE_REREAD_S` (a late write, an operator's resume, an owner's message)
  * a room that ended after the run began is read even though it was created before; one KNOWN to have ended before is not
"""
import os
import time

import pytest

import conftest
import rigcore.budget as budget
import rigcore.common.runstate as runstate

TEXT = "---\ntitle: T\nlane: code\nscout: skip\n---\nbody\n"
PAID = lambda lane: False                                           # noqa: E731


@pytest.fixture
def world(tmp_path, monkeypatch):
    for name in ("runs", "goals"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("RIG_GOAL_DIR", str(tmp_path / "goals"))
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "1")
    monkeypatch.setattr(budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    budget._TOLD.clear()
    runstate.ensure_run("P", "T", TEXT)
    return tmp_path


def _room(cid, n, **more):
    return dict({"_cid": cid, "task": "T", "project": "P", "created": time.time() + n, "keyed": "room-%s-T" % cid}, **more)


def _post(spends=None, default=0.0, seen=None):
    def post(url, token, alias, since, timeout):
        if seen is not None:
            seen.append(alias)
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[(spends or {}).get(alias, default), alias]]}, ""
    return post


def _ask(rows, post, lane_free=PAID):
    return budget.admit_run("P", "T", rows, text=TEXT, post=post, lane_free=lane_free)


def _usage():
    return runstate.read_run("P", "T")["usage"]


# ---------------------------------------------------------------------------------------------- 1: every room carries its key

def test_start_conversation_stamps_keyed_into_every_task_room_and_only_a_real_key_into_a_taskless_one():
    import rigcore.dispatch as dispatch
    S = {"key_stamp": 1}                                                                   # round 7: every room carries the stamp (`ladder.KEY_STAMP`)
    assert dispatch.room_keyed_fields("T", {"keyed": "room-1-T"}) == dict(S, task="T", keyed="room-1-T")
    assert dispatch.room_keyed_fields("T", {"keyed": "", "key_why": "gateway down"}) == dict(S, task="T", keyed="no: gateway down")
    assert dispatch.room_keyed_fields("", {"keyed": "room-2"}) == dict(S, keyed="room-2")     # an owner's chat that really got a key
    assert dispatch.room_keyed_fields("", {"keyed": "", "key_why": ""}) == dict(S, key_refused="no: no key was minted for this room")   # ...one that never mints: no tag, a record field
    source = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "dispatch.py"), encoding="utf-8").read()
    start = source.index("def _create_canvas_room")   # start_conversation is cut into phases: the create is in this one
    assert "room_keyed_fields(room_task, created)" in source[start:source.index("\ndef ", start + 10)]


def test_a_room_with_no_stamp_is_read_by_the_alias_its_key_was_minted_under_and_a_no_marker_is_held(world):
    seen = []
    rows = [_room("c1234567-aaaa", 1, keyed="")]                              # made before every record carried `keyed`
    assert _ask(rows, _post({"room-c1234567-T": 0.2}, seen=seen)) == (False, "")
    assert seen == ["room-c1234567-T"] and _usage()["spend"] == pytest.approx(0.2)
    hold, why = _ask([_room("c1", 1, keyed="")], _post())                    # no alias can be told: its spend cannot be read
    assert hold is True and "could not be read" in why
    hold, why = _ask([_room("c2", 2, keyed="no: the key request timed out")], _post())
    assert hold is True and "could not be read" in why


# ---------------------------------------------------------------------------------------------- 2: a rung row counts by its task

def _rung_doc(rows):
    return {"columns": ["spend", "key_alias", "spend_logs_metadata"], "rows": [[s, budget.RUNG_ALIAS, m] for s, m in rows]}


def test_a_rung_row_of_this_runs_task_counts_though_its_room_has_no_switch_entry():
    doc = _rung_doc([(0.6, {"room": "heir", "task": "T", "project": "P"}), (0.2, {"room": "c1"}), (0.9, {"room": "x", "task": "ELSE"})])
    spend, calls, attributed = budget._rung_spend_of(doc, {"c1"}, "P", {"T"})
    assert (spend, calls, attributed) == (pytest.approx(0.8), 2, True)
    assert budget._rung_spend_of(_rung_doc([(0.5, {"room": "h", "task": "T", "project": "OTHER"})]), {"c1"}, "P", {"T"})[:2] == (0.0, 0)


# ---------------------------------------------------------------------------------------------- 5: a key outlives its room's record

def test_a_key_stays_on_the_ledger_after_its_room_record_is_gone(world, monkeypatch):
    monkeypatch.setattr(budget, "SETTLE_GRACE_S", 0)
    rev = _room("rev", 2, review_of="c1")
    rows = [_room("c1", 1), rev]
    spends = {"room-c1-T": 0.3, "room-rev-T": 0.5}
    assert _ask(rows, _post(spends)) == (False, "")
    assert "room-rev-T" in _usage()["known"]["keys"]
    seen = []
    hold, why = _ask([_room("c1", 1)], _post(spends, seen=seen))              # the reviewer's record was deleted at its retire
    assert _usage()["spend"] == pytest.approx(0.8)                            # its 0.5 still counts: it was kept
    spends["room-c1-T"] = 0.6
    hold, why = _ask([_room("c1", 1)], _post(spends))
    assert hold is True and "run budget of $1.00 reached" in why              # 0.6 + the retired reviewer's 0.5


def test_a_gone_key_that_was_never_kept_is_read_not_forgotten(world, monkeypatch):
    monkeypatch.setattr(budget, "SETTLE_GRACE_S", 10 ** 6)                    # never settled
    assert _ask([_room("c1", 1), _room("rev", 2, review_of="c1")], _post({"room-rev-T": 0.5})) == (False, "")
    seen = []
    _ask([_room("c1", 1)], _post({"room-rev-T": 0.5}, seen=seen))
    assert "room-rev-T" in seen and _usage()["spend"] == pytest.approx(0.5)


# ---------------------------------------------------------------------------------------------- 6: every end mark settles

@pytest.mark.parametrize("flag", ["handed_over", "superseded_by", "abandoned", "merged", "closed", "retired"])
def test_an_end_mark_makes_the_room_ended(flag):
    assert budget._room_ended({flag: "x" if flag in ("handed_over", "superseded_by") else True}) is True


def test_a_parked_task_mark_is_not_an_end():
    assert budget._room_ended({"task_parked": "empty"}) is False


def test_a_family_with_many_handed_over_rooms_completes(world, monkeypatch):
    monkeypatch.setattr(budget, "SETTLE_GRACE_S", 0)
    rows = [_room("h%d" % n, n, handed_over="next") for n in range(budget.MAX_ALIASES + 5)] + [_room("live", 99)]
    hold, _why = _ask(rows, _post(default=0.001))
    assert hold is True                                                       # the first ask reads the live key and as many as fit
    _ask(rows, _post(default=0.001))
    hold, why = _ask(rows, _post(default=0.001))
    assert (hold, why) == (False, "") and _usage()["complete"] is True


# ---------------------------------------------------------------------------------------------- 7: late writes and woken rooms

def test_a_finished_rooms_total_is_kept_only_after_the_grace(world, monkeypatch):
    rows = [_room("c1", 1, closed="true")]
    seen = []
    _ask(rows, _post({"room-c1-T": 0.1}, seen=seen))
    assert "settled" not in _usage()                                          # just seen over: the log may still be writing its last calls
    known = _usage()["known"]["keys"]["room-c1-T"]
    assert known > 0                                                          # when it was first seen over is remembered
    monkeypatch.setattr(budget, "SETTLE_GRACE_S", 0)
    _ask(rows, _post({"room-c1-T": 0.15}, seen=seen))
    assert _usage()["settled"]["keys"]["room-c1-T"][:2] == [pytest.approx(0.15), 1]


def _age_kept_totals():
    """Make every kept total look as if it was kept long ago."""
    slot = _usage()["settled"]
    for entry in slot["keys"].values():
        entry[2] -= budget.SETTLE_REREAD_S + 5
    runstate.note_usage("P", "T", dict(_usage(), settled=slot))


def test_a_kept_total_is_read_again_after_the_reread_interval_and_never_lowered(world, monkeypatch):
    monkeypatch.setattr(budget, "SETTLE_GRACE_S", 0)
    rows = [_room("c1", 1, closed="true")]
    _ask(rows, _post({"room-c1-T": 0.1}))
    seen = []
    _ask(rows, _post({"room-c1-T": 0.9}, seen=seen))
    assert seen == [] and _usage()["spend"] == pytest.approx(0.1)             # young: the kept total stands, no request
    _age_kept_totals()
    assert _ask(rows, _post({"room-c1-T": 0.95}, seen=seen)) == (False, "")
    assert seen == ["room-c1-T"] and _usage()["spend"] == pytest.approx(0.95)  # the spend that came after it was kept is found
    _age_kept_totals()
    _ask(rows, _post({"room-c1-T": 0.2}))                                     # a short read (a lagging log) never lowers it
    assert _usage()["spend"] == pytest.approx(0.95)


def test_a_kept_total_of_a_room_that_is_live_again_is_read(world, monkeypatch):
    monkeypatch.setattr(budget, "SETTLE_GRACE_S", 0)
    _ask([_room("c1", 1, closed="true")], _post({"room-c1-T": 0.1}))
    seen = []
    _ask([_room("c1", 1)], _post({"room-c1-T": 0.4}, seen=seen))               # the operator resumed it: no end mark
    assert seen == ["room-c1-T"] and _usage()["spend"] == pytest.approx(0.4)


def test_an_unreadable_reread_leaves_the_kept_total_and_the_read_complete(world, monkeypatch):
    monkeypatch.setattr(budget, "SETTLE_GRACE_S", 0)
    rows = [_room("c1", 1, closed="true")]
    _ask(rows, _post({"room-c1-T": 0.1}))
    _age_kept_totals()
    assert _ask(rows, lambda *a: (None, "no answer")) == (False, "")
    assert _usage()["spend"] == pytest.approx(0.1) and _usage()["complete"] is True


# ---------------------------------------------------------------------------------------------- 8: a room that spanned the run's start

def test_a_room_created_before_the_run_that_is_still_over_is_read(world):
    run_start = float(runstate.read_run("P", "T")["since"])
    old = _room("old", 0, closed="true")
    old["created"] = run_start - 5000                                         # created long before the run; no end stamp: it may have spent in the run
    seen = []
    _ask([old], _post({"room-old-T": 0.2}, seen=seen))
    assert seen == ["room-old-T"] and _usage()["spend"] == pytest.approx(0.2)


def test_a_room_known_to_have_ended_before_the_run_is_not_read(world):
    run_start = float(runstate.read_run("P", "T")["since"])
    old = _room("old", 0, closed="true", closed_at=run_start - 5000)
    old["created"] = run_start - 9000
    seen = []
    _ask([old, _room("c1", 1)], _post(seen=seen))
    assert seen == ["room-c1-T"]
