"""Auto-fix loop bounds (bridge.py): at most 2 rounds; a verdict without findings does not loop;
policy "off" disables it.

`auto_fix_round()` is the primitive (one round, if allowed); `collect_reviewer_verdicts()` is the only
caller that can start one, and only when the verdict is `changes` **and** `review_findings` is
non-empty - a reviewer that asked for changes but left no structured findings (a bare "no" in prose)
is not something the loop can hand to a room, so it must fall through to the ordinary card instead.
"""
import conftest


def test_auto_fix_round_refuses_when_policy_is_off(bridge):
    bridge.module.project_policy = lambda projects: "off"
    cid = "room-off"
    bridge.module.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "review_findings": [
        {"text": "fix the thing"}]})
    ran = bridge.module.auto_fix_round(cid)
    assert ran is False


def test_auto_fix_round_stops_at_the_round_cap(bridge):
    bridge.module.project_policy = lambda projects: "auto-review"
    calls = []
    bridge.module.deliver_review = lambda cid, branch, note, projects=None: calls.append(1) or True
    cid = "room-cap"
    bridge.module.save_goal(cid, {"branch": "task/x", "projects": ["demo"],
                                  "auto_fix_rounds": bridge.module.AUTO_FIX_ROUNDS_MAX, "rounds_split": 1,
                                  "review_findings": [{"text": "fix"}]})
    ran = bridge.module.auto_fix_round(cid)
    assert ran is False
    assert not calls, "the round cap must refuse before ever delivering another round"


def test_auto_fix_round_runs_and_counts_a_round(bridge):
    bridge.module.project_policy = lambda projects: "auto-review"
    delivered = []
    bridge.module.deliver_review = lambda cid, branch, note, projects=None: delivered.append((branch, note)) or True
    # auto_fix_round() also posts a card_note() afterwards - a Telegram card, not this function's own
    # logic, and card_note()'s own file-locked card store is exercised in the card/handover tests.
    bridge.module.card_note = lambda cid, text: None
    cid = "room-runs"
    bridge.module.save_goal(cid, {"branch": "task/x", "projects": ["demo"],
                                  "review_findings": [{"text": "fix this bug"}]})
    ran = bridge.module.auto_fix_round(cid)
    assert ran is True
    assert delivered and delivered[0][0] == "task/x"
    row = bridge.module.recall_goal(cid)
    assert row["auto_fix_rounds"] == 1


def test_auto_fix_round_needs_a_branch(bridge):
    bridge.module.project_policy = lambda projects: "auto-review"
    cid = "room-no-branch"
    bridge.module.save_goal(cid, {"projects": ["demo"], "review_findings": [{"text": "x"}]})
    assert bridge.module.auto_fix_round(cid) is False


# --------------------------------------------------------------------------------------------------
# rig-bridge-2026-09-29-a-fix-that-failed-once-goes-to-a-smarter-model: round 0 (the room's first
# automatic fix round) already runs on the stronger lane (2026-10-12, the ladder of a rejected task); the second counted
# rejection ends the ladder (the task is split).
# --------------------------------------------------------------------------------------------------

def test_auto_fix_round_first_round_already_runs_on_the_stronger_lane(bridge):
    # owner, 2026-10-12: the first counted rejection moves the next attempt up a rung - no more waiting for a second failure
    bridge.module.project_policy = lambda projects: "auto-review"
    bridge.module.deliver_review = lambda cid, branch, note, projects=None: True
    bridge.module.card_note = lambda cid, text: None
    switched = []
    bridge.module.switch_and_verify = lambda cid, name, tries=2: switched.append((cid, name)) or True
    cid = "room-round-one"
    bridge.module.save_goal(cid, {"branch": "task/x", "projects": ["demo"],
                                  "review_findings": [{"text": "fix this"}]})
    ran = bridge.module.auto_fix_round(cid)
    assert ran is True
    assert switched == [(cid, "reasoning")], "the first automatic fix round runs on the stronger lane (no `strong` on an unreadable gateway)"
    row = bridge.module.recall_goal(cid)
    assert [{k: v for k, v in e.items() if k not in ("head", "at")} for e in row["fix_rounds_history"]]         == [{"round": 1, "lane": "reasoning", "model": None}]


