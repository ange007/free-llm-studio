"""A task check recorded red after the merge gate was written outranks the gate's stale `merge_ok`.

Live 2026-11-01, room 7b8a776a (components/pie-js, an auto-merge project): the gate wrote "можна" at 01:56; the fail-to-pass retry then found
the new test passing on the base and recorded the check red, without computing the gate again. The record held merge_ok True and check_state
red; the merge pass skipped the room as red, and the card said "the merge conditions are met and auto-merge is on: the rig merges it itself".
"""
import rigcore.common.parked as parked
import rigcore.panel.states as states


ROOM = {"cid": "7b8a776a", "status": "finished", "merge_ok": True, "merge_why": "Tests: 1461 passed", "review_verdict": "ok",
        "check_cmd": "npm run test:unit -- layout-sheet", "check_green": False, "check_state": "red"}


def test_a_red_check_is_not_waiting_for_a_merge_whatever_merge_ok_says():
    assert parked.waits_for_merge(ROOM) is False
    assert parked.waits_for_merge(dict(ROOM, check_green=True)) is True
    assert parked.waits_for_merge(dict(ROOM, check_cmd="")) is True, "a task with no check: the gate's answer stands"


def test_a_stage_zero_red_on_purpose_keeps_its_gate():
    assert parked.waits_for_merge(dict(ROOM, check_expect=parked.STAGE0_EXPECT)) is True


def test_the_card_does_not_promise_an_auto_merge_for_a_red_check():
    task = {"id": "pie-js-x", "project": "components/pie-js", "cause": {"gate": "red", "why": "the new test passes on the base"}}
    got = states.task_state(task, ROOM, (), automerge=True)
    assert got["reason"]["code"] != "merge_ok", got
