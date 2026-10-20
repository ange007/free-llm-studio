"""rig-model-2026-10-04-learn-each-models-real-limit-from-its-429: what a 429 says its limit IS is kept in ONE store
(`plan_limits`), `model-plan` plans by it, and a per-day limit of 0 means the model is not on this plan.

Tier 1: the real `quota_gate.limits_from_429`, `plan_limits`, `model-plan` on fixtures under `tmp_path`. The bodies are the shapes
the gateway journal shows (Gemini, 2026-10-04: a body with `quotaValue`, and the pretty-printed one for a model with limit 0, whose
violations carry no `quotaValue` at all - protobuf leaves a 0 out) and the documented ones of other providers.
"""
import json
import time

import yaml

import conftest
from test_last_chance import _catalogue, _model, _policy, _world
from test_quota_gate import NOW, _gate
from test_quota_gate_hold import PER_DAY, PER_MINUTE, PER_MINUTE_LONG, _Err429, _failed

LITELLM = conftest.GATEWAY_DIR


def _plan_limits():
    return conftest.load_plan_limits()


# ------------------------------------------------------------------------------------------------------ parsing

def _violation(quota_id, metric, value=None, model="deep-research-pro-preview"):
    """One QuotaFailure violation, pretty-printed as the journal shows it."""
    tail = ',\n            "quotaValue": "%s"' % value if value is not None else ""
    return ('{\n            "quotaMetric": "generativelanguage.googleapis.com/%s",\n            "quotaId": "%s",\n'
            '            "quotaDimensions": {\n              "location": "global",\n              "model": "%s"\n            }%s\n          }'
            % (metric, quota_id, model, tail))


def _pretty_gemini(violations, message=""):
    return ('litellm.RateLimitError: geminiException - {\n  "error": {\n    "code": 429,\n    "message": "You exceeded your current quota. %s",\n'
            '    "status": "RESOURCE_EXHAUSTED",\n    "details": [\n      {\n        "@type": "type.googleapis.com/google.rpc.QuotaFailure",\n'
            '        "violations": [\n          %s\n        ]\n      }\n    ]\n  }\n}' % (message, ",\n          ".join(violations)))


