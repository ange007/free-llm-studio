"""rig-model-2026-10-04-a-presiding-service-for-planning-and-review: the lane `lead`, the presiding service for
single-shot planning, splitting and review.

Driven against the real sources, as test_last_chance.py is: the real `model-plan` (`main()` with
`--apply --write`), the real `lead_lane` rules, the real gateway callback `lead_gate`, the real `provider-apply`
on a temporary policy, the real `rigcore.split` / `rigcore.review.independence` / `rigcore.review.start` and
`rigcore.panel.providers`. The catalogue, the policy and the live config are fixtures under `tmp_path`; the only
things faked are the processes model-plan starts and the gateway the callers talk to.
"""
import asyncio
import importlib
import importlib.machinery
import importlib.util
import json
import os
import re

import carried_registry_fixture as carried
import sys
import time
import urllib.error

import pytest
import yaml

import conftest
import test_last_chance as base
from test_last_chance import (LITELLM, _entry, _load, _model, _policy, _rows, _world, _written)  # noqa: F401

REGISTRY = os.path.join(conftest.REPO_ROOT, "docs", "providers-registry.json")


@pytest.fixture
def ll(monkeypatch):
    base.rig_callers(monkeypatch)
    return _load(os.path.join(LITELLM, "lead_lane.py"), "t_lead_lane")


# --------------------------------------------------------------------------------------- the pure rules

def test_the_lead_order_follows_the_configured_place_and_ties_go_by_name(ll):
    pol = {"lead": {"opencode-go": 2, "openrouter": 1, "groq": False, "zeta": True, "alpha": True}}
    assert ll.baskets(pol) == ["openrouter", "opencode-go", "alpha", "zeta"]
    assert ll.baskets({}) == [] and ll.baskets({"lead": None}) == []
    # the two names of one account mark each other, and last chance is a separate block
    assert {"openrouter", "openrouter"} <= ll.names_of({"lead": {"openrouter": 1}})
    assert ll.baskets({"last_chance": {"nim": 1}}) == []


def test_a_provider_marked_both_is_reported_and_only_the_lead_lane_may_hold_a_last_chance_provider(ll, lc_rules):
    pol = {"lead": {"openrouter": 1, "nim": 2}, "last_chance": {"openrouter": 1}}
    assert ll.both_marked(pol) == ["openrouter"]
    assert ll.both_marked({"lead": {"nim": 1}, "last_chance": {"openrouter": 1}}) == []
    cfg = {"model_list": [_entry("lead", "openrouter/x"), _entry("lead-fb1", "openrouter/y"),
                          _entry("last-chance", "openrouter/x"), _entry("code", "openrouter/z")]}
    # lead AND last chance: the lead lane is allowed, every other lane is still a violation
    assert lc_rules.violations(cfg, pol, base._names) == [("code", "openrouter/z")]
    # last chance alone: the lead lane is a violation like any other
    only_lc = {"last_chance": {"openrouter": 1}}
    assert [m for _n, m in lc_rules.violations(cfg, only_lc, base._names)] == [
        "openrouter/x", "openrouter/y", "openrouter/z"]


@pytest.fixture
def lc_rules():
    return _load(os.path.join(LITELLM, "last_chance.py"), "t_last_chance_for_lead")


def test_the_chain_puts_the_owners_providers_first_then_the_free_ones_with_neighbours_on_other_providers(ll):
    def row(provider, id_):
        return {"provider": provider, "id": id_}
    marked = [row("oc", "a"), row("oc", "b"), row("oc", "c"), row("oc", "d")]          # the fourth is over the cap
    free = [row("nim", "n1"), row("nim", "n2"), row("nim", "n3"), row("or", "o1"), row("oc", "a")]
    got = [(r["provider"], r["id"]) for r in ll.chain(marked, free)]
    assert got == [("oc", "a"), ("oc", "b"), ("oc", "c"), ("nim", "n1"), ("or", "o1"), ("nim", "n2")]
    assert ll.chain([], []) == []


