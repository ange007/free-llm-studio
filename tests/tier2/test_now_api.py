"""Tier 2: `GET /api/now` and the routes that moved to make Зараз the first page.

`/` is Зараз; `/review` is the inbox; a room's own link (`/?cid=`, what a Telegram card carries) opens its task page. `/api/now` is assembled by rigcore.panel.now from the stub canvas and fixture files in a
scratch mirror and a scratch rig-autodispatch state directory.
"""
import json
import time
import urllib.request

from conftest import add_conversation, get_json


def _page(base_url, path):
    with urllib.request.urlopen(base_url + path, timeout=10) as answer:
        return answer.status, answer.read().decode("utf-8")


def _iso_z(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def test_the_first_page_is_now_and_the_review_links_still_land_somewhere(review_server_live):
    base_url, _token, _rs, _tmp = review_server_live
    status, now_page = _page(base_url, "/")
    assert status == 200 and "<title>зараз</title>" in now_page and 'id=rooms' in now_page
    assert "/api/now" in now_page
    _status, review_page = _page(base_url, "/review")
    assert "<title>потребує мене</title>" in review_page, "the old list is the inbox now"
    _status, linked = _page(base_url, "/?cid=abcd1234")
    assert "<title>задача</title>" in linked, "a Telegram card's link still opens the room, on its task page"


def test_api_now_assembles_rooms_the_dispatchers_decision_and_the_quota_files(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    now = time.time()
    mirror, state = tmp_path / "mirror", tmp_path / "autodispatch"
    mirror.mkdir()
    state.mkdir()
    rs.MIRROR, rs.AUTODISPATCH_STATE = str(mirror), str(state)
    (state / "last.json").write_text(json.dumps({
        "at": now - 30, "decision": "refused", "code": "lanes_full", "active": 3, "max_active": 2,
        "why": "every lane this may use is taken (3 of 2)",
        "pool": {"open": 3, "projects": 1, "eligible": 1, "held": 2, "audit": 0, "other": 0},
        "eligible": [{"project": "demo", "task": "demo-2"}],
        "held": [{"project": "demo", "why": "2 rooms already working (limit 2)", "category": "held", "count": 2,
                  "tasks": ["demo-3"]}]}))
    (mirror / "quota-state.json").write_text(json.dumps({"baskets": {"openrouter": {"windows": [
        {"kind": "free band", "unit": "requests", "left": 263, "limit": 1000, "reset": now + 3600},
        {"kind": "credit", "unit": "usd", "left": -0.2, "floor_usd": 1.0, "hold": False}]}}}))
    (mirror / "units-gateway.txt").write_text("model-repair.service\n")
    add_conversation("aaaaaaaa-1111-2222-3333-444444444444", "running",
                     tags={"task": "demo-1", "project": "demo"}, created_at=_iso_z(now - 3600),
                     updated_at=_iso_z(now - 10))
    add_conversation("bbbbbbbb-1111-2222-3333-444444444444", "running",
                     tags={"task": "demo-5", "project": "demo"}, created_at=_iso_z(now - 7200),
                     updated_at=_iso_z(now - 20 * 60))

    status, body = get_json(base_url, "/api/now")
    assert status == 200, body
    assert body["why"]["code"] == "lanes_full" and body["why"]["held"] is True
    rooms = {r["cid"]: r for r in body["rooms"]}
    assert rooms["aaaaaaaa"]["state"] == "working" and rooms["aaaaaaaa"]["task"] == "demo-1"
    assert rooms["bbbbbbbb"]["state"] == "gaveup" and rooms["bbbbbbbb"]["reason"]["code"] == "stuck", \
        "twenty minutes without an event is stuck, by the one rule"
    assert [w["key"] for e in body["quotas"] for w in e["windows"]] == ["openrouter:free band", "openrouter:credit"]
    assert body["queue"]["ready"] == [{"project": "demo", "task": "demo-2"}] and body["queue"]["held"][0]["count"] == 2
    assert body["units"]["gateway"] == ["model-repair.service"] and isinstance(body["units"]["devtools"], list)
    assert body["thresholds"]["quiet_min"] == 2 and body["thresholds"]["stuck_min"] == 15
    assert set(body) >= {"at", "errors", "why", "weather", "health", "rooms", "plan", "queue", "quotas",
                         "fallbacks", "units", "inbox"}


def test_api_now_with_nothing_on_disk_is_still_an_answer(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    rs.MIRROR, rs.AUTODISPATCH_STATE = str(tmp_path / "no-mirror"), str(tmp_path / "no-state")
    status, body = get_json(base_url, "/api/now")
    assert status == 200 and body["why"]["code"] == "unknown" and body["quotas"] == [] and body["rooms"] == []
