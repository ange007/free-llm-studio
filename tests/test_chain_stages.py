"""`modelplan.chain` after S9b of docs/research/2026-10-12-model-plan-split-design.md: `chain_for` is four stages (`candidates`, `select`, `tail`,
`finish`) and `plan_lane` runs `PASSES`, the reorders `main()` applies, one function each. The golden and the differential run of the split prove the
split changed nothing; these tests hold what the split is for: each stage can be called alone with what the stage before it returns, and a pass is a
function in a list.
"""
import sys

import conftest


def _model(provider, id_, quality=70.0, latency=1000, capacity=1000, **extra):
    row = {"provider": provider, "id": id_, "quality": quality, "context": 100000, "latency": latency, "capacity": capacity, "free": True,
           "tool_call": True, "categories": {}, "bench": None, "checked": None, "price_in": 0.0, "price_out": 0.0, "probe_slow": False}
    row.update(extra)
    return row


def _pool():
    """Four free providers, two rows each, and the local model."""
    return [_model("nim", "nim-a", 80, 900, 57600), _model("nim", "nim-b", 60, 1200, 57600),
            _model("mistral", "mis-a", 75, 800, 2000), _model("mistral", "mis-b", 55, 1500, 2000),
            _model("groq", "groq-a", 70, 400, 1000), _model("groq", "groq-b", 50, 700, 1000),
            _model("openrouter", "or-a", 65, 1100, 1000),
            _model("ollama", "qwen3:4b", 20, 8000, 100000)]


POL = {
    "enabled": ["nim", "mistral", "groq", "openrouter", "ollama"], "paid": {}, "paid_tiers": [], "paid_fallback_only": [],
    "require_tool_calls": [], "midchain_unsafe": [], "capacity": {"nim": 57600, "mistral": 2000, "groq": 1000, "openrouter": 1000},
    "model_capacity": {}, "local_floor": "qwen3:4b", "chain_depth": 6, "deny": {},
    "tiers": {"fast": {"want": "speed", "request_tokens": 6000, "min_quality": 30}},
}
FAST = {"want": "speed", "request_tokens": 6000, "min_quality": 30}