def test_auto_fix_round_second_round_escalates_to_the_stronger_lane(bridge):
    bridge.module.project_policy = lambda projects: "auto-review"
    delivered = []
    bridge.module.deliver_review = lambda cid, branch, note, projects=None: delivered.append(note) or True
    bridge.module.card_note = lambda cid, text: None
    bridge.module.escalation_lane = lambda tiers=None: "reasoning"
    switched = []
    bridge.module.switch_and_verify = lambda cid, name, tries=2: switched.append((cid, name)) or True
    bridge.module.conversation_model = lambda cid: "openrouter/deepseek/deepseek-r1:free"
    cid = "room-round-two"
    bridge.module.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "auto_fix_rounds": 1, "rounds_split": 1,
                                  "review_findings": [{"text": "still broken"}]})
    ran = bridge.module.auto_fix_round(cid)
    assert ran is True
    assert switched == [(cid, "reasoning")]
    row = bridge.module.recall_goal(cid)
    assert row["auto_fix_rounds"] == 2
    assert [{k: v for k, v in e.items() if k not in ("head", "at")} for e in row["fix_rounds_history"]] == [
        {"round": 2, "lane": "reasoning", "model": "openrouter/deepseek/deepseek-r1:free"}]
    assert delivered


def test_auto_fix_round_second_round_still_goes_when_the_switch_does_not_take(bridge):
    """rig-canvas-2026-09-22-switch-llm-answers-200-and-does-nothing, then rig-review-2026-10-04 (0877cd56, a8d917b9): a
    switch that does not stick used to cancel the round, and the room got no fix at all. The round goes on the lane the
    room is on, is counted, and the failed switch is on the record (tests/test_a_failed_lane_switch_*.py)."""
    bridge.module.project_policy = lambda projects: "auto-review"
    delivered = []
    bridge.module.deliver_review = lambda cid, branch, note, projects=None: delivered.append(note) or True
    bridge.module.card_note = lambda cid, text: None
    bridge.module.escalation_lane = lambda tiers=None: "reasoning"
    bridge.module.switch_and_verify = lambda cid, name, tries=2: False
    cid = "room-round-two-stuck"
    bridge.module.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "auto_fix_rounds": 1, "rounds_split": 1,
                                  "review_findings": [{"text": "still broken"}]})
    ran = bridge.module.auto_fix_round(cid)
    assert ran is True
    assert delivered, "the round is sent on the current lane"
    row = bridge.module.recall_goal(cid)
    assert int(row.get("auto_fix_rounds") or 0) == 2, "a round that was sent is counted"


def _stub_collect_dependencies(bridge_module, verdict, spoken="", findings=None):
    bridge_module.reviewer_verdict = lambda rcid: (verdict, spoken)
    bridge_module.reviewer_stuck = lambda rcid: False
    bridge_module.branch_head = lambda cid, project: "deadbeef"
    bridge_module.publish_merge_gate = lambda cid: None
    said = []
    bridge_module.say_verdict = lambda cid, branch, verdict, text: said.append((cid, verdict, text))
    return said


def test_no_findings_verdict_does_not_start_the_auto_fix_loop(bridge):
    """A `changes` verdict with no structured findings must not call auto_fix_round at all - it falls
    through to the ordinary card (say_verdict) instead."""
    said = _stub_collect_dependencies(bridge.module, bridge.module.VERDICT_CHANGES, "no, this is wrong")
    auto_fix_calls = []
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: auto_fix_calls.append(parent) or True

    parent, reviewer = "task-room", "reviewer-room"
    bridge.module.save_goal(parent, {"branch": "task/x", "projects": ["demo"]})
    bridge.module.save_goal(reviewer, {"review_of": parent})

    bridge.module.collect_reviewer_verdicts()

    assert not auto_fix_calls, "no review_findings on the parent - the loop must not have been entered"
    assert said, "the room must still get its ordinary verdict card"


def test_changes_with_findings_starts_the_auto_fix_loop(bridge):
    """rig-bridge-2026-09-28-review-that-converges: the loop only fires once `verdict_by_rule` has
    also agreed the round is `changes` - a finding above minor, same as `test_verdict_by_rule.py`
    proves for the rule alone. A minor-only finding here would now be re-derived to `ok` and must
    NOT start the loop (see `test_review_that_converges.py`'s own pie-js-12 case)."""
    said = _stub_collect_dependencies(bridge.module, bridge.module.VERDICT_CHANGES, "please fix")
    auto_fix_calls = []
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: auto_fix_calls.append(parent) or True

    parent, reviewer = "task-room-2", "reviewer-room-2"
    bridge.module.save_goal(parent, {"branch": "task/x", "projects": ["demo"],
                                     "review_findings": [{"severity": "major", "where": "app.py:3",
                                                          "what": "returns the wrong value for an empty list"}]})
    bridge.module.save_goal(reviewer, {"review_of": parent})

    bridge.module.collect_reviewer_verdicts()

    assert auto_fix_calls == [parent]
    assert not said, "the loop ran instead of showing the ordinary card this cycle"
