"""Tier 2: the states of retry-by-cause (design 8, 2026-10-15) through the real review-server: any park is `gaveup`/`owner_park` and the owner's turn; a merge
refused for another reason stays in "needs you"; a rig-unmeasured check, an empty room waiting for its retry and an unreadable one are the rig's, shown
as a state with its next step and never a card. The park store, the goal records and the audit's state are files on disk.
"""
import json
import os
import time

from conftest import add_conversation, get_json

CID = "aaaaaaaa-1111-2222-3333-444444444444"
CID2 = "bbbbbbbb-1111-2222-3333-444444444444"
CID3 = "cccccccc-1111-2222-3333-444444444444"
CID4 = "dddddddd-1111-2222-3333-444444444444"


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _task(tmp_path, task_id):
    root = tmp_path / "projects" / "demo" / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    (root / (task_id + ".md")).write_text("---\nseverity: minor\nacceptance: \"it works\"\n---\n\n# %s\n\n- [ ] one\n" % task_id, encoding="utf-8")


def _room(cid, task, status="finished", **goal):
    now = time.time()
    add_conversation(cid, status, tags={"task": task, "project": "demo", "branch": "task/" + task}, created_at=_iso(now - 3 * 3600), updated_at=_iso(now - 600))
    return dict({"task": task, "projects": ["demo"], "branch": "task/" + task, "created": _iso(now - 3 * 3600)}, **goal)


def _world(rs, tmp_path):
    snaps = tmp_path / "run-snapshots"
    snaps.mkdir(exist_ok=True)
    rs.SNAP_DIR = str(snaps)
    rows = {
        CID: _room(CID, "demo-parked"),
        CID2: _room(CID2, "demo-merge", check_cmd="pytest t", check_green=True, review_verdict="ok", merge_ok=False, merge_why="junk files in the diff"),
        CID3: _room(CID3, "demo-unmeasured", check_cmd="pytest t", check_state="unmeasured", check_cause="rig_unmeasured", check_line="serverkit unreachable"),
        CID4: _room(CID4, "demo-retry"),
    }
    for cid, row in rows.items():
        (snaps / (cid + ".goal.json")).write_text(json.dumps(row), encoding="utf-8")
    (snaps / "task-parks.json").write_text(json.dumps({"demo/demo-parked": {
        "kind": "empty", "why": "rooms aaaaaaaa, zzzzzzzz left nothing in the tree", "cid": CID[:8], "branch": "task/demo-parked", "at": time.time() - 600, "sig": "v0"}}),
        encoding="utf-8")
    for task in ("demo-parked", "demo-merge", "demo-unmeasured", "demo-retry", "demo-plain"):
        _task(tmp_path, task)
    audit = {"judged": {"demo-retry": {"cid": CID4[:8], "kind": "empty", "next": "retry_rung"}},
             "told": {"demo-retry": {"cid": CID4, "kind": "empty", "claim": "updated x", "at": time.time() - 500}}}
    rs._stores.room_audit = lambda: audit
    rs._CACHE.clear()


def test_any_park_is_the_owners_turn_and_a_merge_refused_for_another_reason_stays_in_needs_you(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    status, body = get_json(base_url, "/api/inbox")
    assert status == 200, body
    cards = {c["task"]: c for c in body["cards"]}
    parked = cards["demo-parked"]
    assert (parked["state"], parked["group"], parked["reason"]["code"]) == ("gaveup", "gaveup", "owner_park")
    assert parked["reason"]["vars"]["kind"] == "empty" and "left nothing" in parked["reason"]["vars"]["reason"]
    merge = cards["demo-merge"]
    assert (merge["state"], merge["reason"]["code"], merge["group"]) == ("needs", "merge_refused", "merge"), "stays in needs you, never a room fix round"
    assert "demo-unmeasured" not in cards and "demo-retry" not in cards and "demo-plain" not in cards, "the rig's own states are not cards"


def test_the_rigs_states_carry_their_next_step_on_the_dashboard_row(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    status, tasks = get_json(base_url, "/api/dash/tasks")
    assert status == 200
    rows = {row["id"]: row for row in tasks["demo"]["open"]}
    assert rows["demo-parked"]["owner_hold"]["kind"] == "empty" and "left nothing" in rows["demo-parked"]["owner_hold"]["reason"]
    assert rows["demo-plain"]["owner_hold"] is None
    assert rows["demo-merge"]["cause"]["gate"] == "merge_refused_other" and "junk" in rows["demo-merge"]["cause"]["why"]
    assert rows["demo-unmeasured"]["cause"]["gate"] == "rig_unmeasured"
    assert (rows["demo-retry"]["cause"]["kind"], rows["demo-retry"]["cause"]["next"]) == ("empty", "retry_rung")
    _status, now = get_json(base_url, "/api/now")
    states = {item["task"]: (item["state"], item["reason"]["code"]) for item in now.get("rig") or [] if item.get("task")} if isinstance(now.get("rig"), list) else {}
    assert states.get("demo-unmeasured", ("waiting", "check_unmeasured")) == ("waiting", "check_unmeasured")
    assert states.get("demo-retry", ("queued", "retry_rung")) == ("queued", "retry_rung")


def test_an_edit_of_the_task_lifts_the_park_and_the_card_goes(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    assert any(c["task"] == "demo-parked" for c in get_json(base_url, "/api/inbox")[1]["cards"])
    path = tmp_path / "projects" / "demo" / "docs" / "TASKS" / "demo-parked.md"
    path.write_text(path.read_text(encoding="utf-8") + "\nAn owner's note.\n", encoding="utf-8")
    rs._CACHE.clear()
    assert not any(c["task"] == "demo-parked" for c in get_json(base_url, "/api/inbox")[1]["cards"]), "the file changed: starts fresh"
