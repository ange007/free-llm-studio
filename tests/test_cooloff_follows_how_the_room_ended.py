"""The same-task cool-off follows why the room ended (rigcore.common.cooloff), not one flat 24 h.

2026-10-12: kontrl-e2e-61 ended `partial` because the BASE had a syntax error; the base was fixed hours later and the task still
waited out 24 h.
"""
import time

import conftest  # noqa: F401
from rigcore.common import cooloff as co

HOLD = dict(full_h=24.0, partial_h=6.0)


def hold(room, ago, **kw):
    return co.cooloff_hold(room, ago, **dict(HOLD, **kw))


def test_a_room_that_blamed_the_base_is_held_while_the_base_is_red_and_free_once_it_is_green():
    room = {"outcome": "partial", "outcome_note": "PHPUnit exited 255, the base fails to load"}
    for kw in (dict(base_broken=True), dict(base_red=True)):
        why = hold(room, 18.7, **kw)
        assert "red base" in why and "re-sent when the base is green" in why
    assert hold(room, 18.7) == ""                                     # the records are gone: the base is green again


def test_a_base_that_does_not_load_holds_any_unfinished_room():
    assert hold({"outcome": "partial"}, 1.0, base_broken=True).startswith("the room ended on a red base")


def test_unrelated_base_failures_do_not_hold_a_room_that_failed_on_its_own():
    assert hold({"outcome": "partial"}, 3.1, base_red=True) == "partial work 3.1 h ago (cool-off 6 h)"


def test_a_review_that_asked_for_changes_or_rejected_has_no_clock():
    for verdict in ("changes", "diagnosis"):
        assert hold({"outcome": "partial", "review_verdict": verdict}, 0.1) == ""


def test_a_done_approved_or_merge_waiting_room_keeps_the_full_window():
    for room in ({"outcome": "done"}, {"outcome": "partial", "review_verdict": "ok"}, {"merge_ok": True}, {"merged": "true"}):
        assert "cool-off 24 h" in hold(room, 2.0), room
        assert hold(room, 25.0) == ""


def test_no_commit_or_barely_started_keeps_the_full_window():
    why = hold({"outcome": "partial"}, 10.0, bad_start=True)
    assert "no commit or barely started" in why and "cool-off 24 h" in why
    assert hold({"outcome": "partial"}, 24.5, bad_start=True) == ""


def test_partial_work_with_commits_waits_the_partial_window_only():
    room = {"outcome": "partial", "branch": "task/x"}
    assert hold(room, 3.1) == "partial work 3.1 h ago (cool-off 6 h)"
    assert hold(room, 6.5) == ""
    assert hold({"outcome": "blocked"}, 1.0).startswith("partial work")


def test_anything_unknown_falls_back_to_the_full_window():
    assert "cool-off 24 h" in hold(None, 8.0)
    assert "cool-off 24 h" in hold({}, 8.0)
    assert "cool-off 24 h" in hold({"status": "finished"}, 8.0)
    assert hold({"status": "finished"}, 30.0) == ""


def test_the_dispatcher_wiring_reads_the_newest_room_and_the_owners_levers(autodispatch, monkeypatch, tmp_path):
    ad = autodispatch
    rooms = [{"cid": "a1", "task": "t", "project": "p", "created": "2026-10-12T10:00:00.000000Z", "outcome": "partial"}]
    monkeypatch.setattr(ad, "run_read", lambda what: rooms if what == "rows" else {})
    monkeypatch.setattr(ad, "room_ended_badly", lambda project, row: (False, ""))
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, task, row: "")
    monkeypatch.setattr(ad, "PROJECTS_ROOT", str(tmp_path))
    monkeypatch.setattr(ad, "GOAL_DIR", str(tmp_path / "goals"))
    assert ad.same_task_cooloff("p", "t", 3.1, {}).startswith("partial work 3.1 h ago")
    assert ad.same_task_cooloff("p", "t", 7.0, {}) == ""
    tasks = tmp_path / "p" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    (tasks / "t.md").write_text("x")                                  # a touched file (MEGA sync, a split commit) is no lever
    assert ad.same_task_cooloff("p", "t", 3.1, {}).startswith("partial work 3.1 h ago")
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, task, row: "2999-01-01")
    assert ad.same_task_cooloff("p", "t", 3.1, {}) == ""


