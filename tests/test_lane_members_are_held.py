"""Stable lanes S2: a live lane member is replaced only for a reason (docs/research/2026-10-11-stable-lanes-and-wave-2.md).

Measured on 104: 22 restarts on 2026-10-10; one 23:55 write changed `fast`'s head and every link behind it, gave `condense`
a new head and dropped `plan-fb5`. Only the head had hysteresis. Now every member follows one rule (owner, 2026-10-11): a
member that works stays unless a challenger is 5 points better AND it has served 24 h; a member that does not work leaves
at once; a busy probe is not "does not work". `since` rides in the row's model_info and restarts nothing.
"""
import json
import os
import sys

import conftest
from test_model_plan_quality_first import LANE, REASONING, _pol, _row                       # noqa: F401

LITELLM = conftest.GATEWAY_DIR
sys.path.insert(0, LITELLM)
import gateway_store                                                     # noqa: E402
import plan_gate                                                         # noqa: E402

NOW = 1791100000.0
RULES = plan_gate.policy({})
RATING = {"h": 90, "a": 80, "b": 70, "c": 60, "d": 62, "e": 75}         # d is 2 points over c, e is 15


def _route(row):
    return row["id"]


def _beats(challenger, member):
    return "rated %d against %d" % (RATING[challenger["id"]], RATING[member["id"]]) \
        if RATING[challenger["id"]] - RATING[member["id"]] >= RULES["margin"] else ""


def _hold(picked, live, dead=(), pool=None):
    rows = {name: {"id": name} for name in RATING}
    said = []
    out = plan_gate.hold_members([rows[n] for n in picked], live, pool or rows, _route,
                                 lambda row: "refused" if row["id"] in dead else "", _beats, RULES, NOW, said.append)
    return [row["id"] for row in out], said


def test_a_flip_flop_writes_nothing():
    live = [("h", None), ("a", None), ("b", None), ("c", NOW - 3600)]
    writes = 0
    for turn in range(10):
        proposed = ["h", "a", "b", "d"] if turn % 2 == 0 else ["h", "a", "b", "c"]
        out, _said = _hold(proposed, live)
        writes += out != [route for route, _since in live]
    assert writes == 0


def test_a_dead_member_leaves_at_once_and_its_replacement_stands():
    out, said = _hold(["h", "a", "b", "d"], [("h", None), ("a", None), ("b", None), ("c", NOW)], dead=("c",))
    assert out == ["h", "a", "b", "d"] and "refused" in said[0]


def test_a_member_gone_from_the_pool_leaves_at_once():
    rows = {name: {"id": name} for name in RATING if name != "c"}
    out, _said = _hold(["h", "a", "b", "d"], [("h", None), ("a", None), ("b", None), ("c", NOW)], pool=rows)
    assert out == ["h", "a", "b", "d"]


def test_a_clearly_better_newcomer_waits_for_the_dwell():
    live = [("h", None), ("a", None), ("c", NOW - 3600)]
    assert _hold(["h", "a", "e"], live)[0] == ["h", "a", "c"], "15 points better, but c entered an hour ago"
    live = [("h", None), ("a", None), ("c", NOW - 24 * 3600)]
    assert _hold(["h", "a", "e"], live)[0] == ["h", "a", "e"], "after 24 h it is replaced"


def test_a_shorter_chain_drops_a_member_without_holding_it():
    assert _hold(["h", "a"], [("h", None), ("a", None), ("b", None)])[0] == ["h", "a"]


def test_since_is_carried_stamped_for_a_newcomer_and_left_out_for_a_row_from_before_the_record():
    def row(name, model, since=None):
        out = {"model_name": name, "litellm_params": {"model": model}, "model_info": {"max_input_tokens": 1}}
        if since is not None:
            out["model_info"]["since"] = since
        return out
    before = {"model_list": [row("code", "p/a", 100), row("code-fb1", "p/b"), row("fast", "p/b", 200)]}
    cfg = {"model_list": [row("code", "p/a"), row("code-fb2", "p/b"), row("code-fb3", "p/c"), row("fast-fb1", "p/a")]}
    assert plan_gate.stamp_since(before, cfg, NOW) == 2
    assert [r["model_info"].get("since") for r in cfg["model_list"]] == [100, None, int(NOW), int(NOW)]


def test_recording_since_is_no_restart():
    rows = [{"model_name": "code", "litellm_params": {"model": "p/a", "timeout": 120}, "model_info": {"max_input_tokens": 1}}]
    running = {"model_list": rows, "router_settings": {"fallbacks": []}}
    stamped = json.loads(json.dumps(running))
    stamped["model_list"][0]["model_info"]["since"] = int(NOW)
    assert not gateway_store.needs_restart(running, stamped)
    stamped["model_list"][0]["model_info"]["max_input_tokens"] = 2
    assert gateway_store.needs_restart(running, stamped), "the rest of model_info still counts"


