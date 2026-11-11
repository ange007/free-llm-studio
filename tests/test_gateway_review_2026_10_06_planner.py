"""The planner items of the gateway review of 2026-10-06 (measured on LXC 104): the quality floor is a floor for a lane HEAD, a step is
the size the spend log measured, the lanes of one completion per call head on quality within latency, a deny rule can be scoped to a
provider, and a per-use account with paid use off is explained instead of reported as a catalogue gap.

Fixtures only: fixture rows, a fixture policy, files under tmp_path - never /etc/litellm.
"""
import json
import os
import time

import conftest
from test_model_plan_quality_first import Prober, _evidence, _pol, _row                     # noqa: F401

LITELLM = conftest.GATEWAY_DIR
CODE = {"want": "quality", "request_tokens": 70000, "rating_category": "agentic", "min_quality": 55}
SINGLE = {"want": "quality", "request_tokens": 70000, "rating_category": "agentic", "min_quality": 55}
LANE = "reasoning"


def _qs(name="qs_gw_2026_10_06"):
    return conftest._load_module_from_path(os.path.join(LITELLM, "quota_state.py"), name, {})


def _step_file(path, p90, calls=500, written=None):
    path.write_text(json.dumps({"written": time.time() if written is None else written, "calls": calls, "p50": 46000, "p90": p90}))
    return str(path)


# ------------------------------------------------------------------------------------ 2. the step is measured

def test_the_step_is_the_measured_p90_rounded_up_and_never_above_the_policy_bound(tmp_path):
    qs = _qs()
    now = time.time()
    path = _step_file(tmp_path / "step.json", 52648, written=now)
    assert qs.step_tokens({"step_context_tokens": 100000}, path, now) == 53000
    assert qs.step_tokens({"step_context_tokens": 40000}, path, now) == 40000, "the policy figure is an upper bound"
    assert qs.step_tokens({}, path, now) == 53000
    big = _step_file(tmp_path / "big.json", 130000, written=now)
    assert qs.step_tokens({"step_context_tokens": 100000}, big, now) == 100000


def test_until_a_step_is_measured_it_is_55000_and_a_stale_or_thin_reading_is_not_believed(tmp_path):
    qs = _qs()
    now = time.time()
    assert qs.step_tokens({"step_context_tokens": 100000}, str(tmp_path / "none.json"), now) == 55000
    assert qs.step_tokens({"step_context_tokens": 50000}, str(tmp_path / "none.json"), now) == 50000
    stale = _step_file(tmp_path / "stale.json", 20000, written=now - 4 * 86400)
    thin = _step_file(tmp_path / "thin.json", 20000, calls=10, written=now)
    assert qs.step_tokens({"step_context_tokens": 100000}, stale, now) == 55000
    assert qs.step_tokens({"step_context_tokens": 100000}, thin, now) == 55000


def test_a_pinned_policy_figure_is_the_answer_as_it_stands(tmp_path):
    qs = _qs()
    now = time.time()
    path = _step_file(tmp_path / "step.json", 52648, written=now)
    assert qs.step_tokens({"step_context_tokens": 100000, "step_context_pin": True}, path, now) == 100000


def test_the_planner_reads_the_step_beside_its_config(tmp_path, monkeypatch):
    monkeypatch.delenv("STEP_SIZE_FILE", raising=False)
    module = conftest.load_model_plan(tmp_path)
    pol = {"step_context_tokens": 100000}
    assert module.step_tokens(pol) == 55000
    _step_file(tmp_path / "not-etc-litellm" / "step-size.json", 47000)
    assert module.step_tokens(pol) == 47000


def _tpm_row():
    return _row("google", "fast-flash", agentic=60.0, capacity=5000)


def _tpm_pol(**more):
    pol = _pol(enabled=["google"], provider_tpm={"google": 250000}, min_steps_per_minute=3, step_context_tokens=100000,
               tiers={LANE: CODE}, require_tool_calls=[])
    pol.update(more)
    return pol


def test_a_250000_tokens_a_minute_provider_is_not_demoted_for_steps_that_are_never_that_big(tmp_path, monkeypatch):
    monkeypatch.delenv("STEP_SIZE_FILE", raising=False)
    module = conftest.load_model_plan(tmp_path)
    _step_file(tmp_path / "not-etc-litellm" / "step-size.json", 52648)
    picked, _full = module.plan_lane(LANE, CODE, [_tpm_row()], _tpm_pol(), prober=Prober())
    assert picked[0]["id"] == "fast-flash" and not picked[0].get("_low_tpm"), picked[0]
    # the same provider under the old 100000 figure, which the owner may still pin: 3 x 100000 > 250000
    picked, _full = module.plan_lane(LANE, CODE, [_tpm_row()], _tpm_pol(step_context_pin=True), prober=Prober())
    assert picked[0].get("_low_tpm") == 250000


