"""An heir decides on its OWN rejections (rig-review-2026-10-18-an-heir-inherits-a-changes-verdict-it-never-earned, item 2).

pie-js-32-s2, 2026-10-18: the task had one real rejection. Its heir was CARRIED the predecessor's ladder (`model_ladder`, `model_failures`,
`model_attributed`, `ladder_state`), so the heir's first decision counted a rejection it never received, the last-chance rung was spent on it
and a calls-ceiling cut then parked the stage. Now the ladder is not carried: `_hand_over` writes it into the heir as `ladder_history`, the
heir's own ladder starts empty on the heir's own lane, and the history is read only where a lane or a model that already failed the task must
not be taken again.
"""
import json

import conftest
import pytest

import rigcore.common.attempts as attempts
import rigcore.common.ladder as ladder

STAGE = "pf-03-s2-the-step-s1-a-part"          # a stage of a stage: its ladder ends with the owner (a stage is cut once more, 2026-10-24)
WHOLE = "pf-03-the-whole-task"
TIERS = [{"alias": "code"}, {"alias": "strong"}, {"alias": "last-chance", "costs": True}]
LADDER_KEYS = ("model_ladder", "model_failures", "model_attributed", "ladder_state", "model_failed_families")


@pytest.fixture
def rig(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.handover as H
    import rigcore.lanes as L
    store = {"rows": {}, "model": {}, "switches": [], "served": {}}
    monkeypatch.setattr(L._records, "recall_goal", lambda cid: json.loads(json.dumps(store["rows"].get(cid, {}))))
    monkeypatch.setattr(L._records, "save_goal", lambda cid, row: store["rows"].__setitem__(cid, json.loads(json.dumps(row))))
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: store["model"].get(cid, "code"))
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda *a, **k: TIERS)
    monkeypatch.setattr(L._gateway, "lane_served", lambda *a, **k: dict(store["served"]))
    monkeypatch.setattr(L, "budget_state", lambda: [("last-chance", "m", 0.2, 1.0)])

    def switch(cid, name, tries=2, rung=""):
        store["switches"].append((cid, name))
        store["model"][cid] = name
        return True
    monkeypatch.setattr(L, "switch_and_verify", switch)

    # the real `_hand_over`, on a task with no branch (no worktree to move), with the canvas and the git side stubbed
    monkeypatch.setattr(H._basered, "is_base_red", lambda *a, **k: False)
    monkeypatch.setattr(H._parked, "should_park", lambda *a, **k: None)
    monkeypatch.setattr(H._git, "release_claims", lambda *a, **k: None)
    monkeypatch.setattr(H._git, "git_commit_task", lambda *a, **k: None)
    monkeypatch.setattr(H._records, "save_trajectory", lambda *a, **k: None)
    monkeypatch.setattr(H, "_stop_and_pause", lambda *a, **k: None)
    monkeypatch.setattr(H, "_canvas_knows", lambda *a, **k: True)
    monkeypatch.setattr(H._canvas, "oh_get", lambda *a, **k: {"tags": {}})
    monkeypatch.setattr(H._dispatch, "task_of_room", lambda cid, row: str(row.get("task") or ""))
    monkeypatch.setattr(H._dispatch, "key_state", lambda conv: "shared")

    def hand(pred, heir, lane, **extra):
        """The heir of `pred`, made by the real `_hand_over` the way both callers make it (carry = CARRY_KEYS of the record)."""
        row = json.loads(json.dumps(store["rows"][pred]))
        monkeypatch.setattr(H._dispatch, "start_conversation",
                            lambda *a, **k: store["rows"].__setitem__(heir, {"created": "2026-10-17T23:43:42Z"}) or {"id": heir})
        carry = {k: row[k] for k in H.CARRY_KEYS if k in row}
        carry.update(extra)
        assert H._hand_over("", pred, None, None, row, ["demo"], "", "go", "%s", carry=carry, heir_lane=lane) == heir
        store["model"][heir] = lane
        return store["rows"][heir]
    store["hand"] = hand
    return L, store


def task_row(task=STAGE, **extra):
    return dict({"task": task, "branch": "task/x", "projects": ["demo"], "created": "2026-10-17T20:00:00Z", "rounds_split": 1}, **extra)


# ------------------------------------------------------------------------------------------------------ the record shape

def test_the_ladder_is_not_carried_and_the_predecessors_is_kept_as_history(rig):
    import rigcore.handover as H
    for key in LADDER_KEYS:
        assert key not in H.CARRY_KEYS, key
    L, store = rig
    store["rows"]["pred"] = task_row()
    assert L.rotate_worker("pred", store["rows"]["pred"], 0) == ("switched", "strong")
    heir = store["hand"]("pred", "heir", "strong", auto_fix_rounds=1)
    assert not [k for k in LADDER_KEYS if k in heir], "an heir starts with a ladder of its own: empty"
    history = heir["ladder_history"]
    assert history["model_failures"] == {"code": 1} and history["model_attributed"] == 1 and history["from"] == "pred"
    assert history["ladder_state"]["rung"] == "strong" and history["model_ladder"]["own"] == "code"
    assert heir["inherit_of"] == "pred" and heir["auto_fix_rounds"] == 1, "the fix-round budget is still carried"


