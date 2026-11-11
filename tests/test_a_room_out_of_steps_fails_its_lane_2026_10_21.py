"""A room that ran out of steps with no result is a failed rung of the lane it ran on (owner, 2026-10-21, "a smart ladder", change 1).

pie-js-30-s3, 2026-10-20/21: eight rooms, four of them ended at the step limit (`MaxIterationsReached`, 300 steps) and every later room started on
the `code` lane again, because only a counted review rejection ever moved the ladder. Now the ending is read once (`ladder.steps_out_credit`), credited
through `lanes.rotate_worker` (record only: the room is stopped) and stamped `steps_out` on the goal record, so the heir, a fix round and a new room
(`parked.newest_rejected` -> `ladder.reached_lane`) all start one rung up. What does not count: an infra end (another error code), an operator stop,
a task that merged through another room, an approved room.
"""
import json

import conftest
import pytest

import rigcore.common.attempts as attempts
import rigcore.common.ladder as ladder
import rigcore.common.parked as parked

WHOLE = "pf-03-the-whole-task"
STAGE = "pf-03-s2-the-step-s1-a"      # past the last cut: the stage that has the one money attempt (owner 2026-10-24)
TIERS = [{"alias": "code"}, {"alias": "strong"}, {"alias": "last-chance", "costs": True}]


@pytest.fixture
def rig(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.handover as H
    import rigcore.lanes as L
    store = {"rows": {}, "model": {}, "switches": [], "others": [], "ended": [], "events": 200, "wall": True, "guard": {}, "audit": {}, "room_events": [],
             "stopped": True, "calls": []}
    monkeypatch.setattr(L._records, "recall_goal", lambda cid: json.loads(json.dumps(store["rows"].get(cid, {}))))
    monkeypatch.setattr(L._records, "save_goal", lambda cid, row: store["rows"].__setitem__(cid, json.loads(json.dumps(row))))
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: store["model"].get(cid, "code"))
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda *a, **k: TIERS)
    monkeypatch.setattr(L._gateway, "lane_served", lambda *a, **k: {})
    monkeypatch.setattr(L, "budget_state", lambda: [("last-chance", "m", 0.2, 1.0)])
    monkeypatch.setattr(L, "switch_and_verify", lambda cid, name, tries=2, rung="": store["switches"].append((cid, name)) or True)
    monkeypatch.setattr(L, "end_ladder", lambda cid, row, status: store["ended"].append((cid, status)) or True)
    monkeypatch.setattr(H._parked, "load_rows", lambda *a, **k: list(store["others"]))
    monkeypatch.setattr(H._taskfile, "task_in_done", lambda *a, **k: False)
    monkeypatch.setattr(H, "event_total", lambda cid: store["events"])
    monkeypatch.setattr(H, "wall_reached", lambda cid: store["wall"])
    monkeypatch.setattr(H, "waits_for_person", lambda cid, row=None: False)
    # what the infra reading and the end of a ladder read and do: the guard, the audit's store, the room's events, the stop, the commit, the claims
    monkeypatch.setattr(H._independence, "load_guard", lambda *a, **k: store["guard"])
    monkeypatch.setattr(H._infraend, "audit_state", lambda *a, **k: store["audit"])
    monkeypatch.setattr(H, "room_events", lambda cid, limit=60: list(store["room_events"]))
    monkeypatch.setattr(H, "_stop_and_pause", lambda cid, *a, **k: store["calls"].append(("stop", cid)))
    monkeypatch.setattr(H, "_stopped", lambda cid, tries=3: store["stopped"])
    monkeypatch.setattr(H, "task_branch_of", lambda cid, row, projects: "task/x")
    monkeypatch.setattr(H._records, "save_trajectory", lambda *a, **k: None)
    monkeypatch.setattr(H._git, "git_commit_task", lambda *a, **k: store["calls"].append(("commit", a[1] if len(a) > 1 else "")))
    monkeypatch.setattr(H._git, "release_claims", lambda cid, *a, **k: store["calls"].append(("release", cid)))
    return H, L, store


def room(task=WHOLE, **extra):
    return dict({"task": task, "objective": "do it", "branch": "task/x", "projects": ["demo"], "created": "2026-10-20T20:00:00Z", "rounds_split": 1}, **extra)


# ------------------------------------------------------------------------------------------------------ the one reading

def test_which_endings_count_and_which_do_not():
    assert ladder.steps_out_credit(room())[0] is True
    for key in ("steps_out", "steps_out_skipped", "ceiling_cut", "merged", "operator_stopped", "handed_over", "task_parked", "review_ok"):
        counts, why = ladder.steps_out_credit(room(**{key: {"at": 1} if key == "operator_stopped" else True}))
        assert counts is False and why, key
    assert ladder.steps_out_credit(room(), infra="its lane is dead") == (False, "its lane is dead"), "an infra end is no failure of the lane"
    counts, why = ladder.steps_out_credit(room(), task_done=True)
    assert counts is False and "over" in why, "a task that merged through another room (or sits in done/) is no failure"


