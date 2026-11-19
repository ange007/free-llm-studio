"""The standing reason a mergeable task carries (`automerge_blocked`, kinds `paused` and `gate_closed`) keeps the time it began, writes nothing while it is unchanged,
reads the closed gate's words from `merge_ask_key` (one `merge_allowed` per row) and goes when the record stops saying mergeable.
"""
import importlib

import conftest  # noqa: F401
from test_automerge_untimed_has_a_reason import _row, _stored, _wire


def test_the_reason_of_a_closed_gate_keeps_its_time_and_is_not_rewritten_every_pass(bridge):
    state = _wire(bridge, _row())
    state["key"] = "h1:no"
    bridge.module.auto_merge_pass()
    stored = _stored(bridge)
    stored["automerge_blocked"]["at"] = 111.0                      # the moment the reason began
    bridge.module.save_goal("cid-x", stored)
    saves = []
    records = importlib.import_module("rigcore.records")
    real = records.save_goal
    records.save_goal = lambda cid, row, *a, **kw: saves.append(cid) or real(cid, row, *a, **kw)
    try:
        bridge.module.auto_merge_pass()
        bridge.module.auto_merge_pass()
    finally:
        records.save_goal = real
    assert _stored(bridge)["automerge_blocked"]["at"] == 111.0, "its `since` is the first time, not the last pass"
    assert saves == [], "an unchanged reason writes nothing"


def test_the_pass_reads_the_closed_gates_reason_from_merge_ask_key_not_a_second_merge_allowed(bridge):
    decide = importlib.import_module("rigcore.decide")
    real_key = decide.merge_ask_key                              # `_wire` replaces it with a stub
    _wire(bridge, _row())
    policy = importlib.import_module("rigcore.merge.policy")
    calls = []
    policy.merge_allowed = lambda cid: calls.append(cid) or (False, "the preview is not built")
    decide._passfacts.cached_head = lambda project, branch: "abc"
    assert real_key("cid-x", ["p"], "task/x") == "abc:no"
    assert decide._closed_why["cid-x"] == "the preview is not built" and len(calls) == 1


def test_an_old_reason_goes_when_the_record_stops_saying_mergeable(bridge):
    state = _wire(bridge, _row(merge_ok=False, automerge_blocked={"key": "", "kind": "paused", "why": "p is paused by the owner", "at": 5.0}))
    state["key"] = "h1:no"
    bridge.module.auto_merge_pass()
    assert "automerge_blocked" not in _stored(bridge), "state.model would otherwise show a stale blocked_why"
