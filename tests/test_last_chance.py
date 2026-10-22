"""rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung, the gateway half.

Pay-as-you-go money is spent by one explicit last rung. Providers the owner marks `last_chance` form ONE ordered
queue (the lane `last-chance`), appear in no other lane, and the lane is reachable only by the ladder's key.
These tests drive the real `model-plan` (`main()` with `--apply --write`, its pure functions), the real
`last_chance` rules, the real gateway callback and the real `last-chance-scrub`; the catalogue, the policy and
the live config are fixtures under `tmp_path`, and the only things faked are the processes model-plan starts
(`litellm-reload`, `rig-notify`, `diff`).
"""
import asyncio
import copy
import importlib.machinery
import importlib.util
import json
import os
import sys
import types

import pytest
import yaml

import conftest

LITELLM = conftest.GATEWAY_DIR


def _load(path, name):
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


def rig_callers(monkeypatch):
    """This rig's caller settings (AGENT_CALLERS, SERVICE_CALLERS, CLIENT_CALLERS, LEAD_CALLERS, LAST_CHANCE_CALLERS), read from the hooks.env that ships to
    /etc/litellm/hooks.env, into the environment: the gates decide by what a host sets, and this rig's answers are these."""
    sys.path.insert(0, conftest.GATEWAY_LIB)
    try:
        import env
        with open(os.path.join(conftest.RIG_GATEWAY_DIR, "hooks.env"), encoding="utf-8") as handle:
            rig = env.parse(handle.read())
    finally:
        sys.path.remove(conftest.GATEWAY_LIB)
    for name in ("AGENT_CALLERS", "SERVICE_CALLERS", "CLIENT_CALLERS", "LEAD_CALLERS", "LAST_CHANCE_CALLERS"):
        monkeypatch.setenv(name, rig[name])


@pytest.fixture
def lc(monkeypatch):
    rig_callers(monkeypatch)
    return _load(os.path.join(LITELLM, "last_chance.py"), "t_last_chance")


def _model(provider, id_, quality=70.0, context=200000, free=True, tool_call=True, **extra):
    row = {"provider": provider, "id": id_, "quality": quality, "context": context, "latency": 1000,
           "capacity": 1000, "free": free, "tool_call": tool_call, "categories": {}, "bench": None,
           "checked": None, "price_in": 0.0 if free else 0.4, "price_out": 0.0 if free else 1.2,
           "probe_slow": False}
    row.update(extra)
    return row


TIERS = {
    "plan": {"want": "quality", "request_tokens": 70000, "min_quality": 50},
    "code": {"want": "quality", "request_tokens": 70000, "min_quality": 50},
}


def _policy(**overrides):
    pol = {
        "enabled": ["nim"], "paid": {}, "paid_tiers": [], "paid_fallback_only": [], "require_tool_calls": [],
        "midchain_unsafe": [], "capacity": {"nim": 5000, "openrouter": 5000, "groq": 5000,
                                            "opencode-go": 5000},
        "model_capacity": {}, "chain_depth": 6, "deny": {}, "tiers": copy.deepcopy(TIERS),
        "free_providers": ["nim", "openrouter", "groq"],
    }
    pol.update(overrides)
    return pol


# --------------------------------------------------------------------------------------- the pure rules

def test_the_queue_follows_the_configured_order_and_leaves_out_what_is_off(lc):
    pol = {"last_chance": {"openrouter": 3, "groq": 1, "nim": 2, "cerebras": False, "x": None}}
    assert lc.queue(pol) == [(1, "groq"), (2, "nim"), (3, "openrouter")]
    # a bare flag has no place: it goes to the back, and ties are broken by name, never by file order
    assert lc.baskets({"last_chance": {"zeta": True, "alpha": True, "beta": 2}}) == ["beta", "alpha", "zeta"]
    assert lc.baskets({}) == [] and lc.baskets({"last_chance": None}) == []


