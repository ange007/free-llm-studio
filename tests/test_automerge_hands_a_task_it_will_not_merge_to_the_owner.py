"""Auto-merge either merges a green, approved room or the owner is asked ONCE with the reason; it never loops.

Live 2026-10-18, pie-js-43 (room e6690f6b): green, review-approved, merge-tree clean, on a project already at its daily
cap (3 of 3). The pass scheduled it (no cap check), the due-time run found the cap, cleared the schedule and re-posted the
merge card, and the next pass - a minute later - scheduled the same head again with a new automerge card: every ~34 minutes
for 12 hours, two cards per cycle, no merge, and the inbox kept calling the task the rig's. The same loop was open for a
condition that refused at its due time, a merge git refused, and the "stop" button (it popped the schedule and the next
pass scheduled the head again).
"""
import conftest  # noqa: F401
from rigcore.common import cause
from rigcore.merge import policy


def _wire(bridge, row, keys, capped=False, conds=True, merged=True):
    b = bridge.module
    calls = {"cards": [], "notes": [], "ask": [], "merge": []}
    b.save_goal("cid-x", row)
    b.row_projects = lambda r: ["p"]
    b.project_policy = lambda projects: "auto-merge"
    b.breaker_tripped = lambda projects, *rest: {"merges": 3} if state["capped"] else None      # the project's breaker: a hold that is re-read every pass
    b.breaker_hold_text = lambda trip: "the breaker of p is tripped after %d merges" % trip["merges"]
    b.breaker_settling = lambda projects, *rest: False
    b.card_note = lambda cid, text, keyboard=None: calls["notes"].append(text) or True
    b.ask_merge = lambda cid, projects, branch, title: calls["ask"].append(cid)
    b.merge_ask_key = lambda cid, projects, branch: state["key"]
    b.automerge_conditions = lambda cid: (state["conds"], [("gate", True, "ok")] if state["conds"] else [("preview", False, "expired")])
    b.send_card = lambda cid, kind, text, kb, projects: calls["cards"].append(kind)
    b.AUTOMERGE_PASS_BUDGET = 1000
    b._automerge_cursor = 0
    real_act = b.card_act

    def act(cid, action, source="panel", **kw):
        if action == "merge":
            calls["merge"].append(cid)
            return ("merged", "") if state["merged"] else ("refused", "git said no")
        return real_act(cid, action, source=source, **kw)

    state = {"capped": capped, "key": keys, "conds": conds, "merged": merged}
    b.card_act = act
    return calls, state


def _row(**extra):
    row = {"branch": "task/x", "projects": ["p"], "merge_ok": True, "review_verdict": "ok", "merge_asked": True, "merge_asked_key": "h1:ok"}
    row.update(extra)
    return row


def _stored(bridge):
    return bridge.module.recall_goal("cid-x")


def test_a_project_with_a_tripped_breaker_schedules_nothing_and_the_owner_is_asked_with_the_reason(bridge):
    calls, _state = _wire(bridge, _row(), "h1:ok", capped=True)
    for _ in range(3):
        bridge.module.auto_merge_pass()
    row = _stored(bridge)
    assert calls["cards"] == [], "no automerge card: nothing a tripped breaker would refuse half an hour on"
    assert not row.get("automerge_at") and not row.get("automerge_key")
    assert row["automerge_blocked"]["kind"] == "breaker" and row["automerge_blocked"]["key"] == "h1:ok"
    assert "3" in row["automerge_blocked"]["why"] and "p" in row["automerge_blocked"]["why"]
    assert calls["ask"] == [], "the merge card for this head was already asked once"
    assert calls["notes"] == [], "the breaker said its one notice when it tripped: no note per task"
    assert cause.gate_of(row) == cause.MERGE_REFUSED_OTHER, "the inbox shows the owner a merge card with the reason"


def test_a_head_never_asked_about_gets_its_plain_merge_card_once(bridge):
    calls, _state = _wire(bridge, _row(merge_asked_key="old:ok"), "h2:ok", capped=True)
    for _ in range(3):
        bridge.module.auto_merge_pass()
    assert calls["ask"] == ["cid-x"] and _stored(bridge)["merge_asked_key"] == "h2:ok"


