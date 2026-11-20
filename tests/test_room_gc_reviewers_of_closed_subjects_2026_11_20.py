"""2026-11-20: 12 rooms sat paused 9-25 days although their tasks were closed. The stale sweep (`rigcore.superseded.stale_candidates`) now ends the
reviewer of a subject whose task the base branch REJECTED, a reviewer the rig itself stopped ("superseded review: "), and a reviewer of a
finished subject the panel had handed to the owner - and still never a person's stop, a TASK room in the owner's turn, or a room that works."""
import datetime
import os

import rigcore.common.places as places
import rigcore.common.taskdone as taskdone
import rigcore.superseded as sup

NOW = 1_800_000_000.0
H = 24.0
REJECTED_TASK = lambda r: "the task was rejected" if r["tags"].get("task") == "t1" else ""


def _stamp(hours_ago):
    return datetime.datetime.fromtimestamp(NOW - hours_ago * 3600, datetime.timezone.utc).isoformat()


def room(cid, status="paused", idle_h=48, task="t1", **tags):
    return {"id": cid, "execution_status": status, "created_at": _stamp(100), "updated_at": _stamp(idle_h),
            "tags": dict({"task": task, "project": "p"} if task else {"project": "p"}, **tags)}


def got(rooms, goals=None, done=lambda r: "", owner=(), only="rev"):
    """`[(id, rule)]` of the candidates whose id starts with `only` (the subject rooms are candidates in their own right, not what is tested)."""
    return sorted((r["id"], rule) for r, rule, _ in sup.stale_candidates(rooms, goals or {}, NOW, H, done, {}, set(owner)) if r["id"].startswith(only))


def test_a_reviewer_of_a_subject_whose_task_is_rejected_is_a_candidate():
    rooms = [room("sub11111", "finished"), room("rev22222", task="", reviewof="sub11111")]
    goals = {"rev22222": {"review_of": "sub11111"}}
    assert got(rooms, goals, done=REJECTED_TASK) == [("rev22222", "reviewer")]


def test_a_reviewer_the_rig_stopped_as_a_superseded_review_is_a_candidate():
    rooms = [room("mrg11111"), room("rev22222", task="", reviewof="mrg11111")]
    stop = {"at": 1, "why": places.SUPERSEDED_REVIEW_STOP + "superseded on its branch by abc"}
    goals = {"mrg11111": {"merged": True}, "rev22222": {"review_of": "mrg11111", "operator_stopped": stop}}
    assert places.RIG_STOP_WHY[-1] == places.SUPERSEDED_REVIEW_STOP and not places.stopped_by_hand(goals["rev22222"])
    assert got(rooms, goals) == [("rev22222", "reviewer")]


def test_a_reviewer_a_person_stopped_is_not():
    rooms = [room("mrg11111"), room("rev22222", task="", reviewof="mrg11111")]
    goals = {"mrg11111": {"merged": True}, "rev22222": {"review_of": "mrg11111", "operator_stopped": {"at": 1, "why": "panel stop"}}}
    assert got(rooms, goals) == []


def test_a_reviewer_of_a_merged_subject_in_owner_is_a_candidate_but_a_task_room_in_owner_is_not():
    rooms = [room("mrg11111"), room("rev22222", task="", reviewof="mrg11111"), room("tsk33333", task="t3")]
    goals = {"mrg11111": {"merged": True}, "rev22222": {"review_of": "mrg11111"}, "tsk33333": {"merged": True}}
    assert got(rooms, goals, owner=("rev22222", "tsk33333")) == [("rev22222", "reviewer")]
    assert got(rooms, goals, owner=("rev22222", "tsk33333"), only="tsk") == []
    assert got([room("tsk33333", task="t3")], {}, done=lambda r: "rejected", owner=("tsk33333",)) == []


def test_a_reviewer_of_a_live_subject_in_owner_stays():
    rooms = [room("par11111", "finished"), room("rev22222", task="", reviewof="par11111")]
    assert got(rooms, {"rev22222": {"review_of": "par11111"}}, owner=("rev22222",)) == []


def test_a_task_room_of_a_rejected_task_is_task_done():
    assert got([room("tsk11111")], done=REJECTED_TASK, only="tsk") == [("tsk11111", "task_done")]


def test_a_running_or_heir_pending_room_is_kept():
    rooms = [room("run11111", "running"), room("rev22222", "running", task="", reviewof="mrg33333"), room("mrg33333")]
    assert got(rooms, {"mrg33333": {"merged": True}, "rev22222": {"review_of": "mrg33333"}}, done=REJECTED_TASK, only="") == [("mrg33333", "task_done")]


def test_the_done_probe_closes_a_rejected_task():
    assert taskdone.REJECTED in taskdone.CLOSED and taskdone.DONE in taskdone.CLOSED and taskdone.OPEN not in taskdone.CLOSED
    src = open(os.path.join(os.path.dirname(__file__), "..", "devtools-stacks", "host-scripts", "room-superseded-close"), encoding="utf-8").read()
    assert "state in _taskdone.CLOSED" in src