def test_one_account_has_two_names_and_marking_either_marks_both(lc):
    names = lc.names_of({"last_chance": {"openrouter": 1}})
    assert {"openrouter", "openrouter"} <= names
    registry = {"providers": [{"id": "acme_x", "allowance": "acme"}]}
    assert lc.names_of({"last_chance": {"acme": 1}}, registry) >= {"acme", "acme_x"}


def test_split_pool_keeps_a_marked_provider_out_of_the_ordinary_rows_and_orders_the_queue(lc):
    pol = {"last_chance": {"groq": 2, "openrouter": 1}}
    rows = [_model("nim", "a"), _model("groq", "g1"), _model("openrouter", "o1", free=False),
            _model("openrouter", "o2", free=False)]
    rest, marked = lc.split_pool(rows, pol)
    assert [r["id"] for r in rest] == ["a"]
    assert [r["id"] for r in marked] == ["o1", "o2", "g1"]          # openrouter (both names) before groq


def _entry(lane, model, **params):
    return {"model_name": lane, "litellm_params": dict({"model": model}, **params)}


def _names(params):
    head = str(params.get("model") or "").split("/", 1)[0]
    return {head, "openrouter" if head == "openrouter" else head}


def test_violations_name_every_marked_deployment_outside_the_queue(lc):
    pol = {"last_chance": {"openrouter": 1}}
    cfg = {"model_list": [_entry("plan", "nvidia_nim/a"), _entry("code-fb1", "openrouter/x"),
                          _entry("last-chance", "openrouter/x"), _entry("last-chance-fb1", "openrouter/y")]}
    assert lc.violations(cfg, pol, _names) == [("code-fb1", "openrouter/x")]
    assert lc.violations(cfg, {}, _names) == []


def test_a_fresh_measured_pass_stamp_lets_its_deployment_stand_in_the_lane_it_was_measured_for_and_a_stale_one_does_not(lc):
    import time
    pol = {"last_chance": {"openrouter": 1}}

    def stamped(lane, model, lane_of_stamp, until):
        entry = _entry(lane, model)
        entry["model_info"] = {"max_input_tokens": 1000, "measured_pass": {"lane": lane_of_stamp, "until": until}}
        return entry

    later, earlier = time.time() + 3600, time.time() - 3600
    cfg = {"model_list": [stamped("review-fb2", "openrouter/fresh", "review", later), stamped("plan-fb1", "openrouter/stale", "plan", earlier),
                          stamped("code-fb1", "openrouter/other-lane", "review", later), _entry("plan-fb2", "openrouter/plain")]}
    assert lc.violations(cfg, pol, _names) == [("plan-fb1", "openrouter/stale"), ("code-fb1", "openrouter/other-lane"), ("plan-fb2", "openrouter/plain")]
    removed = lc.scrub(cfg, pol, _names)
    assert ("review-fb2", "openrouter/fresh") not in removed and [e["model_name"] for e in cfg["model_list"]] == ["review-fb2"]
    assert lc.measured_pass_stands({"model_name": "x", "model_info": "not a dict"}) is False and lc.measured_pass_stands({"model_name": "x"}) is False


def test_scrub_removes_them_keeps_the_link_names_and_promotes_a_link_when_the_head_goes(lc):
    pol = {"last_chance": {"openrouter": 1}}
    cfg = {"model_list": [_entry("code", "openrouter/x"), _entry("code-fb1", "nvidia_nim/a"),
                          _entry("code-fb2", "openrouter/y"), _entry("code-fb3", "nvidia_nim/b"),
                          _entry("plan", "nvidia_nim/c")],
           "router_settings": {"fallbacks": [{"code": ["code-fb1", "code-fb2", "code-fb3"]},
                                              {"code-fb1": ["code-fb2", "code-fb3"]},
                                              {"code-fb2": ["code-fb3"]}, {"plan": ["plan-fb1"]}]}}
    removed = lc.scrub(cfg, pol, _names)
    assert sorted(removed) == [("code", "openrouter/x"), ("code-fb2", "openrouter/y")]
    assert [(e["model_name"], e["litellm_params"]["model"]) for e in cfg["model_list"]
            if e["model_name"].startswith("code")] == [("code", "nvidia_nim/a"), ("code-fb3", "nvidia_nim/b")]
    rows = cfg["router_settings"]["fallbacks"]
    assert {"code": ["code-fb3"]} in rows and {"plan": ["plan-fb1"]} in rows
    assert not any("code-fb1" in str(row) or "code-fb2" in str(row) for row in rows), "the survivor keeps its name"
    assert lc.violations(cfg, pol, _names) == []
    assert lc.scrub(cfg, pol, _names) == []                          # idempotent