def test_history_is_summed_along_a_chain_and_the_credited_rounds_are_a_running_total():
    pred = {"model_failures": {"code": 1}, "model_attributed": 1, "model_ladder": {"own": "code"}, "model_failed_families": ["a"]}
    heir = {"inherit_of": "p", "ladder_history": ladder.fold_history(pred, "pred0000x"),
            "model_failures": {"strong": 1}, "model_attributed": 2, "model_failed_families": ["b"]}
    folded = ladder.fold_history(heir, "heir0000x")
    assert folded["model_failures"] == {"code": 1, "strong": 1} and folded["model_attributed"] == 2
    assert folded["model_failed_families"] == ["a", "b"] and folded["from"] == "heir0000"
    assert folded["model_ladder"] == {"own": "code"}, "an heir that never decided has no ladder of its own: the newest known stands"
    assert ladder.task_view({"task": "t"}) == {"task": "t"}, "a room with no history is read as it is"


def test_a_record_made_before_the_split_reads_its_carried_ladder_as_history():
    carried = {"inherit_of": "pred", "model_ladder": {"own": "code", "lanes": ["code", "strong"]}, "model_failures": {"code": 1},
               "model_attributed": 1, "ladder_state": {"rung": "strong", "lane": "strong", "why": "x", "rejections": 1, "at": 5.0}}
    own, history = ladder.split_record(carried)
    assert own == {} and history["model_failures"] == {"code": 1}
    assert ladder.state_of(dict(carried, task="t"))["rung"] == "strong", "the task still stands where it stood"
    plain = dict(carried, inherit_of="")
    assert ladder.split_record(plain)[1] == {} and ladder.split_record(plain)[0]["model_failures"] == {"code": 1}, "a room nobody inherited from owns its ladder"


# ------------------------------------------------------------------------------------------------------ the decisions

def test_pie_js_32_s2_one_real_rejection_then_two_ceiling_cuts_walks_the_ladder_on_the_rooms_own_counts(rig):
    """725be743 rejected once on code; its heir ad90de1a ran on strong; the calls ceiling cut it; the next heir ran on last-chance."""
    L, store = rig
    store["rows"]["pred"] = task_row()
    assert L.rotate_worker("pred", store["rows"]["pred"], 0) == ("switched", "strong")             # the one real rejection
    heir = store["hand"]("pred", "heir1", "strong", auto_fix_rounds=1)
    # the heir's calls-ceiling cut: the ladder moves one rung, recorded for the next room (`record_only`)
    assert L.rotate_worker("heir1", heir, 1, record_only=True) == ("stay", "strong")
    row = store["rows"]["heir1"]
    assert row["ladder_state"]["rung"] == "last-chance" and row["ladder_state"]["rejections"] == 1, "one rejection of its own, not three"
    assert row["model_failures"] == {"strong": 1} and row["ladder_history"]["model_failures"] == {"code": 1}
    assert ladder.task_view(row)["model_failures"] == {"code": 1, "strong": 1}, "the task's view adds them up; the heir's decision does not"
    # the next heir runs on the money rung; ceiling-cut heirs carry `repeat_escalations` (one more failed attempt)
    heir2 = store["hand"]("heir1", "heir2", "last-chance", auto_fix_rounds=1, repeat_escalations=1)
    assert heir2["ladder_history"]["model_failures"] == {"code": 1, "strong": 1} and "model_failures" not in heir2
    assert L.rotate_worker("heir2", heir2, 1, record_only=True) == ("park", "")                  # a stage's one money attempt cut: legit
    parked = store["rows"]["heir2"]
    assert parked["ladder_state"]["rejections"] == 1 and parked["model_failures"] == {"last-chance": 1}


def test_an_heir_with_the_predecessors_failures_is_not_parked_nor_jumped_a_rung_on_its_first_own_rejection(rig):
    L, store = rig
    # the predecessor failed on code; the heir stayed on code (a clean round with no switch): its first own rejection is the second rejection
    # of the task, and the next rung is `strong` - the last-chance rung is the one after it, not this one
    store["rows"]["pred"] = task_row()
    L.rotate_worker("pred", store["rows"]["pred"], 0)
    store["model"]["pred"] = "code"
    heir = store["hand"]("pred", "heir", "code", auto_fix_rounds=1)
    assert L.rotate_worker("heir", heir, 1) == ("switched", "strong")
    row = store["rows"]["heir"]
    assert row["ladder_state"]["rejections"] == 1 and row["model_failures"] == {"code": 1}
    assert row["ladder_history"]["model_failures"] == {"code": 1}
    # ... and the second own rejection (on strong) is the third of the task: now the money rung
    assert L.rotate_worker("heir", store["rows"]["heir"], 2) == ("switched", "last-chance")
    assert store["rows"]["heir"]["model_failures"] == {"code": 1, "strong": 1}


