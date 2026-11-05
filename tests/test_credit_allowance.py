"""A per-call credit allowance (rig-model-2026-10-06-a-per-call-credit-allowance-is-spent-evenly-and-comes-back-at-the-refill).

The provider's own balance is read (`adapter.quota.balance`), a call is costed by the class of its model
(`adapter.quota.credits`), the day's allowance is spent evenly, and a balance refusal holds the provider until the refill - or
until the first reading that affords a call. Fixtures: a made-up credit provider (`mcube`) and a plain one; no code names either.
"""
import asyncio
import calendar
import json
import os
import sys

import conftest
from test_quota_gate import _dep, _gate
from test_quota_watch import DAY, LITELLM, Net, World, qs_module

if LITELLM not in sys.path:
    sys.path.insert(0, LITELLM)

MIDNIGHT = float(calendar.timegm((2026, 9, 21, 0, 0, 0)))
NOON = MIDNIGHT + 12 * 3600
NEXT_MIDNIGHT = MIDNIGHT + DAY
URL = "https://mcube.example/balance"


def credit_provider(tz="UTC"):
    credits = {"unit": "cubes", "cost_per_call": {"light": 0.5, "standard": 1, "flagship": 2},
               "class_of": {"flagship": ["-pro\\b"], "light": ["flash"], "default": "standard"}}
    if tz:
        credits["refill"] = {"tz": tz, "at": "00:00", "amount": 200}
    return {"id": "mcube", "env": ["MC_KEY"], "allowance": "mcube", "api_base": "https://mcube.example/v1",
            "adapter": {"quota": {"billing": "free", "credits": credits, "balance": {
                "url": URL, "auth": "bearer", "root": "data", "unit": "cubes",
                "fields": {"available": "available", "total": "total", "frozen": "frozen"}}}}}


def plain_provider():
    return {"id": "plain", "env": ["P_KEY"], "api_base": "https://plain.example/v1"}


def balance(available, total=None, frozen=0):
    return Net({URL: {"success": True, "data": {"available": available, "total": available if total is None else total,
                                                 "frozen": frozen}}})


def credits_of(world):
    return next(w for w in world.rows()["mcube"]["windows"] if w["kind"] == "credits")


def test_a_balance_under_the_cheapest_call_holds_until_the_refill_and_the_first_reading_above_it_frees_the_provider(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [credit_provider(), plain_provider()], env="MC_KEY=k\nP_KEY=p\n")
    world.run(balance(0.4), now=NOON)
    window = credits_of(world)
    assert (window["available"], window["cheapest"], window["read_at"]) == (0.4, 0.5, NOON)
    until, _why, free_only = qs_module().spent(world.rows()["mcube"], NOON)[:3]
    assert until == NEXT_MIDNIGHT and not free_only                     # the refill clock, not RECHECK_HOURS
    assert "plain" not in world.rows()                                  # a plain provider has no credits window at all
    world.run(balance(0.5), now=NOON + 60)                              # the first reading that affords a call
    assert qs_module().spent(world.rows()["mcube"], NOON + 60) is None


def test_a_spent_balance_with_no_known_refill_clock_is_asked_again_after_the_recheck(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [credit_provider(tz=None)], env="MC_KEY=k\n")
    world.run(balance(0), now=NOON)
    until = qs_module().spent(world.rows()["mcube"], NOON)[0]
    assert until == NOON + qs_module().CREDIT_RECHECK_HOURS * 3600


def test_a_call_costs_its_models_class_and_an_unknown_class_costs_the_dearest(tmp_path):
    conf = credit_provider()["adapter"]["quota"]["credits"]
    qs = qs_module()
    assert [qs.call_cost(conf, m) for m in ("v1-flash", "v1-base", "v1-pro")] == [0.5, 1, 2]
    assert qs.cheapest_call(conf) == 0.5
    assert qs.call_cost({"cost_per_call": {"light": 0.5, "flagship": 2}, "class_of": {"default": "missing"}}, "x") == 0.5
    assert qs.credits_conf({"credits": {"unit": "x"}}) is None          # no costs: not an allowance we can cost


