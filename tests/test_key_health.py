"""A provider whose KEY is refused is found from its answers, said once, shown on the card and left out of the plan.

Measured 2026-10-17: the OpenCode Go key expired (HTTP 401 `api_key_expired`) and the replacement answered 403 "This API key can't
call models"; the gateway fell back to other providers, `providers-state.json` kept the provider "working", and no notice was sent.
`key_health` is the one table that classifies a refusal; `provider-state` publishes the verdict as the state `key_invalid`, sends the
one notice per episode and clears it on an answer or a new key; the panel words it; `model-plan` leaves the provider out.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import time
import types

import pytest

import conftest
from rigcore.panel import provider_state as ps
from test_gateway_paid_free_audit import _spent_world
from test_spent_provider_is_in_no_chain import _routes

LITELLM = conftest.GATEWAY_DIR
if LITELLM not in sys.path:
    sys.path.insert(0, LITELLM)
import key_health as kh                                    # noqa: E402

EXPIRED = ('{"error":{"type":"authentication_error","code":"api_key_expired","message":"This API key has expired. '
           'Create a new API key in OpenCode Console ..."}}')
CANT_CALL = '{"type":"permission_error","message":"This API key can\'t call models"}'
FREE_TIER = '{"type":"FreeTierError","message":"This model is not available on the free tier. Add a payment method to use it."}'
PER_MODEL = '{"error":{"type":"permission_error","message":"You do not have access to the model gpt-x"}}'
OWN_401 = "Authentication Error, Invalid proxy server token passed. Received API Key = sk-...U0aQ"
NOT_SUPPORTED = "litellm.AuthenticationError: AuthenticationError: OpenAIException - Model muse-spark-1.2 is not supported"
VIRTUAL_KEY = "401: LiteLLM Virtual Key expected. Received=****, expected to start with 'sk-'."
LANE_403 = "403: {'error': \"the lane `lead` is the presiding service for single-shot planning\"}"


# ------------------------------------------------------------------------------------------------ the table

def test_the_two_real_refusals_are_the_key_and_the_per_model_ones_are_not():
    assert kh.classify(401, EXPIRED) == "api_key_expired"
    assert kh.classify(403, CANT_CALL) == "key_cannot_call_models"
    assert kh.classify(None, "Error code: 403 - " + CANT_CALL) == "key_cannot_call_models", "the status is read from the text when the hook has none"
    assert kh.classify(401, "no reason given") == "unauthorized", "a bare 401 is about who is asking"
    assert kh.classify(403, FREE_TIER) is None, "a FreeTierError says the model is not on the tier, not that the key is bad"
    assert kh.classify(403, PER_MODEL) is None
    assert kh.classify(403, "forbidden") is None, "a bare 403 names nothing: not enough"
    assert kh.classify(429, EXPIRED) is None and kh.classify(500, CANT_CALL) is None, "only 400/401/403 are key refusals"
    assert kh.classify(401, OWN_401) is None and kh.classify(403, LANE_403) is None, "the gateway's own refusals are not a provider's"
    assert kh.classify(401, VIRTUAL_KEY) is None, "a caller's wrong gateway key is not a provider's key"
    assert kh.classify(401, NOT_SUPPORTED) is None, "litellm's class name AuthenticationError wraps a model refusal as well"
    assert kh.classify(401, "litellm.AuthenticationError: OpenAIException - Incorrect API key provided: sk-abc") == "invalid_api_key"
    assert kh.classify(403, '{"error":{"code":"insufficient_quota","message":"The key has no quota"}}') == "insufficient_quota"
    assert kh.classify(403, '{"error":{"code":"insufficient_quota","message":"billing hard limit"}}') is None


def test_the_error_text_kept_has_no_key_in_it():
    text = kh.trim('Bearer abc123 sk-0123456789abcdefghijklmnop api_key=zzz ' + "a" * 40)
    assert "abc123" not in text and "sk-0123" not in text and "zzz" not in text and "a" * 30 not in text
    assert kh.message_of(EXPIRED).startswith("This API key has expired")
    assert kh.fingerprint("secret-value") != "secret-value" and len(kh.fingerprint("secret-value")) == 12 and kh.fingerprint("") == ""


# ------------------------------------------------------------------------------------------------ the episode

def test_three_refusals_in_half_an_hour_with_no_success_between_open_the_episode():
    rows = {}
    assert [kh.note_failure(rows, "b", "k1", "api_key_expired", EXPIRED, 1000 + i) for i in range(3)] == [False, False, True]
    assert kh.invalid(rows["b"]) and rows["b"]["code"] == "api_key_expired" and rows["b"]["error"].startswith("This API key has expired")
    assert kh.note_failure(rows, "b", "k1", "api_key_expired", EXPIRED, 1010) is False, "the episode opens once"


def test_two_refusals_or_three_far_apart_open_nothing_and_a_success_ends_the_count():
    rows = {}
    kh.note_failure(rows, "b", "k1", "unauthorized", "x", 0)
    kh.note_failure(rows, "b", "k1", "unauthorized", "x", 10)
    assert not kh.invalid(rows["b"])
    kh.note_failure(rows, "b", "k1", "unauthorized", "x", 10 + kh.WINDOW_S + 5)
    assert not kh.invalid(rows["b"]), "the first two fell out of the window"
    other = {}
    for t in (0, 5):
        kh.note_failure(other, "b", "k1", "unauthorized", "x", t)
    assert kh.note_success(other, "b") is True
    kh.note_failure(other, "b", "k1", "unauthorized", "x", 9)
    assert not kh.invalid(other["b"]), "a success between: the count starts again"
    assert kh.note_success({}, "b") is False


def test_the_episode_outlives_the_window_and_ends_on_a_success_or_a_new_key():
    rows = {}
    for t in (0, 1, 2):
        kh.note_failure(rows, "b", "k1", "unauthorized", "x", t)
    assert kh.invalid(rows["b"]), "a dropped provider gets no calls: the window must not clear it"
    assert kh.forget_changed(rows, "b", ["k1"]) is False and kh.invalid(rows["b"])
    assert kh.forget_changed(rows, "b", ["k2"]) is True and "b" not in rows, "the key was replaced"
    kh.note_failure(rows, "b", "k1", "unauthorized", "x", 0)
    kh.note_failure(rows, "b", "k2", "unauthorized", "x", 1)
    assert rows["b"]["key"] == "k2" and len(rows["b"]["fails"]) == 1, "a failure under another key starts a new row"
    assert kh.note_failure({}, "b", "k1", "unauthorized", "x", 0, decisive=True) is True, "a direct probe with only this key is decisive"


# ------------------------------------------------------------------------------------------------ the gateway hook

def _gate(tmp_path, monkeypatch):
    monkeypatch.setenv("KEY_HEALTH_FILE", str(tmp_path / "key-health.json"))
    monkeypatch.setenv("QUOTA_GATE_DIR", str(tmp_path))
    monkeypatch.setenv("QUOTA_GATE_HOLDS_FILE", str(tmp_path / "holds.json"))
    spec = importlib.util.spec_from_file_location("t_quota_gate_keys", os.path.join(LITELLM, "quota_gate.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.HOLDS.clear()
    module.plan_limits.FILE = str(tmp_path / "model-limits.json")
    return module


def _event(body, status, key="secret-value-1"):
    error = type("AuthError", (Exception,), {})(body)
    error.status_code = status
    return {"exception": error, "traceback_exception": "", "model": "openai/glm-5",
            "litellm_params": {"model": "openai/glm-5", "api_base": "https://opencode.ai/zen/go/v1", "api_key": key}}


def test_the_gateways_hook_counts_the_key_refusals_the_fallback_hid_and_a_success_clears_them(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    basket = gate.provider_map.basket_of_params(_event("x", 401)["litellm_params"])
    assert basket, "the registry knows the endpoint"
    for _ in range(3):
        gate.handler._learn_from_failure(_event(EXPIRED, 401))
    row = gate.key_health.load()[basket]
    assert gate.key_health.invalid(row) and row["code"] == "api_key_expired" and row["key"] == kh.fingerprint("secret-value-1")
    stored = open(tmp_path / "key-health.json", encoding="utf-8").read()
    assert "secret-value-1" not in stored, "the key itself is never stored"
    gate.handler._release_on_success({"litellm_params": _event("x", 401)["litellm_params"], "model": "openai/glm-5"})
    assert basket not in gate.key_health.load(), "the first answer ends the episode"


def test_the_hook_ignores_a_model_refusal_a_429_and_a_keyless_call(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    for _ in range(4):
        gate.handler._learn_from_failure(_event(FREE_TIER, 403))
        gate.handler._learn_from_failure(_event(EXPIRED, 429))
        gate.handler._learn_from_failure(_event(EXPIRED, 401, key=""))
    assert gate.key_health.load() == {}


# ------------------------------------------------------------------------------------------------ provider-state

def _state_tool(tmp_path, monkeypatch, probe):
    monkeypatch.setenv("KEY_HEALTH_FILE", str(tmp_path / "key-health.json"))
    loader = importlib.machinery.SourceFileLoader("t_provider_state_keys", os.path.join(LITELLM, "provider-state"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    tool = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = tool
    spec.loader.exec_module(tool)
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"providers": [{"id": "acme", "env": ["ACME_KEY"], "api_base": "https://acme.example/v1"}]}))
    envfile = tmp_path / ".env"
    envfile.write_text("ACME_KEY=first-secret\n")
    notices = tmp_path / "notices.log"
    stub = tmp_path / "rig-notify"
    stub.write_text('#!/bin/sh\necho "$@" >> "%s"\n' % notices)
    stub.chmod(0o755)
    monkeypatch.setenv("FREE_LLM_NOTIFY", str(stub))              # the hook the notice goes through (lib/notify.py)
    monkeypatch.setenv("FREE_LLM_ETC", str(tmp_path / "no-etc"))
    for name, value in (("REGISTRY", str(registry)), ("ENV_FILE", str(envfile)), ("OUT", str(tmp_path / "providers-state.json"))):
        monkeypatch.setattr(tool, name, value)
    for name, value in (("policy_doc", lambda: {}), ("tools_by_basket", lambda: {}), ("catalogue_counts", lambda: {"acme": 3}),
                        ("spend_today", lambda: ({"acme": {"calls": 10, "failed": 2, "last_error": "HTTP 401"}}, "")),
                        ("spent_providers", lambda now: {}), ("recommended", lambda *a: None), ("catalogue_ids_for", lambda b: ["m"]),
                        ("probe_full", probe)):
        monkeypatch.setattr(tool, name, value)
    monkeypatch.setattr(tool.quota_state, "load", lambda: {})
    monkeypatch.setattr(tool.lane_policy, "fact_stores", lambda: {})
    monkeypatch.setattr(sys, "argv", ["provider-state"])
    return tool, envfile, notices


def _run(tool, tmp_path):
    assert tool.main() == 0
    return json.load(open(tmp_path / "providers-state.json", encoding="utf-8"))["providers"]["acme"]


def _gateway_saw_refusals(tool, key, at=None):
    at = time.time() - 10 if at is None else at
    tool.key_health.update(lambda rows: [tool.key_health.note_failure(rows, "acme", kh.fingerprint(key), "api_key_expired", EXPIRED, at + i)
                                         for i in range(3)])


def test_a_provider_the_gateway_calls_working_is_key_invalid_once_the_hook_counted_its_refusals_and_the_owner_is_told_once(tmp_path, monkeypatch, capsys):
    answers = {"probe": (False, "HTTP 401", (401, EXPIRED))}
    tool, _env, notices = _state_tool(tmp_path, monkeypatch, lambda *a: answers["probe"])
    assert _run(tool, tmp_path)["state"] == "working", "control: 10 calls, 2 failed, no refusal counted yet"
    assert not notices.exists()
    _gateway_saw_refusals(tool, "first-secret")
    row = _run(tool, tmp_path)
    assert row["state"] == "key_invalid" and row["answers"] is False and row["calls"] == 10
    assert row["key_error"]["code"] == "api_key_expired" and "expired" in row["last_error"]
    for _ in range(3):
        _run(tool, tmp_path)
    lines = notices.read_text().splitlines()
    assert len(lines) == 1, "one urgent notice for the whole episode: %s" % lines
    assert lines[0].startswith("--quiet --source key-health --urgent") and "provider acme: its key is rejected (api_key_expired" in lines[0]
    assert "replace it on the providers page" in lines[0] and "first-secret" not in lines[0] + json.dumps(row)


def test_the_state_clears_on_the_first_answer_and_a_later_refusal_is_a_new_episode(tmp_path, monkeypatch, capsys):
    answers = {"probe": (False, "HTTP 401", (401, EXPIRED))}
    tool, _env, notices = _state_tool(tmp_path, monkeypatch, lambda *a: answers["probe"])
    _gateway_saw_refusals(tool, "first-secret")
    assert _run(tool, tmp_path)["state"] == "key_invalid"
    answers["probe"] = (True, "answered: ready", None)
    assert _run(tool, tmp_path)["state"] == "working" and tool.key_health.load() == {}, "the probe was answered: the episode is over"
    assert len(notices.read_text().splitlines()) == 1
    _gateway_saw_refusals(tool, "first-secret")
    answers["probe"] = (False, "HTTP 401", (401, EXPIRED))
    assert _run(tool, tmp_path)["state"] == "key_invalid"
    assert len(notices.read_text().splitlines()) == 2, "a new episode is a new notice"


def test_a_new_key_ends_the_episode_and_the_replacement_that_is_refused_too_is_a_new_one(tmp_path, monkeypatch, capsys):
    answers = {"probe": (False, "HTTP 403", (403, CANT_CALL))}
    tool, env, notices = _state_tool(tmp_path, monkeypatch, lambda *a: answers["probe"])
    _gateway_saw_refusals(tool, "first-secret")
    assert _run(tool, tmp_path)["state"] == "key_invalid"
    env.write_text("ACME_KEY=second-secret\n")
    answers["probe"] = (True, "answered: ready", None)
    assert _run(tool, tmp_path)["state"] == "working", "the new key answers: nothing is held against it"
    env.write_text("ACME_KEY=third-secret\n")
    answers["probe"] = (False, "HTTP 403", (403, CANT_CALL))
    _gateway_saw_refusals(tool, "third-secret")
    row = _run(tool, tmp_path)
    assert row["state"] == "key_invalid" and row["key_error"]["code"] == "key_cannot_call_models"
    assert len(notices.read_text().splitlines()) == 2


def test_a_probe_refused_for_a_model_tier_flags_no_key(tmp_path, monkeypatch, capsys):
    tool, _env, notices = _state_tool(tmp_path, monkeypatch, lambda *a: (False, "HTTP 403", (403, FREE_TIER)))
    monkeypatch.setattr(tool, "spend_today", lambda: ({}, ""))
    assert _run(tool, tmp_path)["state"] == "failing" and not notices.exists() and tool.key_health.load() == {}


def test_a_provider_with_no_traffic_whose_probe_is_refused_for_its_key_is_flagged_at_once(tmp_path, monkeypatch, capsys):
    tool, _env, notices = _state_tool(tmp_path, monkeypatch, lambda *a: (False, "HTTP 403", (403, CANT_CALL)))
    monkeypatch.setattr(tool, "spend_today", lambda: ({}, ""))
    row = _run(tool, tmp_path)
    assert row["state"] == "key_invalid" and len(notices.read_text().splitlines()) == 1


def test_an_episode_nothing_refreshes_expires_so_real_traffic_tests_the_key_again(tmp_path, monkeypatch, capsys):
    tool, _env, notices = _state_tool(tmp_path, monkeypatch, lambda *a: (None, "", None))      # a provider whose probe cannot run
    _gateway_saw_refusals(tool, "first-secret")
    assert _run(tool, tmp_path)["state"] == "key_invalid", "fresh: held while the TTL has not passed"
    assert kh.expired(tool.key_health.load()["acme"], time.time()) is False
    _gateway_saw_refusals(tool, "first-secret", at=time.time() - kh.EPISODE_TTL_S - 100)
    assert kh.expired(tool.key_health.load()["acme"], time.time()) is True
    assert _run(tool, tmp_path)["state"] == "working" and tool.key_health.load() == {}, "the row is dropped: the planner may route to it again"
    _gateway_saw_refusals(tool, "first-secret")
    assert _run(tool, tmp_path)["state"] == "key_invalid", "a key that is still bad reopens within three refusals"


def test_a_refused_probe_keeps_the_episode_fresh_while_a_probe_that_cannot_run_does_not(tmp_path, monkeypatch, capsys):
    tool, _env, _notices = _state_tool(tmp_path, monkeypatch, lambda *a: (False, "HTTP 403", (403, CANT_CALL)))
    _gateway_saw_refusals(tool, "first-secret", at=time.time() - kh.EPISODE_TTL_S + 60)
    assert _run(tool, tmp_path)["state"] == "key_invalid"
    assert kh.expired(tool.key_health.load()["acme"], time.time() + 3600) is False, "the probe refused the key again: last was refreshed"


@pytest.mark.parametrize("status,body,cleared", [
    (429, "rate limit exceeded", True), (503, "upstream down", True), (402, "payment required", True), (404, '{"error":"model not found"}', True),
    (403, FREE_TIER, True), (403, CANT_CALL, False), (401, EXPIRED, False)])
def test_a_probe_refusal_that_is_not_about_the_key_means_the_key_was_accepted(tmp_path, monkeypatch, capsys, status, body, cleared):
    tool, _env, _notices = _state_tool(tmp_path, monkeypatch, lambda *a: (False, "HTTP %s" % status, (status, body)))
    _gateway_saw_refusals(tool, "first-secret")
    assert (_run(tool, tmp_path)["state"] != "key_invalid") is cleared


def test_a_probe_that_got_no_answer_at_all_changes_nothing(tmp_path, monkeypatch, capsys):
    tool, _env, _notices = _state_tool(tmp_path, monkeypatch, lambda *a: (False, "timed out", None))
    _gateway_saw_refusals(tool, "first-secret")
    assert _run(tool, tmp_path)["state"] == "key_invalid"


def test_a_partial_install_without_key_health_cannot_kill_provider_state(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "key_health", None)           # the import raises ImportError
    tool, _env, notices = _state_tool(tmp_path, monkeypatch, lambda *a: (False, "HTTP 401", (401, EXPIRED)))
    assert tool.key_health is None
    assert _run(tool, tmp_path)["state"] == "working" and not notices.exists()
    monkeypatch.setattr(sys, "argv", ["provider-state", "--keys"])
    assert tool.main() == 1


# ------------------------------------------------------------------------------------------------ the card

def test_the_card_says_the_key_is_rejected_whatever_else_is_true_of_the_provider():
    row = dict(state="key_invalid", key_present=True, in_catalogue=12, calls=800, failed=13, seen=True, enabled=True,
               last_error="key rejected (api_key_expired): This API key has expired.",
               quota={"spent": True, "spent_until": 2 * 10 ** 9})
    got = ps.provider_view(row, now=1.0)
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("gaveup", "key_invalid", True)
    assert "api_key_expired" in got["reason"]["vars"]["error"]
    page = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "pages", "providers.html"), encoding="utf-8").read()
    assert page.count('why_key_invalid: "') == 2, "the card has its words in both languages"
    assert "rejects its key" in page.split('why_key_invalid: "')[2].split('"')[0]


# ------------------------------------------------------------------------------------------------ the planner

def _state_world(monkeypatch, verdict):
    """The planner loads fresh for every run (`conftest.load_model_plan`); its providers-state is written there from `verdict`
    (`{"state": ..., "code": ...}`, or None for no file), as `provider-state` publishes it."""
    real = conftest.load_model_plan

    def load(tmp_path, env=None):
        module = real(tmp_path, env)
        if verdict:
            row = {"basket": "opencode-go", "state": verdict["state"], "key_error": {"code": verdict["code"]}, "last_error": verdict.get("error", "")}
            with open(module.PROVIDER_STATE_FILE, "w", encoding="utf-8") as handle:
                json.dump({"version": 1, "providers": {"opencode": row}}, handle)
        return module
    monkeypatch.setattr(conftest, "load_model_plan", load)


def test_the_planner_leaves_a_key_invalid_provider_out_of_every_lane_until_it_is_cleared(tmp_path, monkeypatch, capsys):
    _state_world(monkeypatch, None)
    _module, cfg, _out = _spent_world(tmp_path, monkeypatch, capsys, "clean", 10.0)
    assert _routes(cfg, "glm-x"), "control: with no verdict the subscription's model is planned (it is paid: the paid switch is on)"
    _state_world(monkeypatch, {"state": "key_invalid", "code": "api_key_expired"})
    module, cfg, out = _spent_world(tmp_path, monkeypatch, capsys, "invalid", 10.0)
    assert _routes(cfg, "glm-x") == [], "a provider that refuses its key is in no lane, the paid switch does not bring it back"
    assert module.failing_providers() == {"opencode-go": "its key is rejected (api_key_expired)"}
    assert _routes(cfg, "free-"), "the lanes are still served by the providers that work"
    _state_world(monkeypatch, {"state": "failing", "code": "", "error": "HTTP 403"})
    _module, cfg, _out = _spent_world(tmp_path, monkeypatch, capsys, "off-plan", 10.0)
    assert _routes(cfg, "glm-x"), "a subscription answering 403 to an off-plan probe model is failing, not key_invalid: it stays planned"
    _state_world(monkeypatch, {"state": "working", "code": ""})
    _module, cfg, _out = _spent_world(tmp_path, monkeypatch, capsys, "cleared", 10.0)
    assert _routes(cfg, "glm-x"), "the state cleared: the next plan places it again"