# ------------------------------------------------------------------------------------ 1. the floor holds for a head

def _fall_back_pol():
    return _tpm_pol(paid={"pp": True}, paid_tiers=[LANE], paid_fallback_only=[LANE], step_context_pin=True,
                    volume_reserve={"tiers": [LANE], "min_capacity": 5000}, require_tool_calls=[LANE],
                    enabled=["google", "nim", "pp"], free_providers=["google", "nim"])


def _reserve_and_fit(module):
    fit = _row("google", "fits-70", agentic=70.0, capacity=5000)               # clears the floor, but short of tokens a minute
    reserve = _row("nim", "reserve-11", agentic=11.2, capacity=57600)           # volume only: rated far under the floor
    _evidence(module, proven=[("google", "fits-70"), ("nim", "reserve-11")])
    return fit, reserve


def test_a_model_under_the_floor_does_not_head_a_lane_while_one_that_clears_it_exists(tmp_path, capsys):
    module = conftest.load_model_plan(tmp_path)
    fit, reserve = _reserve_and_fit(module)
    picked, _full = module.plan_lane(LANE, CODE, [reserve, fit], _fall_back_pol(), prober=Prober())
    ids = [m["id"] for m in picked]
    assert ids[0] == "fits-70", ids
    assert "reserve-11" in ids, "the reserve stays as overflow behind the fitting head"
    assert "NO model that clears the quality floor" not in capsys.readouterr().out


def test_a_model_under_the_floor_may_lead_only_when_nothing_that_fits_is_left_and_the_plan_says_so(tmp_path, capsys):
    module = conftest.load_model_plan(tmp_path)
    _fit, reserve = _reserve_and_fit(module)
    picked, _full = module.plan_lane(LANE, CODE, [reserve], _fall_back_pol(), prober=Prober())
    assert [m["id"] for m in picked][0] == "reserve-11"
    out = capsys.readouterr().out
    assert "[!!] reasoning: NO model that clears the quality floor (55)" in out and "rated 11.2" in out


