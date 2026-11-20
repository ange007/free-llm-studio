"""rig-dispatch-2026-10-23-a-room-past-the-action-count-merged-rooms-need-hands-its-stage-back.

A task room that has taken more actions than the 90th percentile of the actions merged rooms of the last 14 days needed (heir-assisted rooms left out, within a floor and the step
limit), and has no green run of its head, is ended with a reason the panel shows, and its stage goes to the re-split; a room with a green run is left to finish. The number is read from
the goal records (`actions`, stamped by `nudge_budget`), never written into a reader. Everything past the data is the real code; only the canvas, the gateway and the goal store are stubbed."""
import json
import sys
import time

import pytest

import conftest

import rigcore.common.actionbudget as A
import rigcore.common.budgets as budgets
import rigcore.common.config as config


@pytest.fixture(autouse=True)
def _two_cuts():
    """These tests hold the re-split of a stage: the depth bound of two cuts (`lifecycle.cut_depth_max` = 2). The default is one cut since 2026-11-20
    (tests/test_split_rules_2026_11_20.py)."""
    conftest.pin_setting("lifecycle.cut_depth_max", 2)

NOW = 1_800_000_000.0


def stamp(days_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(NOW - days_ago * 86400)) + ".123456Z"


# the merged rooms of the room-steps window 2026-10-18..23 (docs/research/2026-10-23-room-productivity.md): the actions of the 13, two merged through an heir
OWNERS_WINDOW = [23, 35, 38, 40, 78, 82, 84, 101, 135, 159, 292, 341, 495]


def merged(actions, days_ago=1, **extra):
    return dict({"merged": True, "actions": actions, "created": stamp(days_ago)}, **extra)