def test_the_gate_admits_the_rigs_own_callers_to_the_lead_lane_and_refuses_every_other_key(ll):
    for alias in ("oh-telegram-1785886085", "rig-lead"):
        assert ll.decide("lead", alias)[0] and ll.decide("lead-fb2", alias)[0]
    assert ll.decide("lead", "scout-key", extra_aliases=("scout-key",))[0]
    for alias in ("room-0a1b2c3d-task", "rung-last-chance", "", None, "litellm-internal-health-check"):
        ok, why = ll.decide("lead", alias)
        assert not ok and "host lists" in why, alias
    # every other lane is not this gate's business
    assert ll.decide("code", "room-0a1b2c3d-task")[0] and ll.decide("last-chance", None)[0]
    assert ll.decide("litellm_proxy/lead", "room-x")[0] is False
    assert ll.kind_of("rig-autodispatch-split") == "split" and ll.kind_of("lead-review") == "review"
    assert ll.kind_of("lead-scout") == "scout" and ll.kind_of("anything") == "other"


def test_the_rigs_configured_callers_decide_as_the_rule_they_replaced_did(ll):
    """Before the callers were a setting: alias == `rig-lead`, or starts with `oh-telegram-`, or listed as extra."""
    def old(alias, extra=()):
        alias = str(alias or "")
        return bool(alias) and (alias == "rig-lead" or alias in set(extra) or alias.startswith(("oh-telegram-",)))

    for alias in ("rig-lead", "rig-lead-2", "Rig-Lead", "oh-telegram-1785886085", "oh-telegram-", "studio-bridge", "x-oh-telegram-1",
                  "room-0a1b2c3d-task", "rung-last-chance", "scout-key", "", None, "lead", "lead-scout"):
        for lane in ("lead", "lead-fb2", "litellm_proxy/lead"):
            assert ll.decide(lane, alias)[0] == old(alias), (lane, alias)
            assert ll.decide(lane, alias, extra_aliases=("scout-key",))[0] == old(alias, ("scout-key",)), (lane, alias)


def test_without_a_setting_the_lead_lane_is_reached_by_the_keys_named_after_it(ll, monkeypatch):
    monkeypatch.delenv("LEAD_CALLERS", raising=False)
    for alias in ("lead", "lead-scout"):
        assert ll.decide("lead", alias)[0], alias
    for alias in ("rig-lead", "oh-telegram-1", "room-0a1b2c3d-task", "", None):
        assert not ll.decide("lead", alias)[0], alias
    monkeypatch.setenv("LEAD_CALLERS", "splitter, review-*")
    assert ll.decide("lead-fb1", "review-7")[0] and ll.decide("lead", "splitter")[0] and not ll.decide("lead", "lead")[0]


def test_the_callback_is_listed_first_once(ll):
    cfg = {"litellm_settings": {"callbacks": ["rpm_gate.handler"]}}
    assert ll.hooked(cfg, True) is True and cfg["litellm_settings"]["callbacks"][0] == "lead_gate.handler"
    assert ll.hooked(cfg, True) is False and ll.hooked({}, False) is False


# --------------------------------------------------------------------------------------- the gateway callback

class _Key:
    def __init__(self, alias):
        self.key_alias = alias


@pytest.fixture
def gate(tmp_path, monkeypatch):
    base.rig_callers(monkeypatch)
    module = _load(os.path.join(LITELLM, "lead_gate.py"), "t_lead_gate")
    monkeypatch.setattr(module, "LOG", str(tmp_path / "lead-refusals.jsonl"))
    monkeypatch.delenv("LEAD_CALLER_ALIASES", raising=False)
    return module


def _call(gate, model, alias, room="cafe0123-0000-0000-0000-000000000000", caller="rig-autodispatch-split"):
    data = {"model": model, "metadata": {"spend_logs_metadata": {"room": room, "caller": caller}}}
    return asyncio.run(gate.handler.async_pre_call_hook(_Key(alias), None, data, "acompletion"))


def test_a_room_key_is_refused_on_lead_with_a_sentence_and_the_refusal_is_logged(gate):
    for alias in ("room-cafe0123-task", "rung-last-chance", None):
        with pytest.raises(Exception) as caught:
            _call(gate, "lead", alias, caller="ladder")
        assert getattr(caught.value, "status_code", None) == 403
        assert "host lists" in json.dumps(getattr(caught.value, "detail", str(caught.value)))
    with pytest.raises(Exception):
        _call(gate, "lead-fb1", "room-cafe0123-task")                  # a link of the lane is the lane
    lines = [json.loads(line) for line in open(gate.LOG, encoding="utf-8")]
    assert [row["kind"] for row in lines] == ["refused"] * 4
    assert lines[0]["room"].startswith("cafe0123") and lines[0]["model"] == "lead" and lines[0]["alias"] == "room-cafe0123-task"


