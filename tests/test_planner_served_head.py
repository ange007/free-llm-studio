"""`model-plan`: a head that does not serve is not the head, and a lane whose head or real server the index does not back is marked.

The planner orders a lane's chain by rating; the spend log says who answers. Measured on the gateway (three days to 2026-10-18): the head
of `code` served 21% of its successful calls, another model 58%. `modelplan.served` reads that figure once per run (`read_served`), moves the
model that served to the head (`demote_non_serving_head`), marks lanes the index does not back (`lane_degraded`) and writes both into
guard.json (`write_guard`). Fixtures only - never `/etc/litellm/*`, never the spend log."""
import json
import sys


import conftest

TIER = {"want": "quality", "request_tokens": 70000, "rating_category": "agentic", "min_quality": 60}


def _row(provider, id_, agentic=None, **extra):
    row = {"provider": provider, "id": id_, "quality": (agentic - 10) if agentic is not None else None,
           "context": 200000, "latency": 900, "capacity": 5000, "free": True, "tool_call": True, "bench": None,
           "checked": None, "price_in": 0.0, "price_out": 0.0, "probe_slow": False,
           "categories": ({"agentic": agentic} if agentic is not None else {})}
    row.update(extra)
    return row


def _pol(**overrides):
    pol = {"enabled": ["nim", "openrouter-free"], "paid": {}, "paid_tiers": [], "paid_fallback_only": [],
           "require_tool_calls": ["reasoning"], "midchain_unsafe": [], "capacity": {}, "model_capacity": {},
           "local_floor": "qwen3:4b", "chain_depth": 6, "deny": {}, "quality_relief": 10,
           "tiers": {"reasoning": TIER, "code": TIER, "review": TIER, "plan": TIER, "strong": dict(TIER, min_quality=70)}}
    pol.update(overrides)
    return pol


def _mods():
    """The package modules the planner module (re)loaded: `load_model_plan` purges and re-imports them, so they are read after it."""
    return sys.modules["modelplan.chain"], sys.modules["modelplan.state"]


def _served(rows):
    import lane_served
    return lane_served.summarise(rows)


def _head_that_failed():
    return _row("nim", "moonshotai/kimi-k3", agentic=80.0), _row("nim", "acme/steady-model", agentic=66.0)


def test_a_head_that_served_under_half_of_a_busy_lane_gives_way_to_the_model_that_did(tmp_path, capsys):
    m = conftest.load_model_plan(tmp_path)
    head, other = _head_that_failed()
    served = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 8, 40), ("code", "nvidia_nim/acme/steady-model", 72, 72)])
    out = m.demote_non_serving_head("code", [head, other], _pol(), served=served)
    assert [x["id"] for x in out] == ["acme/steady-model", "moonshotai/kimi-k3"]
    said = capsys.readouterr().out
    assert "head moonshotai/kimi-k3 served 10% of 80 successful calls in 24 h (40 attempts, 8 ok)" in said and "leads" in said


def test_the_rule_waits_for_enough_calls_enough_attempts_and_a_model_that_may_lead(tmp_path):
    m = conftest.load_model_plan(tmp_path)
    head, other = _head_that_failed()
    pol = _pol()
    few = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 1, 10), ("code", "nvidia_nim/acme/steady-model", 20, 20)])
    assert m.demote_non_serving_head("code", [head, other], pol, served=few)[0] is head, "too few successful calls in the lane"
    untried = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 0, 2), ("code", "nvidia_nim/acme/steady-model", 80, 80)])
    assert m.demote_non_serving_head("code", [head, other], pol, served=untried)[0] is head, "a model out of the head position is not judged again"
    serving = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 60, 60), ("code", "nvidia_nim/acme/steady-model", 20, 20)])
    assert m.demote_non_serving_head("code", [head, other], pol, served=serving)[0] is head, "the head serves at least half"
    # the head answered every call it was sent but was sent few (an allowance, a pace): its volume is limited, not its answers - code on the live
    # gateway, 2026-10-18: 398 attempts, 398 ok, 21% of the lane; the model that served the rest was 58%
    limited = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 60, 60), ("code", "nvidia_nim/acme/steady-model", 190, 190)])
    assert m.demote_non_serving_head("code", [head, other], pol, served=limited)[0] is head
    blocked = dict(other, _below_room_floor=True)       # whoever served may not lead a room lane (its own allowance is too small)
    by_blocked = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 5, 30), ("code", "nvidia_nim/acme/steady-model", 90, 90)])
    assert m.demote_non_serving_head("code", [head, blocked], pol, served=by_blocked)[0] is head
    # no model served half: nothing to give the head to
    split = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 10, 30), ("code", "nvidia_nim/acme/steady-model", 30, 30),
                     ("code", "nvidia_nim/acme/third", 30, 30)])
    assert m.demote_non_serving_head("code", [head, other], pol, served=split)[0] is head
    # a lane that is not a room lane is not this rule's
    assert m.demote_non_serving_head("fast", [head, other], pol, served=_served([("fast", "nvidia_nim/acme/steady-model", 90, 90)]))[0] is head


