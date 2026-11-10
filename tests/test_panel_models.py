"""`rigcore.panel.models.provider_models`: the one join behind the `/providers` card's fold «моделі (N)».

Fixtures hold a priced model, a free one, one with an unknown price, one whose tool calling is inherited, one a probe saw refuse, one whose
plan limit is 0 (not on this plan), one found only by the last part of its id, one in a lane and several in none, and a bare entry with
nothing but an id: every field may be missing or None and the join must say "unknown", never fail, never invent a lane or a price.
No provider is named in the code under test; the fixture provider is invented.
"""
import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
from rigcore.panel import models as pm

NOW = 1_800_000_000.0
ITEM = {"id": "acme", "allowance": "acme", "prefix": "acme/", "env": ["ACME_KEY"], "api_base": "https://api.acme.test/v1"}

CATALOG = [
    {"id": "m-priced", "quality": 80.0, "categories": {"agentic": 82.0, "coding": 60.5, "imputed": ["coding"]}, "context": 128000,
     "max_output": 8192, "price_in": 1.5, "price_out": 6.0, "free": False, "tool_call": True, "rating_source": "arena"},
    {"id": "m-free", "quality": 60.0, "context": 32000, "price_in": 0.0, "price_out": 0.0, "free": True, "tool_call": False},
    {"id": "m-unknown", "quality": 50.0, "context": 16000},
    {"id": "m-inherited", "quality": 40.0, "context": 8000, "tool_call": None, "tools_inherited_from": "elsewhere",
     "quality_inherited_from": "elsewhere", "context_inherited_from": "elsewhere"},
    {"id": "m-refused", "quality": 30.0, "free": True},
    {"id": "m-zero", "quality": 20.0},
    {"id": "v/m-tail", "quality": 10.0},
    {"id": "m-none"},
    {"quality": 99.0},                      # no id: not a model
    "garbage",
]
LIMITS = {"models": {
    "ACME_KEY|m-free": {"key": "ACME_KEY", "model": "m-free", "at": NOW - 100, "tools": True, "tools_at": NOW - 100, "usable": True},
    "ACME_KEY|m-refused": {"key": "ACME_KEY", "model": "m-refused", "at": NOW - 100, "tools": False, "tools_at": NOW - 100},
    "ACME_KEY|m-zero": {"key": "ACME_KEY", "model": "m-zero", "at": NOW - 100, "usable": False, "limits": {"requests": {"day": 0}}},
    "ACME_KEY|m-tail": {"key": "ACME_KEY", "model": "m-tail", "at": NOW - 100, "limits": {"requests": {"day": 100, "minute": 5}}},
    "OTHER_KEY|m-priced": {"key": "OTHER_KEY", "model": "m-priced", "at": NOW - 100, "tools": False, "tools_at": NOW - 100},
    "ACME_KEY|m-unknown": {"key": "ACME_KEY", "model": "m-unknown", "at": NOW - 40 * 86400, "usable": False},   # not believed any more
}}
PLAN = {"lanes": {"code": ["code", "code-fb1"], "plan": ["plan"]}, "why_none": None}
CONFIG = """\
model_list:
- model_name: code
  litellm_params:
    model: acme/m-priced
    api_base: https://api.acme.test/v1
    timeout: 120
  model_info:
    max_input_tokens: 1
- model_name: code-fb1
  litellm_params:
    model: acme/m-free
- model_name: plan
  litellm_params:
    model: acme/m-free
- model_name: bulk
  litellm_params:
    model: acme/m-unknown
- model_name: code
  litellm_params:
    model: other/m-unknown
- model_name: code
  litellm_params:
    model: acme/m-zero
    api_base: https://elsewhere.test/v1
router_settings:
  fallbacks: []
"""
HEALTH = {"acme|m-priced": {"basket": "acme", "model": "m-priced", "attempts_24h": 10, "ok_24h": 8, "p90": 12.5},
          "other|m-free": {"basket": "other", "model": "m-free", "attempts_24h": 99, "ok_24h": 0}}


def join(**over):
    args = dict(item=ITEM, catalog=CATALOG, limits_store=LIMITS, plan=PLAN, health=HEALTH,
                deployments=pm.deployments_of(CONFIG), now=NOW)
    args.update(over)
    out = pm.provider_models(**args)
    return out, {m["id"]: m for m in out["models"]}


