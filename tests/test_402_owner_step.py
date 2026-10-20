"""A 402 that asks for a payment method is the owner's step, not a spent allowance
(rig-model-2026-10-06-a-402-that-asks-for-a-payment-method-is-the-owners-step-not-a-spent-allowance, gateway side).

Live evidence 2026-10-06: SambaNova answered both free models `HTTP 402 {"error":{"balance_units":0,"billing_portal_url":
"https://cloud.sambanova.ai/plans/billing","code":"PAYMENT_METHOD_REQUIRED",...}}`; Mistral's 402 says `API budget exhausted.` and
OpenRouter's `Insufficient credits`. Fixtures only: files under tmp_path, the checkout's registry.
"""
import json
import os

import conftest
from test_quota_replan import ANCHOR, LITELLM, _gate, _replan, _write

REGISTRY = os.path.join(LITELLM, "providers-registry.json")
SAMBA_BODY = ('{"error":{"balance_units":0,"billing_portal_url":"https://cloud.sambanova.ai/plans/billing",'
              '"code":"PAYMENT_METHOD_REQUIRED","message":"A payment method is required. Add one at the billing page."}}')
SAMBA_NOTE = "HTTP 402 - " + SAMBA_BODY


def _registry():
    with open(REGISTRY, encoding="utf-8") as handle:
        return {p["id"]: p for p in json.load(handle)["providers"]}


def _state(tmp_path, **row):
    base = {"basket": "sambanova", "key_present": True, "calls": 0, "failed": 0, "last_error": SAMBA_NOTE[:90], "note": SAMBA_NOTE,
            "state": "failing"}
    base.update(row)
    _write(tmp_path / "providers-state.json", {"version": 1, "written": ANCHOR, "providers": {"sambanova": base}})


# --- classification by words -----------------------------------------------------------------------------

