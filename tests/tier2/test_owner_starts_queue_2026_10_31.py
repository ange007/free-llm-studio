"""Tier 2: an owner's start on a full rig is queued, never refused (owner report 2026-10-31: "rooms don't react to my actions").

The real review-server: a person's `continue` / `run` (`/api/dash/room`) and `dispatch` / `whole` (`/api/dash/task`) that the lanes refuse
answer HTTP 202 `queued` ("queued: the next free lane is yours") and are recorded in ONE queue (`rigcore.common.ownerstarts`), listed at
`GET /api/dash/owner-starts` in press order; the rig's own timers still hear 409 `full`; the dispatcher serves an entry back through the same
door (`queued: <id>`): still full it stays queued, otherwise it is settled; and the inbox card carries it as `queued`."""
import json
import urllib.error
import urllib.request

import pytest

from conftest import add_conversation, get_json

ROOM = "b76e8411-0000-1111-2222-333333333333"
OTHER = "c0ffee11-0000-1111-2222-333333333333"
BROWSER = "Mozilla/5.0 (owner)"


def _post(base_url, token, path, payload, ua=BROWSER):
    request = urllib.request.Request(base_url + path, data=json.dumps(payload).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "X-Panel-Token": token, "User-Agent": ua,
                                              "Origin": base_url})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


@pytest.fixture
def full_rig(review_server_live, monkeypatch, tmp_path):
    """Two lanes, both taken by rooms of other projects; ROOM and OTHER are stopped rooms that want to continue."""
    base_url, token, rs, _fixtures = review_server_live
    rs.STATE_DIR = str(tmp_path / "panel-state")
    settings = {"rooms.max_running": 2, "rooms.count_reviewers": True}
    real_get = rs.rig_settings.get
    monkeypatch.setattr(rs.rig_settings, "get", lambda key, project=None: settings[key] if key in settings else real_get(key, project))
    for cid, project in (("aaaaaaaa-0000-1111-2222-333333333333", "vicus"), ("bbbbbbbb-0000-1111-2222-333333333333", "kontrl")):
        add_conversation(cid, "running", tags={"project": project, "task": "busy-" + project})
    for cid, task in ((ROOM, "efi-dx-no-served-playground"), (OTHER, "efi-other")):
        add_conversation(cid, "paused", tags={"project": "components/vue-edit-form-inputs", "projects": "components/vue-edit-form-inputs",
                                              "task": task, "branch": "task/" + task})
    import rigcore.panel.roomadmission as roomadmission
    monkeypatch.setattr(roomadmission, "room_run_refusal", lambda cid, info, caller=None: None)    # the room may run: only the lanes are asked here
    monkeypatch.setattr(rs, "rekey_before_resume", lambda cid, info: "")
    rs._CACHE.clear()
    return base_url, token, rs, settings


def test_a_persons_continue_on_a_full_rig_is_queued_and_listed(full_rig):
    base_url, token, rs, _settings = full_rig
    status, body = _post(base_url, token, "/api/dash/room", {"action": "continue", "cid": ROOM})
    assert status == 202, body
    assert body["queued"] is True and body["ok"] is True and body["state"] == "queued" and body["text"] == "queued: the next free lane is yours"
    assert body["position"] == 1
    _status, listed = get_json(base_url, "/api/dash/owner-starts")
    assert [(e["action"], e["cid"]) for e in listed["queued"]] == [("continue", ROOM)]
    assert listed["queued"][0]["caller"]["ua"] == BROWSER, "the person who pressed is kept: the served start is judged as them"


def test_the_rigs_own_timer_still_hears_full(full_rig):
    base_url, token, _rs, _settings = full_rig
    status, body = _post(base_url, token, "/api/dash/room", {"action": "run", "cid": ROOM}, ua="rig-autodispatch/1")
    assert status == 409 and body["code"] == "full" and "lanes are full" in body["error"], body
    _status, listed = get_json(base_url, "/api/dash/owner-starts")
    assert listed["queued"] == []


def test_presses_wait_in_press_order_and_a_second_press_keeps_its_place(full_rig):
    base_url, token, _rs, _settings = full_rig
    assert _post(base_url, token, "/api/dash/room", {"action": "continue", "cid": ROOM})[0] == 202
    status, body = _post(base_url, token, "/api/dash/room", {"action": "run", "cid": OTHER})
    assert status == 202 and body["position"] == 2, body
    status, body = _post(base_url, token, "/api/dash/room", {"action": "run", "cid": ROOM})
    assert status == 202 and body["position"] == 1, "the same room pressed again keeps its place and takes the newer request"
    _status, listed = get_json(base_url, "/api/dash/owner-starts")
    assert [(e["cid"], e["action"]) for e in listed["queued"]] == [(ROOM, "run"), (OTHER, "run")]