def test_deployments_are_read_from_the_written_config_without_a_yaml_parser():
    deps = pm.deployments_of(CONFIG)
    assert [(d["lane"], d["route"]) for d in deps] == [
        ("code", "acme/m-priced"), ("code", "acme/m-free"), ("plan", "acme/m-free"), ("bulk", "acme/m-unknown"),
        ("code", "other/m-unknown"), ("code", "acme/m-zero")]
    assert deps[0]["api_base"] == "https://api.acme.test/v1" and deps[1]["api_base"] == ""
    assert pm.deployments_of(None) == [] and pm.deployments_of("") == []


def test_rows_are_best_quality_first_and_a_non_model_is_skipped():
    out, by_id = join()
    assert [m["id"] for m in out["models"]] == ["m-priced", "m-free", "m-unknown", "m-inherited", "m-refused", "m-zero", "v/m-tail", "m-none"]
    assert out["count"] == 8 and out["provider"] == "acme" and out["lanes_known"] is True
    assert by_id["m-priced"]["categories"] == {"agentic": 82.0, "coding": 60.5} and by_id["m-priced"]["imputed"] == ["coding"]
    assert by_id["m-priced"]["rating_source"] == "arena" and by_id["m-priced"]["context"] == 128000 and by_id["m-priced"]["max_output"] == 8192


def test_price_free_and_unknown_price_are_three_different_things():
    _out, by_id = join()
    assert (by_id["m-priced"]["free"], by_id["m-priced"]["price"]) == (False, {"in": 1.5, "out": 6.0})
    assert by_id["m-free"]["free"] is True
    # nothing stated is None, not free and not a price of zero: the page words it "unknown, counted as paid"
    assert (by_id["m-unknown"]["free"], by_id["m-unknown"]["price"]) == (None, None)
    # a catalogue that carries a `price` of its own (dict or number) is read as well
    _o, other = join(catalog=[{"id": "x", "price": {"input": 2, "output": 4}, "free": False}, {"id": "y", "price": 3}])
    assert other["x"]["price"] == {"in": 2, "out": 4} and other["y"]["price"] == {"in": 3, "out": None}


def test_tools_measured_outranks_a_statement_which_outranks_an_inherited_value():
    _out, by_id = join()
    assert by_id["m-free"]["tools"] == {"code": "measured", "from": None}, "a probe saw a tool call, whatever the catalogue says"
    assert by_id["m-refused"]["tools"] == {"code": "refused", "from": None}
    assert by_id["m-inherited"]["tools"] == {"code": "inherited", "from": "elsewhere"}
    assert by_id["m-priced"]["tools"] == {"code": "declared", "from": None}, "another provider's probe row is not this one's"
    assert by_id["m-unknown"]["tools"]["code"] == "unknown" and by_id["m-none"]["tools"]["code"] == "unknown"
    assert by_id["m-inherited"]["quality_from"] == "elsewhere" and by_id["m-inherited"]["context_from"] == "elsewhere"


def test_a_limit_of_zero_means_not_on_this_plan_and_learned_limits_carry_their_source():
    _out, by_id = join()
    zero = by_id["m-zero"]
    assert zero["unavailable"] is True and zero["usable"] is False
    assert zero["limits"] == [{"unit": "requests", "window": "day", "value": 0}]
    assert zero["limits_source"]["how"] == "429"
    tail = by_id["v/m-tail"]                       # found by the last part of its id
    assert tail["limits"] == [{"unit": "requests", "window": "day", "value": 100}, {"unit": "requests", "window": "minute", "value": 5}]
    assert tail["unavailable"] is False and tail["usable"] is None
    assert by_id["m-free"]["limits"] == [] and by_id["m-free"]["limits_source"]["how"] == "probe"
    # a row nobody confirmed for 30 days is not believed
    assert by_id["m-unknown"]["usable"] is None and by_id["m-unknown"]["limits_source"] is None


def test_lanes_come_from_the_written_deployments_and_a_model_in_none_gets_a_coded_reason():
    _out, by_id = join()
    assert by_id["m-priced"]["lanes"] == ["code"] and by_id["m-priced"]["in_lane"] and by_id["m-priced"]["why_none"] is None
    assert by_id["m-free"]["lanes"] == ["code", "plan"], "a fallback link counts for its lane, once"
    assert by_id["m-unknown"]["lanes"] == [] and by_id["m-unknown"]["why_none"] == {"code": "not_chosen", "vars": {}}, \
        "`bulk` is not one of the plan's lanes and `other/` is another provider's route"
    assert by_id["m-zero"]["lanes"] == [], "a deployment on another endpoint is not this provider's"
    assert by_id["m-zero"]["why_none"] == {"code": "plan_unavailable", "vars": {}}
    assert by_id["m-refused"]["why_none"] == {"code": "no_tools", "vars": {}}
    assert by_id["m-none"]["why_none"] == {"code": "no_rating", "vars": {}}


