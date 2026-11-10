"""rig-model-2026-10-05-a-models-price-comes-from-its-provider-and-the-paid-switch-only-gates-paid-models.

A model's price comes from its provider; a model with no stated price is not free by default; the allowance kind of an ACCOUNT decides
what no price can; the paid switch gates priced models only; OpenCode Zen (metered, with free models) and Go (a subscription) are two
registry entries read from their own listings. Fixtures only: a fake listing, a fake price table, a fixture catalogue and policy.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys

import pytest
import yaml

import conftest
from test_last_chance import _catalogue, _model, _policy, _world                   # noqa: F401

LITELLM = conftest.GATEWAY_DIR


def _load(name, filename):
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    loader = importlib.machinery.SourceFileLoader(name, conftest.gateway_file(filename))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


REGISTRY = {"providers": [
    {"id": "zen_x", "allowance": "zen-x", "env": ["ZEN_KEY"],
     "adapter": {"catalog": {"url": "https://zen.test/v1/models", "auth": "bearer", "free_marker": "-free", "models_dev": "zenx"},
                 "quota": {"billing": "metered", "meters": []}}},
    {"id": "plan_x", "allowance": "plan-x", "env": ["ZEN_KEY"],
     "adapter": {"catalog": {"url": "https://zen.test/go/v1/models", "auth": "bearer", "free_marker": "-free", "models_dev": "planx"},
                 "quota": {"billing": "flat", "meters": [{"source": "http", "url": "https://zen.test/go/usage"}]}}},
]}


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    module = _load("t_model_catalog", "model-catalog")
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps(REGISTRY))
    monkeypatch.setattr(module, "OLLAMA_REGISTRY", str(registry))
    monkeypatch.setattr(module, "key", lambda name: "k" if name == "ZEN_KEY" else "")
    return module


def _listing(module, monkeypatch, ids):
    monkeypatch.setattr(module, "get", lambda url, headers=(): {"data": [{"id": i} for i in ids]})


# ------------------------------------------------------------------------------------------ no default price

def test_a_row_has_no_default_price_and_no_default_free(catalog):
    row = catalog.rec("nim", "vendor/m")
    assert row["free"] is None and row["price_in"] is None and row["price_out"] is None
    assert catalog.rec("p", "m", 0, 0.0, 0.0)["free"] is True
    assert catalog.rec("p", "m", 0, 0.4, 1.2)["free"] is False
    assert catalog.rec("p", "m", 0, 0.0, None)["free"] is None, "half a price is no price"
    assert catalog.rec("p", "m", 0, free=True)["free"] is True and catalog.rec("p", "m", 0, free=True)["price_in"] is None


def test_openrouter_prices_come_from_its_listing_and_a_model_without_one_is_unknown(catalog, monkeypatch):
    monkeypatch.setattr(catalog, "get", lambda url, headers=(): {"data": [
        {"id": "a/free-by-suffix:free", "context_length": 8000, "pricing": {}},
        {"id": "b/free-by-price", "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "c/priced", "pricing": {"prompt": "0.000002", "completion": "0.000004"}},
        {"id": "d/no-price-stated"},
        {"id": "e/prompt-only", "pricing": {"prompt": "0"}},
    ]})
    monkeypatch.setattr(catalog, "OLLAMA_REGISTRY", os.path.join(LITELLM, "providers-registry.json"))     # the shipped registry's listing description
    rows = {r["id"]: r for r in catalog.registry_listing("openrouter")}      # one account, one list: each row carries its own price class
    assert {r["provider"] for r in rows.values()} == {"openrouter"}
    free = {i: r for i, r in rows.items() if r["free"] is True}
    paid = rows
    assert set(free) == {"a/free-by-suffix:free", "b/free-by-price"}
    assert paid["c/priced"]["free"] is False and paid["c/priced"]["price_in"] == 2.0 and paid["c/priced"]["price_out"] == 4.0
    for unknown in ("d/no-price-stated", "e/prompt-only"):
        assert paid[unknown]["free"] is None, "a model that states no price is not free"


# ------------------------------------------------------------------------------------------ one listing per plan

def test_a_listing_is_read_from_the_registry_and_only_the_vendors_free_marker_makes_a_model_free(catalog, monkeypatch):
    _listing(catalog, monkeypatch, ["space-bunny-free", "longcat-2.5-preview-free", "big-model", "big-pickle"])
    rows = {r["id"]: r for r in catalog.registry_listing("zen-x")}
    assert rows["space-bunny-free"]["free"] is True and rows["longcat-2.5-preview-free"]["free"] is True
    assert rows["big-model"]["free"] is None and rows["big-pickle"]["free"] is None, "no marker and no price: unknown"
    assert all(r["provider"] == "zen-x" for r in rows.values())


def test_a_provider_with_a_registry_catalog_needs_no_function_written_for_it(catalog, monkeypatch):
    assert set(catalog.registry_listings()) == {"zen-x", "plan-x"}
    assert not {"zen-x", "plan-x"} & set(catalog.PROVIDERS), "no function, no table"
    _listing(catalog, monkeypatch, ["a-free"])
    assert [r["id"] for r in catalog.registry_listings()["zen-x"]()] == ["a-free"]


def test_a_flat_plans_models_are_included_not_free_and_a_missing_key_is_an_error_not_a_roster(catalog, monkeypatch):
    _listing(catalog, monkeypatch, ["m1", "m2", "m3-free"])
    rows = {r["id"]: r for r in catalog.registry_listing("plan-x")}
    assert all(r["included"] is True for r in rows.values()), "prepaid by the subscription"
    assert rows["m1"]["free"] is None and rows["m2"]["free"] is None, "free means the provider states a price of zero, nothing else"
    assert rows["m3-free"]["free"] is True, "the vendor's own free marker still says free"
    _listing(catalog, monkeypatch, ["m1"])
    assert "included" not in catalog.registry_listing("zen-x")[0], "a metered account's rows are not included in anything"
    monkeypatch.setattr(catalog, "key", lambda name: "")
    assert catalog.registry_listing("plan-x") == {"__error__": "no key"}
    assert catalog.registry_listing("nobody") == {"__error__": "no catalog in the registry"}


def test_zen_and_go_are_two_entries_of_the_shipped_registry_each_with_its_own_quota_adapter():
    registry = json.load(open(os.path.join(LITELLM, "providers-registry.json"), encoding="utf-8"))
    entries = {p["id"]: p for p in registry["providers"]}
    zen, go = entries["opencode_zen"], entries["opencode"]
    assert zen["allowance"] == "opencode-zen" and go["allowance"] == "opencode-go"
    assert zen["adapter"]["quota"]["billing"] == "metered" and go["adapter"]["quota"]["billing"] == "flat"
    assert zen["api_base"] != go["api_base"] and zen["adapter"]["catalog"]["url"] != go["adapter"]["catalog"]["url"]
    assert zen["adapter"]["catalog"]["models_dev"] == "opencode" and go["adapter"]["catalog"]["models_dev"] == "opencode-go"
    assert json.load(open(os.path.join(conftest.REPO_ROOT, "docs", "providers-registry.json"), encoding="utf-8")) == registry


# ------------------------------------------------------------------------------------------ the provider's own table

def _table(module, monkeypatch, exact):
    monkeypatch.setattr(module, "external_index", lambda: ({"nothing-matches-this": {}}, exact))


def test_the_providers_own_price_table_prices_a_row_zero_included(catalog, monkeypatch):
    _table(catalog, monkeypatch, {"zenx/space-bunny-free": {"price_in": 0.0, "price_out": 0.0, "context": 64000},
                                  "zenx/big-model": {"price_in": 2.5, "price_out": 15.0, "context": 200000}})
    items = {"zen-x": [catalog.rec("zen-x", i) for i in ("space-bunny-free", "big-model", "unlisted")]}
    catalog.apply_external(items)
    rows = {r["id"]: r for r in items["zen-x"]}
    assert rows["space-bunny-free"]["free"] is True and rows["space-bunny-free"]["price_in"] == 0.0
    assert rows["big-model"]["free"] is False and rows["big-model"]["price_in"] == 2.5 and rows["big-model"]["context"] == 200000
    assert rows["unlisted"]["free"] is None and rows["unlisted"]["price_in"] is None


def test_a_flat_plans_table_price_is_the_purse_price_and_a_missing_one_is_unknown(catalog, monkeypatch):
    _table(catalog, monkeypatch, {"planx/m1": {"price_in": 0.3, "price_out": 1.2}, "planx/m0": {"price_in": 0.0, "price_out": 0.0}})
    items = {"plan-x": [dict(catalog.rec("plan-x", i), included=True) for i in ("m1", "m2", "m0")]}
    catalog.apply_external(items)
    rows = {r["id"]: r for r in items["plan-x"]}
    assert rows["m1"]["free"] is False and rows["m1"]["included"] is True, "a stated price is not free, plan or no plan"
    assert rows["m1"]["purse_in"] == 0.3 and rows["m1"]["purse_out"] == 1.2
    assert rows["m0"]["free"] is True, "a stated zero is free"
    assert rows["m2"].get("purse_unknown") is True and "purse_in" not in rows["m2"], "an unpriced model is not given the median"


def test_a_price_found_at_another_provider_never_makes_an_unpriced_model_free_or_priced(catalog, monkeypatch):
    monkeypatch.setattr(catalog, "external_index",
                        lambda: ({"shared-model": {"price_in": 3.0, "price_out": 9.0}}, {"shared-model": {"price_in": 3.0, "price_out": 9.0}}))
    items = {"nim": [catalog.rec("nim", "vendor/shared-model")],
             "or": [dict(catalog.rec("or", "vendor/shared-model", free=False))]}
    catalog.apply_external(items)
    assert items["nim"][0]["free"] is None and items["nim"][0]["price_in"] is None
    assert items["or"][0]["price_in"] == 3.0, "a row the provider called priced, with no figure, takes the figure"


def test_the_litellm_table_has_no_zero_for_a_price_it_does_not_state(catalog, monkeypatch):
    monkeypatch.setattr(catalog, "cached_json", lambda url, name, max_age=86400: (
        {} if name == "models.dev.json" else {"a": {"max_input_tokens": 1000}, "b": {"input_cost_per_token": 0.0, "output_cost_per_token": 0.0}}))
    _norm, exact = catalog.external_index()
    assert exact["a"]["price_in"] is None and exact["b"]["price_in"] == 0.0


# ------------------------------------------------------------------------------------------ the account's allowance kind

def test_a_refusal_names_the_allowance_kind_and_the_quota_state_keeps_it_per_key_and_model(tmp_path):
    qs = _load("t_quota_state", "quota_state.py")
    patterns = {"free": "free[_-]?tier", "paid": "paid[_-]?tier"}
    text = "Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 20, model: gemini-x"
    assert qs.kind_from_text(text, patterns) == "free" and qs.kind_from_text("rate limited", patterns) is None
    assert qs.kind_from_text("free_tier and paid_tier both", patterns) == "paid", "a paying account that quotes the free tier is paying"
    assert qs.kind_from_text(text, None) is None
    path = str(tmp_path / "quota-state.json")
    now = 1_800_000_000.0
    assert qs.record_kind("GEMINI_API_KEY", "gemini-x", "free", "refusal text", now, path) is True
    assert qs.record_kind("GEMINI_API_KEY", "gemini-x", "free", "refusal text", now + 60, path) is False, "an unchanged reading is not rewritten"
    kinds = qs.load_kinds(path)
    assert qs.kind_of(kinds, "GEMINI_API_KEY", "gemini-x", now + 1) == "free"
    assert qs.kind_of(kinds, "GEMINI_API_KEY", "models/gemini-x", now + 1) == "free", "the vendor path does not matter"
    assert qs.kind_of(kinds, "OTHER_KEY", "gemini-x", now + 1) is None, "another key is another account"
    assert qs.kind_of(kinds, "GEMINI_API_KEY", "gemini-x", now + qs.KIND_BELIEVED + 1) is None, "an old reading is not believed"
    assert qs.record_kind("GEMINI_API_KEY", "gemini-x", "paid", "refusal text", now + 2, path) is True
    assert qs.kind_of(qs.load_kinds(path), "GEMINI_API_KEY", "gemini-x", now + 3) == "paid"


def test_the_watcher_rewrites_the_baskets_and_keeps_the_kinds(tmp_path):
    qs = _load("t_quota_state", "quota_state.py")
    path = str(tmp_path / "quota-state.json")
    now = 1_800_000_000.0
    qs.record_kind("K", "m", "free", "x", now, path)
    payload = qs.keep_kinds({"version": 1, "written": now, "baskets": {"b": {}}}, path, now + 5)
    assert payload["baskets"] == {"b": {}} and payload["kinds"]["K|m"]["kind"] == "free"
    stale = qs.keep_kinds({"baskets": {}}, path, now + qs.KIND_BELIEVED + 1)
    assert "kinds" not in stale
    assert qs.load(path) == {}, "the baskets reader does not see the kinds"


def test_a_gate_records_the_kind_a_429_names_for_the_key_and_model(tmp_path, monkeypatch):
    gate = _load("t_quota_gate_kind", "quota_gate.py")
    state = str(tmp_path / "quota-state.json")
    monkeypatch.setattr(gate, "QUOTA_FILE", state)
    monkeypatch.setattr(gate.provider_map, "adapter", lambda name: {"kinds": {"free": "free[_-]?tier"}} if name == "gemini" else {})
    handler = gate.QuotaGate()
    handler._learn_kind(("GEMINI_API_KEY", "gemini-x"), "gemini", "metric: generate_content_free_tier_requests, limit: 20", 1_800_000_000.0)
    handler._learn_kind(("MISTRAL_API_KEY", "m"), "mistral", "metric: free_tier_requests", 1_800_000_000.0)
    kinds = gate.quota_state.load_kinds(state)
    assert list(kinds) == ["GEMINI_API_KEY|gemini-x"] and kinds["GEMINI_API_KEY|gemini-x"]["kind"] == "free"


# ------------------------------------------------------------------------------------------ the planner

def test_a_row_is_free_on_a_stated_price_else_only_while_the_account_says_so(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    monkeypatch.setattr(module.provider_map, "env_of", lambda name: "ACME_KEY")
    monkeypatch.setattr(module.provider_map, "is_local", lambda name, api_base=None: name == "ollama")
    free_accounts = {"nim"}
    assert module.settled_free({"id": "m", "free": True}, "nim", set()) is True
    assert module.settled_free({"id": "m", "free": True}, "x", set()) is False, "an account the registry does not know: unknown, never free"
    assert module.settled_free({"id": "m", "free": False}, "nim", free_accounts) is False, "a priced model stays priced on a free account"
    assert module.settled_free({"id": "m", "free": None}, "nim", free_accounts) is True, "no price + a free account"
    assert module.settled_free({"id": "m", "free": None}, "other", free_accounts) is False, "no price + nobody called it free: paid"
    assert module.settled_free({"id": "m", "free": None}, "ollama", set()) is True, "a local runtime costs no money"
    kinds = tmp_path / "not-etc-litellm" / "quota-state.json"
    kinds.write_text(json.dumps({"kinds": {"NVIDIA_NIM_API_KEY|m": {"kind": "paid", "at": 1_800_000_000.0}}}))      # the account's own key (`key_slots`)
    module.QUOTA_KINDS.clear()
    monkeypatch.setenv("QUOTA_STATE_FILE", str(kinds))
    assert module.settled_free({"id": "m", "free": None}, "nim", free_accounts, now=1_800_000_100.0) is False, \
        "the account's refusals say it is a paying one for this model"
    assert module.settled_free({"id": "other-model", "free": None}, "nim", free_accounts, now=1_800_000_100.0) is True


def _written_models(module):
    cfg = yaml.safe_load(open(module.gateway_store.CONFIG, encoding="utf-8"))
    return {e["litellm_params"]["model"] for e in cfg["model_list"] if not e["model_name"].startswith("last-chance")}


def test_the_paid_switch_gates_priced_models_only_and_a_model_with_no_price_is_paid_unless_the_account_is_free(
        tmp_path, monkeypatch, capsys):
    catalogue = {
        "nim": [_model("nim", "nvidia/free-a", quality=80, free=None, price_in=None, price_out=None),
                _model("nim", "nvidia/priced-b", quality=79, free=False), _model("nim", "nvidia/stated-free-c", quality=78, free=True)],
        "groq": [_model("groq", "grq/unknown-price", quality=77, free=None, price_in=None, price_out=None)],      # no price stated: `free` None
    }
    pol = _policy(enabled=["nim", "groq"], free_providers=["nim"])      # groq is not declared free: its unpriced model is paid
    module, _run = _world(tmp_path, monkeypatch, capsys, catalogue, pol)
    assert module.main() == 0, capsys.readouterr().out
    written = _written_models(module)
    out = capsys.readouterr().out
    assert "nvidia_nim/nvidia/free-a" in written and "nvidia_nim/nvidia/stated-free-c" in written
    assert "nvidia_nim/nvidia/priced-b" not in written, "priced, and the paid switch is off"
    assert not any(m.startswith("groq/") for m in written), "no price stated, and nobody called the account free"
    assert "paid use is off for it (its free models stay)" in out


def test_with_the_switch_on_the_priced_models_are_planned_too(tmp_path, monkeypatch, capsys):
    catalogue = {"nim": [_model("nim", "nvidia/free-a", quality=80, free=True), _model("nim", "nvidia/priced-b", quality=79, free=False)]}
    pol = _policy(enabled=["nim"], free_providers=["nim"], paid={"nim": True})
    module, _run = _world(tmp_path, monkeypatch, capsys, catalogue, pol)
    assert module.main() == 0, capsys.readouterr().out
    assert {"nvidia_nim/nvidia/free-a", "nvidia_nim/nvidia/priced-b"} <= _written_models(module)


def test_a_last_chance_member_that_is_not_scarce_still_gets_its_accounts_free_flag(tmp_path, monkeypatch, capsys):
    """The unpriced models of a queue member must not be dropped as paid just because the provider is not scarce: its account is a free one."""
    catalogue = {"nim": [_model("nim", "nvidia/q-a", quality=80, free=None, price_in=None, price_out=None),
                         _model("nim", "nvidia/q-b", quality=75, free=None, price_in=None, price_out=None)],
                 "groq": [_model("groq", "grq/ordinary", quality=70, free=True)]}      # the ordinary lanes need a model of their own
    pol = _policy(enabled=["nim", "groq"], free_providers=["nim", "groq"], last_chance={"nim": 1})
    module, _run = _world(tmp_path, monkeypatch, capsys, catalogue, pol)
    assert module.main() == 0, capsys.readouterr().out
    out = capsys.readouterr().out
    cfg = yaml.safe_load(open(module.gateway_store.CONFIG, encoding="utf-8"))
    queue = [e["litellm_params"]["model"] for e in cfg["model_list"] if e["model_name"].startswith("last-chance")]
    assert queue and set(queue) <= {"nvidia_nim/nvidia/q-a", "nvidia_nim/nvidia/q-b"}, (queue, out)
    assert "paid use is off for it" not in out


# ------------------------------------------------------------------------------------------ a claimed price is free only at exactly zero

def test_a_row_is_free_only_when_every_stated_price_is_exactly_zero(tmp_path):
    tool = _load("t_provider_discover_price", "provider-discover")
    free = tool.stated_free
    assert free({"price_claimed": {"prompt": "0", "completion": "0"}}) is True
    assert free({"price_claimed": {"prompt": 0, "completion": 0.0, "input": "0.0"}}) is True
    assert free({"price_claimed": {"prompt": "-1", "completion": "-1"}}) is False, "a router's variable price spends credit"
    assert free({"price_claimed": {"prompt": "0", "completion": "-1"}}) is False
    assert free({"price_claimed": {"prompt": "0.01", "completion": "0.01"}}) is False
    assert free({"price_claimed": {"prompt": {"usd": 0}}}) is False and free({"price_claimed": {"prompt": "n/a"}}) is False
    assert free({"price_claimed": {}}) is False and free({}) is False and free({"price_claimed": None}) is False


# ------------------------------------------------------------------------------------------ the catalogue keeps what discovery filed

def test_a_rebuilt_catalogue_keeps_the_baskets_discovery_filed(catalog):
    previous = {"models": {"found": [{"id": "m1"}], "listed": [{"id": "old"}], "stale": [{"id": "x"}]},
                "discovered": {"found": {"from": "u", "count": 1}, "listed": {"from": "u", "count": 1}}}
    fresh = {"listed": [{"id": "new"}]}
    kept, enriched = catalog.carry_discovered(fresh, previous)
    assert fresh == {"listed": [{"id": "new"}], "found": [{"id": "m1"}]}, "a basket listed afresh stands; a discovered one is carried; a stale one is not"
    assert kept == {"found": {"from": "u", "count": 1}} and enriched == {}
    assert catalog.carry_discovered({}, {}) == ({}, {}) and catalog.carry_discovered({}, None) == ({}, {})
    assert catalog.carry_discovered({}, {"discovered": {"gone": {}}, "models": {}}) == ({}, {}), "nothing to carry is not an empty basket"


def test_a_basket_only_merged_by_discovery_is_carried_too(catalog):
    # measured on 104, 2026-10-05: `provider-discover --all --merge` files cloudflare, cohere, llm7, sambanova under `enriched`
    # only, and one plain `model-catalog` took all four out of every lane
    previous = {"models": {"merged": [{"id": "m"}], "listed": [{"id": "old"}]},
                "enriched": {"merged": {"added": 1}, "listed": {"added": 2}}}
    fresh = {"listed": [{"id": "new"}]}
    kept, enriched = catalog.carry_discovered(fresh, previous)
    assert fresh == {"listed": [{"id": "new"}], "merged": [{"id": "m"}]}
    assert kept == {} and enriched == {"merged": {"added": 1}}
