"""rig-panel-2026-10-26-an-attempts-park-hides-a-mergeable-room.

components/vue-block-builder vbb-ux-delete-confirm-to-undo-toast: room cbb5cab3 green (1065 passed), review-approved and mergeable, yet the
inbox showed the task as given up - `owner_hold_detail` answered the `attempts` cap (6 rooms for this version of the file) before it ever
asked `ready_unmerged`, so the panel's `task_room` never picked the ready room and `task_state` said `owner_park`. The work that waits for the
owner now outranks every park and cap; the hold still holds every new room (`ready_unmerged` is a hold)."""
import conftest  # noqa: F401
from rigcore.common import cause, editsig, parked, taskfile
import rigcore.panel.states as states

NOW = 2_000_000_000.0
TEXT = "---\nid: t\nacceptance: x\n---\n# T\n\nDo it.\n"
READY_ROW = {"_cid": "cbb5cab3-eb09-4292-8ce8-096d3e7a68ab", "task": "t", "project": "p", "branch": "task/p-t--cbb5cab3",
             "merge_ok": True, "test_green": True, "review_ok": True}


def hold(folder, rows=(), parks=None):
    return parked.owner_hold_detail(list(rows), parks or {}, "p", "t", None, folder=str(folder), sig=taskfile.brief_sig(TEXT), now=NOW)


def _capped(folder):
    editsig.observe(str(folder), "p", "t", taskfile.brief_sig(TEXT), now=1)
    for _ in range(cause.ATTEMPTS_PER_SIG):
        editsig.note_room(str(folder), "p", "t")


WORKED = [{"_cid": "room%d-xxxx" % i, "task": "t", "project": "p", "created": "2026-10-26T0%d:00:00Z" % i, "checkpoint_heads": ["h%d" % i]} for i in range(6)]


def test_the_attempts_cap_alone_is_still_a_hold(tmp_path):
    _capped(tmp_path)
    assert hold(tmp_path, rows=WORKED)[0] == cause.PARK_ATTEMPTS, "six rooms that worked (2026-11-03: a dead room is not counted)"
    assert hold(tmp_path)[0] == "", "rooms with no record of having worked fill no cap"


def test_a_ready_room_outranks_the_attempts_cap(tmp_path):
    _capped(tmp_path)
    kind, why = hold(tmp_path, rows=[READY_ROW])
    assert kind == parked.READY and "cbb5cab3" in why


def test_a_ready_room_outranks_a_recorded_park(tmp_path):
    _capped(tmp_path)
    parks = {"p/t": {"kind": "red_gate_same", "why": "same red", "cid": "2e79ccc0", "branch": "task/other", "at": NOW - 60}}
    assert hold(tmp_path, parks=parks)[0] == "red_gate_same"
    assert hold(tmp_path, rows=[READY_ROW], parks=parks)[0] == parked.READY


def test_the_inbox_shows_the_merge_card_not_gave_up(tmp_path):
    _capped(tmp_path)
    kind, why = hold(tmp_path, rows=[READY_ROW])
    task = {"id": "t", "owner_hold": {"kind": kind, "reason": why, "cid": READY_ROW["_cid"]}, "room": {"status": "stopped", "cid": "deadbeef"}}
    rooms = [{"cid": READY_ROW["_cid"], "task": "t", "project": "p", "status": "finished", "merge_ok": True, "test_green": True, "review_ok": True,
              "merge_asked": True}]
    room = states.task_room(task, "p", {}, rooms)
    assert room["cid"] == READY_ROW["_cid"]
    assert states.task_state(task, room)["state"] == "mergeable"
