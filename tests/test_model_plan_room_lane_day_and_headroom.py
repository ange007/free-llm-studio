"""`model-plan`: a ROOM lane is not headed by a model whose day cannot carry a room, and the one-head-per-provider rule yields when
the shared provider has no headroom (rig-model-2026-10-06-a-room-lane-head-has-a-day-and-a-provider-has-headroom).

Measured 2026-10-06 on LXC 104: `review` (then a room lane; since 2026-10-22 a lane of few calls whose role lets a short allowance lead, tests/lane-needs-by-role.py in the core) was headed by a 20-requests-a-day model because the lane's own measured demand was 17 a day
(what its starved head had managed to serve), and `code` was pushed off the one Google model that clears the floor onto a model rated
11.2, while the floor warning said nothing fits. Fixtures only; no model or provider name is in the code under test.
"""
import json

import conftest

TIER = {"want": "quality", "request_tokens": 70000, "rating_category": "agentic", "min_quality": 60}


def _row(provider, id_, agentic, capacity, **extra):
    row = {
        "provider": provider, "id": id_, "quality": agentic - 10, "context": 200000, "latency": 900,
        "capacity": capacity, "free": True, "tool_call": True, "bench": None, "checked": None,
        "price_in": 0.0, "price_out": 0.0, "probe_slow": False, "categories": {"agentic": agentic},
    }
    row.update(extra)
    return row


def _pol(lanes):
    return {
        "enabled": ["nim", "groq", "google"], "paid": {}, "paid_tiers": [], "paid_fallback_only": [],
        "require_tool_calls": [], "midchain_unsafe": [], "capacity": {}, "model_capacity": {},
        "local_floor": "qwen3:4b", "chain_depth": 6, "deny": {}, "quality_relief": 10,
        "tiers": {lane: dict(TIER) for lane in lanes},
    }


def _usage(module, **calls):
    with open(module.USAGE, "w", encoding="utf-8") as fh:
        json.dump({"day": {"rows": [{"alias": a, "calls": n} for a, n in calls.items()]}}, fh)


def _fresh(module):
    module.BOOKED.clear()
    module.HEAD_COUNT.clear()
    getattr(module, "NO_HEADROOM", {}).clear()


