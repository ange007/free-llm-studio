"""I2 / I10 round 5: every paid start, resume and switch reads the room's task and project ONE way (`admission.room_task_subject`), and the ledger stays live.

Pinned here (offline, no gateway, no canvas):
  * an old ended room drops out of the run by its merge records, the room it was handed to, or its record file's last write - an old `no:` room does not make
    every later run incomplete; one that ended after the run began still counts
  * a room provisioned onto the last-chance lane at its creation (`ladder.RUNG_KEY_WHY`) is a rung room, not a keyless one
  * a reviewer made before records carried `keyed` is read by the alias of the task it reviews
  * a set-aside record (`*.goal.json.gone`, a swept reviewer) still counts; `usage.known` cuts live keys first
  * a read with no route to the spend log keeps what earlier reads settled; two writers of the usage slot lose nothing (`_merge_usage`)
  * `roomtask.room_task_or_tag` answers UNKNOWN (None) for a tag it could not read, "" for one it read and found empty
  * a fix round of an heir whose own record lacks `task` is judged on its lineage's task (not held for want of one)
  * an escalation onto a paid lane asks the budget; an owner's chat (task known to be none) is never held
"""
import json
import os
import time

import pytest

import rigcore.admission as admission
import rigcore.budget as budget
import rigcore.common.runstate as runstate
import rigcore.lanes as lanes
import rigcore.roomtask as roomtask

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


def _since():
    return float(runstate.read_run("P", "T")["since"])


def _room(cid, n, **more):
    return dict({"_cid": cid, "task": "T", "project": "P", "created": time.time() + n, "keyed": "room-%s-T" % cid}, **more)


def _post(spends=None, seen=None):
    def post(url, token, alias, since, timeout):
        if seen is not None:
            seen.append(alias)
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[(spends or {}).get(alias, 0.0), alias]]}, ""
    return post


def _ask(world, rows, post):
    return budget.admit_run("P", "T", rows, text=TEXT, post=post, lane_free=PAID, records_dir=str(world / "goals"))


def _usage():
    return runstate.read_run("P", "T")["usage"]


# ---------------------------------------------------------------------------------------------- 2: an old ended room drops out of the run

def test_an_old_merged_keyless_room_is_not_keyless_for_a_later_run(world):
    old = _room("old", -9000, keyed="no: the key request timed out", merged=True, merge_records=[{"at": _since() - 5000}])
    assert _ask(world, [old, _room("c1", 1)], _post()) == (False, "")             # a normal merge stamps only `merge_records`
    late = _room("late", -9000, keyed="no: the key request timed out", merged=True, merge_records=[{"at": _since() + 5}])
    hold, why = _ask(world, [late, _room("c1", 1)], _post())
    assert hold is True and "could not be read" in why                            # it ended after the run began: its spend is the run's and cannot be told


def test_a_handed_over_room_is_dated_by_its_heir_and_its_last_activity(world):
    heir = _room("heir", 1)
    heir["created"] = _since() - 4000
    old = _room("old", -9000, keyed="no: shared", handed_over="heir")
    assert _ask(world, [old, heir], _post()) == (False, "")
    busy = dict(old, last_try=_since() + 10)                                       # it was still being driven after the run began
    assert _ask(world, [busy, heir], _post())[0] is True


def test_an_ended_room_with_no_stamp_is_dated_by_its_record_file(world):
    old = _room("old1", -9000, keyed="no: shared", closed="true")
    path = world / "goals" / "old1.goal.json"
    path.write_text(json.dumps({"task": "T"}), encoding="utf-8")
    os.utime(str(path), (_since() - 5000, _since() - 5000))
    assert _ask(world, [old], _post()) == (False, "")
    os.utime(str(path), (_since() + 5, _since() + 5))
    assert _ask(world, [old], _post())[0] is True                                  # written after the run began: not known to be over before it