# ------------------------------------------------------------------------------------------------------------- pure rules
def test_the_rank_is_the_nearest_rank_the_owner_named():
    assert A.nearest_rank([23, 35, 38, 40, 78, 82, 84, 101, 135, 159, 495], 90) == 159, "eleven rooms: the tenth is the 90th percentile"
    assert A.nearest_rank(OWNERS_WINDOW, 90) == 341, "thirteen rooms with the heir-assisted ones: about 300, which is why they are left out"
    assert A.nearest_rank([], 90) == 0 and A.nearest_rank([7], 90) == 7 and A.nearest_rank([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90) == 9


def test_the_budget_is_the_rank_within_the_floor_and_the_step_limit_and_the_step_limit_while_the_data_is_thin():
    data = [23, 35, 38, 40, 78, 82, 84, 101, 135, 159, 495]
    assert A.budget(data, 90, 100, 300, 8) == 159
    assert A.budget([10] * 9, 90, 100, 300, 8) == 100, "a few quick merges never cut below the floor"
    assert A.budget([500] * 9, 90, 100, 300, 8) == 300, "never above the step limit"
    assert A.budget([500] * 9, 90, 400, 300, 8) == 300, "a step limit below the floor is the owner's choice"
    assert A.budget(data[:7], 90, 100, 300, 8) == 300 and A.budget([], 90, 100, 300, 8) == 300, "too few merged rooms say nothing"
    assert A.budget([0] * 20, 90, 100, 300, 8) == 300, "rooms never counted say nothing"


def test_only_a_budget_below_the_step_limit_cuts_and_only_at_or_past_it():
    assert A.over(159, 159, 300) and A.over(200, 159, 300) and not A.over(158, 159, 300)
    assert not A.over(299, 300, 300) and not A.over(900, 300, 300), "at the step limit the canvas ends the room, as it always did"


def test_the_samples_are_merged_rooms_of_the_window_that_one_room_finished():
    goals = {"a": merged(40), "b": merged(50, days_ago=13), "old": merged(60, days_ago=15),
             "heir": merged(70, inherit_of="pred"), "pred": merged(80), "r": merged(90, review_of="a"),
             "open": {"actions": 99, "created": stamp(1)}, "unstamped": {"merged": True, "created": stamp(1)}, "zero": merged(0),
             "git": {"merged_git": True, "actions": 45, "created": stamp(2)}}
    assert sorted(A.samples(list(goals.items()), NOW, 14)) == [40, 45, 50], "not the heir, not its predecessor, not a reviewer, not an open or unstamped room, not a room older than 14 days"


def test_the_knobs_are_registered_settings_and_the_ceiling_is_the_step_limit():
    assert (config.ACTION_BUDGET_PERCENT, config.ACTION_BUDGET_FLOOR, config.ACTION_BUDGET_MIN_ROOMS, config.ACTION_BUDGET_DAYS) == (90, 100, 8, 14)
    for name in ("ACTION_BUDGET_PERCENT", "ACTION_BUDGET_FLOOR", "ACTION_BUDGET_MIN_ROOMS", "ACTION_BUDGET_DAYS"):
        assert budgets.TABLE[name][0] == "count" and getattr(budgets, name) == getattr(config, name)


# ------------------------------------------------------------------------------------------------- the stop path, end to end
@pytest.fixture
def world(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.handover as H
    store, notes = {}, []

    def recall(cid):
        return json.loads(json.dumps(store.get(cid) or {}))

    def update(cid, fn, light=False):
        row = fn(recall(cid))
        store[cid] = json.loads(json.dumps(row))
        return row
    monkeypatch.setattr(H._records, "recall_goal", recall)
    monkeypatch.setattr(H._records, "update_goal", update)
    monkeypatch.setattr(H._records, "save_goal", lambda cid, row: store.__setitem__(cid, json.loads(json.dumps(row))))
    monkeypatch.setattr(H._records, "iter_goals", lambda *a, **k: iter([(c, json.loads(json.dumps(r))) for c, r in store.items()]))
    monkeypatch.setattr(H._records, "save_trajectory", lambda cid, path=None: None)
    monkeypatch.setattr(H._records, "pause_and_note", lambda cid, by, why: notes.append(("pause", cid, why)))
    monkeypatch.setattr(H, "task_branch_of", lambda cid, row, projects: "task/demo-x")
    monkeypatch.setattr(H._git, "git_commit_task", lambda *a, **k: None)
    monkeypatch.setattr(H._git, "release_claims", lambda cid: notes.append(("released", cid)) or [])
    monkeypatch.setattr(H._git, "row_head", lambda cid, row: "abc1234def")
    monkeypatch.setattr(H._notify, "card_note", lambda cid, text: notes.append(("card", cid, text)))
    monkeypatch.setattr(H._config, "SNAP_DIR", str(tmp_path))
    monkeypatch.setattr(H._config, "ACTION_BUDGET_FLOOR", 50)
    monkeypatch.setattr(H.time, "sleep", lambda s: None)
    state = {"status": "paused"}
    monkeypatch.setattr(H._canvas, "oh_get", lambda path, *a, **k: {"execution_status": state["status"]})
    monkeypatch.setattr(H._common, "cached", lambda name, ttl, fn: fn())
    monkeypatch.setattr(H, "room_class", lambda cid, row: None)          # one pooled budget here; the classes: tests/test_split_rules_2026_11_20.py
    # twelve merged rooms of 40-95 actions, one heir-assisted pair of 400: the 90th rank of the twelve is 90
    for i in range(12):
        store["merged-%d" % i] = {"merged": True, "actions": 40 + 5 * i, "created": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 86400)) + "Z"}
    store["pred"] = {"merged": True, "actions": 400, "created": store["merged-0"]["created"]}
    store["heir"] = {"merged": True, "actions": 400, "inherit_of": "pred", "created": store["merged-0"]["created"]}
    return H, store, notes, state


def _room(store, cid, **extra):
    store[cid] = dict({"objective": "do it", "projects": ["demo"], "branch": "task/demo-x", "task": "demo-1", "test_green": False, "test_line": "red"}, **extra)