# ------------------------------------------------------------------------------------------------------ the credit

def test_a_room_out_of_steps_on_code_fails_code_and_the_ladder_says_strong_without_switching_it(rig):
    H, L, store = rig
    store["rows"]["r1"] = room()
    H.credit_out_of_steps("r1", store["rows"]["r1"])
    got = store["rows"]["r1"]
    assert got["model_failures"] == {"code": 1} and got["model_attributed"] == 1
    assert got["ladder_state"]["rung"] == "strong" and got["ladder_state"]["lane"] == "strong"
    assert got["steps_out"]["lane"] == "code" and store["switches"] == [], "the room is stopped: nothing is switched"
    assert store["ended"] == []


def test_the_credit_is_made_once(rig):
    H, L, store = rig
    store["rows"]["r1"] = room()
    H.credit_out_of_steps("r1", store["rows"]["r1"])
    first = json.dumps(store["rows"]["r1"], sort_keys=True)
    H.credit_out_of_steps("r1", store["rows"]["r1"])
    assert json.dumps(store["rows"]["r1"], sort_keys=True) == first


def test_a_whole_task_that_ran_out_of_steps_on_strong_is_split_and_a_stage_goes_on_to_its_one_money_attempt(rig):
    H, L, store = rig
    store["model"]["w"] = "strong"
    store["rows"]["w"] = room(WHOLE)
    H.credit_out_of_steps("w", store["rows"]["w"])
    assert store["rows"]["w"]["ladder_state"]["rung"] == "split" and store["ended"] == [("w", "split")]
    assert [c[0] for c in store["calls"]] == ["stop", "commit", "release"], "the ladder ends through the same stop, commit and release as a calls-ceiling cut"
    assert store["rows"]["w"]["steps_out"]["lane"] == "strong"
    store["model"]["s"] = "strong"
    store["rows"]["s"] = room(STAGE)
    H.credit_out_of_steps("s", store["rows"]["s"])
    assert store["rows"]["s"]["ladder_state"]["rung"] == "last-chance" and store["rows"]["s"]["model_failures"] == {"strong": 1}


@pytest.mark.parametrize("extra", [{"operator_stopped": {"at": 1, "why": "stopped"}}, {"merged": True}, {"review_ok": True}, {"handed_over": "heir"}])
def test_a_room_that_ended_otherwise_credits_nothing(rig, extra):
    H, L, store = rig
    store["rows"]["r1"] = room(**extra)
    before = json.dumps(store["rows"]["r1"], sort_keys=True)
    H.credit_out_of_steps("r1", store["rows"]["r1"])
    assert json.dumps(store["rows"]["r1"], sort_keys=True) == before


def test_a_task_that_merged_through_another_room_credits_nothing(rig):
    H, L, store = rig
    store["others"] = [{"_cid": "r2", "task": WHOLE, "project": "demo", "merged": True, "created": "2026-10-21T01:00:00Z"}]
    store["rows"]["r1"] = room()
    H.credit_out_of_steps("r1", store["rows"]["r1"])
    assert "steps_out" not in store["rows"]["r1"] and "model_failures" not in store["rows"]["r1"]


def test_a_merge_of_an_earlier_life_of_a_reopened_task_is_not_this_rooms_task_being_over(rig):
    H, L, store = rig
    store["others"] = [{"_cid": "old", "task": WHOLE, "project": "demo", "merged": True, "created": "2026-10-01T01:00:00Z"}]         # before this attempt chain began
    store["rows"]["r1"] = room()
    H.credit_out_of_steps("r1", store["rows"]["r1"])
    assert store["rows"]["r1"]["model_failures"] == {"code": 1} and store["rows"]["r1"]["steps_out"], "a re-opened task climbs again"


def _infra_events():
    return [{"kind": "ConversationErrorEvent", "code": "LLMServiceUnavailableError", "detail": "503 Service Unavailable"} for _ in range(4)] + \
           [{"kind": "ConversationErrorEvent", "code": "MaxIterationsReached", "detail": "Agent reached maximum iterations limit (300)."}]


@pytest.mark.parametrize("why, setup", [
    ("dead", lambda s: s["guard"].update(dead_lanes=["code"])),
    ("dead, with a link suffix", lambda s: s["guard"].update(dead_lanes=["code-fb2"])),
    ("held by the audit", lambda s: s["audit"].update(held={"r1": {"lane": "code"}})),
    ("mostly LLM errors", lambda s: s["room_events"].extend(_infra_events())),
])
def test_a_room_that_hit_the_step_limit_because_its_lane_was_dark_is_no_failure_of_the_lane(rig, why, setup):
    H, L, store = rig
    setup(store)
    store["rows"]["r1"] = room()
    H.credit_out_of_steps("r1", store["rows"]["r1"])
    got = store["rows"]["r1"]
    assert "steps_out" not in got and "model_failures" not in got and "ladder_state" not in got, why
    assert got["steps_out_skipped"]["lane"] == "code" and got["steps_out_skipped"]["why"], why
    H.credit_out_of_steps("r1", got)
    assert store["rows"]["r1"] == got, "judged once"


