"""A task on which the rig opened more than three rooms in a day and threw them away empty is a rig problem on
Потребує мене (`rigcore.panel.states` reads `empty_rooms` / `rooms_opened`, the host puts them on the task row from
`rigcore.common.roomburn`). It is the given-up group, so it is counted as `gaveup`, never as a decision.
"""
import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
from rigcore.common import roomburn
from rigcore.panel import inbox as ib
from rigcore.panel import states as st

CID = "aaaaaaaa-1111-2222-3333-444444444444"


def row(task_id, room=None, **fields):
    return dict({"id": task_id, "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None, "age": 0.5},
                room=room or {}, **fields)


def test_a_task_with_more_than_three_empty_rooms_a_day_is_a_rig_problem_whatever_its_room_says():
    assert st.task_state(row("t"), None).get("state") == "queued"
    for room in ({}, {"status": "running"}):
        got = st.task_state(row("t", room, empty_rooms=roomburn.EMPTY_MAX + 1, rooms_opened=5), None)
        assert (got["state"], got["next_actor"], got["reason"]) == (
            "gaveup", "owner", {"code": "empty_rooms", "vars": {"rooms": 4, "opened": 5}}), room
    # 2026-10-31 (ebb293cb): a current attempt whose branch is merge_ok is the owner's merge, whatever else the task's rooms did
    got = st.task_state(row("t", {"status": "finished", "merge_ok": True}, empty_rooms=roomburn.EMPTY_MAX + 1, rooms_opened=5), None)
    assert got["reason"]["code"] == "merge_ok"
    assert st.task_state(row("t", {"status": "running"}, empty_rooms=roomburn.EMPTY_MAX), None)["state"] == "working"


def test_a_question_the_owner_must_answer_still_comes_before_the_rig_problem():
    got = st.task_state(row("t", {"status": "running"}, empty_rooms=9), {"status": "running", "ask_open": True})
    assert got["state"] == "needs" and got["reason"]["code"] == "ask"


def test_the_inbox_shows_it_as_a_card_counted_as_given_up_not_as_a_decision():
    tasks = {"libs/php-foundation": {"open": [
        row("pf-03", {"room_id": CID, "status": "running"}, empty_rooms=5, rooms_opened=6), row("fine", empty_rooms=2)]}}
    out = ib.inbox_answer(tasks)
    cards = {c["task"]: c for c in out["cards"]}
    assert set(cards) == {"pf-03"}
    assert (cards["pf-03"]["kind"], cards["pf-03"]["group"]) == ("gaveup", "gaveup")
    assert cards["pf-03"]["reason"] == {"code": "empty_rooms", "vars": {"rooms": 5, "opened": 6}}
    assert (out["count"], out["gaveup"]) == (0, 1), "the badge counts decisions; a rig problem is the given-up count"
    assert {r["task"] for r in out["rig"]} == {"fine"}
