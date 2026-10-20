"""Room 3f81a39d looped 8 'NOT complete' audits on a gate that crashed on a file outside the task's FILES: no edit by the room could turn it
green. The same red FAILURE (its identity: the failing tests, or the normalised excerpt - never the one-line summary, which is the command and
exit code of every red run) coming back after a fix round blocks the room for the owner instead of another round. A changing failure is
progress; a spent budget with a changing failure is the ladder's, not an owner park.
"""
import importlib
import sys

import conftest
from test_red_gate_fix_round import _red_row, _wire

BOOM = "src/a.test.ts:4: TS2582 Cannot find name 'describe'."


def _round(bridge, cid, head, excerpt=BOOM, **row_fields):
    row = bridge.module.recall_goal(cid)
    row.update(validate_head=head, validate_excerpt=excerpt, **row_fields)
    bridge.module.save_goal(cid, row)
    return bridge.module.sweep_stale_changes_verdicts()


def test_the_same_failure_after_a_round_blocks_the_room_with_the_reason_and_parks_the_record(bridge, monkeypatch):
    cid = "same-failure"
    bridge.module.save_goal(cid, _red_row(validate_excerpt=BOOM))
    sent = _wire(bridge, monkeypatch, cid)
    assert bridge.module.sweep_stale_changes_verdicts() == 1 and len(sent) == 1
    assert _round(bridge, cid, "h2") == 0 and len(sent) == 1, "the identical failure gets no second round"
    row = bridge.module.recall_goal(cid)
    assert row["outcome"] == "blocked" and "TS2582" in row["outcome_note"]
    assert row["task_parked"] == "red_gate_same"
    assert _round(bridge, cid, "h3") == 0 and len(sent) == 1, "blocked once, not again every pass"


def test_a_changing_failure_is_progress_even_when_the_summary_line_is_the_same(bridge, monkeypatch):
    cid = "progress"
    bridge.module.save_goal(cid, _red_row(validate_excerpt="a.test.ts:4: expected 3 got 4"))
    sent = _wire(bridge, monkeypatch, cid)
    assert bridge.module.sweep_stale_changes_verdicts() == 1
    assert _round(bridge, cid, "h2", "a.test.ts:4: expected 3 got 5") == 1 and len(sent) == 2
    assert bridge.module.recall_goal(cid).get("outcome") != "blocked"
    assert _round(bridge, cid, "h3", "b.test.ts:9: expected x got y") == 0, "the check budget is spent: the ladder decides, not an owner park"
    row = bridge.module.recall_goal(cid)
    assert row.get("outcome") != "blocked" and not row.get("task_parked")


def test_a_failure_with_no_readable_identity_is_never_the_same(bridge, monkeypatch):
    cid = "no-identity"
    bridge.module.save_goal(cid, _red_row(validate_excerpt=""))
    sent = _wire(bridge, monkeypatch, cid)
    assert bridge.module.sweep_stale_changes_verdicts() == 1
    assert _round(bridge, cid, "h2", "") == 1 and len(sent) == 2
    assert bridge.module.recall_goal(cid).get("outcome") != "blocked"


def test_durations_and_colour_codes_do_not_make_the_same_failure_a_new_one():
    redgate = importlib.import_module("rigcore.review.redgate")
    one = redgate.red_gate_signature([("check", "npm test exited 1", "\x1b[31mFAIL\x1b[0m a.test.ts adds 12ms\nexpected 3")])
    two = redgate.red_gate_signature([("check", "npm test exited 1", "FAIL a.test.ts adds 340ms\nexpected 3")])
    other = redgate.red_gate_signature([("check", "npm test exited 1", "FAIL a.test.ts adds 340ms\nexpected 4")])
    assert one and one == two and one != other
    assert redgate.red_gate_signature([("check", "npm test exited 1", "")]) is None


def test_lifting_the_park_clears_the_block_from_the_record(bridge, monkeypatch):
    cid = "lifted"
    bridge.module.save_goal(cid, _red_row(validate_excerpt=BOOM))
    _wire(bridge, monkeypatch, cid)
    bridge.module.sweep_stale_changes_verdicts()
    _round(bridge, cid, "h2")
    assert bridge.module.recall_goal(cid)["task_parked"] == "red_gate_same"
    redgate = importlib.import_module("rigcore.review.redgate")
    assert redgate.red_gate_block_lifted(cid, bridge.module.recall_goal(cid)) is False, "the park is still in force"
    monkeypatch.setattr(redgate._parked, "read_parks", lambda folder: {})
    assert redgate.red_gate_block_lifted(cid, bridge.module.recall_goal(cid)) is True
    row = bridge.module.recall_goal(cid)
    assert not row.get("task_parked") and row.get("outcome") != "blocked" and not row.get("red_gate_same")
