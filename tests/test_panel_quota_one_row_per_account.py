"""The Now page's quota block lists ONE row per account (owner, 2026-10-18: `openrouter` and `openrouter-free`, one account, showed the same
sentence twice), says in words why an account is spent, and shows a spent credit as information.

The quota state files a window under the allowance basket, the gateway's holds name the registry id; `rigcore.panel.allowance.accounts_of`
knows from the registry (or providers-state.json's `basket`) that they are one. Provider names in the fixtures are invented.
"""
import calendar
import json
import os
import time

import pytest

import conftest  # noqa: F401
import carried_registry_fixture as carried
from rigcore.panel import allowance as al
from rigcore.panel import now as pn

NOW = calendar.timegm(time.strptime("2026-10-18 09:45:00", "%Y-%m-%d %H:%M:%S"))
MIDNIGHT = NOW + 14 * 3600 + 15 * 60
WHY = "free band window 100% used (stops at 100%) (acme-free)"

QUOTA = {"acme-free": {"windows": [
    {"kind": "free band", "unit": "requests", "left": 0.0, "limit": 1000.0, "used": 1000.0, "percent": 100.0, "reset": MIDNIGHT},
    {"kind": "credit", "unit": "usd", "left": -0.2, "limit": 10.0, "used": 10.2, "percent": 102.0, "floor_usd": 1.0, "hold": False}]}}
STATE = {"acme": {"basket": "acme-free", "quota": {"spent": True, "spent_until": MIDNIGHT, "spent_why": WHY}}}
USAGE = {"cooldowns": {"holds": {"known": True, "aliases": {
    "code": [{"model": "m1", "provider": "acme", "until": MIDNIGHT, "why": WHY, "kind": "spent"}],
    "fast": [{"model": "m2", "provider": "acme", "until": MIDNIGHT, "why": WHY, "kind": "spent"}]}}}}
REGISTRY = {"providers": [{"id": "acme", "name": "Acme AI", "allowance": "acme-free"}, {"id": "solo", "name": "Solo"}]}


def _write(path, data):
    path.write_text(json.dumps(data))


def _answer(tmp_path, quota=QUOTA, state=STATE, usage=USAGE, registry=REGISTRY, replan=None):
    if not os.path.abspath(pn.__file__).startswith(os.path.join(conftest.REPO_ROOT, "devtools-stacks")):
        pytest.skip("rigcore.panel.now is the HOST's installed copy in this worker (an earlier module put it first on sys.path): this checkout's page is not what is run")
    mirror, state_dir = tmp_path / "mirror", tmp_path / "state"
    mirror.mkdir(exist_ok=True)
    state_dir.mkdir(exist_ok=True)
    _write(mirror / "quota-state.json", {"baskets": quota})
    if registry is not None:
        carried.write(mirror / "providers-registry.merged.json", registry)
    for name, data in (("providers-state.json", {"providers": state}), ("usage.json", usage),
                       ("quota-replan.json", replan)):
        if data is not None:
            _write(mirror / name, data)
    return pn.now_answer({}, str(mirror), str(state_dir), NOW)["quotas"]


def test_one_account_filed_under_its_id_and_its_basket_is_one_row_with_the_registry_name(tmp_path):
    entries = _answer(tmp_path)
    assert [e["provider"] for e in entries] == ["acme-free"], "not 'acme' and 'acme-free' side by side"
    entry = entries[0]
    assert entry["name"] == "Acme AI" and entry["spent"]["until"] == MIDNIGHT and entry["spent"]["why"] == WHY
    assert sorted(w["kind"] for w in entry["windows"]) == ["credit", "free band"], "the windows of both names, once each"


def test_without_a_registry_the_state_file_still_knows_the_two_names_are_one(tmp_path):
    entries = _answer(tmp_path, registry=None)
    assert [e["provider"] for e in entries] == ["acme-free"] and entries[0]["name"] == "acme"
    assert len(entries[0]["windows"]) == 2


def test_the_hold_under_the_basket_and_the_quota_under_the_id_are_merged_too(tmp_path):
    state = {"acme": {"basket": "acme-free", "quota": {"spent": False}}}
    usage = {"cooldowns": {"holds": {"known": True, "aliases": {"code": [
        {"model": "m1", "provider": "acme-free", "until": MIDNIGHT, "why": "held", "kind": "spent"}]}}}}
    entries = _answer(tmp_path, state=state, usage=usage)
    assert len(entries) == 1 and entries[0]["provider"] == "acme-free" and entries[0]["spent"]["until"] == MIDNIGHT


