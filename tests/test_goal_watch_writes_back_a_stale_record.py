"""goal-watch must not write a goal record from a copy read before rigcore saved it (2026-10-03).

goal-watch loaded `row` from the goal file, then in the same pass called helpers (hygiene_auto_fix,
autofix_gate_run, validate_gate_run, pre_review_gate) that saved the record through rigcore.records.save_goal,
and then wrote its own old `row` back with a plain open(path, "w") + json.dump. That erased the fix-round counts
(rooms reached 17 review rounds against a budget of 2) and the validate result - `validate_gate` passes when
`validate_ok` is None, so an erased result opened the merge condition.

Fixed in three pieces, each with its test here:
  s1 - one write path: `records.update_goal` (read fresh + apply + atomic write under a per-record flock),
       used by goal-watch's `put`;
  s2 - one verdict consumer: `reviewer.land_reviewer_verdict`, called by both the bridge and goal-watch;
  s3 - an approval is bound to a head: `review_ok_head`, read by `merge_allowed`.
"""
import os
import re

import conftest

GOAL_WATCH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py")


def _goal_watch_helpers(module):
    """The real goal-watch.py's top part (imports + helper functions, before the per-room pass), with `b` bound
    to the test's already-loaded bridge instead of loading /app/bridge.py."""
    src = open(GOAL_WATCH, encoding="utf-8").read()
    head = src[:src.index("def start_next_queued")]
    head = re.sub(r"loader = .*?loader\.exec_module\(b\)\n", "", head, flags=re.S)
    ns = {"b": module}
    exec(compile(head, GOAL_WATCH, "exec"), ns)
    return ns


def _write_back(ns, cid, row, *keys):
    """What goal-watch does after its helpers ran: save the fields it changed. Uses the new `put`; on the
    pre-fix file (which only has `save_row(path, row)`) it falls back to that, so the same test shows the old bug."""
    if "put" in ns:
        return ns["put"](cid, row, *keys)
    return ns["save_row"](os.path.join(ns["b"].SNAP_DIR, cid + ".goal.json"), row)


# ---------------------------------------------------------------------------------------------- s1

def test_a_validate_result_saved_between_goal_watchs_read_and_write_survives(bridge):
    cid = "stale-validate-1"
    m = bridge.module
    m.save_goal(cid, {"objective": "x", "projects": ["kontrl"], "branch": "task/x", "auto_fix_rounds": 0})
    ns = _goal_watch_helpers(m)
    row = m.recall_goal(cid)                           # goal-watch's read, at the top of its pass
    # ... validate_gate_run / hygiene_auto_fix save the record through rigcore while goal-watch works:
    saved = m.recall_goal(cid)
    saved.update({"validate_ok": False, "validate_line": "2 errors", "auto_fix_rounds": 2})
    m.save_goal(cid, saved)
    # ... then goal-watch records that it started a reviewer, from its stale copy:
    row["review_cid"] = "reviewer-1"
    _write_back(ns, cid, row, "review_cid")
    disk = m.recall_goal(cid)
    assert disk["validate_ok"] is False and disk["validate_line"] == "2 errors"
    assert disk["auto_fix_rounds"] == 2
    assert disk["review_cid"] == "reviewer-1"


def test_put_refreshes_the_callers_copy_with_what_is_on_disk(bridge):
    cid = "stale-validate-2"
    m = bridge.module
    m.save_goal(cid, {"objective": "x", "projects": ["kontrl"], "branch": "task/x"})
    ns = _goal_watch_helpers(m)
    row = m.recall_goal(cid)
    saved = m.recall_goal(cid)
    saved["validate_ok"] = True
    m.save_goal(cid, saved)
    row["run_told"] = "abc"
    ns["put"](cid, row, "run_told")
    assert row["validate_ok"] is True                  # the next read of `row` is not a pre-helper snapshot


def test_put_can_drop_a_field(bridge):
    cid = "stale-validate-3"
    m = bridge.module
    m.save_goal(cid, {"objective": "x", "projects": ["kontrl"], "branch": "task/x", "gone_since": 5.0})
    ns = _goal_watch_helpers(m)
    row = m.recall_goal(cid)
    ns["put"](cid, row, drop=("gone_since",))
    assert "gone_since" not in m.recall_goal(cid)


def test_goal_watch_has_no_unlocked_write_left():
    src = open(GOAL_WATCH, encoding="utf-8").read()
    assert "save_row" not in src
    assert 'open(path, "w"' not in src, "a plain open(path, 'w') + json.dump is the stale write-back"
    assert "json.dump(" not in src


def test_update_goal_reads_fresh_and_holds_the_record_lock_while_it_runs(bridge):
    import fcntl
    import rigcore.records as records
    cid = "update-goal-1"
    m = bridge.module
    m.save_goal(cid, {"objective": "x", "projects": ["kontrl"], "branch": "task/x", "validate_ok": False})
    seen = {}

    def fn(row):
        seen["validate_ok"] = row.get("validate_ok")
        # another process cannot take the same lock now
        other = open(os.path.join(m.SNAP_DIR, cid + ".goal.json.lock"), "a")
        try:
            try:
                fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                seen["lock_free"] = True
            except OSError:
                seen["lock_free"] = False
        finally:
            other.close()
        row["review_cid"] = "r"
        return row
    out = records.update_goal(cid, fn)
    assert seen == {"validate_ok": False, "lock_free": False}
    assert out["review_cid"] == "r" and m.recall_goal(cid)["review_cid"] == "r"
    # released afterwards
    other = open(os.path.join(m.SNAP_DIR, cid + ".goal.json.lock"), "a")
    fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    other.close()


