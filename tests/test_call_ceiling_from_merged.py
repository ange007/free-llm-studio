"""The second ceiling's call count comes from the merged tasks (docs/TASKS/rig-room-2026-10-13-a-per-attempt-call-budget-derived-from-
merged-rooms.md): FACTOR x the median chain total of the merged tasks, within [FLOOR, SECOND_CEILING_CALLS], and the configured
constant until MIN_TASKS tasks back it. A chain is the room plus its predecessors since the last review approval, counted in SUCCESSFUL
gateway calls (`ok`), never the refused ones.

The stop path is the existing forced handover (`maybe_auto_handover` on a `running` room): the ceiling only decides WHEN, and the ladder
decides the heir's lane (`rotate_worker(record_only=True)` -> `ladder_state`): code -> strong -> split. Everything past the data is the
real code; only the canvas, the gateway and the goal store are stubbed."""
import json

import pytest

import conftest

import rigcore.common.callceiling as C

# an example set of ten merged tasks' chain totals (successful calls): median 55, one 620 outlier, one at 218
LIVE_MERGED = [18, 29, 42, 44, 55, 55, 57, 66, 218, 620]


# ------------------------------------------------------------------------------------------------------------- pure rules
def test_the_ceiling_is_a_multiple_of_the_median_within_the_floor_and_the_configured_constant():
    assert C.ceiling(LIVE_MERGED, 600) == 330                       # 6 x 55
    assert C.ceiling([10] * 9, 600) == C.FLOOR                       # a tiny median never goes below the floor
    assert C.ceiling([500] * 9, 600) == 600                          # and never above today's constant
    assert C.ceiling([500] * 9, 150) == 150                          # a constant set below the floor is the owner's choice


def test_with_too_few_merged_tasks_the_configured_constant_stands():
    assert C.ceiling(LIVE_MERGED[:C.MIN_TASKS - 1], 600) == 600
    assert C.ceiling([], 600) == 600
    assert C.ceiling([0] * 20, 600) == 600                           # rooms never counted say nothing


def test_the_chain_counts_the_room_and_its_predecessors_since_the_last_approval():
    goals = {"a": {"ok_calls": 100, "review_ok": True}, "b": {"ok_calls": 60, "inherit_of": "a"},
             "c": {"ok_calls": 30, "inherit_of": "b"}, "d": {"ok_calls": 5, "inherit_of": "c", "review_ok": True}}
    load = goals.get
    assert C.chain_total("c", load) == 90                            # `a` was approved: its calls are the approved work
    assert C.chain_total("d", load) == 95                            # the head itself is counted even when it is approved
    assert C.chain_total("a", load, head_counts=False) == 0
    assert C.chain_total("c", load, head_counts=False) == 90


def test_merged_totals_take_one_total_per_merged_task_and_skip_reviewers_and_zeros():
    goals = {"m1": {"merged": True, "ok_calls": 49, "inherit_of": "p"}, "p": {"ok_calls": 186},
             "m2": {"merged": True, "ok_calls": 72}, "r": {"merged": True, "review_of": "m2", "ok_calls": 9},
             "z": {"merged": True}, "u": {"ok_calls": 999}}
    assert sorted(C.merged_totals(list(goals.items()), goals.get)) == [72, 235]


def test_the_live_rooms_the_ceiling_must_not_cut_stay_under_it():
    ceiling = C.ceiling(LIVE_MERGED, 600)
    assert 72 < ceiling                                              # 7bdf6009, approved at 72 calls
    assert 184 < ceiling and 184 + 34 < ceiling                      # the pf-04 chain: ef4b95e9, then its heir that merged


