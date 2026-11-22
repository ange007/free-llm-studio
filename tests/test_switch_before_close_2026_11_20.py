"""Owner, 2026-11-20: before a stuck task room is ended, its model is switched - once.

A task room with no changed file (the commit guard's second rung, `handover.end_over_no_change`; the action budget's no-progress cut, `end_over_action_budget`) went
straight to `_end_burned` (split / park), skipping the lane rungs the normal ladder climbs. Now the first such stop moves the room one rung up its ladder through the
verified switch (`lanes.switch_and_verify`, switch_llm read back): a free lane first, a clearly larger context after context trouble, another model family, then the
ladder's order (`ladder.switch_rung`). The old lane is a failed attempt of the task, the move is stamped `stuck_switch` with a fresh budget, the room's new model is
told to start with one edit, and the card says it in one line. The second stop - or no rung left, a paid rung the money rules refuse, a switch that does not take -
ends the room as before. The calls before that stop are read from the merged rooms (`handover.no_change_limit`: the calls before their first changed file), held
between the owner's floor and ceiling; the fresh budget is a share of it, held between its own floor and ceiling."""
import json
import time

import pytest

import conftest

NOW = 1_800_000_000.0
DEFAULTS = {"lifecycle.no_change_floor_calls": 40, "lifecycle.no_change_ceiling_calls": 100, "lifecycle.switch_fresh_percent": 40,
            "lifecycle.switch_fresh_floor_calls": 20, "lifecycle.switch_fresh_ceiling_calls": 60}


def _row(alias, model, price="free", **extra):
    return dict({"alias": alias, "model": model, "price_class": price, "costs": price != "free", "free": price == "free"}, **extra)


GLM, DEEPSEEK, CLAUDE = "nvidia_nim/z-ai/glm-5.3", "nvidia_nim/deepseek-ai/deepseek-v4", "anthropic/claude-x"