def test_a_dark_lane_never_walks_a_stage_to_the_money_rung(rig):
    H, L, store = rig
    store["guard"].update(dead_lanes=["strong"])
    store["model"]["s"], store["rows"]["s"] = "strong", room(STAGE)
    H.credit_out_of_steps("s", store["rows"]["s"])
    assert "ladder_state" not in store["rows"]["s"] and store["switches"] == [] and store["ended"] == []


def test_a_live_lane_with_a_few_errors_among_ordinary_tool_errors_still_counts(rig):
    H, L, store = rig
    store["guard"].update(dead_lanes=["plan"])                                       # another lane
    store["room_events"].extend(_infra_events()[:2] + [{"kind": "AgentErrorEvent", "error": "Tool 'x' not found", "tool_name": "x"} for _ in range(6)])
    store["rows"]["r1"] = room()
    H.credit_out_of_steps("r1", store["rows"]["r1"])
    assert store["rows"]["r1"]["steps_out"]["lane"] == "code"


def test_a_pass_that_could_not_stop_the_room_does_not_stamp_it_and_asks_again(rig):
    H, L, store = rig
    store["model"]["w"], store["rows"]["w"], store["stopped"] = "strong", room(WHOLE), False
    H.credit_out_of_steps("w", store["rows"]["w"])
    assert "steps_out" not in store["rows"]["w"] and store["calls"] == [("stop", "w")], "the ladder is recorded, nothing is released, nothing is stamped"
    store["stopped"] = True
    H.credit_out_of_steps("w", store["rows"]["w"])
    assert store["rows"]["w"]["steps_out"]["lane"] == "strong" and [c[0] for c in store["calls"]] == ["stop", "stop", "commit", "release"]


# ------------------------------------------------------------------------------------------------------ where it is read

def test_the_watch_credits_a_room_at_the_wall_even_when_there_is_nothing_to_hand_over(rig):
    H, L, store = rig
    store["rows"]["r1"] = room()
    assert H.maybe_auto_handover("k", "r1", None, None, "error") is None        # 200 events: far under the hand-over threshold
    assert store["rows"]["r1"]["steps_out"] and store["rows"]["r1"]["model_failures"] == {"code": 1}


def test_an_error_that_is_not_the_step_limit_credits_nothing(rig):
    H, L, store = rig
    store["wall"] = False                                      # a restart, a timeout, a gateway fault: infra, not the room's steps
    store["rows"]["r1"] = room()
    H.maybe_auto_handover("k", "r1", None, None, "error")
    assert "steps_out" not in store["rows"]["r1"] and "model_failures" not in store["rows"]["r1"]


def test_a_room_that_is_not_in_error_credits_nothing(rig):
    H, L, store = rig
    store["rows"]["r1"] = room()
    H.maybe_auto_handover("k", "r1", None, None, "finished")
    assert "steps_out" not in store["rows"]["r1"]


# ------------------------------------------------------------------------------------------------------ what the next room reads

def _rows(**extra):
    out = dict(room(), _cid="aaaa1111-x", project="demo", model_ladder={"own": "code", "lanes": ["code", "strong"]}, model_failures={"code": 1},
               model_attributed=1, ladder_state={"rung": "strong", "lane": "strong", "why": "x", "rejections": 1, "at": 5.0},
               steps_out={"at": 5.0, "why": "x", "lane": "code"})
    out.update(extra)
    return [out]


def test_a_new_room_after_an_out_of_steps_one_starts_on_the_rung_above_its_lane():
    rows = _rows()
    prior = parked.newest_rejected(rows, "demo", WHOLE)
    assert prior is not None and attempts.cut_short(prior) and attempts.worked(prior)
    reached = ladder.reached_lane(prior, {"code", "strong"})
    assert reached == "strong"
    assert ladder.start_lane("code", reached, prior)[0] == "strong"


def test_an_approval_after_the_room_resets_it_and_a_room_that_ended_otherwise_is_not_a_failure():
    rows = _rows() + [dict(room(), _cid="bbbb2222-x", project="demo", created="2026-10-21T02:00:00Z", review_verdict="ok",
                           review_rounds_history=[{"verdict": "ok", "at": 1792600000}])]
    assert parked.newest_rejected(rows, "demo", WHOLE) is None
    assert parked.newest_rejected([dict(r, steps_out=None) for r in _rows()], "demo", WHOLE) is None


def test_the_ladder_end_of_a_whole_task_that_ran_out_of_steps_on_strong_is_read_as_split():
    rows = _rows(model_ladder={"own": "strong", "lanes": ["strong"]}, model_failures={"strong": 1},
                 ladder_state={"rung": "split", "lane": "", "why": "every rung rejected the task", "rejections": 1, "at": 5.0})
    assert parked.ladder_end(rows, "demo", WHOLE)[0] == "split"