def test_the_bridge_key_is_admitted_and_the_call_is_recorded_with_its_kind(gate):
    assert _call(gate, "lead", "oh-telegram-1785886085")["model"] == "lead"
    row = json.loads(open(gate.LOG, encoding="utf-8").read().splitlines()[-1])
    assert row["kind"] == "admitted" and row["for"] == "split" and row["alias"] == "oh-telegram-1785886085"
    assert _call(gate, "lead", "rig-lead", caller="lead-scout")["model"] == "lead"
    assert json.loads(open(gate.LOG, encoding="utf-8").read().splitlines()[-1])["for"] == "scout"


def test_every_other_lane_passes_untouched_and_leaves_no_line(gate):
    assert _call(gate, "code", "room-cafe0123-task")["model"] == "code"
    assert _call(gate, "strong", None)["model"] == "strong"
    assert not os.path.exists(gate.LOG)


def test_an_error_inside_the_gate_refuses_the_lead_lane_and_frees_the_rest(gate, monkeypatch):
    monkeypatch.setattr(gate.lead_lane, "decide", lambda *a, **k: 1 / 0)
    with pytest.raises(Exception) as caught:
        _call(gate, "lead", "oh-telegram-1")
    assert getattr(caught.value, "status_code", None) == 403
    assert _call(gate, "code", "anything")["model"] == "code"


def test_the_environment_may_name_one_more_caller(gate, monkeypatch):
    monkeypatch.setenv("LEAD_CALLER_ALIASES", "scout-key, other")
    assert _call(gate, "lead", "scout-key")["model"] == "lead"


# --------------------------------------------------------------------------------------- model-plan

def _catalogue():
    return {
        "nim": [_model("nim", "nvidia/free-a", quality=80), _model("nim", "nvidia/free-b", quality=75),
                _model("nim", "nvidia/free-c", quality=70),
                # a strong model the ROOM lanes deny for slowness: the lead lane does not care
                _model("nim", "nvidia/slow-genius", quality=95),
                # real incapacity, each: no tools, a context under the lane's 80k, a 404 probe verdict
                _model("nim", "nvidia/no-tools", quality=99, tool_call=False),
                _model("nim", "nvidia/tiny-context", quality=98, context=32000),
                _model("nim", "nvidia/dead-route", quality=97)],
        "openrouter": [_model("openrouter", "vendor/or-free:free", quality=90),
                       _model("openrouter", "vendor/or-priced", quality=92, free=False)],
        "groq": [_model("groq", "grq/fast-one", quality=96)],
        "opencode-go": [_model("opencode-go", "oc-strong", quality=93, free=False),
                        _model("opencode-go", "oc-mid", quality=85, free=False)],
    }


def _pol(**extra):
    pol = dict(default_lanes=False, enabled=["nim", "openrouter"], paid={}, last_chance={}, lead={},
               deny={"nvidia/slow-genius": {"reason": "too slow for a room (measured)",
                                            "tiers": ["code", "plan", "review", "reasoning"]}},
               provider_request_cap={"groq": 7000})
    pol.update(extra)
    return _policy(**pol)


def _run(tmp_path, monkeypatch, capsys, name, pol, catalogue=None, lead_off=False):
    """One real `model-plan --apply --write` in its own directory; returns (module, written config)."""
    root = tmp_path / name
    root.mkdir()
    module, run = _world(root, monkeypatch, capsys, catalogue or _catalogue(), pol)
    live = os.path.dirname(module.CATALOG)
    open(os.path.join(live, "lead_gate.py"), "w", encoding="utf-8").write("# stands in for the installed module\n")
    module.LEAD_GATE_MODULE = os.path.join(live, "lead_gate.py")
    json.dump({"nim|nvidia/dead-route": {"ok": False, "error": "404 not found", "ts": time.time()}},
              open(module.PROBE_STORE_FILE, "w", encoding="utf-8"))
    if lead_off:
        module.lead = lambda: None                                    # the planner as it was before the lane
    assert module.main() == 0, capsys.readouterr().out
    return module, _written(module)


