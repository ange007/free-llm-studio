"""`model-plan` ranks room lanes by rating first (rig-model-2026-10-01-the-planner-heads-room-lanes-with-
weak-or-unrated-models).

Measured 2026-10-01 on LXC 104: `strong` was headed by an unrated `nemotron-3-super:free`, `reasoning` and
`code` by `gpt-oss-20b` (23 of 55 bad rooms in 14 days) and `nemotron-3-super`, while `qwen3.8-27b` (agentic
82.1) and `glm-5.3` (75.0) stood behind them; one 429 at a moment when the OpenRouter `:free` band had 41 of
1000 left dropped `qwen3.8-27b:free` from every lane. Each test names the acceptance item it holds.

Fixtures only: a fixture catalogue row, a fixture policy and a stub prober - never `/etc/litellm/*`.
"""
import json

import conftest

REASONING = {"want": "quality", "request_tokens": 70000, "rating_category": "agentic", "min_quality": 60}
LANE = "reasoning"


def _row(provider, id_, agentic=None, quality=None, overall_only=False, **extra):
    row = {
        "provider": provider, "id": id_, "quality": quality, "context": 200000, "latency": 900,
        "capacity": 5000, "free": True, "tool_call": True, "bench": None, "checked": None,
        "price_in": 0.0, "price_out": 0.0, "probe_slow": False,
        "categories": ({"agentic": agentic} if agentic is not None else {}),
    }
    if agentic is not None and quality is None:
        row["quality"] = agentic - 10
    row.update(extra)
    return row


def _pol(**overrides):
    pol = {
        "enabled": ["nim", "groq", "openrouter"], "paid": {}, "paid_tiers": [], "paid_fallback_only": [],
        "require_tool_calls": [LANE], "midchain_unsafe": [], "capacity": {}, "model_capacity": {},
        "local_floor": "qwen3:4b", "chain_depth": 6, "deny": {}, "quality_relief": 10,
        "tiers": {LANE: REASONING},
    }
    pol.update(overrides)
    return pol


def _evidence(module, proven=(), tmp=None):
    """bench-big.json with a gateway tool verdict and a correct 30k answer for each (provider, id)."""
    store = {"%s|%s" % pair: {"tools_ok": True, "tools_rate": 1.0, "big_ok": 2, "big_tries": 2,
                              "big_correct": 2, "big_latency": 3000} for pair in proven}
    with open(module.BIG_BENCH, "w", encoding="utf-8") as fh:
        json.dump(store, fh)


class Prober:
    def __init__(self, answers=None):
        self.answers = answers or {}

    def probe_cached(self, provider, model, timeout=30, force=False, store=None):
        return self.answers.get(model, {"ok": True, "latency": 800, "when": "now"})


def _lane(module, rows, pol=None, prober=None):
    picked, _full = module.plan_lane(LANE, REASONING, rows, pol or _pol(), prober=prober)
    return picked


# --- 1. no head without a rating ----------------------------------------------------------------------

