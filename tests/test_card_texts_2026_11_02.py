"""Three misleading texts on an inbox card (2026-11-02, task vbb-dx-docs-drift-..., room fac0a94c): the gate's reason sat in a fold labelled "the task's
words" and the room's own fold repeated it; the card never said what the task was to do; a refusal of an owner start that was served after the room
had already resumed stayed on the card for hours (the canvas refuses a resume of a running room with 422)."""
import os

import conftest  # noqa: F401
import rigcore.common.ownerstarts as ownerstarts
from rigcore.panel import inbox as ib

from test_panel_inbox import CID_A, NOW, by_task, iso, row, tasks_of

PANEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "devtools-stacks", "review-panel")


def _cards():
    with open(os.path.join(PANEL, "cards.js"), encoding="utf-8") as handle:
        return handle.read()


def _card(room_status="finished", room_updated=None, refusals=None, starts=None, **fields):
    room = {"room_id": CID_A, "status": room_status}
    if room_updated:
        room["updated"] = room_updated
    tasks = tasks_of(row("t", owner_hold={"kind": "empty", "reason": "(told as 1)"}, room=room, **fields))
    return by_task(ib.inbox_answer(tasks, now=NOW, refusals=refusals, starts=starts))["t"]


def test_the_gates_reason_is_not_labelled_as_the_tasks_words_and_is_shown_once():
    js = _cards()
    assert 'v.what ? fold(t("i_taskSays"), v.what) : fold(t("i_reasonWhy"), v.why)' in js, "the gate's why has its own label"
    assert js.count("i_reasonWhy:") == 2 and js.count("i_taskIs:") == 2, "uk and en"
    assert "flat(c.why) !== flat(((c.reason || {}).vars || {}).why)" in js, "the room's fold is dropped when it repeats the reason"


def test_the_card_carries_the_tasks_own_summary_and_the_page_draws_it_with_the_task_link():
    card = _card(about="Update README, project map and examples for the new changelog entry")
    assert card["about"] == "Update README, project map and examples for the new changelog entry"
    assert "about" not in _card()
    assert "aboutHtml(c, href)" in _cards()


def test_a_refusal_older_than_the_rooms_last_run_is_not_shown():
    start = {"state": "refused", "action": "continue", "at": iso(300), "text": "HTTP Error 422", "position": 0}
    key = "room:" + CID_A[:8]
    assert "queued" not in _card("finished", iso(10), starts={key: start}), "the room moved after the refusal"
    assert _card("finished", iso(400), starts={key: start})["queued"]["text"] == "HTTP Error 422", "nothing newer: still the news"
    assert "queued" in _card("finished", None, starts={key: start}), "no stamp: kept"
    waiting = dict(start, state="queued", position=1)
    assert "queued" in _card("finished", iso(10), starts={key: waiting}), "a waiting entry is never hidden"


def test_a_continue_served_to_a_running_room_settles_as_done(tmp_path):
    folder = str(tmp_path)
    full = ({"ok": False, "code": "full", "error": "full"}, 409)
    person = {"ua": "Mozilla/5.0"}
    ownerstarts.door_answer(folder, "/api/dash/room", {"action": "continue", "cid": CID_A}, person, *full, automatic=False)
    entry = ownerstarts.queued(folder)[0]
    served = dict(entry["body"], queued=entry["id"])
    assert ownerstarts.noop_answer(dict(served, queued=""), "running", ("running",)) is None, "a plain press is not a noop"
    assert ownerstarts.noop_answer(served, "finished", ("running",)) is None
    assert ownerstarts.noop_answer(dict(served, action="dispatch"), "running", ("running",)) is None
    body, status = ownerstarts.noop_answer(served, "running", ("running", "waiting_for_confirmation"))
    assert status == 200 and body["ok"] and body["noop"]
    ownerstarts.door_answer(folder, "/api/dash/room", served, person, body, status, automatic=False)
    assert ownerstarts.queued(folder) == [] and ownerstarts.by_target(folder) == {}, "settled as served: nothing refused is kept"