def test_the_gate_admits_the_ladders_key_to_the_queue_and_nothing_else(lc):
    ok, _ = lc.decide("last-chance", "rung-last-chance")
    assert ok
    assert lc.decide("last-chance-fb2", "rung-last-chance")[0]
    for alias in ("room-0a1b2c3d-task", "oh-telegram-123", "", None, "litellm-internal-health-check"):
        ok, why = lc.decide("last-chance", alias)
        assert not ok and "worker ladder's last rung" in why
    ok, why = lc.decide("code", "rung-last-chance")                       # and that key spends nowhere else
    assert not ok and "only the lane `last-chance`" in why
    assert lc.decide("code", "room-0a1b2c3d-task")[0] and lc.decide("plan", None)[0]


def test_the_rigs_configured_alias_decides_as_the_constant_it_replaced_did(lc):
    """The rule before the alias was a setting: `alias == "rung-last-chance"`. This rig's hooks.env value must decide alike."""
    for lane in ("last-chance", "last-chance-fb3", "litellm_proxy/last-chance", "code", "strong-fb1", "lead", ""):
        for alias in ("rung-last-chance", "rung-last-chance-2", "Rung-Last-Chance", "last-chance", "last-chance-ladder", "",
                      None, "room-0a1b2c3d-task", "oh-telegram-1", " rung-last-chance"):
            old_rung = str(alias or "") == "rung-last-chance"
            if lc.base_lane(lane) == lc.LANE:
                old = (True, "") if old_rung else (False, lc.REFUSAL % (alias or "no key alias"))
            elif old_rung and lc.base_lane(lane):
                old = (False, lc.RUNG_KEY_ELSEWHERE % lc.base_lane(lane))
            else:
                old = (True, "")
            assert lc.decide(lane, alias) == old, (lane, alias)


def test_without_a_setting_the_lane_is_reached_by_the_keys_named_after_it(lc, monkeypatch):
    monkeypatch.delenv("LAST_CHANCE_CALLERS", raising=False)
    for alias in ("last-chance", "last-chance-ladder"):
        assert lc.decide("last-chance", alias)[0], alias
        assert not lc.decide("code", alias)[0], "the key of the lane spends nowhere else"
    for alias in ("rung-last-chance", "room-0a1b2c3d-task", "", None):
        assert not lc.decide("last-chance", alias)[0], alias
    monkeypatch.setenv("LAST_CHANCE_CALLERS", "my-ladder-*")
    assert lc.decide("last-chance-fb1", "my-ladder-7")[0] and not lc.decide("last-chance", "last-chance")[0]


def test_the_callback_is_listed_first(lc):
    cfg = {"litellm_settings": {"callbacks": ["strip_thinking.handler", "rpm_gate.handler"]}}
    assert lc.hooked(cfg, True) is True
    assert cfg["litellm_settings"]["callbacks"][0] == "last_chance_gate.handler"
    assert lc.hooked(cfg, True) is False and lc.hooked({}, False) is False


# --------------------------------------------------------------------------------------- the gateway callback

class _Key:
    def __init__(self, alias):
        self.key_alias = alias


