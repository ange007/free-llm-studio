"""The lane rules `model-plan` resolves once per run (docs/plans/PLAN-code-lane-by-coding-evidence.md, first version):

  - `code` is judged on the coding rating, `review` and `reasoning` on the general one;
  - the floor of those lanes is a quantile of the pool that passes the HARD checks only (no circularity), never excludes every route,
    and is absent (nothing refused) when the pool is too small to be a distribution;
  - a route that served a merged room on `code` is a candidate below the floor, by ROUTE not by bare model name, and never the head;
    a stale or missing outcomes file is no evidence;
  - every room lane needs a window (context and per-request cap) of at least the room window; the lanes that are not room lanes are untouched.

Fixtures only: fixture rows, a fixture policy, files under tmp_path - never `/etc/litellm/*`.
"""
import json
import time

import conftest

ROOM_WINDOW = 70000


def _row(provider, id_, coding=None, overall=None, context=200000, **extra):
    row = {
        "provider": provider, "id": id_, "quality": overall if overall is not None else coding, "context": context, "latency": 900,
        "capacity": 5000, "free": True, "tool_call": True, "bench": None, "checked": None,
        "price_in": 0.0, "price_out": 0.0, "probe_slow": False,
        "categories": ({"coding": coding} if coding is not None else {}),
    }
    row.update(extra)
    return row


def _pol(**overrides):
    pol = {
        "enabled": ["nim", "groq", "openrouter"], "paid": {}, "paid_tiers": [], "paid_fallback_only": [],
        "require_tool_calls": ["code", "review", "reasoning"], "midchain_unsafe": [], "capacity": {}, "model_capacity": {},
        "local_floor": "qwen3:4b", "chain_depth": 6, "deny": {}, "quality_relief": 10, "min_context": 25000,
        "tiers": {"code": {"want": "quality"}, "review": {"want": "quality"}, "reasoning": {"want": "balance"}},
    }
    pol.update(overrides)
    return pol


def _module(tmp_path, monkeypatch, window=ROOM_WINDOW):
    module = conftest.load_model_plan(tmp_path)
    monkeypatch.setattr(module.provider_map, "route_prefix", lambda provider: {"nim": "nvidia_nim/", "openrouter": "openrouter/"}.get(provider, ""))
    if window is not None:
        with open(module.ROOM_WINDOW_FILE, "w", encoding="utf-8") as fh:
            json.dump({"condenser_ceiling": window, "written": time.time()}, fh)
    return module


def _outcomes(module, routes, written=None, lane="code"):
    cells = {route: {"n": 1.0, "merged": 1.0, "rooms": 1, "merged_rooms": merged, "left_rooms": 0} for route, merged in routes.items()}
    with open(module.OUTCOMES_FILE, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "written": time.time() if written is None else written,
                   "since": {"lane_routes": {lane: cells}}}, fh)


# 1. the category is chosen once, in code ------------------------------------------------------------------

