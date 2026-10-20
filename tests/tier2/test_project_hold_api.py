"""Tier 2: `POST /api/dash/project` `hold` / `release` through the real review-server (2026-10-18). Stopping a project is the task hold over every task of
it: the same store (`task-holds.json`, task `*`), the same token and actions.log, a brake that works while a room runs. It shows on `/api/now` and
`/api/dash/task-holds` (task `*`), on `/api/projects` (`held`), and as `owner_hold` kind `held` of every task of the project.
"""
import json
import time

from conftest import add_conversation, get_json
from test_task_hold_api import TASK, _post, _world


PROJ = ("project held by claude", "проєкт зупинено: claude")     # the sentence in either language the rig runs in


def _proj(text):
    return any(words in text for words in PROJ)


def _stop(base_url, token, **extra):
    return _post(base_url, "/api/dash/project", dict({"action": "hold", "project": "demo", "who": "claude", "hours": 2, "why": "freezing it"}, **extra), token)


def test_hold_writes_the_star_entry_lists_it_and_release_removes_it(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    snaps = _world(rs, tmp_path)
    status, body = _stop(base_url, token, pause_rooms=True)
    assert status == 200 and body["ok"] and body["hold"]["task"] == "*" and body["hold"]["pause_rooms"] is True and body["hold"]["until"] - body["hold"]["since"] == 2 * 3600, body
    assert _proj(body["sentence"]) and "freezing it" in body["sentence"]
    assert json.loads((snaps / "task-holds.json").read_text(encoding="utf-8"))["demo/*"]["why"] == "freezing it"
    status, listed = get_json(base_url, "/api/dash/task-holds")
    assert status == 200 and [(h["project"], h["task"], h["who"]) for h in listed["holds"]] == [("demo", "*", "claude")] and _proj(listed["holds"][0]["text"])
    status, body = _post(base_url, "/api/dash/project", {"action": "release", "project": "demo"}, token)
    assert status == 200 and body == {"ok": True, "released": True}
    assert get_json(base_url, "/api/dash/task-holds")[1] == {"holds": []}
    assert _post(base_url, "/api/dash/project", {"action": "release", "project": "demo"}, token)[1]["released"] is False


def test_pause_rooms_defaults_off_and_the_default_length_the_cap_and_a_second_holder_are_answered(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    status, body = _post(base_url, "/api/dash/project", {"action": "hold", "project": "demo", "who": "claude"}, token)
    assert status == 200 and body["hold"]["pause_rooms"] is False and body["hold"]["until"] - body["hold"]["since"] == 4 * 3600
    status, body = _stop(base_url, token, who="codex")
    assert status == 409 and "held by claude" in body["error"]
    status, body = _stop(base_url, token, hours=1000)
    assert status == 200 and abs(body["hold"]["until"] - time.time() - 72 * 3600) < 60
    assert _stop(base_url, token, who="")[0] == 400
    assert _post(base_url, "/api/dash/project", {"action": "hold", "project": "../x", "who": "claude"}, token)[0] == 400
    assert _post(base_url, "/api/dash/project", {"action": "hold", "project": "nowhere", "who": "claude"}, token)[0] == 404, "a typo holds nothing"
    assert _post(base_url, "/api/dash/project", {"action": "nope", "project": "demo"}, token)[0] == 400


def test_a_project_hold_needs_the_panel_token_and_is_recorded_in_the_actions_log(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    snaps = _world(rs, tmp_path)
    status, body = _stop(base_url, None)
    assert status == 403 and not body["ok"] and not (snaps / "task-holds.json").exists()
    assert _stop(base_url, token)[0] == 200
    assert _post(base_url, "/api/dash/project", {"action": "release", "project": "demo"}, token)[0] == 200
    lines = (tmp_path / "panel-state" / "actions.log").read_text(encoding="utf-8").splitlines()
    assert any(" project hold demo " in line and "claude" in line for line in lines) and any(" project release demo " in line for line in lines), lines


def test_a_project_is_stopped_while_a_room_runs_in_it(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    add_conversation("aaaaaaaa-1111-2222-3333-444444444444", "running", tags={"task": TASK, "project": "demo", "branch": "task/x"},
                     created_at=time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 600)) + ".000000Z")
    assert _post(base_url, "/api/dash/task", {"action": "note", "project": "demo", "task": TASK, "text": "x"}, token)[0] == 409
    status, body = _stop(base_url, token)
    assert status == 200 and body["ok"], body


def test_now_the_projects_page_the_task_page_and_the_task_list_show_the_project_hold(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    assert _stop(base_url, token, pause_rooms=True)[0] == 200
    _status, now = get_json(base_url, "/api/now", token)
    assert [(h["project"], h["task"], h["who"]) for h in now["holds"]] == [("demo", "*", "claude")] and "freezing it" in now["holds"][0]["text"]
    rs._CACHE.clear()
    status, projects = get_json(base_url, "/api/projects")
    held = next(p for p in projects["projects"] if p["project"] == "demo")["held"]
    assert status == 200 and held["who"] == "claude" and held["pause_rooms"] is True and _proj(held["text"])
    status, page = get_json(base_url, "/api/dash/task-page?project=demo&task=" + TASK)
    assert status == 200 and _proj(page["taken"]) and page["hold"] is False, page
    rs._CACHE.clear()
    _status, tasks = get_json(base_url, "/api/dash/tasks", token)
    row = next(t for t in (tasks.get("demo") or {}).get("open") or [] if t.get("id") == TASK)
    assert row["owner_hold"]["kind"] == "held" and _proj(row["owner_hold"]["reason"])


def test_task_dispatch_is_refused_while_the_project_is_held(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    assert rs.task_dispatch_hold("demo", TASK) == ""
    assert _stop(base_url, token)[0] == 200
    assert _proj(rs.task_dispatch_hold("demo", TASK)), "the panel's own start asks the same rule as the dispatcher"