@pytest.fixture
def gate(tmp_path, monkeypatch):
    rig_callers(monkeypatch)
    module = _load(os.path.join(LITELLM, "last_chance_gate.py"), "t_last_chance_gate")
    monkeypatch.setattr(module, "LOG", str(tmp_path / "refusals.jsonl"))
    return module


def _call(gate, model, alias, room="cafe0123-0000-0000-0000-000000000000"):
    data = {"model": model, "metadata": {"spend_logs_metadata": {"room": room}}}
    return asyncio.run(gate.handler.async_pre_call_hook(_Key(alias), None, data, "acompletion"))


def test_a_free_lane_request_passes_untouched_and_leaves_no_line(gate):
    assert _call(gate, "code", "room-cafe0123-task")["model"] == "code"
    assert _call(gate, "plan-fb1", None)["model"] == "plan-fb1"
    assert not os.path.exists(gate.LOG)


def test_any_other_caller_of_last_chance_is_refused_with_a_sentence_and_logged(gate):
    for alias in ("room-cafe0123-task", "oh-telegram-1", None):
        with pytest.raises(Exception) as caught:
            _call(gate, "last-chance", alias)
        assert getattr(caught.value, "status_code", None) == 403
        assert "last rung" in json.dumps(getattr(caught.value, "detail", str(caught.value)))
    lines = [json.loads(line) for line in open(gate.LOG, encoding="utf-8")]
    assert [row["kind"] for row in lines] == ["refused"] * 3
    assert lines[0]["room"].startswith("cafe0123") and lines[0]["model"] == "last-chance"


def test_the_ladders_key_is_admitted_and_the_call_is_recorded(gate, lc):
    assert _call(gate, "last-chance", "rung-last-chance")["model"] == "last-chance"
    row = json.loads(open(gate.LOG, encoding="utf-8").read().splitlines()[-1])
    assert row["kind"] == "admitted" and row["alias"] == "rung-last-chance"
    with pytest.raises(Exception):
        _call(gate, "code", "rung-last-chance")                           # that key may spend nowhere else


def test_an_error_inside_the_gate_refuses_the_lane_that_spends_money_and_frees_the_rest(gate, monkeypatch):
    monkeypatch.setattr(gate.last_chance, "decide", lambda model, alias: 1 / 0)
    with pytest.raises(Exception) as caught:
        _call(gate, "last-chance", "anything")
    assert getattr(caught.value, "status_code", None) == 403
    assert _call(gate, "code", "anything")["model"] == "code"


# --------------------------------------------------------------------------------------- the scrub timer

def test_the_timer_asks_the_planner_once_edits_nothing_and_raises_one_notice(tmp_path, lc):
    tool = _load(os.path.join(LITELLM, "last-chance-scrub"), "t_last_chance_scrub")
    pol = {"last_chance": {"openrouter": 1}}
    cfg = {"model_list": [_entry("plan", "nvidia_nim/a"), _entry("plan-fb1", "openrouter/x"),
                          _entry("last-chance", "openrouter/x")],
           "router_settings": {"fallbacks": [{"plan": ["plan-fb1"]}]}}
    before = copy.deepcopy(cfg)
    asked, told = [], []
    found = tool.scrub_file(cfg, pol, {"providers": []}, asked.append, told.append)
    assert found == [("plan-fb1", "openrouter/x")]
    assert asked == [found] and len(told) == 1
    assert cfg == before, "the lanes are the planner's: this edits none"
    assert "found 1 deployment" in told[0] and "plan" in told[0]
    # a clean config: nobody asked, nothing said
    clean = {"model_list": [_entry("plan", "nvidia_nim/a"), _entry("last-chance", "openrouter/x")],
             "router_settings": {"fallbacks": []}}
    asked.clear(), told.clear()
    assert tool.scrub_file(clean, pol, {"providers": []}, asked.append, told.append) == []
    assert asked == [] and told == []


# --------------------------------------------------------------------------------------- model-plan

