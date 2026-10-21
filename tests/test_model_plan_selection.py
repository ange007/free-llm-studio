"""`model-plan`'s pure selection functions: given a fixture catalogue, a fixture policy, and (where a
function reads one) fixture usage/reliability/bench-probe files, does the planner pick what the lane
actually needs - never load `/etc/litellm/*`, the real, 200+-model catalogue on the gateway.

Written against a measured gap (2026-09-27, ~18:50 UTC): `fast` was headed by
`mistral/mistral-code-fim-latest`, a fill-in-the-middle completion model with no chat lane use at all;
`bulk` (a throughput lane) was headed by the single largest model in the fleet with no fallback. Every
test here targets one of the invariants that gap violated, on `model-plan`'s own functions - `denied`,
`eligible`, `chain_for`, and `plan_lane` (the reorder pipeline `main()` applies to `chain_for`'s output,
pulled out into its own function by this same change so a test can call it in one line instead of
re-typing `main()`'s per-tier loop).

Fixtures build minimal model dicts and a minimal `providers.yaml`-shaped policy - only the keys the
function under test actually reads, named the way the real ones are (`want`, `request_tokens`,
`min_quality`, `capacity`, `model_capacity`, `deny`, `pin_head`). Every function is imported from the
real file with `conftest.load_model_plan` (a fresh module per test, `/etc/litellm/*` paths redirected
under `tmp_path` - see its docstring), so a change to the real selection logic is what these exercise.
"""
import json
import os

import conftest


def _model(provider, id_, quality=70.0, context=100000, latency=1000, capacity=1000,
           free=True, tool_call=True, categories=None, bench=None, checked=None, **extra):
    row = {
        "provider": provider,
        "id": id_,
        "quality": quality,
        "context": context,
        "latency": latency,
        "capacity": capacity,
        "free": free,
        "tool_call": tool_call,
        "categories": categories or {},
        "bench": bench,
        "checked": checked,
        "price_in": 0.0,
        "price_out": 0.0,
        "probe_slow": False,
    }
    row.update(extra)
    return row


def _pol(**overrides):
    pol = {
        "enabled": ["nim", "mistral", "groq", "openrouter", "ollama"],
        "paid": {},
        "paid_tiers": [],
        "paid_fallback_only": [],
        "require_tool_calls": [],
        "midchain_unsafe": [],
        "capacity": {"nim": 57600, "mistral": 2000, "groq": 1000, "openrouter": 1000},
        "model_capacity": {},
        "local_floor": "qwen3:4b",
        "chain_depth": 6,
        "deny": {},
        "tiers": {
            "fast": {"want": "speed", "request_tokens": 6000, "min_quality": 30},
            "bulk": {"want": "throughput", "request_tokens": 6000, "min_quality": 35},
        },
    }
    pol.update(overrides)
    return pol


FAST = {"want": "speed", "request_tokens": 6000, "min_quality": 30}
BULK = {"want": "throughput", "request_tokens": 6000, "min_quality": 35}


def _plan(module, name, tier, models, pol):
    picked, _full = module.plan_lane(name, tier, models, pol)
    return picked


# ---------------------------------------------------------------------------------------------------
# FIM-only models: never in a chat lane
# ---------------------------------------------------------------------------------------------------

