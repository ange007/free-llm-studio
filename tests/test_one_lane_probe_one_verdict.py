"""Tier 1: whether a lane answers is decided in one place, `tool_probe.lane_probe`, and `model-guard` and `model-repair` only call it.

rig-model-2026-10-07-two-lane-liveness-probes-disagree: the guard (75 s) called a head at p95 ~205 s "slow" because the planner had
seen it answering; the repair (20 s) logged `BAD 20.1s timed out` for the same head. One fixture must give one verdict from both,
and the patience must come from the head's measured latency, not from a constant per tool.
"""
import json
import os
import socket
import sys
import time

import pytest

import conftest
sys.path.insert(0, conftest.GATEWAY_DIR)
import tool_probe                                              # noqa: E402

LITELLM = conftest.GATEWAY_DIR
GUARD = os.path.join(LITELLM, "model-guard")
REPAIR = os.path.join(LITELLM, "model-repair")
HEAD = "prov/slow-head"
STORE_ENVS = ("RELIABILITY_FILE", "ANSWER_SEEN_FILE", "PROBE_FILE")


class Reply:
    def __init__(self, message, served="prov/answering"):
        self.body, self.headers = {"choices": [{"message": message}]}, {"x-litellm-model-name": served}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, *a):
        return json.dumps(self.body).encode()


def good_call():
    return {"tool_calls": [{"function": {"name": tool_probe.TOOL_NAME,
                                         "arguments": {f: "x" for f in tool_probe.required_fields()}}}]}


class Gateway:
    """The proxy as the probe sees it: `behaviour` is a message dict, an exception to raise, or a callable."""

    def __init__(self, behaviour):
        self.behaviour, self.timeouts = behaviour, []

    def urlopen(self, request, timeout=None):
        self.timeouts.append(timeout)
        item = self.behaviour() if callable(self.behaviour) else self.behaviour
        if isinstance(item, BaseException):
            raise item
        return Reply(item)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    for name in STORE_ENVS:
        monkeypatch.delenv(name, raising=False)
    config = tmp_path / "config.yaml"
    config.write_text("model_list:\n- model_name: code\n  litellm_params:\n    model: %s\n    weight: 100\n" % HEAD)
    policy = tmp_path / "providers.yaml"
    policy.write_text("{}\n")
    return {"config": str(config), "policy": str(policy), "dir": tmp_path}


def write(rig, name, data):
    (rig["dir"] / name).write_text(json.dumps(data))


def callers(rig, gateway, monkeypatch):
    """`guard(lane)` and `repair(lane)` as each tool calls it, plus the raw `lane_probe`, over the same fake proxy."""
    monkeypatch.setattr(tool_probe.urllib.request, "urlopen", gateway.urlopen)
    ns_guard = conftest.load_symbols_from_script(GUARD, names=["probe"], extra_globals={
        "tool_probe": tool_probe, "CONFIG": rig["config"], "POLICY": rig["policy"], "PROXY": "http://proxy.test",
        "PROBE_TOKENS": 0, "gateway_store": tool_probe.gateway_store})
    ns_repair = conftest.load_symbols_from_script(REPAIR, names=["probe", "why_refused"], extra_globals={
        "tool_probe": tool_probe, "CONFIG": rig["config"], "POLICY": rig["policy"], "PROXY": "http://proxy.test",
        "LAST_REFUSAL": {}, "re": __import__("re"), "time": time, "gateway_store": tool_probe.gateway_store, "provider_map": tool_probe.provider_map})

    def guard(lane, patience=None):
        return ns_guard["probe"](lane, "k")

    def repair(lane, patience=None):
        calls, served, took, detail = ns_repair["probe"](lane, "k", patience)
        return calls, detail

    return guard, repair


FIXTURES = {
    "ok": (lambda: good_call(), True),
    "prose": (lambda: {"content": "Here is how you would edit the file in plain words"}, False),
    "garbage": (lambda: {"content": "<unk><unk><unk><unk><unk><unk><unk><unk>"}, False),
    "dead": (lambda: OSError("Connection refused"), False),
}