class _Run:
    """Stands in for the processes model-plan starts, and records them."""

    def __init__(self):
        self.calls = []

    def __call__(self, argv, *a, **k):
        self.calls.append(list(argv))
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def notices(self):
        return [c for c in self.calls if c and str(c[0]).endswith("rig-notify")]


def _world(tmp_path, monkeypatch, capsys, catalogue, policy, config=None, argv=("--apply", "--write", "--no-verify"),
           registry=None):
    module = conftest.load_model_plan(tmp_path)
    live = os.path.dirname(module.CATALOG)
    open(module.CATALOG, "w", encoding="utf-8").write(json.dumps({"models": catalogue}))
    open(module.gateway_store.POLICY, "w", encoding="utf-8").write(yaml.safe_dump(policy))
    cfg = config if config is not None else {"model_list": [], "router_settings": {"fallbacks": []}}
    open(module.gateway_store.CONFIG, "w", encoding="utf-8").write(yaml.safe_dump(cfg))
    if registry:                      # these entries over the repo's own registry (the one `provider_map` reads, see conftest)
        shipped = json.load(open(os.path.join(conftest.REPO_ROOT, "core", "litellm", "providers-registry.json"),
                                 encoding="utf-8"))
        named = {p["id"] for p in registry["providers"]}
        shipped["providers"] = [p for p in shipped["providers"] if p["id"] not in named] + registry["providers"]
        open(os.path.join(live, "registry.json"), "w", encoding="utf-8").write(json.dumps(shipped))
        monkeypatch.setenv("LITELLM_REGISTRY", os.path.join(live, "registry.json"))
    gate_file = os.path.join(live, "last_chance_gate.py")
    open(gate_file, "w", encoding="utf-8").write("# stands in for the installed module\n")
    module.LAST_CHANCE_GATE_MODULE = gate_file
    monkeypatch.setattr(module.gateway_store, "PLAN_LOCK", os.path.join(live, "plan.lock"))
    run = _Run()
    monkeypatch.setattr(module.subprocess, "run", run)
    hook = os.path.join(live, "rig-notify")               # the notice hook (lib/notify.py runs it through the same `subprocess.run`)
    open(hook, "w").write("#!/bin/sh\n")
    os.chmod(hook, 0o755)
    monkeypatch.setenv("FREE_LLM_NOTIFY", hook)
    monkeypatch.setattr(sys, "argv", ["model-plan"] + list(argv))
    return module, run


def _written(module):
    return yaml.safe_load(open(module.gateway_store.CONFIG, encoding="utf-8"))


def _rows(cfg, lane):
    return [(e["model_name"], e["litellm_params"]["model"]) for e in cfg["model_list"]
            if e["model_name"] == lane or e["model_name"].startswith(lane + "-fb")]


def _catalogue():
    return {
        "nim": [_model("nim", "nvidia/free-a", quality=80), _model("nim", "nvidia/free-b", quality=75),
                _model("nim", "nvidia/free-c", quality=70)],
        "openrouter": [_model("openrouter", "vendor/or-big", quality=95, free=False),
                            _model("openrouter", "vendor/or-two", quality=90, free=False),
                            _model("openrouter", "vendor/or-notools", quality=99, free=False,
                                   tool_call=False)],
        "groq": [_model("groq", "grq/fast-one", quality=60), _model("groq", "grq/fast-two", quality=58)],
    }


