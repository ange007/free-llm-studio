"""Tier 2: the whole path of "this lane has no free link", with real files at every hop and no stub in between.

quota_gate (the gateway's proxy) holds a 429 and publishes it -> `model-cooldowns` joins it to the router's config -> the snapshot a
`usage.json` carries -> the real rig-autodispatch tick reads that snapshot, refuses, and writes `last.json` -> the real review-server's
`/api/now` answers with the Ukrainian line. Nothing touches a host.
"""
import importlib.util
import json
import os
import time

import pytest
import yaml

from conftest import get_json, root_conftest

LITELLM = os.path.join(root_conftest.REPO_ROOT, "core", "litellm")
DAY = 20 * 3600


def _gate(tmp_path):
    spec = importlib.util.spec_from_file_location("t2_quota_gate", os.path.join(LITELLM, "quota_gate.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.HOLDS_FILE = str(tmp_path / "run" / "holds.json")
    module.QUOTA_FILE = str(tmp_path / "none-quota-state.json")
    module.POLICY_FILE = str(tmp_path / "none-providers.yaml")
    module.PROVIDER_STATE_FILE = str(tmp_path / "none-state.json")
    module.STATE_FILE = str(tmp_path / "none-replan.json")
    module.HOLDS.clear()
    return module


def _config(tmp_path):
    model_list = [
        {"model_name": "plan", "litellm_params": {"model": "nvidia_nim/z-ai/glm-5.3", "api_key": "os.environ/NVIDIA_NIM_API_KEY"}},
        {"model_name": "plan", "litellm_params": {"model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b",
                                                     "api_key": "os.environ/NVIDIA_NIM_API_KEY"}},
    ]
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({"model_list": model_list, "router_settings": {"fallbacks": []}}), encoding="utf-8")
    return str(path)


def _snapshot(tmp_path, gate, config):
    cooldowns = root_conftest._load_module_from_path(os.path.join(LITELLM, "model-cooldowns"), "t2_model_cooldowns", {})
    cooldowns.quota_gate_module = lambda: gate
    cooldowns.proxy_pids = lambda: {os.getpid()}
    cooldowns.CONFIG = config
    usage = {"version": 2, "written": time.time(), "allowances": [{"provider": "nim", "free": True, "day_capacity": 100, "percent": 95.0}],
             "limits": {"purse": {}, "rows": []}, "cooldowns": {"known": True, "lanes_out": {}, "holds": cooldowns.read_holds()}}
    path = tmp_path / "usage.json"
    path.write_text(json.dumps(usage), encoding="utf-8")
    return str(path)


def _hold(gate, monkeypatch, model, seconds):
    """The 429 itself: the proxy's own hold path, the way a real failure reaches it."""
    monkeypatch.setenv("NVIDIA_NIM_API_KEY", "k-tier2-1")
    pool = gate.pool_of("nvidia_nim", model, "k-tier2-1")
    gate.hold_on_429(pool, time.time(), time.time() + seconds)
    gate.publish_holds()


@pytest.fixture
def scheduler(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    ad = root_conftest.load_autodispatch(tmp_path)
    rs.AUTODISPATCH_STATE = str(tmp_path / "autodispatch-state")
    return ad, base_url, tmp_path


def _tick(ad, usage, capsys):
    ad.USAGE_MIRROR = usage
    ad.last_dispatch_age_min = lambda: None
    ad.lane_paused = lambda: (False, "")
    ad.dispatch_lane = lambda: ("plan", "stubbed")
    ad.lane_chain = lambda lane: ([("plan", "nim"), ("plan", "nim")], "two deployments")
    ad.audit_verdicts = lambda: {}
    ad.tell = lambda *args, **kwargs: None
    ad.panel_get = lambda path, timeout=90: {"rows": []} if path.endswith("/rooms") else {}
    capsys.readouterr()
    rc = ad.run(False)
    ad.write_last(rc)
    return capsys.readouterr().out


def test_a_lane_whose_every_link_is_held_for_a_day_refuses_and_the_page_says_why_in_ukrainian(scheduler, monkeypatch, capsys):
    ad, base_url, tmp_path = scheduler
    gate = _gate(tmp_path)
    _hold(gate, monkeypatch, "z-ai/glm-5.3", DAY)
    _hold(gate, monkeypatch, "nvidia/nemotron-3-super-120b-a12b", DAY)
    out = _tick(ad, _snapshot(tmp_path, gate, _config(tmp_path)), capsys)
    assert "refusing: lane plan has no link a room could start on" in out and "day left" not in out
    last = json.loads((tmp_path / "autodispatch-state" / "last.json").read_text(encoding="utf-8"))
    assert last["code"] == "lane_held" and last["lane"] == "plan" and len(last["links"]) == 2
    status, body = get_json(base_url, "/api/now")
    assert status == 200, body
    assert body["why"]["code"] == "lane_held" and body["why"]["held"] is True
    assert body["why"]["line"].startswith("У lane plan жодна ланка не може прийняти кімнату зараз:")
    assert "z-ai/glm-5.3: утримується після відмови провайдера (429) до " in body["why"]["line"]
    assert "k-tier2-1" not in json.dumps(body), "no key reaches the page"


def test_the_same_lane_with_one_link_released_opens_even_though_the_declared_capacity_says_95_percent(scheduler, monkeypatch, capsys):
    ad, _base_url, tmp_path = scheduler
    gate = _gate(tmp_path)
    _hold(gate, monkeypatch, "z-ai/glm-5.3", DAY)
    out = _tick(ad, _snapshot(tmp_path, gate, _config(tmp_path)), capsys)
    assert "budget: lane plan reaches nim; 1 of 2 link(s) can take a room now" in out and "refusing: lane plan" not in out


def test_a_short_hold_is_waited_out_by_the_gateway_so_the_lane_opens(scheduler, monkeypatch, capsys):
    ad, _base_url, tmp_path = scheduler
    gate = _gate(tmp_path)
    _hold(gate, monkeypatch, "z-ai/glm-5.3", 60)
    _hold(gate, monkeypatch, "nvidia/nemotron-3-super-120b-a12b", 90)
    out = _tick(ad, _snapshot(tmp_path, gate, _config(tmp_path)), capsys)
    assert "budget: lane plan reaches nim; 2 of 2 link(s) can take a room now" in out


def test_a_gateway_that_has_not_published_is_a_refusal_not_a_free_lane(scheduler, monkeypatch, capsys):
    ad, _base_url, tmp_path = scheduler
    gate = _gate(tmp_path)                                  # nothing published: no holds file at all
    out = _tick(ad, _snapshot(tmp_path, gate, _config(tmp_path)), capsys)
    assert "refusing: the gateway has not said which links it holds" in out