@pytest.fixture
def world(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.handover as H
    monkeypatch.setenv("RIG_GUARD", str(tmp_path / "no-guard.json"))           # no published lane roles: the ladder's own names decide
    store, notes, said, switched, lane = {}, [], [], [], {}
    settings = dict(DEFAULTS)

    def recall(cid):
        return json.loads(json.dumps(store.get(cid) or {}))

    def update(cid, fn, light=False):
        row = fn(recall(cid))
        store[cid] = json.loads(json.dumps(row))
        return row

    def switch(cid, name, tries=2, rung="", key=None):
        switched.append((cid, name, rung))
        if world_state["takes"]:
            lane[cid] = name
        return world_state["takes"]
    world_state = {"takes": True, "rows": [_row("code", GLM), _row("strong", DEEPSEEK)], "events": [], "info": []}
    monkeypatch.setattr(H._records, "recall_goal", recall)
    monkeypatch.setattr(H._records, "update_goal", update)
    monkeypatch.setattr(H._records, "save_goal", lambda cid, row: store.__setitem__(cid, json.loads(json.dumps(row))))
    monkeypatch.setattr(H._records, "iter_goals", lambda *a, **k: iter(list(world_state.get("goals", {}).items())))
    monkeypatch.setattr(H._records, "save_trajectory", lambda cid, path=None: None)
    monkeypatch.setattr(H._records, "pause_and_note", lambda cid, by, why: notes.append(("pause", cid, why)))
    monkeypatch.setattr(H, "task_branch_of", lambda cid, row, projects: "task/demo-x")
    monkeypatch.setattr(H, "room_events", lambda cid, limit=60: world_state["events"])
    import rigcore.handover_limits as handover_limits
    monkeypatch.setattr(handover_limits, "_setting_int", lambda key: settings[key])
    monkeypatch.setattr(H._git, "git_commit_task", lambda *a, **k: None)
    monkeypatch.setattr(H._git, "commit_before_mark", lambda *a, **k: None)
    monkeypatch.setattr(H._git, "release_claims", lambda cid: notes.append(("released", cid)) or [])
    monkeypatch.setattr(H._git, "row_head", lambda cid, row: "abc1234def")
    monkeypatch.setattr(H._notify, "card_note", lambda cid, text: notes.append(("card", cid, text)))
    monkeypatch.setattr(H._notify, "room_notice", lambda cid, text, outcome, detail: notes.append(("notice", cid, outcome, detail)))
    monkeypatch.setattr(H._canvas, "send_message", lambda cid, text: said.append((cid, text)))
    monkeypatch.setattr(H._canvas, "oh_get", lambda path, *a, **k: {"execution_status": "paused"})
    monkeypatch.setattr(H._config, "SNAP_DIR", str(tmp_path))
    monkeypatch.setattr(H.time, "sleep", lambda s: None)
    monkeypatch.setattr(H._common, "cached", lambda name, ttl, fn: fn())
    monkeypatch.setattr(H._gateway, "litellm_tiers", lambda *a, **k: world_state["rows"])
    monkeypatch.setattr(H._gateway, "model_info", lambda *a, **k: world_state["info"])
    monkeypatch.setattr(H._gateway, "room_served_family", lambda counts, *a, **k: "")
    monkeypatch.setattr(H._room, "conversation_model", lambda cid: "litellm_proxy/" + lane.get(cid, "code"))
    monkeypatch.setattr(H._lanes, "switch_and_verify", switch)
    monkeypatch.setattr(H._lanes, "task_cut_depth", lambda row: world_state.get("depth", 0))
    monkeypatch.setattr(H._lanes, "_independence_guard", lambda: world_state.get("guard", {}))
    monkeypatch.setattr(H._lanes, "paid_switch_hold", lambda cid, name, rows=None: world_state.get("hold", ""))
    monkeypatch.setattr(H._lanes, "last_chance_money", lambda rows: world_state.get("money", (True, "")))
    return H, store, notes, said, switched, lane, world_state, settings


def _room(store, cid, **extra):
    store[cid] = dict({"objective": "do it", "projects": ["demo"], "branch": "task/demo-x", "task": "demo-1", "test_green": False, "test_line": "red"}, **extra)


# --------------------------------------------------------------------------------------------------------------------------- the rung (pure)
def test_the_rung_is_the_next_one_above_the_room_that_has_not_failed_and_is_usable():
    import rigcore.common.ladder as L
    assert L.switch_rung(["code", "strong"], "code", {}, {"code", "strong"}) == ("strong", L.PICK_NEXT)
    assert L.switch_rung(["code", "strong", "last-chance"], "code", {"strong": 1}, {"strong", "last-chance"}) == ("last-chance", L.PICK_NEXT)
    assert L.switch_rung(["code", "strong"], "code", {}, {"code"})[0] == "", "a rung not usable now is not taken"
    assert L.switch_rung(["strong"], "strong", {}, {"strong"})[0] == "", "the top of the ladder: nothing left"
    assert L.switch_rung(["code", "strong"], "fast", {}, {"strong"})[0] == "", "a lane off the ladder moves nowhere"
    assert L.switch_rung(["code", "strong", "reasoning"], "strong", {}, {"code", "reasoning"}) == ("reasoning", L.PICK_NEXT), "never down the ladder"


def test_the_rung_prefers_another_model_family_and_never_money_over_a_free_lane():
    import rigcore.common.ladder as L
    ladder, usable = ["code", "strong", "reasoning"], {"strong", "reasoning"}
    assert L.switch_rung(ladder, "code", {}, usable, {"code": "glm", "strong": "glm", "reasoning": "deepseek"}) == ("reasoning", L.PICK_FAMILY)
    assert L.switch_rung(ladder, "code", {}, usable, {"code": "glm", "strong": "qwen", "reasoning": "deepseek"}) == ("strong", L.PICK_FAMILY), "both differ: the ladder's order"
    assert L.switch_rung(ladder, "code", {}, usable, {"strong": "glm", "reasoning": "deepseek"}) == ("strong", L.PICK_NEXT), "the room's own family unknown: no reason"
    assert L.switch_rung(ladder, "code", {}, usable, {"code": "glm", "strong": "glm", "reasoning": "deepseek"}, money=("reasoning",)) == ("strong", L.PICK_NEXT), \
        "a free lane of the same family before a paid one of another"


def test_after_context_trouble_the_rung_with_a_clearly_larger_window_comes_first():
    import rigcore.common.ladder as L
    ladder, usable = ["code", "strong", "reasoning"], {"strong", "reasoning"}
    families = {"code": "glm", "strong": "deepseek", "reasoning": "glm"}
    contexts = {"code": 64000, "strong": 80000, "reasoning": 200000}
    assert L.switch_rung(ladder, "code", {}, usable, families, contexts, want_context=True) == ("reasoning", L.PICK_CONTEXT)
    assert L.switch_rung(ladder, "code", {}, usable, families, contexts, want_context=False) == ("strong", L.PICK_FAMILY), "no trouble: the window is no reason"
    assert L.switch_rung(ladder, "code", {}, usable, families, dict(contexts, reasoning=90000), want_context=True) == ("strong", L.PICK_FAMILY), \
        "not clearly larger (x1.5): the family decides"


def test_context_trouble_is_read_from_the_rooms_errors_and_failed_condensations(world):
    H = world[0]
    assert H.context_trouble([{"kind": "ConversationErrorEvent", "detail": "litellm.ContextWindowExceededError: maximum context length is 65536 tokens"}])
    assert H.context_trouble([{"kind": "CondensationSummaryEvent", "summary": "condensation failed: the summary call timed out"}])
    assert not H.context_trouble([{"kind": "MessageEvent", "content": "the context window is fine"}]), "a message is not an error"
    assert not H.context_trouble([{"kind": "AgentErrorEvent", "error": "rate limit"}]) and not H.context_trouble([])


def test_the_lane_family_is_the_guard_card_where_it_names_one_else_the_gateways_head(world):
    H = world[0]
    rows = [_row("code", GLM), _row("strong", DEEPSEEK)]
    assert H._lanes.lane_families(rows, ["code", "strong", "reasoning"], {"lanes": {"code": {"served": CLAUDE}}}) == {"code": "claude", "strong": "deepseek"}
    info = [{"model_name": "strong", "litellm_params": {"weight": 1}, "model_info": {"max_input_tokens": 128000}},
            {"model_name": "strong", "litellm_params": {"weight": 5}, "model_info": {"max_input_tokens": 256000}},
            {"model_name": "code", "litellm_params": {}, "model_info": {}}]
    assert H._lanes.lane_contexts(info, ["code", "strong"]) == {"strong": 256000}, "the head (highest weight) answers; a head that does not say is left out"


# ----------------------------------------------------------------------------------------------------------------- the first stop switches
def test_the_first_no_change_stop_moves_the_room_to_the_next_rung_and_records_the_old_model_as_failed(world):
    H, store, notes, said, switched, lane, state, settings = world
    _room(store, "r1")
    assert H.end_over_no_change("r1", store["r1"], 101) == H.SWITCHED
    assert switched == [("r1", "strong", "")] and lane["r1"] == "strong"
    rec = store["r1"]
    assert "ladder_state" not in rec and "ceiling_cut" not in rec, "not ended"
    moved = rec[H.SWITCH_KEY]
    assert (moved["from"], moved["to"], moved["kind"], moved["calls"], moved["steps"], moved["fresh"]) == ("code", "strong", "no_change", 101, None, 40)
    assert rec["model_failures"] == {"code": 1} and rec["model_ladder"]["own"] == "code" and rec["model_ladder"]["lanes"] == ["code", "strong"]
    assert rec["model_switches"][-1]["kind"] == "no_change" and rec["model_switches"][-1]["to"] == "strong"
    assert said and said[0][0] == "r1" and "one concrete edit" in said[0][1] and "code" in said[0][1] and "strong" in said[0][1]
    cards = [n for n in notes if n[0] == "card"]
    assert len(cards) == 1 and "strong" in cards[0][2] and ("notice", "r1", "model_switch", "no_change") in notes
    assert ("released", "r1") not in notes and not [n for n in notes if n[0] == "pause"], "the room is neither stopped nor released"


def test_the_failed_model_is_not_picked_again_by_the_tasks_next_room(world):
    H, store, notes, said, switched, lane, state, settings = world
    import rigcore.common.attempts as attempts
    import rigcore.common.ladder as L
    _room(store, "r1")
    H.end_over_no_change("r1", store["r1"], 101)
    assert L.reached_lane(store["r1"], {"code", "strong"}) == "strong", "the next room starts above the lane that failed"
    assert attempts.lanes_run(store["r1"]) == ["code", "strong"]
    assert L.pick_lane(["code", "strong"], store["r1"]["model_failures"], 0, {"code", "strong"}) == "strong"


def test_the_second_stop_in_the_same_room_ends_it_as_before(world):
    H, store, notes, said, switched, lane, state, settings = world
    _room(store, "r1")
    assert H.end_over_no_change("r1", store["r1"], 101) == H.SWITCHED
    assert H.end_over_no_change("r1", store["r1"], 141) is True
    assert switched == [("r1", "strong", "")], "one switch per room"
    assert store["r1"]["ladder_state"]["rung"] == "split" and store["r1"]["ceiling_cut"] and ("released", "r1") in notes


@pytest.mark.parametrize("case", ["top", "paid_held", "no_money", "switch_fails", "no_gateway", "off"])
def test_no_rung_a_paid_rung_without_consent_or_a_switch_that_does_not_take_ends_the_room(world, case):
    H, store, notes, said, switched, lane, state, settings = world
    _room(store, "r1")
    if case == "top":
        lane["r1"] = "strong"                                                   # a whole task on strong: nothing above it
    elif case == "paid_held":
        state["rows"] = [_row("code", GLM), _row("strong", DEEPSEEK, price="priced")]
        state["hold"] = "the run budget is spent"
    elif case == "no_money":
        state["depth"] = 2                                                      # a stage of a stage: its ladder holds the money rung
        state["rows"] = [_row("code", GLM), _row("strong", DEEPSEEK), _row("last-chance", CLAUDE, price="priced")]
        lane["r1"] = "strong"
        state["money"] = (False, "the daily USD ceiling is spent")
    elif case == "switch_fails":
        state["takes"] = False
    elif case == "no_gateway":
        state["rows"] = []
    elif case == "off":
        settings["lifecycle.switch_fresh_percent"] = 0
    assert H.end_over_no_change("r1", store["r1"], 101) is True
    assert H.SWITCH_KEY not in store["r1"] and store["r1"]["ladder_state"]["rung"] == ("park" if case == "no_money" else "split") and said == [],         "ended as before (a stage of a stage parks)"
    assert "model_failures" not in store["r1"], "no switch: nothing is credited here"
    assert switched == ([("r1", "strong", "")] if case == "switch_fails" else [])


def test_a_paid_rung_the_ladder_holds_with_money_allowed_is_taken_through_the_ledger(world, monkeypatch):
    H, store, notes, said, switched, lane, state, settings = world
    ledger = []
    monkeypatch.setattr(H._lanes, "note_last_chance_attempt", lambda cid, was, why: ledger.append(("before", was)))
    monkeypatch.setattr(H._lanes, "confirm_last_chance_attempt", lambda cid: ledger.append(("confirmed",)))
    _room(store, "r1", task="demo-1-s1-a-s2-b")
    state["depth"], state["rows"] = 2, [_row("code", GLM), _row("strong", DEEPSEEK), _row("last-chance", CLAUDE, price="priced")]
    lane["r1"] = "strong"
    assert H.end_over_no_change("r1", store["r1"], 101) == H.SWITCHED
    assert switched == [("r1", "last-chance", "strong>last-chance")] and ledger == [("before", "strong"), ("confirmed",)]
    assert not [s for s in store["r1"].get("model_switches") or [] if s.get("kind") == "no_change"], "the ledger's entry is the switch's record"


def test_with_context_trouble_a_free_rung_of_a_larger_window_is_taken_over_a_paid_one(world):
    H, store, notes, said, switched, lane, state, settings = world
    _room(store, "r1", task="demo-1-s1-a-s2-b")
    state["depth"] = 2
    state["rows"] = [_row("strong", GLM), _row("reasoning", GLM), _row("last-chance", CLAUDE, price="priced")]
    state["info"] = [{"model_name": "strong", "model_info": {"max_input_tokens": 64000}}, {"model_name": "reasoning", "model_info": {"max_input_tokens": 128000}},
                     {"model_name": "last-chance", "model_info": {"max_input_tokens": 1000000}}]
    state["events"] = [{"kind": "ConversationErrorEvent", "detail": "prompt is too long"}]
    lane["r1"] = "strong"
    assert H.end_over_no_change("r1", store["r1"], 101) == H.SWITCHED
    assert switched[0][1] == "reasoning" and store["r1"][H.SWITCH_KEY]["pick"] == "context" and store["r1"][H.SWITCH_KEY]["context"] is True


def test_the_rooms_the_end_never_touches_are_not_switched_either(world):
    H, store, notes, said, switched, lane, state, settings = world
    _room(store, "ok", review_ok=True)
    _room(store, "merge", merge_ok=True)
    _room(store, "fix", fix_rounds_history=[{"round": 1}])
    _room(store, "green", test_green=True, test_head="abc1234def")
    _budget_of_165(H, state)
    for cid in ("ok", "merge", "fix", "green"):
        assert H.end_over_no_change(cid, store[cid], 120) is False and H.SWITCH_KEY not in store[cid]
        assert H.end_over_action_budget(cid, store[cid], 120) is False and H.SWITCH_KEY not in store[cid]
    assert switched == [] and said == []


# ------------------------------------------------------------------------------------------------------- the action budget's no-progress cut
def _budget_of_165(H, state):
    state["goals"] = {"b%d" % i: {"merged": True, "created": _stamp(1), "actions": 150} for i in range(10)}
    assert H.action_budget() == 165, "ten merged rooms of 150 actions: 150 plus 10%"


def test_the_budgets_no_progress_cut_switches_first_then_gives_a_fresh_budget_then_ends(world):
    H, store, notes, said, switched, lane, state, settings = world
    _budget_of_165(H, state)
    _room(store, "r1", progress_at=1)
    assert H.end_over_action_budget("r1", store["r1"], 98) is False, "under 60% of the budget"
    assert H.end_over_action_budget("r1", store["r1"], 100) == H.SWITCHED, "60% of the budget with no progress in its last third"
    assert store["r1"][H.SWITCH_KEY]["steps"] == 100 and store["r1"][H.SWITCH_KEY]["kind"] == "stalled" and switched[0][1] == "strong"
    assert H.end_over_action_budget("r1", store["r1"], 139) is False and "ladder_state" not in store["r1"], "inside its 40 fresh actions"
    assert H.end_over_action_budget("r1", store["r1"], 140) is True and store["r1"]["ladder_state"]["rung"] == "split"
    assert len(switched) == 1


def test_the_whole_budget_still_ends_a_room_it_moved(world):
    H, store, notes, said, switched, lane, state, settings = world
    _budget_of_165(H, state)
    _room(store, "r1", progress_at=1)
    assert H.end_over_action_budget("r1", store["r1"], 160) == H.SWITCHED
    assert H.end_over_action_budget("r1", store["r1"], 165) is True, "the whole budget is no stall: it ends the room inside its fresh budget too"


def test_a_room_the_guard_moved_starts_its_fresh_budget_at_the_budgets_next_look_and_the_reverse(world):
    H, store, notes, said, switched, lane, state, settings = world
    _budget_of_165(H, state)
    _room(store, "r1", progress_at=1)
    assert H.end_over_no_change("r1", store["r1"], 101) == H.SWITCHED
    assert H.end_over_action_budget("r1", store["r1"], 110) is False and store["r1"][H.SWITCH_KEY]["steps"] == 110, "stamped, not cut"
    assert H.end_over_action_budget("r1", store["r1"], 149) is False and H.end_over_action_budget("r1", store["r1"], 150) is True
    _room(store, "r2", progress_at=1)
    assert H.end_over_action_budget("r2", store["r2"], 110) == H.SWITCHED
    assert H.end_over_no_change("r2", store["r2"], 101) == H.SWITCHED and store["r2"][H.SWITCH_KEY]["calls"] == 101, "the guard counts again"
    assert H.end_over_no_change("r2", store["r2"], 101) is True
    assert len(switched) == 2


# ------------------------------------------------------------------------------------------------------- the limits, from the merged rooms
def _stamp(days_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - days_ago * 86400))