def test_a_provider_in_no_lane_gives_every_model_the_plans_own_reason():
    plan = {"lanes": {}, "why_none": {"code": "quota_spent", "vars": {"until": 5, "why": "monthly"}}}
    out, by_id = join(plan=plan)
    assert all(not m["in_lane"] for m in out["models"])
    assert by_id["m-priced"]["why_none"] == {"code": "quota_spent", "vars": {"until": 5, "why": "monthly"}}
    assert by_id["m-zero"]["why_none"]["code"] == "quota_spent"
    quiet, row = join(plan={"lanes": {}, "why_none": None})
    assert row["m-priced"]["why_none"] == {"code": "provider_in_none", "vars": {}} and quiet["lanes_known"] is True


def test_calls_failures_and_p90_are_the_routes_own_24_hours():
    _out, by_id = join()
    assert (by_id["m-priced"]["calls"], by_id["m-priced"]["failed"], by_id["m-priced"]["p90_s"]) == (10, 2, 12.5)
    assert (by_id["m-free"]["calls"], by_id["m-free"]["failed"], by_id["m-free"]["p90_s"]) == (0, 0, None), "another basket's route is not this one's"


def test_missing_sources_say_unknown_and_never_fail():
    out, _ = join(catalog=None, limits_store=None, plan=None, health=None, deployments=None)
    assert out == {"provider": "acme", "count": 0, "lanes_known": False, "models": []}
    out, by_id = join(limits_store=None, plan=None, health=None, deployments=None)
    assert out["lanes_known"] is False
    for row in by_id.values():
        assert row["lanes"] == [] and row["why_none"] is None and row["calls"] == 0 and row["limits"] == [] and row["usable"] is None
    # the plan lists lanes but the config was not handed over: no model is claimed to be "in none"
    out, by_id = join(deployments=None)
    assert out["lanes_known"] is False and by_id["m-unknown"]["why_none"] is None
    # a health file of the wrong shape, a limits store with junk rows, a registry entry with nothing in it
    out, _ = join(health=["x"], limits_store={"models": {"a": "junk", "b": None}}, item={})
    assert out["provider"] == "" and out["count"] == 8


# ------------------------------------------------------------------ the account's allowance kind (rig-model-2026-10-05)

def test_a_model_with_no_price_is_free_only_while_the_account_says_so():
    row = {"id": "m-unknown"}
    assert pm.settled_free({"id": "m", "free": False}, ITEM, free_account=True, now=NOW) == (False, "price"), "a priced model stays priced"
    assert pm.settled_free({"id": "m", "free": True}, ITEM, now=NOW) == (True, "price")
    assert pm.settled_free(row, ITEM, now=NOW) == (None, None), "nothing stated, nobody called the account free: unknown, and paid"
    assert pm.settled_free(row, ITEM, free_account=True, now=NOW) == (True, "account")
    kinds = {"ACME_KEY|m-unknown": {"kind": "paid", "at": NOW - 10}}
    assert pm.settled_free(row, ITEM, kinds, free_account=True, now=NOW) == (False, "learned"), "the account's own refusal outranks the policy"
    assert pm.settled_free({"id": "other/m-unknown"}, ITEM, kinds, free_account=True, now=NOW) == (False, "learned"), "the vendor path does not matter"
    old = {"ACME_KEY|m-unknown": {"kind": "paid", "at": NOW - 91 * 86400}}
    assert pm.settled_free(row, ITEM, old, free_account=True, now=NOW) == (True, "account"), "an old reading is not believed"
    assert pm.settled_free(row, ITEM, {"OTHER_KEY|m-unknown": {"kind": "paid", "at": NOW}}, free_account=True, now=NOW)[1] == "account"