# ------------------------------------------------------------------------------------------------- the stop path, end to end
@pytest.fixture
def world(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.handover as H
    store, made, notes = {}, [], []
    ok = {}

    def recall(cid):
        return json.loads(json.dumps(store.get(cid) or {}))
    monkeypatch.setattr(H._records, "recall_goal", recall)
    monkeypatch.setattr(H._records, "save_goal", lambda cid, row: store.__setitem__(cid, json.loads(json.dumps(row))))
    monkeypatch.setattr(H._records, "iter_goals", lambda *a, **k: iter([(c, json.loads(json.dumps(r))) for c, r in store.items()]))
    monkeypatch.setattr(H._records, "open_plan_items", lambda projects, names: 3)
    monkeypatch.setattr(H._records, "save_trajectory", lambda cid, path=None: None)
    monkeypatch.setattr(H, "event_total", lambda cid: 5000)
    monkeypatch.setattr(H, "task_branch_of", lambda cid, row, projects: "task/demo-x")
    monkeypatch.setattr(H, "backfill_task_from_branch", lambda row, projects: False)
    monkeypatch.setattr(H._hold, "ready", lambda row, now: (True, ""))
    monkeypatch.setattr(H._git, "task_home", lambda cid, row: "/tmp/none")
    monkeypatch.setattr(H._git, "branch_load", lambda *a, **k: 1)
    monkeypatch.setattr(H._git, "git_commit_task", lambda *a, **k: None)
    monkeypatch.setattr(H._git, "release_claims", lambda cid: notes.append(("released", cid)) or [])
    monkeypatch.setattr(H._check, "task_block_for", lambda cid, row, worktree=None: "TASK")
    monkeypatch.setattr(H._notify, "room_notice", lambda *a, **k: None)
    monkeypatch.setattr(H._notify, "card_note", lambda cid, text: notes.append(("card", cid)))
    monkeypatch.setattr(H._config, "SNAP_DIR", str(tmp_path))
    monkeypatch.setattr(H.time, "sleep", lambda s: None)
    state = {"status": "paused", "model": "code"}
    monkeypatch.setattr(H._canvas, "oh_post", lambda path, body=None, *a, **k: {"stdout": "0"})
    monkeypatch.setattr(H._canvas, "oh_get", lambda path, *a, **k: {"execution_status": state["status"]})
    monkeypatch.setattr(H._room, "conversation_model", lambda cid: state["model"])
    monkeypatch.setattr(H._room, "room_ok_calls", lambda cid: ok.get(cid))
    monkeypatch.setattr(H._gateway, "litellm_tiers", lambda *a, **k: [{"alias": "code"}, {"alias": "strong"}])

    def hand_over(key, cid, chat_id, thread, row, projects, branch, text, notice, carry=None, heir_lane=None):
        heir = "heir-%d" % (len(made) + 1)
        made.append({"from": cid, "lane": heir_lane, "carry": carry})
        store[heir] = dict(carry or {}, inherit_of=cid)
        return heir
    monkeypatch.setattr(H, "_hand_over", hand_over)
    # twelve merged tasks of 20-70 successful calls: the ceiling derives to 6 x the median
    for i in range(12):
        store["merged-%d" % i] = {"merged": True, "ok_calls": 40 + (i % 3) * 10}
    return H, store, made, notes, ok, state


def _room(store, cid, **extra):
    store[cid] = dict({"objective": "fix it", "projects": ["demo"], "branch": "task/demo-x", "test_green": False, "test_line": "red",
                       "task": "demo-1", "model_ladder": {"own": "code", "lanes": ["code", "strong"]}}, **extra)


def _handover(H, cid):
    return H.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running")


def test_the_ceiling_is_derived_from_the_merged_tasks_in_the_goal_store(world):
    H, store, made, notes, ok, state = world
    assert H.calls_ceiling() == 6 * 50


def test_a_chain_over_the_ceiling_hands_over_and_the_heir_starts_on_the_next_rung(world):
    H, store, made, notes, ok, state = world
    _room(store, "r1")
    ok["r1"] = 299
    assert _handover(H, "r1") is None and made == []                # one call under the ceiling: the room goes on
    ok["r1"] = 300
    heir = _handover(H, "r1")
    assert heir == "heir-1" and made[0]["lane"] == "strong", "the first run-over moves the ladder code -> strong"
    assert store["r1"]["ladder_state"]["rung"] == "strong", "the ladder is recorded on the predecessor, which the heir keeps as history"
    assert "ladder_state" not in made[0]["carry"] and made[0]["carry"]["repeat_escalations"] == 1, "the ladder is the predecessor's history (`_hand_over` writes it), not carried"


def test_a_second_run_over_leads_to_split_and_the_room_is_stopped_before_its_claims_go(world):
    H, store, made, notes, ok, state = world
    _room(store, "r1")
    ok["r1"] = 300
    assert _handover(H, "r1") == "heir-1"
    heir = made[0]["carry"] and "heir-1"
    state["model"] = "strong"                                       # the heir runs on strong and runs over as well
    store[heir].update(model_ladder=store["r1"]["model_ladder"])
    ok[heir] = 100                                                  # 300 (predecessor) + 100 on its own key
    store["r1"]["ok_calls"] = 300
    store[heir]["inherit_of"] = "r1"
    state["status"] = "running"
    assert _handover(H, heir) is None
    assert ("released", heir) not in notes, "a room that did not stop keeps its claims: the stop is checked, not assumed"
    state["status"] = "paused"
    assert _handover(H, heir) is None and len(made) == 1, "no second heir: the ladder ended"
    assert store[heir]["ladder_state"]["rung"] == "split"
    assert ("released", heir) in notes and ("card", heir) in notes


def test_a_room_whose_review_approved_is_never_cut(world):
    H, store, made, notes, ok, state = world
    _room(store, "r1", review_ok=True)
    ok["r1"] = 5000
    assert _handover(H, "r1") is None and made == [] and "ladder_state" not in store["r1"]


def test_a_room_that_waits_for_a_merge_is_never_cut(world):
    H, store, made, notes, ok, state = world
    _room(store, "r1", merge_ok=True)
    ok["r1"] = 5000
    assert _handover(H, "r1") is None and made == []


def test_a_room_already_handed_over_is_not_handed_over_again(world):
    H, store, made, notes, ok, state = world
    _room(store, "r1", handed_over="heir-x")
    ok["r1"] = 5000
    assert _handover(H, "r1") is None and made == []


def test_refused_calls_do_not_count_only_the_successful_ones_do(world, monkeypatch):
    H, store, made, notes, ok, state = world
    _room(store, "r1")
    ok["r1"] = 120                                                  # the panel's `ok`; its `calls` (requests) would say 900
    assert _handover(H, "r1") is None and made == []
    import rigcore.room as R
    seen = {}

    class Reply:
        status_code = 200

        def json(self):
            return {"rows": [{"cid": "r1", "calls": 900, "ok": 120}, {"cid": "nokey", "calls": 50, "ok": None}]}
    monkeypatch.setattr(R._config, "PANEL_BASE_URL", "http://panel")
    monkeypatch.setattr(R._config, "PANEL_TOKEN_FILE", "/nonexistent")
    monkeypatch.setattr(R.requests, "get", lambda *a, **k: Reply())
    monkeypatch.setattr(R._records, "recall_goal", lambda cid: {"x": 1})
    monkeypatch.setattr(R._records, "update_goal", lambda cid, fn, light=False: seen.__setitem__(cid, fn({"x": 1})))
    assert R._panel_ok_calls() == {"r1": 120}, "a room with no key is unknown, not zero, and the refused calls are not in the count"
    assert seen["r1"]["ok_calls"] == 120


def test_a_keyed_room_is_counted_from_its_key_not_the_canvas_counters(world, monkeypatch):
    H, store, made, notes, ok, state = world
    import rigcore.room as R
    monkeypatch.setattr(R, "room_ok_calls", lambda cid: 77)
    monkeypatch.setattr(R._canvas, "conversations", lambda n: [{"id": "c1", "stats": {}}])    # what a switched room reports: nothing
    assert R.conversation_calls("c1") == 77
    monkeypatch.setattr(R, "room_ok_calls", lambda cid: None)
    assert R.conversation_calls("c1") == 0


def test_with_too_few_merged_tasks_the_old_constant_stands(world):
    H, store, made, notes, ok, state = world
    for cid in [c for c in store if c.startswith("merged-")][:6]:
        del store[cid]
    H._common.cache_drop("")
    assert H.calls_ceiling() == H._config.SECOND_CEILING_CALLS


# ------------------------------------------------------------------------------ what the dispatcher sees of a cut room (parked)
def _rows(store, task="demo-1"):
    return [dict(r, _cid=c, projects=["demo"]) for c, r in store.items() if r.get("task") == task]      # the heir record is saved with its projects by _hand_over


def _chain_to_split(world):
    """r1 was reviewed once (`changes`), then an unreviewed heir of it ran over the ceiling on `strong`: the chain the ladder ends on."""
    H, store, made, notes, ok, state = world
    _room(store, "r1", created="2026-10-12T06:00:00Z", review_verdict="changes", review_rounds_history=[{"at": "2026-10-12T07:00:00Z"}])
    ok["r1"] = 300
    assert _handover(H, "r1") == "heir-1"
    store["heir-1"].update(created="2026-10-12T09:00:00Z", model_ladder=store["r1"]["model_ladder"])
    ok["heir-1"], store["r1"]["ok_calls"] = 100, 300
    state["model"], state["status"] = "strong", "paused"
    assert _handover(H, "heir-1") is None
    return store


def test_the_end_of_the_ladder_set_by_an_unreviewed_cut_room_is_seen_by_the_dispatcher(world):
    import rigcore.common.parked as parked
    store = _chain_to_split(world)
    assert store["heir-1"]["ladder_state"]["rung"] == "split" and store["heir-1"]["ceiling_cut"]
    rows = _rows(store)
    assert not parked.has_own_review(store["heir-1"]), "the cut room was never reviewed"
    assert parked.ladder_end(rows, "demo", "demo-1")[0] == "split"
    assert parked.ladder_end(rows, "demo", "demo-1", since=store["heir-1"]["ladder_state"].get("at", 0) + 1) == ("", "")   # cleared_on lifts it
    approved = rows + [dict(store["r1"], _cid="r2", created="2026-10-12T10:00:00Z", review_verdict="ok", ladder_state={},
                            review_rounds_history=[{"at": "2026-10-12T11:00:00Z"}])]
    assert parked.ladder_end(approved, "demo", "demo-1") == ("", "")                    # a later approval supersedes


def test_a_fresh_room_starts_on_the_rung_a_cut_room_reached(world):
    import rigcore.common.ladder as ladder
    import rigcore.common.parked as parked
    H, store, made, notes, ok, state = world
    _room(store, "r1", created="2026-10-12T06:00:00Z")                   # never reviewed
    ok["r1"] = 300
    assert _handover(H, "r1") == "heir-1"
    rows = _rows({"r1": store["r1"]})
    prior = parked.newest_rejected(rows, "demo", "demo-1")
    assert prior is not None and prior["_cid"] == "r1", "an unreviewed room the ceiling cut is the room a new one starts from"
    assert ladder.reached_lane(prior, {"code", "strong"}) == "strong"
    assert parked.newest_rejected([dict(r, ceiling_cut=False) for r in rows], "demo", "demo-1") is None


def test_judge_task_sends_a_task_whose_ladder_ended_to_the_split_not_to_the_cool_off(world, tmp_path):
    import test_scout as T
    store = _chain_to_split(world)
    T._repo(tmp_path, {"small-1": T.SMALL})
    ad = T._ad(tmp_path)
    rows = [dict(r, task="small-1", projects=[T.PROJECT]) for r in _rows(store)]
    ad.run_read = lambda what: {} if what == "parks" else rows
    ad.cleared_on_of = lambda project, task, row: ""
    ad.room_ended_badly = lambda project, row: (False, "")
    asked = []
    ad.same_task_cooloff = lambda project, task, ago, row, judged=None: asked.append(task) or "cool-off 24 h"
    row = {"id": "small-1", "boxes": 0, "todo": 0, "words": 50, "severity": "major", "room": None, "age": 1}
    ok, why, category = ad.judge_task(T.PROJECT, row, {}, {"small-1": 1.0}, {}, None)
    assert asked == [] and "cool-off" not in why, "the ended ladder goes to pick_after_split without asking the cool-off"
    ad.ladder_split_why = lambda project, task, row=None: ""             # control: stages exist or no ended ladder
    ok, why, category = ad.judge_task(T.PROJECT, dict(row), {}, {"small-1": 1.0}, {}, None)
    assert asked == ["small-1"] and not ok and "cool-off" in why


# ----------------------------------------------------------------------------------------------- stamping, which ceiling, stop
def test_approved_rooms_are_stamped_too_and_the_stamp_only_rises(monkeypatch):
    import rigcore.room as R
    got = {"a": {"review_ok": True, "ok_calls": 50}, "b": {"review_ok": True}, "c": {"ok_calls": 9}}
    monkeypatch.setattr(R._records, "recall_goal", lambda cid: dict(got[cid]))
    monkeypatch.setattr(R._records, "update_goal", lambda cid, fn, light=False: got.__setitem__(cid, fn(dict(got[cid]))))
    assert sorted(R.stamp_ok_calls({"a": 40, "b": 70, "c": 9, "gone": 5})) == ["b"]
    assert got["a"]["ok_calls"] == 50 and got["b"]["ok_calls"] == 70, "an approved room is stamped, and a lower count never replaces a higher"


def test_the_backfill_stamps_only_the_rooms_it_is_given(monkeypatch):
    import rigcore.room as R
    got = {"a": {"review_ok": True}, "b": {}}
    monkeypatch.setattr(R, "_panel_ok_calls", lambda stamp=True: {"a": 12, "b": 30, "z": 1})
    monkeypatch.setattr(R._records, "recall_goal", lambda cid: dict(got[cid]))
    monkeypatch.setattr(R._records, "update_goal", lambda cid, fn, light=False: got.__setitem__(cid, fn(dict(got[cid]))))
    assert R.backfill_ok_calls(["a"]) == {"a": 12}
    assert got["a"]["ok_calls"] == 12 and "ok_calls" not in got["b"]
    assert R.backfill_ok_calls(["a"]) == {}, "a second run stamps nothing"


def test_second_ceiling_reached_says_which_ceiling_fired(world, monkeypatch):
    H, store, made, notes, ok, state = world
    _room(store, "r1")
    assert H.second_ceiling_reached("r1", store["r1"]) == ("", "")
    ok["r1"] = 300
    reason, kind = H.second_ceiling_reached("r1", store["r1"])
    assert kind == "calls" and reason
    ok["r1"] = 1
    monkeypatch.setattr(H, "_age_ceiling_reached", lambda cid, row: "30 год з останнього коміту")
    assert H.second_ceiling_reached("r1", store["r1"]) == ("30 год з останнього коміту", "age")
    assert _handover(H, "r1") == "heir-1" and made[0]["lane"] is None, "an age stop does not move the ladder"


def test_an_empty_canvas_answer_is_not_a_stopped_room(world, monkeypatch):
    H, store, made, notes, ok, state = world
    monkeypatch.setattr(H._canvas, "oh_get", lambda path, *a, **k: {})
    assert H._stopped("r1") is False
    monkeypatch.setattr(H._canvas, "oh_get", lambda path, *a, **k: {"execution_status": "paused"})
    assert H._stopped("r1") is True