def _merged(first, **extra):
    return dict({"merged": True, "created": _stamp(1), "first_change_at_call": first}, **extra)


def test_the_no_change_limit_is_the_merged_rooms_rank_within_the_owners_floor_and_ceiling(world):
    H, store, notes, said, switched, lane, state, settings = world
    state["goals"] = {"m%d" % i: _merged(v) for i, v in enumerate([20, 25, 30, 35, 40, 45, 50, 55, 60, 70])}
    assert H.no_change_limit() == 66, "the 90th rank (60) plus 10%"
    assert H.no_change_rungs() == (33, 66)
    assert H.switch_fresh_calls() == 27, "40% of the limit"
    state["goals"] = {"m%d" % i: _merged(5) for i in range(10)}
    assert H.no_change_limit() == 40 and H.no_change_rungs() == (20, 40) and H.switch_fresh_calls() == 20, "below the floor: the floor (and the fresh floor)"
    state["goals"] = {"m%d" % i: _merged(400) for i in range(10)}
    assert H.no_change_limit() == 100 and H.no_change_rungs() == (50, 100) and H.switch_fresh_calls() == 40, "above the ceiling: the ceiling"
    settings["lifecycle.switch_fresh_percent"] = 90
    assert H.switch_fresh_calls() == 60, "the fresh budget's own ceiling"