def test_the_budget_is_read_from_the_merged_rooms_in_the_goal_store(world):
    H, store, notes, state = world
    assert H.action_budget() == 99, "the 90th percentile (90) plus the owner's 10% margin"


def test_a_room_at_the_budget_with_no_green_run_is_ended_and_its_stage_goes_to_the_re_split(world):
    H, store, notes, state = world
    _room(store, "r1", progress_at=85)         # it edited 4 actions ago: no early cut, only the whole budget
    assert H.end_over_action_budget("r1", store["r1"], 89) is False and "ladder_state" not in store["r1"], "ten actions under the budget with progress in its last third: the room goes on"
    assert H.end_over_action_budget("r1", store["r1"], 99) is True
    ladder = store["r1"]["ladder_state"]
    assert ladder["rung"] == "split" and ladder["by"] == "actions" and ladder["told"], "the dispatcher reads this rung and cuts the task: no new room opens on the same brief"
    assert ladder["why"] == H._i18n.t("lanes.action_budget_why", steps=99, budget=99) and store["r1"]["ceiling_cut"] and store["r1"]["action_budget_cut"]["budget"] == 99
    pauses = [n for n in notes if n[0] == "pause"]
    assert pauses and pauses[0][2] == ladder["why"], "the reason the panel shows is the budget, not a handover"
    assert ("released", "r1") in notes and any(n[0] == "card" and ladder["why"] in n[2] for n in notes), "stopped, claims freed, the card says why"


def test_a_room_with_a_green_run_of_its_head_past_the_budget_is_left_to_finish(world):
    H, store, notes, state = world
    _room(store, "r1", test_green=True, test_head="abc1234def")
    assert H.end_over_action_budget("r1", store["r1"], 250) is False and "ladder_state" not in store["r1"] and notes == []
    _room(store, "r2", test_green=True, test_head="0000000aaa")
    assert H.end_over_action_budget("r2", store["r2"], 250) is True, "a green run of another head is not a green run of this one"


def test_a_stage_is_cut_once_more_and_a_stage_of_a_stage_goes_to_the_owner(world, tmp_path, monkeypatch):
    """Live 2026-10-24: 96ad2c31 (efi-a11y-combobox-label-and-focus-s2-combobox-trigger-aria) was parked for the owner at 322 actions of 258; the owner
    wants such a stage cut smaller by the rig. A stage of a stage is the bound: it goes to the owner."""
    H, store, notes, state = world
    stage, deeper = "pie-js-30-s3-a-slug", "pie-js-30-s3-a-slug-s1-a-part"
    tasks = tmp_path / "canvas" / "demo" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    for task in (stage, deeper):
        (tasks / (task + ".md")).write_text("---\nid: %s\ncheck: npx vitest run a.test.ts\n---\n# x\n" % task, encoding="utf-8")
    monkeypatch.setattr(H._config, "CANVAS_PROJECT_ROOT", str(tmp_path / "canvas"))
    monkeypatch.setattr(sys.modules["rigcore.common.parked"], "final_on", lambda: False)   # the card path (2026-11-11: after the final room)
    _room(store, "r1", task=stage)
    assert H.end_over_action_budget("r1", store["r1"], 120) is True
    assert store["r1"]["ladder_state"]["rung"] == "split" and not store["r1"].get("task_parked"), "the dispatcher cuts the stage smaller"
    assert any(n[0] == "card" and H._i18n.t("lanes.action_budget_split", why=store["r1"]["ladder_state"]["why"]) == n[2] for n in notes)
    _room(store, "r2", task=deeper)
    assert H.end_over_action_budget("r2", store["r2"], 120) is True
    assert store["r2"]["ladder_state"]["rung"] == "park" and store["r2"].get("task_parked") == "ladder"