def test_two_different_accounts_are_never_merged(tmp_path):
    quota = dict(QUOTA, solo={"windows": [{"kind": "day", "unit": "requests", "left": 50.0, "limit": 100.0, "reset": MIDNIGHT}]})
    entries = _answer(tmp_path, quota=quota)
    assert sorted(e["provider"] for e in entries) == ["acme-free", "solo"]
    assert next(e for e in entries if e["provider"] == "solo")["name"] == "Solo"


def test_a_window_both_names_carry_is_listed_once(tmp_path):
    windows = [{"key": "a:day", "provider": "acme", "kind": "day", "unit": "requests", "left": 1, "limit": 2, "level": "down"},
               {"key": "b:day", "provider": "acme-free", "kind": "day", "unit": "requests", "left": 1, "limit": 2, "level": "down"}]
    got = al.blocks(windows, STATE, USAGE, {}, NOW, REGISTRY)
    assert len(got) == 1 and len(got[0]["windows"]) == 1


def test_a_window_at_its_limit_is_a_window_reason_with_used_and_limit_for_the_sentence(tmp_path):
    entry = _answer(tmp_path)[0]
    assert entry["reason"] == "window"
    free = next(w for w in entry["windows"] if w["kind"] == "free band")
    assert (free["used"], free["limit"], free["unit"], free["reset"]) == (1000.0, 1000.0, "requests", MIDNIGHT) and free["binding"]


def test_a_402_is_a_payment_reason_and_a_spent_dollar_balance_a_credit_reason(tmp_path):
    state = {"pay": {"basket": "pay", "quota": {"spent": True, "spent_until": MIDNIGHT, "spent_why": "HTTP 402, the owner has to act (a payment method)"}},
             "bal": {"basket": "bal", "quota": {"spent": True, "spent_until": MIDNIGHT, "spent_why": "the balance reads zero"}},
             "odd": {"basket": "odd", "quota": {"spent": True, "spent_until": MIDNIGHT, "spent_why": "something the gateway said"}}}
    quota = {"bal": {"windows": [{"kind": "month", "unit": "usd", "left": 0.0, "limit": 5.0, "reset": MIDNIGHT}]}}
    by = {e["provider"]: e for e in _answer(tmp_path, quota=quota, state=state, usage={}, registry=None)}
    assert by["pay"]["reason"] == "payment" and by["bal"]["reason"] == "credit" and by["odd"]["reason"] == "other"
    assert by["pay"]["windows"] == [] and by["pay"]["spent"]["why"].startswith("HTTP 402"), "the raw words are kept for the tooltip"


def test_a_credit_below_its_floor_is_shown_as_used_of_limit_even_when_it_holds_nothing(tmp_path):
    state = {"acme": {"basket": "acme-free", "quota": {"spent": False}}}
    quota = {"acme-free": {"windows": [QUOTA["acme-free"]["windows"][1]]}}
    entry = _answer(tmp_path, quota=quota, state=state, usage={})[0]
    assert entry["spent"] is None, "the credit does not hold the account"
    credit = entry["windows"][0]
    assert credit["unit"] == "usd" and credit["level"] == "down" and not credit.get("dim")
    assert (credit["used"], credit["limit"], credit["left"], credit["floor"]) == (10.2, 10.0, -0.2, 1.0)


def test_a_credit_with_no_used_figure_is_derived_from_limit_and_balance(tmp_path):
    quota = {"acme-free": {"windows": [{"kind": "credit", "unit": "usd", "left": 6.5, "limit": 10.0, "floor_usd": 1.0}]}}
    credit = _answer(tmp_path, quota=quota, state={}, usage={})[0]["windows"][0]
    assert credit["used"] == 3.5 and credit["level"] == "ok"


def test_the_page_words_the_spent_account_and_keeps_the_raw_sentence_in_a_tooltip():
    path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "pages", "now.html")
    with open(path, encoding="utf-8") as handle:
        page = handle.read()
    for key in ("o_spentWin", "o_spentPay", "o_spentCredit", "o_creditUsed", "k_free_band", "k_credit"):
        assert page.count(key + ":") == 2, "%s is worded in both languages" % key
    assert "безкоштовні запити" in page and "free requests" in page
    assert 'tip = " title=\'" + esc(e.spent ? e.spent.why' in page, "the gateway's own words ride in a tooltip"
    assert "e.name || e.provider" in page, "the row carries the provider's display name"
    assert 't("o_creditUsed"' in page, "a spent credit reads 'used of limit'"
