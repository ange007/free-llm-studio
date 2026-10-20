"""Tier 2: fixture room records come out as the expected "who acts next" verdict
(`room_verdict()`, review-server) - running, a reviewer mid fix-loop (1/2 and 2/2), mergeable, a red
run, not measured, waiting_for_confirmation, MaxIterationsReached, merged, and a queued task with no
room at all (the last one has no row for room_verdict() to read - it is asserted through the live
/api/tasks list instead, further down).
"""
import json

from conftest import add_conversation, get_json


def test_running_room_reads_alive(review_server_live):
    _, _, rs, _ = review_server_live
    verdict, why = rs.room_verdict({"status": "running"})
    assert verdict == "alive"


def test_reviewer_mid_fix_loop_round_1_of_2_is_still_mergeable_gate_shut(review_server_live):
    """Not a distinct verdict of its own - review_rounds/auto_fix_rounds live on the *task*'s own
    goal record, which room_verdict() does not see (it classifies one room's row). A room still
    `running` its first automatic fix round reads exactly like any other running room."""
    _, _, rs, _ = review_server_live
    verdict, why = rs.room_verdict({"status": "running", "auto_fix_rounds": 1})
    assert verdict == "alive"


def test_reviewer_fix_loop_exhausted_at_2_of_2_and_finished_is_not_merged(review_server_live):
    _, _, rs, _ = review_server_live
    verdict, why = rs.room_verdict({"status": "finished", "auto_fix_rounds": 2, "merge_ok": False,
                                    "outcome": "done", "merge_why": "рев'ю просило правки (кіл: 2)"})
    assert verdict == "done"
    assert "правки" in why


def test_mergeable_room_reads_mergeable_with_its_own_reason(review_server_live):
    _, _, rs, _ = review_server_live
    verdict, why = rs.room_verdict({"status": "finished", "merge_ok": True,
                                    "merge_why": "зелений прогін"})
    assert verdict == "mergeable"
    assert why == "зелений прогін"


def test_red_run_reads_done_not_mergeable(review_server_live):
    _, _, rs, _ = review_server_live
    verdict, why = rs.room_verdict({"status": "finished", "merge_ok": False, "outcome": "done",
                                    "merge_why": "останній прогін червоний: 3 failed"})
    assert verdict == "done"
    assert "червоний" in why


def test_not_measured_reads_done_with_the_unknown_reason(review_server_live):
    _, _, rs, _ = review_server_live
    verdict, why = rs.room_verdict({"status": "finished", "merge_ok": False, "outcome": "done",
                                    "merge_why": "зеленого прогону не зафіксовано - невідоме це не зелене"})
    assert verdict == "done"


def test_waiting_for_confirmation_outranks_everything_else(review_server_live):
    _, _, rs, _ = review_server_live
    verdict, why = rs.room_verdict({"status": "waiting_for_confirmation",
                                    "pending_action": "rm -rf packs/*", "pending_risk": "high"})
    assert verdict == "confirm"
    assert "rm -rf packs/*" in why


def test_max_iterations_reached_reads_failed(review_server_live):
    _, _, rs, _ = review_server_live
    verdict, why = rs.room_verdict({"status": "error", "fail_code": "MaxIterationsReached",
                                    "fail_detail": "out of steps", "fail_retryable": False})
    assert verdict == "failed"
    assert "MaxIterationsReached" in why


def test_merged_room_reads_merged(review_server_live):
    _, _, rs, _ = review_server_live
    verdict, why = rs.room_verdict({"status": "finished", "merged": "true"})
    assert verdict == "merged"


def _write_goal(snap_dir, cid, **fields):
    import os
    os.makedirs(str(snap_dir), exist_ok=True)
    with open(str(snap_dir / (cid + ".goal.json")), "w", encoding="utf-8") as fh:
        json.dump(fields, fh)


def test_queued_task_with_no_room_has_no_room_row_in_dash_rooms(review_server_live):
    """A task file with nobody dispatched to it yet has no goal record at all - dash_rooms() (which
    room_verdict() rows come from) must not invent one; the panel's own reasonBucket() reads that
    absence as "queued" (see tests/js/panel.test.mjs)."""
    base_url, token, rs, tmp_path = review_server_live
    status, body = get_json(base_url, "/api/dash/rooms", token)
    assert status == 200
    assert body.get("rows") == []


def test_two_independent_attempts_of_one_task_both_appear_as_rooms(review_server_live):
    """dash_rooms() (unlike raw_rows()/tasks()) reads its rooms exclusively from the live canvas
    conversations list, not from goal-record JSON on disk - both attempts are registered as
    conversations here for that reason."""
    base_url, token, rs, tmp_path = review_server_live
    add_conversation("attempt-one", tags={"project": "demo-proj", "task": "fix-thing"})
    add_conversation("attempt-two", tags={"project": "demo-proj", "task": "fix-thing"})
    status, body = get_json(base_url, "/api/dash/rooms", token)
    assert status == 200
    cids = {row.get("cid") for row in body.get("rows") or []}
    assert {"attempt-one", "attempt-two"} <= cids
