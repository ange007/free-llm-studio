"""Two things the single `openrouter` basket needs (independent review of the allowance rename, 2026-10-18).

1. One account, one catalogue list: a priced OpenRouter row now sits in the basket the sweeps walk. The planner gates it by the paid switch
   (`modelplan.preview`); `model-widen` (nightly, direct provider calls), `model-advise` and `model-context-bench` had no price filter and
   would have spent the owner's money every night. `lane_policy.priced_blocked` is the one rule they share.
2. The period between a deploy that renames an account and `allowance-rename --apply`: a policy can hold the old entry, a writer must set
   THAT entry (never append a second beside it), a reader must find the one the planner finds, and the money guard must see the switch."""
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import types

import pytest
import yaml

import conftest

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


@pytest.fixture
def lp():
    return _load("t_lane_policy_pr", "lane_policy.py")


PAID_OFF = {"enabled": ["nim", "openrouter"], "free_providers": ["nim"],
            "lanes": {"openrouter": {"free": "all", "paid": "off"}}}
PAID_ON = {"enabled": ["nim", "openrouter"], "free_providers": ["nim"],
           "lanes": {"openrouter": {"free": "all", "paid": "last"}}}
FREE = {"id": "vendor/free-one:free", "free": True}
PRICED = {"id": "vendor/priced", "free": False}
UNPRICED = {"id": "vendor/unpriced", "free": None}


# ------------------------------------------------------------------------------------------------ the one rule
def test_a_priced_or_unpriced_row_of_a_paid_off_account_is_blocked_and_nothing_else(lp):
    assert not lp.priced_blocked(PAID_OFF, "openrouter", FREE)
    assert lp.priced_blocked(PAID_OFF, "openrouter", PRICED)
    assert lp.priced_blocked(PAID_OFF, "openrouter", UNPRICED), "a model that states no price on a metered account is priced"
    assert lp.priced_blocked(PAID_OFF, "openrouter-free", PRICED), "a former name is the same account"
    assert not lp.priced_blocked(PAID_ON, "openrouter", PRICED), "the switch is on"
    assert not lp.priced_blocked(PAID_OFF, "nim", UNPRICED), "the owner's free account: an unpriced row is free there"
    assert lp.priced_blocked(PAID_OFF, "nim", PRICED), "a price the provider stated is a price, whatever the account"
    assert not lp.priced_blocked(PAID_OFF, "ollama", UNPRICED), "a local runtime costs nothing"
    old_blocks = {"enabled": ["openrouter"], "paid": {"openrouter": False}}
    assert lp.priced_blocked(old_blocks, "openrouter", PRICED) and not lp.priced_blocked({"paid": {"openrouter": True}}, "openrouter", PRICED)


CATALOGUE = {"models": {"openrouter": [dict(FREE, context=100000, quality=70), dict(PRICED, context=100000, quality=99),
                                       dict(UNPRICED, context=100000, quality=98)],
                        "nim": [{"id": "nvidia/x", "free": None, "context": 100000, "quality": 60}]}}


def _widen(tmp_path, monkeypatch, capsys, policy):
    (tmp_path / "catalog.json").write_text(json.dumps(CATALOGUE), encoding="utf-8")
    (tmp_path / "providers.yaml").write_text(yaml.safe_dump(policy), encoding="utf-8")
    fake = types.ModuleType("modelplan")
    fake._entry = types.SimpleNamespace(scarce_names=lambda pol: set(), rating_of=lambda row, kind, tier: (row.get("quality"), kind))
    monkeypatch.setitem(sys.modules, "modelplan", fake)
    monkeypatch.setenv("LITELLM_CATALOG", str(tmp_path / "catalog.json"))
    monkeypatch.setenv("BENCH_BIG_FILE", str(tmp_path / "bench-big.json"))
    widen = _load("t_model_widen_pr", "model-widen")
    monkeypatch.setattr(widen, "POLICY", str(tmp_path / "providers.yaml"))
    monkeypatch.setattr(sys, "argv", ["model-widen", "--dry-run", "--count", "10"])
    assert widen.main() == 0
    return capsys.readouterr().out


def test_the_nightly_sweep_never_picks_a_priced_model_of_an_account_whose_paid_switch_is_off(tmp_path, monkeypatch, capsys):
    out = _widen(tmp_path, monkeypatch, capsys, PAID_OFF)
    assert "openrouter:vendor/free-one:free" in out and "nim:nvidia/x" in out
    assert "vendor/priced" not in out and "vendor/unpriced" not in out, out


def test_the_sweep_takes_a_priced_model_again_when_the_owner_turns_the_switch_on(tmp_path, monkeypatch, capsys):
    out = _widen(tmp_path, monkeypatch, capsys, PAID_ON)
    assert "openrouter:vendor/priced" in out and "openrouter:vendor/unpriced" in out


def test_advice_never_names_a_priced_model_of_a_paid_off_account(tmp_path, monkeypatch):
    advise = _load("t_model_advise_pr", "model-advise")
    rows = advise.candidates(CATALOGUE, PAID_OFF, "code", {}, limit=10)
    assert {(r["service"], r["model"]) for r in rows} == {("openrouter", "vendor/free-one:free"), ("nim", "nvidia/x")}
    again = advise.candidates(CATALOGUE, PAID_ON, "code", {}, limit=10)
    assert ("openrouter", "vendor/priced") in {(r["service"], r["model"]) for r in again}