def test_with_no_lead_marked_the_lane_is_the_strongest_free_models_by_rating_and_every_other_lane_is_unchanged(
        tmp_path, monkeypatch, capsys):
    pol = _pol()
    module, cfg = _run(tmp_path, monkeypatch, capsys, "on", pol)
    lead = _rows(cfg, "lead")
    models = [m for _n, m in lead]
    # headed by the highest-rated free model - the one the room lanes deny - then another provider's, then nim's
    assert models[0] == "nvidia_nim/nvidia/slow-genius", models
    assert models[1] == "openrouter/vendor/or-free:free", models
    assert models[2] == "nvidia_nim/nvidia/free-a", models
    assert [n for n, _m in lead][:3] == ["lead", "lead-fb1", "lead-fb2"]
    # real incapacity keeps a model out: no tools, small context, a 404 verdict, a request cap under 80k
    joined = " ".join(models)
    for gone in ("no-tools", "tiny-context", "dead-route", "grq/fast-one", "or-priced", "oc-"):
        assert gone not in joined, gone
    # a 300 s timeout per call on the lane and its links; every other row keeps its own
    # a provider model name (`<account>:<model>`, 1145cc027) is a deployment, not a lane row: it carries its deployment's own params, the lead lane's 300 s included
    timeouts = {e["model_name"]: e["litellm_params"]["timeout"] for e in cfg["model_list"] if not (e.get("model_info") or {}).get("public")}
    assert {timeouts[n] for n, _m in lead} == {300}
    assert {t for n, t in timeouts.items() if not n.startswith("lead")} == {120}
    assert {"lead": [n for n, _m in lead][1:]} in cfg["router_settings"]["fallbacks"]
    assert cfg["litellm_settings"]["callbacks"][0] == "lead_gate.handler"
    # and the room lanes still deny the model the lead lane uses (a `-free`/`-paid` variant, core fa781282, is an external agent's lane: no room calls it,
    # so "too slow for a room" does not apply there)
    def room_row(e):
        name = e["model_name"]
        return not name.startswith("lead") and not (e.get("model_info") or {}).get("public") and \
            not module.lane_roles.is_variant(re.sub(r"-fb\d+$", "", name), pol)
    assert "slow-genius" not in json.dumps([e for e in cfg["model_list"] if room_row(e)])
    # unchanged routing: the planner without the lane writes exactly the same code and plan lanes
    _module2, before = _run(tmp_path, monkeypatch, capsys, "off", _pol(), lead_off=True)
    for lane in ("code", "plan"):
        assert _rows(cfg, lane) == _rows(before, lane) and _rows(before, lane)
    assert not _rows(before, "lead")
    ordinary = [row for row in cfg["router_settings"]["fallbacks"] if not any(k.startswith("lead") for k in row)]
    assert ordinary == before["router_settings"]["fallbacks"]


@pytest.mark.parametrize("order,expected", [
    ({"opencode-go": 1, "openrouter": 2}, ["oc-strong", "oc-mid", "or-free:free", "slow-genius", "free-a"]),
    ({"opencode-go": 2, "openrouter": 1}, ["or-free:free", "oc-strong", "oc-mid", "slow-genius", "free-a"]),
])
def test_marked_lead_providers_go_first_in_the_owners_order_with_the_free_chain_behind_them(
        tmp_path, monkeypatch, capsys, order, expected):
    pol = _pol(paid={"opencode-go": True}, lead=order)
    _module, cfg = _run(tmp_path, monkeypatch, capsys, "m", pol)
    got = [m.split("/", 1)[1].split("/")[-1] for _n, m in _rows(cfg, "lead")]
    assert got[:5] == expected, got
    # the free chain follows as the fallback
    assert "free-a" in got and got.index("free-a") > got.index("oc-mid")


def test_a_paid_lead_provider_stops_being_offered_when_its_paid_switch_goes_off(tmp_path, monkeypatch, capsys):
    """The owner turns `paid:` off at the money cap or the spent purse; the lane
    stops spending with it, and says why."""
    on = _pol(paid={"opencode-go": True}, lead={"opencode-go": 1})
    off = _pol(paid={"opencode-go": False}, lead={"opencode-go": 1})
    _m, with_money = _run(tmp_path, monkeypatch, capsys, "on", on)
    capsys.readouterr()
    module, without = _run(tmp_path, monkeypatch, capsys, "off", off)
    assert any("oc-strong" in m for _n, m in _rows(with_money, "lead"))
    assert not any("oc-" in m for _n, m in _rows(without, "lead"))
    assert "nvidia_nim/nvidia/slow-genius" == _rows(without, "lead")[0][1]
    assert "opencode-go is marked lead but has no usable model" in capsys.readouterr().out


