"""`model-plan`: M3 (an audition link for providers nothing has measured) and M4 (observed service raises a declared capacity), from
docs/research/2026-10-12-why-one-provider-heads-every-lane.md. Fixtures only; no provider or model name is in the code under test.
"""
import datetime
import json

import conftest

TIER = {"want": "quality", "request_tokens": 70000, "rating_category": "agentic", "min_quality": 60}


def _row(provider, id_, agentic, capacity=5000, **extra):
    row = {
        "provider": provider, "id": id_, "quality": agentic - 10, "context": 200000, "latency": 900,
        "capacity": capacity, "free": True, "tool_call": True, "bench": None, "checked": None,
        "price_in": 0.0, "price_out": 0.0, "probe_slow": False, "categories": {"agentic": agentic},
    }
    row.update(extra)
    return row


def _pol(lanes, **extra):
    pol = {
        "enabled": ["a", "b", "c"], "paid": {}, "paid_tiers": [], "paid_fallback_only": [],
        "require_tool_calls": [], "midchain_unsafe": [], "capacity": {}, "model_capacity": {},
        "local_floor": "qwen3:4b", "chain_depth": 1, "deny": {}, "quality_relief": 10,
        "tiers": {lane: dict(TIER) for lane in lanes},
    }
    pol.update(extra)
    return pol


def _load(tmp_path, measured):
    """The module, with `measured` = the providers whose routes carry a tool verdict and served calls."""
    module = conftest.load_model_plan(tmp_path)
    module.BOOKED.clear()
    module.AUDITIONED.clear()
    module.big_for = lambda item: {"tools_ok": True} if item.get("provider") in measured else {}
    module._spend_log_successes = lambda item: 50 if item.get("provider") in measured else 0
    return module


def _pool():
    return [_row("a", "a-best", 80.0), _row("a", "a-next", 75.0), _row("b", "b-unmeasured", 70.0), _row("b", "b-weaker", 64.0),
            _row("c", "c-unmeasured", 66.0)]


def test_an_unmeasured_provider_gets_one_late_link_never_the_head(tmp_path):
    module = _load(tmp_path, {"a"})
    picked, _full = module.plan_lane("code", TIER, _pool(), _pol(["code"]), usage_now={})
    ids = [m["id"] for m in picked]
    assert ids[0] == "a-best", ids
    auditioned = [m["id"] for m in picked if m.get("_audition")]
    assert auditioned == ["b-unmeasured"], (auditioned, ids)       # the best rated of the best unmeasured provider; one per lane
    assert ids.index("b-unmeasured") >= 1


def test_the_audition_limits_are_settings(tmp_path):
    module = _load(tmp_path, {"a"})
    pol = _pol(["code"], audition_per_lane=2)
    picked, _full = module.plan_lane("code", TIER, _pool(), pol, usage_now={})
    assert sorted(m["id"] for m in picked if m.get("_audition")) == ["b-unmeasured", "c-unmeasured"]
    module = _load(tmp_path, {"a"})
    picked, _full = module.plan_lane("code", TIER, _pool(), _pol(["code"], audition_per_lane=0), usage_now={})
    assert not [m for m in picked if m.get("_audition")]


def test_one_provider_is_auditioned_on_a_bounded_number_of_lanes(tmp_path):
    module = _load(tmp_path, {"a"})
    pol = _pol(["code", "plan", "review"], audition_per_provider_day=2)
    seen = []
    for lane in ("code", "plan", "review"):
        picked, _full = module.plan_lane(lane, TIER, [_row("a", "a-best", 80.0), _row("b", "b-only", 70.0)], pol, usage_now={})
        seen.append(any(m.get("_audition") for m in picked))
    assert seen == [True, True, False], seen


def test_a_measured_provider_competes_normally_and_is_not_an_audition(tmp_path):
    module = _load(tmp_path, {"a", "b"})
    picked, _full = module.plan_lane("code", TIER, _pool(), _pol(["code"]), usage_now={})
    assert not [m for m in picked if m["provider"] == "b" and m.get("_audition")]


def test_no_gate_of_the_lane_is_lifted_for_an_audition(tmp_path):
    module = _load(tmp_path, {"a"})
    inherited = _row("b", "b-inherited", 70.0, tools_inherited_from="elsewhere")
    excluded = _row("c", "c-excluded", 72.0)
    pol = _pol(["code"])
    tier = dict(TIER, exclude_providers=["c"])
    pol["tiers"]["code"] = tier
    head = _row("a", "a-best", 80.0)
    found = module.audition_candidates("code", tier, [head, inherited, excluded], [head], pol)
    assert found == [], "an inherited tool call is confirmed by a probe, a lane exclusion stands: neither is auditioned"


def test_a_single_shot_lane_has_no_auditions(tmp_path):
    module = _load(tmp_path, {"a"})
    assert module.audition_candidates("fast", TIER, _pool(), [_row("a", "a-best", 80.0)], _pol(["fast"])) == []


def _reliability(module, route, days):
    with open(module.RELIABILITY, "w", encoding="utf-8") as fh:
        json.dump({"_daily": {"deployments": {route: days}}}, fh)
    module._JSON_CACHE.pop(module.RELIABILITY, None)


def _day(offset):
    return (datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=offset)).isoformat()


def test_observed_successes_raise_a_declared_capacity(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _reliability(module, "a/m", {_day(0): [330, 309]})
    item = _row("a", "m", 70.0, capacity=20)
    assert module.raise_capacity_by_observation(item, _pol([])) == 309
    assert item["capacity"] == 309 and item["_capacity_observed"] == 309


def test_observation_never_lowers_a_declared_capacity(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _reliability(module, "a/m", {_day(0): [12, 10]})
    item = _row("a", "m", 70.0, capacity=500)
    assert module.raise_capacity_by_observation(item, _pol([])) is None
    assert item["capacity"] == 500


def test_the_observed_raise_is_capped(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _reliability(module, "a/m", {_day(0): [9000, 8000]})
    item = _row("a", "m", 70.0, capacity=20)
    assert module.raise_capacity_by_observation(item, _pol([])) == module.OBSERVED_CAPACITY_CAP
    item = _row("a", "m", 70.0, capacity=20)
    assert module.raise_capacity_by_observation(item, _pol([], observed_capacity_cap=100)) == 100
    item = _row("a", "m", 70.0, capacity=20)
    assert module.raise_capacity_by_observation(item, _pol([], observed_capacity_cap=0)) is None


def test_the_observed_raise_decays_with_age_and_ends_with_the_window(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _reliability(module, "a/m", {_day(2): [400, 400]})                  # two days ago, half-life 2 days: half of 400
    assert module.observed_capacity(_row("a", "m", 70.0, 20), _pol([])) == 200
    _reliability(module, "a/m", {_day(module.WIDEN_EVIDENCE_DAYS + 1): [400, 400]})
    assert module.observed_capacity(_row("a", "m", 70.0, 20), _pol([])) == 0


def test_a_learned_limit_and_an_undeclared_capacity_are_left_alone(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _reliability(module, "a/m", {_day(0): [330, 309]})
    learned = _row("a", "m", 70.0, capacity=20, _capacity_learned=20)
    assert module.raise_capacity_by_observation(learned, _pol([])) is None
    undeclared = _row("a", "m", 70.0, capacity=0)
    assert module.raise_capacity_by_observation(undeclared, _pol([])) is None
