"""`rigcore.panel.allowance` + `rigcore.panel.now.quotas`: the Now page's "Квоти й запас" block and the /providers card read ONE answer
(rig-panel-2026-10-06). A window shows what is left of what limit in its OWN unit (the measured defect: neurons shown as «88,91 з 100»,
requests as «100 з 100»); a spent provider is listed with its reason and return time even with no window of its own, its binding window
leads and its other windows are dimmed, never green; a MODEL held after a 429 is not a spent provider.

Provider names in the fixtures are invented.
"""
import calendar
import json
import time

import conftest  # noqa: F401
from rigcore.panel import allowance as al
from rigcore.panel import now as pn
from rigcore.panel import provider_state as ps

NOW = calendar.timegm(time.strptime("2026-10-06 14:00:00", "%Y-%m-%d %H:%M:%S"))
MONTH = NOW + 5 * 86400


def _write(path, data):
    path.write_text(json.dumps(data))


def _answer(tmp_path, quota, state=None, usage=None, replan=None):
    mirror, state_dir = tmp_path / "mirror", tmp_path / "state"
    mirror.mkdir(exist_ok=True)
    state_dir.mkdir(exist_ok=True)
    _write(mirror / "quota-state.json", {"baskets": quota})
    if state is not None:
        _write(mirror / "providers-state.json", {"providers": state})
    if usage is not None:
        _write(mirror / "usage.json", usage)
    if replan is not None:
        _write(mirror / "quota-replan.json", replan)
    return pn.now_answer({}, str(mirror), str(state_dir), NOW)["quotas"]


QUOTA = {
    "alpha": {"windows": [{"kind": "day", "unit": "neurons", "left": 8891.4, "limit": 10000.0, "percent": 11.09, "reset": NOW + 3600}]},
    "beta": {"windows": [{"kind": "monthly", "unit": "requests", "left": 200.0, "limit": 200.0, "percent": 0.0, "reset": NOW + 86400}]},
    "gamma": {"windows": [
        {"kind": "free band", "unit": "requests", "left": 1000.0, "limit": 1000.0, "percent": 0.0, "reset": NOW + 3600},
        {"kind": "credit", "unit": "usd", "left": -0.2, "limit": 10.0, "percent": 102.0, "floor_usd": 1.0}]},
    "delta": {"windows": [
        {"kind": "rolling", "unit": "percent", "left": None, "limit": None, "percent": 0.0, "reset": NOW + 3600},
        {"kind": "weekly", "unit": "percent", "left": None, "limit": None, "percent": 0.0, "reset": NOW + 86400},
        {"kind": "monthly", "unit": "percent", "left": None, "limit": None, "percent": 100.0, "reset": MONTH, "status": "rate-limited"}]},
}


def test_a_window_shows_what_is_left_of_what_limit_in_its_own_unit(tmp_path):
    by = {e["provider"]: {w["kind"]: w for w in e["windows"]} for e in _answer(tmp_path, QUOTA)}
    day = by["alpha"]["day"]
    assert (day["left"], day["limit"], day["unit"]) == (8891.4, 10000.0, "neurons"), "not 88,91 of 100"
    month = by["beta"]["monthly"]
    assert (month["left"], month["limit"], month["unit"]) == (200.0, 200.0, "requests"), "not 100 of 100"
    assert (by["gamma"]["free band"]["left"], by["gamma"]["free band"]["limit"]) == (1000.0, 1000.0)
    assert by["delta"]["weekly"]["unit"] == "%" and by["delta"]["weekly"]["left"] == 100.0, "a percent-only window says %"


def test_a_credit_window_is_shown_and_a_negative_balance_is_down(tmp_path):
    credit = next(w for e in _answer(tmp_path, QUOTA) if e["provider"] == "gamma" for w in e["windows"] if w["kind"] == "credit")
    assert credit["unit"] == "usd" and credit["left"] == -0.2 and credit["level"] == "down" and credit["floor"] == 1.0


def test_a_spent_providers_binding_window_leads_and_its_other_windows_are_dimmed_never_green(tmp_path):
    state = {"d": {"basket": "delta", "quota": {"spent": True, "spent_until": MONTH, "spent_why": "monthly: the provider says rate-limited"}}}
    entry = next(e for e in _answer(tmp_path, QUOTA, state) if e["provider"] == "delta")
    assert entry["spent"] == {"until": MONTH, "why": "monthly: the provider says rate-limited"}
    by = {w["kind"]: w for w in entry["windows"]}
    assert by["monthly"]["binding"] is True and by["monthly"]["level"] == "down" and not by["monthly"].get("dim")
    for kind in ("rolling", "weekly"):
        assert by[kind]["dim"] is True and by[kind]["level"] == "dim" and by[kind]["binding"] is False
    assert [e["provider"] for e in _answer(tmp_path, QUOTA, state)][0] == "delta", "the spent provider is listed first"


def test_a_provider_the_gateway_holds_out_is_listed_with_its_reason_even_with_no_window_of_its_own(tmp_path):
    state = {"m": {"basket": "epsilon", "quota": {"spent": True, "spent_until": MONTH, "spent_why": "HTTP 402, an allowance spent", "windows": []}},
             "n": {"basket": "gamma", "quota": {"spent": False}}}
    entries = _answer(tmp_path, QUOTA, state)
    epsilon = next(e for e in entries if e["provider"] == "epsilon")
    assert epsilon["windows"] == [] and epsilon["spent"]["until"] == MONTH and "402" in epsilon["spent"]["why"]
    assert next(e for e in entries if e["provider"] == "gamma")["spent"] is None, "a window alone does not make a provider spent"
    # a provider spent in the past is not spent now
    gone = {"m": {"basket": "epsilon", "quota": {"spent": True, "spent_until": NOW - 5}}}
    assert all(e["provider"] != "epsilon" for e in _answer(tmp_path, QUOTA, gone))