def test_below_floor_head_names_a_head_under_the_floor_and_no_other(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    assert module.below_floor_head(LANE, CODE, [_row("nim", "weak", agentic=11.2)]) == ("55", "rated 11.2")
    assert module.below_floor_head(LANE, CODE, [_row("nim", "unrated", quality=None)]) == ("55", "unrated")
    assert module.below_floor_head(LANE, CODE, [_row("nim", "ok", agentic=55.0)]) is None
    assert module.below_floor_head("fast", CODE, [_row("nim", "weak", agentic=11.2)]) is None, "a lane of one completion has no head rule"


# ------------------------------------------------------------------------------------ 3. quality within latency

def _latency(module, tmp_path, rows):
    table = {}
    for provider, model, p95 in rows:                                # filed as `model-reliability` files it: the store key its address proves
        params = module.provider_map.written_params(provider, model)
        table[module.provider_map.store_key(params) or params["model"]] = {"n": 120, "p50": p95 / 2.0, "p95": p95}
    with open(module.RELIABILITY, "w", encoding="utf-8") as handle:
        json.dump({"_latency": {"deployments": table}}, handle)


def _single_pol(**more):
    pol = _pol(enabled=["nim", "google", "groq"], require_tool_calls=[], tiers={"review-static": SINGLE},
               midchain_unsafe=["google"], head_p95_seconds=60)
    pol.update(more)
    return pol


def test_a_single_shot_lane_is_headed_by_quality_inside_the_latency_bound(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    strong_slow = _row("nim", "strong-slow", agentic=82.0)
    good_fast = _row("groq", "good-fast", agentic=72.0)
    rows = [strong_slow, good_fast]
    before, _full = module.plan_lane("review-static", SINGLE, [dict(r) for r in rows], _single_pol(), prober=Prober())
    assert before[0]["id"] == "strong-slow", "no latency measured: quality leads, as it did"
    _latency(module, tmp_path, [("nim", "strong-slow", 203.0), ("groq", "good-fast", 4.0)])
    module._JSON_CACHE.clear()
    inside, _full = module.plan_lane("review-static", SINGLE, [dict(r) for r in rows], _single_pol(), prober=Prober())
    assert inside[0]["id"] == "strong-slow", "203 s is inside a lane of few calls' 300 s bound (role head_p95_max): it still leads"
    _latency(module, tmp_path, [("nim", "strong-slow", 350.0), ("groq", "good-fast", 4.0)])
    module._JSON_CACHE.clear()
    after, _full = module.plan_lane("review-static", SINGLE, [dict(r) for r in rows], _single_pol(), prober=Prober())
    ids = [m["id"] for m in after]
    assert ids[0] == "good-fast", ids
    assert "strong-slow" in ids and ids.index("strong-slow") > 0, "the slow one stays in the chain, behind"


def test_a_single_shot_lane_keeps_a_link_the_midchain_rule_would_cut_from_a_conversation(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    rows = [_row("nim", "head-nim", agentic=80.0), _row("google", "second-google", agentic=75.0)]
    one_shot, _f = module.plan_lane("review-static", SINGLE, [dict(r) for r in rows], _single_pol(), prober=Prober())
    assert "second-google" in [m["id"] for m in one_shot]
    pol = _pol(enabled=["nim", "google"], require_tool_calls=[LANE], tiers={LANE: CODE}, midchain_unsafe=["google"])
    loop, _f = module.plan_lane(LANE, CODE, [dict(r) for r in rows], pol, prober=Prober())
    assert "second-google" not in [m["id"] for m in loop[1:]], "a room lane still cuts it"


def test_the_lead_lane_puts_a_route_over_the_head_bound_behind_the_ones_inside_it(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    assert module.lead() is not None
    slow = _row("nim", "slow-80", quality=80.0, context=200000)
    fast = _row("groq", "fast-72", quality=72.0, context=200000)
    pol = _pol(enabled=["nim", "groq"], tiers={}, head_p95_seconds=60)
    head = module.plan_lead([dict(slow), dict(fast)], [], pol)[0]["id"]
    assert head == "slow-80"
    _latency(module, tmp_path, [("nim", "slow-80", 350.0), ("groq", "fast-72", 4.0)])      # over the lane's 300 s bound (role head_p95_max)
    module._JSON_CACHE.clear()
    chain = module.plan_lead([dict(slow), dict(fast)], [], pol)
    assert [m["id"] for m in chain] == ["fast-72", "slow-80"]
    # the per-provider cap must not drop the slow route altogether: it is the last of the free links
    more = [_row("nim", "n1-71", quality=71.0, context=200000), _row("nim", "n2-70", quality=70.0, context=200000)]
    chain = module.plan_lead([dict(slow), dict(fast)] + [dict(r) for r in more], [], pol)
    assert [m["id"] for m in chain][-1] == "slow-80" and [m["id"] for m in chain][0] == "fast-72"
    assert len(chain) == 4


# ------------------------------------------------------------------------------------ 6. a deny scoped to a provider

def test_a_deny_with_providers_holds_only_those_and_a_bare_string_holds_every_copy(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    here = _row("opencode-zen", "glm-5.3-flash", agentic=70.0)
    there = _row("nim", "z-ai/glm-5.3-flash", agentic=70.0)
    bare = _pol(deny={"glm-5.3-flash": "the free window closed on 2026-08-24"})
    assert module.denied(here, "code", bare) and module.denied(there, "code", bare), "a bare string holds both"
    scoped = _pol(deny={"glm-5.3-flash": {"reason": "the free window closed on 2026-08-24", "providers": ["opencode-zen"]}})
    assert module.denied(here, "code", scoped)
    assert module.denied(there, "code", scoped) == ""


def test_check_names_a_deny_with_no_provider_that_holds_the_copies_of_several(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    rows = [_row("opencode-zen", "glm-5.3-flash", agentic=70.0), _row("nim", "z-ai/glm-5.3-flash", agentic=70.0),
            _row("groq", "other-model", agentic=70.0)]
    bare = _pol(deny={"glm-5.3-flash": "closed", "other-model": "x"})
    assert module.unscoped_deny_spread(rows, bare) == [("glm-5.3-flash", ["nim", "opencode-zen"])]
    scoped = _pol(deny={"glm-5.3-flash": {"reason": "closed", "providers": ["opencode-zen"]}})
    assert module.unscoped_deny_spread(rows, scoped) == []


def test_the_shipped_policy_has_no_hand_deny_for_a_closed_free_window_and_the_example_documents_the_form():
    # The bare "glm-5.3-flash: the free window closed" deny was an agent's (2026-09-24, ceaafe4), not the owner's, and held every
    # provider's copy; a closed free window now shows as a price, so it is gone (owner, 2026-10-06).
    import yaml
    with open(os.path.join(conftest.RIG_GATEWAY_DIR, "providers.yaml"), encoding="utf-8") as handle:
        deny = (yaml.safe_load(handle) or {}).get("deny") or {}
    assert "glm-5.3-flash" not in deny
    with open(os.path.join(conftest.CORE_ROOT, "policy", "providers.example.yaml"), encoding="utf-8") as handle:
        text = handle.read()
    assert "providers: [" in text and "bare string holds the model at EVERY provider" in text


# ------------------------------------------------------------------------------------ 5. a per-use account with paid off

def test_a_metered_account_with_paid_use_off_is_explained_and_not_reported_as_a_catalogue_gap(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    monkeypatch.setattr(module.lane_policy, "is_metered", lambda name: name == "per-use")
    monkeypatch.setattr(module.provider_map, "entry_of", lambda name: {"free": False} if name == "per-use" else None)
    lines = module.catalogue_notes(["per-use", "gap"], ["per-use", "gap"], set(), {"per-use"}, [], _pol())
    text = "\n".join(lines)
    assert "per-use: the registry says it bills per use and paid use is off" in text and "paid: {per-use: true}" in text
    assert "not in the catalogue: gap" in text and "not in the catalogue: per-use" not in text
    assert "per-use is in `free_providers` but the registry says it bills per use" in text
    on = module.catalogue_notes(["per-use"], ["per-use"], {"per-use"}, set(), [], _pol())
    assert "not in the catalogue: per-use" in "\n".join(on), "with paid on, an empty basket IS a gap"


def test_the_registry_reads_sambanova_by_its_own_listing_and_calls_it_metered():
    with open(os.path.join(LITELLM, "providers-registry.json"), encoding="utf-8") as handle:
        entries = {e["id"]: e for e in json.load(handle)["providers"]}
    entry = entries["sambanova"]
    assert entry["free"] is False and entry["adapter"]["catalog"]["url"].endswith("/v1/models")
    assert entry["adapter"]["catalog"]["auth"] == "bearer"
    with open(os.path.join(conftest.REPO_ROOT, "docs", "providers-registry.json"), encoding="utf-8") as handle:
        assert json.load(handle) == json.load(open(os.path.join(LITELLM, "providers-registry.json"), encoding="utf-8"))


def test_a_listing_that_prints_a_price_states_it(tmp_path, monkeypatch):
    import importlib.machinery
    import importlib.util
    import sys
    # model-catalog puts /usr/local/lib/free-llm at sys.path[0] and never takes it out: left there, a later test
    # imports the INSTALLED rigcore instead of this checkout's. monkeypatch puts the original list back.
    monkeypatch.setattr(sys, "path", list(sys.path))
    loader = importlib.machinery.SourceFileLoader("t_catalog_gw", os.path.join(LITELLM, "model-catalog"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    catalog = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(catalog)
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"providers": [{"id": "per_token", "allowance": "per-token", "env": ["PT_KEY"],
                                                   "adapter": {"catalog": {"url": "https://pt.test/v1/models", "auth": "bearer"}}}]}))
    monkeypatch.setattr(catalog, "OLLAMA_REGISTRY", str(registry))
    monkeypatch.setattr(catalog, "key", lambda name: "k")
    monkeypatch.setattr(catalog, "get", lambda url, headers=(): {"data": [
        {"id": "m/priced", "context_length": 131072, "pricing": {"prompt": "0.00000060", "completion": "0.00000120"}},
        {"id": "m/zero", "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "m/unpriced"}]})
    rows = {r["id"]: r for r in catalog.registry_listing("per-token")}
    assert rows["m/priced"]["free"] is False and rows["m/priced"]["price_in"] == 0.6 and rows["m/priced"]["price_out"] == 1.2
    assert rows["m/priced"]["price_source"] == "the provider's own listing"
    assert rows["m/zero"]["free"] is True
    assert rows["m/unpriced"]["free"] is None and rows["m/unpriced"]["price_in"] is None


def test_a_live_member_of_the_lead_lane_the_cap_would_drop_stays_unless_a_newcomer_is_clearly_better(tmp_path):
    # Measured 2026-10-12/13: `lead` flipped 12 times in 36 h between two members at the cap's edge, one restart each.
    module = conftest.load_model_plan(tmp_path)
    top, newcomer, member = (_row("nim", "top-80", quality=80.0, context=200000), _row("groq", "new-72", quality=72.0, context=200000),
                             _row("groq", "old-71", quality=71.0, context=200000))
    pol = _pol(enabled=["nim", "groq"], tiers={}, lead_free_per_provider=1)

    def lead(live):
        module._PREVIOUS.clear()
        module._PREVIOUS["map"] = {"lead": {module._route_of(r): i for i, r in enumerate(live)}}
        module._PREVIOUS["live"] = {"lead": [(module._route_of(r), None) for r in live]}
        return [m["id"] for m in module.plan_lead([dict(top), dict(newcomer), dict(member)], [], pol)]

    assert lead([]) == ["top-80", "new-72"], "nothing live: the cap's choice"
    assert lead([top, member]) == ["top-80", "old-71"], "1 point is no margin: the live member stays in the newcomer's place"
    better = dict(newcomer, quality=90.0)
    module._PREVIOUS["live"]["lead"] = [(module._route_of(r), None) for r in (top, member)]
    assert [m["id"] for m in module.plan_lead([dict(top), better, dict(member)], [], pol)][:2] == ["new-72", "top-80"], "a clearly better one replaces it"
