"""The time-box of a lane's head (owner decision 2026-10-19, `code` lane): a route whose p95 is over the head bound only because of a tail may lead
when its link is cut at 45-60 s and the calls over the cut are a bounded share. The planner decides (`modelplan.evidence.timebox`, tests in the
core's `tests/model-plan-selection.py`); this file holds what the rig tests of the core copy can reach: the row the planner writes is held to its
box by `latency_plan` (no growth, no rise with the p90, carried across a regenerated lane row), the gateway reads the box live and stamps every cut
on the answering row (`live_timeout.box_cut`, `chain_deadline`), `model-reliability` counts what the planner reads, and the degraded flag reads the
lane's own floor. Fixtures only - never the spend log, never `/etc/litellm`."""
import asyncio
import importlib.util
import os
import re
import sys
import types

import conftest
import pytest

CORE = os.path.join(conftest.REPO_ROOT, "core", "litellm")
NOW = 1791100000.0
M = "nvidia_nim/stepfun-ai/step-5-preview"


def _load(name):
    spec = importlib.util.spec_from_file_location("t_timebox_%s_%d" % (name, next(conftest._counter)), os.path.join(CORE, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _row(group, model, timeout, **adapt):
    row = {"model_name": group, "litellm_params": {"model": model, "timeout": timeout}}
    if adapt:
        row["model_info"] = {"adapt": dict(adapt)}
    return row


def _ok(seconds, count, end=NOW - 60, gap=10):
    return [(end - n * gap, float(seconds)) for n in range(count)]


# --- latency_plan holds a boxed row at its box -------------------------------------------------------------------------

def test_a_row_is_held_to_the_lower_of_its_hang_timeout_and_its_box():
    lp = _load("latency_plan")
    assert lp.held_to(None, None) is None
    assert lp.held_to(186.0, 45) == 45.0 and lp.held_to(30.0, 45) == 30.0
    assert lp.held_to(None, 45) == 45.0 and lp.held_to(90, None) == 90.0
    assert lp.held_to(None, 0) is None and lp.held_to(None, True) is None, "a box that is not a positive number is none"


def test_a_boxed_row_neither_grows_after_a_timeout_nor_rises_with_the_p90_where_an_unboxed_row_does():
    lp = _load("latency_plan")
    stats = {M: {"ok": _ok(58, 12), "timeouts": [NOW - 100, NOW - 200, NOW - 300], "median24": 7.8, "n24": 500, "p90_24": 61.9}}
    boxed = {"model_list": [_row("code", M, 45, base=45, at=NOW - 1800, box=45, cut=0.14)]}
    plain = {"model_list": [_row("code", M, 45, base=45, at=NOW - 1800)]}
    lp.adapt_cfg(boxed, stats, NOW)
    lp.adapt_cfg(plain, stats, NOW)
    assert boxed["model_list"][0]["litellm_params"]["timeout"] == 45, "the row stays cut where the planner cut it"
    assert plain["model_list"][0]["litellm_params"]["timeout"] > 45, "the same evidence moves a row that has no box (the rule the box is the exception to)"
    assert boxed["model_list"][0]["model_info"]["adapt"]["box"] == 45


def test_a_boxed_row_found_above_its_box_is_brought_back_to_it():
    lp = _load("latency_plan")
    cfg = {"model_list": [_row("code", M, 120, base=45, at=NOW - 1800, box=45)]}
    report = lp.adapt_cfg(cfg, {M: {"ok": _ok(8, 12), "timeouts": [], "median24": 8.0, "n24": 500, "p90_24": 20.0}}, NOW)
    assert cfg["model_list"][0]["litellm_params"]["timeout"] == 45 and report["timeouts"] == [("code", M, 120, 45)]


def test_a_regenerated_lane_row_takes_the_box_the_planner_wrote_and_drops_the_one_it_no_longer_writes():
    lp = _load("latency_plan")
    # the previous row ran at the lane's timeout with a slow mark; the new row is the planner's boxed head
    old = {"model_list": [_row("code", M, 120, base=120, at=NOW, slow=True, flag_at=NOW, p90=70.0)]}
    before = lp.snapshot(old)
    fresh = {"model_list": [_row("code", M, 45, base=45, box=45, cut=0.14)]}
    assert lp.restore(fresh, before) == 1
    row = fresh["model_list"][0]
    assert row["litellm_params"]["timeout"] == 45, "the carried 120 s is not put back over the box"
    assert row["model_info"]["adapt"]["box"] == 45 and row["model_info"]["adapt"]["slow"] is True and row["model_info"]["adapt"]["cut"] == 0.14
    # the next plan does not box it any more: the row starts from its own timeout, with nothing of the box left
    before = lp.snapshot(fresh)
    unboxed = {"model_list": [_row("code", M, 120)]}
    assert lp.restore(unboxed, before) == 1
    row = unboxed["model_list"][0]
    assert row["litellm_params"]["timeout"] == 120 and "box" not in row["model_info"]["adapt"] and "cut" not in row["model_info"]["adapt"]
    assert row["model_info"]["adapt"]["slow"] is True, "the rest of the row's state is carried as before"


# --- the gateway reads the box live and stamps every cut --------------------------------------------------------------

def _config(tmp_path, rows):
    import yaml
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({"model_list": rows}), encoding="utf-8")
    return str(path)


def test_the_live_timeout_reader_knows_the_boxes_of_the_config_and_names_a_cut_only_at_the_box(tmp_path, monkeypatch):
    live = _load("live_timeout")
    rows = [_row("code", "p/boxed", 45, base=45, box=45), _row("code-fb1", "p/plain", 120, base=120), _row("code-fb2", "p/odd", 30, box=0)]
    monkeypatch.setattr(live, "CONFIG", _config(tmp_path, rows))
    assert live.row_timeout("code", "p/boxed", now=1000.0) == 45
    assert live.boxes_of({"model_list": rows}) == {("code", "p/boxed"): 45.0}
    assert live.box_cut("code", "p/boxed", 45) == {"model": "p/boxed", "seconds": 45}
    assert live.box_cut("code", "p/boxed", 30) is None, "a timeout the chain's budget shortened is not a cut of the box"
    assert live.box_cut("code-fb1", "p/plain", 120) is None and live.box_cut("code-fb2", "p/odd", 30) is None


class Timeout(Exception):
    def __init__(self, message="", model="", llm_provider=""):
        super().__init__(message)
        self.message = message


def _chain_deadline(monkeypatch):
    fake = types.ModuleType("litellm")
    fake.Timeout = Timeout
    integrations = types.ModuleType("litellm.integrations")
    custom = types.ModuleType("litellm.integrations.custom_logger")
    custom.CustomLogger = type("CustomLogger", (), {})
    router_mod = types.ModuleType("litellm.router")

    class Router:
        async def make_call(self, original_function, *args, **kwargs):
            return await original_function(*args, **kwargs)

        def _get_timeout(self, kwargs, data):
            return kwargs.get("row_timeout")

        def _time_to_sleep_before_retry(self, e, *args, **kwargs):
            return 0.0

        async def async_function_with_fallbacks_common_utils(self, e, *args, **kwargs):
            return None

    router_mod.Router = Router
    fake.integrations, fake.router = integrations, router_mod
    for name, module in (("litellm", fake), ("litellm.integrations", integrations), ("litellm.integrations.custom_logger", custom),
                         ("litellm.router", router_mod)):
        monkeypatch.setitem(sys.modules, name, module)
    return conftest._load_module_from_path(os.path.join(CORE, "chain_deadline.py"), "chain_deadline", {"CHAIN_DEADLINE_SECONDS": "600"}), Router


def test_a_link_cut_at_its_box_is_stamped_on_the_request_so_the_answering_row_carries_it(monkeypatch, tmp_path, capsys):
    module, Router = _chain_deadline(monkeypatch)
    rows = [_row("code", "p/boxed", 45, base=45, box=45), _row("code-fb1", "p/next", 120, base=120)]
    monkeypatch.setattr(module.live_timeout, "CONFIG", _config(tmp_path, rows))
    monkeypatch.setattr(module.live_timeout, "_stamp", None)
    monkeypatch.setattr(module.live_timeout, "_checked", 0.0)
    router = Router()
    meta = {"spend_logs_metadata": {"room": "r"}}                       # one request: the same nested dict at every attempt, as litellm's fallbacks keep it

    async def attempt(group, model, fails):
        async def deployment(**kw):
            timeout = router._get_timeout(kw, {"timeout": 45 if group == "code" else 120})
            if fails:
                raise Timeout("Request timed out")
            return timeout
        kw_meta = dict(meta, deployment_model_name=group, deployment=model)       # a fallback copies the metadata one level deep
        try:
            return await router.make_call(deployment, model=group, metadata=kw_meta, row_timeout=45 if group == "code" else 120)
        except Timeout:
            return None

    assert asyncio.run(attempt("code", "p/boxed", fails=True)) is None
    assert asyncio.run(attempt("code-fb1", "p/next", fails=False)) == 120
    assert meta["spend_logs_metadata"]["rig_box_cuts"] == [{"model": "p/boxed", "seconds": 45}]
    assert meta["spend_logs_metadata"]["room"] == "r" and "rig_link_start" in meta["spend_logs_metadata"]
    assert capsys.readouterr().err.count("box-cut: group=code model=p/boxed timeout=45") == 1


def test_no_stamp_for_an_answer_inside_the_box_a_row_with_no_box_or_a_cut_the_chains_budget_made(monkeypatch, tmp_path, capsys):
    module, Router = _chain_deadline(monkeypatch)
    rows = [_row("code", "p/boxed", 45, base=45, box=45), _row("code-fb1", "p/next", 120, base=120)]
    monkeypatch.setattr(module.live_timeout, "CONFIG", _config(tmp_path, rows))
    monkeypatch.setattr(module.live_timeout, "_stamp", None)
    monkeypatch.setattr(module.live_timeout, "_checked", 0.0)
    router = Router()

    def run(group, model, fails, row_timeout):
        meta = {"spend_logs_metadata": {}}

        async def deployment(**kw):
            router._get_timeout(kw, {"timeout": row_timeout})
            if fails:
                raise Timeout("Request timed out")
            return "ok"
        try:
            asyncio.run(router.make_call(deployment, model=group, metadata=dict(meta, deployment_model_name=group, deployment=model), row_timeout=row_timeout))
        except Timeout:
            pass
        return meta["spend_logs_metadata"]

    assert "rig_box_cuts" not in run("code", "p/boxed", fails=False, row_timeout=45), "answered inside the box"
    assert "rig_box_cuts" not in run("code-fb1", "p/next", fails=True, row_timeout=120), "a row with no box: a plain timeout"
    assert "box-cut:" not in capsys.readouterr().err


# --- model-reliability counts what the planner reads ---------------------------------------------------------------------

def test_model_reliability_counts_the_calls_over_each_cut_the_planner_may_give_and_the_cuts_the_chain_made():
    script = open(os.path.join(CORE, "model-reliability"), encoding="utf-8").read()
    settings = open(os.path.join(CORE, "modelplan", "settings.py"), encoding="utf-8").read()
    shell = re.search(r'BOX_GRID=\$\{BOX_GRID:-"([0-9 ]+)"\}', script)
    grid = re.search(r"^TIMEBOX_GRID = \(([0-9, ]+)\)", settings, re.M)
    assert shell and grid, "the grid is written in both places"
    assert [int(x) for x in shell.group(1).split()] == [int(x) for x in grid.group(1).split(",") if x.strip()], \
        "the cuts the SQL counts are the cuts the planner may choose from"
    for word in ("'over'", "'short'", "'long'", "'cuts'", "rig_box_cuts", "'p90'"):
        assert word in script, "the latency record carries %s" % word


# --- one number per lane: the degraded flag reads the floor the plan admits by -------------------------------------------

def test_there_is_no_second_bar_for_the_degraded_flag_beside_the_lane_floor():
    for name in ("settings.py", "served.py", "moves.json"):
        text = open(os.path.join(CORE, "modelplan", name), encoding="utf-8").read()
        assert "SERVED_MIN_RATING" not in text, "%s still names the constant the flag used to read" % name


@pytest.mark.parametrize("floor, rating, flagged", [(40.2, 44.6, False), (40.2, 39.9, True), (57.0, 55.3, True), (57.0, 57.0, False), (0, 11.0, False)])
def test_a_lane_is_degraded_when_what_serves_it_is_under_its_own_floor(tmp_path, floor, rating, flagged):
    m = conftest.load_model_plan(tmp_path)
    import lane_served
    tier = {"want": "speed", "request_tokens": 70000, "rating_category": "agentic", "min_quality": floor}
    pol = {"enabled": ["nim"], "paid": {}, "paid_tiers": [], "paid_fallback_only": [], "require_tool_calls": [], "midchain_unsafe": [],
           "capacity": {}, "model_capacity": {}, "local_floor": "qwen3:4b", "chain_depth": 6, "deny": {}, "tiers": {"code": tier}}
    head = {"provider": "nim", "id": "acme/head-model", "quality": 70.0, "context": 200000, "latency": 900, "capacity": 5000, "free": True,
            "tool_call": True, "bench": None, "checked": None, "price_in": 0.0, "price_out": 0.0, "probe_slow": False, "categories": {"agentic": 80.0}}
    server = dict(head, id="acme/serving-model", categories={"agentic": rating})
    summary = lane_served.summarise([("code", "nvidia_nim/acme/serving-model", 90, 90), ("code", "nvidia_nim/acme/head-model", 10, 40)])
    out = m.lane_degraded({"code": [head, server]}, pol, served=summary, models=[head, server])
    assert ("code" in out) is flagged, out
    if flagged:
        assert "under the lane floor %g" % floor in out["code"] and "rated %.1f" % rating in out["code"]