def test_a_lane_that_failed_the_task_before_the_heir_is_still_never_taken_again(rig):
    L, store = rig
    row = task_row(inherit_of="pred", ladder_history={"model_failures": {"strong": 1}, "model_attributed": 1, "from": "pred"})
    store["rows"]["heir"] = row
    store["model"]["heir"] = "code"
    # the heir's own first rejection on code: strong is next by the rung, but the predecessor's strong attempt already failed it
    assert L.rotate_worker("heir", row, 1) == ("switched", "last-chance")


def test_the_model_the_predecessor_failed_on_is_still_skipped_by_the_ladders_same_model_rule(rig):
    L, store = rig
    store["served"] = {"code": "famA", "strong": "famB", "last-chance": "famA"}
    history = {"model_failures": {"code": 1}, "model_attributed": 1, "model_failed_families": ["famA"], "from": "pred"}
    row = task_row(inherit_of="pred", ladder_history=history)
    store["rows"]["heir"], store["model"]["heir"] = row, "strong"
    # the heir (on strong, famB) is rejected: the money rung is served by famA, which already failed this stage - no escalation, so it is parked
    status, lane = L.rotate_worker("heir", json.loads(json.dumps(row)), 1)
    assert (status, lane) == ("park", "")
    why = store["rows"]["heir"]["ladder_state"]["why"]
    assert "not taken" in why and "last-chance" in why
    assert store["rows"]["heir"]["model_ladder"]["skipped_same_model"] == ["last-chance"]
    # the same heir whose predecessor failed on another model takes the rung
    store["rows"]["heir2"], store["model"]["heir2"] = task_row(inherit_of="pred", ladder_history=dict(history, model_failed_families=["famC"])), "strong"
    assert L.rotate_worker("heir2", store["rows"]["heir2"], 1) == ("switched", "last-chance")


def test_the_family_a_room_failed_on_is_recorded_so_its_heir_can_skip_it(rig):
    L, store = rig
    store["served"] = {"code": "famA", "strong": "famB"}
    store["rows"]["pred"] = task_row()
    L.rotate_worker("pred", store["rows"]["pred"], 0)
    assert store["rows"]["pred"]["model_failed_families"] == ["famA"]
    assert store["hand"]("pred", "heir", "strong")["ladder_history"]["model_failed_families"] == ["famA"]


def test_a_non_heirs_ladder_is_decided_exactly_as_before(rig):
    L, store = rig
    store["rows"]["room"] = task_row(WHOLE)
    store["model"]["room"] = "code"
    assert L.rotate_worker("room", store["rows"]["room"], 0) == ("switched", "strong")
    assert L.rotate_worker("room", store["rows"]["room"], 1) == ("split", "")
    row = store["rows"]["room"]
    assert row["model_failures"] == {"code": 1, "strong": 1} and "ladder_history" not in row


def test_an_heir_made_before_the_split_is_decided_on_its_own_rejections_and_gets_its_history_written(rig):
    L, store = rig
    old = task_row(inherit_of="pred", model_ladder={"own": "code", "lanes": ["code", "strong", "last-chance"]}, model_failures={"code": 1},
                   model_attributed=1, ladder_state={"rung": "strong", "lane": "strong", "why": "1 counted rejection(s)", "rejections": 1, "at": 5.0})
    store["rows"]["heir"], store["model"]["heir"] = old, "strong"
    assert L.rotate_worker("heir", json.loads(json.dumps(old)), 1) == ("switched", "last-chance")
    row = store["rows"]["heir"]
    assert row["model_failures"] == {"strong": 1} and row["ladder_history"]["model_failures"] == {"code": 1}
    assert row["ladder_state"]["rejections"] == 1 and row["ladder_history"]["model_attributed"] == 1


# ------------------------------------------------------------------------------------------------------ what reads the task

def test_the_next_room_of_a_task_starts_on_the_rung_the_chain_reached_not_the_heirs_empty_ladder():
    heir = {"_cid": "heir0000x", "task": "t1", "inherit_of": "pred",
            "ladder_history": {"model_failures": {"code": 1, "strong": 1}, "model_attributed": 2,
                               "model_ladder": {"own": "code", "lanes": ["code", "strong"]}, "from": "pred"}}
    assert ladder.reached_lane(heir, {"code", "strong"}) == ladder.RUNG_SPLIT
    assert ladder.start_lane("code", ladder.RUNG_SPLIT, heir)[0] == "strong"
    once = dict(heir, ladder_history=dict(heir["ladder_history"], model_failures={"code": 1}, model_attributed=1))
    assert ladder.reached_lane(once, {"code", "strong"}) == "strong"


