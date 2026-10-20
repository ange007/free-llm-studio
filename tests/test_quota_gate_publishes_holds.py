"""quota_gate publishes its holds, and `model-cooldowns` joins them to the router's config (2026-10-04).

The holds live in the proxy's memory; the dispatcher on another host needs "which link of which lane is held until when".
`publish_holds` writes a small JSON file (atomically, on every change, refreshed while requests arrive), `deployment_links` names each
deployment of each alias with what keeps it out, and `model-cooldowns --json` carries that as `holds`. Tier 1: the real files.
"""
import asyncio
import json
import os

import conftest
from test_quota_gate import NIM, NOW, _dep, _gate, _write
from test_quota_gate_hold import GLM_POOL, _env, _failed, _ok


def _published(module):
    with open(module.HOLDS_FILE, encoding="utf-8") as handle:
        return json.load(handle)


def _point(module, tmp_path):
    module.HOLDS_FILE = str(tmp_path / "run" / "holds.json")


def test_a_429_publishes_the_hold_with_names_never_a_key(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    _point(module, tmp_path)
    _env(monkeypatch)
    handler = module.QuotaGate()
    _failed(handler)
    body = _published(module)
    assert body["version"] == 1 and body["pid"] == os.getpid()
    assert [(row["key"], row["model"]) for row in body["holds"]] == [GLM_POOL]
    assert body["holds"][0]["until"] > NOW
    assert "k-test-1" not in json.dumps(body), "the key's value is never written"


def test_a_success_publishes_the_release(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    _point(module, tmp_path)
    _env(monkeypatch)
    handler = module.QuotaGate()
    _failed(handler)
    _ok(handler)
    assert _published(module)["holds"] == []


def test_the_file_is_written_atomically_and_leaves_no_temporary(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    _point(module, tmp_path)
    _env(monkeypatch)
    _failed(module.QuotaGate())
    assert sorted(os.listdir(str(tmp_path / "run"))) == ["holds.json"]


def test_a_script_that_only_imports_the_module_writes_nothing(tmp_path, monkeypatch):
    """model-plan and the probes import quota_gate (and make a handler); only the proxy's filter publishes, so they never clobber it."""
    module = _gate(tmp_path, monkeypatch)
    _point(module, tmp_path)
    module.QuotaGate()
    assert not os.path.exists(module.HOLDS_FILE)


def test_the_proxys_filter_publishes_an_empty_answer_once_a_minute(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    _point(module, tmp_path)
    handler = module.QuotaGate()
    asyncio.run(handler.async_filter_deployments("code", [NIM], None))
    assert _published(module)["holds"] == []
    os.remove(module.HOLDS_FILE)
    module._clock["now"] += 20
    asyncio.run(handler.async_filter_deployments("code", [NIM], None))
    assert not os.path.exists(module.HOLDS_FILE), "inside the minute: no second write"
    module._clock["now"] += 60
    asyncio.run(handler.async_filter_deployments("code", [NIM], None))
    assert _published(module)["holds"] == []


def test_an_unwritable_path_never_breaks_the_hold(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    blocker = tmp_path / "file"
    blocker.write_text("x")
    module.HOLDS_FILE = str(blocker / "holds.json")
    _env(monkeypatch)
    _failed(module.QuotaGate())
    assert module.HOLDS, "the hold itself stands"


# ------------------------------------------------------------------------------------------------ deployment_links

CONFIG = [
    {"model_name": "plan", "litellm_params": {"model": "nvidia_nim/z-ai/glm-5.3", "api_key": "os.environ/NVIDIA_NIM_API_KEY"}},
    {"model_name": "plan", "litellm_params": {"model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b",
                                                 "api_key": "os.environ/NVIDIA_NIM_API_KEY"}},
    {"model_name": "plan-fb1", "litellm_params": {"model": "gemini/gemini-3-flash", "api_key": "os.environ/GEMINI_API_KEY"}},
    {"model_name": "plan-fb2", "litellm_params": {"model": "openrouter/qwen/qwen3-coder:free", "api_key": "os.environ/OPENROUTER_API_KEY"}},
    {"model_name": "plan-fb2", "litellm_params": {"model": "openrouter/anthropic/paid", "api_key": "os.environ/OPENROUTER_API_KEY"}},
]


def test_a_held_pool_marks_only_its_own_deployment(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    holds = [{"key": "NVIDIA_NIM_API_KEY", "model": "z-ai/glm-5.3", "until": NOW + 600, "step": 60}]
    links = module.deployment_links(CONFIG, NOW, holds, spent={})
    assert [r["kind"] for r in links["plan"]] == ["held", ""]
    assert links["plan"][0]["until"] == NOW + 600 and links["plan"][0]["model"] == "z-ai/glm-5.3"
    assert links["plan-fb1"][0]["kind"] == ""


def test_the_same_model_on_another_key_is_not_held(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    holds = [{"key": "NIM_SECOND_API_KEY", "model": "z-ai/glm-5.3", "until": NOW + 600, "step": 60}]
    assert module.deployment_links(CONFIG, NOW, holds, spent={})["plan"][0]["kind"] == ""


def test_an_ended_hold_is_not_a_hold(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    holds = [{"key": "NVIDIA_NIM_API_KEY", "model": "z-ai/glm-5.3", "until": NOW - 1, "step": 60}]
    assert module.deployment_links(CONFIG, NOW, holds, spent={})["plan"][0]["kind"] == ""


def test_a_spent_provider_marks_its_deployments_and_a_free_only_band_spares_the_paid_route(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    spent = {"openrouter": (NOW + 5000, "the :free band is spent", True), "gemini": (NOW + 9000, "paused", False)}
    links = module.deployment_links(CONFIG, NOW, [], spent=spent)
    assert [(r["kind"], r["until"]) for r in links["plan-fb2"]] == [("spent", NOW + 5000), ("", 0)]
    assert links["plan-fb1"][0]["kind"] == "spent" and links["plan-fb1"][0]["why"] == "paused"
    assert [r["kind"] for r in links["plan"]] == ["", ""]


def test_the_longer_of_a_hold_and_a_spent_provider_wins(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    holds = [{"key": "GEMINI_API_KEY", "model": "gemini-3-flash", "until": NOW + 90000, "step": 60}]
    spent = {"gemini": (NOW + 100, "paused", False)}
    row = module.deployment_links(CONFIG, NOW, holds, spent)["plan-fb1"][0]
    assert (row["kind"], row["until"]) == ("held", NOW + 90000)


def test_spent_state_is_read_from_the_quota_state_when_not_given(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    _write(module.QUOTA_FILE, {"baskets": {"openrouter": {"windows": [
        {"kind": "free band", "unit": "requests", "left": 0, "limit": 1000, "reset": NOW + 3000, "free_only": True}]}}})
    row = module.deployment_links(CONFIG, NOW, [])["plan-fb2"][0]
    assert row["kind"] == "spent"


# ------------------------------------------------------------------------------------------------ model-cooldowns

def _cooldowns(tmp_path, monkeypatch, holds_pid=None):
    module = conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "core", "litellm", "model-cooldowns"),
                                             "t_model_cooldowns", {})
    gate = _gate(tmp_path, monkeypatch)
    gate.HOLDS_FILE = str(tmp_path / "holds.json")
    module.quota_gate_module = lambda: gate
    module.proxy_pids = lambda: {os.getpid()}
    import yaml
    config = tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump({"model_list": CONFIG}), encoding="utf-8")
    module.CONFIG = str(config)
    return module, gate


def test_read_holds_joins_the_published_holds_to_the_config(tmp_path, monkeypatch):
    module, gate = _cooldowns(tmp_path, monkeypatch)
    _env(monkeypatch)
    _failed(gate.QuotaGate())
    answer = module.read_holds(NOW)
    assert answer["known"] and answer["why"] == ""
    assert [r["kind"] for r in answer["aliases"]["plan"]] == ["held", ""]
    assert json.loads(json.dumps(answer)) == answer, "the answer is plain JSON for usage.json"


def test_read_holds_says_unknown_not_none_when_the_file_is_missing_or_from_another_pid(tmp_path, monkeypatch):
    module, gate = _cooldowns(tmp_path, monkeypatch)
    answer = module.read_holds(NOW)
    assert answer["known"] is False and "no holds file" in answer["why"] and answer["aliases"] == {}
    _write(gate.HOLDS_FILE, {"version": 1, "pid": os.getpid() + 1, "holds": []})
    answer = module.read_holds(NOW)
    assert answer["known"] is False and "restarted and has not published" in answer["why"]


def test_read_holds_says_unknown_when_the_config_cannot_be_read(tmp_path, monkeypatch):
    module, gate = _cooldowns(tmp_path, monkeypatch)
    _write(gate.HOLDS_FILE, {"version": 1, "pid": os.getpid(), "holds": []})
    module.CONFIG = str(tmp_path / "missing.yaml")
    answer = module.read_holds(NOW)
    assert answer["known"] is False and "config" in answer["why"]