def test_a_served_start_stays_queued_while_full_and_is_settled_when_a_lane_frees(full_rig):
    base_url, token, _rs, settings = full_rig
    _post(base_url, token, "/api/dash/room", {"action": "continue", "cid": ROOM})
    _status, listed = get_json(base_url, "/api/dash/owner-starts")
    entry = listed["queued"][0]
    served = dict(entry["body"], queued=entry["id"])
    status, body = _post(base_url, token, entry["path"], served, ua="rig-autodispatch/1")
    assert status == 409 and body["queued"] is True and body["code"] == "full", body
    assert get_json(base_url, "/api/dash/owner-starts")[1]["queued"][0]["id"] == entry["id"], "still first"
    settings["rooms.max_running"] = 4
    status, body = _post(base_url, token, entry["path"], served, ua="rig-autodispatch/1")
    assert status == 200 and body["ok"] is True, body
    assert get_json(base_url, "/api/dash/owner-starts")[1]["queued"] == [], "served: off the queue"


def test_a_dispatch_scratch_and_whole_on_a_full_rig_answer_queued(full_rig, monkeypatch):
    base_url, token, rs, _settings = full_rig
    full = ({"ok": False, "code": "full", "gate": "room", "error": "the rig's lanes are full: 2 of 2 are working (aaaaaaaa, bbbbbbbb)"}, 409)
    whole = []
    monkeypatch.setattr(rs, "task_owner_action", lambda data: whole.append(data["task"]) or (
        {"ok": False, "cleared": True, "code": "full", "error": "the split mark is gone, but the dispatch was refused: full"}, 409))
    status, body = _post(base_url, token, "/api/dash/task", {"action": "whole", "project": "pie-js", "task": "pie-js-2"})
    assert status == 202 and body["queued"] and body["position"] == 1, body
    monkeypatch.setattr(rs, "dispatch_task", lambda task, project, from_scratch=False, **kw: full)
    status, body = _post(base_url, token, "/api/dash/task", {"action": "dispatch", "project": "pie-js", "task": "pie-js-1", "from_scratch": True})
    assert status == 202 and body["position"] == 2, body
    status, body = _post(base_url, token, "/api/dash/task", {"action": "whole", "project": "pie-js", "task": "pie-js-3"})
    assert status == 202 and body["position"] == 3 and whole == ["pie-js-2"], "behind earlier presses it is not tried: it waits as pressed"
    _status, listed = get_json(base_url, "/api/dash/owner-starts")
    assert [(e["task"], e["action"], e["body"].get("from_scratch")) for e in listed["queued"]] == [
        ("pie-js-2", "dispatch", None), ("pie-js-1", "dispatch", True), ("pie-js-3", "whole", None)], \
        "a whole that already cleared its mark waits as a plain dispatch"


def test_a_refusal_that_is_not_full_is_not_queued(full_rig, monkeypatch):
    base_url, token, rs, _settings = full_rig
    monkeypatch.setattr(rs, "dispatch_task", lambda task, project, from_scratch=False, **kw:
                        ({"ok": False, "code": "limit", "gate": "room", "error": "room(s) x already working in pie-js (limit 1)"}, 409))
    status, body = _post(base_url, token, "/api/dash/task", {"action": "dispatch", "project": "pie-js", "task": "pie-js-1"})
    assert status == 409 and body["code"] == "limit" and not body.get("queued"), body
    assert get_json(base_url, "/api/dash/owner-starts")[1]["queued"] == []


def test_the_inbox_carries_the_queued_start_on_the_tasks_card_or_line(full_rig):
    base_url, token, rs, _settings = full_rig
    _post(base_url, token, "/api/dash/room", {"action": "continue", "cid": ROOM})
    import rigcore.common.ownerstarts as ownerstarts
    target = ownerstarts.by_target(rs.STATE_DIR)
    item = target["room:" + ROOM[:8]]
    assert item["state"] == "queued" and item["action"] == "continue" and item["position"] == 1 and item["at"].endswith("Z")
    import rigcore.panel.inbox as inbox
    rows = {"components/vue-edit-form-inputs": {"open": [{"id": "efi-dx-no-served-playground", "room": {"cid": ROOM[:8], "room_id": ROOM,
                                                                                                      "status": "error"}}]}}
    answer = inbox.inbox_answer(rows, rooms=[], starts=target)
    held = (answer["cards"] or answer["rig"])[0]
    assert held["queued"]["state"] == "queued" and held["queued"]["text"] == "queued: the next free lane is yours"