def test_a_lead_only_provider_never_enters_a_room_lane(tmp_path, monkeypatch, capsys):
    pol = _pol(enabled=["nim"], lead={"openrouter": 1})
    _module, cfg = _run(tmp_path, monkeypatch, capsys, "only", pol)
    lead = [m for _n, m in _rows(cfg, "lead")]
    assert lead[0] == "openrouter/vendor/or-free:free", lead               # its own model heads the lane
    # the room lanes only: a provider model name (`<account>:<model>`, 1145cc027) is no lane
    outside = [e["litellm_params"]["model"] for e in cfg["model_list"] if not e["model_name"].startswith("lead") and not (e.get("model_info") or {}).get("public")]
    assert outside and all(m.startswith("nvidia_nim/") for m in outside), outside


def test_a_provider_that_is_both_lead_and_last_chance_is_in_both_lanes_only_and_the_write_is_not_refused(
        tmp_path, monkeypatch, capsys):
    pol = _pol(paid={"openrouter": True}, lead={"openrouter": 1}, last_chance={"openrouter": 1})
    module, cfg = _run(tmp_path, monkeypatch, capsys, "both", pol)
    assert any("or-priced" in m for _n, m in _rows(cfg, "lead"))
    assert any("or-priced" in m for _n, m in _rows(cfg, "last-chance"))
    assert module.last_chance_violations(cfg, pol) == []
    others = [e["litellm_params"]["model"] for e in cfg["model_list"]
              if e["model_name"].split("-fb")[0] not in ("lead", "last-chance")]
    assert not [m for m in others if "or-priced" in m]
    # last chance WITHOUT lead: the same priced row in the lead lane would be a violation again
    only = _pol(paid={"openrouter": True}, last_chance={"openrouter": 1})
    leaked = {"model_list": [_entry("lead", "openrouter/vendor/or-priced")]}
    assert module.last_chance_violations(leaked, only) == [("lead", "openrouter/vendor/or-priced")]


def test_the_lane_is_never_probed_and_a_tier_run_of_another_lane_leaves_it_alone(tmp_path, monkeypatch, capsys):
    pol = _pol()
    module, cfg = _run(tmp_path, monkeypatch, capsys, "first", pol)
    before = _rows(cfg, "lead")
    assert before
    out = capsys.readouterr().out
    assert "not probed" in out
    root = tmp_path / "second"
    root.mkdir()
    module2, run2 = _world(root, monkeypatch, capsys, _catalogue(), pol, config=cfg,
                           argv=("--apply", "--write", "--tier", "code", "--no-verify"))
    json.dump({}, open(module2.PROBE_STORE_FILE, "w", encoding="utf-8"))
    assert module2.main() == 0, capsys.readouterr().out
    assert _rows(_written(module2), "lead") == before
    assert not [c for c in run2.calls if c and "model-probe" in " ".join(c)]


# --------------------------------------------------------------------------------------- the callers

def _fresh_rigcore():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()


class _Answer:
    def __init__(self, content):
        self._body = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_urlopen(monkeypatch, split, behaviour):
    seen = []

    def urlopen(request, timeout=None):
        body = json.loads(request.data.decode("utf-8"))
        seen.append({"model": body["model"], "meta": json.loads(request.headers["X-litellm-spend-logs-metadata"]),
                     "timeout": timeout})
        got = behaviour(body["model"])
        if isinstance(got, int):
            raise urllib.error.HTTPError("http://gw", got, "no", {}, None)
        return _Answer(got)
    monkeypatch.setattr(split.urllib.request, "urlopen", urlopen)
    return seen


def test_the_splitter_asks_the_lead_lane_on_the_bridge_key_and_names_itself(monkeypatch):
    _fresh_rigcore()
    split = importlib.import_module("rigcore.split")
    seen = _fake_urlopen(monkeypatch, split, lambda lane: "{}")
    assert split.gateway_complete("http://gw", "KEY", "s", "u", task="big-1") == "{}"
    assert [s["model"] for s in seen] == ["lead"] and split.LANE == "lead"
    assert seen[0]["meta"]["caller"] == "rig-autodispatch-split" and seen[0]["timeout"] >= 600
    seen.clear()
    split.gateway_complete("http://gw", "KEY", "s", "u", task="t", caller=split.SCOUT_CALLER)
    assert seen[0]["meta"]["caller"] == "lead-scout"