def test_is_fim_only_matches_the_measured_model_and_its_shape(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    assert module.is_fim_only({"id": "mistral-code-fim-latest"})
    assert module.is_fim_only({"id": "some-vendor/other-fim-model"})
    assert not module.is_fim_only({"id": "codestral-latest"})
    assert not module.is_fim_only({"id": "mistral-code-latest"})
    # a substring that merely contains the letters must not false-positive
    assert not module.is_fim_only({"id": "infimum-7b"})


def test_denied_refuses_a_fim_model_on_every_lane_this_file_plans(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    fim = _model("mistral", "mistral-code-fim-latest", quality=None)
    for tier_name, tier in (("fast", FAST), ("bulk", BULK)):
        reason = module.denied(fim, tier_name, _pol())
        assert reason, "a FIM-only model must be denied on %s" % tier_name
        assert "FIM" in reason


def test_fast_never_seats_a_fim_model_even_as_the_only_candidate_measured_ok(tmp_path):
    """The live defect exactly: a FIM model with no quality rating still "answers" a short probe, and
    the old `eligible()` let an unranked-but-measured model through without asking about modality at
    all on `fast`/`bulk` (`wrong_modality` only ever covered `AGENT_TIERS`)."""
    module = conftest.load_model_plan(tmp_path)
    fim = _model("mistral", "mistral-code-fim-latest", quality=None, latency=200)
    chat = _model("mistral", "mistral-code-latest", quality=55, latency=900)
    picked = _plan(module, "fast", FAST, [fim, chat], _pol())
    ids = [m["id"] for m in picked]
    assert "mistral-code-fim-latest" not in ids
    assert "mistral-code-latest" in ids


# ---------------------------------------------------------------------------------------------------
# deny / refusal: never chosen
# ---------------------------------------------------------------------------------------------------

def test_a_policy_denied_model_is_never_the_head_even_when_it_scores_highest(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    banned = _model("nim", "banned-model", quality=99, latency=100, capacity=57600)
    ok = _model("mistral", "ok-model", quality=60, latency=900, capacity=2000)
    pol = _pol(deny={"banned-model": "measured refusing us"})
    picked = _plan(module, "bulk", BULK, [banned, ok], pol)
    ids = [m["id"] for m in picked]
    assert "banned-model" not in ids
    assert ids and ids[0] == "ok-model"


def test_a_model_the_last_probe_refused_is_never_chosen(tmp_path):
    """`denied()` also reads a fresh (`probe.json`) probe verdict, independent of the hand-written
    `deny` policy - a provider that answered 402/404 the last time it was asked must drop out even
    with nothing written about it in `providers.yaml` yet."""
    module = conftest.load_model_plan(tmp_path)
    import time
    refusing = _model("nim", "refusing-model", quality=95, latency=100, capacity=57600)
    ok = _model("mistral", "ok-model", quality=55, latency=900, capacity=2000)
    probe_store = {"nim|refusing-model": {"ok": False, "error": "402 Payment required",
                                          "ts": time.time()}}
    with open(module.PROBE_STORE_FILE, "w", encoding="utf-8") as fh:
        json.dump(probe_store, fh)
    picked = _plan(module, "bulk", BULK, [refusing, ok], _pol())
    ids = [m["id"] for m in picked]
    assert "refusing-model" not in ids
    assert ids and ids[0] == "ok-model"


def test_a_model_that_cannot_call_tools_is_never_chosen(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    mute = _model("nim", "no-tools", quality=95, latency=100, capacity=57600, tool_call=False)
    ok = _model("mistral", "ok-model", quality=55, latency=900, capacity=2000)
    picked = _plan(module, "bulk", BULK, [mute, ok], _pol())
    ids = [m["id"] for m in picked]
    assert "no-tools" not in ids


# ---------------------------------------------------------------------------------------------------
# the lane's own objective decides the head
# ---------------------------------------------------------------------------------------------------

def test_fast_leads_with_the_low_latency_model_not_the_highest_quality_one(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    slow_smart = _model("nim", "slow-smart-90b", quality=90, latency=8000, capacity=5000)
    fast_small = _model("mistral", "fast-small-8b", quality=55, latency=300, capacity=5000)
    picked = _plan(module, "fast", FAST, [slow_smart, fast_small], _pol())
    assert picked, "fast must have a head"
    assert picked[0]["id"] == "fast-small-8b", (
        "`fast` (want: speed) must not crown the slower, merely-smarter model: %s"
        % [m["id"] for m in picked])


def test_bulk_leads_with_the_faster_model_when_quality_and_capacity_tie(tmp_path):
    """Same provider, same quality, same daily allowance - only speed differs. `bulk` (want:
    throughput) must not let a tie on `capacity` (the dominant weight) hide a real speed gap."""
    module = conftest.load_model_plan(tmp_path)
    giant_slow = _model("nim", "nemotron-3-ultra-550b-fake", quality=45, latency=5000, capacity=57600)
    small_fast = _model("nim", "nemotron-3-small-30b-fake", quality=45, latency=500, capacity=57600)
    picked = _plan(module, "bulk", BULK, [giant_slow, small_fast], _pol())
    assert picked[0]["id"] == "nemotron-3-small-30b-fake", (
        "`bulk` must not crown the larger, equally-capable-but-slower model: %s"
        % [m["id"] for m in picked])


def _write_big_bench(module, rows):
    """`rows`: {(provider, id): big_latency_ms} -> the `bench-big.json` shape `big_for()` reads,
    keyed `provider|model` exactly as `model-context-bench` writes it."""
    store = {"%s|%s" % (prov, mid): {"big_latency": ms, "big_tries": 2, "big_ok": 2, "big_correct": 2}
             for (prov, mid), ms in rows.items()}
    with open(module.BIG_BENCH, "w", encoding="utf-8") as fh:
        json.dump(store, fh)


def test_speed_is_measured_at_the_lanes_own_request_size_not_the_30k_agent_bench(tmp_path):
    """rig-model-2026-09-27-bulk-is-scored-on-a-benchmark-its-own-requests-never-reach: `fast`/`bulk`
    carry ~6000 tokens a request; a model's `big_latency` (measured at ~30k, for agent lanes) must not
    outrank its own small-probe `latency` on a lane that never sends anything that size. Without the
    fix, `_relevant_latency` always preferred `big_latency`, so a model slow in real (small) traffic
    but coincidentally quick on the one 30k probe it happened to get would look fast here."""
    module = conftest.load_model_plan(tmp_path)
    misleading = _model("nim", "quick-on-the-big-probe-only", quality=60, latency=9000, capacity=5000)
    honestly_fast = _model("mistral", "actually-fast-here", quality=60, latency=350, capacity=5000)
    _write_big_bench(module, {("nim", "quick-on-the-big-probe-only"): 300,
                              ("mistral", "actually-fast-here"): 9000})
    picked = _plan(module, "fast", FAST, [misleading, honestly_fast], _pol())
    assert picked[0]["id"] == "actually-fast-here"


def test_an_agent_tier_still_uses_the_big_bench_latency(tmp_path):
    """The fix must not touch a tier that genuinely carries ~30k+ tokens a request (every `AGENT_TIERS`
    role): there, `big_latency` is exactly the relevant measurement, and stays preferred."""
    module = conftest.load_model_plan(tmp_path)
    tier = {"want": "balance", "request_tokens": 70000, "min_quality": 0}
    a = _model("nim", "model-a", quality=60, latency=9000, capacity=5000)
    b = _model("mistral", "model-b", quality=60, latency=350, capacity=5000)
    _write_big_bench(module, {("nim", "model-a"): 300, ("mistral", "model-b"): 9000})
    picked = _plan(module, "reasoning", tier, [a, b], _pol())
    assert picked[0]["id"] == "model-a", "an agent tier must still rank by the 30k-token bench latency"


# ---------------------------------------------------------------------------------------------------
# every chat lane survives one provider
# ---------------------------------------------------------------------------------------------------

def test_fast_and_bulk_get_at_least_two_providers_when_the_inputs_offer_them(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    pool = [
        _model("nim", "nim-model", quality=60, latency=900, capacity=57600),
        _model("mistral", "mistral-model", quality=55, latency=850, capacity=2000),
        _model("groq", "groq-model", quality=50, latency=400, capacity=1000),
        _model("openrouter", "or-model:free", quality=48, latency=1200, capacity=1000),
    ]
    for name, tier in (("fast", FAST), ("bulk", BULK)):
        picked = _plan(module, name, tier, [dict(m) for m in pool], _pol())
        providers = {m["provider"] for m in picked}
        assert len(picked) >= 2, "%s: only %d deployment(s) - %s" % (name, len(picked), [m["id"] for m in picked])
        assert len(providers) >= 2, "%s: only one provider - %s" % (name, providers)


def test_a_lane_with_only_one_providers_candidates_still_gets_a_head(tmp_path):
    """Not an invariant that can be met when the inputs never offered a second provider - the planner
    must still produce a chain rather than nothing."""
    module = conftest.load_model_plan(tmp_path)
    pool = [_model("nim", "only-one", quality=50, latency=900, capacity=57600)]
    picked = _plan(module, "bulk", BULK, pool, _pol())
    assert picked and picked[0]["id"] == "only-one"


# ---------------------------------------------------------------------------------------------------
# capacity (model_capacity / provider capacity) is honoured
# ---------------------------------------------------------------------------------------------------

def test_a_model_below_the_tiers_capacity_need_is_demoted_behind_one_that_clears_it(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    tier = dict(BULK, min_capacity=10000)
    thin = _model("nim", "thin-allowance", quality=80, latency=500, capacity=50)
    ample = _model("mistral", "ample-allowance", quality=55, latency=900, capacity=20000)
    picked = _plan(module, "bulk", tier, [thin, ample], _pol())
    assert picked[0]["id"] == "ample-allowance", (
        "a model below the tier's own capacity need must not lead even with the higher rating: %s"
        % [m["id"] for m in picked])
    assert picked[0].get("_low_capacity") is not True


# ---------------------------------------------------------------------------------------------------
# pins
# ---------------------------------------------------------------------------------------------------

def test_pinned_head_returns_the_pinned_entry_by_model_name(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    module.POLICY_CACHE.clear()
    module.POLICY_CACHE.update({"pin_head": {"plan-fb4": {"model": "minimax/minimax-m3:free"}}})
    entries = [{"model_name": "plan-fb4", "litellm_params": {"model": "minimax/minimax-m3:free"}},
               {"model_name": "plan-fb5", "litellm_params": {"model": "other/model"}}]
    found = module.pinned_head("plan-fb4", entries)
    assert found is entries[0]


def test_pinned_head_ignores_an_expired_pin(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    module.POLICY_CACHE.clear()
    module.POLICY_CACHE.update({"pin_head": {"plan-fb4": {"model": "minimax/minimax-m3:free",
                                                          "until": "2020-01-01"}}})
    entries = [{"model_name": "plan-fb4", "litellm_params": {"model": "minimax/minimax-m3:free"}}]
    assert module.pinned_head("plan-fb4", entries) is None


def test_pinned_head_refuses_an_agent_unfit_model_on_an_agent_lane(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    module.POLICY_CACHE.clear()
    module.POLICY_CACHE.update({
        "pin_head": {"review": {"model": "ministral8"}},
        "agent_unfit": {"ministral8": "answers a probe fast and finishes a task having written nothing"},
    })
    entries = [{"model_name": "review", "litellm_params": {"model": "mistral/ministral8"}}]
    assert module.pinned_head("review", entries) is None


def test_pinned_head_returns_none_when_the_model_is_not_in_the_config(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    module.POLICY_CACHE.clear()
    module.POLICY_CACHE.update({"pin_head": {"plan-fb4": {"model": "gone/gone-model"}}})
    assert module.pinned_head("plan-fb4", []) is None


def test_resolve_pinned_candidate_prefers_an_exact_match_over_a_bare_name_collision(tmp_path):
    # rig-model-2026-09-29-escalation-has-no-model-stronger-than-the-one-that-failed: pinning `reasoning`
    # to nim's `moonshotai/kimi-k3` was refused with opencode-go's unrelated, rate-limited `kimi-k3`
    # subscription copy's own gate message ("16 requests a day ... spent") because the old loop matched
    # by substring against the pin's stringified deployment and stopped at the first hit - "kimi-k3" is a
    # substring of "nvidia_nim/moonshotai/kimi-k3" either way, and the unrelated candidate happened to
    # sort first in the catalogue.
    module = conftest.load_model_plan(tmp_path)
    pin = {"model_name": "review-static-fb4",
           "litellm_params": {"model": "nvidia_nim/moonshotai/kimi-k3"}}
    wrong = _model("opencode-go", "kimi-k3", quality=10, capacity=16)
    right = _model("nim", "moonshotai/kimi-k3", quality=76, capacity=57600)
    # The collision only shows up when the wrong one is found first.
    found = module.resolve_pinned_candidate(pin, [wrong, right])
    assert found is right, "the exact nim candidate must win over opencode-go's unrelated bare-name copy"


def test_resolve_pinned_candidate_falls_back_to_substring_when_nothing_matches_exactly(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    pin = {"model_name": "plan-fb4", "litellm_params": {"model": "custom-provider/some-oddly-shaped-id"}}
    only = _model("openrouter", "some-oddly-shaped-id", quality=50)
    found = module.resolve_pinned_candidate(pin, [only])
    assert found is only, "an unanticipated pin shape should still resolve to something, not nothing"


def test_capacity_for_a_bare_number_still_applies_across_every_matching_provider(tmp_path):
    # Unchanged behaviour: family patterns like `gemma` are deliberately substring-matched regardless
    # of which provider serves the variant.
    module = conftest.load_model_plan(tmp_path)
    per_model = {"gemma": 14400}
    capacity = {"nim": 57600, "google": 14400}
    assert module.capacity_for("nim", "google/gemma-4-31b-it", per_model, capacity) == 14400
    assert module.capacity_for("google", "gemma-4-26b-a4b-it", per_model, capacity) == 14400


def test_capacity_for_a_scoped_entry_applies_only_to_its_own_provider(tmp_path):
    # rig-model-2026-09-29-escalation-has-no-model-stronger-than-the-one-that-failed: opencode-go's
    # `kimi-k3` subscription figure (16/day) must not attach to nim's unrelated `moonshotai/kimi-k3`,
    # which only shares the same bare substring.
    module = conftest.load_model_plan(tmp_path)
    per_model = {"kimi-k3": {"value": 16, "providers": ["opencode-go"]}}
    capacity = {"nim": 57600, "opencode-go": 0}
    assert module.capacity_for("opencode-go", "kimi-k3", per_model, capacity) == 16
    assert module.capacity_for("nim", "moonshotai/kimi-k3", per_model, capacity) == 57600, (
        "a provider-scoped model_capacity entry must fall through to the provider's own blanket "
        "capacity for a different provider's model, not apply across the substring collision")


# ---------------------------------------------------------------------------------------------------
# rig-bridge-2026-09-28-review-that-converges: review-static and arbiter (design item 2 - the gateway
# side of "review that converges"). Both are one completion each, no tool call in the loop; both need
# real deployment diversity so the bridge is never stuck on one provider's bad hour.
# ---------------------------------------------------------------------------------------------------

REVIEW_STATIC = {"want": "quality", "request_tokens": 128000, "rating_category": "coding",
                 "min_quality": 55, "max_step_seconds": 60}
ARBITER = {"want": "quality", "request_tokens": 128000, "rating_category": "reasoning",
          "min_quality": 70, "min_capacity": 5, "max_step_seconds": 60}


def test_review_static_and_arbiter_accept_a_model_with_no_measured_tool_call(tmp_path):
    """The design says explicitly: tool calling is NOT required on either lane - a static reviewer runs
    one completion over a pre-assembled bundle, no tool loop at all. `bulk` (no tool requirement in
    `require_tool_calls` either) still excludes `tool_call=False` outright
    (test_a_model_that_cannot_call_tools_is_never_chosen) - these two lanes must not."""
    module = conftest.load_model_plan(tmp_path)
    mute = _model("nim", "no-tools-static", quality=90, context=140000, latency=900,
                  capacity=57600, tool_call=False)
    for name, tier in (("review-static", REVIEW_STATIC), ("arbiter", ARBITER)):
        picked = _plan(module, name, tier, [dict(mute)], _pol())
        ids = [m["id"] for m in picked]
        assert "no-tools-static" in ids, "%s must accept a model with no measured tool call: %s" % (name, ids)


def test_review_static_excludes_a_model_under_128k_context(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    small = _model("nim", "small-context", quality=90, context=64000, latency=500, capacity=57600)
    big = _model("mistral", "big-enough", quality=60, context=140000, latency=900, capacity=2000)
    picked = _plan(module, "review-static", REVIEW_STATIC, [small, big], _pol())
    ids = [m["id"] for m in picked]
    assert "small-context" not in ids, "a model under the lane's 128k floor must be excluded: %s" % ids
    assert "big-enough" in ids


def test_review_static_gets_at_least_three_deployments_across_three_providers(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    pool = [
        _model("nim", "nim-reviewer", quality=65, context=140000, latency=900, capacity=57600),
        _model("mistral", "mistral-reviewer", quality=62, context=140000, latency=850, capacity=2000),
        _model("groq", "groq-reviewer", quality=60, context=131000, latency=400, capacity=1000),
        _model("openrouter", "or-reviewer:free", quality=58, context=128000, latency=1200, capacity=1000),
    ]
    picked = _plan(module, "review-static", REVIEW_STATIC, [dict(m) for m in pool], _pol())
    providers = {m["provider"] for m in picked}
    assert len(picked) >= 3, "review-static: only %d deployment(s) - %s" % (len(picked), [m["id"] for m in picked])
    assert len(providers) >= 3, "review-static: only %d provider(s) - %s" % (len(providers), providers)


def test_arbiter_gets_at_least_two_deployments(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    pool = [
        _model("nim", "nim-arbiter", quality=85, context=140000, latency=900, capacity=57600),
        _model("mistral", "mistral-arbiter", quality=80, context=140000, latency=850, capacity=2000),
    ]
    picked = _plan(module, "arbiter", ARBITER, [dict(m) for m in pool], _pol())
    providers = {m["provider"] for m in picked}
    assert len(picked) >= 2, "arbiter: only %d deployment(s) - %s" % (len(picked), [m["id"] for m in picked])
    assert len(providers) >= 2, "arbiter: only %d provider(s) - %s" % (len(providers), providers)


def test_arbiter_does_not_exclude_a_model_for_a_small_daily_allowance(tmp_path):
    """rig-bridge-2026-09-28-review-that-converges: 'a small daily allowance is allowed (for example
    gemini flash at 20/day) ... let the allowance counter gate it rather than excluding such models'.
    `min_capacity: 5` on the arbiter tier means a 20/day model is not below the floor the way it would
    be under a `quality`-want tier's default need (200/day, see test_a_model_below_the_tiers_capacity_
    need_is_demoted_behind_one_that_clears_it)."""
    module = conftest.load_model_plan(tmp_path)
    small_allowance = _model("google", "gemini-flash-arbiter", quality=88, context=140000, latency=600,
                             capacity=20)
    picked = _plan(module, "arbiter", ARBITER, [small_allowance], _pol())
    ids = [m["id"] for m in picked]
    assert "gemini-flash-arbiter" in ids
    assert picked[0].get("_low_capacity") is not True, (
        "a 20/day model must not be demoted on capacity alone under arbiter's own min_capacity: 5")


# ---------------------------------------------------------------------------------------------------
# operator review, live on 104 (2026-09-28): two defects in review-static/arbiter
#
# 1. Both chains ended on `ollama_chat/qwen3:4b` at `max_input_tokens: 6144` - `eligible()`'s context
#    check compares against the catalogue's claimed context (262144 for qwen3:4b), not the real window
#    every Ollama deployment is capped to regardless (`LOCAL_NUM_CTX`, host memory) - and the local
#    floor bypasses `eligible()` entirely, appended unconditionally in `chain_for`.
# 2. arbiter's head was `nvidia/nemotron-3-nano-omni-30b` (quality: null in the catalogue) over
#    `kimi-k3` (a real 65.4) and `meta/muse-glimmer-30b` (79.3): `min_capacity: 5` (set so a scarce
#    free model is not excluded from LEADING on capacity alone) also satisfied the quality_relief
#    condition for any high-capacity free model, dropping the floor 70 -> 60 and reopening the
#    "proven but unrated" bypass for a model with no quality signal at all. codestral (also unrated)
#    led a fallback slot the same way, and is a code-completion model besides.
# ---------------------------------------------------------------------------------------------------

def test_review_static_and_arbiter_exclude_the_local_floor_by_its_real_window(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    local = _model("ollama", "qwen3:4b", quality=90, context=262144, capacity=1000000)
    real_window = module.local_window()[0] - module.local_window()[1]
    for name, tier in (("review-static", REVIEW_STATIC), ("arbiter", ARBITER)):
        assert not module.eligible(dict(local), tier, _pol(), name), (
            "%s must not admit the local floor - its real window (%d) is under this lane's "
            "request_tokens, whatever the catalogue claims for the model" % (name, real_window))
    # a lane whose request_tokens the real local window does clear still gets it (no regression on
    # the lanes this file already planned before rig-bridge-2026-09-28-review-that-converges).
    assert module.eligible(dict(local), FAST, _pol(), "fast")


def test_arbiter_chain_never_ends_on_the_local_floor(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    local = _model("ollama", "qwen3:4b", quality=None, categories={}, context=262144, capacity=1000000)
    strong = _model("nim", "strong-judge", quality=None, categories={"reasoning": 85.0},
                    context=140000, capacity=57600)
    picked = _plan(module, "arbiter", ARBITER, [local, strong], _pol())
    ids = [m["id"] for m in picked]
    assert "qwen3:4b" not in ids, (
        "the local floor's real window (6144) cannot hold an arbiter request (128000) - it must not "
        "be in the chain at all, not just deep in it: %s" % ids)


def test_arbiter_never_admits_an_unrated_model_through_the_proven_bypass(tmp_path):
    """The defect measured live: `nvidia/nemotron-3-nano-omni-30b` (quality: null) passed `eligible()`
    because `quality_relief` + its own high capacity dropped the floor from 70 to 60, and the
    "proven at our size" bypass (a real `bench-big.json` record: answers correctly, tool call not
    disproven) admits any unrated model once the floor is <= 60. arbiter does not judge on "answered
    one correctness probe" - review-static's floor (55) already sits under that line on every other
    tier this file plans, so the bypass stays open there (QUALITY_STRICT_TIERS is arbiter alone) -
    closing it too cost review-static the provider spread design item 2 asks for, measured live."""
    module = conftest.load_model_plan(tmp_path)
    unrated = _model("nim", "unrated-huge-capacity", quality=None, categories={},
                     context=140000, capacity=57600)
    _write_big_bench(module, {("nim", "unrated-huge-capacity"): 3000})
    assert not module.eligible(dict(unrated), ARBITER, _pol(), "arbiter"), (
        "arbiter must not admit an unrated model even when a real bench-big record proves it answers")
    assert module.eligible(dict(unrated), REVIEW_STATIC, _pol(), "review-static"), (
        "review-static keeps the existing 'proven but unrated' bypass - only arbiter closes it")


def test_arbiter_excludes_codestral_by_name_even_at_top_rating(tmp_path):
    """FIM/codestral-style completion models must not be in the arbiter at all - denied by name (not
    by rating), because codestral carries no chat/reasoning rating of its own and led a fallback slot
    through the same unrated bypass the test above closes; a future rating must not reopen it."""
    module = conftest.load_model_plan(tmp_path)
    codestral = _model("mistral", "codestral-2508", quality=None, categories={"reasoning": 95.0},
                       context=140000, capacity=2000)
    pol = _pol(deny={"codestral": {"reason": "not a fit for arbitration", "tiers": ["arbiter"]}})
    assert not module.eligible(dict(codestral), ARBITER, pol, "arbiter")
    # the real policy's own deny entry, loaded from providers.yaml, is exercised in test_deny_policy_*
    # below via the live file - this one proves the mechanism in isolation.


def test_arbiter_head_is_the_highest_quality_eligible_model(tmp_path):
    """No model under a strong rating heads the arbiter when a stronger one is eligible, and codestral
    never heads it even rated top of the pool - the live defect exactly: `ministral-14b-latest`
    (unrated) led over `kimi-k3` (72) and `muse-glimmer-30b` (90)."""
    module = conftest.load_model_plan(tmp_path)
    weak_unrated = _model("mistral", "ministral-14b-latest", quality=None, categories={},
                          context=140000, capacity=2000)
    mid = _model("nim", "kimi-k3", quality=None, categories={"reasoning": 72.0},
                context=140000, capacity=57600)
    strong = _model("nim", "muse-glimmer-30b", quality=None, categories={"reasoning": 90.0},
                    context=140000, capacity=57600)
    codestral = _model("mistral", "codestral-2508", quality=None, categories={"reasoning": 99.0},
                       context=140000, capacity=2000)
    pol = _pol(deny={"codestral": {"reason": "not a fit for arbitration", "tiers": ["arbiter"]}})
    picked = _plan(module, "arbiter", ARBITER, [weak_unrated, mid, strong, codestral], pol)
    ids = [m["id"] for m in picked]
    assert "codestral-2508" not in ids, "codestral must never be in the arbiter, top-rated or not: %s" % ids
    assert picked, "arbiter must have a head"
    assert picked[0]["id"] == "muse-glimmer-30b", (
        "arbiter must lead with the highest real quality rating among eligible models: %s" % ids)


def test_arbiter_deny_policy_in_providers_yaml_excludes_codestral(tmp_path):
    """The real policy, not a hand-built fixture: `codestral` is denied on `arbiter` in the live
    providers.yaml this file ships, with `min_quality: 70`, `min_capacity: 5`, `rating_category:
    reasoning`, matching what is deployed."""
    module = conftest.load_model_plan(tmp_path)
    import pathlib
    policy_path = pathlib.Path(__file__).resolve().parents[1] / "devtools-stacks" / "litellm" / "providers.yaml"
    pol = module.load_yaml(str(policy_path))
    tier = (pol.get("tiers") or {}).get("arbiter")
    assert tier, "providers.yaml must still define an `arbiter` tier"
    codestral = _model("mistral", "codestral-2508", quality=None, categories={"reasoning": 99.0},
                       context=140000, capacity=2000)
    assert not module.eligible(codestral, tier, pol, "arbiter")


def test_a_pin_that_names_no_candidate_is_refused_not_waved_through(tmp_path):
    # 2026-10-07: `plan -> cloud-fast` resolved to no candidate and skipped every gate.
    module = conftest.load_model_plan(tmp_path)
    pin = {"model_name": "cloud-fast", "litellm_params": {"model": "groq/openai/gpt-oss-120b"}}
    assert module.pin_admitted("plan", pin, [], {"request_tokens": 70000}, {}) is False


def test_a_pin_under_the_lanes_request_size_is_refused_by_the_lanes_own_tier(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    monkeypatch.setattr(module, "eligible", lambda *a, **k: True)
    candidate = {"id": "openai/gpt-oss-120b", "provider": "groq"}
    pin = {"model_name": "cloud-fast", "litellm_params": {"model": "groq/openai/gpt-oss-120b"}}
    pol = {"provider_request_cap": {"groq": 7000}}
    assert module.pin_admitted("plan", pin, [candidate], {"request_tokens": 70000}, pol) is False
    assert module.pin_admitted("fast", pin, [candidate], {"request_tokens": 6000}, pol) is True


def _relax_stubs(module, monkeypatch, slow_ids):
    monkeypatch.setattr(module, "below_floor_head", lambda name, tier, picked: ("60", "rated 11.2") if picked[0]["id"] == "weak" else None)
    monkeypatch.setattr(module, "quality_class", lambda row, name, tier: 0 if row["rating"] >= 60 else 1)
    monkeypatch.setattr(module, "published_rating", lambda row, name, tier: row["rating"])
    monkeypatch.setattr(module, "unfit_reason", lambda row, pol: (None, None))
    monkeypatch.setattr(module, "big_unusable", lambda row: False)
    monkeypatch.setattr(module, "over_lane_bound", lambda row, name, pol: row["id"] in slow_ids)
    monkeypatch.setattr(module, "answer_evidence", lambda row, pol: "" if row.get("silent") else "probe")
    monkeypatch.setattr(module, "lane_head_bound", lambda name, pol: 60)


def test_a_slow_strong_head_beats_a_fast_weak_one_when_nothing_clears_both(tmp_path, monkeypatch):
    # Owner, 2026-10-07: speed is relaxed before quality.
    module = conftest.load_model_plan(tmp_path)
    _relax_stubs(module, monkeypatch, {"strong-slow", "stronger-slow"})
    weak = {"id": "weak", "provider": "a", "rating": 11.2}
    slow = {"id": "strong-slow", "provider": "b", "rating": 77.5}
    slower = {"id": "stronger-slow", "provider": "c", "rating": 80, "silent": True}   # no answer seen: never leads
    picked = module.slow_over_weak("code", {}, [weak, slow], [weak, slow, slower], {})
    assert [m["id"] for m in picked] == ["strong-slow", "weak"]


def test_a_head_that_clears_the_floor_is_left_alone(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    _relax_stubs(module, monkeypatch, {"strong-slow"})
    good = {"id": "good", "provider": "a", "rating": 70}
    slow = {"id": "strong-slow", "provider": "b", "rating": 90}
    assert module.slow_over_weak("code", {}, [good, slow], [good, slow], {}) == [good, slow]


def test_code_gives_up_quality_first_and_the_judgement_lanes_give_up_speed(tmp_path):
    # Owner, 2026-10-07: code may be a little weaker but not slow; review/reasoning must be smart and may be slow.
    module = conftest.load_model_plan(tmp_path)
    module.POLICY_CACHE.clear()
    assert module.relax_first("code", {}) == "quality"
    assert module.relax_first("review", {}) == "speed" and module.relax_first("reasoning", {}) == "speed"
    assert module.relax_first("code", {"tiers": {"code": {"relax_first": "speed"}}}) == "speed"
    assert module.lane_head_bound("strong", {}) == module.lane_head_bound("reasoning", {}) == module.HEAD_BUDGET_SHARE * module.CHAIN_BUDGET_SECONDS / (1 + module.TIMEOUT_RETRIES)   # a room waits on every step: half the chain
    assert module.lane_head_bound("review", {}) == module.lane_head_bound("plan", {}) == 300.0, "a lane of few calls that must be right waits for the answer (role head_p95_max)"
    assert module.lane_head_bound("code", {}) == module.head_p95_limit({})
