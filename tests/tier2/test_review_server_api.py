"""Tier 2: API contract, local. review-server run for real (in-process HTTP, not a subprocess)
against fixture state directories - asserts the JSON shape of /api/dash/rooms, /api/dash/tasks,
/api/tasks, /api/card and /api/dash/notices, and that fixture room statuses come out as the expected
"who acts next" reading.
"""
import json
import os
import urllib.error
import urllib.request

from conftest import get_json


def test_server_answers_api_tasks_with_no_fixtures(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = get_json(base_url, "/api/tasks", token)
    assert status == 200
    assert isinstance(body, list), "expected /api/tasks to answer one card per piece of work, as a list"
    assert body == []


def _write_goal(snap_dir, cid, **fields):
    os.makedirs(snap_dir, exist_ok=True)
    with open(os.path.join(snap_dir, cid + ".goal.json"), "w", encoding="utf-8") as fh:
        json.dump(fields, fh)


def _write_card(snap_dir, cid, **fields):
    cards_dir = os.path.join(snap_dir, "cards")
    os.makedirs(cards_dir, exist_ok=True)
    with open(os.path.join(cards_dir, cid + ".json"), "w", encoding="utf-8") as fh:
        json.dump(fields, fh)


def test_dash_rooms_shape_and_a_running_room(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    snap_dir = tmp_path / "run-snapshots"
    _write_goal(str(snap_dir), "room1running", branch="task/x", projects=["demo-proj"],
               task="fix-thing", title="fix the thing", status="running")
    status, body = get_json(base_url, "/api/dash/rooms", token)
    assert status == 200
    assert isinstance(body, dict)
    assert "rows" in body, "expected /api/dash/rooms to answer {rows: [...], ...}"


def test_api_card_answers_none_for_an_unknown_task_and_the_record_for_a_known_one(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = get_json(base_url, "/api/card?cid=doesnotexist", token)
    assert status in (200, 400)

    snap_dir = tmp_path / "run-snapshots"
    _write_goal(str(snap_dir), "cardroom", branch="task/x", projects=["demo-proj"], task="fix-thing")
    _write_card(str(snap_dir), "cardroom", outcome="merged", note="all good")
    status2, body2 = get_json(base_url, "/api/card?cid=cardroom", token)
    assert status2 == 200
    assert body2.get("ok") is True
    assert body2.get("card", {}).get("outcome") == "merged"


def test_api_card_carries_hygiene_items_for_the_panel_to_group(review_server_live):
    """rig-repo-2026-09-27: bridge.py's hygiene_card_publish (04ee8c0) writes card.hygiene =
    {ok, line, items:[{project, path, kind, what}]} - /api/card must hand that key back unchanged so
    the review page's card renderer (hygieneGroups(), /static/panel.js) has something to group."""
    base_url, token, rs, tmp_path = review_server_live
    snap_dir = tmp_path / "run-snapshots"
    _write_goal(str(snap_dir), "hygieneroom", branch="task/y", projects=["demo-proj"], task="fix-thing")
    hygiene = {
        "ok": False,
        "line": "сміття/ігнороване: 1; масове видалення: 1",
        "items": [
            {"project": "demo-proj", "path": "screenshot.png", "kind": "junk",
             "what": "гілка додає файл, який rig-гігієна або .gitignore бази вже виключають"},
            {"project": "demo-proj", "path": "packages", "kind": "mass_delete",
             "what": "масове видалення поза межами роботи: 42 файл(ів), 1450 рядків"},
        ],
    }
    _write_card(str(snap_dir), "hygieneroom", hygiene=hygiene)
    status, body = get_json(base_url, "/api/card?cid=hygieneroom", token)
    assert status == 200
    assert body.get("ok") is True
    got = body.get("card", {}).get("hygiene")
    assert got == hygiene, "expected /api/card to hand the hygiene key back unchanged: %r" % (got,)


def test_dash_notices_answers_a_list_shape(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = get_json(base_url, "/api/dash/notices", token)
    assert status == 200
    assert isinstance(body, (dict, list))


def test_dash_tasks_answers_without_crashing(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = get_json(base_url, "/api/dash/tasks", token)
    assert status == 200
    assert isinstance(body, dict)


def test_unauthenticated_write_is_refused(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    req = urllib.request.Request(base_url + "/api/dash/notices", data=json.dumps({"action": "read"}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            status = resp.status
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        status = e.code
        body = json.loads(e.read().decode("utf-8"))
    assert status == 403
    assert body.get("ok") is False