def _chain(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    return module, sys.modules["modelplan.chain"]


class _Prober:
    """A prober that refuses one route and answers the rest."""

    def __init__(self, refuse=()):
        self.refuse = set(refuse)
        self.asked = []

    def probe_cached(self, provider, model, timeout=30, force=False, store=None):
        self.asked.append((provider, model))
        if model in self.refuse:
            return {"ok": False, "error": "HTTP 404 gone"}
        return {"ok": True, "latency": 300, "when": "now"}


def test_chain_for_is_the_four_stages_in_order(tmp_path, capsys):
    """The wrapper adds nothing: the stages called by hand on the same input say the same and return the same chain."""
    _module, chain = _chain(tmp_path)
    got = chain.chain_for("fast", FAST, _pool(), POL)
    said = capsys.readouterr().out
    models = chain._eligibility.lane_pool("fast", _pool(), POL)
    eligible_models, by_provider, order, rejected = chain.candidates("fast", FAST, models, POL, "speed", 6)
    picked = chain.select("fast", FAST, POL, "speed", 6, eligible_models, by_provider, order, rejected)
    picked, slow = chain.tail("fast", FAST, models, POL, picked)
    by_hand = chain.finish("fast", FAST, POL, picked, slow)
    assert [m["id"] for m in got] == [m["id"] for m in by_hand]
    assert said == capsys.readouterr().out
    assert got and got[-1]["id"] == "qwen3:4b", "the local model is the floor"


def test_candidates_groups_the_eligible_rows_by_provider_and_names_what_a_probe_refused(tmp_path):
    _module, chain = _chain(tmp_path)
    prober = _Prober(refuse={"groq-a"})
    models = chain._eligibility.lane_pool("fast", _pool(), POL)
    eligible_models, by_provider, order, rejected = chain.candidates("fast", FAST, models, POL, "speed", 6, prober=prober)
    assert {m["id"] for m in eligible_models} >= {"nim-a", "mis-a", "groq-a"}
    assert set(order) == set(by_provider) and len(order) == len(set(order))
    assert all(m["provider"] == prov for prov, rows in by_provider.items() for m in rows)
    assert [(mid, prov) for mid, prov, _why in rejected] == [("groq-a", "groq")]
    assert "groq-a" not in {m["id"] for rows in by_provider.values() for m in rows}, "a refused route is not a candidate"
    assert ("nim", "nim-a") in prober.asked


def test_select_never_puts_one_provider_twice_in_a_row_while_another_is_left(tmp_path):
    _module, chain = _chain(tmp_path)
    models = chain._eligibility.lane_pool("fast", _pool(), POL)
    eligible_models, by_provider, order, rejected = chain.candidates("fast", FAST, models, POL, "speed", 5)
    picked = chain.select("fast", FAST, POL, "speed", 5, eligible_models, by_provider, order, rejected)
    assert 1 <= len(picked) <= 5
    assert all(a["provider"] != b["provider"] for a, b in zip(picked, picked[1:]))


def test_tail_keeps_an_unproven_row_behind_the_proven_ones_and_the_local_model_last(tmp_path):
    _module, chain = _chain(tmp_path)
    models = _pool()
    models[1]["probe_slow"] = True                                  # nim-b: "we did not wait long enough" - not a proven head
    models = chain._eligibility.lane_pool("fast", models, POL)
    picked = [m for m in models if m["id"] in ("nim-a", "nim-b", "mis-a")]
    picked, slow = chain.tail("fast", FAST, models, POL, picked)
    assert [m["id"] for m in picked] == ["nim-a", "mis-a", "nim-b", "qwen3:4b"]
    assert picked[2]["_unproven"] is True
    assert slow == [], "only a row that does not answer at our size goes behind the local model"


def test_finish_puts_the_slow_behind_the_chain_and_removes_a_repeat(tmp_path, capsys):
    _module, chain = _chain(tmp_path)
    a, b = _model("nim", "nim-a"), _model("mistral", "mis-a")
    slow = _model("groq", "groq-slow", latency=70000, **{"_slow": True})
    out = chain.finish("fast", FAST, POL, [a, b, dict(a)], [slow])
    assert sorted(m["id"] for m in out[:2]) == ["mis-a", "nim-a"] and out[2]["id"] == "groq-slow" and len(out) == 3
    said = capsys.readouterr().out
    assert "repeat removed from the chain: nim-a" in said
    assert "to the tail, after the local one: groq-slow" in said


def test_plan_lane_runs_the_passes_in_the_order_of_the_list_and_hands_each_the_chain_so_far(tmp_path, monkeypatch):
    module, chain = _chain(tmp_path)
    seen = []

    def one(lane, picked):
        seen.append(("one", lane.name, [m["id"] for m in picked]))
        return list(reversed(picked))

    def two(lane, picked):
        seen.append(("two", lane.full is not picked, [m["id"] for m in picked]))
        return picked

    monkeypatch.setattr(chain, "PASSES", (one, two))
    picked, full = module.plan_lane("fast", FAST, _pool(), POL)
    assert [s[0] for s in seen] == ["one", "two"]
    assert seen[0][2] == [m["id"] for m in full], "the first pass gets chain_for's chain"
    assert seen[1][2] == list(reversed(seen[0][2])), "the second gets what the first returned"
    assert [m["id"] for m in picked] == seen[1][2]


def test_the_passes_are_these_in_this_order(tmp_path):
    """The order is the order of the planner's rules (a later one wins a conflict): a new rule is a function and one line in `PASSES`."""
    _module, chain = _chain(tmp_path)
    assert [p.__name__ for p in chain.PASSES] == ["_score_the_top", "_cut_midchain", "_reorder", "_widen", "_settle", "_hold", "_serve", "_apart", "_audition", "_favoured", "_one_per_model"]
