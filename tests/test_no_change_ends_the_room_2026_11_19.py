"""rig-ops-2026-11-19: a room that makes a hundred calls without changing a file is ended, not condensed and asked again.

564483f5 (pie-js-81-...-s1) made 101 calls and changed no file. The commit guard's second rung condensed its context (the condense timed out) and asked it again in
the topic ("стиснув контекст і попросив ще раз"); the room went on, and the action budget's no-progress cut fell only at 109 actions (60% of a budget of 179). On a rig with
fewer than ACTION_BUDGET_MIN_ROOMS merged rooms the budget is the step limit and that cut never falls at all: only the guard's third rung, at 150, stopped a room.
Now the second rung ends a task room the way the action budget does (`handover.end_over_no_change`: the ladder's `split`, stopped, committed, claims freed), a room with no
task is stopped at once, and the notice says so."""
import json

import pytest

import conftest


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
    monkeypatch.setattr(H._records, "iter_goals", lambda *a, **k: iter([]))        # no merged room says anything: the budget is the step limit
    monkeypatch.setattr(H._records, "save_trajectory", lambda cid, path=None: None)
    monkeypatch.setattr(H._records, "pause_and_note", lambda cid, by, why: notes.append(("pause", cid, why)))
    monkeypatch.setattr(H, "task_branch_of", lambda cid, row, projects: "task/demo-x")
    monkeypatch.setattr(H._git, "git_commit_task", lambda *a, **k: None)
    monkeypatch.setattr(H._git, "commit_before_mark", lambda *a, **k: None)
    monkeypatch.setattr(H._git, "release_claims", lambda cid: notes.append(("released", cid)) or [])
    monkeypatch.setattr(H._git, "row_head", lambda cid, row: "abc1234def")
    monkeypatch.setattr(H._notify, "card_note", lambda cid, text: notes.append(("card", cid, text)))
    monkeypatch.setattr(H._config, "SNAP_DIR", str(tmp_path))
    monkeypatch.setattr(H.time, "sleep", lambda s: None)
    monkeypatch.setattr(H._canvas, "oh_get", lambda path, *a, **k: {"execution_status": "paused"})
    monkeypatch.setattr(H._common, "cached", lambda name, ttl, fn: fn())
    monkeypatch.setattr(H._gateway, "litellm_tiers", lambda *a, **k: [])   # no lane read: no rung to move to, the end as before (the move: test_switch_before_close_2026_11_20)
    return H, store, notes


def _room(store, cid, **extra):
    store[cid] = dict({"objective": "do it", "projects": ["demo"], "branch": "task/demo-x", "task": "demo-1", "test_green": False, "test_line": "red"}, **extra)


def test_a_hundred_calls_with_no_file_changed_end_the_room_even_when_the_budget_is_the_step_limit(world):
    H, store, notes = world
    _room(store, "r1")
    assert H.action_budget() == H._config.TASK_ITERATIONS, "no merged room: the budget is the step limit"
    assert H.end_over_action_budget("r1", store["r1"], 101) is False, "the budget's own no-progress cut never falls here"
    assert H.end_over_no_change("r1", store["r1"], 101) is True
    ladder = store["r1"]["ladder_state"]
    assert ladder["rung"] == "split" and ladder["by"] == "actions" and ladder["told"] and store["r1"]["ceiling_cut"], "the budget's ending"
    assert ladder["why"] == H._i18n.t("lanes.no_change_why", calls=101)
    assert store["r1"]["action_budget_cut"]["no_change"] is True and ("released", "r1") in notes


def test_it_leaves_alone_a_room_reporting_a_green_run_a_fix_round_and_a_room_already_ended(world):
    H, store, notes = world
    _room(store, "green", test_green=True, test_head="abc1234def")
    _room(store, "fix", fix_rounds_history=[{"round": 1}])
    for cid in ("green", "fix"):
        assert H.end_over_no_change(cid, store[cid], 120) is False and "ladder_state" not in store[cid]
    _room(store, "again")
    assert H.end_over_no_change("again", store["again"], 101) is True
    notes.clear()
    assert H.end_over_no_change("again", store["again"], 102) is False and notes == [], "told once"


