"""rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider and the stray sender of 2026-10-03.

1. The sender. On 2026-10-03 22:50-23:00 UTC the gateway sent ~120 requests to a spent OpenRouter `:free` band
   (spend log: model_group code/review/reasoning, api_base openrouter.ai, every one a 429; ~2800 journal lines
   because each failed attempt is logged several times). The senders were the room lanes themselves: their
   chains still held `openrouter/free` links planned before the band ran out, and nothing took them out until
   a model-repair re-plan at 22:58. The fixtures below are that behaviour, and the direct callers (model-probe,
   tool_probe, model-score) that never went through the router's gate.
2. The timer: one re-plan after a reset, once.
3. A quota 402 (Mistral) is a pause with a return time; only one that stays after it is permanent.

Fixtures only, never `/etc/litellm/*`; the real files are imported.
"""
import asyncio
import calendar
import importlib.util
import json
import os
import time
import types

import conftest

LITELLM = conftest.GATEWAY_DIR
RESET = 1791072000                # 2026-10-04 00:00 UTC
BEFORE = RESET - 1800             # 23:30 UTC on the 3rd
ANCHOR = 1791068000               # providers-state written 2026-10-03 22:53 UTC


def _write(path, data):
    with open(str(path), "w", encoding="utf-8") as handle:
        json.dump(data, handle)


def _load(name, rel, env=None, tmp_name=None):
    return conftest._load_module_from_path(conftest.gateway_file(rel), tmp_name or name, env or {})