def test_too_few_merged_rooms_or_records_from_before_the_stamp_leave_the_ceiling(world):
    H, store, notes, said, switched, lane, state, settings = world
    state["goals"] = {"m%d" % i: _merged(30) for i in range(5)}
    assert H.no_change_limit() == 100, "five rooms say nothing"
    old = {"o%d" % i: {"merged": True, "created": _stamp(1), "actions": 90} for i in range(20)}
    state["goals"] = dict(old, **{"m%d" % i: _merged(30) for i in range(3)})
    assert H.no_change_limit() == 100 and H.switch_fresh_calls() == 40, "merged rooms with no first-change stamp say nothing either"
    heirs = {"h%d" % i: _merged(30, inherit_of="x") for i in range(10)}
    state["goals"] = dict(heirs, **{"g%d" % i: _merged(30, created=_stamp(30)) for i in range(10)})
    assert H.no_change_limit() == 100, "heirs and rooms older than the window say nothing"
    settings["lifecycle.no_change_ceiling_calls"] = 80
    assert H.no_change_limit() == 80 and H.no_change_rungs() == (40, 80)


# --------------------------------------------------------------------------------------------------------------- the guard and the stamp
def _guard(tmp_path, monkeypatch, goal, answer, rungs=(50, 100), fresh=40):
    m, _router = conftest.load_bridge(tmp_path)
    import rigcore.handover as H
    import rigcore.supervise.stall as S
    said, asked, controls = [], [], []
    monkeypatch.setattr(S, "_save_commit_guard", lambda cid, st: m.STATE.setdefault("commit_guard", {}).__setitem__(cid, dict(st)))
    monkeypatch.setattr(S._notify, "say2", lambda chat, thread, text: said.append(text))
    monkeypatch.setattr(S._room, "inject", lambda key, cid, text: said.append(text) or True)
    monkeypatch.setattr(S._room, "spoke_recently", lambda key, cid: False)
    monkeypatch.setattr(S._canvas, "agent_control", lambda cid, action: controls.append(action))
    monkeypatch.setattr(S._canvas, "conversation_cost", lambda cid: [])
    monkeypatch.setattr(S._canvas, "turn_seconds", lambda key: 0)
    monkeypatch.setattr(S._git, "room_progress", lambda cid, projects: False)
    monkeypatch.setattr(S._records, "recall_goal", lambda cid: dict(goal))
    monkeypatch.setattr(S._records, "note_pause", lambda *a, **k: None)
    monkeypatch.setattr(H, "end_over_no_change", lambda cid, row, calls: asked.append(calls) or answer)
    monkeypatch.setattr(H, "no_change_rungs", lambda cls=None: rungs)
    import rigcore.handover_limits as handover_limits
    monkeypatch.setattr(handover_limits, "no_change_rungs", lambda cls=None: rungs)
    monkeypatch.setattr(H, "switch_fresh_calls", lambda cls=None: fresh)
    monkeypatch.setattr(H, "room_class", lambda cid, row: None)
    m.STATE["commit_guard"] = {"c1": {"calls": 0, "rung": 1}}
    return S, H, m, said, asked, controls