def test_a_gemini_429_names_its_per_day_and_per_minute_limits(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    assert gate.limits_from_429(PER_DAY) == {"requests": {"day": 20}}
    assert gate.limits_from_429(PER_MINUTE) == {"requests": {"minute": 20}}
    assert gate.limits_from_429(PER_MINUTE_LONG) == {"tokens": {"minute": 20}}, "an input-token quota is tokens, not requests"
    both = _pretty_gemini([_violation("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "generate_content_free_tier_requests", 5, "gemini-3.6-flash"),
                           _violation("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "generate_content_free_tier_requests", 20, "gemini-3.6-flash"),
                           _violation("GenerateContentInputTokensPerModelPerMinute-FreeTier", "generate_content_free_tier_input_token_count", 250000)])
    assert gate.limits_from_429(both) == {"requests": {"minute": 5, "day": 20}, "tokens": {"minute": 250000}}


def test_a_gemini_violation_without_a_value_is_a_limit_of_zero_the_plan_does_not_give_the_model(tmp_path, monkeypatch):
    """Measured 2026-10-04: deep-research-pro-preview, 2313 failed calls in 24 h, every violation without a `quotaValue`."""
    gate = _gate(tmp_path, monkeypatch)
    body = _pretty_gemini([_violation("GenerateContentInputTokensPerModelPerMinute-FreeTier", "generate_content_free_tier_input_token_count"),
                           _violation("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "generate_content_free_tier_requests"),
                           _violation("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "generate_content_free_tier_requests")])
    got = gate.limits_from_429(body)
    assert got["requests"] == {"minute": 0, "day": 0} and got["tokens"]["minute"] == 0, got


def test_a_body_cut_short_is_not_read_as_a_limit_it_never_finished_saying(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    cut = _pretty_gemini([_violation("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "generate_content_free_tier_requests", 20)])
    cut = cut[:cut.index('"quotaDimensions"') + 30] + "... [truncated 3220 characters]"
    assert gate.limits_from_429(cut) == {}, "no closing brace, no figure: an unfinished violation is not a zero"
    message = ("Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 0, model: x\\n")
    assert gate.limits_from_429(_pretty_gemini([], message)) == {"requests": {"day": 0}}, \
        "the message survives a cut body: a zero is a zero in any window"


def test_an_openrouter_429_names_its_band_in_the_headers_its_body_carries(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    body = ('litellm.RateLimitError: OpenrouterException - {"error":{"message":"Rate limit exceeded: free-models-per-day. Add 10 credits '
            'to unlock 1000 free model requests per day","code":429,"metadata":{"headers":{"X-RateLimit-Limit":"50",'
            '"X-RateLimit-Remaining":"0","X-RateLimit-Reset":"1741305600000"}}}}')
    assert gate.limits_from_429(body) == {"requests": {"day": 50}}


def test_a_provider_that_says_it_in_a_sentence_or_in_headers_is_read_the_same_way(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    sentence = ("Rate limit reached for model `llama` in organization `org` service tier `on_demand` on requests per day (RPD): "
                "Limit 1000, Used 1000, Requested 1. Please try again in 5m. tokens per minute (TPM): Limit 6000, Used 1, Requested 9.")
    assert gate.limits_from_429(sentence) == {"requests": {"day": 1000}, "tokens": {"minute": 6000}}
    headers = {"x-ratelimit-limit-requests": "30", "x-ratelimit-limit-tokens": "6000", "retry-after": "2"}
    assert gate.limits_from_429("Rate limit exceeded: 30 requests per minute", headers) == {"requests": {"minute": 30}, "tokens": {"minute": 6000}}
    assert gate.limits_from_429("429 Too Many Requests", {"x-ratelimit-limit": "20"}) == {}, "a limit with no window named says nothing"


def test_a_429_that_names_no_limit_names_none(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    for text in ("{'status': 429, 'title': 'Too Many Requests'}", '{"object":"error","message":"Rate limit exceeded","code":"1300"}', "", None):
        assert gate.limits_from_429(text, {}) == {}


# ------------------------------------------------------------------------------------------------------ the store

def test_a_per_day_zero_makes_a_model_unusable_and_a_positive_figure_gives_it_back():
    store, now = {"plans": {}, "models": {}}, 1_800_000_000.0
    pl = _plan_limits()
    assert pl.record(store, "K", "m", "p", {"requests": {"day": 0}}, now) is True
    row = pl.row_for(store, "K", "m", now)
    assert pl.unusable(row) and pl.capacity(row) == 0
    assert pl.record(store, "K", "m", "p", {"requests": {"day": 0}}, now + 5) is False, "the same figure again writes nothing"
    assert pl.record(store, "K", "m", "p", {"requests": {"day": 50}}, now + 10) is True
    assert not pl.unusable(pl.row_for(store, "K", "m", now + 10)) and pl.capacity(pl.row_for(store, "K", "m", now + 10)) == 50
    assert pl.record(store, "K", "m", "p", {"requests": {"day": 50}}, now + pl.REFRESH + 11) is True, "re-stamped once a day: still believed"


def test_a_per_minute_limit_alone_gives_a_daily_capacity_and_tokens_alone_give_none():
    pl = _plan_limits()
    assert pl.capacity({"limits": {"requests": {"minute": 5}}}) == 5 * 1440
    assert pl.capacity({"limits": {"requests": {"minute": 5, "day": 20}}}) == 20
    assert pl.capacity({"limits": {"tokens": {"minute": 250000}}}) is None and pl.capacity(None) is None


def test_a_row_a_month_old_starts_again_so_a_plan_that_changed_is_not_held_to_the_old_zero():
    store, now = {"plans": {}, "models": {}}, 1_800_000_000.0
    pl = _plan_limits()
    pl.record(store, "K", "m", "p", {"requests": {"day": 0}, "tokens": {"day": 0}}, now)
    assert pl.unusable(store["models"]["K|m"])
    later = now + pl.RECHECK + 1
    assert pl.row_for(store, "K", "m", later) is None, "not believed: the planner places it again"
    assert pl.record(store, "K", "m", "p", {"requests": {"day": 20}}, later) is True
    row = pl.row_for(store, "K", "m", later)
    assert not pl.unusable(row) and row["limits"] == {"requests": {"day": 20}}, "the old zero is forgotten, not merged"


def test_a_model_is_found_by_its_last_name_and_a_row_a_month_old_is_not_believed():
    store, now = {"plans": {}, "models": {}}, 1_800_000_000.0
    pl = _plan_limits()
    pl.record(store, "K", "models/gemini-x", "p", {"requests": {"day": 20}}, now)
    assert pl.row_for(store, "K", "gemini-x", now) is not None and pl.row_for(store, "OTHER", "gemini-x", now) is None
    assert pl.row_for(store, "K", "gemini-x", now + pl.RECHECK + 1) is None, "the monthly re-check"


def test_a_different_plan_drops_what_the_old_one_said(tmp_path):
    store, now = {"plans": {}, "models": {}}, 1_800_000_000.0
    pl = _plan_limits()
    pl.plan(store, "K", "free", 1)["probes"] = 3
    pl.verdict(store, "K", "m", False, now)
    pl.record(store, "OTHER", "m", None, {"requests": {"day": 1}}, now)
    assert pl.plan(store, "K", "free", 1)["probes"] == 3 and "K|m" in store["models"], "the same plan keeps its rows"
    assert pl.plan(store, "K", "pro", 1)["probes"] == 0 and "K|m" not in store["models"], "another plan: asked again"
    assert "OTHER|m" in store["models"], "another key's rows are not its business"
    path = str(tmp_path / "x" / "model-limits.json")
    assert pl.save(store, path) and pl.load(path) == store and pl.load(str(tmp_path / "none"))["models"] == {}


def test_the_copilot_verdicts_of_the_old_store_are_the_same_rows(tmp_path):
    """The old file (`copilot-verdicts.json`: sku, period, probes, models{name: {usable, at}}) is carried into this one by the install
    script (rig/learn-each-models-real-limit-gateway.py, tested in test_learned_limits_install.py); what it becomes is checked there."""
    pl = _plan_limits()
    store = {"version": 1, "plans": {"-": {"plan": "free_limited_copilot", "period": 1791849600, "probes": 2}},
             "models": {"-|kimi-k3": {"key": "-", "model": "kimi-k3", "usable": False, "at": 1_800_000_000.0}}}
    assert pl.unusable(pl.row_for(store, pl.KEYLESS, "kimi-k3", 1_800_000_100.0))


# ------------------------------------------------------------------------------------------------------ the gate learns

GEMINI_POOL = ("GEMINI_API_KEY", "gemini-3.6-flash")


def test_a_429_that_names_a_limit_is_recorded_per_key_and_model_and_an_unchanged_one_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", "k-test-g")
    gate = _gate(tmp_path, monkeypatch)
    handler = gate.QuotaGate()
    saved = []
    real = gate.plan_limits.save
    monkeypatch.setattr(gate.plan_limits, "save", lambda store, path=None: saved.append(1) or real(store, path))
    _failed(handler, model="gemini-3.6-flash", key="k-test-g", provider="gemini", error=_Err429(PER_DAY))
    row = gate.plan_limits.load()["models"]["GEMINI_API_KEY|gemini-3.6-flash"]
    assert row["limits"] == {"requests": {"day": 20}} and row["provider"] == "gemini" and row["key"] == "GEMINI_API_KEY"
    assert "k-test-g" not in json.dumps(gate.plan_limits.load()), "the key's value is never written"
    _failed(handler, model="gemini-3.6-flash", key="k-test-g", provider="gemini", error=_Err429(PER_DAY))
    assert saved == [1], "the same limit again is not a write"
    assert "limit learned GEMINI_API_KEY gemini-3.6-flash" in capsys.readouterr().out


def test_the_same_limit_is_re_stamped_once_a_day_so_a_model_that_keeps_answering_429_stays_believed(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k-test-g")
    gate = _gate(tmp_path, monkeypatch)
    handler = gate.QuotaGate()
    _failed(handler, model="gemini-3.6-flash", key="k-test-g", provider="gemini", error=_Err429(PER_DAY))
    first = gate.plan_limits.load()["models"]["GEMINI_API_KEY|gemini-3.6-flash"]["at"]
    gate._clock["now"] = NOW + gate.plan_limits.REFRESH + 1
    _failed(handler, model="gemini-3.6-flash", key="k-test-g", provider="gemini", error=_Err429(PER_DAY))
    assert gate.plan_limits.load()["models"]["GEMINI_API_KEY|gemini-3.6-flash"]["at"] > first


def test_a_limit_of_zero_is_said_in_the_journal_and_stored_as_not_on_this_plan(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", "k-test-g")
    gate = _gate(tmp_path, monkeypatch)
    body = _pretty_gemini([_violation("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "generate_content_free_tier_requests")])
    _failed(gate.QuotaGate(), model="deep-research-pro-preview", key="k-test-g", provider="gemini", error=_Err429(body))
    store = gate.plan_limits.load()
    assert gate.plan_limits.unusable(store["models"]["GEMINI_API_KEY|deep-research-pro-preview"])
    assert "not on this plan" in capsys.readouterr().out


def test_a_429_with_no_figure_and_a_gate_without_the_store_still_hold_the_model(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k-test-g")
    gate = _gate(tmp_path, monkeypatch)
    _failed(gate.QuotaGate(), model="gemini-3.6-flash", key="k-test-g", provider="gemini")
    row = (gate.plan_limits.load().get("models") or {}).get("GEMINI_API_KEY|gemini-3.6-flash") or {}
    assert not row.get("limits") and gate.HOLDS[GEMINI_POOL][0] > NOW, "no figure in the 429: no limit learned (the row holds only the throttle reading, model_throttle)"
    gate.HOLDS.clear()
    monkeypatch.setattr(gate, "plan_limits", None)
    _failed(gate.QuotaGate(), model="gemini-3.6-flash", key="k-test-g", provider="gemini", error=_Err429(PER_DAY))
    assert gate.HOLDS[GEMINI_POOL][0] > NOW, "learning is a bonus: the hold stands"


# ------------------------------------------------------------------------------------------------------ the planner

TIERS = {
    "bulk": {"want": "throughput", "request_tokens": 6000, "min_quality": 35},
    "code": {"want": "quality", "request_tokens": 70000, "min_quality": 50},
    "arbiter": {"want": "quality", "request_tokens": 6000, "min_quality": 50},
}
KEY = "NVIDIA_NIM_API_KEY"


def _learned(module, **rows):
    """Write the learned store the planner will read: {model: {"day": n, "minute": n}} under the `nim` key variable."""
    pl, now = module.plan_limits, time.time()
    store = {"version": 1, "plans": {}, "models": {}}
    for model, limits in rows.items():
        pl.record(store, KEY, model, "nvidia_nim", {"requests": limits}, now)
    pl.save(store)


def _plan(tmp_path, monkeypatch, capsys, learned, models, tiers=TIERS):
    pol = _policy(tiers=tiers, capacity={"nim": 5000})
    module, _run = _world(tmp_path, monkeypatch, capsys, {"nim": models}, pol)
    _learned(module, **learned)
    assert module.main() == 0, capsys.readouterr().out
    cfg = yaml.safe_load(open(module.gateway_store.CONFIG, encoding="utf-8"))
    return cfg, capsys.readouterr().out


def _lane(cfg, lane):
    return [e["litellm_params"]["model"].split("/", 1)[1] for e in cfg["model_list"]
            if e["model_name"] == lane or e["model_name"].startswith(lane + "-fb")]


def _nim():
    return [_model("nim", "nvidia/free-a", quality=80), _model("nim", "nvidia/free-b", quality=75),
            _model("nim", "nvidia/free-c", quality=70)]


def test_a_model_with_a_learned_per_day_limit_of_zero_is_placed_in_no_lane_and_the_plan_says_so(tmp_path, monkeypatch, capsys):
    cfg, out = _plan(tmp_path, monkeypatch, capsys, {"nvidia/free-a": {"day": 0}}, _nim())
    placed = {m for e in cfg["model_list"] for m in [e["litellm_params"]["model"]]}
    assert "nvidia_nim/nvidia/free-a" not in placed and "nvidia_nim/nvidia/free-b" in placed, placed
    assert "Not on this plan" in out and "nim/nvidia/free-a" in out
    assert all("free-a" not in line for line in out.splitlines() if line.lstrip().startswith(("primary", "fallback")))


def test_the_learned_limit_replaces_the_declared_guess_and_the_plan_says_which_it_overrode(tmp_path, monkeypatch, capsys):
    cfg, out = _plan(tmp_path, monkeypatch, capsys, {"nvidia/free-a": {"day": 100}}, _nim())
    assert "override the declared capacity" in out
    line = next(l for l in out.splitlines() if "nvidia/free-a" in l and "/day" in l)
    assert "100/day" in line and "declared 5000" in line, line
    assert "free-b" not in "".join(l for l in out.splitlines() if "declared" in l), "an unlearned model keeps its declared figure, unannounced"


def test_a_room_lane_prefers_the_high_capacity_link_and_a_single_shot_lane_keeps_the_smart_low_capacity_one(tmp_path, monkeypatch, capsys):
    cfg, _out = _plan(tmp_path, monkeypatch, capsys, {"nvidia/free-a": {"day": 20, "minute": 5}, "nvidia/free-b": {"day": 40000}}, _nim())
    assert _lane(cfg, "bulk")[0] == "nvidia/free-b", "a volume lane leads with the model that can take the volume"
    assert _lane(cfg, "code")[0] != "nvidia/free-a", "a room lane makes hundreds of calls: 20 a day is a fallback"
    assert _lane(cfg, "arbiter")[0] == "nvidia/free-a", "one completion a few times a day: the smartest model, whatever its day"


def test_a_planner_without_the_store_module_plans_by_the_declared_capacity_and_says_so(tmp_path, monkeypatch, capsys):
    pol = _policy(tiers=TIERS, capacity={"nim": 5000})
    module, _run = _world(tmp_path, monkeypatch, capsys, {"nim": _nim()}, pol)
    monkeypatch.setattr(module, "plan_limits", None)
    assert module.main() == 0
    assert "plan_limits.py not found" in capsys.readouterr().out
