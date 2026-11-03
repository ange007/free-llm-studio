"""Tier 2: `GET /api/dash/task-parks` through the real review-server (2026-10-18), the read the MCP tool `parks` makes.

The park store (`task-parks.json` in the goal-records folder) lists every park ever written; the endpoint says which of them still hold their task
(`active`, `holds`, `reason`: the same reading the dispatcher and the task list share, `owner_hold_detail`) and writes nothing.
"""
import json
import time

from conftest import get_json

CID = "aaaaaaaa-1111-2222-3333-444444444444"


def _world(rs, tmp_path):
    snaps = tmp_path / "run-snapshots"
    snaps.mkdir(exist_ok=True)
    rs.SNAP_DIR = str(snaps)
    root = tmp_path / "projects" / "demo" / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    for task in ("demo-parked", "demo-other"):
        (root / (task + ".md")).write_text("---\nseverity: minor\nacceptance: \"it works\"\n---\n\n# %s\n\n- [ ] one\n" % task, encoding="utf-8")
    now = time.time()
    (snaps / "task-parks.json").write_text(json.dumps({
        "demo/demo-parked": {"kind": "empty", "why": "rooms left nothing in the tree", "cid": CID[:8], "branch": "task/demo-parked", "at": now - 600, "sig": "v0"},
        "demo/demo-other": {"kind": "same_red", "why": "the same red line twice", "cid": "bbbbbbbb", "branch": "", "at": now - 3600},
    }), encoding="utf-8")
    rs._CACHE.clear()
    return snaps


def test_the_endpoint_lists_the_parks_newest_first_with_what_holds_each(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    snaps = _world(rs, tmp_path)
    before = (snaps / "task-parks.json").read_text(encoding="utf-8")
    status, body = get_json(base_url, "/api/dash/task-parks")
    assert status == 200, body
    assert [p["task"] for p in body["parks"]] == ["demo-parked", "demo-other"]
    parked = body["parks"][0]
    assert (parked["project"], parked["kind"], parked["cid"], parked["branch"]) == ("demo", "empty", CID[:8], "task/demo-parked")
    assert parked["active"] is True and parked["holds"] == "empty" and "left nothing" in parked["reason"]
    assert (snaps / "task-parks.json").read_text(encoding="utf-8") == before, "a read, nothing written"


def test_a_cleared_on_dated_after_the_park_lifts_it(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    path = tmp_path / "projects" / "demo" / "docs" / "TASKS" / "demo-other.md"
    path.write_text(path.read_text(encoding="utf-8").replace("severity: minor", "severity: minor\ncleared_on: 2099-01-01"), encoding="utf-8")
    status, body = get_json(base_url, "/api/dash/task-parks")
    assert status == 200
    assert [p["task"] for p in body["parks"]] == ["demo-parked"], "a lifted park holds nothing: not listed (2026-11-03)"
    rows = {p["task"]: p for p in get_json(base_url, "/api/dash/task-parks?include_closed=1")[1]["parks"]}
    assert rows["demo-other"]["active"] is False and rows["demo-parked"]["active"] is True


def test_an_edit_of_the_brief_lifts_a_park_tied_to_its_version(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    get_json(base_url, "/api/dash/tasks")                      # the task list records the version of each brief it reads
    assert {p["task"]: p["active"] for p in get_json(base_url, "/api/dash/task-parks")[1]["parks"]}["demo-parked"] is True
    path = tmp_path / "projects" / "demo" / "docs" / "TASKS" / "demo-parked.md"
    path.write_text(path.read_text(encoding="utf-8") + "\nAn owner's note.\n", encoding="utf-8")
    rs._CACHE.clear()
    assert "demo-parked" not in {p["task"] for p in get_json(base_url, "/api/dash/task-parks")[1]["parks"]}
    rows = {p["task"]: p for p in get_json(base_url, "/api/dash/task-parks?include_closed=1")[1]["parks"]}
    assert rows["demo-parked"]["active"] is False and rows["demo-parked"]["holds"] == ""


def test_no_store_is_an_empty_list(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    snaps = tmp_path / "run-snapshots"
    snaps.mkdir(exist_ok=True)
    rs.SNAP_DIR = str(snaps)
    assert get_json(base_url, "/api/dash/task-parks") == (200, {"parks": []})
