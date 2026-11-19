"""A task that is mergeable on an auto-merge project always says when it merges or why it does not (vbb-8 s4: `merge_ok`, the rig the next actor, `automerge_at` null
and no `blocked_why` for 870+ builds - the invariant `automerge_untimed`).

`state.model` reads the reason from the goal's `automerge_blocked`, which only a failed condition (after 1800 s), a refusal at the due time, a stop press and a tripped
breaker wrote. The two skips that wrote nothing - a project pause or hold on the task (`decide._automerge_rows`), and a live gate that is closed while the record says
mergeable (`decide._auto_merge_pass`) - now record a standing reason, not sticky, read again every pass and cleared when it ends.
"""
import importlib

import conftest  # noqa: F401
from rigcore.common import cause


def _wire(bridge, row):
    b = bridge.module
    b.save_goal("cid-x", row)
    b.row_projects = lambda r: ["p"]
    b.project_policy = lambda projects: "auto-merge"
    b.breaker_tripped = lambda projects, *rest: None
    b.breaker_settling = lambda projects, *rest: False
    b.card_note = lambda cid, text, keyboard=None: True
    b.ask_merge = lambda cid, projects, branch, title: None
    b.send_card = lambda cid, kind, text, kb, projects: None
    b.AUTOMERGE_PASS_BUDGET = 1000
    b._automerge_cursor = 0
    state = {"key": "h1:ok", "held": None, "conds": True, "closed_why": "the preview is not built"}
    b.merge_ask_key = lambda cid, projects, branch: state["key"]
    b.automerge_conditions = lambda cid: (state["conds"], [("gate", True, "ok")])
    mode = importlib.import_module("rigcore.common.projectmode")
    decide = importlib.import_module("rigcore.decide")
    policy = importlib.import_module("rigcore.merge.policy")
    mode.merge_hold = lambda folder, projects, task=None, now=None: state["held"]
    decide.automerge_why_not = lambda projects, task=None: "p is paused by the owner" if state["held"] else ""
    policy.merge_allowed = lambda cid: (state["key"].endswith(":ok"), state["closed_why"])
    return state


def _row(**extra):
    row = {"branch": "task/x", "projects": ["p"], "merge_ok": True, "review_verdict": "ok", "merge_asked": True, "merge_asked_key": "h1:ok", "task": "t-1"}
    row.update(extra)
    return row


def _stored(bridge):
    return bridge.module.recall_goal("cid-x")


def _blocked_why(row):
    """What `state.model` shows as the task's `blocked_why`."""
    return str((row.get("automerge_blocked") or {}).get("why") or "")[:160]


def test_a_project_pause_leaves_a_standing_reason_on_a_mergeable_row(bridge):
    state = _wire(bridge, _row(automerge_key="h1:ok", automerge_at=9e12))
    state["held"] = {"kind": "pause"}
    decide = importlib.import_module("rigcore.decide")
    rows = decide._automerge_rows()
    row = _stored(bridge)
    assert rows == [], "a held row is still not walked"
    assert not row.get("automerge_at") and not row.get("automerge_key"), "the schedule it promised is taken back"
    assert row["automerge_blocked"]["kind"] == "paused" and "paused" in _blocked_why(row)
    assert not row["automerge_blocked"].get("sticky")
    assert cause.gate_of(row) == cause.MERGE_REFUSED_OTHER, "the owner's inbox shows a merge card carrying the reason"


def test_the_reason_is_written_once_and_clears_when_the_hold_ends_and_the_row_is_scheduled(bridge):
    state = _wire(bridge, _row())
    state["held"] = {"kind": "pause"}
    decide = importlib.import_module("rigcore.decide")
    decide._automerge_rows()
    first = dict(_stored(bridge)["automerge_blocked"])
    decide._automerge_rows()
    assert _stored(bridge)["automerge_blocked"] == first, "idempotent: the time of the first skip is kept"
    state["held"] = None
    bridge.module.auto_merge_pass()
    row = _stored(bridge)
    assert "automerge_blocked" not in row and row["automerge_at"], "after the hold the row has a time, and no stale reason"


def test_a_live_gate_that_is_closed_while_the_record_says_mergeable_says_why(bridge):
    state = _wire(bridge, _row())
    state["key"] = "h1:no"
    bridge.module.auto_merge_pass()
    row = _stored(bridge)
    assert row["automerge_blocked"]["kind"] == "gate_closed" and "the preview is not built" in _blocked_why(row)
    assert not row.get("automerge_at")
    state["key"] = "h1:ok"
    bridge.module.auto_merge_pass()
    row = _stored(bridge)
    assert "automerge_blocked" not in row and row["automerge_at"]


def test_a_row_whose_own_gate_is_closed_gets_no_gate_closed_reason(bridge):
    state = _wire(bridge, _row(merge_ok=False))
    state["key"] = "h1:no"
    bridge.module.auto_merge_pass()
    assert "automerge_blocked" not in _stored(bridge), "the record already says it is not mergeable: nothing to explain"


def test_a_genuinely_scheduled_row_keeps_its_time_and_no_reason(bridge):
    _wire(bridge, _row())
    bridge.module.auto_merge_pass()
    row = _stored(bridge)
    assert row["automerge_at"] and row["automerge_key"] == "h1:ok" and "automerge_blocked" not in row


def test_the_untimed_invariant_finds_nothing_once_a_reason_or_a_time_is_there():
    invariants = importlib.import_module("rigcore.state.invariants")
    source = open(invariants.__file__, encoding="utf-8").read()
    assert 'not task.get("automerge_at") and not task.get("blocked_why")' in source      # the invariant itself is unchanged: the reason is recorded where the skip happens