def test_a_room_made_on_the_last_chance_lane_is_a_rung_room_not_a_keyless_one(world):
    from rigcore.common import ladder
    made = _room("rung", 1, keyed="no: " + ladder.RUNG_KEY_WHY)
    assert budget._keyless(made) is False and budget._rung_rooms([made]) == {"rung"}
    seen = []
    doc = {"ok": True, "columns": ["spend", "key_alias", "spend_logs_metadata"], "rows": [[0.2, budget.RUNG_ALIAS, {"room": "rung"}]]}
    assert budget.admit_run("P", "T", [made], text=TEXT, post=lambda u, t, a, s, to: seen.append(a) or (doc, ""), lane_free=PAID) == (False, "")
    assert seen == [budget.RUNG_ALIAS] and _usage()["spend"] == pytest.approx(0.2)


# ---------------------------------------------------------------------------------------------- 4: a room made before `keyed`

def test_a_reviewer_made_before_keyed_is_read_by_the_task_it_reviews():
    rows = [_room("c1234567-x", 1), {"_cid": "r7654321-y", "project": "P", "review_of": "c1234567-x", "created": 2.0}]
    by_cid = {r["_cid"]: r for r in rows}
    out = budget._with_keys(rows, by_cid)
    assert out[1]["keyed"] == "room-r7654321-T"
    assert budget._derived_alias("abc", "T") == "" and budget._derived_alias("12345678-9", "") == ""


# ---------------------------------------------------------------------------------------------- 5: a swept record still counts

def test_a_set_aside_reviewer_record_still_counts(world, monkeypatch):
    monkeypatch.setattr(budget, "_GONE_MEMO", {})
    gone = world / "goals" / "rev.goal.json.gone"
    gone.write_text(json.dumps({"task": "T", "project": "P", "review_of": "c1", "keyed": "room-rev-T", "created": time.time()}), encoding="utf-8")
    hold, why = _ask(world, [_room("c1", 1)], _post({"room-c1-T": 0.6, "room-rev-T": 0.5}))
    assert hold is True and "run budget of $1.00 reached" in why                  # 0.6 + the swept reviewer's 0.5


def test_known_keeps_the_keys_of_rooms_that_are_over_first():
    aliases = ["live%d" % n for n in range(budget.KNOWN_KEYS_MAX)] + ["over1", "over2"]
    kept = budget._known_to_keep(aliases, {"over1": 5.0, "over2": 6.0}, {"over1": True, "over2": True})
    assert len(kept) == budget.KNOWN_KEYS_MAX and kept["over1"] == 5.0 and kept["over2"] == 6.0 and "live0" not in kept


# ---------------------------------------------------------------------------------------------- 6: the usage slot keeps what was kept

def test_a_read_with_no_route_keeps_the_settled_totals_and_the_known_keys(world, monkeypatch):
    monkeypatch.setattr(budget, "SETTLE_GRACE_S", 0)
    rows = [_room("c1", 1, closed="true"), _room("c2", 2)]
    _ask(world, rows, _post({"room-c1-T": 0.1}))
    before = _usage()
    assert "room-c1-T" in before["settled"]["keys"] and "room-c2-T" in before["known"]["keys"]
    monkeypatch.setattr(budget, "_spend_route", lambda: (None, None))
    _ask(world, rows, _post())
    after = _usage()
    assert after["why"] == "no route to the spend log"
    assert after["settled"]["keys"]["room-c1-T"][:2] == before["settled"]["keys"]["room-c1-T"][:2] and "room-c2-T" in after["known"]["keys"]


def test_two_writers_of_the_usage_slot_lose_nothing_and_never_lower_a_kept_total():
    old = {"since": 100.0, "settled": {"since": 100.0, "keys": {"a": [0.5, 3, 1.0], "b": [0.2, 1, 1.0]}}, "known": {"since": 100.0, "keys": {"a": 1.0, "gone": 2.0}}}
    new = {"since": 100.0, "settled": {"since": 100.0, "keys": {"a": [0.3, 2, 2.0]}}, "known": {"since": 100.0, "keys": {"a": 1.0}}}
    got = budget._merge_usage(old, new)
    assert got["settled"]["keys"] == {"a": [0.5, 3, 1.0], "b": [0.2, 1, 1.0]} and set(got["known"]["keys"]) == {"a", "gone"}
    other_window = dict(new, since=999.0)
    assert budget._merge_usage(old, other_window)["settled"]["keys"] == {"a": [0.3, 2, 2.0]}       # another window keeps nothing of the old one


