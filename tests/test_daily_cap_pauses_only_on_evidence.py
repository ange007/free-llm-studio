"""What may pause a provider for the day: only what it SAID, or what the owner CAPPED on a band he pays for (model-daily-cap, model-plan).

Measured live 2026-10-04 ~22:40 EEST: `model-plan --apply` printed "paused until 2026-10-05: mistral - the day's allowance is spent (3046
attempts, 2909 answered)". The writer was `provider_budgets()` in model-daily-cap, and the number it compared was `capacity: mistral: 2000` in
providers.yaml - a DECLARED guess at what a free provider gives. Mistral had answered 2909 of the 3046 and returned no 429 that named its day.
Every room lane lost it. A guess never pauses a provider now; these tests hold the four cases the rule is made of.
"""
import importlib.util
import io as real_io
import os
import sys
import time

import pytest
import yaml

import conftest

LITELLM = conftest.GATEWAY_DIR
DAILY_CAP = os.path.join(LITELLM, "model-daily-cap")
CONFIG = "model_list:\n- model_name: code\n  litellm_params: {model: mistral/codestral-latest}\n"


class _FakeIO:
    """`io` as the script sees it: the gateway's config.yaml comes from the test, everything else is real."""
    def open(self, path, *args, **kwargs):
        if path == "/etc/litellm/config.yaml":
            return real_io.StringIO(CONFIG)
        return real_io.open(path, *args, **kwargs)


class _Map:
    @staticmethod
    def basket_of(head):
        return head


def _load_lane_policy():
    """The real `lane_policy` (the policy's `lanes:` reader): `owner_cap_pauses` reads the policy through it."""
    return conftest._load_module_from_path(os.path.join(LITELLM, "lane_policy.py"), "lane_policy_for_cap", {})


def _load_day_window():
    """The real `day_window`: `owner_cap_pauses` ends a pause at the next date of the provider's own day, not of the UTC one."""
    return conftest._load_module_from_path(os.path.join(LITELLM, "day_window.py"), "day_window", {})


NOW = 1791114000.0                                                         # 2026-10-04 11:40 UTC: the date the pause is written on


def _cap(attempts):
    return conftest.load_symbols_from_script(
        DAILY_CAP, ["owner_cap_reason", "day_limit_reached", "learned_day_limits", "owner_cap_pauses"],
        extra_globals={"io": _FakeIO(), "provider_map": _Map, "outcomes_today": lambda: attempts,
                       "lane_policy": _load_lane_policy(), "day_window": _load_day_window()})


MISTRAL_DAY = {"mistral/codestral-latest": (2909, 137)}                   # the measured 3046 attempts, 2909 answered
FREE_POLICY = "paid: {}\ncapacity:\n  mistral: 2000\nmodel_capacity:\n  codestral: 100\npaused:\n  other:\n    reason: x\n"


def test_a_declared_capacity_never_pauses_a_free_provider():
    ns = _cap(MISTRAL_DAY)
    text, notes = ns["owner_cap_pauses"](FREE_POLICY, NOW)
    assert (text, notes) == (FREE_POLICY, [])
    assert ns["owner_cap_reason"]("mistral", 3046, 2909, yaml.safe_load(FREE_POLICY)) == ""


def test_a_declared_capacity_never_pauses_even_a_paid_band_without_an_owner_cap():
    policy = yaml.safe_load("paid: {mistral: true}\ncapacity: {mistral: 2000}\n")
    assert _cap({})["owner_cap_reason"]("mistral", 3046, 2909, policy) == ""


def test_an_owner_cap_on_a_paid_band_pauses_when_reached():
    ns = _cap(MISTRAL_DAY)
    policy = "paid: {mistral: true}\npaid_daily_cap: {mistral: 3000}\ncapacity: {mistral: 99999}\npaused:\n  other:\n    reason: x\n"
    text, notes = ns["owner_cap_pauses"](policy, NOW)
    assert len(notes) == 1 and "owner's daily cap" in notes[0]
    entry = yaml.safe_load(text)["paused"]["mistral"]
    assert str(entry["retry_after"]) == "2026-10-05" and "cap 3000" in entry["reason"]
    assert "other" in yaml.safe_load(text)["paused"]                          # the other entry is kept


