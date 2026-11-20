"""The no-progress / loop guard: stop redoing what is done or what cannot move (pie-js-53 s2, 11 rooms in 25 hours for one 8-case test file).

  * same head, the rig's own check green: accepted (review and merge), no new room;
  * same head and the same failing check output twice: one rung up (the existing ladder), never another room on the same rung;
  * a room that changed no tree and ran nothing green in its last third of actions is stopped early, with that reason.
Every rule says why, in English, in the decision it returns."""
import rigcore.common.attempts as attempts
import rigcore.common.ladder as ladder
import rigcore.common.parked as parked
import rigcore.handover as handover

HEAD = "d" * 40
RED = "menu.spec.ts: 3 failed | 5 passed (8) in 4.2s"


def _failed(cid, head=HEAD, red=RED, lane="code", **extra):
    row = {"_cid": cid * 8, "check_cmd": "npx vitest run menu.spec.ts", "check_green": False, "check_head": head, "check_line": red,
           "model_ladder": {"own": lane, "lanes": [lane, ladder.STRONG_LANE]}}
    row.update(extra)
    return attempts.facts(row)


# ---------------------------------------------------------------- same head, same red twice: one rung up

def test_two_rooms_that_ended_on_one_head_with_one_red_run_escalate_one_rung():
    got = attempts.decide_attempts([_failed("a"), _failed("b", red=RED.replace("4.2s", "9.9s"))], after=3, strong=ladder.STRONG_LANE)
    assert got["action"] == attempts.ESCALATE and got["rule"] == attempts.SAME_END
    assert got["lane"] == ladder.STRONG_LANE
    assert HEAD[:12] in got["why"] and "3 failed" in got["why"] and "aaaaaaaa, bbbbbbbb" in got["why"]          # the head, the red output, the two rooms


def test_the_guard_does_not_wait_for_the_decision_point():
    assert attempts.decide_attempts([_failed("a"), _failed("b")], after=5)["rule"] == attempts.SAME_END


def test_a_moved_head_or_a_different_red_is_work_not_a_loop():
    assert attempts.decide_attempts([_failed("a"), _failed("b", head="e" * 40)], after=3)["action"] == attempts.CONTINUE
    assert attempts.decide_attempts([_failed("a"), _failed("b", red="menu.spec.ts: 1 failed | 7 passed (8)")], after=3)["action"] == attempts.CONTINUE
    assert attempts.same_end([_failed("a"), _failed("b", head="")]) is None
    green = _failed("b", check_green=True)
    assert green["end"] is None and attempts.same_end([_failed("a"), green]) is None


def test_the_suite_run_stands_in_when_the_task_has_no_check():
    row = {"_cid": "c" * 8, "test_green": False, "test_head": HEAD, "test_line": "Tests: 12 failed, 290 passed"}
    assert attempts.end_state(row) == {"head": HEAD, "red": "tests: 12 failed, 290 passed"}


def test_the_rung_above_has_ended_there_too_so_the_task_is_parked_not_redone():
    on_strong = lambda cid: _failed(cid, lane=ladder.STRONG_LANE, model_failures={ladder.STRONG_LANE: 1})        # noqa: E731
    got = attempts.decide_attempts([on_strong("a"), on_strong("b")], after=2, can_cut=False)
    assert got["action"] == attempts.PARK and got["rule"] == attempts.SAME_END and "aaaaaaaa, bbbbbbbb" in got["why"]
    assert attempts.decide_attempts([on_strong("a"), on_strong("b")], after=2, can_cut=True)["action"] == attempts.SPLIT


# ---------------------------------------------------------------- same head and the rig's own green: accept, no new room

def _room(cid, created, **extra):
    row = {"_cid": cid, "task": "pie-js-53-s2", "projects": ["p"], "branch": "task/p-" + cid[:8], "created": created, "outcome": "done",
           "check_cmd": "npx vitest run menu.spec.ts", "check_green": True, "check_head": HEAD}
    row.update(extra)
    return row