def test_a_model_whose_day_cannot_carry_a_room_does_not_head_a_room_lane(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _usage(module, reasoning=10)                                  # measured demand of a lane led by a starved head
    tiny = _row("google", "tiny-day", 80.0, 20)               # rated highest, 20 requests a day
    steady = _row("nim", "steady", 72.0, 5000)
    pol = _pol(["reasoning"])
    picked, _full = module.plan_lane("reasoning", TIER, [tiny, steady], pol, usage_now={"reasoning": 10})
    ids = [m["id"] for m in picked]
    assert ids[0] == "steady", ids
    assert "tiny-day" in ids, "it stays a late fallback"
    assert module.head_blocked(tiny, "reasoning", pol) is True
    assert module.head_blocked(tiny, "review-static", pol) is False, "a single-shot lane may use it"


def test_the_room_bar_is_a_policy_setting_not_a_name(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _usage(module, reasoning=10)
    tiny = _row("google", "tiny-day", 80.0, 20)
    steady = _row("nim", "steady", 72.0, 5000)
    pol = _pol(["reasoning"])
    pol["room_lane_min_daily"] = 10
    picked, _full = module.plan_lane("reasoning", TIER, [tiny, steady], pol, usage_now={"reasoning": 10})
    assert picked[0]["id"] == "tiny-day"


def _two_lanes(module, first_demand):
    """`code` is planned first and books `first_demand` on its head's provider, then `review`."""
    _fresh(module)
    pol = _pol(["code", "reasoning"])
    taken = set()
    heads = {}
    for lane, demand in (("code", first_demand), ("reasoning", 17)):
        google = _row("google", "above-floor", 70.0, 500)
        low = _row("nim", "below-floor", 52.0, 50000)          # rated under the floor of 60
        picked, _full = module.plan_lane(lane, TIER, [google, low], pol, usage_now={lane: demand}, heads_taken=taken)
        heads[lane] = picked[0]["id"]
    return heads


def test_a_provider_with_no_headroom_does_not_get_a_second_room_lane_head(tmp_path, capsys):
    module = conftest.load_model_plan(tmp_path)
    heads = _two_lanes(module, first_demand=1954)              # 500 a day, 1954 already booked by the first lane
    out = capsys.readouterr().out
    assert heads["code"] == "above-floor"
    assert heads["reasoning"] == "below-floor", heads
    assert "has no headroom for another lane head" in out
    # the warning names the real reason, not "nothing fits"
    warning = [line for line in out.splitlines() if "[!!] reasoning" in line]
    assert warning and "share provider google, which has no headroom" in warning[0], warning
    assert "nothing that fits" not in warning[0]


def test_a_provider_with_headroom_keeps_sharing_its_head(tmp_path, capsys):
    module = conftest.load_model_plan(tmp_path)
    heads = _two_lanes(module, first_demand=50)                # 500 a day, 50 booked: 450 left covers the room bar (300)
    capsys.readouterr()
    assert heads == {"code": "above-floor", "reasoning": "above-floor"}, heads


def test_the_floor_warning_names_a_blocked_candidate_and_its_reason(tmp_path, capsys):
    module = conftest.load_model_plan(tmp_path)
    _fresh(module)
    _usage(module, reasoning=10)
    tiny = _row("google", "tiny-day", 80.0, 20)
    weak = _row("nim", "weak", 52.0, 50000)
    module.plan_lane("reasoning", TIER, [tiny, weak], _pol(["reasoning"]), usage_now={"reasoning": 10})
    out = capsys.readouterr().out
    warning = [line for line in out.splitlines() if "[!!] reasoning" in line]
    assert warning, out
    assert "20 requests/day cannot carry a room lane" in warning[0]


def test_two_plans_of_the_same_inputs_give_the_same_heads(tmp_path, capsys):
    module = conftest.load_model_plan(tmp_path)
    first = _two_lanes(module, first_demand=1954)
    second = _two_lanes(module, first_demand=1954)
    capsys.readouterr()
    assert first == second


# --- a room lane is headed only by a route with a fresh answer, and a live head is held through a swing -------------------------

import time as _time


def _health(module, **ok_window):
    """health.json with a fast-window answer count per `basket|model`; a route not listed has no record."""
    routes = {key.replace("__", "|"): {"ok_window": n, "ok_24h": n, "attempts_24h": n} for key, n in ok_window.items()}
    routes.setdefault("nim|filler", {"ok_window": 1})
    with open(module.HEALTH_FILE, "w", encoding="utf-8") as fh:
        json.dump({"version": 2, "windows": {"fast_minutes": 30}, "routes": routes}, fh)
    module._JSON_CACHE.pop(module.HEALTH_FILE, None)


def _probe(module, rows):
    with open(module.PROBE_STORE_FILE, "w", encoding="utf-8") as fh:
        json.dump(rows, fh)
    module._JSON_CACHE.pop(module.PROBE_STORE_FILE, None)


def test_a_route_with_no_fresh_answer_does_not_head_a_room_lane(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _fresh(module)
    _health(module, nim__steady=40)
    silent = _row("groq", "silent-but-rated-higher", 82.0, 5000)     # no traffic, no probe
    steady = _row("nim", "steady", 70.0, 5000)
    picked, _full = module.plan_lane("review", TIER, [silent, steady], _pol(["review"]), usage_now={"review": 10})
    ids = [m["id"] for m in picked]
    assert ids[0] == "steady", ids
    assert "silent-but-rated-higher" in ids, "it may sit deeper in the chain"
    assert module.answer_evidence(silent, _pol(["review"])) == ""


def test_a_probe_counts_only_while_fresh_and_only_if_it_answered(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _health(module)
    row = _row("nim", "probed", 70.0, 5000)
    pol = _pol(["review"])
    now = _time.time()
    _probe(module, {"nim|probed": {"ok": True, "ts": now - 3600}})
    assert module.answer_evidence(row, pol, now)
    _probe(module, {"nim|probed": {"ok": True, "ts": now - 25 * 3600}})
    assert module.answer_evidence(row, pol, now) == "", "older than the 24 h default"
    pol["head_evidence_hours"] = 30
    assert module.answer_evidence(row, pol, now), "the horizon is policy data"
    _probe(module, {"nim|probed": {"ok": False, "slow": True, "ts": now - 60}})
    assert module.answer_evidence(row, _pol(["review"]), now) == "", "a slow refusal is not an answer"
    _probe(module, {"nim|probed": {"ok": True, "unprobed": True, "ts": now - 60}})
    assert module.answer_evidence(row, _pol(["review"]), now) == "", "an unprobed placeholder is not an answer"


def test_a_quiet_half_hour_does_not_take_evidence_away_for_the_horizon(tmp_path, capsys):
    module = conftest.load_model_plan(tmp_path)
    _health(module, nim__busy=5)                                       # `quiet` has no answer in the fast window now
    busy, quiet = _row("nim", "busy", 70.0, 5000), _row("groq", "quiet", 70.0, 5000)
    pol = _pol(["review"])
    now = _time.time()
    old, ancient = _row("groq", "old", 70.0, 5000), _row("groq", "ancient", 70.0, 5000)
    with open(module.answer_seen_path(), "w", encoding="utf-8") as fh:
        json.dump({"routes": {module._route(quiet): now - 3600, module._route(old): now - 30 * 3600,
                              module._route(ancient): now - 50 * 3600}}, fh)      # the answer-seen store is keyed by the route as written
    assert module.answer_evidence(quiet, pol, now), "seen answering an hour ago stands for the 24 h horizon"
    assert module.answer_evidence(old, pol, now) == "", "thirty hours ago does not"
    module.write_answer_seen([busy], pol, now)
    seen = json.load(open(module.answer_seen_path()))["routes"]
    assert module._route(busy) in seen, seen
    assert module._route(quiet) in seen, "an earlier sighting is kept"
    assert module._route(old) in seen and module._route(ancient) not in seen, "dropped only past twice the horizon"
    capsys.readouterr()


def _latency(module, rows):
    """reliability.json's `_latency.deployments`: {route: p50/p95/n}."""
    with open(module.RELIABILITY, "w", encoding="utf-8") as fh:
        json.dump({"_latency": {"deployments": rows}}, fh)
    module._JSON_CACHE.pop(module.RELIABILITY, None)


def _late(module, route):
    import os
    path = os.path.join(os.path.dirname(module.gateway_store.CONFIG), "slow-routes.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"routes": {route: {"calls": 11, "slow": 11, "at": _time.time()}}}, fh)


def test_a_slow_route_that_answers_no_longer_heads_strong_or_code(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _fresh(module)
    _health(module, nim__slow_rated=20, groq__fast_unrated=20)
    slow = _row("nim", "slow_rated", 80.0, 5000)
    fast = _row("groq", "fast_unrated", 1.0, 5000)
    fast["quality"], fast["categories"] = None, {}                     # no rating: the floor is not shown
    steady = _row("nim", "steady", 66.0, 5000)
    _health(module, nim__slow_rated=20, groq__fast_unrated=20, nim__steady=20)
    _latency(module, {module._route_of(slow): {"n": 200, "p50": 90.0, "p95": 150.0}})
    pol = _pol(["strong", "code"])
    picked, _full = module.plan_lane("strong", TIER, [fast, slow], pol, usage_now={"strong": 10})
    assert picked[0]["id"] == "slow_rated", "nothing else may lead, so the slow route still serves"
    _fresh(module)
    picked, _full = module.plan_lane("strong", TIER, [slow, steady], pol, usage_now={"strong": 10})
    assert picked[0]["id"] == "steady", "a head that costs half the chain (p50 90 s, p95 150 s) does not lead strong: %s" % [m["id"] for m in picked]
    _fresh(module)
    picked, _full = module.plan_lane("code", TIER, [slow, steady], pol, usage_now={"code": 10})
    assert picked[0]["id"] == "steady", [m["id"] for m in picked]
    assert module.head_blocked(slow, "code", pol) and module.head_blocked(slow, "strong", pol)
    assert "slow_rated" in [m["id"] for m in picked], "it still sits in the chain"


def test_late_is_a_latency_fact_and_does_not_erase_the_evidence_of_answering(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _health(module, nim__slowpoke=20)
    slow = _row("nim", "slowpoke", 80.0, 5000)
    pol = _pol(["strong", "code"])
    _late(module, module._route(slow))          # model-refusals files a late route as written
    assert module.answer_evidence(slow, pol), "it answered"
    assert module.over_lane_bound(slow, "code", pol) is True
    assert module.over_lane_bound(slow, "strong", pol) is True, "a late route would cost a strong head half the chain"
    pol["tiers"]["strong"]["head_p95_seconds"] = 30
    assert module.over_lane_bound(slow, "strong", pol) is True, "the bound is the tier's own policy data"


def test_a_route_that_mostly_fails_is_not_evidence_that_it_answers(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _health(module)
    with open(module.HEALTH_FILE, "w", encoding="utf-8") as fh:
        json.dump({"windows": {"fast_minutes": 30}, "routes": {"nim|flaky": {"ok_window": 9, "attempts_window": 19}}}, fh)
    module._JSON_CACHE.pop(module.HEALTH_FILE, None)
    assert module.answer_evidence(_row("nim", "flaky", 80.0, 5000), _pol(["code"])) == ""


def test_a_planner_without_any_health_record_judges_nothing(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    assert module.answer_evidence(_row("nim", "x", 70.0, 5000), _pol(["review"])) is None


def _live(module, lane, row):
    module._PREVIOUS.clear()
    module._PREVIOUS["map"] = {lane: {module._route_of(row): 0}}


def test_a_head_under_the_floor_is_replaced_only_by_a_route_that_answers_and_the_replacement_stays(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _health(module, nim__old=30, groq__answering=12)
    old = _row("nim", "old", 20.0, 5000)                              # the live head, under the floor
    loud = _row("openrouter", "rated-80-silent", 80.0, 5000)     # no answer seen
    ok = _row("groq", "answering", 66.0, 5000)
    _live(module, "review", old)
    heads = []
    for _ in range(3):
        _fresh(module)
        picked, _full = module.plan_lane("review", TIER, [old, loud, ok], _pol(["review"]), usage_now={"review": 10}, heads_taken=set())
        heads.append(picked[0]["id"])
        _live(module, "review", picked[0])                             # the write installs it; the next pass reads it live
    assert heads == ["answering"] * 3, heads


def test_a_live_head_inside_the_margin_is_held_when_the_challenger_has_not_answered(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _health(module, nim__incumbent=30)
    incumbent = _row("nim", "incumbent", 70.0, 5000)
    challenger = _row("groq", "challenger", 73.0, 5000)               # silent
    _live(module, "review", incumbent)
    for _ in range(8):
        _fresh(module)
        picked, _full = module.plan_lane("review", TIER, [challenger, incumbent], _pol(["review"]), usage_now={"review": 10}, heads_taken=set())
        assert picked[0]["id"] == "incumbent"


def test_strong_head_bound_is_half_the_chain_and_a_typical_call_over_half_of_that_blocks_it(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _fresh(module)
    pol = _pol(["strong", "code"])
    assert module.lane_head_bound("strong", pol) == 120.0 and module.lane_head_bound("reasoning", pol) == 120.0
    steady = _row("groq", "steady", 66.0, 5000)
    always_slow = _row("nim", "always_slow", 66.0, 5000)
    _health(module, groq__steady=20, nim__always_slow=20)
    _latency(module, {module._route_of(steady): {"n": 200, "p50": 19.0, "p95": 110.0},
                      module._route_of(always_slow): {"n": 200, "p50": 70.0, "p95": 110.0}})
    assert module.over_lane_bound(steady, "strong", pol) is False
    assert module.over_lane_bound(always_slow, "strong", pol) is True, "p95 inside the bound, but a typical call over 60 s"
    assert module.over_lane_bound(always_slow, "code", pol) is True and module.over_lane_bound(steady, "code", pol) is True, "code: its own 60 s p95 bound"
    picked, _full = module.plan_lane("strong", TIER, [always_slow, steady], pol, usage_now={"strong": 10})
    assert picked[0]["id"] == "steady", [m["id"] for m in picked]
