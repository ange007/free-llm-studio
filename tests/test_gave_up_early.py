"""rig-bridge-2026-09-29-a-fix-that-failed-once-goes-to-a-smarter-model (second half): a room that
finishes with zero commits and an outcome of `blocked`/`partial` inside its first ~30 calls gave up
early - measured 2026-09-28 on 8f4423be (kontrl-ts-16e), f54fe6b0 (pf-03, "No changes... we likely
cannot run tests") and 6bd9c23a (pie-js-14, "significant change", blocked), all on
nvidia_nim/openai/gpt-oss-20b. `gave_up_early()` is the read-only check; `continue_gave_up_early()`
sends the one push, on the stronger lane, quoting the room's own excuse and the rule.
"""
import conftest


def _row(outcome="blocked", calls_branch=("task/x", ["demo"]), quote="No changes needed"):
    branch, projects = calls_branch
    return {"branch": branch, "projects": projects, "outcome": outcome, "outcome_quote": quote}


def test_gave_up_early_true_for_blocked_zero_commits_within_call_budget(bridge):
    bridge.module.conversation_calls = lambda cid: 12
    bridge.module.branch_load = lambda project, branch, **k: 0
    assert bridge.module.gave_up_early("cid", _row()) is True


def test_gave_up_early_false_when_outcome_is_done(bridge):
    bridge.module.conversation_calls = lambda cid: 12
    bridge.module.branch_load = lambda project, branch, **k: 0
    assert bridge.module.gave_up_early("cid", _row(outcome="done")) is False


def test_gave_up_early_false_past_the_call_budget(bridge):
    bridge.module.conversation_calls = lambda cid: 200
    bridge.module.branch_load = lambda project, branch, **k: 0
    assert bridge.module.gave_up_early("cid", _row()) is False


def test_gave_up_early_false_when_the_branch_actually_holds_commits(bridge):
    bridge.module.conversation_calls = lambda cid: 12
    bridge.module.branch_load = lambda project, branch, **k: 3
    assert bridge.module.gave_up_early("cid", _row()) is False


def test_gave_up_early_false_when_commit_count_is_unknown(bridge):
    """`branch_load` returning `None` ("could not be read") must not be treated as "confirmed zero" -
    the same report-don't-guess rule `room-outcome-audit.py` already follows."""
    bridge.module.conversation_calls = lambda cid: 12
    bridge.module.branch_load = lambda project, branch, **k: None
    assert bridge.module.gave_up_early("cid", _row()) is False


def test_gave_up_early_false_when_no_branch_exists_at_all(bridge):
    bridge.module.conversation_calls = lambda cid: 12
    bridge.module.branch_load = lambda project, branch, **k: -1
    assert bridge.module.gave_up_early("cid", _row()) is False


def test_gave_up_early_false_once_already_continued(bridge):
    bridge.module.conversation_calls = lambda cid: 12
    bridge.module.branch_load = lambda project, branch, **k: 0
    row = _row()
    row["gave_up_early_continued"] = True
    assert bridge.module.gave_up_early("cid", row) is False


def test_continue_gave_up_early_switches_lane_and_quotes_the_excuse(bridge):
    bridge.module.conversation_calls = lambda cid: 12
    bridge.module.branch_load = lambda project, branch, **k: 0
    bridge.module.escalation_lane = lambda tiers=None: "reasoning"
    switched = []
    bridge.module.switch_and_verify = lambda cid, name, tries=2: switched.append((cid, name)) or True
    delivered = []
    bridge.module.deliver_review = lambda cid, branch, note, projects=None: delivered.append((branch, note)) or True
    bridge.module.card_note = lambda cid, text: None
    cid = "room-gave-up"
    bridge.module.save_goal(cid, _row(quote="No changes... we likely cannot run tests"))
    ran = bridge.module.continue_gave_up_early(cid)
    assert ran is True
    assert switched == [(cid, "reasoning")]
    assert delivered and delivered[0][0] == "task/x"
    note = delivered[0][1]
    assert "No changes... we likely cannot run tests" in note
    assert "Take a different route past the first obstacle" in note
    assert "run_tests" in note
    row = bridge.module.recall_goal(cid)
    assert row["gave_up_early_continued"] is True
    assert row["gave_up_early_lane"] == "reasoning"
    # a second call must not fire again.
    switched.clear()
    delivered.clear()
    ran2 = bridge.module.continue_gave_up_early(cid)
    assert ran2 is False
    assert not switched and not delivered