def _calls(n):
    return [{"kind": "ActionEvent", "tool_name": "execute_bash"} for _ in range(n)]


def test_a_switch_at_the_guards_second_rung_rewinds_the_count_by_the_fresh_budget(tmp_path, monkeypatch):
    S, H, m, said, asked, controls = _guard(tmp_path, monkeypatch, {"task": "demo-1", "branch": "task/demo-x"}, "switched", rungs=(33, 66), fresh=27)
    assert S.commit_progress_recover("k", "c1", 1, None, _calls(66), ["demo"]) is True
    assert asked == [66] and said == [] and controls == [], "the switch is told by the handover, not as an end"
    assert m.STATE["commit_guard"]["c1"] == {"calls": 39, "rung": 1}, "the same rung asks again after 27 more calls with no change"
    assert S.commit_progress_recover("k", "c1", 1, None, _calls(26), ["demo"]) is False and asked == [66]
    monkeypatch.setattr(H, "end_over_no_change", lambda cid, row, calls: asked.append(calls) or True)
    assert S.commit_progress_recover("k", "c1", 1, None, _calls(1), ["demo"]) is True and asked == [66, 66]
    assert said == [S._i18n.tr("commit_guard_end_op", 66)] and m.STATE["commit_guard"]["c1"]["rung"] == 2


