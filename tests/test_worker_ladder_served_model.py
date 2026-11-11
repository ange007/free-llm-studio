"""The ladder judges a rung by the model that serves it, not by its name. `rotate_worker` refuses a rung whose 24 h dominant served
model is the one that served the lane the room failed on, and records both served models in the goal record.

Measured on the gateway (spend log): a lane can be served 96% by the model another lane serves, so a room "escalated" from `code` to
`strong` was re-served by the model it had just failed on. The unit tests use a fixture of dominant models per lane (`usage.json`
`served`); the live proof is a room's goal record showing two different served models."""
import json

import conftest
import pytest

import rigcore.common.ladder as ladder

TIERS = [{"alias": "code", "model": "x"}, {"alias": "strong", "model": "y"},
         {"alias": "plan-paid", "model": "z", "costs": True, "budget": 5.0},
         {"alias": "last-chance", "model": "w", "costs": True, "budget": 5.0}]


# --------------------------------------------------------------------------------------------- pure rule
def test_a_rung_served_by_the_failing_lanes_model_is_the_same_model():
    served = {"code": "model-a", "strong": "model-a", "last-chance": "model-b"}
    assert ladder.same_served_model(served, "strong", "code") is True
    assert ladder.same_served_model(served, "last-chance", "code") is False
    assert ladder.same_served_model(served, "code", "code") is False, "a lane is not 'the same model' as itself"


def test_no_evidence_is_never_a_match():
    assert ladder.same_served_model({}, "strong", "code") is False
    assert ladder.same_served_model(None, "strong", "code") is False
    assert ladder.same_served_model({"code": "a"}, "strong", "code") is False          # strong unknown
    assert ladder.same_served_model({"strong": "a"}, "strong", "code") is False        # current unknown


def test_pick_lane_skips_the_rung_that_would_re_serve_the_failing_model():
    lanes = ["code", "strong", "last-chance"]
    usable = set(lanes)
    served = {"code": "model-a", "strong": "model-a", "last-chance": "model-b"}
    # two failed rounds: the wanted rung is `strong`, which is the same model, so the next one is taken
    assert ladder.pick_lane(lanes, {}, 1, usable, served=served, current="code") == "last-chance"
    # the same call without evidence is the ladder as it was
    assert ladder.pick_lane(lanes, {}, 1, usable) == "strong"
    assert ladder.pick_lane(lanes, {}, 1, usable, served={}, current="code") == "strong"
    # two different models: nothing is skipped
    other = dict(served, strong="model-c")
    assert ladder.pick_lane(lanes, {}, 1, usable, served=other, current="code") == "strong"
    # the room's own lane is never refused by this rule (it is where the first rounds run)
    assert ladder.pick_lane(lanes, {}, 0, usable, served=served, current="code") == "code"


def test_every_rung_the_same_model_leaves_nothing_to_pick():
    lanes = ["code", "strong"]
    assert ladder.pick_lane(lanes, {"code": 1}, 1, set(lanes), served={"code": "m", "strong": "m"}, current="code") is None


def test_a_spent_rung_by_model_is_not_waited_for_the_task_goes_on_to_split_or_park():
    lanes = ["code", "strong"]
    served = {"code": "m", "strong": "m"}
    got = ladder.next_step(lanes, {"code": 1}, 1, set(lanes), "t1", served=served, current="code")
    assert got["rung"] == "split" and got["lane"] == "" and "strong not taken" in got["why"]
    # without the evidence strong is simply the next rung
    assert ladder.next_step(lanes, {"code": 1}, 1, set(lanes), "t1")["lane"] == "strong"
    # a stage whose strong rung is the same model goes straight to the one money attempt
    stage = ["code", "strong", "last-chance"]
    got = ladder.next_step(stage, {"code": 1}, 1, set(stage), "t1-s1-x-s1-y", served={"code": "m", "strong": "m", "last-chance": "n"}, current="code")
    assert got["lane"] == "last-chance"


# --------------------------------------------------------------------------------------------- rotate_worker
@pytest.fixture
def rot(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.lanes as L
    store = {"row": {"branch": "task/x", "projects": ["demo"]}, "model": "code", "switches": [],
             "tiers": TIERS, "served": {}, "room": ""}
    monkeypatch.setattr(L._records, "recall_goal", lambda cid: json.loads(json.dumps(store["row"])))
    monkeypatch.setattr(L._records, "save_goal", lambda cid, row: store.__setitem__("row", row))
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: store["model"])
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: store["tiers"])
    monkeypatch.setattr(L._gateway, "lane_served", lambda: store["served"])
    monkeypatch.setattr(L._gateway, "room_served_family", lambda counts: store["room"])
    monkeypatch.setattr(L, "last_chance_money", lambda rows: (True, ""))

    def fake_switch(cid, name, tries=2, **kwargs):
        store["switches"].append(name)
        store["model"] = name
        return True
    monkeypatch.setattr(L, "switch_and_verify", fake_switch)
    return L, store


