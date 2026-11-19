"""The prompt-cache share per served model (docs/TASKS rig-model-2026-10-18-prompt-cache-share-differs-by-model-from-zero-to-93-percent).

A room re-sends 30-47k tokens a step and the share a provider answers from its cache differs by model from 0 to 93%. `cache_share.py` is
the reader (one query over the spend log, summarised per served model) and `model-usage-json` writes it as `cache_share` in usage.json:

  * a zero-cache call is classed by the room's previous call: the same model had none either (the provider keeps no cache), the previous
    call was another model or there was none or it was long ago (the rig broke the prefix), or the previous call on this model hit (a
    replica missed);
  * a model that carries 5% of the tokens with over 30% of its calls at zero gets a cause, and only such a model does;
  * the planner breaks a tie between routes of EQUAL rating by the share a route delivers when the rig did not break its prefix
    (`held_share`), never above a rating (owner 2026-10-18), with no model or provider name in the rule, and orders nothing when
    nothing is measured;
  * the class counts only on a route whose price or limit is counted in tokens (`limits.token_bound`); a request-billed route, or a free
    one with no token limit, gets the middle class.
"""
import importlib.machinery
import importlib.util
import os
import re
import sys

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR


@pytest.fixture
def cs():
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    loader = importlib.machinery.SourceFileLoader("t_cache_share", os.path.join(LITELLM, "cache_share.py"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


def row(model, kind, calls, tokens, cached=0):
    return (model, kind, calls, tokens, cached)


# ------------------------------------------------------------------ the reader

def test_parse_reads_psql_output_and_drops_a_malformed_line(cs):
    text = "m1|hit|10|400000|300000\nm1|zero_switch|2|80000|0\nbroken line\nm2|nonsense|1|1|1\nm3|zero_miss|x|1|1\n\n"
    assert cs.parse(text) == [("m1", "hit", 10, 400000, 300000), ("m1", "zero_switch", 2, 80000, 0)]


def test_the_query_names_the_lanes_the_window_the_gap_and_cannot_break_the_psql_output(cs):
    text = cs.sql(["code", "re'view"], 168)
    assert "IN ('code','review')" in text, "a quote in a lane name cannot leave the literal"
    assert "interval '168 hours'" in text and "prompt_tokens > 20000" in text and "interval '10 minutes'" in text
    assert "status = 'success'" in text and "PARTITION BY room ORDER BY t" in text
    assert "|" not in text.replace("||", ""), "the output is split on |, so the query may not print one"
    assert "%" not in text, "model-usage-json formats its queries with %"
    for kind in cs.KINDS:
        assert kind in text


def test_fetch_is_none_when_the_log_cannot_be_read_and_the_section_says_why(cs):
    class Done:
        def __init__(self, code, out=""):
            self.returncode, self.stdout = code, out

    assert cs.fetch(["code"], runner=lambda *a, **k: Done(1)) is None
    assert cs.fetch([], runner=lambda *a, **k: Done(0)) is None, "no lane named is no question asked"

    def boom(*a, **k):
        raise OSError("no psql")
    assert cs.fetch(["code"], runner=boom) is None
    assert "error" in cs.section(["code"], runner=lambda *a, **k: Done(2))
    ok = cs.section(["code"], runner=lambda *a, **k: Done(0, "m|hit|3|90000|60000\n"))
    assert ok["models"][0]["model"] == "m" and ok["window_hours"] == 168 and ok["lanes"] == ["code"] and "error" not in ok


def test_the_room_lanes_are_the_loop_roles_not_a_list_of_names(cs):
    assert cs.agent_lanes({}) == ["code", "plan", "review", "reasoning", "strong"]
    pol = {"roles": {"triage": {"shape": "loop", "tools": True}, "plan": {"shape": "decisive"}}}
    assert cs.agent_lanes(pol) == ["code", "review", "reasoning", "strong", "triage"]
    # since core fa781282 the shipped `vision` row says `rooms: False` (an external agent's lane): a policy that only makes it a loop is still no room lane
    assert "vision" not in cs.agent_lanes({"roles": {"vision": {"shape": "loop", "tools": True}}})


# ------------------------------------------------------------------ the summary and the three causes

def test_each_cause_is_told_from_what_the_rooms_previous_call_says(cs):
    rows = [
        # never reports: no cache on any call, all after another call without one
        row("never", "zero_streak", 90, 4_000_000), row("never", "zero_gap", 10, 400_000),
        # the rig broke the prefix most of the time: switches and a resume
        row("switched", "hit", 40, 2_000_000, 1_500_000), row("switched", "zero_switch", 50, 2_500_000),
        row("switched", "zero_gap", 10, 500_000), row("switched", "zero_miss", 5, 200_000),
        # the cache missed in the middle of a room
        row("miss", "hit", 40, 2_000_000, 1_500_000), row("miss", "zero_miss", 45, 2_200_000), row("miss", "zero_streak", 5, 200_000),
    ]
    out = cs.summarise(rows)
    by = {m["model"]: m for m in out["models"]}
    assert by["never"]["cause"] == "provider_no_cache" and by["never"]["never_reports"] is True
    assert by["switched"]["cause"] == "rig_prefix" and by["switched"]["never_reports"] is False
    assert by["miss"]["cause"] == "replica_miss"
    assert by["switched"]["causes"]["zero_switch"] == 2_500_000 and by["switched"]["causes"]["zero_gap"] == 500_000
    assert by["never"]["cached_share"] == 0.0 and by["never"]["zero_share"] == 1.0
    assert out["models"][0]["model"] == "switched", "the most tokens first"


def test_only_a_model_with_a_real_share_of_the_tokens_and_many_zero_calls_gets_a_cause(cs):
    rows = [
        row("big_ok", "hit", 90, 9_000_000, 8_000_000), row("big_ok", "zero_miss", 10, 1_000_000),        # 10% zero: fine
        row("big_zero", "zero_streak", 50, 5_000_000), row("big_zero", "hit", 50, 5_000_000, 3_000_000),  # 50% zero: classified
        row("tiny_zero", "zero_streak", 4, 100_000),                                                   # 0.5% of the tokens: not
    ]
    by = {m["model"]: m for m in cs.summarise(rows)["models"]}
    assert "cause" not in by["big_ok"] and "cause" in by["big_zero"] and "cause" not in by["tiny_zero"]
    assert cs.summarise(rows, min_token_share=0.0)["models"][-1].get("cause"), "the thresholds are arguments, not constants in the loop"


def test_held_share_leaves_out_the_calls_the_rig_broke(cs):
    rows = [row("m", "hit", 80, 8_000_000, 6_000_000), row("m", "zero_switch", 20, 2_000_000)]
    m = cs.summarise(rows)["models"][0]
    assert m["cached_share"] == 0.6, "of all tokens"
    assert m["held_share"] == 0.75 and m["held_calls"] == 80, "of the tokens the rig left alone"
    assert m["token_share"] == 1.0 and m["zero_share"] == 0.2


def test_an_empty_log_is_an_empty_summary_not_a_crash(cs):
    assert cs.summarise([]) == {"calls": 0, "tok_in": 0, "models": []}


# ------------------------------------------------------------------ what the planner reads

def test_held_class_is_coarse_and_an_unmeasured_route_is_the_middle(cs):
    def r(share, calls=500):
        return {"held_share": share, "held_calls": calls}
    assert [cs.held_class(r(s)) for s in (0.0, 0.19, 0.2, 0.55, 0.8, 1.0)] == [0, 0, 1, 2, 4, 4]
    assert cs.held_class(None) == cs.HELD_UNKNOWN == 2
    assert cs.held_class(r(0.99, calls=10)) == cs.HELD_UNKNOWN, "ten calls are not evidence"
    assert cs.held_class(r(None)) == cs.HELD_UNKNOWN


def test_row_of_finds_a_route_by_either_spelling(cs):
    snap = {"models": [{"model": "a/x"}, {"model": "b/x"}]}
    assert cs.row_of(snap, ("zzz/x", "b/x")) == {"model": "b/x"}
    assert cs.row_of(snap, ("c/x",)) is None and cs.row_of(None, ("a/x",)) is None and cs.row_of({"models": "bad"}, ("a/x",)) is None


def _rated(mid, rating, held):
    return {"provider": "acme", "id": mid, "quality": rating, "categories": {"coding": rating}, "_held": held}


@pytest.fixture
def ordering(tmp_path, monkeypatch):
    """`modelplan.ordering` with the evidence it reads stubbed in the modules that own it (the shim-exit ratchet counts patches made on
    the planner module itself; a new test patches the owner)."""
    conftest.load_model_plan(tmp_path)
    mod, evidence = sys.modules["modelplan.ordering"], sys.modules["modelplan.evidence"]
    monkeypatch.setattr(mod, "head_blocked", lambda *a, **k: False)
    monkeypatch.setattr(mod, "lead_penalty", lambda *a, **k: 0)
    monkeypatch.setattr(mod, "tail_of", lambda *a, **k: 0)
    monkeypatch.setattr(evidence, "cache_held_class", lambda r: r.get("_held", 2))
    return mod


@pytest.mark.parametrize("gap", [0.5, 2.0, 4.9])
def test_a_better_cache_never_lifts_a_lower_rated_route_over_a_higher_one(ordering, gap):
    """Owner 2026-10-18: we must not make better models lose their place. The cache class is below the rating, by any gap."""
    pol = {"tiers": {"review": {}}}
    high_cold, low_warm = _rated("high_cold", 80 + gap, 0), _rated("low_warm", 80, 4)
    assert [r["id"] for r in ordering.head_order("review", [low_warm, high_cold], pol)] == ["high_cold", "low_warm"]
    rate = lambda r: r["quality"]                                    # noqa: E731
    assert [r["id"] for r in ordering.banded([high_cold, low_warm], rate)] == ["high_cold", "low_warm"], "the planner's own order stands"
    assert [r["id"] for r in ordering.banded([low_warm, high_cold], rate)] == ["low_warm", "high_cold"], "banded never reorders unequal ratings"


def test_two_routes_of_equal_rating_go_by_cache_class_and_a_route_outside_the_band_is_not_helped(ordering):
    pol = {"tiers": {"review": {}}}
    cold, warm, middle, far = _rated("cold", 80, 0), _rated("warm", 80, 4), _rated("middle", 80, 2), _rated("far", 60, 4)
    order = [r["id"] for r in ordering.head_order("review", [cold, middle, warm, far], pol)]
    assert order == ["warm", "middle", "cold"], "equal ratings: the class decides; a route outside the band does not lead"
    rate = lambda r: r["quality"]                                    # noqa: E731
    assert [r["id"] for r in ordering.banded([cold, middle, warm, far], rate)] == ["warm", "middle", "cold", "far"]
    same = [_rated("a", 80, 2), _rated("b", 80, 2)]
    assert [r["id"] for r in ordering.banded(same, rate)] == ["a", "b"], "equal class: the planner's own order"


def test_a_higher_rating_in_the_window_that_stood_behind_stays_behind_in_banded(ordering):
    """`banded` keeps the planner's order inside the window; the cache only separates rows that rate equal."""
    rate = lambda r: r["quality"]                                    # noqa: E731
    first, second_equal_warm, third_higher = _rated("first", 80, 0), _rated("second", 80, 4), _rated("third", 82, 4)
    assert [r["id"] for r in ordering.banded([first, second_equal_warm, third_higher], rate)] == ["second", "first", "third"]


def test_with_nothing_measured_the_planners_own_order_stands(ordering):
    a, b, c = _rated("a", 80, 2), _rated("b", 79, 2), _rated("c", 78, 2)
    rate = lambda r: r["quality"]                                    # noqa: E731
    assert [r["id"] for r in ordering.banded([b, a, c], rate)] == ["b", "a", "c"]
    assert [r["id"] for r in ordering.head_order("review", [b, a, c], {"tiers": {"review": {}}})][0] == "a", "the rating decides, as before"


def test_the_planner_reads_the_figure_from_usage_json_by_route(tmp_path, monkeypatch):
    import json
    conftest.load_model_plan(tmp_path)                                # the real evidence module, nothing stubbed
    usage = tmp_path / "usage.json"
    usage.write_text(json.dumps({"cache_share": {"models": [
        {"model": "acme/m1", "held_share": 0.9, "held_calls": 400}, {"model": "acme/m2", "held_share": 0.05, "held_calls": 400}]}}))
    evidence = sys.modules["modelplan.evidence"]
    monkeypatch.setattr(evidence._settings, "USAGE", str(usage))
    monkeypatch.setattr(evidence.provider_map, "route_prefix", lambda provider: "acme/")      # no registry entry proves `acme`: the route as written is its key
    evidence._state._JSON_CACHE.clear()
    assert evidence.cache_held_class({"provider": "acme", "id": "m1", "_token_bound": True}) == 4
    assert evidence.cache_held_class({"provider": "acme", "id": "m2", "_token_bound": True}) == 0
    assert evidence.cache_held_class({"provider": "acme", "id": "unknown", "_token_bound": True}) == 2
    # where a cached prefix saves nothing (not token-bound, or never stamped) the figure is not read: the middle class
    assert evidence.cache_held_class({"provider": "acme", "id": "m1", "_token_bound": False}) == 2
    assert evidence.cache_held_class({"provider": "acme", "id": "m2"}) == 2
    evidence._state._JSON_CACHE.clear()


# ------------------------------------------------------------------ cache counts only where it saves something (token_bound)

@pytest.fixture
def limits(tmp_path):
    conftest.load_model_plan(tmp_path)
    return sys.modules["modelplan.limits"]


def test_a_per_token_price_makes_a_route_token_bound(limits):
    assert limits.token_bound({"provider": "acme", "id": "m", "price_in": 0.4}, {}) is True
    assert limits.token_bound({"provider": "acme", "id": "m", "price_in": 0, "price_out": 1.2}, {}) is True
    assert limits.token_bound({"provider": "acme", "id": "m", "purse_in": 0.4}, {}) is True, "a subscription's purse is debited per token"
    assert limits.token_bound({"provider": "acme", "id": "m", "input_cost_per_token": 4e-7}, {}) is True
    assert limits.token_bound({"provider": "acme", "id": "m", "price_in": 0, "price_out": 0, "free": True}, {}) is False


def test_a_token_limit_makes_a_route_token_bound_whichever_source_names_it(limits):
    item = {"provider": "acme", "id": "m", "free": True, "price_in": 0}
    assert limits.token_bound(item, {"provider_tpm": {"acme": 6000}}) is True, "tpm of the provider"
    assert limits.token_bound(item, {"model_tpm": {"m": 250000}}) is True, "tpm of the model"
    assert limits.token_bound(item, {"model_limits": {"acme": {"m": {"rpm": 10, "tpm": 8000}}}}) is True
    assert limits.token_bound(item, {}, learned={"limits": {"tokens": {"minute": 8000}}}) is True, "a learned token limit"
    assert limits.token_bound(item, {}, tier_limits={"rpm": 20, "rpd": 20, "tpd": 200000}) is True, "a free tier's tokens a day"


def test_a_route_limited_per_request_or_free_with_no_token_limit_is_not_token_bound(limits):
    item = {"provider": "acme", "id": "m", "free": True, "price_in": 0}
    assert limits.token_bound(item, {"provider_rpm": {"acme": 30}}) is False, "rpm only"
    assert limits.token_bound(item, {"model_limits": {"acme": {"m": {"rpm": 10}}}, "capacity": {"acme": 1000}}) is False
    assert limits.token_bound(item, {}, learned={"limits": {"requests": {"day": 20, "minute": 5}}}) is False, "requests a day"
    assert limits.token_bound(item, {}, tier_limits={"rpm": 20, "rpd": 1000}) is False, "a free tier in requests"
    assert limits.token_bound(item, {}, learned={"limits": {"tokens": {"day": 0}}}) is False, "a zero is no limit to save against"
    assert limits.token_bound({"provider": "acme", "id": "m", "free": True}, {}) is False, "free, nothing known about its limits"
    assert limits.token_bound({"provider": "acme", "id": "m"}, None) is False


def test_a_route_with_request_and_token_limits_is_token_bound(limits):
    item = {"provider": "acme", "id": "m", "free": True, "price_in": 0}
    pol = {"provider_rpm": {"acme": 30}, "provider_tpm": {"acme": 60000}}
    assert limits.token_bound(item, pol, learned={"limits": {"requests": {"day": 500}}}) is True


def test_an_account_meter_counts_tokens_only_in_a_unit_that_does(limits):
    item = {"provider": "acme", "id": "m", "free": True, "price_in": 0}
    assert limits.token_bound(item, {}, units={"neurons"}) is True
    for unit in ("requests", "usd", "percent", "magicubes", "something-new", ""):
        assert limits.token_bound(item, {}, units={unit}) is False, "an unknown unit is not token-bound: %r" % unit
    assert limits.token_bound(item, {}, units=()) is False
    assert limits.token_bound(item, {}, units={"requests", "neurons"}) is True


def test_every_unit_the_registry_meters_in_has_a_stated_choice(limits):
    import json

    def units(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "unit" and isinstance(value, str):
                    yield value
                yield from units(value)
        elif isinstance(node, list):
            for value in node:
                yield from units(value)
    with open(os.path.join(LITELLM, "providers-registry.json"), encoding="utf-8") as fh:
        found = set(units(json.load(fh)))
    assert found and found <= set(limits.UNIT_COUNTS_TOKENS), "a new unit needs a decision in limits.UNIT_COUNTS_TOKENS: %s" % sorted(found - set(limits.UNIT_COUNTS_TOKENS))


def test_meter_units_read_the_accounts_quota_windows(tmp_path):
    conftest.load_model_plan(tmp_path)
    quota, state = sys.modules["modelplan.quota"], sys.modules["modelplan.state"]
    state.QUOTA_ROWS.update({"acme": {"windows": [{"kind": "daily", "unit": "neurons"}, {"kind": "free band"}, "junk"]}})
    assert quota.meter_units("acme") == {"neurons", "requests"}, "a window with no unit counts requests"
    assert quota.meter_units("nobody") == set()


def _real_cache_ordering(tmp_path, monkeypatch, held):
    """`modelplan.ordering` over the real `cache_held_class` and a usage.json that gives each model id its held share."""
    import json
    conftest.load_model_plan(tmp_path)
    mod, evidence = sys.modules["modelplan.ordering"], sys.modules["modelplan.evidence"]
    usage = tmp_path / "usage.json"
    usage.write_text(json.dumps({"cache_share": {"models": [
        {"model": "acme/%s" % mid, "held_share": share, "held_calls": 400} for mid, share in held.items()]}}))
    monkeypatch.setattr(evidence._settings, "USAGE", str(usage))
    monkeypatch.setattr(evidence.provider_map, "route_prefix", lambda provider: "acme/")      # no registry entry proves `acme`: the route as written is its key
    monkeypatch.setattr(mod, "head_blocked", lambda *a, **k: False)
    monkeypatch.setattr(mod, "lead_penalty", lambda *a, **k: 0)
    monkeypatch.setattr(mod, "tail_of", lambda *a, **k: 0)
    evidence._state._JSON_CACHE.clear()
    return mod


def test_on_a_rating_tie_only_a_token_bound_route_is_ranked_by_its_cache(tmp_path, monkeypatch):
    """The real chain from the row's data to the order: stamp `_token_bound` as `preview.build_pool` does, then `head_order`."""
    mod = _real_cache_ordering(tmp_path, monkeypatch, {"priced_cold": 0.05, "priced_warm": 0.9, "requests_warm": 0.9, "free_warm": 0.9})
    limits = sys.modules["modelplan.limits"]
    pol = {"tiers": {"review": {}}, "provider_rpm": {"acme": 30}}
    rows = [
        {"provider": "acme", "id": "priced_cold", "price_in": 0.5, "price_out": 1.0},
        {"provider": "acme", "id": "requests_warm", "free": True, "price_in": 0, "capacity": 800},      # a request band
        {"provider": "acme", "id": "free_warm", "free": True},                                         # free, no limit information
        {"provider": "acme", "id": "priced_warm", "price_in": 0.5, "price_out": 1.0},
    ]
    for r in rows:
        r.update(quality=80, categories={"coding": 80})
        r["_token_bound"] = limits.token_bound(r, pol)
    assert [r["_token_bound"] for r in rows] == [True, False, False, True]
    order = [r["id"] for r in mod.head_order("review", rows, pol)]
    assert order == ["priced_warm", "requests_warm", "free_warm", "priced_cold"], "warm token-bound first, the neutral two in the planner's order, the cold one last"
    rate = lambda r: r["quality"]                                    # noqa: E731
    assert [r["id"] for r in mod.banded(rows, rate)][0] == "priced_warm"
    evidence = sys.modules["modelplan.evidence"]
    assert [evidence.cache_held_class(r) for r in rows] == [0, 2, 2, 4]


def test_a_better_rated_token_bound_route_with_a_cold_cache_keeps_its_lead_over_the_real_figure(tmp_path, monkeypatch):
    mod = _real_cache_ordering(tmp_path, monkeypatch, {"best": 0.0, "worse": 0.95})
    rows = [{"provider": "acme", "id": "worse", "price_in": 0.5, "quality": 80.0, "categories": {"coding": 80.0}, "_token_bound": True},
            {"provider": "acme", "id": "best", "price_in": 0.5, "quality": 80.5, "categories": {"coding": 80.5}, "_token_bound": True}]
    assert [r["id"] for r in mod.head_order("review", rows, {"tiers": {"review": {}}})] == ["best", "worse"]


def test_preview_stamps_the_flag_the_cache_class_reads():
    text = open(os.path.join(LITELLM, "modelplan", "preview.py"), encoding="utf-8").read()
    assert 'm["_token_bound"] = _limits.token_bound(' in text


# ------------------------------------------------------------------ where it is written and shown, and what it never names

def test_usage_json_carries_the_section_and_the_panel_shows_it():
    writer = open(os.path.join(LITELLM, "model-usage-json"), encoding="utf-8").read()
    assert '"cache_share": cache_share_section(rules)' in writer
    dash = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "pages", "dash.html"), encoding="utf-8").read()
    assert dash.count("colCache:") == 2 and dash.count("cacheTip:") == 2, "both languages"
    assert "data.cache_share" in dash and "t(\"colCache\")" in dash


def test_the_files_name_no_provider_and_no_model():
    text = open(os.path.join(LITELLM, "cache_share.py"), encoding="utf-8").read()
    assert not re.search(r"nemotron|nvidia|openrouter|gemini|mistral|glm|kimi|step-5|cohere", text, re.I)