def test_the_demotion_runs_in_the_plan_after_the_hold_and_not_for_a_lane_a_caller_measured_dead(tmp_path):
    m = conftest.load_model_plan(tmp_path)
    chain, state = _mods()
    head, other = _head_that_failed()
    served = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 8, 40), ("code", "nvidia_nim/acme/steady-model", 72, 72)])
    names = [p.__name__ for p in chain.PASSES]
    assert names.index("_serve") > names.index("_hold") and names.index("_serve") < names.index("_audition")
    lane = type("Lane", (), {"name": "code", "pol": _pol()})()
    state.SERVED.update(served)
    try:
        assert [x["id"] for x in chain._serve(lane, [head, other])][0] == "acme/steady-model"
        state.URGENT["code"] = ""
        assert chain._serve(lane, [head, other])[0] is head
    finally:
        state.reset()


def test_a_lane_whose_head_or_real_server_the_index_does_not_back_is_degraded_with_the_reason(tmp_path):
    m = conftest.load_model_plan(tmp_path)
    weak = _row("nim", "nvidia/nemotron-3-super-120b-a12b", agentic=11.2)
    good = _row("nim", "moonshotai/kimi-k3", agentic=80.0)
    unrated = _row("openrouter-free", "acme/unrated-model")
    served = _served([("code", "openrouter/acme/unrated-model", 80, 80), ("code", "nvidia_nim/nvidia/nemotron-3-super-120b-a12b", 20, 20),
                      ("reasoning", "nvidia_nim/moonshotai/kimi-k3", 90, 90)])
    plan = {"code": [weak, unrated], "reasoning": [good], "plan": [{"id": "x/unrated", "provider": "nim", "categories": {}}],
            "fast": [unrated]}
    out = m.lane_degraded(plan, _pol(), served=served, models=[unrated, weak, good])
    assert "11.2" in out["code"] and "under the lane floor" in out["code"] and "unrated" in out["code"]
    assert "reasoning" not in out, "a rated head that is also what serves the lane is not degraded"
    assert "no published rating" in out["plan"]
    assert "fast" not in out, "only room lanes are judged"


def test_the_spend_log_is_read_once_and_an_unreadable_one_is_no_evidence_never_all_clear(tmp_path, capsys):
    m = conftest.load_model_plan(tmp_path)
    chain, state = _mods()
    rows = {24: _served([("code", "nvidia_nim/acme/a", 60, 60)]), 168: _served([("code", "nvidia_nim/acme/a", 300, 300)])}
    try:
        assert m.read_served(fetch=lambda hours: rows[hours]) is True
        assert state.SERVED["code"]["ok"] == 60 and state.SERVED_WEEK["code"]["ok"] == 300
        assert "Served share read from the spend log (24 h): code" in capsys.readouterr().out
        assert m.read_served(fetch=lambda hours: None) is False
        assert not state.SERVED and not state.SERVED_WEEK, "the last run's figure is not kept when this run cannot read the log"
        assert "no served-share evidence this run" in capsys.readouterr().out
    finally:
        state.reset()


def test_the_served_figure_is_written_beside_what_model_guard_keeps(tmp_path):
    m = conftest.load_model_plan(tmp_path)
    path = tmp_path / "guard.json"
    path.write_text(json.dumps({"written": 1, "lanes": {"code": {"verdict": "ok"}}}), encoding="utf-8")
    day = _served([("strong", "nvidia_nim/nvidia/nemotron-3-super-120b-a12b", 96, 100), ("strong", "nvidia_nim/moonshotai/kimi-k3", 4, 40)])
    m.write_guard(day, day, {"strong": "because"}, [_row("nim", "nvidia/nemotron-3-super-120b-a12b", agentic=11.2)], _pol(), path=str(path))
    state = json.loads(path.read_text(encoding="utf-8"))
    assert state["lanes"]["code"]["verdict"] == "ok", "model-guard's own keys are untouched"
    assert state["degraded"] == {"strong": "because"}
    row = state["served"]["day"]["strong"]
    assert row["dominant"] == m.model_family("nvidia/nemotron-3-super-120b-a12b") and row["dominant_share"] == 0.96
    assert row["dominant_rating"] == 11.2 and state["served"]["week"]["strong"]["ok"] == 100