def test_the_queue_is_built_in_the_configured_order_and_no_other_lane_holds_a_marked_provider(
        tmp_path, monkeypatch, capsys):
    pol = _policy(enabled=["nim", "openrouter", "groq"],
                  paid={"openrouter": True}, last_chance={"openrouter": 2, "groq": 1})
    module, run = _world(tmp_path, monkeypatch, capsys, _catalogue(), pol)
    assert module.main() == 0, capsys.readouterr().out
    cfg = _written(module)
    queue = _rows(cfg, "last-chance")
    assert [name for name, _m in queue] == ["last-chance", "last-chance-fb1", "last-chance-fb2", "last-chance-fb3"]
    # groq is place 1, so its models come first; OpenRouter's tool-less model is never in the queue
    assert [model.split("/")[0] for _n, model in queue] == ["groq", "groq", "openrouter", "openrouter"]
    assert "vendor/or-notools" not in json.dumps(cfg)
    outside = [(n, m) for n, m in [(e["model_name"], e["litellm_params"]["model"]) for e in cfg["model_list"]]
               if not n.startswith("last-chance")]
    assert outside and all(m.startswith("nvidia_nim/") for _n, m in outside), outside
    assert module.last_chance_violations(cfg, pol) == []
    assert cfg["litellm_settings"]["callbacks"][0] == "last_chance_gate.handler"
    chains = cfg["router_settings"]["fallbacks"]
    assert {"last-chance": ["last-chance-fb1", "last-chance-fb2", "last-chance-fb3"]} in chains
    assert not any(any("last-chance" in link for link in chain) for row in chains for head, chain in row.items()
                   if not head.startswith("last-chance"))


def test_a_providers_request_cap_keeps_it_out_of_a_queue_that_needs_seventy_thousand_tokens(
        tmp_path, monkeypatch, capsys):
    pol = _policy(enabled=["nim", "openrouter", "groq"], paid={"openrouter": True}, last_chance={"groq": 1, "openrouter": 2},
                  provider_request_cap={"groq": 7000})
    module, run = _world(tmp_path, monkeypatch, capsys, _catalogue(), pol)
    assert module.main() == 0, capsys.readouterr().out
    providers = [m.split("/")[0] for _n, m in _rows(_written(module), "last-chance")]
    assert providers == ["openrouter", "openrouter"]


def test_a_priced_model_leaves_the_queue_when_the_providers_paid_switch_goes_off(tmp_path, monkeypatch, capsys):
    """The owner's `paid: openrouter` switch going off (the day's money cap); the queue then keeps only
    nothing (the queue holds the priced band only), so the cap it enforces still binds the last rung."""
    catalogue = _catalogue()
    catalogue["openrouter"].append(_model("openrouter", "vendor/band:free", quality=70, free=True))
    pol = _policy(enabled=["nim", "openrouter"], paid={"openrouter": False},
                  last_chance={"openrouter": 1})
    module, run = _world(tmp_path, monkeypatch, capsys, catalogue, pol)
    assert module.main() == 0, capsys.readouterr().out
    cfg = _written(module)
    assert _rows(cfg, "last-chance") == []
    # the free model is not the queue's at all: a normal lane serves it
    ordinary = [e for e in cfg["model_list"] if not e["model_name"].startswith("last-chance")]
    assert "openrouter/vendor/band:free" in json.dumps(ordinary)


def test_the_queue_is_never_probed_because_a_probe_is_a_purchase(tmp_path, monkeypatch, capsys):
    pol = _policy(enabled=["nim", "openrouter"], paid={"openrouter": True}, last_chance={"openrouter": 1})
    module, run = _world(tmp_path, monkeypatch, capsys, _catalogue(), pol,
                         argv=("--apply", "--write", "--tier", "last-chance", "--no-verify"))
    assert module.main() == 0
    assert "not probed" in capsys.readouterr().out
    assert _rows(_written(module), "last-chance")
    assert not [c for c in run.calls if c and "model-probe" in " ".join(c)]


