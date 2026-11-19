"""A measured capability failure EXCLUDES a model from the lanes that need the capability; it is not moved down the chain (wave 1 of the
model-allocation review, change 4).

`demote_unfit` kept an `agent_unfit` model as "a fallback of last resort", and the chain builder put the local model at the bottom of every
chain it could hold: 27 of plan-paid's 61 answers on 2026-10-07 came from a 4B local model, and review-static's top answerer was a model the
planner denied elsewhere. Now, in a room lane (role `shape: loop`) or a decisive lane (lead, plan-paid, arbiter, review-static, last-chance):

  * a model the policy names unfit (`agent_unfit`) is in no chain,
  * a model whose tool call was measured failing is in no chain of a lane that works by tool calls,
  * the local model is in no chain unless the lane's policy says `local_capable: true`,
  * and a lane left with no candidate is EMPTY - `plan_lane` returns `[]`, the write refuses an emptied lane, `lead` / `last-chance` do not
    exist and their callers take the next rung.

A lane that is neither (bulk, fast, snippet, condense) is as it was. Fixtures only; the planner functions on a catalogue and a policy.
"""
import conftest

CODE = {"want": "quality", "request_tokens": 4000, "min_quality": 30}
PLAN_PAID = {"want": "quality", "request_tokens": 4000, "min_quality": 30}
FAST = {"want": "speed", "request_tokens": 4000, "min_quality": 30}


def _row(provider, id_, quality=70.0, **extra):
    row = {"provider": provider, "id": id_, "quality": quality, "context": 100000, "latency": 900, "capacity": 5000, "free": True,
           "tool_call": True, "categories": {}, "bench": None, "checked": None, "price_in": 0.0, "price_out": 0.0, "probe_slow": False}
    row.update(extra)
    return row


def _pol(**overrides):
    pol = {"enabled": ["nim", "groq", "ollama"], "paid": {}, "paid_tiers": [], "paid_fallback_only": [], "require_tool_calls": [],
           "midchain_unsafe": [], "capacity": {"nim": 5000, "groq": 5000}, "model_capacity": {}, "local_floor": "qwen3:4b",
           "chain_depth": 6, "deny": {}, "tiers": {"code": CODE, "plan-paid": PLAN_PAID, "fast": FAST}}
    pol.update(overrides)
    return pol


def _ids(module, name, tier, rows, pol):
    picked, _full = module.plan_lane(name, tier, rows, pol)
    return [m["id"] for m in picked]


def test_an_agent_unfit_model_is_in_no_chain_of_a_room_lane_or_a_decisive_lane_and_demote_unfit_is_gone(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    assert not hasattr(module, "demote_unfit")
    rows = [_row("nim", "good-a", 80), _row("groq", "good-b", 75), _row("nim", "ling-3.0-flash-vl", 85)]
    pol = _pol(agent_unfit={"ling-3.0-flash": "cannot carry an agent loop"})
    for name, tier in (("code", CODE), ("plan-paid", PLAN_PAID)):
        ids = _ids(module, name, tier, rows, pol)
        assert "ling-3.0-flash-vl" not in ids and {"good-a", "good-b"} <= set(ids), "%s: excluded, not moved down: %s" % (name, ids)
    assert "unfit" in module.denied(rows[2], "code", pol) or "agent_unfit" in module.denied(rows[2], "code", pol)
    assert "ling-3.0-flash-vl" in _ids(module, "fast", FAST, rows, pol), "a lane that is neither keeps it: the name list describes agent loops"


def test_a_tool_call_measured_failing_excludes_from_a_lane_that_calls_tools_and_not_from_one_completion_per_call(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    rows = [_row("nim", "talker", 80), _row("groq", "caller", 70)]
    real = module.big_for
    monkeypatch.setattr(module, "big_for", lambda item: {"tools_ok": False} if item["id"] == "talker" else real(item))
    assert module.capability_barred(rows[0], "code", _pol()) == "its tool call was measured failing"
    assert module.capability_barred(rows[0], "review-static", _pol()) == "", "one completion per call has no tool to call"
    assert module.capability_barred(rows[1], "code", _pol()) == ""
    assert "talker" not in _ids(module, "code", CODE, rows, _pol())


def test_the_local_model_is_not_a_fallback_of_a_lane_that_decides_unless_the_lane_says_local_capable(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    local = _row("ollama", "qwen3:4b", 40, context=262144, capacity=1000000)
    cloud = [_row("nim", "good-a", 80), _row("groq", "good-b", 75)]
    rows = cloud + [local]
    for name, tier in (("code", CODE), ("plan-paid", PLAN_PAID)):
        ids = _ids(module, name, tier, rows, _pol())
        assert "qwen3:4b" not in ids and ids, "%s keeps its cloud links and not the floor: %s" % (name, ids)
    marked = _pol(tiers={"code": dict(CODE, local_capable=True), "plan-paid": PLAN_PAID, "fast": FAST})
    ids = _ids(module, "code", marked["tiers"]["code"], rows, marked)
    assert ids[-1] == "qwen3:4b", "the lane that says it can use the local model has it, last: %s" % ids
    assert _ids(module, "fast", FAST, rows, _pol())[-1] == "qwen3:4b", "a lane that is not decisive is as it was"


def test_a_decisive_lane_with_no_candidate_left_is_empty_so_the_write_refuses_and_a_caller_takes_the_next_rung(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    local = _row("ollama", "qwen3:4b", 40, context=262144, capacity=1000000)
    unfit = _row("nim", "ling-3.0-flash-vl", 85)
    pol = _pol(agent_unfit={"ling-3.0-flash": "cannot carry an agent loop"})
    assert _ids(module, "plan-paid", PLAN_PAID, [local, unfit], pol) == [], "no weak model answers in its place"
    decisive = module.lane_roles.lanes_where(pol, "shape", "decisive")
    assert module.LEAD_LANE in decisive and module.LAST_CHANCE_LANE in decisive
    for lane in ("lead", "plan-paid", "arbiter", "review-static", "last-chance"):
        assert module.role(lane, pol)["shape"] == "decisive", lane
    assert {lane for lane in module.lane_roles.lanes_where(pol, "shape", "loop") if not module.lane_roles.is_variant(lane, pol)} == \
        {"code", "plan", "review", "reasoning", "strong", "interactive", "vision"}, "the shipped loop lanes (core fa781282 adds the opt-in vision lane; its -free variants are derived)"