def test_the_day_is_spent_evenly_not_in_the_first_hour(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [credit_provider()], env="MC_KEY=k\n")
    world.run(balance(100), now=NOON)                                   # the day's budget is what the day starts with
    window = credits_of(world)
    assert window["day_budget"] == 100 and window["hold_until"] is None
    world.run(balance(70), now=NOON + 600)                              # 30 cubes gone in ten minutes: past the 10 % burst and the pace
    window = credits_of(world)
    assert window["day_used"] == 30 and window["day_budget"] == 100
    period = NEXT_MIDNIGHT - NOON
    assert window["hold_until"] == int(NOON + period * ((30 - 0.5) / 100 - 0.1))   # a day may take 10 % at once (day_pace.burst), then its elapsed share
    until = qs_module().spent(world.rows()["mcube"], NOON + 600)[0]
    assert until == window["hold_until"]
    world.run(balance(70), now=window["hold_until"] + 5)                # the pace has caught up: the provider is back
    assert qs_module().spent(world.rows()["mcube"], window["hold_until"] + 5) is None


def test_a_balance_that_rises_is_a_fresh_allowance_not_a_hold(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [credit_provider()], env="MC_KEY=k\n")
    world.run(balance(10), now=NOON)
    world.run(balance(9), now=NOON + 60)
    world.run(balance(210), now=NOON + 120)                             # the owner signed in on the site
    window = credits_of(world)
    assert window["day_budget"] == 210 and window["hold_until"] is None


def test_the_spend_log_estimates_the_balance_only_when_the_reading_fails(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [credit_provider()], env="MC_KEY=k\n")
    world.run(balance(100), now=NOON)
    down = Net({URL: ConnectionError("down")})
    world.run(down, now=NOON + 3600, calls=lambda hosts, since: [("v1-flash", 10), ("v1-pro", 5)])
    window = credits_of(world)
    assert window["estimated"] and window["available"] == 100 - (10 * 0.5 + 5 * 2)     # class costs, from the spend log
    assert window["extra"]["used_today_estimate"] == 15 and "primary_error" in window["extra"]
    world.run(balance(70), now=NOON + 7200)                             # the endpoint is back: the measurement wins
    assert not credits_of(world)["estimated"] and credits_of(world)["available"] == 70


def test_without_a_reading_or_a_day_balance_the_read_fails_and_keeps_the_last_row(tmp_path, monkeypatch, capsys):
    world = World(tmp_path, monkeypatch, [credit_provider()], env="MC_KEY=k\n")
    world.run(Net({URL: http_500()}), now=NOON, calls=lambda hosts, since: [])
    assert "could not read the allowance" in capsys.readouterr().out
    assert world.rows()["mcube"]["windows"] == []


def http_500():
    import urllib.error
    return urllib.error.HTTPError("http://x", 500, "err", {}, None)


def test_the_planner_capacity_is_the_days_budget_over_the_models_cost(tmp_path):
    qs = qs_module()
    conf = credit_provider()["adapter"]["quota"]["credits"]
    row = {"windows": [{"kind": "credits", "day_budget": 100}]}
    assert [qs.credits_day_capacity(row, conf, m) for m in ("a-flash", "a-base", "a-pro")] == [200, 100, 50]
    assert qs.credits_day_capacity({"windows": []}, conf, "a-base") is None


def _registry(tmp_path, monkeypatch, providers):
    import provider_map
    path = tmp_path / "registry.json"
    path.write_text(json.dumps({"version": 4, "providers": providers}), encoding="utf-8")
    monkeypatch.setenv("PROVIDER_REGISTRY", str(path))
    provider_map.reset()


MC = _dep("openai/x-flash", api_base="https://mcube.example/v1")
REFUSAL = 'litellm.RateLimitError: 429 {"message": "insufficient balance"}'


