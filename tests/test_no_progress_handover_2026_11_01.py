"""rig-bridge-2026-11-01-a-room-without-progress-is-handed-over-at-half-its-budget.

Measured 2026-11-01 (docs/research/2026-11-01-calls-per-merge.md): 35 rooms were cut by the action budget only after a median 262 actions against a budget of 240, and 5 of
those tasks merged later. The same cut now falls at ACTION_BUDGET_NO_PROGRESS_PERCENT (60) of the budget when the room made no progress - an edit that changed the tree's diff, or a green
run - in the last ACTION_BUDGET_PROGRESS_WINDOW_PERCENT (a third) of its actions; a room that made progress there keeps going to the whole budget. Same ending, same note."""
import json
import time

import pytest

import conftest

import rigcore.common.actionbudget as A
import rigcore.common.budgets as budgets
import rigcore.common.config as config


def test_the_two_shares_are_registered_settings_next_to_the_action_budget():
    assert (config.ACTION_BUDGET_NO_PROGRESS_PERCENT, config.ACTION_BUDGET_PROGRESS_WINDOW_PERCENT) == (60, 33)
    for name in ("ACTION_BUDGET_NO_PROGRESS_PERCENT", "ACTION_BUDGET_PROGRESS_WINDOW_PERCENT"):
        assert budgets.TABLE[name][0] == "count" and getattr(budgets, name) == getattr(config, name)


def test_stalled_is_the_rule_of_the_cut_earlier_and_only_for_a_room_without_progress_in_its_window():
    # budget 100 of a ceiling 300: 60 % is the 60th action; the window is a third of the actions taken
    assert not A.stalled(59, 100, 300, 0, 60, 33), "before 60 % of the budget nothing is decided"
    assert A.stalled(60, 100, 300, 0, 60, 33), "no progress ever"
    assert A.stalled(60, 100, 300, 40, 60, 33), "last progress 20 actions ago = a third of 60"
    assert not A.stalled(60, 100, 300, 41, 60, 33), "progress inside the last third"
    assert not A.stalled(90, 300, 300, 0, 60, 33), "a budget at the step limit cuts nothing: the canvas ends the room"


# ---------------------------------------------------------------------------------------------------------- the cut, end to end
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
    monkeypatch.setattr(H._git, "commit_before_mark", lambda *a, **k: None)
    monkeypatch.setattr(H._git, "release_claims", lambda cid: notes.append(("released", cid)) or [])
    monkeypatch.setattr(H._git, "row_head", lambda cid, row: "abc1234def")
    monkeypatch.setattr(H._notify, "card_note", lambda cid, text: notes.append(("card", cid, text)))
    monkeypatch.setattr(H._config, "SNAP_DIR", str(tmp_path))
    monkeypatch.setattr(H._config, "ACTION_BUDGET_FLOOR", 50)
    monkeypatch.setattr(H.time, "sleep", lambda s: None)
    monkeypatch.setattr(H._canvas, "oh_get", lambda path, *a, **k: {"execution_status": "paused"})
    monkeypatch.setattr(H._common, "cached", lambda name, ttl, fn: fn())
    created = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 86400)) + "Z"
    for i in range(12):                                          # twelve merged rooms of 40-95 actions: the budget is 99
        store["merged-%d" % i] = {"merged": True, "actions": 40 + 5 * i, "created": created}
    return H, store, notes


def _room(store, cid, **extra):
    store[cid] = dict({"objective": "do it", "projects": ["demo"], "branch": "task/demo-x", "task": "demo-1", "test_green": False, "test_line": "red"}, **extra)


def test_a_room_with_no_progress_in_its_last_third_is_handed_over_at_60_percent_of_the_budget(world, monkeypatch):
    H, store, notes = world
    monkeypatch.setattr(H, "switch_attempt", lambda *a: H.SWITCH_NONE)     # 2026-11-20: nothing to switch to - a switch that did not take holds the cut
    assert H.action_budget() == 99
    _room(store, "r1")
    assert H.end_over_action_budget("r1", store["r1"], 59) is False and "ladder_state" not in store["r1"]
    assert H.end_over_action_budget("r1", store["r1"], 60) is True
    ladder = store["r1"]["ladder_state"]
    assert ladder["rung"] == "split" and ladder["by"] == "actions" and ladder["told"] and store["r1"]["ceiling_cut"], "the existing ending"
    assert ladder["why"] == H._i18n.t("lanes.action_budget_stalled_why", steps=60, budget=99, window=33) and store["r1"]["action_budget_cut"]["stalled"] is True
    assert ("released", "r1") in notes and any(n[0] == "card" and H._i18n.t("lanes.action_budget_split", why=ladder["why"]) == n[2] for n in notes), "the existing note"


