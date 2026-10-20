"""Stable lanes S1: a narrow fact re-plans narrowly, through one door (docs/research/2026-10-11-stable-lanes-and-wave-2.md).

Measured on 104, 2026-10-10: quota-replan re-ran the whole planner with live probes 7 times, once per slow mark on one
row, and a transient probe moved members of unrelated lanes; model-repair asked once per tier, 3 restarts in 3 minutes.
Now every caller asks `gateway_store.request_plan` with the lanes its fact is about, and a caller that measured a head
dead says so (`--urgent lane=route`), so a head that answers the planner's own probe with a 429 still leaves the head.
"""
import os
import re
import sys

import conftest
from test_model_plan_quality_first import LANE, REASONING, _pol, _row                       # noqa: F401

LITELLM = conftest.GATEWAY_DIR
sys.path.insert(0, LITELLM)
import gateway_store                                                     # noqa: E402

CALLERS = ("model-repair", "quota-replan", "quota-watch", "model-daily-cap", "model-guard", "model-refusals",
           "model-autoroute", "litellm-unpin", "last-chance-scrub")


def test_a_plan_request_names_its_lanes_and_the_dead_heads():
    assert gateway_store.plan_command(["review", "code"], {"code": "nim/x"}, verify=True, reprobe=True,
                                      probe_timeout=20, plan="/p") == [
        "/p", "--apply", "--write", "--lanes", "code,review", "--urgent", "code=nim/x", "--verify", "--reprobe",
        "--probe-timeout", "20"]
    assert gateway_store.plan_command() == [gateway_store.PLAN, "--apply", "--write"]
    assert gateway_store.plan_command(urgent={"fast": ""}, verify=False)[-3:] == ["--urgent", "fast=", "--no-verify"]


def test_every_caller_asks_through_request_plan_and_none_runs_the_writer_itself():
    for name in CALLERS:
        source = open(conftest.gateway_file(name), encoding="utf-8").read()
        assert "request_plan(" in source, name
        assert not re.search(r'"--write"|--apply --write"\]|model-plan --apply --write"', source), name


def test_the_urgent_flag_reads_lane_and_route(tmp_path):
    plan = _planner(tmp_path)
    assert plan.parse_urgent(["code=nim/a/b", "fast=,review=groq/x"]) == {"code": "nim/a/b", "fast": "", "review": "groq/x"}
    assert plan.parse_urgent([]) == {}


def _planner(tmp_path):
    return conftest.load_model_plan(tmp_path)


def _live_head(module, item):
    module._PREVIOUS.clear()
    module._PREVIOUS["map"] = {LANE: {module._route_of(item): 0}}


def test_a_head_the_caller_measured_dead_leaves_the_head_even_when_it_would_be_held(tmp_path):
    a, b = _row("nim", "model-a", agentic=77.0), _row("groq", "model-b", agentic=75.0)
    module = _planner(tmp_path)
    _live_head(module, a)
    picked, _full = module.plan_lane(LANE, REASONING, [a, b], _pol(), prober=None, heads_taken=set())
    assert picked[0]["id"] == "model-a", "without a verdict the live head stays"
    module.URGENT.clear()
    module.URGENT[LANE] = module._route_of(a)
    _live_head(module, a)
    picked, _full = module.plan_lane(LANE, REASONING, [a, b], _pol(), prober=None, heads_taken=set())
    assert [m["id"] for m in picked][:1] == ["model-b"] and picked[-1]["id"] == "model-a", "the dead head goes to the tail"
    module.URGENT.clear()


def test_adapt_names_the_lanes_holding_a_moved_row(tmp_path):
    module = _planner(tmp_path)
    cfg = {"model_list": [{"model_name": "code", "litellm_params": {"model": "p/x"}},
                          {"model_name": "review-fb3", "litellm_params": {"model": "p/x"}},
                          {"model_name": "fast", "litellm_params": {"model": "p/y"}}]}
    assert module.lanes_holding(cfg, {"p/x"}) == ["code", "review"]
