"""Tier 2: the panel serves the state snapshot and only serves it (`GET /api/state`), and a decision or a nudge pokes the unit that builds it
(design 2026-10-22, step 3). The real review-server, a scratch folder for the unit."""
import os

import rigcore.state.publish as publish
from conftest import get_json
from test_task_hold_api import _post


def test_there_is_no_answer_until_a_snapshot_is_published_then_the_file_is_served_as_it_is(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    rs.STATE_FOLDER = str(tmp_path / "rig-state")
    status, body = get_json(base_url, "/api/state")
    assert status == 503 and "no snapshot" in body["error"]
    publish.publish_snapshot({"tasks": {"p/t": {"state": "queued"}}, "rooms": {}, "build": 3, "at": 1.0}, rs.STATE_FOLDER)
    status, body = get_json(base_url, "/api/state")
    assert status == 200 and body["build"] == 3 and body["tasks"]["p/t"]["state"] == "queued"
    assert get_json(base_url, "/api/state?min_version=3")[1]["build"] == 3                  # already there: no wait


def test_a_poke_is_a_write_and_asks_the_unit_for_a_build(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    rs.STATE_FOLDER = str(tmp_path / "rig-state")
    assert publish.poke_time(rs.STATE_FOLDER) == 0
    status, body = _post(base_url, "/api/state/poke", {}, None)
    assert status == 403, "a poke without the panel's token is refused like every write"
    status, body = _post(base_url, "/api/state/poke", {}, token)
    assert status == 200 and body == {"ok": True} and publish.poke_time(rs.STATE_FOLDER) > 0 and os.path.isfile(os.path.join(rs.STATE_FOLDER, "poke"))


def test_a_nudge_from_the_bridge_pokes_it_too(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    rs.STATE_FOLDER = str(tmp_path / "rig-state")
    status, _body = _post(base_url, "/api/dash/dispatch-nudge", {"reason": "a room ended"}, token)
    assert status == 200 and publish.poke_time(rs.STATE_FOLDER) > 0