def test_the_card_counts_free_and_paid_models_the_same_way_the_rows_do():
    catalog = [{"id": "a", "free": True}, {"id": "b", "free": False}, {"id": "c"}, "junk"]
    assert pm.price_split(catalog, ITEM, None, False, NOW) == {"free": 1, "paid": 2}, "the unpriced one is paid"
    assert pm.price_split(catalog, ITEM, None, True, NOW) == {"free": 2, "paid": 1}, "...unless the account is a free one"
    assert pm.price_split(None, ITEM) == {"free": 0, "paid": 0}
    out = pm.provider_models(ITEM, catalog[:3], free_account=True, now=NOW)
    assert [(m["id"], m["free"], m["free_from"]) for m in out["models"]] == [("a", True, "price"), ("b", False, "price"), ("c", True, "account")]


def test_a_route_under_the_generic_prefix_is_claimed_only_by_the_endpoint_it_names():
    shared = {"id": "plan", "prefix": "plan/", "route_prefix": "openai/", "api_base": "https://plan.test/v1"}
    deployments = [{"lane": "code", "route": "openai/m1", "api_base": "https://plan.test/v1"},
                   {"lane": "code", "route": "openai/m2", "api_base": "https://other.test/v1"},
                   {"lane": "code", "route": "openai/m3", "api_base": ""},
                   {"lane": "code", "route": "plan/m4", "api_base": ""}]
    assert pm.lanes_by_model(shared, deployments, {"code"}, {"openai"}) == {"m1": ["code"], "m4": ["code"]}


def test_a_subscriptions_models_are_prepaid_whatever_free_the_catalogue_stamped():
    # measured 2026-10-05: 36 models of a flat-rate subscription read "free, always available" while its switch, turned off, removed all 36
    catalog = [{"id": "a", "free": True, "price_in": 0.15}, {"id": "b", "free": False}, {"id": "c"}]
    assert pm.settled_free(catalog[0], ITEM, flat=True) == (False, "prepaid")
    assert pm.price_split(catalog, ITEM, None, True, NOW, flat=True) == {"free": 0, "paid": 0, "prepaid": 3}
    out = pm.provider_models(ITEM, catalog, free_account=True, now=NOW, flat=True)
    assert [(m["id"], m["free"], m["free_from"]) for m in out["models"]] == [(i, False, "prepaid") for i in "abc"]
    assert pm.price_split(catalog, ITEM, None, False, NOW) == {"free": 1, "paid": 2}, "a metered provider is untouched"


# ------------------------------------------------------------------ the planner's rules (model-plan settled_free, lane_policy.is_metered)

def test_a_metered_account_is_never_a_free_account_whatever_the_owners_list_holds():
    metered = dict(ITEM, free=False)
    billing = dict(ITEM, adapter={"quota": {"billing": "metered"}})
    row = {"id": "m-unknown"}
    for item in (metered, billing):
        assert pm.is_metered(item) is True
        assert pm.settled_free(row, item, free_account=True, now=NOW) == (None, None), "its unpriced rows are paid"
        assert pm.price_split([row, {"id": "z", "free": True}], item, None, True, NOW) == {"free": 1, "paid": 1}
    assert pm.is_metered(ITEM) is False and pm.is_metered(dict(ITEM, free=True)) is False and pm.is_metered(None) is False
    assert pm.settled_free(row, ITEM, free_account=True, now=NOW) == (True, "account"), "an unmarked account is still free by the owner's word"
    kinds = {"ACME_KEY|m-unknown": {"kind": "free", "at": NOW - 10}}
    assert pm.settled_free(row, metered, kinds, free_account=False, now=NOW) == (True, "learned"), "its own refusal still decides"


def test_a_row_a_subscription_includes_is_prepaid_unless_the_provider_stated_a_zero_price():
    included = {"id": "inc", "included": True}
    assert pm.settled_free(included, ITEM, free_account=True, now=NOW) == (False, "prepaid"), "priced class, even on a free account"
    assert pm.settled_free(dict(included, free=False), ITEM, now=NOW) == (False, "prepaid")
    assert pm.settled_free(dict(included, free=True), ITEM, now=NOW) == (True, "price"), "a stated zero is still free"
    catalog = [{"id": "a", "free": True}, included, {"id": "b"}]
    assert pm.price_split(catalog, ITEM, None, True, NOW) == {"free": 2, "paid": 1}, "the card counts it with the paid ones"
    out = pm.provider_models(ITEM, catalog, free_account=True, now=NOW)
    by = {m["id"]: (m["free"], m["free_from"]) for m in out["models"]}
    assert by["inc"] == (False, "prepaid") and by["b"] == (True, "account") and by["a"] == (True, "price")