def test_an_empty_free_catalogue_raises_the_alert_and_leaves_the_lanes_and_the_queue_out_of_them(
        tmp_path, monkeypatch, capsys):
    # Only a subscription (paid) and the last-chance provider are in the catalogue: nothing free to lead a lane.
    catalogue = {"opencode-go": [_model("opencode-go", "glm-x", quality=88, free=False)],
                 "openrouter": _catalogue()["openrouter"]}
    before = {"model_list": [_entry("plan", "nvidia_nim/old-a"), _entry("code", "nvidia_nim/old-b")],
              "router_settings": {"fallbacks": []}}
    pol = _policy(enabled=["nim", "openrouter"], paid={"opencode-go": True}, paid_tiers=["plan"],
                  last_chance={"openrouter": 1})
    module, run = _world(tmp_path, monkeypatch, capsys, catalogue, pol, config=before)
    original = open(module.gateway_store.CONFIG, encoding="utf-8").read()
    assert module.main() == 1
    out = capsys.readouterr().out
    assert "no free model for lane plan: check the catalogue/probe" in out
    assert "no free model for lane code: check the catalogue/probe" in out
    assert open(module.gateway_store.CONFIG, encoding="utf-8").read() == original, "the lanes must be left as they were"
    assert any("no free model for lane" in " ".join(c) for c in run.notices())
    assert not any(c[0].endswith("litellm-reload") for c in run.calls), "nothing was applied"
    cfg = yaml.safe_load(original)
    assert module.last_chance_violations(cfg, pol) == [] and "openrouter" not in original


def test_a_catalogue_with_nothing_but_the_queue_raises_the_alert_and_touches_nothing(tmp_path, monkeypatch, capsys):
    catalogue = {"openrouter": _catalogue()["openrouter"]}
    before = {"model_list": [_entry("plan", "nvidia_nim/old-a")], "router_settings": {"fallbacks": []}}
    pol = _policy(enabled=["nim", "openrouter"], paid={"openrouter": True}, last_chance={"openrouter": 1})
    module, run = _world(tmp_path, monkeypatch, capsys, catalogue, pol, config=before)
    original = open(module.gateway_store.CONFIG, encoding="utf-8").read()
    assert module.main() == 1
    assert "no free model for any lane: check the catalogue/probe" in capsys.readouterr().out
    assert open(module.gateway_store.CONFIG, encoding="utf-8").read() == original
    assert any("no free model for any lane" in " ".join(c) for c in run.notices())


def test_a_lane_with_no_free_head_is_reported_by_the_function_and_by_check(tmp_path, monkeypatch, capsys):
    pol = _policy(paid={"opencode-go": True}, paid_tiers=["plan"])
    module, _run = _world(tmp_path, monkeypatch, capsys, {}, pol)
    paid = _model("opencode-go", "glm-x", quality=88, free=False)
    free = _model("nim", "nvidia/free-a", quality=80)
    tier = pol["tiers"]["plan"]
    # no free candidate: a paid head is not a choice
    assert module.no_free_head("plan", tier, [paid], [paid], pol) == \
        "no free model for lane plan: check the catalogue/probe"
    assert module.no_free_head("plan", tier, [paid], [], pol).startswith("no free model for lane plan")
    # a free candidate that lost on merit: the subscription may lead, as before
    assert module.no_free_head("plan", tier, [paid, free], [paid, free], pol) == ""
    assert module.no_free_head("plan", tier, [free], [free], pol) == ""
    # the paid reserve is paid on purpose
    assert module.no_free_head("plan-paid", tier, [paid], [paid], pol) == ""


def test_opencode_is_still_placed_on_a_paid_tier_where_it_scores_best(tmp_path, monkeypatch, capsys):
    catalogue = {"nim": _catalogue()["nim"],
                 "opencode-go": [_model("opencode-go", "glm-x", quality=95, free=False)],
                 "openrouter": _catalogue()["openrouter"]}
    pol = _policy(enabled=["nim", "openrouter"], paid={"opencode-go": True}, paid_tiers=["plan"],
                  last_chance={"openrouter": 1})
    module, run = _world(tmp_path, monkeypatch, capsys, catalogue, pol)
    assert module.main() == 0, capsys.readouterr().out
    cfg = _written(module)
    plan = _rows(cfg, "plan")
    assert any(m == "openai/glm-x" for _n, m in plan), plan
    assert not any(m == "openai/glm-x" for _n, m in _rows(cfg, "code")), "paid stays on paid tiers only"
    assert module.last_chance_violations(cfg, pol) == []


