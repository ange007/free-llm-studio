"""Two selection defects behind "one provider heads every lane" (docs/research/2026-10-12-why-one-provider-heads-every-lane.md).

M1: a deny the tools wrote for one model (`model-daily-cap`: `kind: temporal`, reason `daily limit ...`, or `exact: true`) matches that
    model EXACTLY. `gemini-x-flash` parked at 20 a day must not ban `gemini-x-flash-lite`. An owner-written pattern keeps its substring
    meaning. The deny reader (`model-plan: denied`) and the capacity reader (`model-daily-cap: allowance`) share ONE matcher in
    `lane_policy`.
M2: `quota_state.is_scarce` counts a window as monthly only when it declares a month; a daily band is not "scarce monthly".
Fixtures only; no provider call.
"""
import calendar
import os
import re
import sys

import conftest

LITELLM = conftest.GATEWAY_DIR
if LITELLM not in sys.path:
    sys.path.insert(0, LITELLM)
import lane_policy  # noqa: E402

NOW = float(calendar.timegm((2026, 10, 12, 12, 0, 0)))
DAY = 86400.0

AUTO = {"reason": "daily limit (2026-10-11), spent 20 of 20", "kind": "temporal", "tiers": ["code", "plan"]}


def _item(model, provider="google"):
    return {"provider": provider, "id": model, "quality": 70.0, "context": 100000}


def _allowance():
    path = os.path.join(LITELLM, "model-daily-cap")
    ns = conftest.load_symbols_from_script(path, names=["allowance"], extra_globals={"re": re, "lane_policy": lane_policy})
    return ns["allowance"]


# ---------------------------------------------------------------- M1
def test_an_auto_deny_for_a_model_does_not_ban_its_longer_named_sibling(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    pol = {"deny": {"gemini-x-flash": AUTO}}
    assert module.denied(_item("gemini-x-flash"), "code", pol)
    assert module.denied(_item("gemini-x-flash-lite"), "code", pol) == ""


def test_the_exact_model_is_still_banned_under_every_spelling_a_route_goes_by(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    pol = {"deny": {"gemini-x-flash": AUTO}}
    assert "daily limit" in module.denied(_item("models/gemini-x-flash"), "code", pol)
    assert "daily limit" in module.denied(_item("gemini-x-flash", provider="other"), "plan", pol)
    assert module.denied(_item("gemini-x-flash"), "bulk", pol) == ""          # the entry's own tier scope still applies


def test_an_entry_marked_exact_is_exact_whatever_its_kind(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    pol = {"deny": {"gemini-x-flash": {"reason": "parked", "exact": True}}}
    assert module.denied(_item("gemini-x-flash"), "code", pol) == "parked"
    assert module.denied(_item("gemini-x-flash-lite"), "code", pol) == ""


def test_an_owner_pattern_keeps_its_family_meaning(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    for rule in ("slow family", {"reason": "slow family"}, {"reason": "slow family", "kind": "structural"}):
        pol = {"deny": {"gemini-x-flash": rule}}
        assert module.denied(_item("gemini-x-flash-lite"), "code", pol) == "slow family"


def test_the_writer_marks_what_it_writes_exact_and_the_matcher_reads_it_back():
    path = os.path.join(LITELLM, "model-daily-cap")
    src = open(path, encoding="utf-8").read()
    assert "    exact: true\\n" in src
    assert lane_policy.is_exact_deny(AUTO) and not lane_policy.is_exact_deny("text")
    assert not lane_policy.is_exact_deny({"reason": "daily limit", "kind": "structural"})


def test_allowance_and_denied_agree_on_which_model_a_name_means(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    allowance = _allowance()
    # declared with the shorter name first - the order the first-substring rule got wrong
    text = "model_capacity:\n  gemini-x-flash: 20\n  gemini-x-flash-lite: 1000\nother: 1\n"
    assert allowance("gemini-x-flash-lite", text) == ("gemini-x-flash-lite", 1000)
    assert allowance("gemini-x-flash", text) == ("gemini-x-flash", 20)
    pol = {"deny": {"gemini-x-flash": AUTO}}
    banned = {m: bool(module.denied(_item(m), "code", pol)) for m in ("gemini-x-flash", "gemini-x-flash-lite")}
    assert banned == {"gemini-x-flash": True, "gemini-x-flash-lite": False}
    # a family fragment still reaches a variant nobody named
    assert allowance("gemma-4-31b", "model_capacity:\n  gemma: 30\nother: 1\n") == ("gemma", 30)


# ---------------------------------------------------------------- M2
def _qs():
    return conftest._load_module_from_path(os.path.join(LITELLM, "quota_state.py"), "quota_state_lh", {})


def _row(**window):
    base = {"kind": "monthly", "unit": "requests", "percent": None, "left": 100.0, "limit": 1000.0, "used": None,
            "reset": NOW + 2 * 3600, "status": None, "free_only": False, "hold": True, "stop_percent": 100.0, "floor_share": 0.0}
    base.update(window)
    return {"basket": "x", "billing": "free", "read_at": NOW, "windows": [base]}


def test_a_daily_band_with_no_declared_period_is_not_scarce():
    qs = _qs()
    band = _row(kind="free band", limit=1000.0)
    assert "period_days" not in band["windows"][0]
    assert qs.is_scarce(band, now=NOW) is False
    assert qs.is_scarce(_row(kind="day", limit=1000.0, period_days=1), now=NOW) is False


def test_a_declared_monthly_small_band_is_scarce():
    qs = _qs()
    assert qs.is_scarce(_row(kind="free band", limit=300.0, period_days=30), now=NOW) is True
    assert qs.is_scarce(_row(kind="monthly", limit=300.0), now=NOW) is True
    assert qs.is_scarce(_row(kind="monthly", limit=5000.0), now=NOW) is False          # a big monthly allowance is not scarce