def test_a_spent_verdict_comes_from_the_holds_or_the_replanner_when_the_quota_says_nothing(tmp_path):
    usage = {"cooldowns": {"holds": {"known": True, "aliases": {"code": [
        {"model": "m1", "provider": "zeta", "until": MONTH, "why": "monthly: spent", "kind": "spent"},
        {"model": "m2", "provider": "zeta", "until": MONTH, "why": "monthly: spent", "kind": "spent"}]}}}}
    entries = _answer(tmp_path, QUOTA, {}, usage, {"waiting": {"eta": {"until": NOW + 600}}})
    assert next(e for e in entries if e["provider"] == "zeta")["spent"] == {"until": MONTH, "why": "monthly: spent"}
    assert next(e for e in entries if e["provider"] == "eta")["spent"] == {"until": NOW + 600, "why": ""}


def test_a_model_held_after_a_429_is_a_partial_hold_and_not_a_spent_provider():
    usage = {"cooldowns": {"holds": {"known": True, "aliases": {
        "fast": [{"model": "m1", "provider": "theta", "until": NOW + 900, "why": "a 429 held it", "kind": "held"},
                 {"model": "m9", "provider": "theta", "until": 0, "why": "", "kind": ""}],
        "bulk": [{"model": "m1", "provider": "theta", "until": NOW + 900, "why": "a 429 held it", "kind": "held"},
                 {"model": "m2", "provider": "theta", "until": NOW + 7200, "why": "a 429 held it", "kind": "held"},
                 {"model": "m3", "provider": "theta", "until": NOW - 5, "why": "over", "kind": "held"}]}}}}
    held = al.holds_of(usage, NOW)
    assert sorted(held["theta"]["models"]) == ["m1", "m2"] and held["theta"]["spent"] is None, "an expired or empty row holds nothing"
    got = al.reading({"spent": False}, held["theta"], None, NOW)
    assert got["spent"] is None
    assert got["held"]["n"] == 2 and got["held"]["first"] == NOW + 900 and got["held"]["last"] == NOW + 7200
    assert al.reading({}, None, None, NOW) == {"spent": None, "held": None}
    spent = al.reading({"spent": True, "spent_until": MONTH}, held["theta"], None, NOW)
    assert spent["spent"]["until"] == MONTH and spent["held"] is None, "a spent provider has all its models held by that"


def _row(**extra):
    row = {"state": "working", "key_present": True, "in_catalogue": 6, "calls": 40, "failed": 30, "added": True, "seen": True,
           "last_error": "daily request limit reached", "plan": None}
    row.update(extra)
    return row


def test_the_chip_of_a_provider_with_some_models_held_says_so_and_does_not_call_the_whole_quota_spent():
    held = al.reading({"spent": False}, {"models": {"m1": {"until": NOW + 900}, "m2": {"until": NOW + 7200}}}, None, NOW)
    chip = ps.provider_view(_row(allowance_state=held), None, NOW)
    assert chip["reason"]["code"] == "models_held" and chip["chip"] == "waiting"
    assert chip["reason"]["vars"]["n"] == 2 and chip["reason"]["vars"]["time"].endswith("UTC")
    plain = ps.provider_view(_row(), None, NOW)
    assert plain["reason"]["code"].startswith("quota_spent"), "without a hold the refusal text is read as before"
    spent = al.reading({"spent": True, "spent_until": MONTH}, None, None, NOW)
    assert ps.provider_view(_row(allowance_state=spent), None, NOW)["reason"]["code"] == "quota_spent"


def test_an_account_at_its_owners_money_ceiling_is_spent_for_that_reason_and_not_as_a_spent_credit(tmp_path):
    """The window `quota-watch` writes for `paid_daily_usd` (kind `daily money ceiling`, unit usd, limit = the ceiling): at its limit the
    account is spent until its reset, the Now page words it as the ceiling - not as "credit spent" (a balance) and not as a payment problem."""
    until = NOW + 3 * 3600
    window = {"kind": "daily money ceiling", "unit": "usd", "used": 0.3, "limit": 0.25, "left": -0.05, "percent": 120.0, "reset": until}
    state = {"alpha": {"basket": "alpha", "quota": {"spent": True, "spent_until": until,
                                                    "spent_why": "daily money ceiling window 120% used (stops at 100%) (alpha)"}}}
    entry = next(e for e in _answer(tmp_path, {"alpha": {"windows": [window]}}, state=state) if e["provider"] == "alpha")
    assert entry["spent"]["until"] == until and entry["reason"] == "ceiling", entry["reason"]
    row = entry["windows"][0]
    assert row["unit"] == "usd" and row["binding"] and row["used"] == 0.3 and row["limit"] == 0.25 and row["level"] == "down"
    under = dict(window, used=0.1, left=0.15, percent=40.0)
    entry = next(e for e in _answer(tmp_path, {"alpha": {"windows": [under]}}, state={}) if e["provider"] == "alpha")
    assert entry["spent"] is None and entry["reason"] is None and entry["windows"][0]["level"] == "ok"
