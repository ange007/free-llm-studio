"""rig-panel-2026-10-31-an-approved-mergeable-attempt-is-a-merge-card-and-owner-starts-queue, clause 1.

ebb293cb (efi-a11y-...-s1-combobox-trigger-role-move): merge_ok true, review ok three times, merge-tree clean - and the card said `room_stuck`
with scratch / continue / split / open / close and no merge, because the room went idle after one call and `room_dead` turned it `stuck`
before the state rules ever asked whether its branch waits for a merge. A task whose CURRENT attempt (`task["room"]`, the `attemptrank` pick
`taskrows.current_attempts` serves) is merge_ok is a merge card whatever that room or an heir does next - unless a room works right now."""
import conftest  # noqa: F401
import rigcore.panel.inbox as inbox
import rigcore.panel.states as states

NOW = 2_000_000_000.0
CURRENT = {"cid": "ebb293cb", "room_id": "ebb293cb-a2b4-4720-947d-3f3daa4f8a9c", "status": "idle", "merge_ok": True, "reviewed": True,
           "review_verdict": "ok", "updated": "2033-05-18T03:00:00Z"}


def _task(**room):
    return {"id": "efi-s1", "room": dict(CURRENT, **room)}


def _card(task, rooms=(), automerge=()):
    answer = inbox.inbox_answer({"components/vue-edit-form-inputs": {"open": [task]}}, rooms=list(rooms), automerge=automerge, now=NOW,
                                limits={"quiet_min": 2, "stuck_min": 15, "lanes": {}})
    return answer["cards"][0] if answer["cards"] else None, answer


def test_a_merge_ok_attempt_whose_room_went_idle_and_silent_is_a_merge_card():
    room = dict(CURRENT, dead=True)                                      # idle, silent past the stuck limit: read as `stuck` before
    assert states.task_state(_task(), room)["reason"]["code"] == "merge_ok"
    card, _answer = _card(_task())
    assert card["kind"] == "merge" and card["room"] == CURRENT["room_id"]
    assert "merge" in [a["key"] for a in card["actions"]] and "scratch" not in [a["key"] for a in card["actions"]]


def test_a_merge_ok_attempt_in_error_stuck_or_out_of_steps_is_a_merge_card():
    for room in (dict(CURRENT, status="error"), dict(CURRENT, status="stuck"), dict(CURRENT, status="error", fail_code="MaxIterationsReached")):
        assert states.task_state({"id": "t", "room": room}, room)["reason"]["code"] == "merge_ok", room


def test_a_parked_task_whose_current_attempt_is_merge_ok_is_a_merge_card():
    task = dict(_task(status="paused"), owner_hold={"kind": "attempts", "reason": "6 rooms"})
    assert states.task_state(task, task["room"])["reason"]["code"] == "merge_ok"


def test_an_heir_that_stopped_does_not_hide_the_current_attempts_merge():
    heir = {"cid": "4b895b9d", "task": "efi-s1", "project": "components/vue-edit-form-inputs", "status": "stuck",
            "updated": "2033-05-18T04:00:00Z"}
    speaking = states.speaking_rooms_by_task([heir])
    room = states.task_room(_task(status="paused"), "components/vue-edit-form-inputs", speaking, [heir])
    assert room["room_id"] == CURRENT["room_id"], "the current attempt's merge, not the heir's stuck card"
    card, _answer = _card(_task(status="paused"), rooms=[heir])
    assert card["kind"] == "merge" and card["room"] == CURRENT["room_id"]


def test_a_room_that_works_right_now_still_speaks():
    running = {"cid": "5ca1ab1e", "task": "efi-s1", "project": "components/vue-edit-form-inputs", "status": "running",
               "updated": "2033-05-18T04:00:00Z"}
    room = states.task_room(_task(status="paused"), "components/vue-edit-form-inputs", states.speaking_rooms_by_task([running]), [running])
    assert room["room_id"] == "5ca1ab1e"
    assert states.task_state(_task(), dict(CURRENT, status="running"))["state"] == "working"


def test_a_merge_the_owner_must_decide_keeps_its_own_reason():
    task = dict(_task(status="finished"), cause={"gate": "merge_refused_other", "why": "outside the task: package-lock.json"})
    assert states.task_state(task, task["room"])["reason"]["code"] == "merge_refused"
    task = dict(_task(status="finished"), cause={"conflict": ["src/a.ts"], "why": "conflict"})
    assert states.task_state(task, task["room"])["reason"]["code"] == "merge_conflict"


def test_a_carried_stage_zero_and_a_merged_room_are_not_merge_cards():
    assert states.mergeable_attempt(_task(carried_ok=True)) is None
    assert states.mergeable_attempt(_task(merged=True)) is None
    assert states.mergeable_attempt(_task(merge_ok=False)) is None
    assert states.mergeable_attempt(_task())["cid"] == "ebb293cb"


def test_auto_merge_projects_leave_it_to_the_rig():
    answer = states.task_state(_task(), dict(CURRENT, dead=True), automerge=True)
    assert answer["state"] == "mergeable" and answer["next_actor"] == "rig"
