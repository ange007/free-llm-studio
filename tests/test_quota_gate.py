"""rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment, item 2: the quota gate.

A provider whose daily allowance is known to be spent leaves the candidate list until its own reset, so the
router goes straight to the next link instead of paying a 429 round-trip (2831 of them to OpenRouter in 30
minutes on 2026-10-04, with the band's 0 of 1000 left in the account's own reading). The real `quota_gate.py`,
fixtures for the state files (quota-state.json is the one quota source), no gateway.
"""
import asyncio
import importlib.util
import json
import os
import types

import conftest

NOW = 1791068000                  # 2026-10-03 22:53 UTC
RESET = 1791072000                # 2026-10-04 00:00 UTC


def _gate(tmp_path, monkeypatch, now=NOW):
    path = os.path.join(conftest.REPO_ROOT, "core", "litellm", "quota_gate.py")
    spec = importlib.util.spec_from_file_location("t_quota_gate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.QUOTA_FILE = str(tmp_path / "quota-state.json")
    module.POLICY_FILE = str(tmp_path / "providers.yaml")
    module.PROVIDER_STATE_FILE = str(tmp_path / "providers-state.json")
    module.STATE_FILE = str(tmp_path / "quota-replan.json")
    module.plan_limits.FILE = str(tmp_path / "model-limits.json")
    module.READ_EVERY = 0
    module.HOLDS.clear()                                     # shared through sys.modules: no test inherits the last one's
    clock = {"now": now}
    module.time = types.SimpleNamespace(time=lambda: clock["now"], strftime=__import__("time").strftime,
                                        gmtime=__import__("time").gmtime)
    module._clock = clock
    return module


def _dep(model, **params):
    return {"litellm_params": dict({"model": model}, **params)}


FREE_OR = _dep("openrouter/qwen/qwen3-coder:free")
PAID_OR = _dep("openrouter/anthropic/some-paid-model")
NIM = _dep("nvidia_nim/nvidia/nemotron-3-super-120b-a12b")
CF = _dep("openai/@cf/openai/gpt-oss-120b", api_base="https://api.cloudflare.com/client/v4/accounts/x/ai/v1")
MISTRAL = _dep("mistral/codestral-2508")


def _filter(module, deployments, model="code"):
    handler = module.QuotaGate()
    return asyncio.run(handler.async_filter_deployments(model, list(deployments), None))


def _write(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)


def _state(module, baskets):
    """Write the one quota-state file the gate reads: `{basket: {"windows": [...]}}`."""
    _write(module.QUOTA_FILE, {"version": 1, "written": NOW, "baskets": {
        name: dict({"basket": name, "billing": "free", "read_at": NOW}, windows=windows) for name, windows in baskets.items()}})


def _free_band(left, reset=RESET):
    return {"kind": "free band", "unit": "requests", "left": left, "limit": 1000, "reset": reset, "free_only": True}


def test_openrouter_free_is_filtered_while_free_left_is_zero_and_before_the_reset(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    _state(module, {"openrouter": [_free_band(0)]})
    kept = _filter(module, [FREE_OR, NIM, PAID_OR])
    assert kept == [NIM, PAID_OR], "the :free deployment goes; another provider and a priced model stay"


def test_a_spent_subscription_window_holds_its_paid_models_but_not_the_ones_its_catalogue_marks_free(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    base = "https://opencode.ai/inference/go/openai/v1"
    free, paid = _dep("openai/kimi-k2-free", api_base=base), _dep("openai/glm-5", api_base=base)
    _state(module, {"opencode-go": [{"kind": "monthly", "unit": "percent", "percent": 100, "stop_percent": 100, "reset": RESET}]})
    assert _filter(module, [free, paid, NIM]) == [free, NIM]


def test_the_filter_stops_at_the_reset(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    _state(module, {"openrouter": [_free_band(0)]})
    assert _filter(module, [FREE_OR, NIM]) == [NIM]
    module._clock["now"] = RESET + 1
    assert _filter(module, [FREE_OR, NIM]) == [FREE_OR, NIM]
    assert module.spent_now(now=RESET - 1, policy=str(tmp_path / "none"))
    assert not module.spent_now(now=RESET, policy=str(tmp_path / "none"))


def test_a_band_with_allowance_left_filters_nothing(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    _state(module, {"openrouter": [_free_band(41)]})
    assert _filter(module, [FREE_OR, NIM]) == [FREE_OR, NIM]


def test_the_gate_fails_open_on_a_missing_or_unreadable_file(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)                    # no state file exists at all
    assert _filter(module, [FREE_OR, NIM, CF, MISTRAL]) == [FREE_OR, NIM, CF, MISTRAL]
    for name in ("quota-state.json", "providers.yaml"):
        (tmp_path / name).write_text("{ this is not json or yaml: [", encoding="utf-8")
    assert _filter(module, [FREE_OR, NIM, CF, MISTRAL]) == [FREE_OR, NIM, CF, MISTRAL]
    _state(module, {"openrouter": [{"kind": "free band", "unit": "requests", "left": "none", "reset": None, "free_only": True}]})
    assert _filter(module, [FREE_OR, NIM]) == [FREE_OR, NIM]
    module.quota_state = None                                # the module itself missing: no verdict either
    assert _filter(module, [FREE_OR, NIM]) == [FREE_OR, NIM]


def test_the_gate_returns_the_list_it_was_given_when_its_own_code_raises(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)

    def boom(*args, **kwargs):
        raise RuntimeError("a bug in the reading")
    module.spent_now = boom
    assert _filter(module, [FREE_OR, NIM]) == [FREE_OR, NIM]


def test_cloudflare_under_ten_percent_is_filtered_until_its_reset(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    day = {"kind": "day", "unit": "neurons", "limit": 10000, "reset": RESET, "floor_share": 0.1}
    _state(module, {"cloudflare": [dict(day, left=900.0)]})
    assert _filter(module, [CF, NIM]) == [NIM]
    _state(module, {"cloudflare": [dict(day, left=1500.0)]})
    assert _filter(module, [CF, NIM]) == [CF, NIM]


def test_a_provider_paused_with_a_return_date_is_filtered_until_that_date(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    (tmp_path / "providers.yaml").write_text(
        "paused:\n  mistral:\n    retry_after: 2026-10-04\n    reason: quota 402\n"
        "  cline_pass:\n    reason: no key and no date\n", encoding="utf-8")
    assert _filter(module, [MISTRAL, NIM]) == [NIM]
    module._clock["now"] = RESET + 5                          # 2026-10-04 00:00:05 UTC
    assert _filter(module, [MISTRAL, NIM]) == [MISTRAL, NIM]


def test_a_pause_marked_free_only_takes_out_free_routes_only(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    (tmp_path / "providers.yaml").write_text("paused:\n  openrouter:\n    retry_after: 2026-10-04\n    free_only: true\n",
                                             encoding="utf-8")
    assert _filter(module, [FREE_OR, PAID_OR, NIM]) == [PAID_OR, NIM]


def test_a_plain_pause_takes_out_the_whole_account_and_a_former_name_is_the_same_account(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    (tmp_path / "providers.yaml").write_text("paused:\n  openrouter:\n    retry_after: 2026-10-04\n", encoding="utf-8")
    assert _filter(module, [FREE_OR, PAID_OR, NIM]) == [NIM]
    (tmp_path / "providers.yaml").write_text("paused:\n  openrouter-free:\n    retry_after: 2026-10-04\n", encoding="utf-8")
    assert _filter(module, [FREE_OR, PAID_OR, NIM]) == [NIM], "a policy not yet moved to the new name pauses the same account"


def test_one_line_per_provider_per_state_change_never_per_request(tmp_path, monkeypatch, capsys):
    module = _gate(tmp_path, monkeypatch)
    _state(module, {"openrouter": [_free_band(0)]})
    handler = module.QuotaGate()
    for _ in range(25):
        asyncio.run(handler.async_filter_deployments("code", [FREE_OR, NIM], None))
    said = [line for line in capsys.readouterr().out.splitlines() if line.startswith("quota_gate:")]
    assert len(said) == 1 and "openrouter" in said[0] and "2026-10-04 00:00 UTC" in said[0], said
    module._clock["now"] = RESET + 1
    for _ in range(25):
        asyncio.run(handler.async_filter_deployments("code", [FREE_OR, NIM], None))
    said = [line for line in capsys.readouterr().out.splitlines() if line.startswith("quota_gate:")]
    assert len(said) == 1 and "back" in said[0], said