def test_the_newest_room_green_by_the_rigs_own_check_holds_the_task_for_review_and_merge():
    rows = [_room("2953e9b4-1", 1000, check_green=False), _room("f38f0835-2", 2000)]
    ready = parked.ready_unmerged(rows, "p", "pie-js-53-s2")
    assert ready is rows[1]
    kind, why = parked.owner_hold_detail(rows, {}, "p", "pie-js-53-s2", None)
    assert kind == parked.READY and "green by the rig's own measurement" in why and "review and merge" in why and "f38f0835" in why


def test_an_old_green_room_does_not_hold_a_task_whose_newest_room_is_not_green():
    rows = [_room("2953e9b4-1", 1000), _room("f38f0835-2", 2000, check_green=False)]
    assert parked.ready_unmerged(rows, "p", "pie-js-53-s2") is None


def test_a_green_room_the_review_rejected_or_the_gate_refused_is_not_accepted():
    assert not parked.green_by_rig(_room("a-1", 1000, review_verdict="changes", review_rounds_history=[{"verdict": "changes", "at": 2000}]))
    assert not parked.green_by_rig(_room("a-1", 1000, merge_ok=False))
    assert not parked.green_by_rig(_room("a-1", 1000, check_expect="runs"))                  # a stage 0's test is red on purpose
    assert not parked.green_by_rig(_room("a-1", 1000, check_green=None))
    assert parked.green_by_rig(_room("a-1", 1000))


# ---------------------------------------------------------------- no tree change and no green run: stopped early

def test_a_room_without_progress_in_its_last_third_is_stopped_at_the_share_of_the_budget():
    import rigcore.common.actionbudget as budget
    assert budget.stalled(120, 150, 300, 60, 60, 33)                 # 120 actions, last progress at 60: nothing in the last third
    assert not budget.stalled(120, 150, 300, 100, 60, 33)            # progress at 100: still working
    assert not budget.stalled(80, 150, 300, 0, 60, 33)               # under 60% of the budget: not yet


def test_the_stop_says_why_and_ends_the_attempt(monkeypatch):
    ended, logged = [], []
    row = {"task": "pie-js-53-s2", "progress_at": 40}
    monkeypatch.setattr(handover, "action_budget", lambda cls=None: 150)
    monkeypatch.setattr(handover, "room_class", lambda cid, row: None)
    monkeypatch.setattr(handover._git, "row_head", lambda cid, record: HEAD)
    monkeypatch.setattr(handover, "green_at_the_edge", lambda cid, record, head: "")
    monkeypatch.setattr(handover, "switch_attempt", lambda *a: handover.SWITCH_NONE)   # 2026-11-20: no rung to move to - the cut stands
    monkeypatch.setattr(handover, "_end_burned", lambda cid, record, why, by, **stamps: ended.append((why, by, stamps)) or True)
    monkeypatch.setattr(handover._common, "log", lambda tag, text: logged.append(text))
    assert handover.end_over_action_budget("2953e9b4-1", row, 120) is True
    why, by, stamps = ended[0]
    assert "120" in why and "33%" in why and stamps["action_budget_cut"]["stalled"] is True
    assert any("loop guard" in line for line in logged)


def test_a_room_with_a_green_run_of_its_head_is_left_to_report(monkeypatch):
    monkeypatch.setattr(handover, "action_budget", lambda cls=None: 150)
    monkeypatch.setattr(handover, "room_class", lambda cid, row: None)
    monkeypatch.setattr(handover._git, "row_head", lambda cid, record: HEAD)
    monkeypatch.setattr(handover, "_end_burned", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a green room is not cut")))
    row = {"task": "t", "progress_at": 40, "check_cmd": "x", "check_green": True, "check_head": HEAD}
    assert handover.end_over_action_budget("2953e9b4-1", row, 120) is False