def test_a_room_that_made_progress_in_the_last_third_keeps_going_to_the_whole_budget(world):
    H, store, notes = world
    _room(store, "r1", progress_at=50)                           # 10 actions ago, the window at 60 actions is 20
    assert H.end_over_action_budget("r1", store["r1"], 60) is False and "ladder_state" not in store["r1"] and notes == []
    _room(store, "r2", progress_at=80)
    assert H.end_over_action_budget("r2", store["r2"], 98) is False
    assert H.end_over_action_budget("r2", store["r2"], 99) is True, "the whole budget still cuts"
    assert store["r2"]["action_budget_cut"]["stalled"] is False
    assert store["r2"]["ladder_state"]["why"] == H._i18n.t("lanes.action_budget_why", steps=99, budget=99)


def test_a_green_run_of_the_head_is_still_left_to_finish(world):
    H, store, notes = world
    _room(store, "r1", test_green=True, test_head="abc1234def")
    assert H.end_over_action_budget("r1", store["r1"], 70) is False and "ladder_state" not in store["r1"]


# ------------------------------------------------------------------------------------------------------- the progress stamp
def _edit():
    return {"kind": "ActionEvent", "tool_name": "file_editor", "id": "e", "action": {"command": "str_replace", "path": "a.py"}}


def _read():
    return {"kind": "ActionEvent", "tool_name": "file_editor", "id": "v", "action": {"command": "view", "path": "a.py"}}


def _run(code):
    return [{"kind": "ActionEvent", "tool_name": "run_tests", "id": "t", "action": {"data": {"filter": "x"}}},
            {"kind": "ObservationEvent", "action_id": "t", "observation": {"content": json.dumps({"command": "run", "exit_code": code, "output": "done"})}}]


@pytest.fixture
def nudges(monkeypatch):
    from rigcore.supervise import nudges
    row = {"projects": ["demo"], "progress_at": 0}       # a room the rule has seen before
    sigs = []
    monkeypatch.setattr(nudges._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(nudges._git, "diff_signature", lambda cid, projects: sigs.pop(0))
    return nudges, row, sigs


def test_a_green_run_is_progress_and_a_red_one_or_a_read_is_not(nudges):
    n, row, sigs = nudges
    assert n._progress_stamp("c", _run(0), 40) == {"progress_at": 40}
    assert n._progress_stamp("c", _run(1) + [_read()], 40) == {}


def test_a_room_the_rule_sees_first_gets_a_whole_window_from_now(nudges):
    n, row, sigs = nudges
    del row["progress_at"]                  # started before the rule was installed: no stamp anybody could have written
    assert n._progress_stamp("c", [_read()], 200) == {"progress_at": 200}
    assert not A.stalled(200, 240, 300, 200, 60, 33), "so its first look past 60 % does not cut it"


def test_an_edit_is_progress_only_when_the_diff_of_the_tree_moved(nudges):
    n, row, sigs = nudges
    sigs.append("aaa")
    assert n._progress_stamp("c", [_edit()], 30) == {"progress_at": 30, "progress_sig": "aaa", "first_change_at_call": 30}, "the first change is stamped once (2026-11-20)"
    row.update(progress_at=30, progress_sig="aaa", first_change_at_call=30)
    sigs.append("aaa")
    assert n._progress_stamp("c", [_edit()], 50) == {}, "an edit that left the diff as it was"
    sigs.append("bbb")
    assert n._progress_stamp("c", [_edit()], 55) == {"progress_at": 55, "progress_sig": "bbb"}
    sigs.append(None)
    assert n._progress_stamp("c", [_edit()], 70)["progress_at"] == 70, "an unread tree is not 'no progress'"


def test_nudge_budget_stamps_the_progress_with_the_actions(monkeypatch, nudges):
    n, row, sigs = nudges
    stage, stamped = {}, {}
    monkeypatch.setattr(n._records, "_stage", lambda key: stage)
    monkeypatch.setattr(n._records, "_set_stage", lambda key, **kw: stage.update(kw))
    monkeypatch.setattr(n._records, "update_goal", lambda cid, fn, light=False: stamped.update(fn({})))
    monkeypatch.setattr(n._canvas, "conversation_details", lambda cid: {"max_iterations": 300})
    monkeypatch.setattr(n._handover, "end_over_action_budget", lambda cid, r, steps: False)
    sigs.append("aaa")
    action = {"kind": "ActionEvent", "tool_name": "terminal", "action": {"command": "ls"}}
    n.nudge_budget("room:c", "c", "chat", None, [action] * 9 + [_edit()])
    assert stamped == {"actions": 10, "progress_at": 10, "progress_sig": "aaa", "first_change_at_call": 10}
