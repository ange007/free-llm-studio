"""rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment, item 1: every room lane keeps a chain.

Measured 2026-10-04 on LXC 104: `code`, `review` and `reasoning` each had ONE deployment (nvidia_nim
nemotron-3-super) and no fallbacks, because rules that are each reasonable together left nothing behind it:
Google may not sit mid-chain, an unrated model only stands behind rated ones and none was proven, Groq and
Cohere cap a request far under a 70k room call. The fixture below is that day's candidate set; `plan_lane`
is the real function. Fixtures only, never `/etc/litellm/*`.
"""
import json

import conftest

LANE_TIER = {"want": "quality", "request_tokens": 70000, "rating_category": "agentic", "min_quality": 60}


def _row(provider, id_, agentic=None, **extra):
    row = {
        "provider": provider, "id": id_, "quality": (agentic - 10) if agentic is not None else None,
        "context": 200000, "latency": 900, "capacity": 5000, "free": True, "tool_call": True, "bench": None,
        "checked": None, "price_in": 0.0, "price_out": 0.0, "probe_slow": False,
        "categories": ({"agentic": agentic} if agentic is not None else {}),
    }
    row.update(extra)
    return row


def _pol(lane, **overrides):
    pol = {
        "enabled": ["nim", "google", "mistral", "groq", "cohere"], "paid": {}, "paid_tiers": [],
        "paid_fallback_only": [], "require_tool_calls": [lane], "midchain_unsafe": ["google"],
        "capacity": {}, "model_capacity": {}, "local_floor": "qwen3:4b", "chain_depth": 6, "deny": {},
        "quality_relief": 10, "provider_request_cap": {"groq": 7000, "cohere": 100},
        "tiers": {lane: LANE_TIER},
    }
    pol.update(overrides)
    return pol


def _proven(module, *pairs):
    store = {"%s|%s" % pair: {"tools_ok": True, "tools_rate": 1.0, "big_ok": 2, "big_tries": 2,
                              "big_correct": 2, "big_latency": 3000} for pair in pairs}
    with open(module.BIG_BENCH, "w", encoding="utf-8") as fh:
        json.dump(store, fh)


def _today():
    """2026-10-04's candidates for a 70k-token room lane."""
    return [
        _row("nim", "nvidia/nemotron-3-super-120b-a12b", agentic=66.0),
        # nine Gemini models, rated, but Google may not sit mid-chain
        _row("google", "gemini-3.6-flash", agentic=64.0),
        _row("google", "gemini-3.8-flash", agentic=63.0),
        _row("google", "gemini-3.5-flash", agentic=62.0),
        # unrated and unproven: behind the rated ones only
        _row("mistral", "mistral-vibe-cli-fast"),
        _row("mistral", "labs-leanstral-1-5-1"),
        # request caps far under 70000 tokens: never admitted, whatever their rating
        _row("groq", "qwen/qwen3.8-27b", agentic=82.1),
        _row("cohere", "command-a-03-2025", agentic=70.0),
    ]


def _seen(module, rows):
    """Evidence for every fixture row: a probe that passed just now. Widening takes only a link that is shown to work
    on this account (see test_model_plan_widen_evidence.py); this file is about WHICH links, so all of them have it."""
    import time
    with open(module.PROBE_STORE_FILE, "w", encoding="utf-8") as fh:
        json.dump({"%s|%s" % (r["provider"], r["id"]): {"ok": True, "ts": time.time(), "latency": 500} for r in rows}, fh)


def _plan(module, lane, rows, pol=None):
    _seen(module, rows)
    picked, _full = module.plan_lane(lane, LANE_TIER, rows, pol or _pol(lane))
    return picked


def test_todays_candidates_give_code_review_and_reasoning_three_links_on_three_providers(tmp_path, capsys):
    for lane in ("code", "review", "reasoning"):
        module = conftest.load_model_plan(tmp_path)
        _proven(module, ("nim", "nvidia/nemotron-3-super-120b-a12b"))
        picked = _plan(module, lane, _today())
        ids = [m["id"] for m in picked]
        assert len(picked) >= 3, (lane, ids)
        assert len({m["provider"] for m in picked}) >= 2, (lane, ids)
        assert picked[0]["id"] == "nvidia/nemotron-3-super-120b-a12b", (lane, ids)