def test_the_hold_clears_itself_when_the_breaker_is_reset_and_the_row_is_scheduled_once(bridge):
    calls, state = _wire(bridge, _row(), "h1:ok", capped=True)
    bridge.module.auto_merge_pass()
    state["capped"] = False
    bridge.module.auto_merge_pass()
    bridge.module.auto_merge_pass()
    row = _stored(bridge)
    assert "automerge_blocked" not in row and row["automerge_key"] == "h1:ok" and row["automerge_at"]
    assert calls["cards"] == ["automerge"], "one automerge card for one state change"


def test_a_scheduled_row_that_meets_a_tripped_breaker_at_its_due_time_is_not_scheduled_again(bridge):
    calls, state = _wire(bridge, _row(automerge_key="h1:ok", automerge_at=1.0), "h1:ok", capped=True)
    for _ in range(4):
        bridge.module.auto_merge_pass()
    row = _stored(bridge)
    assert calls["cards"] == [] and calls["merge"] == []
    assert not row.get("automerge_at") and row["automerge_blocked"]["kind"] == "breaker"
    assert calls["notes"] == [] and calls["ask"] == []


def test_a_condition_that_refuses_at_the_due_time_is_the_owners_until_the_head_moves(bridge):
    calls, state = _wire(bridge, _row(automerge_key="h1:ok", automerge_at=1.0), "h1:ok", conds=False)
    bridge.module.auto_merge_pass()
    held = _stored(bridge)["automerge_blocked"]
    assert held["kind"] == "refused" and held["sticky"] and "preview" in held["why"] and "expired" in held["why"]
    state["conds"] = True                                   # it passes again on the next look: the same head is still not tried a second time
    for _ in range(3):
        bridge.module.auto_merge_pass()
    assert calls["cards"] == [] and calls["merge"] == [] and len(calls["notes"]) == 1
    state["key"] = "h2:ok"                                  # a new head is a new state: the hold goes and the row is scheduled
    bridge.module.auto_merge_pass()
    row = _stored(bridge)
    assert "automerge_blocked" not in row and row["automerge_key"] == "h2:ok"
    assert calls["cards"] == ["automerge"]


def test_a_merge_git_refuses_at_the_due_time_is_not_tried_every_half_hour(bridge):
    calls, state = _wire(bridge, _row(automerge_key="h1:ok", automerge_at=1.0), "h1:ok", merged=False)
    for _ in range(3):
        bridge.module.auto_merge_pass()
    row = _stored(bridge)
    assert calls["merge"] == ["cid-x"], "one attempt"
    assert calls["cards"] == [] and "git said no" in row["automerge_blocked"]["why"]


def test_a_stop_press_holds_the_head_instead_of_being_undone_by_the_next_pass(bridge):
    calls, state = _wire(bridge, _row(automerge_key="h1:ok", automerge_at=9e12), "h1:ok")
    bridge.module.card_act("cid-x", "automerge_stop", source="test")
    row = _stored(bridge)
    assert row["automerge_stopped"] is True and row["automerge_blocked"]["kind"] == "stopped" and row["automerge_blocked"]["key"] == "h1:ok"
    for _ in range(3):
        bridge.module.auto_merge_pass()
    assert calls["cards"] == [], "the stopped head was scheduled again"
    assert not _stored(bridge).get("automerge_at")
    state["key"] = "h2:ok"                                  # the branch moved: a new head, auto-merge takes it up again
    bridge.module.auto_merge_pass()
    assert calls["cards"] == ["automerge"] and _stored(bridge)["automerge_stopped"] is False


def test_the_hold_helpers_are_idempotent_and_keep_the_first_time():
    row = {}
    assert policy.automerge_hold(row, "h:ok", "breaker", "trip", now=10) is True
    assert policy.automerge_hold(row, "h:ok", "breaker", "trip", now=99) is False
    assert row["automerge_blocked"]["at"] == 10 and "sticky" not in row["automerge_blocked"]
    assert policy.automerge_held_for(row, "h:ok") is None, "a breaker hold is re-read every pass, not sticky"
    assert policy.automerge_hold(row, "h:ok", "refused", "no", now=20) is True
    assert row["automerge_blocked"]["at"] == 20
    assert policy.automerge_held_for(row, "h:ok") and policy.automerge_held_for(row, "other:ok") is None
    assert policy.automerge_clear_failure(row) is True