@pytest.mark.parametrize("code", [400, 403, 404])
def test_a_gateway_without_the_lane_or_refusing_the_key_still_splits_on_strong(monkeypatch, code):
    _fresh_rigcore()
    split = importlib.import_module("rigcore.split")
    seen = _fake_urlopen(monkeypatch, split, lambda lane: code if lane == "lead" else "{\"stages\":[]}")
    assert split.gateway_complete("http://gw", "KEY", "s", "u") == "{\"stages\":[]}"
    assert [s["model"] for s in seen] == ["lead", "strong"]
    # any other failure is not a missing lane
    seen = _fake_urlopen(monkeypatch, split, lambda lane: 401)
    with pytest.raises(urllib.error.HTTPError):
        split.gateway_complete("http://gw", "KEY", "s", "u")
    assert [s["model"] for s in seen] == ["lead"]


TIERS = [
    {"alias": "code", "model": "openrouter/openrouter/free", "costs": False, "weight": 20},
    {"alias": "strong", "model": "nvidia_nim/moonshotai/kimi-k3", "costs": False, "weight": 20},
    {"alias": "plan", "model": "gemini/gemini-3.5-flash-lite", "costs": False, "weight": 20},
    {"alias": "review-static", "model": "nvidia_nim/poolside/laguna-xs-2.1", "costs": False, "weight": 1},
]
LEAD_ROW = {"alias": "lead", "model": "opencode/glm-5.3", "costs": True, "weight": 20}
INDEX = {"kimik3": {"agentic": 80.0, "overall": 75.0}, "glm5.3": {"agentic": 90.0, "overall": 82.0},
         "gemini3.5flashlite": {"agentic": 59.7, "overall": 59.6},
         "nemotron3super120ba12b": {"agentic": 11.2, "overall": 53.3}}
AUTHOR = "nvidia_nim/nvidia/nemotron-3-super-120b-a12b"


