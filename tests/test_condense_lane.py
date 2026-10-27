"""A cheap fast lane for small calls: `condense` (the canvas condenser's RIG_CONDENSER_LANE, scouts, splits, commit messages).

The lane is planner data, not a named model: a fast model with allowance to spare, chosen from latency, rating and daily capacity.
Fixtures only: fixture rows, a fixture policy, a stub prober.
"""
import conftest
from test_model_plan_quality_first import Prober, _evidence, _pol, _row                      # noqa: F401

LANE = "condense"


def _fast(**more):
    return _row("groq", "small-fast", quality=80.0, latency=400, capacity=1000, tool_call=False, **more)


def test_every_install_has_the_condense_lane_unless_the_policy_defines_or_refuses_it(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    tiers = {"code": {"want": "quality"}}
    # `default_lanes` also adds the interactive lane since 2026-10-25; it is not this file's subject
    assert [n for n in module.default_lanes({}, tiers) if n != "interactive"] == [LANE] and "request_tokens" not in tiers[LANE], "the size is decided from data, not typed"
    own = {LANE: {"want": "speed", "request_tokens": 2000}}
    assert [n for n in module.default_lanes({}, own) if n != "interactive"] == [] and own[LANE]["want"] == "speed", "the policy's own lane stands"
    assert module.default_lanes({"default_lanes": False}, {"code": {}}) == []


def test_the_lane_is_judged_on_small_calls_and_needs_no_tool_call(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    tier = dict(module.DEFAULT_TIERS[LANE], request_tokens=4000)
    module.note_lane_modes(LANE, tier)
    pol = _pol(tiers={LANE: tier}, require_tool_calls=[])
    row = _fast()
    assert module.eligible(dict(row), tier, pol, LANE), "a model that cannot call tools may serve a call that makes none"
    assert LANE in module.TOOLS_OPTIONAL_TIERS


def test_the_head_is_the_fast_model_with_allowance_to_spare_and_names_nobody(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    tier = dict(module.DEFAULT_TIERS[LANE], request_tokens=4000)
    slow =_row("nim", "big-and-slow", quality=82.0, latency=9000, capacity=5000, tool_call=True)
    thin = _row("openrouter", "fast-but-thin", quality=81.0, latency=300, capacity=50, tool_call=False)
    pol = _pol(enabled=["groq", "nim", "openrouter"], tiers={LANE: tier}, require_tool_calls=[])
    picked, _full = module.plan_lane(LANE, tier, [slow, thin, _fast()], pol, prober=Prober(), heads_taken=set())
    assert picked[0]["id"] == "small-fast", [m["id"] for m in picked]
    assert picked[0]["id"] != "fast-but-thin", "50 requests a day is not allowance to spare"
    source = conftest.model_plan_source()                                   # the launcher and the package: DEFAULT_TIERS is in `settings`
    block = source.split("DEFAULT_TIERS = {", 1)[1].split("\n}\n", 1)[0]
    assert not any(word in block.lower() for word in ("groq", "gemma", "qwen", "google", "nim")), "no model or provider is named"


def test_a_lane_that_states_its_step_size_is_not_judged_by_a_room_steps_tokens_a_minute(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    tier = dict(module.DEFAULT_TIERS[LANE], step_tokens=3500)
    assert module.resolve_lane_rules([], {}, {LANE: tier}) is None and tier["step_tokens"] == 3500, "a lane's own step size stands"


def _publish(module, tmp_path, p90, calls=80, age=0):
    import json
    import time
    (tmp_path / "not-etc-litellm" / "step-size.json").write_text(json.dumps(
        {"written": time.time() - age, "p90": 40000, "calls": 500, "condense": {"calls": calls, "p50": 5000, "p90": p90}}))


def test_the_condense_window_is_the_measured_size_with_headroom_and_no_typed_number(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _publish(module, tmp_path, 9853)
    tiers = {LANE: dict(module.DEFAULT_TIERS[LANE])}
    module.resolve_lane_rules([], {}, tiers)
    assert tiers[LANE]["request_tokens"] == 13000, "9853 x 1.25, up to a thousand: a 6000-window link cannot hold a summary"
    assert tiers[LANE]["step_tokens"] == 13000


def test_without_a_measurement_the_window_is_half_the_room_window(tmp_path):
    import json
    module = conftest.load_model_plan(tmp_path)
    (tmp_path / "not-etc-litellm" / "room-window.json").write_text(json.dumps({"condenser_ceiling": 70000}))
    tiers = {LANE: dict(module.DEFAULT_TIERS[LANE])}
    module.resolve_lane_rules([], {}, tiers)
    assert tiers[LANE]["request_tokens"] == 35000
    _publish(module, tmp_path, 9853, calls=3)                     # a thin reading is not a distribution
    assert module.condense_window({}) == 35000
    _publish(module, tmp_path, 9853, age=10 * 86400)               # nor is a stale one
    assert module.condense_window({}) == 35000


def test_a_policy_that_sizes_the_lane_keeps_its_size(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _publish(module, tmp_path, 9853)
    tiers = {LANE: {"want": "speed", "request_tokens": 2000}}
    module.resolve_lane_rules([], {}, tiers)
    assert tiers[LANE]["request_tokens"] == 2000


def test_a_link_with_a_6000_window_leaves_the_lane(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _publish(module, tmp_path, 9853)
    tier = dict(module.DEFAULT_TIERS[LANE])
    module.note_lane_modes(LANE, tier)
    pol = _pol(tiers={LANE: tier}, require_tool_calls=[])
    module.resolve_lane_rules([], pol, pol["tiers"])
    small = _row("groq", "six-k", quality=80.0, latency=400, capacity=1000, tool_call=False, context=6000)
    big = _row("groq", "big", quality=80.0, latency=400, capacity=1000, tool_call=False, context=128000)
    assert not module.eligible(dict(small), tier, pol, LANE)
    assert module.eligible(dict(big), tier, pol, LANE)