# ---------------------------------------------------------------------------------------------- 8: a tag that cannot be read

def test_a_tag_that_cannot_be_read_is_unknown_not_none(monkeypatch):
    monkeypatch.setattr(roomtask._records, "lineage_task", lambda cid, row=None: "")

    def down(path, **kw):
        raise RuntimeError("down")
    monkeypatch.setattr(roomtask._canvas, "oh_get", down)
    assert roomtask.room_task_or_tag("cid", {}) is roomtask.UNKNOWN
    monkeypatch.setattr(roomtask._canvas, "oh_get", lambda path, **kw: {"tags": {}})
    assert roomtask.room_task_or_tag("cid", {}) == ""
    monkeypatch.setattr(roomtask._canvas, "oh_get", lambda path, **kw: {"tags": {"task": "T"}})
    assert roomtask.room_task_or_tag("cid", {}) == "T"


# ---------------------------------------------------------------------------------------------- the start and switch paths

@pytest.fixture
def gates(monkeypatch):
    monkeypatch.setattr(admission._quiesce, "quiesce_hold_refusal", lambda: "")
    monkeypatch.setattr(admission, "task_done_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(admission, "owner_waiting", lambda: [])
    monkeypatch.setattr(admission, "parked_hold", lambda *a, **kw: ("", ""))
    monkeypatch.setattr(admission, "lane_proven_free", lambda lane: False)
    monkeypatch.setattr(admission, "_canvas_rows", lambda: [])
    monkeypatch.setattr(admission._records, "project_policy_all", lambda: {})
    monkeypatch.setattr(admission, "rounds_waiting", lambda: [])
    monkeypatch.setattr(admission, "_decide", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(admission._budget, "reads_locally", lambda: True)
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    records = {}
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: records.get(cid))
    monkeypatch.setattr(admission._records, "peek_goal", lambda cid, snap_dir=None: records.get(cid))
    monkeypatch.setattr(admission._records, "peek_retired", lambda cid, snap_dir=None: None)
    monkeypatch.setattr(admission, "_room_tags", lambda cid: {})
    judged = []
    monkeypatch.setattr(admission, "budget_hold_local", lambda projects, task, **kw: judged.append((list(projects), task)) or "")
    return records, judged


def test_a_fix_round_of_an_heir_whose_record_lacks_its_task_is_judged_on_the_lineage(gates):
    records, judged = gates
    records["heir"] = {"projects": ["P"], "inherit_of": "pred"}
    records["pred"] = {"projects": ["P"], "task": "T"}
    assert admission.may_start(["P"], "", replaces="heir", grant=False, lane="strong") == (True, "")      # `fixround.has_place` asks with the record's own ""
    assert judged == [(["P"], "T")]


def test_an_escalation_onto_a_paid_lane_asks_the_budget_and_an_owners_chat_is_never_held(gates, monkeypatch):
    records, _judged = gates
    tier = lanes.DEFAULT_WORK_TIER
    rows = [{"alias": tier, "price_class": "priced", "state": "ok"}]
    monkeypatch.setattr(lanes._gateway, "litellm_tiers", lambda *a, **k: rows)
    monkeypatch.setattr(lanes._records, "binding_tier", lambda key: "")
    monkeypatch.setattr(lanes._room, "conversation_model", lambda cid: "plan")
    switched = []
    monkeypatch.setattr(lanes._dispatch, "switch_profile", lambda cid, tier: switched.append((cid, tier)) or {"model": tier})
    records["chat"] = {"projects": ["P"], "title": "an owner's chat"}
    assert lanes.auto_tier("k", "chat", "hello") == tier and switched == [("chat", tier)]
    records["task-room"] = {"projects": ["P"], "task": "T"}
    monkeypatch.setattr(admission, "budget_hold_local", lambda projects, task, **kw: "the run budget of T is spent")
    assert lanes.auto_tier("k", "task-room", "hello") is None and switched == [("chat", tier)]
