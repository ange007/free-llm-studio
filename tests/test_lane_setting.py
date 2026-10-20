"""rig-panel-2026-10-06-the-panel-reads-and-writes-the-lane-setting: `rigcore.panel.lane_setting` reads the policy by the gateway's rules, the
recommendation is the gateway's one recommender as it published it, and the request the card sends carries `lanes`.

The gateway's `lane_policy.py` is the reader on the gateway host and the panel host does not carry it, so the panel reads the same file by
the same rules. Parity is checked, not assumed: both are fed the same policies and the same facts, for every provider of the repo's registry.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys

import pytest
import yaml

import conftest
from rigcore.panel import lane_setting as ls

LITELLM = conftest.GATEWAY_DIR


@pytest.fixture
def lp():
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    loader = importlib.machinery.SourceFileLoader("t_lane_setting_gateway", os.path.join(LITELLM, "lane_policy.py"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


REGISTRY = json.load(open(os.path.join(LITELLM, "providers-registry.json"), encoding="utf-8"))["providers"]

# the three old blocks, the new block (false/true are YAML's `off`/`on`), and a mix of both for different providers
POLICIES = {
    "old": yaml.safe_load("""
paid: {openrouter: true, opencode-go: true, github_copilot: false}
lead: {github_copilot: 1}
last_chance: {github_copilot: 1, openrouter: 3, groq: 2}
"""),
    "new": yaml.safe_load("""
lanes:
  openrouter: {free: all, paid: strong_last, order: 2, owner_set: {free: false, paid: true}}
  nim: {free: last}
  modelscope: {free: strong_last, paid: strong_last, owner_set: {free: true, paid: true}}
  groq: {free: off, paid: on}
"""),
    "mixed": yaml.safe_load("""
paid: {opencode-go: true}
last_chance: {groq: 2}
lanes:
  openrouter: {free: false, paid: last}
"""),
    "empty": {},
}


@pytest.mark.parametrize("name", sorted(POLICIES))
def test_the_panel_reads_every_providers_two_classes_as_the_gateway_does(lp, name):
    policy = POLICIES[name]
    for item in REGISTRY:
        basket = item.get("allowance") or item["id"]
        for kind in ("free", "paid"):
            assert ls.setting(policy, ls.names_of(item), kind) == lp.setting(policy, basket, kind), (name, item["id"], kind)
        assert ls.explicit(policy, ls.names_of(item)) == lp.explicit(policy, basket), (name, item["id"])


def test_an_unquoted_off_is_false_and_on_is_true_and_a_value_nobody_set_has_a_safe_default(lp):
    assert ls.norm(False) == "off" and ls.norm(True) == "all" and ls.norm("last") == "last" and ls.norm("bogus") is None
    item = {"id": "acme", "allowance": "acme"}
    policy = {"lanes": {"acme": {"free": False, "paid": True}}}
    assert (ls.setting(policy, ls.names_of(item), "free"), ls.setting(policy, ls.names_of(item), "paid")) == ("off", "all")
    assert ls.setting({"lanes": {"acme": {}}}, ls.names_of(item), "free") == "all", "an unset free class is usable"
    assert ls.setting({"lanes": {"acme": {}}}, ls.names_of(item), "paid") == "off", "an unset priced class is off"


def test_the_card_view_shows_who_chose_a_class_and_what_the_rig_recommends_beside_it():
    item = {"id": "acme", "allowance": "acme-free"}
    policy = {"lanes": {"acme-free": {"free": "strong_last", "paid": "strong_last", "order": 2, "owner_set": {"free": True, "paid": True}}}}
    view = ls.lane_view(policy, item, {"free": "all", "paid": "off"})
    assert view["named"] and view["order"] == 2
    assert view["free"] == {"value": "strong_last", "owner_set": True, "recommended": "all", "differs": True}
    assert view["paid"]["owner_set"] and view["paid"]["differs"]
    assert view["last_chance"] is True and view["lead"] is True, "the old views are derived from the setting"
    same = ls.lane_view(policy, item, {"free": "strong_last", "paid": "strong_last"})
    assert not same["free"]["differs"] and not same["paid"]["differs"]
    old = ls.lane_view({"paid": {"acme": True}}, {"id": "acme"}, None)
    assert old["named"] is False and old["paid"]["value"] == "all" and old["paid"]["owner_set"] is False


def test_there_is_one_recommender_and_the_panel_shows_what_the_gateway_published():
    """S3 (docs/research/2026-10-11-stable-lanes-and-wave-2.md): the panel kept a copy of the gateway's recommendation table and its
    cutoffs. The gateway's `lane_policy.recommend_for` is the one recommender; `provider-state` publishes its answer per provider and
    the card reads that, so the two can no longer drift."""
    assert importlib.util.find_spec("rigcore.panel.recommend") is None, "the panel's copy of the recommender is deleted"
    source = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "panel", "providers.py"), encoding="utf-8").read()
    assert 'get("recommended")' in source and "CUTOFFS" not in source and "strong_quality" not in source
    state = open(os.path.join(LITELLM, "provider-state"), encoding="utf-8").read()
    assert "lane_policy.recommend_for(" in state and '["recommended"]' in state
    apply = open(os.path.join(LITELLM, "provider-apply"), encoding="utf-8").read()
    assert "lane_policy.recommend_for(" in apply and "lane_policy.facts_of(" not in apply
    recommended = {"free": "strong_last", "paid": "off", "free_reason": {"code": "scarce_strong", "vars": {}}}
    view = ls.lane_view({"lanes": {"acme": {"free": "all", "paid": "off"}}}, {"id": "acme"}, recommended)
    assert view["free"]["recommended"] == "strong_last" and view["free"]["differs"] is True
    assert ls.lane_view({"lanes": {"acme": {"free": "all"}}}, {"id": "acme"}, None)["free"]["recommended"] is None,         "nothing published yet: nothing shown"


def test_the_two_settled_free_rules_say_the_same_of_a_metered_account_and_a_subscription_row(lp):
    metered = next(i for i in REGISTRY if lp.is_metered(i.get("allowance") or i["id"]))
    from rigcore.panel import models as pm
    assert pm.is_metered(metered) is True
    plain = next(i for i in REGISTRY if not lp.is_metered(i.get("allowance") or i["id"]))
    assert pm.is_metered(plain) is False
    for item in REGISTRY:
        assert pm.is_metered(item) == lp.is_metered(item.get("allowance") or item["id"]), item["id"]