def test_a_room_that_did_not_stop_keeps_its_claims_and_is_asked_again(world):
    H, store, notes, state = world
    _room(store, "r1")
    state["status"] = "running"
    assert H.end_over_action_budget("r1", store["r1"], 100) is False
    assert ("released", "r1") not in notes and not store["r1"]["ladder_state"].get("told")
    state["status"] = "paused"
    assert H.end_over_action_budget("r1", store["r1"], 101) is True and ("released", "r1") in notes
    assert H.end_over_action_budget("r1", store["r1"], 102) is False, "told once"


@pytest.mark.parametrize("extra", [dict(review_ok=True), dict(merge_ok=True), dict(merged=True), dict(handed_over="heir-x"), dict(fix_rounds_history=[{"verdict": "changes"}])])
def test_a_room_the_review_approved_waiting_for_a_merge_merged_or_in_a_fix_round_is_never_cut(world, extra):
    H, store, notes, state = world
    _room(store, "r1", **extra)
    assert H.end_over_action_budget("r1", store["r1"], 5000) is False and "ladder_state" not in store["r1"]


def test_with_too_few_merged_rooms_the_step_limit_stands(world):
    H, store, notes, state = world
    for cid in [c for c in store if c.startswith("merged-")][4:]:
        del store[cid]
    assert H.action_budget() == H._config.TASK_ITERATIONS
    _room(store, "r1")
    assert H.end_over_action_budget("r1", store["r1"], H._config.TASK_ITERATIONS - 1) is False


# ------------------------------------------------------------------------------------------------- the speaker: `nudge_budget`
def test_nudge_budget_stamps_the_actions_and_ends_the_room_the_handover_ends(monkeypatch):
    from rigcore.supervise import nudges
    stage, stamped, ended = {}, {}, []
    monkeypatch.setattr(nudges._records, "_stage", lambda key: stage)
    monkeypatch.setattr(nudges._records, "_set_stage", lambda key, **kw: stage.update(kw))
    monkeypatch.setattr(nudges._records, "recall_goal", lambda cid: {"task": "demo-1", "progress_at": 0})
    monkeypatch.setattr(nudges._records, "update_goal", lambda cid, fn, light=False: stamped.update(fn({})))
    monkeypatch.setattr(nudges._canvas, "conversation_details", lambda cid: {"max_iterations": 300})
    monkeypatch.setattr(nudges._handover, "end_over_action_budget", lambda cid, row, steps: ended.append(steps) or steps >= 150)
    monkeypatch.setattr(nudges._room, "inject", lambda *a, **k: True)
    monkeypatch.setattr(nudges._notify, "say", lambda *a, **k: None)
    action = {"kind": "ActionEvent", "tool_name": "terminal"}
    assert nudges.nudge_budget("room:c", "c", "chat", None, [action] * 100) is False
    assert stamped == {"actions": 100} and ended == [100]
    assert nudges.nudge_budget("room:c", "c", "chat", None, [action] * 50) is True, "ended: it said something"
    assert stamped == {"actions": 150} and ended == [100, 150]
    stamped.clear()
    nudges.nudge_budget("room:c", "c", "chat", None, [{"kind": "ActionEvent", "tool_name": "finish"}] * 5)
    assert stamped == {}, "finish calls are not actions"
    nudges.nudge_budget("room:r", "r", "chat", None, [action] * 400, role=nudges.ROLE_REVIEWER)
    assert "actions" not in stamped and ended == [100, 150], "a reviewer has its own budget"


def test_the_budget_carries_the_owners_ten_percent_margin_over_the_rank():
    import rigcore.common.actionbudget as ab
    values = list(range(10, 210, 10))          # 20 merged rooms: 10 .. 200 actions; p90 = 180
    assert ab.budget(values, 90, 100, 300, 8) == 180
    assert ab.budget(values, 90, 100, 300, 8, margin=10) == 198      # p90 + 10% (the owner, 2026-10-24)
    assert ab.budget(values, 90, 100, 190, 8, margin=10) == 190      # still never past the ceiling