def test_a_rated_model_at_the_floor_outranks_an_unrated_one_that_has_all_the_evidence(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    rated = _row("nim", "rated-glm", agentic=75.0)                       # no tool verdict at all
    habit = _row("openrouter", "unrated-habit", quality=None)       # heavily used, fully proven
    _evidence(module, proven=[("openrouter", "unrated-habit")])
    picked = _lane(module, [habit, rated])
    assert picked[0]["id"] == "rated-glm", [m["id"] for m in picked]
    assert "unrated-habit" in [m["id"] for m in picked], "an unrated model may still sit behind"


def test_an_unrated_model_sits_behind_every_rated_one_in_the_chain(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    rows = [_row("openrouter", "unrated-a", quality=None), _row("nim", "rated-b", agentic=66.0),
            _row("groq", "rated-c", agentic=71.0)]
    _evidence(module, proven=[("openrouter", "unrated-a")])
    ids = [m["id"] for m in _lane(module, rows)]
    assert ids.index("unrated-a") > max(ids.index("rated-b"), ids.index("rated-c")), ids


def test_the_unrated_model_may_lead_only_when_no_rated_candidate_passes_the_probe(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    rated = _row("nim", "rated-glm", agentic=75.0)
    habit = _row("openrouter", "unrated-habit", quality=None)
    _evidence(module, proven=[("openrouter", "unrated-habit")])
    refused = Prober({"rated-glm": {"ok": False, "error": "HTTP 404 model not found"}})
    picked = _lane(module, [habit, rated], prober=refused)
    assert [m["id"] for m in picked][0] == "unrated-habit"
    assert "rated-glm" not in [m["id"] for m in picked]


def test_published_rating_is_the_index_number_and_never_our_own_measurement(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    measured_only = _row("nim", "measured", quality=None)
    _evidence(module, proven=[("nim", "measured")])
    assert module.published_rating(measured_only, LANE, REASONING) is None
    assert module.quality_class(measured_only, LANE, REASONING) == 2
    assert module.quality_class(_row("nim", "at", agentic=60.0), LANE, REASONING) == 0
    assert module.quality_class(_row("nim", "under", agentic=59.9), LANE, REASONING) == 1


# --- 4. evidence is a tie-breaker ---------------------------------------------------------------------

def test_evidence_breaks_a_tie_between_models_within_five_points(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    better = _row("nim", "better-on-paper", agentic=77.0)                # nothing measured
    proven = _row("groq", "proven-slightly-lower", agentic=73.0)         # 4 points under, measured
    _evidence(module, proven=[("groq", "proven-slightly-lower")])
    assert _lane(module, [better, proven])[0]["id"] == "proven-slightly-lower"


def test_evidence_never_lifts_a_model_across_a_ten_point_gap(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    better = _row("nim", "rated-82", agentic=82.1)                       # no tool verdict, nothing proven
    proven = _row("groq", "rated-70-and-proven", agentic=70.0)           # 12 points under, fully proven
    _evidence(module, proven=[("groq", "rated-70-and-proven")])
    picked = _lane(module, [proven, better])
    assert picked[0]["id"] == "rated-82", [m["id"] for m in picked]


def test_head_order_keeps_the_tie_window_at_five_points(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    a = _row("nim", "a", agentic=80.0, _tools_unknown=True)             # best on paper, tool call unmeasured
    inside = _row("groq", "inside", agentic=75.1)
    outside = _row("openrouter", "outside", agentic=74.9)
    _evidence(module, proven=[("groq", "inside"), ("openrouter", "outside")])
    order = [m["id"] for m in module.head_order(LANE, [a, inside, outside], _pol())]
    assert "outside" not in order and order[0] == "inside"


# --- 2. index matching ---------------------------------------------------------------------------------

def _index(**keys):
    return {k: {"overall": v, "agentic": v, "source": "benchlm"} for k, v in keys.items()}


def test_near_key_strips_size_and_free_suffixes_and_finds_the_family(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    idx = _index(nemotron3super=40.0, nemotron3ultra=51.0)
    assert module.near_index_key("nvidia/nemotron-3-super-120b-a12b:free", idx) == ("nemotron3super", "exact")
    assert module.near_index_key("nemotron-3-ultra-550b-a55b", idx) == ("nemotron3ultra", "exact")


def test_near_key_finds_a_key_that_carries_the_vendor_and_the_size(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    idx = {"nvidianemotron3super120ba12b": {"overall": 37.4, "source": "lmarena"}}
    assert module.near_index_key("nemotron-3-super", idx)[0] == "nvidianemotron3super120ba12b"


def test_near_key_never_crosses_a_variant_or_a_size(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    # super is not ultra
    assert module.near_index_key("nvidia/nemotron-3-super-120b-a12b", _index(nemotron3ultra=51.0))[1] == "none"
    # flash is not flash-lite, and the other way round
    assert module.near_index_key("gemini-3.5-flash", _index(gemini35flashlite=30.0))[1] == "none"
    assert module.near_index_key("gemini-3.5-flash-lite", _index(gemini35flash=60.0))[1] == "none"
    # 20b is not 120b
    assert module.near_index_key("openai/gpt-oss-20b", _index(gptoss120b=58.0))[1] == "none"
    assert module.near_index_key("openai/gpt-oss-120b", _index(gptoss20b=52.0))[1] == "none"
    # pro is not flash
    assert module.near_index_key("deepseek-v4-pro", _index(deepseekv4flash=49.0))[1] == "none"


def test_near_key_leaves_a_moving_alias_alone(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    assert module.near_index_key("gemini-pro-latest", _index(geminipro=18.8))[1] == "none"
    assert module.near_index_key("~deepseek/deepseek-v4-flash-latest", _index(deepseekv4flash=49.0))[1] == "none"


def test_near_key_reports_two_disagreeing_keys_as_ambiguous_and_picks_neither(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    idx = {"foo3.5": {"overall": 40.0, "source": "lmarena"}, "foo35": {"overall": 55.0, "source": "lmarena"}}
    key, status = module.near_index_key("vendor/foo-3.5", idx)
    assert status == "ambiguous" and isinstance(key, list)


def test_backfill_rates_an_unrated_row_and_logs_an_ambiguous_one_without_guessing(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    idx = {"nemotron3super": {"overall": 40.0, "agentic": 41.0, "evidence": "estimated", "source": "benchlm"},
           "foo3.5": {"overall": 40.0, "source": "lmarena"}, "foo35": {"overall": 55.0, "source": "lmarena"}}
    unrated = _row("ollama_cloud", "nemotron-3-super", quality=None)
    unclear = _row("nim", "vendor/foo-3.5", quality=None)
    rated = _row("nim", "already-rated", agentic=70.0)
    said = []
    done = module.backfill_ratings([unrated, unclear, rated], index=idx, speak=said.append)
    assert done == 1
    assert unrated["quality"] == 40.0 and unrated["categories"]["agentic"] == 41.0
    assert unclear["quality"] is None
    assert rated["categories"] == {"agentic": 70.0} and rated["quality"] == 60.0
    assert any("more than one index key" in line for line in said), said


# --- 3. a 429 is not a defect --------------------------------------------------------------------------

def test_a_429_rate_limit_or_quota_is_busy_and_a_statement_of_incapacity_is_not(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    kind = module.probe_failure_kind
    assert kind('HTTP 429 {"error":{"message":"Provider returned error","code":429}}') == "busy"
    assert kind("HTTP 400 [{ \"error\": { \"code\": 429, \"status\": \"RESOURCE_EXHAUSTED\" } }]") == "busy"
    assert kind("Rate limit exceeded: free-models-per-day") == "busy"
    assert kind("quota exceeded for this minute") == "busy"
    for incapable in ("HTTP 404 model not found", "HTTP 410 gone", "this model does not support tool calling",
                      "maximum context length is 4096 tokens", "HTTP 402 Payment required",
                      "HTTP 401 unauthorized", "insufficient_quota: add credit"):
        assert kind(incapable) == "incapable", incapable
    assert kind("HTTP 503 ResourceExhausted: worker local capacity") == "other"
    assert kind("empty answer (finish=None)") == "other"


def test_a_429_in_the_probe_keeps_the_best_model_as_the_head_and_a_other_providers_link_behind(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    best = _row("openrouter", "qwen-free", agentic=82.1)
    other = _row("nim", "glm", agentic=75.0)
    same = _row("openrouter", "second-free", agentic=72.0)
    _evidence(module, proven=[("openrouter", "qwen-free"), ("nim", "glm"), ("openrouter", "second-free")])
    busy = Prober({"qwen-free": {"ok": False, "error": 'HTTP 429 {"error":{"message":"Rate limit exceeded"}}'}})
    picked = _lane(module, [best, other, same], prober=busy)
    assert picked[0]["id"] == "qwen-free" and picked[0].get("_busy")
    assert picked[1]["provider"] != picked[0]["provider"], [(m["provider"], m["id"]) for m in picked]
    assert not picked[1].get("_busy")


def test_a_probe_that_states_incapacity_still_rejects_the_model(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    best = _row("openrouter", "no-tools", agentic=90.0)
    other = _row("nim", "glm", agentic=75.0)
    _evidence(module, proven=[("nim", "glm")])
    refused = Prober({"no-tools": {"ok": False, "error": "HTTP 400 this model does not support tool calling"}})
    ids = [m["id"] for m in _lane(module, [best, other], prober=refused)]
    assert "no-tools" not in ids and ids[0] == "glm"