def test_an_owner_cap_not_yet_reached_or_set_on_a_free_provider_pauses_nothing():
    ns = _cap(MISTRAL_DAY)
    below = "paid: {mistral: true}\npaid_daily_cap: {mistral: 5000}\n"
    assert ns["owner_cap_pauses"](below, NOW) == (below, [])
    free = "paid: {mistral: false}\npaid_daily_cap: {mistral: 100}\n"          # a cap on a band that is not paid for is not a setting
    assert ns["owner_cap_pauses"](free, NOW) == (free, [])


@pytest.fixture
def limits(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("plan_limits_for_pause_test", os.path.join(LITELLM, "plan_limits.py"))
    store_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(store_module)
    store_module.FILE = str(tmp_path / "model-limits.json")
    monkeypatch.setitem(sys.modules, "plan_limits", store_module)
    return store_module


def _learn(module, model, limits_, now=None):
    import time
    store = module.load()
    module.record(store, "SOME_KEY", model, "p", limits_, time.time() if now is None else now)
    module.save(store)


def test_a_learned_per_day_limit_reached_pauses_the_model(limits):
    _learn(limits, "gemini-3.8-flash", {"requests": {"day": 20}})
    ns = _cap({})
    said = ns["learned_day_limits"]()
    assert said == {"gemini-3.8-flash": 20}
    assert ns["day_limit_reached"](20, said["gemini-3.8-flash"]) is True
    assert ns["day_limit_reached"](19, said["gemini-3.8-flash"]) is False


def test_nothing_learned_or_a_limit_that_is_not_a_per_day_figure_pauses_nothing(limits):
    ns = _cap({})
    assert ns["learned_day_limits"]() == {}                                    # no file: nothing learned
    _learn(limits, "a-model", {"requests": {"minute": 30}})                    # a per-minute limit is the gate's, not a day's pause
    _learn(limits, "off-plan", {"requests": {"day": 0}})                       # 0 = not on this plan: the planner never places it
    assert ns["learned_day_limits"]() == {}
    assert ns["day_limit_reached"](10 ** 6, None) is False and ns["day_limit_reached"](5, 0) is False


def test_a_learned_limit_nobody_confirmed_for_a_month_is_not_believed(limits):
    _learn(limits, "old-model", {"requests": {"day": 20}}, now=1.0)
    assert _cap({})["learned_day_limits"]() == {}


def test_a_402_pauses_the_provider_in_the_planner(tmp_path, monkeypatch):
    class Gate:
        @staticmethod
        def quota_402(now=None):
            return {"somebasket": {"detail": "402 payment required", "source": "the provider said so",
                                   "retry_at": 1791936000.0, "next_check": 1791849600.0}}
    conftest.load_model_plan(tmp_path)                                      # a fresh `modelplan` package, on the path
    from modelplan import quota, stores
    monkeypatch.setattr(stores, "load_module", lambda name, paths, **kw: Gate)
    monkeypatch.setattr(stores, "installed", lambda file, **kw: [file])
    out = quota.quota_pauses()
    assert out["somebasket"]["retry_after"] == time.strftime("%Y-%m-%d", time.gmtime(1791936000.0)) and "402" in out["somebasket"]["reason"]


def test_the_guess_driven_pause_code_is_gone():
    source = open(DAILY_CAP, encoding="utf-8").read()
    for gone in ("def provider_budgets", "def models_of", "documented %s a day", "allowance is spent (%d attempts"):
        assert gone not in source
    main = source[source.index("def main():"):]
    for gone in ("allowance(model", "models_of("):
        assert gone not in main
