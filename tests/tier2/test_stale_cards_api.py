"""Tier 2: `GET /api/inbox` and `GET /api/now` against the real review-server and a stub canvas, for the two rooms that held a
project on 2026-10-04 without being a card anywhere:

* `461f2e75`, the newest room of foundation-i18n-15 and errored, while the task was judged by an older PAUSED attempt;
* `70993e8b`, waiting for the owner's yes/no on `rm -rf vendor` for six hours, while its task read as given up on a paused attempt.

Both are cards now, with the actions that unblock them, and the dispatcher's hold sentence is worded in the panel's dictionary.
"""
import time

from conftest import add_conversation, get_json


def _iso(hours_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - hours_ago * 3600)) + ".000000Z"


def _task(tmp_path, project, task_id):
    root = tmp_path / "projects" / project / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    (root / (task_id + ".md")).write_text("---\nseverity: minor\n---\n\n# %s\n\n- [ ] one\n- [ ] two\n" % task_id, encoding="utf-8")


def _rooms():
    # the newest room first, the older paused attempt last: the file's last-write-wins record names the paused one
    add_conversation("eeeeeeee-1111-2222-3333-444444444444", "error", tags={"task": "demo-heir", "project": "demo"},
                     created_at=_iso(8), updated_at=_iso(2))
    add_conversation("bbbbbbbb-1111-2222-3333-444444444444", "paused", tags={"task": "demo-heir", "project": "demo"},
                     created_at=_iso(12), updated_at=_iso(7))
    add_conversation("cccccccc-1111-2222-3333-444444444444", "waiting_for_confirmation",
                     tags={"task": "demo-confirm", "project": "demo"}, created_at=_iso(9), updated_at=_iso(6))
    add_conversation("dddddddd-1111-2222-3333-444444444444", "paused", tags={"task": "demo-confirm", "project": "demo"},
                     created_at=_iso(20), updated_at=_iso(15))


def test_the_errored_heir_and_the_confirmation_wait_are_cards_with_actions(review_server_live):
    base_url, _token, _rs, tmp_path = review_server_live
    _task(tmp_path, "demo", "demo-heir")
    _task(tmp_path, "demo", "demo-confirm")
    _rooms()
    status, body = get_json(base_url, "/api/inbox")
    assert status == 200, body
    cards = {c["task"]: c for c in body["cards"]}
    heir, confirm = cards["demo-heir"], cards["demo-confirm"]
    assert (heir["state"], heir["reason"]["code"], heir["room"][:8]) == ("gaveup", "room_error", "eeeeeeee")
    assert {a["key"] for a in heir["actions"] if a["on"]} >= {"scratch", "continue", "close"}
    assert (confirm["state"], confirm["reason"]["code"], confirm["room"][:8]) == ("needs", "confirm", "cccccccc")
    assert {a["key"] for a in confirm["actions"] if a["on"]} == {"allow", "refuse"}


def test_the_now_page_shows_the_errored_heir_and_the_waiting_room(review_server_live):
    base_url, _token, _rs, tmp_path = review_server_live
    _task(tmp_path, "demo", "demo-heir")
    _task(tmp_path, "demo", "demo-confirm")
    _rooms()
    _status, now = get_json(base_url, "/api/now")
    shown = {r["cid"]: (r["state"], r["reason"]["code"]) for r in now["rooms"]}
    assert shown.get("eeeeeeee") == ("gaveup", "room_error")
    assert shown.get("cccccccc") == ("needs", "confirm")