def test_review_with_no_lead_lane_is_unchanged(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.review.independence as ind
    pick = ind.choose_reviewer_lane(AUTHOR, TIERS, INDEX)
    assert (pick["lane"], pick["model"], pick["reason"]) == ("strong", "nvidia_nim/moonshotai/kimi-k3", "independent")


def test_review_prefers_the_lead_lane_when_its_head_is_independent_and_at_least_as_capable(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.review.independence as ind
    pick = ind.choose_reviewer_lane(AUTHOR, TIERS + [LEAD_ROW], INDEX)
    assert (pick["lane"], pick["model"], pick["reason"]) == ("lead", "opencode/glm-5.3", "independent")
    # a lead head that is the author's own model, or unrated, is not independent and does not win
    same = dict(LEAD_ROW, model=AUTHOR)
    assert ind.choose_reviewer_lane(AUTHOR, TIERS + [same], INDEX)["lane"] == "strong"
    unrated = dict(LEAD_ROW, model="opencode/mystery-9")
    assert ind.choose_reviewer_lane(AUTHOR, TIERS + [unrated], INDEX)["lane"] == "strong"
    # the lead lane may be paid (the owner chose it); every other paid lane is still never a reviewer
    assert ind.choose_reviewer_lane(AUTHOR, [dict(TIERS[1], costs=True)], INDEX)["reason"] == "no lane answered"
    # an agent reviewer room is never given the lane: its key would be refused
    assert "lead" not in ind.AGENT_POOL and "review-static" not in ind.AGENT_POOL
    assert ind.choose_reviewer_lane(AUTHOR, TIERS + [LEAD_ROW], INDEX, pool=ind.AGENT_POOL)["lane"] == "strong"


def test_a_review_that_picks_lead_runs_the_one_completion_review_on_that_lane(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.review.landing as landing
    import rigcore.review.start as start
    asked, landed = [], []
    monkeypatch.setattr(start, "review_refused", lambda *a, **k: "")
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: {})
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **k: {
        "lane": "lead", "reason": "independent", "author_model": "m", "author_source": "spend", "model": "x"})
    monkeypatch.setattr(start._static, "run_static_review",
                        lambda cid, projects, branch, title=None, row=None, lane="review-static":
                        asked.append(lane) or ("approve", [], "ok", lane))
    monkeypatch.setattr(landing, "land_review_round", lambda *a, **k: landed.append(a))
    assert start.start_reviewer("cafe0123-aaaa", [], "br", "t") is None
    assert asked == ["lead"] and landed and landed[0][1] == "lead"


def test_the_static_review_sends_a_lead_review_with_its_own_caller_and_a_long_timeout(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.review.static as static
    calls = []
    monkeypatch.setattr(static, "lane_available", lambda name, tiers=None: True)
    monkeypatch.setattr(static, "build_review_bundle", lambda cid, row: ("BUNDLE", False))
    monkeypatch.setattr(static._records, "recall_goal", lambda cid: {})
    monkeypatch.setattr(static._records, "save_goal", lambda cid, row: None)
    monkeypatch.setattr(static._findings, "parse_static_review", lambda reply: ("approve", [], []))

    def fake(lane, system, user, room=None, task=None, **extra):
        calls.append((lane, extra))
        return "{}"
    monkeypatch.setattr(static._gateway, "gateway_chat_completion", fake)
    got = static.run_static_review("cafe0123-aaaa", [], "br", row={}, lane="lead")
    assert got[3] == "lead" and calls == [("lead", {"caller": "lead-review", "timeout": 600})]
    calls.clear()
    assert static.run_static_review("cafe0123-aaaa", [], "br", row={})[3] == "review-static"
    assert calls == [("review-static", {})], "the static reviewer's own call is exactly what it was"


# --------------------------------------------------------------------------------------- the panel and provider-apply

@pytest.fixture
def panel(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    rs.REGISTRY_FILE = carried.write(tmp_path / "registry.merged.json")
    rs.REQUEST_DIR = str(tmp_path / "requests")
    providers = sys.modules["rigcore.panel.providers"]
    providers.provider_key = lambda: ("DER", "")
    providers.provider_key_block = lambda published: 384
    return rs, providers


def _request(rs, answer):
    return json.load(open(os.path.join(rs.REQUEST_DIR, answer["request"]), encoding="utf-8"))


def test_the_card_saves_the_strong_lane_and_its_place_as_one_value_of_the_lane_setting(panel):
    rs, _providers = panel
    body, status = rs.provider_request({"provider": "opencode", "action_kind": "apply", "lanes": {"free": "strong_last", "paid": "off"},
                                        "lanes_order": "1"})
    assert status == 200
    request = _request(rs, body)
    assert request["lanes"] == {"free": "strong_last", "paid": "off"} and request["lanes_order"] == 1
    assert not {"lead", "lead_order", "last_chance"} & set(request), "the strong lane is a value of the setting, not a mark of its own"
    body, status = rs.provider_request({"provider": "opencode", "lead": True, "lead_order": 1})
    assert status == 400 and "lanes" in body["error"]


def test_the_cards_lead_state_is_read_from_the_policy_and_the_spend_is_split_by_caller_kind(panel):
    _rs, providers = panel
    lanes = sys.modules["rigcore.panel.lane_setting"]
    assert lanes.marks_of({"lead": {"opencode-go": 1, "nim": False, "x": True}}, "lead") == {"opencode-go": 1, "x": None}
    assert lanes.marks_of({}, "lead") == {} and lanes.marks_of({"last_chance": {"nim": 1}}, "lead") == {}
    item = {"id": "opencode", "allowance": "opencode-go"}
    snapshot = {"lead": {
        "day": [{"caller": "rig-autodispatch-split", "kind": "split", "provider": "opencode", "calls": 4, "spend": 0.12},
                {"caller": "lead-review", "kind": "review", "provider": "opencode", "calls": 2, "spend": 0.3},
                {"caller": "x", "kind": "other", "provider": "opencode", "calls": 1, "spend": 0.01},
                {"caller": "bridge", "kind": "split", "provider": "nvidia_nim", "calls": 9, "spend": 0}],
        "week": [{"kind": "review", "provider": "opencode", "calls": 9, "spend": 1.5}]}}
    got = providers.lead_spend(snapshot, item)
    assert got["day_usd"] == 0.43 and got["week_usd"] == 1.5
    assert got["kinds"]["split"] == {"calls": 4, "usd": 0.12} and got["kinds"]["review"] == {"calls": 2, "usd": 0.3}
    assert got["kinds"]["scout"] == {"calls": 0, "usd": 0.0} and got["kinds"]["other"]["calls"] == 1
    assert providers.lead_spend({}, item) is None


POLICY_TEXT = """# the policy
enabled:
- nim

paid:
  opencode-go: false   # not paid

last_chance:
  openrouter: 1   # last rung
"""


@pytest.fixture
def apply_tool(tmp_path, monkeypatch):
    tool = _load(os.path.join(LITELLM, "provider-apply"), "t_provider_apply_lead")
    policy = tmp_path / "providers.yaml"
    policy.write_text(POLICY_TEXT)
    monkeypatch.setattr(tool, "POLICY", str(policy))
    return tool, policy


def _opencode():
    registry = json.load(open(REGISTRY, encoding="utf-8"))
    return next(p for p in registry["providers"] if p["id"] == "opencode")


def _openrouter():
    registry = json.load(open(REGISTRY, encoding="utf-8"))
    return next(p for p in registry["providers"] if p["id"] == "openrouter")


def test_marking_lead_writes_the_basket_and_place_keeps_every_comment_and_never_touches_last_chance(apply_tool):
    tool, policy = apply_tool
    said = tool.set_lead("opencode", _opencode(), True, 1)
    assert said.startswith("lead: ON for opencode-go, place 1")
    assert "paid switch is off" in said                       # a status line, not a silent no-op
    text = policy.read_text()
    loaded = yaml.safe_load(text)
    assert loaded["lead"] == {"opencode-go": 1} and loaded["last_chance"] == {"openrouter": 1}
    assert "# the policy" in text and "# not paid" in text and "# last rung" in text
    assert os.path.exists(str(policy) + ".bak-lead")
    tool.set_lead("groq", {"id": "groq", "allowance": "groq"}, True, None)
    assert yaml.safe_load(policy.read_text())["lead"] == {"opencode-go": 1, "groq": 2}
    assert "same place as" in tool.set_lead("nim", {"id": "nim", "allowance": "nim"}, True, 1)
    assert tool.set_lead("opencode", _opencode(), False, None) == "lead: OFF for opencode-go"
    assert yaml.safe_load(policy.read_text())["lead"]["opencode-go"] is False


def test_a_provider_marked_both_gets_the_warning_and_an_unmarked_off_save_writes_nothing(apply_tool):
    tool, policy = apply_tool
    said = tool.set_lead("openrouter", _openrouter(), True, 1)
    assert "WARNING" in said and "also last chance" in said
    before = policy.read_text()
    assert tool.set_lead("nim", {"id": "nim", "allowance": "nim"}, False, None) == "lead: off for nim (it was not marked)"
    assert policy.read_text() == before


def test_a_request_with_the_mark_is_applied_through_the_same_path_as_last_chance(apply_tool, tmp_path, monkeypatch):
    tool, policy = apply_tool
    monkeypatch.setattr(tool, "route_check", lambda item, unwritten=(): {"state": "unchecked", "detail": ""})
    monkeypatch.setattr(tool, "plan_check", lambda: ({}, 0))
    monkeypatch.setattr(tool, "register", lambda provider, item: "")
    monkeypatch.setattr(tool, "enable", lambda provider, item: "")
    monkeypatch.setattr(tool, "discover", lambda provider: "ok")
    registry = json.load(open(REGISTRY, encoding="utf-8"))
    known = {p["id"]: p for p in registry["providers"]}
    request = tmp_path / "opencode-1.json"
    request.write_text(json.dumps({"provider": "opencode", "action": "apply", "written": int(time.time()),
                                   "lead": True, "lead_order": 1}))
    out = tool.handle(str(request), known, registry.get("caps") or {}, False)
    assert out["ok"] and any(line.startswith("lead: ON for opencode-go, place 1") for line in out["did"])
    assert yaml.safe_load(policy.read_text())["lead"] == {"opencode-go": 1}
    bad = tmp_path / "opencode-2.json"
    bad.write_text(json.dumps({"provider": "opencode", "action": "apply", "written": int(time.time()),
                               "lead": True, "lead_order": 500}))
    assert tool.handle(str(bad), known, registry.get("caps") or {}, False)["ok"] is False


def test_the_usage_snapshot_reads_the_lead_block_and_groups_the_spend_log_by_caller():
    text = open(os.path.join(LITELLM, "model-usage-json"), encoding="utf-8").read()
    assert '"lead": lead_section(rules)' in text
    assert "model_group = 'lead' OR model_group LIKE 'lead-fb%%'" in text
    assert "rig-autodispatch-split" in text and "lead-review" in text and "lead-scout" in text


def test_chain_deadline_gives_the_lead_lane_its_own_budget_and_every_other_lane_the_rooms(monkeypatch):
    import test_chain_deadline_overrun as cd
    module, _Router, _Handler = cd._load(monkeypatch)
    assert module.budget_for({"model": "lead"}) == module.LEAD_SECONDS == 900.0
    assert module.budget_for({"model": "lead-fb3"}) == 900.0
    assert module.budget_for({"model": "litellm_proxy/lead"}) == 900.0
    for other in ("strong", "code-fb1", "leader", "lead-fbx", "", None):
        assert module.budget_for({"model": other}) == module.CHAIN_SECONDS == 240.0, other
    assert module.budget_for({}) == 240.0 and module.budget_for(None) == 240.0
