"""The pages name the room the one state model names (docs/TASKS/done/rig-panel-2026-11-10-pages-name-a-superseded-room-where-the-state-model-names-the-live-one.md).

Of 2,522 standing rig-state shadow episodes in a week, 638 were the pages naming another room than the model's holder (an older room of a branch
its heir continued: the task list's fold kept the predecessor, the inbox's `ready_room` kept a merge_ok verdict of an older head) and about 1,000
were a page reading an earlier moment. Now `taskrows.current_attempts` - THE current attempt every card, row and the decide door read - takes the
model's holder while its snapshot is fresh (`common.stateholders`), `states.task_room` takes that room as it is, and the shadow compares each page
with the model at any build of the last WINDOW_S (`shadow.drop_timing`).
"""
import json
import os
import time

import conftest  # noqa: F401
import rigcore.common.stateholders as stateholders
import rigcore.panel.states as states
import rigcore.panel.taskrows as taskrows
import rigcore.state.shadow as shadow

PROJECT, TASK = "components/vue-edit-form-inputs", "efi-a11y-control-attributes-s1-derive-control-attributes-utility-improvements"
OLDER, LIVE = "230994a6-0000-4000-8000-000000000001", "b0f471e4-0000-4000-8000-000000000002"        # one branch: the heir continued it


def write_snapshot(folder, holder, at=None, inputs_ok=True):
    os.makedirs(str(folder), exist_ok=True)
    snap = {"at": time.time() if at is None else at, "inputs_ok": inputs_ok, "rooms": {},
            "tasks": {"%s/%s" % (PROJECT, TASK): {"project": PROJECT, "task": TASK, "holder": holder}}}
    with open(os.path.join(str(folder), "state.json"), "w", encoding="utf-8") as fh:
        json.dump(snap, fh)


def test_a_fresh_snapshot_names_the_holder_a_stale_or_partial_one_names_nothing(tmp_path):
    write_snapshot(tmp_path, LIVE)
    assert stateholders.holders(str(tmp_path)) == {(PROJECT, TASK): LIVE}
    assert stateholders.holders(str(tmp_path), now=time.time() + stateholders.FRESH_S + 5) is None, "a model that stopped building is not asked"
    write_snapshot(tmp_path / "partial", LIVE, inputs_ok=False)
    assert stateholders.holders(str(tmp_path / "partial")) is None, "a build that could not read its inputs names nothing"
    assert stateholders.holders(str(tmp_path / "none")) is None


def test_the_current_attempt_is_the_models_holder_not_the_folds_older_room(tmp_path):
    cards = [{"project": PROJECT, "task": TASK, "cid": OLDER}]
    assert taskrows.current_attempts(cards, model={}) == {(PROJECT, TASK): OLDER}, "no fresh model: the fold's answer, as before"
    write_snapshot(tmp_path, LIVE)
    assert taskrows.current_attempts(cards, model=stateholders.holders(str(tmp_path))) == {(PROJECT, TASK): LIVE}
    write_snapshot(tmp_path, "")
    assert taskrows.current_attempts(cards, model=stateholders.holders(str(tmp_path))) == {(PROJECT, TASK): ""}, "the model names no room: none"


def test_the_inbox_room_is_the_task_lists_room_when_the_model_named_it():
    """The inbox's chooser (`task_room`) used to prefer an older room of the branch whose merge_ok verdict was for an older head (`ready_room`)
    and a failed newer speaker; with the row's room from the model, the card names what the task list names."""
    live_row = {"cid": LIVE[:8], "room_id": LIVE, "status": "finished", "updated": "2026-11-10T16:56:05Z"}
    older_row = {"cid": OLDER[:8], "room_id": OLDER, "status": "error", "updated": "2026-11-10T17:30:00Z", "merge_ok": True}
    task = {"id": TASK, "room": live_row, "room_by": "state", "owner_hold": {"kind": "ready_unmerged", "cid": OLDER}}
    speaking = {(PROJECT, TASK): older_row}
    assert states.task_room(task, PROJECT, speaking, [older_row, live_row])["room_id"] == LIVE
    assert states.task_room(dict(task, room={}), PROJECT, speaking, [older_row, live_row]) == {}, "the model names no room: the card names none"
    picked = states.task_room(dict(task, room_by=""), PROJECT, speaking, [older_row, live_row])
    assert picked["room_id"] == OLDER, "without the model the old chooser stands (this is what the shadow counted)"


def _snap(at, state, holder):
    return {"at": at, "rooms": {}, "tasks": {"%s/%s" % (PROJECT, TASK): {"state": state, "next_actor": "rig", "reason": {"code": state}, "holder": holder,
                                                              "holder_rule": "d"}}}


def test_a_page_that_says_what_the_model_said_a_build_ago_is_timing_not_a_difference():
    recent = []
    for at, state in ((1000.0, "queued"), (1020.0, "queued"), (1040.0, "working")):
        shadow.remember_build(recent, _snap(at, state, LIVE))
    now = _snap(1040.0, "working", LIVE)
    late = {"%s/%s" % (PROJECT, TASK): {"state": "queued", "next_actor": "rig", "code": "queued", "room": LIVE[:8], "dash_room": LIVE[:8]}}
    real, timing = shadow.drop_timing(shadow.diff_answers(now, late), recent)
    assert real == [] and len(timing) == 1
    other = {"%s/%s" % (PROJECT, TASK): {"state": "queued", "next_actor": "rig", "code": "queued", "room": OLDER[:8], "dash_room": OLDER[:8]}}
    real, timing = shadow.drop_timing(shadow.diff_answers(now, other), recent)
    assert len(real) == 1 and timing == [], "a room the model never named in the window is a disagreement"
    assert shadow.drop_timing(shadow.diff_answers(now, {}), recent)[0], "a task no page lists is never timing"
    shadow.remember_build(recent, _snap(1040.0 + shadow.WINDOW_S + 1, "working", LIVE))
    assert [at for at, _a in recent] == [1040.0 + shadow.WINDOW_S + 1], "a build older than the window is forgotten"
