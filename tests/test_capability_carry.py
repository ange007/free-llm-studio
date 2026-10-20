"""A model's capabilities are carried across providers: the same model that calls tools elsewhere is `likely` to call them here, ONE probe
confirms it, and only a confirmed model is placed in a lane that works by calling tools (rig-model-2026-10-05-tools-are-inherited).

Measured that day: ModelScope lists 33 models, its discovery says "0 claim tools", and the planner placed none of them in a room lane - yet
seven of the 33 are the same model as one that calls tools at another provider. Tier 1: the real `capability_carry`, `plan_limits`,
`rating_match.Matcher` (over a small index), `provider-discover` and `model-plan`'s own `eligible` / `plan_lane` / `main`, on fixtures.
No provider is named by the rules under test: the names below are fixture names.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import time

import pytest

import conftest
from test_last_chance import _catalogue as _lc_catalogue, _model as _lc_model, _policy as _lc_policy, _rows, _world, _written
from test_model_plan_selection import REVIEW_STATIC, _model, _plan, _pol

LITELLM = conftest.GATEWAY_DIR
NOW = 1790000000.0
DAY = 86400.0
INDEX = {"qwen3.8-27b": {"overall": 68.0}, "deepseek-v4-pro": {"overall": 67.0}, "glm-5.2": {"overall": 65.0},
         "deepseek-v4-flash": {"overall": 60.0}}
ALIASES = {"names": {"deepseek-v4-flash": ["deepseek-v4-flash-0731"]}}


def _load(name):
    path = conftest.gateway_file(name)
    loader = importlib.machinery.SourceFileLoader("t_cc_" + name.replace("-", "_").replace(".py", ""), path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def cc():
    return _load("capability_carry.py")


@pytest.fixture(scope="module")
def matcher():
    rating_match = _load("rating_match.py")
    return rating_match.Matcher(INDEX, ALIASES)


def row(id_, **fields):
    return dict({"id": id_, "claimed": True}, **fields)


def _key(provider):
    return "KEY_" + provider


# ------------------------------------------------------------------------------------------------ inheritance

def test_the_matcher_preconditions_of_these_tests_hold(matcher):
    """The tests below lean on three matches; if the matcher changes, they say so here, not three failures later."""
    assert matcher.match("Qwen/Qwen3.8-27B")[2] == "exact" and matcher.match("qwen3.8-27b")[0] == "qwen3.8-27b"
    assert matcher.match("deepseek-v4-flash-0801")[2] == "family"
    assert matcher.match("some-unrated-model") is None


def test_tools_are_inherited_from_the_same_model_elsewhere_and_marked_likely(cc, matcher):
    models = {"alpha": [row("Qwen/Qwen3.8-27B")], "beta": [row("qwen3.8-27b", tools_claimed=True)],
              "gamma": [row("zai-org/GLM-5.2")]}
    counts = cc.carry(models, matcher)
    assert models["alpha"][0]["tools_inherited_from"] == "beta" and models["alpha"][0]["tools_inherited_basis"] == "declared"
    assert "tool_call" not in models["alpha"][0], "inheriting is not knowing: the row states no tool call itself"
    assert "tools_inherited_from" not in models["beta"][0] and "tools_inherited_from" not in models["gamma"][0]
    assert counts == {"alpha": {"tools": 1}}


def test_a_measured_donor_is_named_before_a_declared_one(cc, matcher):
    models = {"alpha": [row("Qwen/Qwen3.8-27B")], "beta": [row("qwen3.8-27b", tool_call=True)], "delta": [row("qwen3.8-27b")]}
    cc.carry(models, matcher, lambda provider, model: True if provider == "delta" else None)
    assert models["alpha"][0]["tools_inherited_from"] == "delta" and models["alpha"][0]["tools_inherited_basis"] == "measured"


def test_the_providers_own_statement_and_a_measurement_beat_an_inherited_value(cc, matcher):
    models = {"alpha": [row("qwen3.8-27b", tools_claimed=False), row("Qwen/Qwen3.8-27B", tool_call=False),
                        row("Qwen-X/Qwen3.8-27B"), row("qwen3.8-27b-b")],
              "beta": [row("qwen3.8-27b", tools_claimed=True)]}
    cc.carry(models, matcher, lambda provider, model: False if model == "Qwen-X/Qwen3.8-27B" else None)
    assert not any("tools_inherited_from" in r for r in models["alpha"][:3]), "claimed False, tool_call False, measured False all stand"


def test_only_an_exact_match_is_the_same_model(cc, matcher):
    """A family match is another snapshot; an id the index does not know has no identity at all."""
    models = {"alpha": [row("deepseek-v4-flash-0801"), row("some-unrated-model")],
              "beta": [row("deepseek-v4-flash", tools_claimed=True), row("some-unrated-model", tools_claimed=True)]}
    assert cc.carry(models, matcher) == {}
    assert not any("tools_inherited_from" in r for rows in models.values() for r in rows)


def test_identity_is_whatever_the_quality_matcher_says_and_nothing_written_here(cc):
    class Same:                       # two ids no normalisation of ours would join
        def match(self, model_id):
            return ("one-model", {}, "exact", "by hand")
    models = {"alpha": [row("x")], "beta": [row("completely-different", tools_claimed=True)]}
    cc.carry(models, Same())
    assert models["alpha"][0]["tools_inherited_from"] == "beta"


def test_an_inheritance_is_never_passed_on_and_goes_when_its_evidence_does(cc, matcher):
    models = {"alpha": [row("qwen3.8-27b")], "beta": [row("qwen3.8-27b")], "gamma": [row("qwen3.8-27b", tools_claimed=True)]}
    cc.carry(models, matcher)
    assert models["alpha"][0]["tools_inherited_from"] == "gamma" and models["beta"][0]["tools_inherited_from"] == "gamma"
    snapshot = json.dumps(models, sort_keys=True)
    cc.carry(models, matcher)
    assert json.dumps(models, sort_keys=True) == snapshot, "a second run changes nothing"
    models["gamma"][0]["tools_claimed"] = None
    cc.carry(models, matcher)
    assert not any("tools_inherited_from" in r for rows in models.values() for r in rows)


def test_the_context_is_the_smallest_a_donor_states_and_the_providers_own_wins(cc, matcher):
    models = {"alpha": [row("qwen3.8-27b"), row("Qwen/Qwen3.8-27B", context=200000, max_output=2048)],
              "beta": [row("qwen3.8-27b", context=262144, max_output=32768)],
              "gamma": [row("qwen3.8-27b", context=131072)],
              "delta": [row("qwen3.8-27b", context=500000, context_inherited_from="beta")]}
    counts = cc.carry(models, matcher)
    first, second = models["alpha"]
    assert (first["context"], first["context_inherited_from"]) == (131072, "gamma")
    assert (first["max_output"], first["max_output_inherited_from"]) == (2048, "alpha"), "a donor may be the same provider's other row"
    assert second["context"] == 200000 and "context_inherited_from" not in second
    assert models["delta"][0]["context"] == 131072 and models["delta"][0]["context_inherited_from"] == "gamma", \
        "an earlier inheritance is recomputed, and is never a donor"
    assert counts["alpha"]["context"] == 1 and counts["delta"]["context"] == 1


def test_input_modalities_are_what_every_donor_states(cc, matcher):
    models = {"alpha": [row("qwen3.8-27b")], "beta": [row("qwen3.8-27b", input_modalities=["text", "image"])],
              "gamma": [row("qwen3.8-27b", input_modalities=["text"])], "delta": [row("glm-5.2")]}
    cc.carry(models, matcher)
    assert models["alpha"][0]["input_modalities"] == ["text"] and models["alpha"][0]["input_modalities_inherited_from"] == "beta"
    assert "input_modalities" not in models["delta"][0]


# ------------------------------------------------------------------------------------------------ the probe and its verdict

def _inherited(provider, n, start=0, **extra):
    return [row("model-%d" % i, provider=provider, quality=50 + i, tools_inherited_from="elsewhere", **extra) for i in range(start, start + n)]


def _settle(cc, rows, limits, now, answers, commit=None, **kw):
    asked = []

    def ask(provider, model):
        asked.append(model)
        return answers(model) if callable(answers) else answers

    commit = commit or (lambda update: update(limits))
    done = cc.settle(rows, limits, now, key_of=_key, ask=ask, commit=commit, say=lambda *_a: None, **kw)
    return asked, done


def test_one_probe_per_model_best_rated_first_and_five_a_day_per_provider(cc):
    plan_limits = cc.plan_limits
    rows = _inherited("alpha", 7) + _inherited("beta", 2, start=10)
    limits = plan_limits.load("/nonexistent/limits.json")
    asked, done = _settle(cc, rows, limits, NOW, (True, ""))
    alpha = [m for m in asked if m in {r["id"] for r in rows[:7]}]
    assert len(asked) == 5 + 2 and alpha == ["model-6", "model-5", "model-4", "model-3", "model-2"], asked
    assert len(set(asked)) == len(asked), "one probe per (provider, model)"
    assert all(plan_limits.tools_of(limits, _key("alpha"), "model-%d" % i, NOW) is True for i in range(2, 7))
    assert plan_limits.probes_left(limits, "alpha", NOW) == 0 and plan_limits.probes_left(limits, "beta", NOW) == 3
    again, _done = _settle(cc, rows, limits, NOW + 3600, (True, ""))
    assert again == [], "a verdict is not asked twice, and the day's budget is spent"
    later, _done = _settle(cc, rows, limits, NOW + DAY, (True, ""))
    assert sorted(later) == ["model-0", "model-1"], "the next UTC day asks the ones still without a verdict"


def test_a_429_records_nothing_is_not_counted_and_is_asked_again_later(cc):
    plan_limits = cc.plan_limits
    rows = _inherited("alpha", 3)
    limits = plan_limits.load("/nonexistent/limits.json")
    asked, done = _settle(cc, rows, limits, NOW, (None, "HTTP 429 slow down"))
    assert asked == ["model-2"] and done == [], "the first 429 stops that provider's probing"
    assert not limits["models"] and plan_limits.probes_left(limits, "alpha", NOW) == 5
    assert _settle(cc, rows, limits, NOW + 60, (True, ""))[0] == [], "held for the hour"
    asked, done = _settle(cc, rows, limits, NOW + plan_limits.PROBE_HOLD + 1, (True, ""))
    assert asked == ["model-2", "model-1", "model-0"] and len(done) == 3


def test_what_could_not_be_asked_costs_nothing_and_another_error_costs_a_probe_but_records_nothing(cc):
    plan_limits = cc.plan_limits
    rows = _inherited("alpha", 2)
    limits = plan_limits.load("/nonexistent/limits.json")
    asked, _done = _settle(cc, rows, limits, NOW, (None, "no key"))
    assert asked == ["model-1", "model-0"] and plan_limits.probes_left(limits, "alpha", NOW) == 5 and not limits["models"]
    _settle(cc, rows, limits, NOW, (None, "HTTP 404 gone"))
    assert plan_limits.probes_left(limits, "alpha", NOW) == 3 and not limits["models"]


def test_the_verdict_is_a_plan_limits_row_believed_for_a_month_and_dropped_with_a_plan_change(cc):
    plan_limits = cc.plan_limits
    rows = _inherited("alpha", 2)
    limits = plan_limits.load("/nonexistent/limits.json")
    _settle(cc, rows, limits, NOW, lambda model: (model == "model-1", ""))
    stored = limits["models"][_key("alpha") + "|model-1"]
    assert stored["tools"] is True and stored["key"] == _key("alpha") and stored["provider"] == "alpha"
    assert plan_limits.tools_of(limits, _key("alpha"), "model-0", NOW) is False
    assert not plan_limits.unusable(plan_limits.row_for(limits, _key("alpha"), "model-0", NOW)), "no tool call is not 'not on this plan'"
    assert plan_limits.capacity(stored) is None
    assert plan_limits.tools_of(limits, _key("alpha"), "vendor/model-1", NOW) is None, "a probe answers for the id it asked, not for a namesake"
    assert plan_limits.tools_of(limits, _key("alpha"), "model-1", NOW + plan_limits.RECHECK + 1) is None, "a monthly re-check"
    plan_limits.plan(limits, _key("alpha"), "free", "2026-10")
    assert plan_limits.tools_of(limits, _key("alpha"), "model-1", NOW) is None, "a plan change drops the key's rows"


def test_a_verdict_sets_what_the_planner_reads_and_a_stored_one_decides_without_asking(cc):
    plan_limits = cc.plan_limits
    rows = _inherited("alpha", 3)
    limits = plan_limits.load("/nonexistent/limits.json")
    plan_limits.tools_verdict(limits, _key("alpha"), "model-2", True, NOW)
    plan_limits.tools_verdict(limits, _key("alpha"), "model-1", False, NOW)
    done = cc.settle(rows, limits, NOW, key_of=_key, ask=None, say=lambda *_a: None)
    assert done == []
    by_id = {r["id"]: r for r in rows}
    assert by_id["model-2"]["tool_call"] is True and by_id["model-2"]["_tools_confirmed"] is True
    assert by_id["model-1"]["tool_call"] is False and "_tools_confirmed" not in by_id["model-1"]
    assert "tool_call" not in by_id["model-0"], "no verdict, nothing asked: it stays 'likely'"


def test_the_committer_writes_the_file_as_it_is_now_and_keeps_a_concurrent_write(cc, tmp_path):
    plan_limits = cc.plan_limits
    path = str(tmp_path / "model-limits.json")
    mine = plan_limits.load(path)
    plan_limits.save({"version": 1, "plans": {}, "models": {"K|elsewhere": {"key": "K", "model": "elsewhere", "usable": False, "at": NOW}}}, path)
    cc.committer(mine, path)(lambda store: plan_limits.tools_verdict(store, "K", "m", True, NOW))
    kept = plan_limits.load(path)
    assert kept["models"]["K|elsewhere"]["usable"] is False and kept["models"]["K|m"]["tools"] is True
    assert mine["models"]["K|m"]["tools"] is True


def test_the_probe_is_one_unprompted_request_at_the_providers_own_endpoint(cc, monkeypatch):
    seen = {}
    import tool_probe
    import provider_map
    monkeypatch.setattr(tool_probe, "direct_attempt", lambda url, keyvar, model, **kw: seen.update(url=url, keyvar=keyvar, model=model, kw=kw) or (True, ""))
    monkeypatch.setattr(provider_map, "entry_of", lambda name: {"api_base": "https://api.example.test/v1/"} if name == "alpha" else None)
    monkeypatch.setattr(provider_map, "env_of", lambda name: "ALPHA_KEY")
    assert cc.ask_live("alpha", "vendor/m") == (True, "")
    assert seen["url"] == "https://api.example.test/v1/chat/completions" and seen["keyvar"] == "ALPHA_KEY" and seen["model"] == "vendor/m"
    assert "forced" not in seen["kw"] and seen["kw"]["provider"] == "alpha"
    assert cc.ask_live("nowhere", "m") == (None, "no endpoint")


# ------------------------------------------------------------------------------------------------ placement

CODE = {"want": "quality", "request_tokens": 6000, "min_quality": 30}


def _inherited_row(**extra):
    return _model("nim", "inherited-one", quality=95, context=140000, capacity=57600, tool_call=None,
                  tools_inherited_from="elsewhere", **extra)


def test_an_unconfirmed_inherited_model_is_in_no_lane_that_needs_tool_calls_but_may_take_a_single_shot_lane(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    other = _model("mistral", "plain", quality=60, context=140000, capacity=2000)
    pol = _pol(tiers={"code": CODE, "review-static": REVIEW_STATIC})
    static = [m["id"] for m in _plan(module, "review-static", REVIEW_STATIC, [_inherited_row(), dict(other)], pol)]
    assert "inherited-one" in static
    refused = _inherited_row()
    assert not module.eligible(refused, CODE, pol, "code") and "not yet confirmed" in refused["denied_reason"]
    assert module.eligible(dict(other), CODE, pol, "code"), "the same lane takes a model with a declared tool call"


def test_a_confirmed_inherited_model_is_placed_and_reads_as_a_tool_calling_one(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    pol = _pol(tiers={"code": CODE}, require_tool_calls=["code"])
    inherited = _inherited_row()
    limits = module.plan_limits.load(str(tmp_path / "none.json"))
    module.plan_limits.tools_verdict(limits, _key("nim"), "inherited-one", True, NOW)
    module.capability_carry.settle([inherited], limits, NOW, key_of=_key, say=lambda *_a: None)
    assert module.big_for(inherited)["tools_ok"] is True, "the lane's own check (calls_reliably, called first) sees a tool-calling model"
    assert module.eligible(dict(inherited), CODE, pol, "code")
    assert module.big_for(_inherited_row()) == {}, "an unconfirmed one still has no verdict"


def test_a_refused_inherited_model_is_in_no_lane_that_needs_tool_calls(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    pol = _pol(tiers={"code": CODE})
    inherited = _inherited_row()
    limits = module.plan_limits.load(str(tmp_path / "none.json"))
    module.plan_limits.tools_verdict(limits, _key("nim"), "inherited-one", False, NOW)
    module.capability_carry.settle([inherited], limits, NOW, key_of=_key, say=lambda *_a: None)
    assert inherited["tool_call"] is False and not module.eligible(dict(inherited), CODE, pol, "code")


def test_the_planner_confirms_through_the_verdict_file_and_a_look_asks_nobody(tmp_path, monkeypatch, capsys):
    """`main()` end to end: a verdict in the store (under the provider's key NAME) places the model in `code`; with none, it is left out."""
    catalogue = dict(_lc_catalogue())
    catalogue["nim"] = list(catalogue["nim"]) + [_lc_model("nim", "nvidia/inherited-one", quality=99, tool_call=None,
                                                          tools_inherited_from="elsewhere")]
    pol = _lc_policy(enabled=["nim"], default_lanes=False)
    plain_root = tmp_path / "plain"
    plain_root.mkdir()
    module, _run = _world(plain_root, monkeypatch, capsys, catalogue, pol)
    asked = []
    monkeypatch.setattr(module.capability_carry, "ask_live", lambda *a, **k: asked.append(a) or (True, ""))
    assert module.main() == 0, capsys.readouterr().out
    assert "inherited-one" not in json.dumps(_written(module)["model_list"]) and asked == [], "--no-verify is a look: nothing is asked"

    sure_root = tmp_path / "sure"
    sure_root.mkdir()
    module, _run = _world(sure_root, monkeypatch, capsys, catalogue, pol)
    key = module.provider_map.env_of("nim") or module.plan_limits.KEYLESS
    limits = module.plan_limits.load(str(sure_root / "none.json"))
    module.plan_limits.tools_verdict(limits, key, "nvidia/inherited-one", True, time.time())
    module.plan_limits.save(limits, module.plan_limits.FILE)
    assert module.main() == 0, capsys.readouterr().out
    assert "inherited-one" in json.dumps(_written(module)["model_list"])


# ------------------------------------------------------------------------------------------------ the panel's summary

def test_the_summary_says_for_each_model_measured_inherited_or_refused(cc):
    plan_limits = cc.plan_limits
    limits = plan_limits.load("/nonexistent/limits.json")
    plan_limits.tools_verdict(limits, _key("alpha"), "confirmed", True, NOW)
    plan_limits.tools_verdict(limits, _key("alpha"), "probed-no", False, NOW)
    rows = [row("confirmed", tools_inherited_from="beta"), row("probed-no", tools_inherited_from="beta"),
            row("likely", tools_inherited_from="beta"), row("benched"), row("declared-no", tool_call=False),
            row("declared-yes", tools_claimed=True), row("silent")]
    summary = cc.tools_summary(rows, "alpha", limits, NOW, lambda provider, model: True if model == "benched" else None, _key)
    assert summary["measured"] == ["confirmed", "benched"] and summary["refused"] == ["probed-no", "declared-no"]
    assert summary["inherited"] == [{"model": "likely", "from": "beta"}]
    assert cc.tools_summary([row("silent")], "alpha", limits, NOW, key_of=_key) is None


# ------------------------------------------------------------------------------------------------ discovery

def test_discovery_carries_the_fields_into_the_catalogue_and_records_it_beside_enriched(tmp_path, monkeypatch):
    tool = _load("provider-discover")
    index = tmp_path / "quality-index.json"
    index.write_text(json.dumps(INDEX))
    monkeypatch.setattr(tool, "QUALITY_INDEX", str(index))
    monkeypatch.setattr(tool, "BENCH_STORE", str(tmp_path / "bench-big.json"))
    catalogue = {"models": {"alpha": [row("Qwen/Qwen3.8-27B", provider="alpha")],
                            "beta": [row("qwen3.8-27b", provider="beta", tools_claimed=True, context=65536)]},
                 "enriched": {"alpha": {"at": 1, "stale": True, "inherited": {"tools": 9}}, "beta": {"inherited": {"tools": 9}}}}
    counts = tool.carry_over(catalogue)
    assert counts == {"alpha": {"tools": 1, "context": 1}}
    assert catalogue["models"]["alpha"][0]["tools_inherited_from"] == "beta" and catalogue["models"]["alpha"][0]["context"] == 65536
    assert catalogue["enriched"]["alpha"]["inherited"] == {"tools": 1, "context": 1} and catalogue["enriched"]["alpha"]["at"] == 1
    assert "inherited" not in catalogue["enriched"]["beta"], "a basket with nothing carried loses a stale record"


def test_carry_alone_rewrites_the_catalogue_without_asking_any_provider(tmp_path, monkeypatch):
    tool = _load("provider-discover")
    index = tmp_path / "quality-index.json"
    index.write_text(json.dumps(INDEX))
    path = tmp_path / "model-catalog.json"
    path.write_text(json.dumps({"models": {"alpha": [row("Qwen/Qwen3.8-27B", provider="alpha")],
                                           "beta": [row("qwen3.8-27b", provider="beta", tools_claimed=True)]}}))
    for name, value in (("QUALITY_INDEX", index), ("BENCH_STORE", tmp_path / "bench-big.json"), ("CATALOGUE", path)):
        monkeypatch.setattr(tool, name, str(value))
    monkeypatch.setattr(sys, "argv", ["provider-discover", "--carry"])
    assert tool.main() == 0
    written = json.loads(path.read_text())
    assert written["models"]["alpha"][0]["tools_inherited_from"] == "beta" and written["enriched"]["alpha"]["inherited"] == {"tools": 1}
    assert (tmp_path / "model-catalog.json.bak-carry").exists()
    monkeypatch.setattr(tool, "QUALITY_INDEX", str(tmp_path / "none.json"))
    assert tool.main() == 1, "no matcher, no identity: nothing is carried and it says so"


def test_a_listing_states_its_output_limit_and_input_modalities_and_the_context_no_longer_travels_by_id(tmp_path, monkeypatch):
    tool = _load("provider-discover")
    rows = tool.normalise({"data": [{"id": "vendor/m", "architecture": {"input_modalities": ["Text", "image"]},
                                     "top_provider": {"max_completion_tokens": 16384, "context_length": 32768}},
                                    {"id": "plain"}]}, "alpha")
    assert rows[0]["input_modalities"] == ["image", "text"] and rows[0]["max_output"] == 16384 and rows[0]["context"] == 32768
    assert "max_output" not in rows[1] and "input_modalities" not in rows[1]
    catalogue = tmp_path / "model-catalog.json"
    catalogue.write_text(json.dumps({"models": {"beta": [row("m", quality=70.0, context=1000)]}}))
    monkeypatch.setattr(tool, "CATALOGUE", str(catalogue))
    monkeypatch.setattr(tool, "QUALITY_INDEX", str(tmp_path / "none.json"))
    got = tool.inherit_quality([{"id": "m"}])
    assert got[0]["quality"] == 70.0 and "context" not in got[0], "the window is `capability_carry`'s, through the rating matcher"

