"""The gateway-side paid / free defects an independent audit found on 2026-10-05 (live data), each with its regression test.

A. a provider whose allowance is spent until a known reset never heads a lane (it was `plan`'s head on 104 while its window ran to 10-11)
B. an unpriced model of a METERED account is paid, whatever the owner's list of free providers holds
C. a subscription's models are prepaid, not free: `included`, gated by the subscription's switch, planned as before while it is on

The real `model-plan` on fixtures, the way test_lane_membership.py drives it. Provider names are the registry's real ones because the
tests read the shipped registry (that is where `metered` and `flat` come from); no code under test names a provider.
"""
import json
import os

import conftest
from test_last_chance import _catalogue, _model, _policy, _rows                     # noqa: F401
from test_lane_membership import purse_row, run                                     # noqa: F401


# ------------------------------------------------------------------------------------------------ A: a spent provider never leads

def _spent_world(tmp_path, monkeypatch, capsys, name, percent):
    catalogue = {"nim": _catalogue()["nim"],
                 "opencode-go": [_model("opencode-go", "glm-x", quality=95, free=False)]}
    policy = _policy(enabled=["nim"], paid={"opencode-go": True}, paid_tiers=["plan"])
    return run(tmp_path, monkeypatch, capsys, name, policy, catalogue=catalogue, rows={"opencode-go": purse_row(percent)})


def test_a_provider_spent_until_a_known_reset_is_in_no_lane_it_rates_highest_in(tmp_path, monkeypatch, capsys):
    module, cfg, out = _spent_world(tmp_path, monkeypatch, capsys, "fresh", 10.0)
    assert [m for _n, m in _rows(cfg, "plan")][0] == "openai/glm-x", "control: unspent, its rating (95 against 80) heads the lane"
    module, cfg, out = _spent_world(tmp_path, monkeypatch, capsys, "spent", 100.0)
    plan = [m for _n, m in _rows(cfg, "plan")]
    assert "opencode-go has a used-up quota window" in out
    assert plan and plan[0].startswith("nvidia_nim/") and "openai/glm-x" not in plan, (
        "out of every chain until the reset (tests/test_spent_provider_is_in_no_chain.py holds the rule): %s" % plan)


# ------------------------------------------------------------------------------------------------ B: metered accounts

def test_an_unpriced_model_is_paid_on_a_metered_account_whatever_the_free_list_says(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    monkeypatch.setattr(module.provider_map, "env_of", lambda name: "ACME_KEY")
    listed = {"nim", "sambanova", "opencode-zen", "openrouter", "cloudflare"}
    unpriced = {"id": "m", "free": None}
    assert module.settled_free(unpriced, "nim", listed) is True, "a free account, listed: its unpriced model is free"
    assert module.settled_free(unpriced, "cloudflare", listed) is True
    for metered in ("sambanova", "opencode-zen", "openrouter"):
        assert module.lane_policy.is_metered(metered), metered
        assert module.settled_free(unpriced, metered, listed) is False, "%s bills per use: no price stated means paid" % metered
    assert module.settled_free({"id": "m", "free": True}, "sambanova", listed) is True, "a price the provider states as zero is free"
    assert not module.lane_policy.is_metered("nim") and not module.lane_policy.is_metered("nobody-knows-this")


def test_a_metered_accounts_unpriced_model_is_left_out_while_its_switch_is_off(tmp_path, monkeypatch, capsys):
    catalogue = {"nim": _catalogue()["nim"], "sambanova": [_model("sambanova", "samba-unpriced", quality=99, free=None)]}
    policy = _policy(enabled=["nim", "sambanova"], free_providers=["nim", "sambanova"], paid_tiers=["plan"])
    module, cfg, out = run(tmp_path, monkeypatch, capsys, "metered", policy, catalogue=catalogue, rows=None)
    assert "samba-unpriced" not in json.dumps(cfg) and "sambanova: 1 model(s)" in out and "paid use is off for it" in out
    on = _policy(enabled=["nim", "sambanova"], free_providers=["nim", "sambanova"], paid={"sambanova": True}, paid_tiers=["plan"])
    _m, cfg, _out = run(tmp_path, monkeypatch, capsys, "metered-on", on, catalogue=catalogue, rows=None)
    assert "samba-unpriced" in json.dumps(cfg), "with the switch on the priced model is planned"


# ------------------------------------------------------------------------------------------------ C: a subscription is prepaid

def _plan_rows():
    # what model-catalog writes for a flat plan: no stated price for most rows, a stated one for some, the vendor's free marker for one
    return [_model("opencode-go", "glm-x", quality=95, free=None, included=True),
            _model("opencode-go", "kimi-y", quality=90, free=False, included=True, price_in=0.3, price_out=1.2),
            _model("opencode-go", "tiny-free", quality=60, free=True, included=True)]


def _go_world(tmp_path, monkeypatch, capsys, name, switch):
    catalogue = {"nim": _catalogue()["nim"], "opencode-go": _plan_rows()}
    policy = _policy(enabled=["nim", "opencode-go"], paid={"opencode-go": switch}, paid_tiers=["plan", "code", "review"])
    return run(tmp_path, monkeypatch, capsys, name, policy, catalogue=catalogue, rows=None)


def test_a_subscriptions_models_are_routed_while_its_switch_is_on_and_dropped_when_it_is_off(tmp_path, monkeypatch, capsys):
    _m, cfg, out = _go_world(tmp_path, monkeypatch, capsys, "on", True)
    routed = json.dumps(cfg)
    assert "openai/glm-x" in routed and "openai/kimi-y" in routed, "prepaid, switch on: planned as before"
    _m, cfg, out = _go_world(tmp_path, monkeypatch, capsys, "off", False)
    routed = json.dumps(cfg)
    assert "glm-x" not in routed and "kimi-y" not in routed, "the switch off drops what the subscription includes"
    assert "opencode-go: 2 model(s)" in out and "paid use is off for it (its free models stay)" in out, "tiny-free is the vendor's own: not gated"


def test_a_prepaid_row_is_of_the_priced_class_and_a_stated_zero_is_free(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    # Since 2026-11-10 both read `identity.price_class` of the row, so a row names its account (a row of nobody is `unknown`, never free).
    prepaid = {"provider": "nim", "id": "m", "free": True, "_prepaid": True}
    assert module.free_class(prepaid) is False and module.free_class({"provider": "nim", "id": "m", "free": True}) is True
    assert module.free_class({"provider": "nim", "id": "m", "free": False}) is False and module.free_class({"free": True}) is False
    lc = conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "core", "litellm", "last_chance.py"), "lc_prepaid", {})
    assert lc.row_is_free(prepaid) is False and lc.row_is_free({"provider": "nim", "id": "m", "free": True}) is True
    assert lc.row_is_free({"provider": "nim", "id": "x:free"}) is True, "a free band's tag is free at any account (registry data)"