def step(L, store, rounds):
    return L.rotate_worker("cid", json.loads(json.dumps(store["row"])), rounds)


def test_a_room_failing_on_a_model_is_not_escalated_to_a_lane_that_model_also_serves(rot):
    L, store = rot
    store["served"] = {"code": "model-a", "strong": "model-a"}
    assert step(L, store, 0) == ("split", ""), "strong is skipped (same served model): the whole task goes to the splitter"
    assert store["switches"] == []
    row = store["row"]
    assert row["model_ladder"]["skipped_same_model"] == ["strong"]
    assert row["ladder_state"]["rung"] == "split" and "strong not taken" in row["ladder_state"]["why"]


def test_a_stage_in_that_case_takes_its_one_money_attempt(rot):
    L, store = rot
    store["row"]["task"] = "pf-03-s1-the-first-step-s1-a"
    store["served"] = {"code": "model-a", "strong": "model-a", "last-chance": "model-b"}
    assert step(L, store, 0) == ("switched", "last-chance")
    switch = store["row"]["model_switches"][-1]
    assert (switch["from"], switch["to"]) == ("code", "last-chance")
    assert (switch["served_from"], switch["served_to"]) == ("model-a", "model-b")
    assert store["row"]["model_ladder"]["skipped_same_model"] == ["strong"]


def test_a_room_failing_on_a_model_a_different_model_serves_strong_goes_to_strong_and_records_both(rot):
    L, store = rot
    store["served"] = {"code": "model-a", "strong": "model-c"}
    assert step(L, store, 0) == ("switched", "strong")
    switch = store["row"]["model_switches"][-1]
    assert (switch["served_from"], switch["served_to"]) == ("model-a", "model-c")
    assert "skipped_same_model" not in store["row"]["model_ladder"]


def test_without_usage_evidence_the_ladder_is_exactly_what_it_was(rot):
    L, store = rot
    store["served"] = {}
    assert step(L, store, 0) == ("switched", "strong")
    assert store["row"]["model_switches"][-1]["served_from"] == ""


def test_an_unreadable_evidence_source_does_not_stop_a_round(rot, monkeypatch):
    L, store = rot

    def broken():
        raise OSError("usage.json is gone")
    monkeypatch.setattr(L._gateway, "lane_served", broken)
    assert step(L, store, 0) == ("switched", "strong")


# --------------------------------------------------------------------------------------------- the room's own record, and when a skip is recorded
def test_the_model_the_room_failed_on_is_the_one_its_own_calls_name_not_the_lanes_top_model(rot):
    L, store = rot
    store["row"]["served_models"] = {"nvidia_nim/x/model-q": 30, "openrouter/y/model-r:free": 4}
    # the lane figure says `code` and `strong` are one model, but the room itself was answered by another: strong is a real escalation
    store["served"] = {"code": "model-a", "strong": "model-a"}
    store["room"] = "model-q"
    assert step(L, store, 0) == ("switched", "strong")
    assert "skipped_same_model" not in store["row"]["model_ladder"]
    assert store["row"]["model_switches"][-1]["served_from"] == "model-q"
    # the other way: the lane figures differ, the room's own calls were answered by the model that serves strong
    store["model"], store["row"], store["switches"] = "code", {"branch": "task/x", "projects": ["demo"], "served_models": {"a/b": 9}}, []
    store["served"] = {"code": "model-a", "strong": "model-s"}
    store["room"] = "model-s"
    assert step(L, store, 0) == ("split", "")
    assert store["row"]["model_ladder"]["skipped_same_model"] == ["strong"]


def test_a_room_whose_calls_name_no_single_model_compares_nothing_and_a_room_without_a_record_uses_the_lane_figure(rot):
    L, store = rot
    store["served"] = {"code": "model-a", "strong": "model-a"}
    store["row"]["served_models"] = {"a/one": 10, "b/two": 10, "c/three": 10}
    store["room"] = ""                                   # no model has the share
    assert step(L, store, 0) == ("switched", "strong"), "the lane's figure does not stand in for a room that has its own record"
    store["model"], store["row"], store["switches"] = "code", {"branch": "task/x", "projects": ["demo"]}, []
    assert step(L, store, 0) == ("split", ""), "no record of its own: the (thresholded) lane view decides"