def test_a_balance_refusal_holds_until_the_refill_clock_and_the_first_affording_reading_ends_it(tmp_path, monkeypatch):
    _registry(tmp_path, monkeypatch, [credit_provider()])
    module = _gate(tmp_path, monkeypatch, now=NOON)
    got = module.learn_balance(MC["litellm_params"], REFUSAL, NOON)
    assert got[1] == NEXT_MIDNIGHT                                      # the refill, not NOON + RECHECK_HOURS
    handler = module.QuotaGate()
    kwargs = {"model": "openai/x-flash", "litellm_params": dict(MC["litellm_params"]), "exception": REFUSAL}
    asyncio.run(handler.async_log_failure_event(kwargs, None, 0, 0))
    assert asyncio.run(handler.async_filter_deployments("code", [MC], None)) == []
    module._clock["now"] = NOON + 120                                   # a reading made after the refusal affords a call
    window = {"kind": "credits", "available": 30, "cheapest": 0.5, "hold_until": None, "read_at": NOON + 60, "left": 30}
    (tmp_path / "quota-state.json").write_text(json.dumps({"version": 1, "baskets": {"mcube": {
        "basket": "mcube", "windows": [window]}}}), encoding="utf-8")
    assert asyncio.run(handler.async_filter_deployments("code", [MC], None)) == [MC]


def test_a_reading_that_still_cannot_afford_a_call_leaves_the_hold(tmp_path, monkeypatch):
    _registry(tmp_path, monkeypatch, [credit_provider()])
    module = _gate(tmp_path, monkeypatch, now=NOON)
    handler = module.QuotaGate()
    kwargs = {"model": "openai/x-flash", "litellm_params": dict(MC["litellm_params"]), "exception": REFUSAL}
    asyncio.run(handler.async_log_failure_event(kwargs, None, 0, 0))
    module._clock["now"] = NOON + 120
    window = {"kind": "credits", "available": 0.2, "cheapest": 0.5, "hold_until": NEXT_MIDNIGHT, "read_at": NOON + 60,
              "left": 0.2, "reset": NEXT_MIDNIGHT}
    (tmp_path / "quota-state.json").write_text(json.dumps({"version": 1, "baskets": {"mcube": {
        "basket": "mcube", "windows": [window]}}}), encoding="utf-8")
    assert asyncio.run(handler.async_filter_deployments("code", [MC], None)) == []


def test_a_provider_without_a_refill_clock_keeps_recheck_hours(tmp_path, monkeypatch):
    _registry(tmp_path, monkeypatch, [credit_provider(tz=None), plain_provider()])
    module = _gate(tmp_path, monkeypatch, now=NOON)
    assert module.learn_balance(MC["litellm_params"], REFUSAL, NOON)[1] == NOON + module.RECHECK_HOURS * 3600
    plain = _dep("openai/x", api_base="https://plain.example/v1")
    assert module.learn_balance(plain["litellm_params"], REFUSAL, NOON)[1] == NOON + module.RECHECK_HOURS * 3600


def test_the_modelscope_registry_entry_describes_the_allowance_and_carries_the_owners_line():
    root = conftest.REPO_ROOT
    for path in ("core/litellm/providers-registry.json", "docs/providers-registry.json"):
        data = json.load(open(os.path.join(root, path), encoding="utf-8"))
        entry = next(p for p in data["providers"] if p["id"] == "modelscope")
        quota = entry["adapter"]["quota"]
        assert quota["balance"]["url"].endswith("/magicubes/balance") and quota["balance"]["auth"] == "bearer"
        assert set(quota["credits"]["cost_per_call"]) == {"light", "standard", "flagship"}
        assert quota["credits"]["refill"]["tz"] and quota["credits"]["class_of"]["default"] == "standard"
        assert entry["description"]["uk"].startswith("Поповнюється щоденним входом на сайт ModelScope")
        assert "daily sign-in" in entry["description"]["en"]