def test_the_planner_holds_a_live_member_its_probe_read_busy_and_drops_one_it_read_refused(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    head, kept, busy, newcomer = (_row("nim", "head", agentic=80.0), _row("groq", "kept", agentic=75.0),
                                  _row("nim", "busy", agentic=72.0), _row("groq", "newcomer", agentic=73.0))
    module._PREVIOUS.clear()
    module._PREVIOUS["map"] = {LANE: {module._route_of(r): i for i, r in enumerate((head, kept, busy))}}
    module._PREVIOUS["live"] = {LANE: [(module._route_of(r), NOW - 3600) for r in (head, kept, busy)]}
    models = [head, kept, busy, newcomer]
    probes = {"nim|busy": {"ok": False, "ts": NOW, "error": "HTTP 429 rate limit exceeded"}}
    with open(module.PROBE_STORE_FILE, "w", encoding="utf-8") as handle:
        json.dump(probes, handle)
    out = module.hold_members(LANE, REASONING, [head, kept, newcomer], models, _pol(), now=NOW)
    assert [r["id"] for r in out] == ["head", "kept", "busy"], "a 429 is a busy minute, and 1 point is no margin"
    probes["nim|busy"]["error"] = "HTTP 402 payment required"
    with open(module.PROBE_STORE_FILE, "w", encoding="utf-8") as handle:
        json.dump(probes, handle)
    module._JSON_CACHE.clear()
    out = module.hold_members(LANE, REASONING, [head, kept, newcomer], models, _pol(), now=NOW)
    assert [r["id"] for r in out] == ["head", "kept", "newcomer"], "a refusal removes it at once"


# --- an allowance used up is a clock's, not the member's: it stays listed (13 Oct; replay of 4 days of snapshots: 80 of 294
# removals and 20 of 157 re-adds under a day were quota-spent or daily-limit members taken out and brought back) -----------
def _hold_spent(picked, live, spent=(), dead=()):
    rows = {name: {"id": name} for name in RATING}
    said = []
    out = plan_gate.hold_members([rows[n] for n in picked], live, rows, _route,
                                 lambda row: "refused" if row["id"] in dead else "", _beats, RULES, NOW, said.append,
                                 spent=lambda row: row["id"] in spent)
    return [row["id"] for row in out], said


def test_a_spent_live_member_stays_and_the_newcomer_that_would_have_replaced_it_does_not_come():
    live = [("h", None), ("a", None), ("b", NOW - 3600)]
    out, said = _hold_spent(["h", "a", "d"], live, spent=("b",))                  # b's account is spent: d was proposed for its place
    assert out == ["h", "a", "b"] and "b stays in place of d" in said[0]
    live = [("h", None), ("a", None), ("b", None), ("c", NOW - 3600)]
    assert _hold_spent(["h", "a", "b"], live, spent=("c",))[0] == ["h", "a", "b", "c"], "no newcomer to displace: the member stays listed"


def test_a_substitute_comes_only_when_the_lane_would_have_no_unspent_member():
    live = [("h", None), ("a", None), ("b", NOW - 3600)]
    out, said = _hold_spent(["d"], live, spent=("h", "a", "b"))
    assert out == ["d", "h", "a", "b"], "the substitute leads: a spent member is never put back at the head"
    assert not any("in place of" in line for line in said), "nothing is displaced when no unspent member is left"


def test_a_spent_member_that_is_also_dead_leaves_at_once():
    live = [("h", None), ("a", None), ("b", NOW)]
    assert _hold_spent(["h", "a", "d"], live, spent=("b",), dead=("b",))[0] == ["h", "a", "d"]


def test_the_planner_reads_a_spent_allowance_as_not_dead(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    head, kept, spent = (_row("nim", "head", agentic=80.0), _row("groq", "kept", agentic=75.0),
                         _row("nim", "spent", agentic=72.0, _spent=NOW + 3600))
    newcomer = _row("groq", "newcomer", agentic=73.0)
    module._PREVIOUS.clear()
    module._PREVIOUS["map"] = {LANE: {module._route_of(r): i for i, r in enumerate((head, kept, spent))}}
    module._PREVIOUS["live"] = {LANE: [(module._route_of(r), NOW - 3600) for r in (head, kept, spent)]}
    from modelplan import state as _state
    monkeypatch.setattr(_state, "SPENT_ROWS", [spent])                   # set aside by build_pool: never a candidate, always findable
    assert module.member_dead(spent, LANE, REASONING, _pol()) == ""
    out = module.hold_members(LANE, REASONING, [head, kept, newcomer], [head, kept, newcomer], _pol(), now=NOW)
    assert [r["id"] for r in out] == ["head", "kept", "spent"], "the member stays, the newcomer for its place is not added"
    daily = _row("nim", "daily", agentic=72.0)
    deny = {"daily": {"kind": "temporal", "reason": "daily limit (2026-10-13), spent 20 of 20"}}
    assert module.member_dead(daily, LANE, REASONING, _pol(deny=deny)) == "", "the daily-limit deny is a clock's too"
    refused = {"daily": {"kind": "capability", "reason": "answered wrongly at agent request size"}}
    assert module.member_dead(daily, LANE, REASONING, _pol(deny=refused)), "any other deny still removes it"