@pytest.mark.parametrize("name", sorted(FIXTURES))
def test_one_fixture_gives_the_same_verdict_from_guard_and_repair(rig, monkeypatch, name):
    make, repair_calls = FIXTURES[name]
    guard, repair = callers(rig, Gateway(make), monkeypatch)
    verdict = tool_probe.lane_probe("code", "k", config=rig["config"], policy=rig["policy"], proxy="http://proxy.test")
    assert verdict[0] == name
    assert guard("code")[0] == name
    assert repair("code")[0] is repair_calls


def test_a_timeout_on_a_head_seen_answering_is_slow_from_both(rig, monkeypatch):
    write(rig, "answer-seen.json", {"routes": {HEAD: time.time() - 600}})
    guard, repair = callers(rig, Gateway(socket.timeout("timed out")), monkeypatch)
    verdict, took, served, detail = guard("code")
    assert verdict == "slow" and "answered 10 min ago" in detail
    calls, detail = repair("code")
    assert calls is True and "answered 10 min ago" in detail          # slow is not dead: the repair leaves the lane alone


def test_a_timeout_without_a_sighting_or_with_an_old_one_is_dead_from_both(rig, monkeypatch):
    guard, repair = callers(rig, Gateway(socket.timeout("timed out")), monkeypatch)
    assert guard("code")[0] == "dead" and repair("code")[0] is False
    write(rig, "answer-seen.json", {"routes": {HEAD: time.time() - 25 * 3600}})      # outside the 24 h evidence window
    assert guard("code")[0] == "dead" and repair("code")[0] is False


def test_a_refusal_is_dead_whatever_was_seen_and_the_repair_keeps_its_body(rig, monkeypatch):
    import urllib.error
    import io
    write(rig, "answer-seen.json", {"routes": {HEAD: time.time()}})
    refusal = urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(b'{"limit_source":"upstream_provider_shared_pool"}'))
    guard, repair = callers(rig, Gateway(refusal), monkeypatch)
    assert guard("code")[:1] == ("dead",)
    refusal.fp = io.BytesIO(b"{}")
    assert repair("code")[0] is False


def test_both_callers_wait_the_same_derived_patience(rig, monkeypatch):
    write(rig, "reliability.json", {"_latency": {"deployments": {HEAD: {"n": 80, "p95": 205.0}}}})
    gateway = Gateway(lambda: good_call())
    guard, repair = callers(rig, gateway, monkeypatch)
    guard("code")
    repair("code")
    assert gateway.timeouts == [240, 240]                                  # 1.25 * 205 s, held at the ceiling


def test_patience_comes_from_the_heads_bound_and_measured_tail(rig):
    patience = lambda: tool_probe.lane_patience("code", rig["config"], rig["policy"])      # noqa: E731
    assert patience() == 75                                                # no data: 1.25 x the planner's default 60 s bound
    write(rig, "reliability.json", {"_latency": {"deployments": {HEAD: {"n": 80, "p95": 20.0}}}})
    assert patience() == 75                                                # a fast head never lowers the bound
    write(rig, "reliability.json", {"_latency": {"deployments": {HEAD: {"n": 80, "p95": 100.0}}}})
    assert patience() == 125                                               # a relaxed head is waited for by its own tail
    write(rig, "reliability.json", {"_latency": {"deployments": {HEAD: {"n": 5, "p95": 200.0}}}})
    assert patience() == 75                                                # fewer than 20 calls: the tail is not known
    write(rig, "reliability.json", {"_latency": {"deployments": {HEAD: {"n": 80, "p95": 1000.0}}}})
    assert patience() == 240                                               # ceiling
    open(rig["policy"], "w").write("tiers:\n  code:\n    head_p95_seconds: 10\n")
    write(rig, "reliability.json", {})
    assert patience() == 30                                                # the lane's own bound from the policy, held at the floor
    open(rig["policy"], "w").write("head_p95_seconds: 120\ntiers:\n  code: {}\n")
    assert patience() == 150                                               # the policy-wide bound when the tier states none


def test_the_callers_keep_no_probe_of_their_own():
    for path in (GUARD, REPAIR):
        text = open(path, encoding="utf-8").read()
        for gone in ("def _is_timeout(", "def head_answered_lately(", "def looks_like_text(", "PATIENCE =", "SLOW_SECONDS =",
                     "urlopen(request, timeout=patience", "urlopen(request, timeout=PATIENCE", "/chat/completions"):
            assert gone not in text, "%s still has %s" % (os.path.basename(path), gone)