# ------------------------------------------------------------------------------------------------------------------- the guard's rung
def _guard(tmp_path, monkeypatch, goal, ended):
    m, _router = conftest.load_bridge(tmp_path)
    import rigcore.handover as H
    import rigcore.supervise.stall as S
    said, sent, controls, posts, asked = [], [], [], [], []
    monkeypatch.setattr(S, "_save_commit_guard", lambda cid, st: m.STATE.setdefault("commit_guard", {}).__setitem__(cid, dict(st)))
    monkeypatch.setattr(S._notify, "say2", lambda chat, thread, text: said.append(text))
    monkeypatch.setattr(S._room, "inject", lambda key, cid, text: sent.append(text) or True)
    monkeypatch.setattr(S._room, "spoke_recently", lambda key, cid: False)
    monkeypatch.setattr(S._canvas, "agent_control", lambda cid, action: controls.append(action))
    monkeypatch.setattr(S._canvas, "oh_post", lambda path, body=None, *a, **k: posts.append(path) or {})
    monkeypatch.setattr(S._canvas, "conversation_cost", lambda cid: [])
    monkeypatch.setattr(S._canvas, "turn_seconds", lambda key: 0)
    monkeypatch.setattr(S._git, "room_progress", lambda cid, projects: False)
    monkeypatch.setattr(S._records, "recall_goal", lambda cid: dict(goal))
    monkeypatch.setattr(S._records, "note_pause", lambda *a, **k: None)
    monkeypatch.setattr(H, "end_over_no_change", lambda cid, row, calls: asked.append(calls) or ended)
    m.STATE["commit_guard"] = {"c1": {"calls": 0, "rung": 1}}
    return S, m, said, sent, controls, posts, asked


def _calls(n):
    return [{"kind": "ActionEvent", "tool_name": "execute_bash"} for _ in range(n)]


def test_the_second_rung_ends_a_task_room_and_does_not_condense_or_ask_again(tmp_path, monkeypatch):
    S, m, said, sent, controls, posts, asked = _guard(tmp_path, monkeypatch, {"task": "demo-1", "branch": "task/demo-x"}, ended=True)
    assert S.commit_progress_recover("k", "c1", 1, None, _calls(S._config.NO_COMMIT_RUNG2), ["demo"]) is True
    assert asked == [S._config.NO_COMMIT_RUNG2] and posts == [] and sent == [] and controls == []
    assert said == [S._i18n.tr("commit_guard_end_op", S._config.NO_COMMIT_RUNG2)]
    assert m.STATE["commit_guard"]["c1"]["rung"] == 2


def test_a_room_that_did_not_stop_yet_is_asked_again_next_cycle_without_a_notice(tmp_path, monkeypatch):
    S, m, said, sent, controls, posts, asked = _guard(tmp_path, monkeypatch, {"task": "demo-1", "branch": "task/demo-x"}, ended=False)
    assert S.commit_progress_recover("k", "c1", 1, None, _calls(S._config.NO_COMMIT_RUNG2), ["demo"]) is False
    assert said == [] and m.STATE["commit_guard"]["c1"]["rung"] == 1, "the rung is not spent: the next cycle asks again"


def test_a_room_with_no_task_is_stopped_at_the_second_rung(tmp_path, monkeypatch):
    S, m, said, sent, controls, posts, asked = _guard(tmp_path, monkeypatch, {}, ended=True)
    assert S.commit_progress_recover("k", "c1", 1, None, _calls(S._config.NO_COMMIT_RUNG2), ["demo"]) is True
    assert controls == ["stop"] and asked == [] and posts == [] and sent == []
    assert m.STATE["commit_guard"]["c1"]["rung"] == 3