def test_an_empty_heir_does_not_hide_the_verdict_of_the_room_it_inherited_from(autodispatch, monkeypatch, tmp_path):
    ad = autodispatch
    rooms = [{"_cid": "a1", "task": "t", "project": "p", "created": "2026-10-12T01:38:00.000000Z", "outcome": "partial",
              "review_verdict": "changes"},
             {"_cid": "a2", "task": "t", "project": "p", "created": "2026-10-12T15:13:00.000000Z", "inherit_of": "a1"}]
    monkeypatch.setattr(ad, "run_read", lambda what: rooms if what == "rows" else {})
    monkeypatch.setattr(ad, "room_ended_badly", lambda project, row: (False, ""))
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, task, row: "")
    monkeypatch.setattr(ad, "GOAL_DIR", str(tmp_path / "goals"))
    assert ad.same_task_cooloff("p", "t", 19.8, {}) == ""             # the review asked for changes: the ladder decides


# ------------------------------------------------------------------------------ retry-by-cause: the clock gives way to the cause rules

def test_a_red_check_is_a_fix_round_not_a_window_even_when_the_review_is_green():
    """The exemption comes BEFORE the "review ok / merge_ok" branch: green review, red check used to hold 24 h as "waits on review or merge". It is now a
    hold with no clock until that kind's fix budget is spent (the room's own round comes first), then the ladder decides."""
    room = {"outcome": "done", "review_verdict": "ok", "merge_ok": False, "check_cmd": "pytest t", "check_green": False}
    assert hold(room, 2.0) == co.FIX_FIRST and hold(room, 90.0) == "", "bounded: no round came, a new room continues the branch"
    assert hold(dict(room, auto_fix_rounds=2, rounds_split=1), 2.0) == ""
    named = {"outcome": "done", "review_verdict": "ok", "check_cmd": "pytest t", "check_state": "unmeasured", "check_cause": "named_test_missing"}
    assert hold(named, 2.0) == co.FIX_FIRST
    assert hold(dict(named, check_fix_rounds=2, rounds_split=1), 2.0) == ""


def test_a_check_the_rig_could_not_run_holds_without_a_clock():
    room = {"outcome": "done", "review_verdict": "ok", "check_cmd": "pytest t", "check_state": "unmeasured"}
    for ago in (2.0, 90.0):
        why = hold(room, ago)
        assert "could not be run" in why and "cool-off" not in why, "no clock stands in this hold: it ends when the gate changes"


def test_a_room_the_cause_rules_already_decided_for_has_no_clock():
    for room in ({"outcome": "partial"}, {}, None, {"outcome": "done", "review_verdict": "ok"}):
        assert hold(room, 0.5, released=True) == ""


def test_an_owner_edit_after_the_dispatch_lifts_the_cooloff(autodispatch, monkeypatch, tmp_path):
    ad = autodispatch
    rooms = [{"_cid": "a1", "task": "t", "project": "p", "created": "2026-10-12T10:00:00.000000Z", "outcome": "partial"}]
    monkeypatch.setattr(ad, "run_read", lambda what: rooms if what == "rows" else {})
    monkeypatch.setattr(ad, "room_ended_badly", lambda project, row: (False, ""))
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, task, row: "")
    monkeypatch.setattr(ad, "PROJECTS_ROOT", str(tmp_path))
    monkeypatch.setattr(ad, "GOAL_DIR", str(tmp_path / "goals"))
    task = tmp_path / "p" / "docs" / "TASKS" / "t.md"
    task.parent.mkdir(parents=True)
    task.write_text("---\nid: t\nacceptance: x\n---\n# T\n\nDo it.\n", encoding="utf-8")
    assert ad.same_task_cooloff("p", "t", 3.1, {}).startswith("partial work"), "the first look takes the baseline: no edit yet"
    task.write_text("---\nid: t\nacceptance: x\n---\n# T\n\nDo it differently.\n", encoding="utf-8")   # the owner rewrote what the room is asked
    assert ad.same_task_cooloff("p", "t", 3.1, {}) == ""
    assert ad.same_task_cooloff("p", "t", 9.0, {}) == "", "...and an older dispatch than the edit is lifted too"