def test_the_skip_is_recorded_only_when_it_changed_the_pick(rot):
    L, store = rot
    # `last-chance` is served by the room's model, but the ladder was going to `strong`, a different model: nothing was skipped, nothing is said
    store["served"] = {"code": "model-a", "strong": "model-b", "last-chance": "model-a"}
    assert step(L, store, 0) == ("switched", "strong")
    assert "skipped_same_model" not in store["row"]["model_ladder"]
    # the wanted rung is the same model: the pick moved, so it is recorded
    store["model"], store["row"], store["switches"] = "code", {"branch": "task/x", "projects": ["demo"]}, []
    store["served"] = {"code": "model-a", "strong": "model-a", "last-chance": "model-b"}
    step(L, store, 0)
    assert store["row"]["model_ladder"]["skipped_same_model"] == ["strong"]


# --------------------------------------------------------------------------------------------- pure: the room's family
def test_the_family_of_the_model_that_answered_most_of_a_room():
    families = {"nvidia_nim/x/model-q": "model-q", "openrouter/x/model-q:free": "model-q", "nvidia_nim/y/other": "other"}
    assert ladder.room_family({"nvidia_nim/x/model-q": 30, "nvidia_nim/y/other": 5}, families, 0.5) == "model-q"
    assert ladder.room_family({"nvidia_nim/x/model-q": 5, "nvidia_nim/y/other": 5}, families, 0.6) == "", "no model has the share"
    assert ladder.room_family({"unknown/z": 50}, families, 0.5) == "", "a model the gateway never named in a lane is not a lane's model"
    assert ladder.room_family({"x/model-q": 40}, families, 0.5) == "model-q", "the provider-less name of one known deployment matches it"
    assert ladder.room_family({"x/model-q": 40}, dict(families, **{"other-provider/x/model-q": "q-too"}), 0.5) == "", "two families claim it: unknown"
    assert ladder.room_family({}, families, 0.5) == "" and ladder.room_family(None, families, 0.5) == ""
    assert ladder.room_family({"nvidia_nim/x/model-q": 0}, families, 0.5) == ""


# --------------------------------------------------------------------------------------------- gateway reader
def _snapshot(path, written, **served):
    path.write_text(json.dumps({"written": written, "served": served}), encoding="utf-8")


def test_the_gateway_reads_only_the_lanes_that_count_and_ignores_a_stale_missing_or_undated_snapshot(tmp_path):
    conftest.load_bridge(tmp_path)
    import os
    import time
    import rigcore.gateway as G
    path = tmp_path / "usage.json"
    assert G.lane_served(str(path)) == {}
    now = int(time.time())
    day = {"code": {"dominant": "model-a", "serves": True}, "strong": {"dominant": "", "serves": False},
           "plan": {"dominant": "model-b", "serves": True}, "review": {"dominant": "model-c", "serves": False}}
    _snapshot(path, now, day=day)
    assert G.lane_served(str(path)) == {"code": "model-a", "plan": "model-b"}, "`review` has a top model over too few calls: not what serves it"
    _snapshot(path, now - G.SERVED_STALE_AFTER - 60, day=day)
    assert G.lane_served(str(path)) == {}, "a figure that old is no evidence"
    # litellm-usage-push re-copies the file every 15 minutes: an old snapshot with a fresh mtime is still old
    os.utime(str(path), (now, now))
    assert G.lane_served(str(path)) == {}, "freshness is the snapshot's own `written`, not the file's mtime"
    path.write_text(json.dumps({"served": {"day": day}}), encoding="utf-8")
    assert G.lane_served(str(path)) == {}, "a snapshot with no `written` is no evidence"
    path.write_text("not json", encoding="utf-8")
    assert G.lane_served(str(path)) == {}


def test_the_room_family_is_named_with_the_snapshots_families_and_share(tmp_path):
    conftest.load_bridge(tmp_path)
    import time
    import rigcore.gateway as G
    path = tmp_path / "usage.json"
    now = int(time.time())
    _snapshot(path, now, day={}, families={"nvidia_nim/x/model-q": "model-q"}, min_share=0.5)
    assert G.room_served_family({"nvidia_nim/x/model-q": 9, "other/z": 1}, str(path)) == "model-q"
    assert G.room_served_family({"nvidia_nim/x/model-q": 1, "other/z": 1, "third/w": 1}, str(path)) == "", "no model answered half of the calls"
    _snapshot(path, now, day={}, families={"nvidia_nim/x/model-q": "model-q"})
    assert G.room_served_family({"nvidia_nim/x/model-q": 9}, str(path)) == "", "no share in the snapshot: no judgement"
    _snapshot(path, now - G.SERVED_STALE_AFTER - 60, day={}, families={"nvidia_nim/x/model-q": "model-q"}, min_share=0.5)
    assert G.room_served_family({"nvidia_nim/x/model-q": 9}, str(path)) == ""