def test_a_402_is_classified_by_its_words(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    owner = gate.classify_402(SAMBA_NOTE)
    assert owner["kind"] == "needs_owner" and owner["billing_url"] == "https://cloud.sambanova.ai/plans/billing"
    assert "payment" in owner["reason"]
    assert gate.classify_402("HTTP 402 - API budget exhausted.")["kind"] == "spent"
    assert gate.classify_402("HTTP 402 - Insufficient credits. Add more using https://openrouter.ai/settings/credits")["kind"] == "spent"
    assert gate.classify_402("Please add a credit card to continue")["kind"] == "needs_owner"
    assert gate.classify_402("an unpaid invoice blocks the account")["kind"] == "needs_owner"
    assert gate.classify_402("monthly quota resets on the 1st; see https://x.test/billing")["kind"] == "spent", "a stated reset is a clock"


# --- the gate holds it, the panel reads why --------------------------------------------------------------

def test_a_needs_owner_402_is_held_with_its_reason_and_billing_url_and_never_a_clock(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    _state(tmp_path)
    held = gate.quota_402(now=ANCHOR + 60)["sambanova"]
    assert held["kind"] == "needs_owner" and held["billing_url"].endswith("/plans/billing") and held["reason"]
    assert held["retry_at"] == held["next_check"] == ANCHOR + 3600, "asked again within the hour, no month or day to wait for"
    spent = gate.spent_now(ANCHOR + 60)
    assert any("owner has to act" in why for _until, why, _free in spent.values()), spent
    assert gate.quota_402(now=ANCHOR + 3601) == {}, "due: the timer's question"


def test_a_probe_that_answers_ends_the_hold_and_a_probe_that_does_not_is_never_a_ban(tmp_path, monkeypatch):
    timer = _replan(tmp_path, monkeypatch)
    _state(tmp_path)
    timer.tick(now=ANCHOR + 60)
    for later in (ANCHOR + 3700, ANCHOR + 7400, ANCHOR + 24 * 3600):
        assert timer.tick(now=later, probe=lambda basket: "402") == []
    state = json.load(open(str(tmp_path / "quota-replan.json")))
    assert not state.get("permanent"), "a payment method is the owner's step, not a ban after a return time"
    told = [n for n in timer.calls["notices"] if "owner" in n[2]]
    assert len(told) == 1 and "https://cloud.sambanova.ai/plans/billing" in told[0][2], timer.calls["notices"]
    assert timer.tick(now=ANCHOR + 24 * 3600 + 4000, probe=lambda basket: "ok") == ["sambanova"]
    assert timer.calls["plan"] == 1


def test_the_planner_pause_carries_the_owner_reason_and_billing_url(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    _state(tmp_path)
    module = conftest.load_model_plan(tmp_path)
    conftest.fake_modules(monkeypatch, module, {"quota_gate": gate})
    rule = module.quota_pauses(now=ANCHOR + 60)["sambanova"]
    assert rule["needs_owner"] and rule["billing_url"].endswith("/plans/billing") and rule["owner_reason"]
    why = module.why_none("sambanova", {"paused": {"sambanova": rule}})
    assert why["code"] == "needs_owner" and why["code"] in module.WHY_NONE_CODES
    assert why["vars"]["billing_url"].endswith("/plans/billing") and why["vars"]["reason"]


# --- the registry's access kinds and the free tier -------------------------------------------------------

def test_sambanova_is_a_free_tier_behind_a_card_and_stays_not_free():
    entry = _registry()["sambanova"]
    assert entry["access"] == "free_tier_card" and entry["free"] is False
    tier = entry["free_tier"]
    assert sorted(tier["models"]) == sorted(["DeepSeek-V3.1", "Meta-Llama-3.3-70B-Instruct", "gpt-oss-120b"])
    assert tier["limits"] == {"rpm": 20, "rpd": 20, "tpd": 200000}


def test_openrouter_is_a_free_tier_with_a_one_time_topup():
    entry = _registry()["openrouter"]
    assert entry["access"] == "free_tier_topup"
    assert entry["free_tier"]["limits"]["rpd"] == 50 and entry["free_tier"]["topup"]["limits"]["rpd"] == 1000
    assert entry["free_tier"]["topup"]["once"] is True


def test_the_free_tier_reader_covers_by_id_and_limits_a_day_by_the_request_size():
    free_tier = conftest._load_module_from_path(os.path.join(LITELLM, "free_tier.py"), "free_tier_t", {})
    spec = free_tier.spec_of(_registry()["sambanova"])
    assert free_tier.covers(spec, "gpt-oss-120b") and free_tier.covers(spec, "vendor/DeepSeek-V3.1")
    assert not free_tier.covers(spec, "Llama-4-Maverick")
    assert free_tier.day_capacity(spec, 3000) == 20, "a small call: the request limit binds"
    assert free_tier.day_capacity(spec, 55000) == 3, "an agent step: 200000 tokens a day is three of them"
    assert free_tier.spec_of(_registry()["nvidia_nim"]) is None
    assert free_tier.probe_first(["Llama-4-Maverick", "gpt-oss-120b"], spec)[0] == "gpt-oss-120b"


def test_free_models_become_eligible_only_once_a_call_shows_the_card_is_attached(tmp_path, monkeypatch):
    monkeypatch.setenv("PROVIDER_REGISTRY", REGISTRY)
    module = conftest.load_model_plan(tmp_path)
    module.PROVIDER_STATE_FILE = str(tmp_path / "providers-state.json")
    module._JSON_CACHE.clear()
    _state(tmp_path, error_kind="needs_owner", answers=False)
    assert module.free_tier_of("sambanova", "gpt-oss-120b") is None, "the card is not attached yet"
    for row in ({"state": "working", "calls": 3, "failed": 0, "answers": True, "last_error": "", "note": ""},):
        module._JSON_CACHE.clear()
        _state(tmp_path, **row)
        spec = module.free_tier_of("sambanova", "gpt-oss-120b")
        assert spec and spec["limits"]["rpd"] == 20
        assert module.free_tier_of("sambanova", "Llama-4-Maverick") is None, "a model outside the tier stays priced"
