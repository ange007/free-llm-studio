"""A room whose review is ok (or absent) but whose gate is red gets an automatic fix round in the same room.

2026-10-15/16: pie-js-30 s1 (validate FAIL: `TS2582 Cannot find name 'describe'`), pie-js-40 and pie-js-41 got no round - the fix sweep sent
rounds only for review `changes` verdicts - while the dispatcher held the task as FIX_FIRST until its 3 h stop-gap ran out.
"""
import conftest


def _red_row(**extra):
    row = {"branch": "task/x", "projects": ["demo-proj"], "task": "fix-thing", "worktree": "/workspace/.worktrees/r/demo-proj",
           "review_verdict": "ok", "validate_ok": False, "validate_head": "h1",
           "validate_line": "validate: 3 ok, 1 FAIL (src/a.test.ts)",
           "validate_excerpt": "src/a.test.ts:4: TS2582 Cannot find name 'describe'."}
    row.update(extra)
    return row


def _wire(bridge, monkeypatch, cid, startable=True, status="finished"):
    import rigcore.gate.tree as tree
    import rigcore.admission as admission
    monkeypatch.setattr(tree, "room_tree_ready", lambda c, row=None: (True, "healthy"))
    monkeypatch.setattr(tree, "room_may_run", lambda c, row=None, **kw: (True, ""))
    monkeypatch.setattr(admission, "fix_round_startable",
                        lambda entry, recommended=None, root="": (True, "") if startable else (False, "not the recommended attempt"))
    bridge.module.recommended_attempt_cids = lambda: {"fix-thing": cid}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    bridge.module.oh_get = lambda endpoint, **params: {"execution_status": status}
    bridge.module.project_policy = lambda projects: "auto-review"
    bridge.module.card_note = lambda c, text: None
    sent = []
    bridge.module.deliver_review = lambda c, branch, note, projects=None: sent.append((c, note)) or True
    return sent


def test_a_red_validate_under_an_ok_review_gets_a_round_with_the_failing_lines(bridge, monkeypatch):
    cid = "red-validate"
    bridge.module.save_goal(cid, _red_row())
    sent = _wire(bridge, monkeypatch, cid)
    assert bridge.module.sweep_stale_changes_verdicts() == 1
    assert [c for c, _n in sent] == [cid]
    note = sent[0][1]
    assert "validate_code fails" in note and "src/a.test.ts:4: TS2582 Cannot find name 'describe'." in note
    row = bridge.module.recall_goal(cid)
    assert row["check_fix_rounds"] == 1 and row.get("auto_fix_rounds", 0) == 0, "counted in the check budget, not the review's"
    assert bridge.module.sweep_stale_changes_verdicts() == 0 and len(sent) == 1, "the same measured state is answered once"


def test_a_red_check_under_an_ok_review_gets_a_round(bridge, monkeypatch):
    cid = "red-check"
    bridge.module.save_goal(cid, _red_row(validate_ok=True, check_cmd="npm test", check_green=False, check_head="h2",
                                          check_line="2 failed", check_excerpt="FAIL a.test.ts > adds\nexpected 3 got 4"))
    sent = _wire(bridge, monkeypatch, cid)
    assert bridge.module.sweep_stale_changes_verdicts() == 1
    assert "The task check is red" in sent[0][1] and "expected 3 got 4" in sent[0][1]


def test_a_red_check_with_no_review_yet_gets_a_round(bridge, monkeypatch):
    cid = "red-no-review"
    bridge.module.save_goal(cid, _red_row(review_verdict="", validate_ok=None, check_cmd="npm test", check_green=False, check_head="h2"))
    sent = _wire(bridge, monkeypatch, cid)
    assert bridge.module.sweep_stale_changes_verdicts() == 1 and len(sent) == 1


def test_a_stage_0_red_check_gets_no_round_but_a_load_error_does(bridge, monkeypatch):
    by_design, broken = "stage0-red", "stage0-load-error"
    base = dict(validate_ok=True, check_cmd="npm test", check_green=False, check_head="h2", check_line="red on purpose")
    bridge.module.save_goal(by_design, _red_row(check_expect="runs", **base))
    bridge.module.save_goal(broken, _red_row(check_expect="measures", check_red_cause="load_error", **base))
    sent = _wire(bridge, monkeypatch, "x")
    bridge.module.recommended_attempt_cids = lambda: {}
    assert bridge.module.sweep_stale_changes_verdicts() == 1
    assert [c for c, _n in sent] == [broken]


def test_a_spent_check_budget_gets_no_round(bridge, monkeypatch):
    cid = "spent"
    bridge.module.save_goal(cid, _red_row(check_fix_rounds=2, rounds_split=1))
    sent = _wire(bridge, monkeypatch, cid)
    assert bridge.module.sweep_stale_changes_verdicts() == 0 and sent == []


def test_a_round_that_is_not_startable_is_not_sent(bridge, monkeypatch):
    cid = "not-startable"
    bridge.module.save_goal(cid, _red_row())
    sent = _wire(bridge, monkeypatch, cid, startable=False)
    assert bridge.module.sweep_stale_changes_verdicts() == 0 and sent == []


def test_a_rig_unmeasured_result_gets_no_round(bridge, monkeypatch):
    cid = "rig-unmeasured"
    bridge.module.save_goal(cid, _red_row(validate_ok=True, check_cmd="npm test", check_state="unmeasured", check_line="serverkit unreachable"))
    sent = _wire(bridge, monkeypatch, cid)
    assert bridge.module.sweep_stale_changes_verdicts() == 0 and sent == []


def test_a_review_that_asks_for_changes_is_left_to_its_own_round(bridge, monkeypatch):
    cid = "changes"
    bridge.module.save_goal(cid, _red_row(review_verdict="changes", review_findings=[]))
    sent = _wire(bridge, monkeypatch, cid)
    assert bridge.module.sweep_stale_changes_verdicts() == 0 and sent == []


def test_the_fix_first_hold_ends_when_the_check_budget_is_spent():
    from rigcore.common import cooloff
    row = _red_row(validate_ok=True, check_cmd="npm test", check_green=False)
    assert cooloff.cooloff_hold(row, 1.0) == cooloff.FIX_FIRST
    assert cooloff.cooloff_hold(dict(row, check_fix_rounds=2, rounds_split=1), 1.0) == ""