def test_continue_gave_up_early_refuses_when_the_switch_does_not_take(bridge):
    bridge.module.conversation_calls = lambda cid: 12
    bridge.module.branch_load = lambda project, branch, **k: 0
    bridge.module.escalation_lane = lambda tiers=None: "reasoning"
    bridge.module.switch_and_verify = lambda cid, name, tries=2: False
    delivered = []
    bridge.module.deliver_review = lambda cid, branch, note, projects=None: delivered.append(note) or True
    cid = "room-gave-up-stuck"
    bridge.module.save_goal(cid, _row())
    ran = bridge.module.continue_gave_up_early(cid)
    assert ran is False
    assert not delivered
    row = bridge.module.recall_goal(cid)
    assert not row.get("gave_up_early_continued")


def test_sweep_gave_up_early_dry_run_counts_without_acting(bridge):
    bridge.module.conversation_calls = lambda cid: 12
    bridge.module.branch_load = lambda project, branch, **k: 0
    bridge.module.conversations = lambda limit=200: [{"id": "room-a"}, {"id": "room-b"}]
    bridge.module.save_goal("room-a", _row())
    bridge.module.save_goal("room-b", _row(outcome="done"))
    switched = []
    bridge.module.switch_and_verify = lambda cid, name, tries=2: switched.append(cid) or True
    count = bridge.module.sweep_gave_up_early(dry_run=True)
    assert count == 1
    assert not switched


def test_sweep_gave_up_early_continues_real_candidates(bridge):
    bridge.module.conversation_calls = lambda cid: 12
    bridge.module.branch_load = lambda project, branch, **k: 0
    bridge.module.conversations = lambda limit=200: [{"id": "room-a"}, {"id": "room-b"}]
    bridge.module.save_goal("room-a", _row())
    bridge.module.save_goal("room-b", _row(outcome="done"))
    bridge.module.escalation_lane = lambda tiers=None: "reasoning"
    bridge.module.switch_and_verify = lambda cid, name, tries=2: True
    bridge.module.deliver_review = lambda cid, branch, note, projects=None: True
    bridge.module.card_note = lambda cid, text: None
    count = bridge.module.sweep_gave_up_early()
    assert count == 1
    assert bridge.module.recall_goal("room-a")["gave_up_early_continued"] is True
    assert not bridge.module.recall_goal("room-b").get("gave_up_early_continued")


def test_continue_gave_up_early_does_not_move_onto_a_paid_rung_the_run_budget_holds(bridge):
    """4c: the stronger lane may be a paid rung - `lanes.paid_switch_hold` decides first; nothing is switched or sent, and it is asked again."""
    import rigcore.review.sweeps as sweeps
    bridge.module.conversation_calls = lambda cid: 12
    bridge.module.branch_load = lambda project, branch, **k: 0
    bridge.module.escalation_lane = lambda tiers=None: "reasoning"
    switched, asked = [], []
    bridge.module.switch_and_verify = lambda cid, name, tries=2: switched.append((cid, name)) or True
    sweeps._lanes.paid_switch_hold = lambda cid, name, rows=None: asked.append((cid, name)) or "run budget of $3.00 reached"
    delivered = []
    bridge.module.deliver_review = lambda cid, branch, note, projects=None: delivered.append(note) or True
    cid = "room-gave-up-paid"
    bridge.module.save_goal(cid, _row())
    assert bridge.module.continue_gave_up_early(cid) is False
    assert asked == [(cid, "reasoning")] and switched == [] and not delivered
    assert not bridge.module.recall_goal(cid).get("gave_up_early_continued")