def test_a_partial_run_replaces_only_the_lanes_it_planned_in_guard_json(tmp_path):
    m = conftest.load_model_plan(tmp_path)
    path = tmp_path / "guard.json"
    old = _served([("code", "nvidia_nim/acme/a", 90, 90), ("strong", "nvidia_nim/acme/b", 80, 80)])
    m.write_guard(old, old, {"code": "old code reason", "strong": "old strong reason"}, [], _pol(), path=str(path))
    fresh = _served([("strong", "nvidia_nim/acme/c", 70, 70)])         # `--lanes strong`: what this run knows is about strong only
    m.write_guard(fresh, fresh, {}, [], _pol(), path=str(path), lanes={"strong"})
    state = json.loads(path.read_text(encoding="utf-8"))
    assert state["degraded"] == {"code": "old code reason"}, "strong is no longer degraded, code was not looked at and keeps its reason"
    for window in ("day", "week"):
        assert state["served"][window]["code"]["ok"] == 90, "a lane the run did not plan keeps its figure"
        assert state["served"][window]["strong"]["ok"] == 70 and state["served"][window]["strong"]["dominant"] == m.model_family("acme/c")
    # a whole run still replaces the lot, so a lane that has left the plan does not stay for ever
    whole = _served([("code", "nvidia_nim/acme/a", 60, 60)])
    m.write_guard(whole, whole, {}, [], _pol(), path=str(path))
    state = json.loads(path.read_text(encoding="utf-8"))
    assert list(state["served"]["day"]) == ["code"] and state["degraded"] == {}


def test_a_replacement_under_the_lane_floor_does_not_take_the_head_and_the_lane_is_degraded(tmp_path, capsys):
    m = conftest.load_model_plan(tmp_path)
    chain, state = _mods()
    head, weak = _row("nim", "moonshotai/kimi-k3", agentic=80.0), _row("nim", "acme/weak-model", agentic=30.0)
    unrated = _row("nim", "acme/unrated-model")
    served = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 8, 40), ("code", "nvidia_nim/acme/weak-model", 72, 72)])
    try:
        out = m.demote_non_serving_head("code", [head, weak], _pol(), served=served)
        assert out[0] is head, "the model that served is rated 30 on a lane whose floor is 60: it does not lead"
        assert "code" in state.DEGRADED and "acme/weak-model" in state.DEGRADED["code"] and "under the lane floor 60" in state.DEGRADED["code"]
        assert "the lane is degraded" in capsys.readouterr().out
        state.DEGRADED.clear()
        served = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 8, 40), ("code", "nvidia_nim/acme/unrated-model", 72, 72)])
        assert m.demote_non_serving_head("code", [head, unrated], _pol(), served=served)[0] is head
        assert "unrated" in state.DEGRADED["code"]
        state.DEGRADED.clear()
        # a candidate that clears the floor is taken even when a sub-floor one of the same family stands before it
        good = _row("nim", "acme/steady-model", agentic=66.0)
        served = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 8, 40), ("code", "nvidia_nim/acme/steady-model", 72, 72)])
        assert m.demote_non_serving_head("code", [head, good], _pol(), served=served)[0] is good
        assert not state.DEGRADED
        # a chain that holds nobody who served: the failing head stays, and the lane says so
        served = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 8, 40), ("code", "nvidia_nim/acme/elsewhere", 72, 72)])
        assert m.demote_non_serving_head("code", [head, good], _pol(), served=served)[0] is head
        assert "nothing in the chain" in state.DEGRADED["code"]
    finally:
        state.reset()


def test_a_head_near_the_line_does_not_flip_every_run(tmp_path):
    m = conftest.load_model_plan(tmp_path)
    chain, state = _mods()
    ordering = sys.modules["modelplan.ordering"]
    head, other = _head_that_failed()
    # the head answered 62% of its 40 attempts and the lane's calls went mostly elsewhere
    served = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 25, 40), ("code", "nvidia_nim/acme/steady-model", 90, 90)])
    margin = sys.modules["modelplan.settings"].SERVED_RESTORE_MARGIN
    assert 0.5 + margin > 25 / 40.0 >= 0.5
    try:
        route = ordering.provider_map.route_prefix(head["provider"]) + head["id"]
        state._PREVIOUS["map"] = {"code": {route: 0}}                 # it is the live head: it gives way only under 50%
        assert m.demote_non_serving_head("code", [head, other], _pol(), served=served)[0] is head
        state._PREVIOUS["map"] = {"code": {route: 1}}                 # it is not (a demotion put it behind another): it needs the margin to come back
        assert m.demote_non_serving_head("code", [head, other], _pol(), served=served)[0] is other
        better = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 34, 40), ("code", "nvidia_nim/acme/steady-model", 90, 90)])
        assert m.demote_non_serving_head("code", [head, other], _pol(), served=better)[0] is head, "85% clears the margin"
        worse = _served([("code", "nvidia_nim/moonshotai/kimi-k3", 15, 40), ("code", "nvidia_nim/acme/steady-model", 90, 90)])
        state._PREVIOUS["map"] = {"code": {route: 0}}
        assert m.demote_non_serving_head("code", [head, other], _pol(), served=worse)[0] is other, "a live head under 50% still gives way"
    finally:
        state.reset()


def test_each_run_starts_with_no_degraded_lane(tmp_path):
    m = conftest.load_model_plan(tmp_path)
    chain, state = _mods()
    try:
        state.DEGRADED["code"] = "last run's reason"
        m.read_served(fetch=lambda hours: {})
        assert not state.DEGRADED
    finally:
        state.reset()