def test_a_room_with_no_task_keeps_the_fixed_rungs(tmp_path, monkeypatch):
    S, H, m, said, asked, controls = _guard(tmp_path, monkeypatch, {}, True, rungs=(20, 40))
    m.STATE["commit_guard"] = {"c1": {"calls": 0, "rung": 0}}
    assert S.commit_progress_recover("k", "c1", 1, None, _calls(45), ["demo"]) is False and said == [] and controls == [], "45 calls: under the fixed first rung"
    assert S.commit_progress_recover("k", "c1", 1, None, _calls(10), ["demo"]) is True and controls == [] and len(said) == 2, "the fixed first rung's nudge at 55"


def test_the_first_changed_file_is_stamped_once_with_the_rooms_call_count(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.supervise.nudges as N
    row = {"progress_at": 3, "projects": ["demo"]}
    monkeypatch.setattr(N._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(N._git, "diff_signature", lambda cid, projects: "sig1")
    edit = [{"kind": "ActionEvent", "tool_name": "file_editor", "action": {"command": "str_replace", "path": "/x/a.py"}}]
    if not N._actions.edit_in(edit):
        edit = [{"kind": "ActionEvent", "tool_name": "str_replace_editor", "action": {"command": "create", "path": "/x/a.py"}}]
    assert N._actions.edit_in(edit), "the fixture is an edit by the rig's own rule"
    got = N._progress_stamp("c1", edit, 37)
    assert got["first_change_at_call"] == 37 and got["progress_at"] == 37
    row.update(got)
    monkeypatch.setattr(N._git, "diff_signature", lambda cid, projects: "sig2")
    assert "first_change_at_call" not in N._progress_stamp("c1", edit, 80), "written once"
    monkeypatch.setattr(N._git, "diff_signature", lambda cid, projects: None)
    row.pop("first_change_at_call")
    assert "first_change_at_call" not in N._progress_stamp("c1", edit, 90), "an unread tree is no proof of a change"
