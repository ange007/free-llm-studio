"""A room that changed nothing on a branch that already holds work is judged by that work's gate, never parked `empty` (2026-11-09).

6 of 18 given-up cards on 2026-11-09 were kind `empty` while the branch held commits and its own check ran green: efi-dx-no-served-playground
6d6ed893 (3/3), vbb readme-registry b06a7cd8 (3/3), pie-js text-on-phone b1402884, pie-js-67 6088833b (lint exit 0). `classify_end` counts only
the room's OWN commits, so a top-rung room that continued a good branch and added nothing was `empty`, and `decide_end` parked it for the owner
without reading the gate (the audit even passed the constant NO_GATE). Now `decide_end` reads `branch_ahead` (commits over the base): such a room
is decided as `committed` - green waits for the merge, red is a fix round, then the next rung - and the audit counts no empty for it.
"""
import json
import time

import conftest  # noqa: F401
from rigcore.common import cause, editsig, parked
from test_room_outcome_audit_by_cause import CID, commit, git, setup

NOW = 5_000_000.0


def decide(kind, gate="none", **ledger):
    return cause.decide_end(kind, gate, ledger, NOW)


def test_an_empty_on_the_top_rung_with_work_on_the_branch_and_a_green_gate_waits_for_the_merge():
    got = decide(cause.EMPTY, cause.OK, empties=1, top_rung=True, branch_ahead=3)
    assert got["action"] == cause.NONE and got["park_kind"] == "" and "merge" in got["why"]
    assert decide(cause.EMPTY, cause.OK, empties=2, collapsed=True, branch_ahead=1)["action"] == cause.NONE


def test_with_work_and_a_red_gate_it_is_a_fix_round_then_the_next_rung_never_an_empty_park():
    assert decide(cause.EMPTY, cause.RED, empties=1, top_rung=True, branch_ahead=3)["action"] == cause.FIX_ROUND
    spent = decide(cause.EMPTY, cause.RED, empties=1, top_rung=True, branch_ahead=3, fix_spent=True)
    assert spent["action"] == cause.NEXT_RUNG and spent["park_kind"] == ""
    assert decide(cause.EMPTY, cause.NO_GATE, empties=1, top_rung=True, branch_ahead=2)["action"] == cause.NONE, "not measured yet: the gate comes"


def test_with_nothing_over_the_base_the_empty_rules_stand():
    for ahead in (0, None):
        got = decide(cause.EMPTY, cause.OK, empties=1, top_rung=True, branch_ahead=ahead)
        assert got["action"] == cause.OWNER and got["park_kind"] == cause.PARK_EMPTY
    assert decide(cause.EMPTY, cause.RED, empties=1, top_rung=False)["action"] == cause.RETRY_RUNG


# ------------------------------------------------------------------------------------------ the audit, real git

def _continued_branch(m, tmp_path, row):
    """An earlier room's agent commit on task/x; THIS room started at that head and left nothing."""
    root, _base = setup(m, tmp_path)
    git(root, "checkout", "-q", "task/x")
    head = commit(root, "agent", "src/work.py")
    git(root, "checkout", "-q", "main")
    data = dict({"branch": "task/x", "start_head": head, "left_work_state": "clean", "left_work_at": time.time(), "outcome_note": "done"}, **row)
    (tmp_path / "goals" / (CID + ".goal.json")).write_text(json.dumps(data))
    return root


def _judge(m, tmp_path, row, lane="strong"):
    told = []
    m.tell = lambda text, **kw: told.append(kw.get("kind"))
    m.save = lambda data: None
    _continued_branch(m, tmp_path, row)
    verdict = m.judge_room(CID, "kontrl", "task/x", time.time() - 3600)
    assert verdict["kind"] == "empty", "the room itself made no commit"
    known = {"told": {}}
    m.note_verdict(known, "t", "kontrl", CID, lane, verdict, time.time() - 3600)
    entry = editsig.read_sig_store(m.GOAL_DIR, editsig.SIGS_FILE).get("kontrl/t") or {}
    return known["told"]["t"], parked.read_parks(m.GOAL_DIR), editsig.empties_of(entry), told


GREEN = {"check_cmd": "npx vitest run x", "check_green": True, "check_state": "green", "review_verdict": "ok", "merge_ok": True}


def test_the_audit_parks_no_empty_for_a_top_rung_room_on_a_green_branch_with_work(room_outcome_audit, tmp_path):
    mark, parks, empties, told = _judge(room_outcome_audit, tmp_path, GREEN)
    assert mark["next"] == cause.NONE and parks == {} and told == []
    assert empties == [], "a room on a branch with work is not an empty of the task (the EMPTIES_PER_SIG cap never counts it)"


def test_the_audit_sends_a_red_branch_with_work_to_its_fix_round(room_outcome_audit, tmp_path):
    mark, parks, empties, _told = _judge(room_outcome_audit, tmp_path, dict(GREEN, check_green=False, check_state="red", merge_ok=False))
    assert mark["next"] == cause.FIX_ROUND and parks == {} and empties == []


def test_a_top_rung_room_on_a_branch_with_nothing_over_the_base_is_still_parked_empty(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    m.tell = lambda text, **kw: None
    m.save = lambda data: None
    setup(m, tmp_path, dict(GREEN, left_work_state="clean", left_work_at=time.time()))
    verdict = m.judge_room(CID, "kontrl", "task/x", time.time() - 3600)
    known = {"told": {}}
    m.note_verdict(known, "t", "kontrl", CID, "strong", verdict, time.time() - 3600)
    assert known["told"]["t"]["next"] == cause.OWNER and parked.read_parks(m.GOAL_DIR)["kontrl/t"]["kind"] == cause.PARK_EMPTY