def test_save_goal_inside_update_goal_does_not_deadlock(bridge):
    import rigcore.records as records
    cid = "update-goal-2"
    m = bridge.module
    m.save_goal(cid, {"objective": "x", "projects": ["kontrl"], "branch": "task/x"})

    def fn(row):
        row["a"] = 1
        m.save_goal(cid, dict(m.recall_goal(cid), b=2))      # a helper that saves, same thread
        return row
    records.update_goal(cid, fn)
    got = m.recall_goal(cid)
    assert got["a"] == 1


# ---------------------------------------------------------------------------------------------- s2

def _stub_landing(m):
    m.branch_head = lambda cid, project: "deadbeef"
    m.publish_merge_gate = lambda cid: None
    m.retire_reviewer = lambda rcid: True
    said = []
    m.say_verdict = lambda cid, branch, verdict, text: said.append(verdict)
    return said


def test_one_function_lands_a_verdict_and_a_second_caller_lands_nothing(bridge):
    m = bridge.module
    _stub_landing(m)
    m.save_goal("task-s2", {"objective": "x", "projects": ["kontrl"], "branch": "task/x"})
    m.save_goal("rev-s2", {"review_of": "task-s2", "objective": "review"})
    m.reviewer_verdict = lambda rcid: (m.VERDICT_OK, "looks fine")
    first = m.land_reviewer_verdict("rev-s2")
    assert first == m.VERDICT_OK
    row = m.recall_goal("task-s2")
    assert row["review_rounds"] == 1 and row["review_ok"] is True
    # the reviewer record is flagged taken by the landing; the bridge's loop and goal-watch both stop here
    rrow = m.recall_goal("rev-s2")
    assert rrow["verdict_taken"] is True
    assert m.land_reviewer_verdict("rev-s2") is None
    assert m.recall_goal("task-s2")["review_rounds"] == 1


def test_a_verdict_still_being_written_lands_nothing(bridge):
    m = bridge.module
    _stub_landing(m)
    m.save_goal("task-s2b", {"objective": "x", "projects": ["kontrl"], "branch": "task/x"})
    m.save_goal("rev-s2b", {"review_of": "task-s2b", "objective": "review"})
    m.reviewer_verdict = lambda rcid: (None, "")
    assert m.land_reviewer_verdict("rev-s2b") is None
    assert not m.recall_goal("task-s2b").get("review_rounds")


def test_goal_watch_lands_through_the_shared_function_and_counts_nothing_itself():
    src = open(GOAL_WATCH, encoding="utf-8").read()
    assert "land_reviewer_verdict" in src
    assert 'row["review_rounds"]' not in src and 'row["review_ok"]' not in src
    assert "if False:" not in src


# ---------------------------------------------------------------------------------------------- s3

def test_an_approval_records_the_head_it_judged(bridge):
    m = bridge.module
    _stub_landing(m)
    m.save_goal("task-s3", {"objective": "x", "projects": ["kontrl"], "branch": "task/x"})
    m.land_review_round("task-s3", "review", m.VERDICT_OK, [], "fine")
    row = m.recall_goal("task-s3")
    assert row["review_ok"] is True and row["review_ok_head"] == "deadbeef"


def test_merge_allowed_refuses_an_approved_then_changed_branch(bridge):
    m = bridge.module
    m.branch_head = lambda cid, project: "newhead00"
    m.save_goal("task-s3b", {"objective": "x", "projects": ["kontrl"], "branch": "task/x",
                             "review_ok": True, "review_ok_head": "oldhead00", "test_green": True})
    ok, why = m.merge_allowed("task-s3b")
    assert ok is False
    assert "нове рев'ю" in why and "oldhead0" in why


def test_an_approval_on_the_same_head_is_not_stale(bridge):
    m = bridge.module
    m.branch_head = lambda cid, project: "samehead0"
    row = {"projects": ["kontrl"], "branch": "task/x", "review_ok": True, "review_ok_head": "samehead0"}
    assert m.review_approval_stale("c", row) == ""


def test_an_overrule_and_a_legacy_record_are_not_bound_to_a_head(bridge):
    m = bridge.module
    m.branch_head = lambda cid, project: "newhead00"
    assert m.review_approval_stale("c", {"projects": ["k"], "review_ok": True, "review_overruled": True,
                                         "review_ok_head": "old"}) == ""
    assert m.review_approval_stale("c", {"projects": ["k"], "review_ok": True}) == ""


def test_a_bound_approval_with_an_unreadable_head_is_refused_but_not_thrown_away(bridge):
    m = bridge.module
    m.branch_head = lambda cid, project: None
    m.save_goal("task-s3c", {"projects": ["kontrl"], "branch": "task/x", "review_ok": True,
                             "review_ok_head": "oldhead00", "objective": "x"})
    assert m.review_approval_stale("task-s3c") != ""
    assert m.drop_stale_approval("task-s3c") is False
    assert m.recall_goal("task-s3c")["review_ok"] is True


def test_drop_stale_approval_clears_review_ok_when_the_branch_moved(bridge):
    m = bridge.module
    m.branch_head = lambda cid, project: "newhead00"
    m.save_goal("task-s3d", {"projects": ["kontrl"], "branch": "task/x", "review_ok": True,
                             "review_ok_head": "oldhead00", "objective": "x"})
    assert m.drop_stale_approval("task-s3d") is True
    row = m.recall_goal("task-s3d")
    assert row["review_ok"] is False and "review_ok_head" not in row