def test_the_context_bench_refuses_a_priced_route_of_a_paid_off_account_as_the_last_guard(tmp_path, monkeypatch):
    (tmp_path / "catalog.json").write_text(json.dumps(CATALOGUE), encoding="utf-8")
    (tmp_path / "providers.yaml").write_text(yaml.safe_dump(PAID_OFF), encoding="utf-8")
    monkeypatch.setenv("LITELLM_CATALOG", str(tmp_path / "catalog.json"))
    bench = _load("t_model_context_bench_pr", "model-context-bench")
    monkeypatch.setattr(bench.tool_probe.gateway_store, "POLICY", str(tmp_path / "providers.yaml"))
    assert "paid switch is off" in bench.priced_refusal("openrouter", "vendor/priced")
    assert "paid switch is off" in bench.priced_refusal("openrouter", "vendor/not-in-the-catalogue")
    assert bench.priced_refusal("openrouter", "vendor/free-one:free") == ""
    assert bench.priced_refusal("openrouter", "vendor/new-one:free") == "", "an id the vendor suffixes :free is free"
    assert bench.priced_refusal("nim", "nvidia/x") == ""
    (tmp_path / "providers.yaml").write_text(yaml.safe_dump(PAID_ON), encoding="utf-8")
    assert bench.priced_refusal("openrouter", "vendor/priced") == ""
    monkeypatch.setattr(bench.tool_probe.gateway_store, "POLICY", str(tmp_path / "missing.yaml"))
    assert bench.priced_refusal("openrouter", "vendor/priced") == "", "no policy, no verdict"


# ------------------------------------------------------------------------------------------------ the alias period
OLD = """# the policy
lanes:
  nim:
    free: all
  openrouter-free:      # the old name
    free: all
    paid: "off"
    owner_set: {free: false, paid: true}
enabled:
- nim
- openrouter-free
free_providers:
- nim
- openrouter-free
paid:
  openrouter-free: false
"""
BOTH = OLD.replace("lanes:\n", "lanes:\n  openrouter:\n    free: all\n    paid: all\n", 1)


def test_a_writer_sets_the_entry_that_exists_never_a_second_one_beside_it(lp):
    text = lp.set_entry_text(OLD, "openrouter", {"paid": "all", "owner_set": {"paid": True}})
    lanes = yaml.safe_load(text)["lanes"]
    assert sorted(lanes) == ["nim", "openrouter-free"], "one entry, under the key it already had"
    assert lanes["openrouter-free"]["paid"] == "all" and lanes["openrouter-free"]["owner_set"] == {"free": False, "paid": True}
    assert lp.explicit(yaml.safe_load(text), "openrouter")["paid"] == "all"
    fresh = lp.set_entry_text("lanes:\n  nim:\n    free: all\n", "openrouter", {"paid": "last"})
    assert sorted(yaml.safe_load(fresh)["lanes"]) == ["nim", "openrouter"], "no entry yet: the account's own name"


def test_a_reader_of_the_raw_text_finds_the_entry_the_planner_finds(lp):
    both = yaml.safe_load(BOTH)
    assert lp.explicit(both, "openrouter-free")["paid"] == "all" and lp.explicit(both, "openrouter")["paid"] == "all"
    assert lp.setting(both, "openrouter-free", "paid") == "all"
    assert lp.setting(lp.normalise(yaml.safe_load(BOTH)), "openrouter", "paid") == "all", "normalise keeps the same entry"
    text = lp.set_entry_text(BOTH, "openrouter-free", {"free": "last"})
    again = yaml.safe_load(text)["lanes"]
    assert again["openrouter"]["free"] == "last" and again["openrouter-free"]["free"] == "all", "the account's own entry is the one set"


def test_the_money_guard_sees_a_switch_turned_on_in_the_alias_period(tmp_path, monkeypatch):
    watch = conftest._load_module_from_path(os.path.join(LITELLM, "quota-watch"), "quota_watch_alias", {})
    names = {"openrouter", "openrouter-free"}
    switched_on = lambda text: watch.paid_switch(text, names)                       # noqa: E731
    assert switched_on(OLD) is None, "the old entry says paid off, nothing is on"
    assert switched_on(BOTH) == (None, "openrouter"), "the entry the owner wrote is the one the guard reads"
    on_old_key = OLD.replace('paid: "off"', "paid: all")
    assert switched_on(on_old_key) == (None, "openrouter-free"), "a switch turned on under the old name is still a switch"


def test_forgetting_an_account_removes_every_name_it_is_filed_under(tmp_path, monkeypatch):
    tool = _load("t_provider_apply_pr", "provider-apply")
    policy = tmp_path / "providers.yaml"
    policy.write_text(BOTH + "last_chance:\n  openrouter-free: 1\n", encoding="utf-8")
    monkeypatch.setattr(tool, "POLICY", str(policy))
    did = tool.policy_forget("openrouter")
    left = yaml.safe_load(policy.read_text(encoding="utf-8"))
    assert "dropped from lanes" in did and "dropped from enabled" in did and "dropped from free_providers" in did
    assert sorted(left["lanes"]) == ["nim"] and left["enabled"] == ["nim"] and left["free_providers"] == ["nim"]
    assert not left.get("paid") and not left.get("last_chance"), left