def test_google_is_only_ever_the_last_link_and_the_relaxations_are_said(tmp_path, capsys):
    module = conftest.load_model_plan(tmp_path)
    _proven(module, ("nim", "nvidia/nemotron-3-super-120b-a12b"))
    picked = _plan(module, "code", _today())
    providers = [m["provider"] for m in picked]
    assert "google" in providers and providers.index("google") == len(providers) - 1, providers
    said = capsys.readouterr().out
    assert "code: widened - an unrated model behind the rated ones" in said
    assert "code: widened - a midchain_unsafe provider as the last link" in said
    assert picked[providers.index("mistral")]["_relaxed"].startswith("an unrated model")


def test_a_deployment_whose_request_cap_is_under_the_lane_is_never_admitted(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    _proven(module, ("nim", "nvidia/nemotron-3-super-120b-a12b"))
    picked = _plan(module, "code", _today())
    assert not {"groq", "cohere"} & {m["provider"] for m in picked}, [m["id"] for m in picked]
    # and it is named among the left-out candidates with its reason
    row = module.WIDEN_NOTES["code"]
    assert any(p == "groq" and "size" in why for _i, p, why in row["dropped"]), row["dropped"]


def test_a_lower_floor_is_the_third_relaxation_and_never_goes_under_twenty_points(tmp_path, capsys):
    module = conftest.load_model_plan(tmp_path)
    _proven(module, ("nim", "nvidia/nemotron-3-super-120b-a12b"))
    rows = [_row("nim", "nvidia/nemotron-3-super-120b-a12b", agentic=66.0),
            _row("mistral", "mistral-medium", agentic=45.0),          # 15 under the floor of 60, past the relief
            _row("groq", "tiny-but-capped", agentic=70.0),            # request cap, never
            _row("openai", "way-down", agentic=35.0)]                 # 25 under: out
    picked = _plan(module, "reasoning", rows, _pol("reasoning", enabled=["nim", "mistral", "openai"]))
    ids = [m["id"] for m in picked]
    assert "mistral-medium" in ids and "way-down" not in ids, ids
    assert "a floor 20 points lower" in capsys.readouterr().out


def test_a_lane_that_cannot_reach_two_links_names_what_it_dropped_in_one_notice(tmp_path, monkeypatch, capsys):
    module = conftest.load_model_plan(tmp_path)
    _proven(module, ("nim", "nvidia/nemotron-3-super-120b-a12b"))
    rows = [_row("nim", "nvidia/nemotron-3-super-120b-a12b", agentic=66.0),
            _row("groq", "qwen/qwen3.8-27b", agentic=82.1)]
    picked = _plan(module, "code", rows)
    assert len(picked) == 1
    row = module.WIDEN_NOTES["code"]
    assert row["short"] is True
    sent = []
    monkeypatch.setattr(module, "notify_warn", lambda text, kind: sent.append((text, kind)))
    module.widen_notice("code", row)
    assert len(sent) == 1 and sent[0][1] == "lane-short-code"
    assert "qwen/qwen3.8-27b" in sent[0][0] and "size" in sent[0][0], sent
    assert "only 1 link(s)" in capsys.readouterr().out


def test_a_lane_already_long_enough_is_left_alone(tmp_path, capsys):
    module = conftest.load_model_plan(tmp_path)
    rows = [_row("nim", "a", agentic=80.0), _row("mistral", "b", agentic=78.0), _row("groq", "c", agentic=76.0),
            _row("openai", "d", agentic=74.0)]
    _proven(module, ("nim", "a"), ("mistral", "b"), ("groq", "c"), ("openai", "d"))
    pol = _pol("code", enabled=["nim", "mistral", "groq", "openai"], provider_request_cap={})
    picked = _plan(module, "code", rows, pol)
    assert len(picked) >= 3
    assert "widened" not in capsys.readouterr().out