def test_code_is_judged_on_coding_and_review_and_reasoning_on_the_general_rating(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    pol = _pol()
    rows = [_row("nim", "m%d" % n, coding=40.0 + n, overall=80.0 - n) for n in range(6)]
    module.resolve_lane_rules(rows, pol, pol["tiers"])
    tiers = pol["tiers"]
    assert [tiers[lane]["rating_category"] for lane in ("code", "review", "reasoning")] == ["coding", "overall", "overall"]
    row = rows[0]
    assert module.published_rating(row, "code", tiers["code"]) == 40.0
    assert module.published_rating(row, "review", tiers["review"]) == 80.0
    assert module.rating_of(dict(row), "code", tiers["code"])[0] == 40.0          # the two rating functions read the same resolved value
    assert module.rating_of(dict(row), "reasoning", tiers["reasoning"])[0] == 80.0


# 2. the floor ----------------------------------------------------------------------------------------------

def test_the_floor_is_a_quantile_of_the_pool_that_passes_the_hard_checks_only(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    pol = _pol()
    good = [_row("nim", "m%d" % n, coding=20.0 + 10 * n, overall=50.0 + 5 * n) for n in range(5)]      # coding 20..60, overall 50..70
    short = _row("nim", "short-window", coding=99.0, overall=99.0, context=40000)                     # fails the hard check: window
    benched = _row("nim", "failed-bench", coding=98.0, overall=98.0, bench=1)                          # fails the hard check: our own benchmark
    module.resolve_lane_rules(good + [short, benched], pol, pol["tiers"])
    assert pol["tiers"]["code"]["min_quality"] == 30.0          # the 0.25 quantile of 20,30,40,50,60: the 99s are not in the pool
    assert pol["tiers"]["review"]["min_quality"] == 60.0        # the median of 50..70: higher than the code floor
    assert pol["tiers"]["reasoning"]["min_quality"] == 60.0
    assert pol["tiers"]["code"]["request_tokens"] == ROOM_WINDOW
    assert "derived 30" in module.FLOORS["code"]


def test_the_floor_does_not_depend_on_who_clears_the_old_constant_it_is_not_circular(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    weak = [_row("nim", "w%d" % n, coding=10.0 + n, overall=10.0 + n) for n in range(6)]               # everything is under any old floor of 55/60
    pol = _pol()
    module.resolve_lane_rules(weak, pol, pol["tiers"])
    floor = pol["tiers"]["code"]["min_quality"]
    assert 10.0 < floor < 16.0
    heads = [m for m in weak if module.quality_class(m, "code", pol["tiers"]["code"]) == 0]
    assert heads, "a floor that rules out every route would leave the lane without a head"
    picked, _full = module.plan_lane("code", pol["tiers"]["code"], weak, pol)
    assert picked and module.published_rating(picked[0], "code", pol["tiers"]["code"]) >= floor


def test_a_pool_too_small_to_be_a_distribution_gets_no_floor_and_refuses_nothing(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    pol = _pol()
    rows = [_row("nim", "a", coding=30.0), _row("nim", "b", coding=70.0)]
    module.resolve_lane_rules(rows, pol, pol["tiers"])
    assert "min_quality" not in pol["tiers"]["code"]
    assert "no derived floor" in module.FLOORS["code"]
    assert all(module.eligible(dict(m), pol["tiers"]["code"], pol, "code") for m in rows)


def test_a_floor_the_policy_pins_is_left_alone(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    pol = _pol()
    pol["tiers"]["code"]["min_quality"] = 55
    rows = [_row("nim", "m%d" % n, coding=20.0 + 10 * n) for n in range(5)]
    module.resolve_lane_rules(rows, pol, pol["tiers"])
    assert pol["tiers"]["code"]["min_quality"] == 55 and "code" not in module.DERIVED_FLOOR
    assert "pinned" in module.FLOORS["code"]


def test_a_derived_floor_gets_no_quality_relief(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    pol = _pol()
    rows = [_row("nim", "m%d" % n, coding=20.0 + 10 * n, overall=50.0 + 5 * n) for n in range(5)]
    module.resolve_lane_rules(rows, pol, pol["tiers"])
    floor = pol["tiers"]["code"]["min_quality"]
    under = _row("nim", "just-under", coding=floor - 5.0)           # inside the old 10-point relief; the hard checks pass
    assert not module.eligible(dict(under), pol["tiers"]["code"], pol, "code")
    pol["tiers"]["plan"] = {"want": "quality", "min_quality": floor}        # a lane with a constant floor keeps the relief
    assert module.eligible(dict(under), pol["tiers"]["plan"], pol, "plan")


# 3. admission by evidence ----------------------------------------------------------------------------------

def _pool():
    return [_row("nim", "strong-%d" % n, coding=60.0 + n, overall=70.0) for n in range(4)]


def test_a_route_with_a_merged_room_on_code_is_in_the_chain_below_the_floor_but_not_the_head(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    pol = _pol()
    weak_nim = _row("nim", "weak-coder", coding=15.0)
    weak_or = _row("openrouter", "weak-coder:free", coding=15.0)                 # the same model at another provider: no evidence for it
    _outcomes(module, {"nvidia_nim/weak-coder": 2})
    rows = _pool() + [weak_nim, weak_or]
    module.resolve_lane_rules(rows, pol, pol["tiers"])
    tier = pol["tiers"]["code"]
    assert module.eligible(dict(weak_nim), tier, pol, "code")
    assert not module.eligible(dict(weak_or), tier, pol, "code"), "evidence is by route, not by the bare model name"
    picked, _full = module.plan_lane("code", tier, rows, pol)
    ids = [(m["provider"], m["id"]) for m in picked]
    assert ("nim", "weak-coder") in ids and ("openrouter", "weak-coder:free") not in ids
    assert picked[0]["id"].startswith("strong-"), "a route under the floor never leads while a route over it can"
    assert module.evidence_note(weak_nim, "code") and not module.evidence_note(weak_or, "code")


def test_the_free_suffix_does_not_split_a_route(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    pol = _pol()
    _outcomes(module, {"openrouter/weak-coder:free": 1})
    weak = _row("openrouter", "weak-coder:free", coding=15.0)
    module.resolve_lane_rules(_pool() + [weak], pol, pol["tiers"])
    assert module.eligible(dict(weak), pol["tiers"]["code"], pol, "code")


def test_a_stale_missing_or_other_lane_outcomes_file_is_no_evidence(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    pol = _pol()
    weak = _row("nim", "weak-coder", coding=15.0)
    for written in (time.time() - 25 * 3600,):
        _outcomes(module, {"nvidia_nim/weak-coder": 3}, written=written)
        module.resolve_lane_rules(_pool() + [weak], pol, pol["tiers"])
        assert not module.eligible(dict(weak), pol["tiers"]["code"], pol, "code"), "older than a day"
    _outcomes(module, {"nvidia_nim/weak-coder": 3}, written=time.time() - 3600)
    module.resolve_lane_rules(_pool() + [weak], pol, pol["tiers"])
    assert module.eligible(dict(weak), pol["tiers"]["code"], pol, "code"), "an hour old is fresh"
    _outcomes(module, {"nvidia_nim/weak-coder": 3}, lane="review")
    module.resolve_lane_rules(_pool() + [weak], pol, pol["tiers"])
    assert not module.eligible(dict(weak), pol["tiers"]["code"], pol, "code"), "a merged room on another lane is not evidence for this one"
    import os
    os.remove(module.OUTCOMES_FILE)
    module.resolve_lane_rules(_pool() + [weak], pol, pol["tiers"])
    assert module.EVIDENCE["code"] == {} and not module.eligible(dict(weak), pol["tiers"]["code"], pol, "code")


def test_evidence_does_not_bypass_the_hard_checks(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    pol = _pol()
    _outcomes(module, {"nvidia_nim/tiny-window": 5})
    tiny = _row("nim", "tiny-window", coding=15.0, context=30000)
    module.resolve_lane_rules(_pool() + [tiny], pol, pol["tiers"])
    assert not module.eligible(dict(tiny), pol["tiers"]["code"], pol, "code")


# 4. the room window ----------------------------------------------------------------------------------------

def test_every_room_lane_needs_the_room_window_in_context_and_in_the_per_request_cap(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    pol = _pol(model_request_cap={"capped-model": 8000}, provider_request_cap={"groq": 7000})
    pol["tiers"]["strong"] = {"want": "quality"}
    pol["tiers"]["fast"] = {"want": "speed", "request_tokens": 6000}
    rows = [_row("nim", "roomy", coding=50.0), _row("nim", "window-65k", coding=50.0, context=65000),
            _row("nim", "capped-model", coding=50.0), _row("groq", "groq-big", coding=50.0)]
    module.resolve_lane_rules(rows, pol, pol["tiers"])
    for lane in ("code", "review", "reasoning", "strong"):
        tier = pol["tiers"][lane]
        assert tier["request_tokens"] == ROOM_WINDOW, lane
        ok = [m["id"] for m in rows if module.eligible(dict(m), tier, pol, lane)]
        assert ok == ["roomy"], (lane, ok)           # 65k of context, an 8k model cap and a 7k provider cap all fall short
    fast = pol["tiers"]["fast"]
    assert fast["request_tokens"] == 6000 and module.eligible(dict(rows[3]), fast, pol, "fast"), "a short-prompt lane is not a room lane"


def test_the_room_window_is_the_condenser_ceiling_never_under_the_canvas_minimum(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch, window=None)
    pol = _pol()
    assert module.room_window(pol) == max(module.CANVAS_MIN_WINDOW, module.step_tokens(pol))      # nothing published: the measured step
    with open(module.ROOM_WINDOW_FILE, "w", encoding="utf-8") as fh:
        json.dump({"condenser_ceiling": 70000}, fh)
    assert module.room_window(pol) == 70000
    with open(module.ROOM_WINDOW_FILE, "w", encoding="utf-8") as fh:
        json.dump({"condenser_ceiling": 9000}, fh)
    assert module.room_window(pol) == module.CANVAS_MIN_WINDOW
    pol["canvas_min_window"] = 20000
    assert module.room_window(pol) == 20000


def test_last_chance_follows_the_window_and_lead_stays_single_shot(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    pol = _pol()
    assert module.last_chance_tier(pol)["request_tokens"] == ROOM_WINDOW
    assert module.LEAD_TIER["request_tokens"] == 80000
    pol["tiers"]["review-static"] = {"want": "quality", "request_tokens": 128000}
    pol["tiers"]["condense"] = {"want": "speed", "request_tokens": 4000, "tool_calls": False}
    module.resolve_lane_rules([], pol, pol["tiers"])
    assert pol["tiers"]["review-static"]["request_tokens"] == 128000 and pol["tiers"]["condense"]["request_tokens"] == 4000
