"""rig-model-2026-09-30-last-chance-on-openrouter-takes-its-free-band-off-every-lane.

Last chance covers the PRICED band of a provider that has both. OpenRouter ticked: its priced models are the
queue's and in no other lane; its `:free` models stay in the normal lanes. The invariant, the scrub timer and
the gate agree on that.
"""
import json
import os

import test_last_chance as base
from test_last_chance import (LITELLM, _entry, _load, _model, _names, _policy, _rows, _world, _written,  # noqa: F401
                              lc)


def _catalogue():
    return {
        "nim": [base._model("nim", "nvidia/free-a", quality=80), base._model("nim", "nvidia/free-b", quality=75)],
        # one account, one list: the catalogue files both price classes under the account's name, each row with its own price class
        "openrouter": [_model("openrouter", "vendor/priced-one", quality=95, free=False),
                       _model("openrouter", "vendor/priced-two", quality=90, free=False),
                       _model("openrouter", "vendor/big-free:free", quality=99),
                       _model("openrouter", "vendor/mid-free:free", quality=85)],
    }


def test_split_pool_leaves_the_free_band_to_the_normal_lanes(lc):
    pol = {"last_chance": {"openrouter": 1, "groq": 2}}
    rows = [_model("openrouter", "p", free=False), _model("openrouter", "f:free"),
            _model("openrouter", "z"), _model("groq", "g")]
    rest, marked = lc.split_pool(rows, pol)
    assert [r["id"] for r in rest] == ["f:free", "z"]
    # a provider with ONE band (groq) is wholly the queue's, whatever its rows say about being free
    assert [r["id"] for r in marked] == ["p", "g"]


def test_the_invariant_and_the_scrub_ignore_free_entries(lc):
    pol = {"last_chance": {"openrouter": 1}}
    cfg = {"model_list": [_entry("strong", "openrouter/vendor/big-free:free"),
                          _entry("plan", "openrouter/vendor/zero", input_cost_per_token=0, output_cost_per_token=0),
                          _entry("strong-fb1", "openrouter/vendor/priced-one"),
                          _entry("last-chance", "openrouter/vendor/priced-one")]}
    assert lc.violations(cfg, pol, _names) == [("strong-fb1", "openrouter/vendor/priced-one")]
    removed = lc.scrub(cfg, pol, _names)
    assert removed == [("strong-fb1", "openrouter/vendor/priced-one")]
    left = [(e["model_name"], e["litellm_params"]["model"]) for e in cfg["model_list"]]
    assert ("strong", "openrouter/vendor/big-free:free") in left and ("plan", "openrouter/vendor/zero") in left


def test_the_timer_does_not_remove_free_entries(lc):
    tool = _load(os.path.join(LITELLM, "last-chance-scrub"), "t_last_chance_scrub_band")
    pol = {"last_chance": {"openrouter": 1}}
    cfg = {"model_list": [_entry("strong", "openrouter/vendor/big-free:free"),
                          _entry("strong-fb1", "openrouter/vendor/priced-one"),
                          _entry("last-chance", "openrouter/vendor/priced-one")],
           "router_settings": {"fallbacks": []}}
    asked, told = [], []
    found = tool.scrub_file(cfg, pol, {"providers": []}, asked.append, told.append)
    assert found == [("strong-fb1", "openrouter/vendor/priced-one")], "the free entry is not named"
    # only free entries left: nobody is asked, nothing is said
    free_only = {"model_list": [_entry("strong", "openrouter/vendor/big-free:free")]}
    asked.clear(), told.clear()
    assert tool.scrub_file(free_only, pol, {"providers": []}, asked.append, told.append) == []
    assert asked == [] and told == []


def test_openrouter_ticked_puts_only_priced_models_in_the_queue_and_keeps_free_ones_in_normal_lanes(
        tmp_path, monkeypatch, capsys):
    pol = _policy(enabled=["nim", "openrouter"], paid={"openrouter": True},
                  last_chance={"openrouter": 1})
    module, _run = _world(tmp_path, monkeypatch, capsys, _catalogue(), pol)
    assert module.main() == 0, capsys.readouterr().out
    cfg = _written(module)
    queue = [m for _n, m in _rows(cfg, "last-chance")]
    assert queue and all("priced-" in m for m in queue), queue
    ordinary = [(e["model_name"], e["litellm_params"]["model"]) for e in cfg["model_list"]
                if not e["model_name"].startswith("last-chance")]
    assert not [m for _n, m in ordinary if "priced-" in m], "a priced OpenRouter model is outside the queue"
    free_placed = {m for _n, m in ordinary if m.endswith(":free")}
    assert "openrouter/vendor/big-free:free" in free_placed, ordinary
    assert module.last_chance_violations(cfg, pol) == []


def test_the_gate_still_refuses_every_key_but_the_rungs_for_the_queue(lc):
    assert lc.decide("last-chance", "rung-last-chance") == (True, "")
    for alias in ("room-abc", "bridge", "master", ""):
        allowed, why = lc.decide("last-chance-fb1", alias)
        assert not allowed and "last-chance" in why
    allowed, _why = lc.decide("strong", "rung-last-chance")
    assert not allowed
    assert lc.decide("strong", "room-abc") == (True, "")
