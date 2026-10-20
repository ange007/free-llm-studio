"""`lane_policy.recommend_for`: which lanes a provider's free models and its priced models should be offered to, from what the gateway
knows - the ONE recommender (stable lanes S3: the panel's copy, `rigcore.panel.recommend`, is deleted; `provider-state` publishes this
one's answer for the card and `provider-apply` writes it into a class nobody chose).

One rule, no provider named (the fixture provider is invented). The cases the owner named: a scarce allowance with strong models, a large
allowance with medium ones, priced models that are among the strongest, weak models - and an owner's manual choice that no re-evaluation
may overwrite.
"""
import importlib.machinery
import importlib.util
import os
import sys

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR
NOW = 1_800_000_000.0
ITEM = {"id": "acme", "allowance": "acme", "prefix": "acme/", "env": ["ACME_KEY"], "limits": {}}


@pytest.fixture
def rec():
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    loader = importlib.machinery.SourceFileLoader("t_lane_recommendation", os.path.join(LITELLM, "lane_policy.py"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def acme(rec, monkeypatch):
    """`rec` with the registry answering for the invented provider only (`entries` maps its name to the entry to use)."""
    entries = {"acme": dict(ITEM)}
    monkeypatch.setattr(rec.provider_map, "entry_of", lambda name, bare=False: entries.get(str(name)))
    monkeypatch.setattr(rec.provider_map, "account_names", lambda name: set())
    return rec, entries


def facts(per_day=None, scarce=False, free=(), priced=()):
    ranked = sorted(q for q in free if q is not None)
    best = sorted(q for q in priced if q is not None)
    return {"per_day": per_day, "scarce": scarce,
            "free": {"n": len(free), "best": ranked[-1] if ranked else None, "median": ranked[len(ranked) // 2] if ranked else None},
            "priced": {"n": len(priced), "best": best[-1] if best else None}}


def stores(rows=(), quota=None, limits=None):
    return {"catalogue": {"acme": list(rows)}, "quota": {"acme": quota} if quota else {}, "limits": limits or {}}


def test_a_scarce_allowance_with_strong_models_goes_to_the_strong_lane_and_the_last_resort(rec):
    got = rec.recommend(facts(per_day=14, scarce=True, free=[78.0, 66.0, 55.0]))
    assert (got["free"], got["free_reason"]["code"]) == ("strong_last", "scarce_strong")
    assert got["free_reason"]["vars"]["best"] == 78.0 and got["free_reason"]["vars"]["per_day"] == 14


def test_a_scarce_allowance_with_only_weak_models_is_the_last_resort_and_never_the_strong_lane(rec):
    got = rec.recommend(facts(per_day=14, scarce=True, free=[52.0, 40.0]))
    assert (got["free"], got["free_reason"]["code"]) == ("last", "scarce_weak")
    assert got["free_reason"]["vars"]["floor"] == rec.CUTOFFS["strong_quality"]
    # a small daily figure alone is scarce too, when the gateway has no monthly reading
    assert rec.recommend(facts(per_day=40, free=[90.0]))["free"] == "strong_last"
    assert rec.recommend(facts(per_day=40, free=[60.0]))["free"] == "last"


def test_a_large_allowance_is_offered_to_every_lane_whatever_the_models_rate(rec):
    got = rec.recommend(facts(per_day=14400, free=[64.0, 58.0, 50.0]))
    assert (got["free"], got["free_reason"]["code"]) == ("all", "large_allowance")
    assert rec.recommend(facts(per_day=2000, free=[85.0]))["free"] == "all"


def test_a_medium_allowance_or_none_known_is_enough_for_the_ordinary_lanes(rec):
    assert rec.recommend(facts(per_day=500, free=[65.0]))["free_reason"]["code"] == "enough_allowance"
    got = rec.recommend(facts(per_day=None, free=[65.0]))
    assert (got["free"], got["free_reason"]["code"]) == ("all", "enough_allowance")


def test_priced_models_are_off_unless_they_are_among_the_strongest_and_then_the_last_rung_only(rec):
    weak = rec.recommend(facts(per_day=5000, free=[70.0], priced=[62.0, 55.0]))
    assert (weak["paid"], weak["paid_reason"]["code"]) == ("off", "priced_not_worth")
    strong = rec.recommend(facts(per_day=5000, free=[70.0], priced=[88.0, 62.0]))
    assert (strong["paid"], strong["paid_reason"]["code"]) == ("last", "priced_strong")
    ahead = rec.recommend(facts(per_day=5000, free=[60.0], priced=[72.0]))
    assert ahead["paid"] == "last", "10 points better than the best free one is worth the last rung"
    none = rec.recommend(facts(per_day=5000, free=[70.0]))
    assert (none["paid"], none["paid_reason"]["code"]) == ("off", "no_priced_models")
    unrated = rec.recommend(facts(per_day=5000, free=[70.0], priced=[None]))
    assert unrated["paid"] == "off", "a priced model nobody rated is not shown to be worth money"


def test_no_usable_free_model_is_off(rec):
    got = rec.recommend(facts(per_day=5000, priced=[90.0]))
    assert (got["free"], got["free_reason"]["code"]) == ("off", "no_free_models")
    assert got["paid"] == "last"


def test_the_thresholds_are_settings_and_a_typo_cannot_turn_the_rule_off(rec):
    assert rec.cutoffs(None) == rec.CUTOFFS
    loose = {"recommend": {"strong_quality": 50, "large_per_day": 10, "priced_last_quality": 60}}
    got = rec.recommend(facts(per_day=14, scarce=True, free=[55.0], priced=[65.0]), loose)
    assert (got["free"], got["paid"]) == ("strong_last", "last")
    assert rec.cutoffs({"recommend": {"strong_quality": "high", "large_per_day": -3, "small_per_day": None}}) == rec.CUTOFFS
    assert rec.cutoffs({"recommend": "nope"}) == rec.CUTOFFS


def test_facts_count_only_usable_models_and_an_unknown_price_is_priced(acme):
    rec, _entries = acme
    catalog = [
        {"id": "strong", "quality": 80.0, "free": True},
        {"id": "unpriced", "quality": 75.0},                         # no price: paid unless the account is free
        {"id": "refused-tools", "quality": 90.0, "free": True},      # a probe saw it refuse tool calls
        {"id": "not-on-plan", "quality": 95.0, "free": True},        # the plan does not give it
        {"id": "no-tools-declared", "quality": 85.0, "free": True, "tool_call": False},
        {"id": "unrated", "free": True},
        "junk", {"quality": 99.0},
    ]
    limits = {
        "ACME_KEY|refused-tools": {"key": "ACME_KEY", "model": "refused-tools", "at": NOW, "tools": False},
        "ACME_KEY|not-on-plan": {"key": "ACME_KEY", "model": "not-on-plan", "at": NOW, "usable": False},
        "OTHER_KEY|strong": {"key": "OTHER_KEY", "model": "strong", "at": NOW, "usable": False},
    }
    got = rec.facts_of(catalog, 30, True, unusable={"refused-tools", "not-on-plan"})
    assert got["free"] == {"n": 2, "best": 80.0, "median": 80.0} and got["priced"] == {"n": 1, "best": 75.0}
    assert got["per_day"] == 30 and got["scarce"] is True
    assert rec.facts_of(catalog, free_account=True, unusable={"refused-tools", "not-on-plan"})["free"]["n"] == 3
    # the same through the one door, the learned rows read from the store: another key's row is not this provider's
    out = rec.recommend_for("acme", {}, stores(catalog, limits=limits), NOW)
    assert out["free_reason"]["vars"]["n"] == 2 and out["free_reason"]["vars"]["best"] == 80.0
    out = rec.recommend_for("acme", {"free_providers": ["acme"]}, stores(catalog, limits=limits), NOW)
    assert out["free_reason"]["vars"]["n"] == 3 and out["paid_reason"]["code"] == "no_priced_models", "a free account's unpriced model is free"


def test_the_allowance_size_comes_from_the_reading_then_a_refusal_then_the_registry(acme):
    rec, entries = acme
    rows = [{"id": "m", "quality": 65.0, "free": True}]
    learned = {"a": {"key": "ACME_KEY", "model": "x", "at": NOW, "limits": {"requests": {"day": 250}}},
               "b": {"key": "ACME_KEY", "model": "y", "at": NOW, "limits": {"requests": {"day": 1000}}},
               "old": {"key": "ACME_KEY", "model": "z", "at": NOW - 40 * 86400, "limits": {"requests": {"day": 9000}}}}
    entries["acme"] = dict(ITEM, limits={"day": 14400, "our_day": 4000})

    def per_day(quota=None, limits=None):
        return rec.recommend_for("acme", {}, stores(rows, quota, limits), NOW)["free_reason"]["vars"]["per_day"]
    assert per_day({"windows": [{"per_day": 14}]}, learned) == 14
    assert per_day(None, learned) == 1000, "a refusal's daily figure; one older than a month is not believed"
    assert per_day() == 4000
    entries["acme"] = dict(ITEM, limits={"day": 14400})
    assert per_day() == 14400
    entries["acme"] = dict(ITEM)
    assert per_day() is None


def test_a_scarce_mark_in_the_registry_makes_the_allowance_scarce(acme):
    rec, entries = acme
    entries["acme"] = dict(ITEM, adapter={"quota": {"scarce_monthly": 300}})
    got = rec.recommend_for("acme", {}, stores([{"id": "m", "quality": 78.0, "free": True}]), NOW)
    assert (got["free"], got["free_reason"]["code"]) == ("strong_last", "scarce_strong")


# ------------------------------------------------------------------ an owner's choice is never overwritten

def test_a_provider_nobody_configured_takes_the_recommendation_on_activation(rec):
    recommended = rec.recommend(facts(per_day=14, scarce=True, free=[78.0], priced=[]))
    values, changed = rec.settle(None, recommended)
    assert values == {"free": "strong_last", "paid": "off", "owner_set": {"free": False, "paid": False}}
    assert changed == ["free", "paid"]


def test_a_value_the_owner_set_is_kept_whatever_the_facts_become(rec):
    current = {"free": "off", "paid": "all", "owner_set": {"free": True, "paid": True}}
    recommended = rec.recommend(facts(per_day=14400, free=[90.0], priced=[95.0]))
    assert (recommended["free"], recommended["paid"]) == ("all", "last")
    values, changed = rec.settle(current, recommended)
    assert (values["free"], values["paid"]) == ("off", "all") and changed == []
    assert values["owner_set"] == {"free": True, "paid": True}


def test_a_class_nobody_chose_follows_the_facts_and_the_one_the_owner_chose_does_not(rec):
    current = {"free": "strong_last", "paid": "off", "owner_set": {"free": False, "paid": True}}
    grown = rec.recommend(facts(per_day=14400, free=[90.0], priced=[95.0]))      # a new quota: the allowance became large
    values, changed = rec.settle(current, grown)
    assert values["free"] == "all" and changed == ["free"], "an automatic value is re-evaluated when the facts change"
    assert values["paid"] == "off", "the owner's paid setting stays, although the rule now says last"
    again, changed_again = rec.settle(values, grown)
    assert again == values and changed_again == [], "re-evaluating on the same facts changes nothing"


def test_a_garbage_current_setting_is_treated_as_unset_not_as_a_choice(rec):
    values, changed = rec.settle({"free": "sometimes", "paid": None, "owner_set": "yes"}, rec.recommend(facts(per_day=5000, free=[70.0])))
    assert values["free"] == "all" and values["paid"] == "off" and values["owner_set"] == {"free": False, "paid": False}
    assert changed == ["free", "paid"]
    # an owner-set flag with no valid value behind it cannot keep nothing: the recommendation fills it
    values, _ = rec.settle({"owner_set": {"free": True}}, rec.recommend(facts(per_day=5000, free=[70.0])))
    assert values["free"] == "all"


def test_a_subscription_has_prepaid_models_never_free_ones_and_never_none_priced(acme):
    # measured 2026-10-05: a flat-rate subscription whose every model was stamped free read "платних моделей немає"
    rec, entries = acme
    catalog = [{"id": "a", "free": True, "quality": 85.0}, {"id": "b", "free": True, "quality": 60.0}]
    entries["acme"] = dict(ITEM, adapter={"quota": {"billing": "flat"}})
    got = rec.facts_of(catalog, flat=True)
    assert got["flat"] is True and got["free"]["n"] == 0 and got["priced"]["n"] == 2
    out = rec.recommend_for("acme", {}, stores(catalog), NOW)
    assert (out["free"], out["free_reason"]["code"]) == ("off", "no_free_models")
    assert (out["paid"], out["paid_reason"]["code"]) == ("last", "prepaid_strong")
    entries["acme"] = dict(ITEM)
    assert rec.recommend_for("acme", {}, stores([], {"billing": "flat"}), NOW)["paid_reason"]["code"] == "no_prepaid_models", \
        "the gateway's quota reading says it too"
    metered = rec.recommend_for("acme", {}, stores(catalog), NOW)
    assert metered["paid_reason"]["code"] == "no_priced_models"
    included = rec.facts_of([{"id": "c", "included": True, "quality": 70.0}])
    assert included["priced"]["n"] == 1, "a subscription's included model with no stated zero price is prepaid"