def test_a_write_that_would_put_a_marked_provider_in_another_lane_is_refused(tmp_path, monkeypatch, capsys):
    # the switch is on: with it off its priced rows are in no lane at all (the paid switch gates priced models), so nothing could leak
    pol = _policy(enabled=["nim", "openrouter"], paid={"openrouter": True}, last_chance={"openrouter": 1})
    module, run = _world(tmp_path, monkeypatch, capsys, _catalogue(), pol)
    original = open(module.gateway_store.CONFIG, encoding="utf-8").read()
    # a planner bug: the pools no longer separate the queue's rows from the ordinary lanes
    monkeypatch.setattr(module, "split_by_last_chance", lambda models, p: (list(models), []))
    assert module.main() == 1
    out = capsys.readouterr().out
    assert "refusing to write" in out and "last-chance deployment(s) sit in a lane other than" in out
    assert open(module.gateway_store.CONFIG, encoding="utf-8").read() == original
    assert any("last-chance" in " ".join(c) for c in run.notices())
    assert not any(c[0].endswith("litellm-reload") for c in run.calls)


def test_a_hand_written_alias_holding_a_marked_provider_is_taken_out_on_the_write(tmp_path, monkeypatch, capsys):
    before = {"model_list": [_entry("snippet", "openrouter/vendor/or-big"), _entry("plan", "nvidia_nim/x")],
              "router_settings": {"fallbacks": []}}
    pol = _policy(enabled=["nim", "openrouter"], last_chance={"openrouter": 1})
    module, run = _world(tmp_path, monkeypatch, capsys, _catalogue(), pol, config=before)
    assert module.main() == 0, capsys.readouterr().out
    cfg = _written(module)
    assert "snippet" not in [e["model_name"] for e in cfg["model_list"]]
    assert module.last_chance_violations(cfg, pol) == []


def test_unmarking_the_provider_removes_the_lane_on_the_next_write(tmp_path, monkeypatch, capsys):
    before = {"model_list": [_entry("last-chance", "openrouter/vendor/or-big"),
                             _entry("last-chance-fb1", "openrouter/vendor/or-two"), _entry("plan", "nvidia_nim/x")],
              "router_settings": {"fallbacks": [{"last-chance": ["last-chance-fb1"]}]}}
    pol = _policy(enabled=["nim"], last_chance={"openrouter": False})
    module, run = _world(tmp_path, monkeypatch, capsys, _catalogue(), pol, config=before)
    assert module.main() == 0, capsys.readouterr().out
    cfg = _written(module)
    assert _rows(cfg, "last-chance") == []
    assert not any("last-chance" in str(row) for row in cfg["router_settings"]["fallbacks"])


def test_a_policy_marking_providers_with_the_rules_module_missing_refuses_to_plan(tmp_path, monkeypatch, capsys):
    pol = _policy(enabled=["nim"], last_chance={"openrouter": 1})
    module, run = _world(tmp_path, monkeypatch, capsys, _catalogue(), pol)
    monkeypatch.setattr(module, "last_chance", lambda: None)
    assert module.main() == 1
    assert "last_chance.py is not installed" in capsys.readouterr().out


def test_check_and_dry_run_report_a_live_config_that_breaks_the_rule(tmp_path, monkeypatch, capsys):
    stray = {"model_list": [_entry("code", "openrouter/vendor/or-big")], "router_settings": {"fallbacks": []}}
    pol = _policy(enabled=["nim"], last_chance={"openrouter": 1})
    module, run = _world(tmp_path, monkeypatch, capsys, _catalogue(), pol, config=stray,
                         argv=("--dry-run", os.path.join(str(tmp_path), "not-etc-litellm", "config.yaml")))
    assert module.main() == 1
    assert "last-chance deployment(s) sit in a lane other than" in capsys.readouterr().out