def test_the_panel_shows_the_history_apart_from_the_heirs_own_state():
    import rigcore.panel.taskpage as tp
    room = {"room_id": "r1", "cid": "aaaa1111", "task": STAGE, "status": "running", "queue": "strong"}
    heir = {"inherit_of": "pred", "ladder_history": {"model_failures": {"code": 1}, "model_attributed": 1, "from": "pred0000",
                                                     "ladder_state": {"rung": "strong", "lane": "strong", "why": "w", "rejections": 1}}}
    shown = tp.attempt_of(room, heir, True)["ladder"]
    assert shown["rung"] == "strong" and shown["history"] == {"failures": {"code": 1}, "from": "pred0000"}
    assert "history" not in tp.attempt_of(room, {}, True)["ladder"]


def test_the_attempts_decision_counts_an_heirs_own_ladder_and_never_the_carried_one():
    heir = {"inherit_of": "pred", "created": "2026-10-02T00:00:00Z", "ladder_history": {"model_failures": {"code": 1}, "model_attributed": 1, "from": "p"}}
    assert attempts.lanes_run(heir) == [], "nothing of its own yet"
    own = dict(heir, model_ladder={"own": "strong", "lanes": ["strong"]}, model_failures={"strong": 1})
    assert attempts.lanes_run(own) == ["strong"], "its own ladder counts, the predecessor's code does not"


def _heir_on_a_branch(rig, monkeypatch, lane, hold):
    """The real `_hand_over` of a task WITH a branch (the heir's lane is switched only once its tree stands on the branch), the git side stubbed."""
    import rigcore.handover as H
    L, store = rig
    store["rows"]["pred"] = task_row()
    asked = []
    monkeypatch.setattr(L, "paid_switch_hold", lambda cid, name, rows=None: asked.append((cid, name)) or hold)
    monkeypatch.setattr(H._git, "task_home", lambda cid: "/home/heir")
    monkeypatch.setattr(H._canvas, "oh_post", lambda *a, **k: {"stdout": "task/x"})
    monkeypatch.setattr(H, "_resume_quietly", lambda *a, **k: None)
    monkeypatch.setattr(H._dispatch, "start_conversation",
                        lambda *a, **k: store["rows"].__setitem__("heir", {"created": "2026-10-17T23:43:42Z"}) or {"id": "heir"})
    row = json.loads(json.dumps(store["rows"]["pred"]))
    assert H._hand_over("", "pred", None, None, row, ["demo"], "task/x", "go", "%s", carry={}, heir_lane=lane) == "heir"
    return asked, store


def test_an_heir_is_not_moved_onto_a_paid_rung_the_run_budget_holds(rig, monkeypatch):
    """4c: the heir's own `heir_lane` (not the record's next lane) is judged by `lanes.paid_switch_hold`; held, the heir stays on its starting lane."""
    asked, store = _heir_on_a_branch(rig, monkeypatch, "last-chance", "run budget of $3.00 reached")
    assert asked == [("heir", "last-chance")]
    assert store["switches"] == []


def test_an_heir_is_moved_onto_a_lane_nothing_holds(rig, monkeypatch):
    asked, store = _heir_on_a_branch(rig, monkeypatch, "strong", "")
    assert asked == [("heir", "strong")]
    assert store["switches"] == [("heir", "strong")]


@pytest.mark.parametrize("budget_on,switched", [(True, []), (False, [("heir", "last-chance")])])
def test_a_failed_last_chance_note_holds_the_heirs_switch_only_with_a_budget(rig, monkeypatch, budget_on, switched):
    """Round 5 (9): the heir's move onto the shared last-chance key is noted on its record before the switch - with a run budget. A note that cannot be
    written (the record's write fails) holds the switch then (money not provably counted); with no budget nothing is noted and the switch goes as before (I10)."""
    import rigcore.handover as H
    L, store = rig
    monkeypatch.setattr(H._admission, "budget_configured", lambda: budget_on)
    kept = L._records.save_goal

    def save(cid, row):
        if cid == "heir" and row.get("model_switches"):
            raise OSError("the record cannot be written")
        return kept(cid, row)
    monkeypatch.setattr(L._records, "save_goal", save)
    _asked, store = _heir_on_a_branch(rig, monkeypatch, "last-chance", "")
    assert store["switches"] == switched
    assert not store["rows"]["heir"].get("model_switches")                       # I10: no entry written; with a budget the write failed
