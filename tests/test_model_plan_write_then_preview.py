"""A `model-plan --apply --write` and the `model-plan --apply` preview straight after it plan the same lanes - every lane.

Measured 2026-10-05 on LXC 104: after a write, the preview still differed in `review-static-fb3` and `review-static-fb4` and nowhere
else. Not the probe or verdict reads (an earlier change made the preview read what the write stored): the two links were TIED -
one provider, equal rating, score, penalty, both answering 429 "insufficient balance" - and the planner flips a tied pair on every
run. The tie-break keeps the order the gateway already runs (`previous_position`), then the adjacency rebuild in `chain_for` inserts
the later link of a same-provider pair in front of the earlier one. A write read (A, B) from the old config and wrote (B, A); the
preview read (B, A) as the live order and gave (A, B). Re-running `plan_lane` with the live order set to its own previous output
gave the swap again (checked on the live host with the positions of the two links exchanged: the result followed them backwards).

The test is the property, not the two links: plan every lane, make that plan the live order, plan again; nothing may move.
Fixtures only, never `/etc/litellm/*`.
"""
import copy
import json
import time

import conftest

SINGLE = {"want": "quality", "request_tokens": 20000, "min_quality": 40}
ROOM = {"want": "quality", "request_tokens": 70000, "rating_category": "agentic", "min_quality": 40}
LANES = {"review-static": SINGLE, "arbiter": SINGLE, "review": ROOM, "code": ROOM}


def _row(provider, id_, rating, **extra):
    row = {"provider": provider, "id": id_, "quality": rating, "context": 200000, "latency": 900, "capacity": 5000,
           "free": True, "tool_call": True, "bench": None, "checked": None, "price_in": 0.0, "price_out": 0.0,
           "probe_slow": False, "categories": {"agentic": rating, "coding": rating}}
    row.update(extra)
    return row


def _catalogue():
    """Two providers with a tied pair each (equal in everything the planner reads), and a few links that differ."""
    return [
        _row("nim", "vendor/strong-a", 80.0),
        _row("nim", "vendor/strong-b", 70.0),
        _row("mistral", "vendor/tied-one", 60.0),
        _row("mistral", "vendor/tied-two", 60.0),
        _row("mistral", "vendor/tied-three", 60.0),
        _row("groq", "vendor/other-one", 62.0),
        _row("groq", "vendor/other-two", 62.0),
    ]


def _module(tmp_path, rows):
    module = conftest.load_model_plan(tmp_path)
    now = time.time()
    store = {"%s|%s" % (r["provider"], r["id"]): {"ok": True, "ts": now, "latency": 500} for r in rows}
    for r in rows:                                          # the tied pairs answered 429 when asked: busy, not dead
        if r["id"].startswith("vendor/tied") or r["id"].startswith("vendor/other"):
            store["%s|%s" % (r["provider"], r["id"])] = {"ok": False, "ts": now, "latency": 800,
                                                         "error": "HTTP 429 insufficient balance"}
    with open(module.PROBE_STORE_FILE, "w", encoding="utf-8") as fh:
        json.dump(store, fh)
    bench = {"%s|%s" % (r["provider"], r["id"]): {"tools_ok": True, "tools_rate": 1.0, "big_ok": 2, "big_tries": 2,
                                                  "big_correct": 2, "big_latency": 3000} for r in rows}
    with open(module.BIG_BENCH, "w", encoding="utf-8") as fh:
        json.dump(bench, fh)
    return module


def _pol():
    # `paid_fallback_only` names the lanes as the live policy does: such a lane keeps the order `chain_for` assembled (the lanes that are not
    # named are sorted once more by score, which hides the flip)
    return {"enabled": ["nim", "mistral", "groq"], "paid": {}, "paid_tiers": [], "paid_fallback_only": list(LANES),
            "require_tool_calls": ["review", "code"], "midchain_unsafe": [], "capacity": {}, "model_capacity": {},
            "local_floor": "qwen3:4b", "chain_depth": 6, "deny": {}, "quality_relief": 10, "tiers": dict(LANES)}


def _plan_all(module, rows, live_order):
    """Every lane, in `main()`'s way (shared head bookkeeping), against a live config that holds `live_order` ({lane: [route, ...]})."""
    module.BOOKED.clear()
    module._PREVIOUS.clear()
    module._PREVIOUS["map"] = {lane: {route: index for index, route in enumerate(routes)} for lane, routes in live_order.items()}
    heads, out = set(), {}
    pol = _pol()
    for lane, tier in LANES.items():
        picked, _full = module.plan_lane(lane, tier, copy.deepcopy(rows), pol, heads_taken=heads)
        out[lane] = [module.provider_map.route_prefix(m["provider"]) + m["id"] for m in picked]
    return out


def test_a_write_then_a_preview_gives_no_lane_diff_across_all_lanes(tmp_path):
    rows = _catalogue()
    module = _module(tmp_path, rows)
    written = _plan_all(module, rows, {})                        # the write: whatever order the live config had
    preview = _plan_all(module, rows, written)                   # the preview: the live config is now what was written
    assert preview == written, {lane: (written[lane], preview[lane]) for lane in written if written[lane] != preview[lane]}
    again = _plan_all(module, rows, preview)
    assert again == preview


def test_a_tied_pair_keeps_the_order_the_gateway_already_runs_whichever_it_is(tmp_path):
    rows = _catalogue()
    module = _module(tmp_path, rows)
    base = _plan_all(module, rows, {})["review-static"]
    tied = [route for route in base if "tied-" in route]
    assert len(tied) >= 2, base
    for order in (tied, list(reversed(tied))):
        # the live config runs the tied links in `order`; a re-plan keeps them so
        live = {"review-static": [route for route in base if "tied-" not in route] + order}
        replanned = _plan_all(module, rows, live)["review-static"]
        assert [route for route in replanned if "tied-" in route] == order, (order, replanned)


def test_a_pair_rated_within_the_tie_window_does_not_flip_on_every_write(tmp_path):
    """Measured 2026-10-06 on LXC 104 (`arbiter-fb3` / `-fb4`: opencode-go mimo-v2.6-pro 79.6, minimax-m3 79.4, both spent then; a spent provider is now in no chain at all, so the fixture holds them as plain rows):
    ratings 0.2 apart are one band to `quality_order`, but `settle_ties` wanted them equal to the decimal, so the rebuild's reversal
    stood and the pair swapped places (and max_input_tokens) on every write, every time restarting the proxy.

    The fixture is the smallest of the catalogues a random search over `plan_lane` found flipping (3 in the first ~14, all with an
    opencode-go-like spent provider holding rows within a band of each other); with the fix the same search finds none in 400."""
    rows = [_row("google", "vendor/tied-go0", 69.97), _row("google", "vendor/tied-go1", 69.99), _row("nim", "vendor/tied-ni0", 72.97),
            _row("opencode-go", "vendor/tied-op0", 79.59), _row("opencode-go", "vendor/tied-op1", 69.76),
            _row("opencode-go", "vendor/tied-op2", 61.23), _row("opencode-go", "vendor/tied-op3", 69.76),
            _row("opencode-go", "vendor/tied-op4", 61.27)]
    module = _module(tmp_path, rows)
    saved = dict(LANES)
    LANES.clear()
    LANES["arbiter"] = SINGLE
    try:
        plan = _plan_all(module, rows, {})                       # the write
        history = []
        for _ in range(4):                                       # every preview after it, each reading the one before as live
            plan = _plan_all(module, rows, plan)
            history.append(plan)
        assert all(step == history[0] for step in history), history
    finally:
        LANES.clear()
        LANES.update(saved)