def _gate(tmp_path, monkeypatch):
    monkeypatch.setenv("QUOTA_GATE_DIR", str(tmp_path))
    monkeypatch.setenv("LITELLM_POLICY", str(tmp_path / "providers.yaml"))
    spec = importlib.util.spec_from_file_location("t_gate_%d" % next(conftest._counter),
                                                  os.path.join(LITELLM, "quota_gate.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.READ_EVERY = 0
    return module


def _dep(model, **params):
    return {"litellm_params": dict({"model": model}, **params)}


def _band(tmp_path, left, reset, read_at=None):
    """The OpenRouter `:free` band as the one quota-state file carries it (`read_at`: when quota-watch read it)."""
    _write(tmp_path / "quota-state.json", {"version": 1, "baskets": {"openrouter": {
        "basket": "openrouter", "billing": "metered", "read_at": read_at if read_at is not None else reset - 3600,
        "windows": [{"kind": "free band", "unit": "requests", "left": left, "limit": 1000, "reset": reset,
                     "free_only": True}]}}})


FREE_OR = _dep("openrouter/openrouter/free")
NIM = _dep("nvidia_nim/nvidia/nemotron-3-super-120b-a12b")
MISTRAL = _dep("mistral/ministral-8b-2512")


# 1. the sender -----------------------------------------------------------------------------------------------

def test_a_429_that_names_the_day_band_closes_openrouter_before_the_credits_file_knows(tmp_path, monkeypatch):
    """The credits file is read every 15 minutes: at 00:31 local it said 0 left, an hour earlier 779. Between two
    reads the room lanes kept asking. A 429 whose body says `free-models-per-day` is the proof, at once."""
    gate = _gate(tmp_path, monkeypatch)
    _band(tmp_path, 779, RESET)
    handler = gate.QuotaGate()
    now = time.time()
    reset_ms = int((now + 3600) * 1000)
    body = ('litellm.RateLimitError: OpenrouterException - {"error":{"message":"Rate limit exceeded: '
            'free-models-per-day-high-balance. ","code":429,"metadata":{"headers":{"X-RateLimit-Limit":"1000",'
            '"X-RateLimit-Remaining":"0","X-RateLimit-Reset":"%d"}}}}' % reset_ms)
    assert asyncio.run(handler.async_filter_deployments("code", [FREE_OR, NIM], None)) == [FREE_OR, NIM]
    asyncio.run(handler.async_log_failure_event(
        {"model": "openrouter/free", "litellm_params": {"api_base": "https://openrouter.ai/api/v1"},
         "exception": body}, None, None, None))
    assert asyncio.run(handler.async_filter_deployments("code", [FREE_OR, NIM], None)) == [NIM]


def test_a_per_minute_429_or_another_provider_closes_nothing(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    handler = gate.QuotaGate()
    for model, text in (("openrouter/free", "Rate limit exceeded: free-models-per-min"),
                        ("nvidia_nim/x", "free-models-per-day")):
        asyncio.run(handler.async_log_failure_event({"model": model, "exception": text}, None, None, None))
    assert asyncio.run(handler.async_filter_deployments("code", [FREE_OR, NIM], None)) == [FREE_OR, NIM]


def _probe_module(monkeypatch, tmp_path):
    monkeypatch.setenv("QUOTA_GATE_DIR", str(tmp_path))
    module = _load("model_probe", "model-probe")

    def refuse(*_a, **_k):
        raise AssertionError("the provider was asked")
    monkeypatch.setattr(module.urllib.request, "urlopen", refuse)
    return module


def test_model_probe_does_not_ask_a_spent_openrouter_band(tmp_path, monkeypatch):
    module = _probe_module(monkeypatch, tmp_path)
    _band(tmp_path, 0, int(time.time()) + 3600)
    result = module.probe("openrouter", "qwen/qwen3-coder:free")
    assert result["ok"] is False and result["skipped"] is True, result
    assert result["error"].startswith("skipped:") and "0 of 1000" in result["error"], result
    # nothing was asked, so nothing is stored: the previous verdict stays
    store = {}
    again = module.probe_cached("openrouter", "qwen/qwen3-coder:free", store=store, force=True)
    assert again["skipped"] is True and store == {}


def test_model_probe_asks_again_once_the_band_has_reset_or_has_allowance(tmp_path, monkeypatch):
    module = _probe_module(monkeypatch, tmp_path)
    # past the reset: the gate says nothing, and the call goes on to the next check (no key on a test host)
    _band(tmp_path, 0, int(time.time()) - 5)
    assert not module.probe("openrouter", "qwen/qwen3-coder:free").get("skipped")
    _band(tmp_path, 40, int(time.time()) + 3600)
    assert not module.probe("openrouter", "qwen/qwen3-coder:free").get("skipped")


def test_a_priced_openrouter_model_is_not_held_back_by_the_free_band(tmp_path, monkeypatch):
    module = _probe_module(monkeypatch, tmp_path)
    _band(tmp_path, 0, int(time.time()) + 3600)
    assert not module.probe("openrouter", "anthropic/some-priced-model").get("skipped")


def _flat_gateway(tmp_path, monkeypatch):
    """The gateway as a host lays it: every module of core/litellm and core/lib in ONE directory (/etc/litellm), first on the path. tool_probe
    finds the router's `quota_gate` in /etc/litellm or beside itself, and in the core's layout the two sit in different directories."""
    import shutil
    import sys
    flat = tmp_path / "etc-litellm"
    flat.mkdir()
    for folder in (conftest.GATEWAY_DIR, conftest.GATEWAY_LIB):
        for name in os.listdir(folder):
            if name.endswith(".py"):
                shutil.copy(os.path.join(folder, name), str(flat))
    monkeypatch.syspath_prepend(str(flat))
    for loaded in ("tool_probe", "provider_map", "quota_gate", "budget_gate"):
        monkeypatch.delitem(sys.modules, loaded, raising=False)
    return str(flat)


def test_tool_probe_and_model_score_skip_a_spent_band_too(tmp_path, monkeypatch):
    monkeypatch.setenv("QUOTA_GATE_DIR", str(tmp_path))
    _band(tmp_path, 0, int(time.time()) + 3600)
    flat = _flat_gateway(tmp_path, monkeypatch)
    spec = importlib.util.spec_from_file_location("t_tool_probe_%d" % next(conftest._counter), os.path.join(flat, "tool_probe.py"))
    tool_probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool_probe)
    verdict, note = tool_probe.direct_attempt("https://openrouter.ai/api/v1/chat/completions",
                                              "OPENROUTER_API_KEY", "qwen/qwen3-coder:free",
                                              provider="openrouter")
    assert verdict is None and note.startswith("skipped:"), (verdict, note)
    score = _load("model_score", "model-score")
    answer, _ms, err = score.ask("openrouter", "qwen/qwen3-coder:free", "say hi", 5)
    assert answer == "" and err.startswith("skipped:"), err
    result = score.score_model("openrouter", "qwen/qwen3-coder:free", 5)
    assert result["checked"] == 0 and set(result["marks"]) == {"?"}, result      # not scored against the model


# 2. the timer ------------------------------------------------------------------------------------------------

def _replan(tmp_path, monkeypatch):
    monkeypatch.setenv("QUOTA_GATE_DIR", str(tmp_path))
    module = _load("quota_replan", "quota-replan",
                   env={"QUOTA_REPLAN_DIR": str(tmp_path), "QUOTA_REPLAN_LOCK": str(tmp_path / "lock"),
                        "QUOTA_GATE_DIR": str(tmp_path)})
    module.calls = {"plan": 0, "notices": [], "probe": []}

    def plan():
        module.calls["plan"] += 1
        return 0
    module.run_plan = plan
    module.run_adapt = lambda: False                # `model-plan --adapt` is tested on its own (test_latency_plan.py)
    module.notify = lambda severity, kind, text: module.calls["notices"].append((severity, kind, text))
    return module


def test_the_timer_replans_exactly_once_after_a_reset(tmp_path, monkeypatch):
    timer = _replan(tmp_path, monkeypatch)
    _band(tmp_path, 0, RESET, BEFORE)
    assert timer.tick(now=BEFORE) == []                          # spent, not due: remembered, nothing done
    state = json.load(open(str(tmp_path / "quota-replan.json")))
    assert state["waiting"]["openrouter"]["until"] == RESET
    assert timer.tick(now=RESET - 5) == [] and timer.calls["plan"] == 0
    # the reset has passed but the credits file has not been refreshed yet: wait for it (grace 20 minutes)
    assert timer.tick(now=RESET + 60) == [] and timer.calls["plan"] == 0
    # the watch has written the new day
    _band(tmp_path, 1000, RESET + 86400, RESET + 300)
    assert timer.tick(now=RESET + 400) == ["openrouter"]
    assert timer.calls["plan"] == 1
    assert [n[0] for n in timer.calls["notices"]] == ["info"], timer.calls["notices"]
    for later in (RESET + 700, RESET + 4000, RESET + 90000):
        assert timer.tick(now=later) == []
    assert timer.calls["plan"] == 1 and len(timer.calls["notices"]) == 1, "exactly one re-plan, one notice"
    assert json.load(open(str(tmp_path / "quota-replan.json")))["waiting"] == {}


def test_the_timer_gives_up_waiting_for_a_stale_file_after_the_grace(tmp_path, monkeypatch):
    timer = _replan(tmp_path, monkeypatch)
    _band(tmp_path, 0, RESET, BEFORE)
    timer.tick(now=BEFORE)
    assert timer.tick(now=RESET + 25 * 60) == ["openrouter"] and timer.calls["plan"] == 1


def test_a_failed_replan_keeps_the_provider_waiting_and_tries_again_later(tmp_path, monkeypatch):
    timer = _replan(tmp_path, monkeypatch)
    _band(tmp_path, 0, RESET, BEFORE)
    timer.tick(now=BEFORE)
    results = iter([1, 0])

    def plan():
        timer.calls["plan"] += 1
        return next(results)
    timer.run_plan = plan
    assert timer.tick(now=RESET + 25 * 60) == [] and timer.calls["plan"] == 1
    assert timer.calls["notices"] == []
    assert timer.tick(now=RESET + 26 * 60) == [] and timer.calls["plan"] == 1          # not before 15 minutes
    assert timer.tick(now=RESET + 41 * 60) == ["openrouter"] and timer.calls["plan"] == 2


def test_a_dry_run_changes_nothing(tmp_path, monkeypatch):
    timer = _replan(tmp_path, monkeypatch)
    _band(tmp_path, 0, RESET, BEFORE)
    timer.tick(now=BEFORE)
    assert timer.tick(now=RESET + 25 * 60, dry=True) == ["openrouter"]
    assert timer.calls["plan"] == 0 and timer.calls["notices"] == []


def test_a_pause_with_a_date_is_replanned_when_the_date_comes(tmp_path, monkeypatch):
    timer = _replan(tmp_path, monkeypatch)
    (tmp_path / "providers.yaml").write_text("paused:\n  cloudflare:\n    reason: spent\n    retry_after: '2026-10-04'\n")
    assert timer.tick(now=BEFORE) == []
    assert timer.tick(now=RESET + 60) == ["cloudflare"] and timer.calls["plan"] == 1
    assert timer.tick(now=RESET + 600) == [] and timer.calls["plan"] == 1


# 3. a quota 402 is a pause ------------------------------------------------------------------------------------

def _mistral_402(tmp_path):
    _write(tmp_path / "providers-state.json", {
        "version": 1, "written": ANCHOR,
        "providers": {"mistral": {"basket": "mistral", "key_present": True, "calls": 12, "failed": 12,
                                  "last_error": "HTTP 402", "note": "", "state": "failing"}}})


def test_a_mistral_402_is_a_pause_with_a_return_time_not_a_failing_provider(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    _mistral_402(tmp_path)
    module = conftest.load_model_plan(tmp_path)
    module.PROVIDER_STATE_FILE = str(tmp_path / "providers-state.json")
    conftest.fake_modules(monkeypatch, module, {"quota_gate": gate})
    assert module.failing_providers() == {}, "a spent allowance is not a permanent refusal"
    pauses = module.quota_pauses(now=ANCHOR + 60)
    row = pauses["mistral"]
    assert row["retry_at"] == calendar.timegm((2026, 11, 1, 0, 0, 0)), row           # the monthly allowance renews
    assert row["next_check"] == ANCHOR + 24 * 3600, row                              # asked daily meanwhile
    assert row["retry_after"] == "2026-11-01" and row["back_at"].endswith("00:00 UTC") and row["check_at"]
    # the router's gate stops asking it too, instead of paying a 402 per request
    assert asyncio.run(_gate_filter(gate, [MISTRAL, NIM], ANCHOR + 60)) == [NIM]


async def _gate_filter(gate, deployments, now):
    handler = gate.QuotaGate()
    gate.time = types.SimpleNamespace(time=lambda: now, strftime=time.strftime, gmtime=time.gmtime)
    return await handler.async_filter_deployments("code", list(deployments), None)


def test_an_unknown_reset_is_asked_again_every_six_hours(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    _write(tmp_path / "providers-state.json", {
        "written": ANCHOR, "providers": {"cerebras": {"basket": "cerebras", "state": "failing",
                                                      "last_error": "HTTP 402 Payment required", "note": ""}}})
    row = gate.quota_402(ANCHOR + 60)["cerebras"]
    assert row["retry_at"] == ANCHOR + 6 * 3600 and row["next_check"] == row["retry_at"]
    assert gate.quota_402(ANCHOR + 6 * 3600 + 1) == {}, "due: the timer's question, no longer a pause"


def test_401_and_403_stay_permanent_and_a_402_confirmed_after_the_reset_is_too(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    _write(tmp_path / "providers-state.json", {"written": ANCHOR, "providers": {
        "groq": {"basket": "groq", "state": "failing", "last_error": "HTTP 401", "note": ""},
        "mistral": {"basket": "mistral", "state": "failing", "last_error": "HTTP 402", "note": ""}}})
    module = conftest.load_model_plan(tmp_path)
    module.PROVIDER_STATE_FILE = str(tmp_path / "providers-state.json")
    conftest.fake_modules(monkeypatch, module, {"quota_gate": gate})
    assert set(module.failing_providers()) == {"groq"}
    _write(tmp_path / "quota-replan.json", {"permanent": {"mistral": ANCHOR + 90000}})
    assert set(module.failing_providers()) == {"groq", "mistral"}
    assert module.quota_pauses(now=ANCHOR + 60) == {}


def test_the_timer_asks_once_at_the_return_time_and_replans_when_the_provider_answers(tmp_path, monkeypatch):
    timer = _replan(tmp_path, monkeypatch)
    _mistral_402(tmp_path)
    # the allowance's own clock: a monthly one is asked daily, one cheap call, no re-plan while it still says 402
    asked = []
    assert timer.tick(now=ANCHOR + 600, probe=lambda b: asked.append(b) or "402") == []
    assert asked == []                                                   # not due yet
    assert timer.tick(now=ANCHOR + 24 * 3600 + 1, probe=lambda b: asked.append(b) or "402") == []
    assert asked == ["mistral"] and timer.calls["plan"] == 0, "still 402 before the return time: still paused"
    # the day after, the provider answers: cleared, one re-plan, one notice, and model-plan no longer pauses it
    assert timer.tick(now=ANCHOR + 2 * 24 * 3600 + 60, probe=lambda b: "ok") == ["mistral"]
    assert timer.calls["plan"] == 1 and [n[0] for n in timer.calls["notices"]] == ["info"]
    gate = _gate(tmp_path, monkeypatch)
    assert gate.quota_402(ANCHOR + 2 * 24 * 3600 + 120) == {}, "cleared since the failure"
    assert timer.tick(now=ANCHOR + 3 * 24 * 3600, probe=lambda b: "ok") == [] and timer.calls["plan"] == 1


def test_a_402_that_stays_after_the_return_time_becomes_permanent_with_one_warning(tmp_path, monkeypatch):
    timer = _replan(tmp_path, monkeypatch)
    _write(tmp_path / "providers-state.json", {
        "written": ANCHOR, "providers": {"cerebras": {"basket": "cerebras", "state": "failing",
                                                      "last_error": "HTTP 402", "note": ""}}})
    timer.tick(now=ANCHOR + 60, probe=lambda b: "402")                    # registered, due at ANCHOR + 6 h
    assert timer.tick(now=ANCHOR + 6 * 3600 + 5, probe=lambda b: "402") == ["cerebras"]
    state = json.load(open(str(tmp_path / "quota-replan.json")))
    assert "cerebras" in state["permanent"]
    kinds = [n[0] for n in timer.calls["notices"]]
    assert kinds.count("warning") == 1 and kinds.count("info") == 1, timer.calls["notices"]
    assert timer.calls["plan"] == 1                                       # the planner now plans without it
