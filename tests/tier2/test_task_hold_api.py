"""Tier 2: `POST /api/dash/task` `hold` / `release` and `GET /api/dash/task-holds` through the real review-server (2026-10-18).

A person or an agent that takes a task by hand posts `hold` (project, task, who, hours, why); the rig then opens no room on it and says so on
`/api/now` (`holds`), on the task page (`taken`) and in `owner_hold` of the task list (`kind: held`). It works while a room runs on the task
(that is what it is for), needs the panel token like every write, and is recorded in actions.log. The store is `task-holds.json` in the
goal-records folder.
"""
import json
import os
import time
import urllib.error
import urllib.request

from conftest import add_conversation, get_json, list_project

TASK = "demo-1-fix-the-thing"


def _post(base_url, path, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Panel-Token"] = token
    request = urllib.request.Request(base_url + path, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def _world(rs, tmp_path):
    snaps = tmp_path / "run-snapshots"
    snaps.mkdir(exist_ok=True)
    rs.SNAP_DIR = str(snaps)
    list_project("demo")                                           # a project nobody listed is `off`: the dispatcher and the panel both say so
    root = tmp_path / "projects" / "demo" / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    (root / (TASK + ".md")).write_text("---\nseverity: minor\nabout: fix the thing\nacceptance: \"it works\"\n---\n\n# %s\n\n- [ ] one\n" % TASK, encoding="utf-8")
    rs._CACHE.clear()
    return snaps


def _hold(base_url, token, **extra):
    return _post(base_url, "/api/dash/task", dict({"action": "hold", "project": "demo", "task": TASK, "who": "claude", "hours": 2, "why": "doing it by hand"}, **extra), token)


def test_hold_writes_the_store_lists_and_release_removes_it(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    snaps = _world(rs, tmp_path)
    status, body = _hold(base_url, token)
    assert status == 200 and body["ok"] and body["hold"]["who"] == "claude" and body["hold"]["until"] - body["hold"]["since"] == 2 * 3600, body
    assert "claude" in body["sentence"] and "doing it by hand" in body["sentence"] and "UTC" in body["sentence"]
    stored = json.loads((snaps / "task-holds.json").read_text(encoding="utf-8"))["demo/" + TASK]
    assert stored["why"] == "doing it by hand" and stored["project"] == "demo" and stored["task"] == TASK
    status, listed = get_json(base_url, "/api/dash/task-holds")
    assert status == 200 and [(h["project"], h["task"], h["who"]) for h in listed["holds"]] == [("demo", TASK, "claude")] and "claude" in listed["holds"][0]["text"]
    status, body = _post(base_url, "/api/dash/task", {"action": "release", "project": "demo", "task": TASK}, token)
    assert status == 200 and body == {"ok": True, "released": True}
    assert get_json(base_url, "/api/dash/task-holds")[1] == {"holds": []}
    assert _post(base_url, "/api/dash/task", {"action": "release", "project": "demo", "task": TASK}, token)[1]["released"] is False


def test_the_default_length_the_cap_and_another_holder_are_answered(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    status, body = _post(base_url, "/api/dash/task", {"action": "hold", "project": "demo", "task": TASK, "who": "claude"}, token)
    assert status == 200 and body["hold"]["until"] - body["hold"]["since"] == 4 * 3600, "no hours: the setting's default"
    status, body = _hold(base_url, token, who="codex")
    assert status == 409 and not body["ok"] and "held by claude" in body["error"], "release it first"
    status, body = _hold(base_url, token, hours=1000)
    assert status == 200 and abs(body["hold"]["until"] - time.time() - 72 * 3600) < 60, "the same holder again: a new end, at most 72 h from now"
    status, body = _hold(base_url, token, who="")
    assert status == 400 and not body["ok"]
    status, body = _post(base_url, "/api/dash/task", {"action": "hold", "project": "../x", "task": TASK, "who": "claude"}, token)
    assert status == 400


def test_a_hold_needs_the_panel_token_and_is_recorded_in_the_actions_log(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    snaps = _world(rs, tmp_path)
    status, body = _hold(base_url, None)
    assert status == 403 and not body["ok"] and not (snaps / "task-holds.json").exists()
    assert _hold(base_url, token)[0] == 200
    assert _post(base_url, "/api/dash/task", {"action": "release", "project": "demo", "task": TASK}, token)[0] == 200
    lines = [line for line in (tmp_path / "panel-state" / "actions.log").read_text(encoding="utf-8").splitlines() if "demo/" + TASK in line]
    assert any(" task hold " in line and "claude" in line for line in lines) and any(" task release " in line for line in lines), lines


def test_a_hold_is_taken_while_a_room_runs_on_the_task(review_server_live):
    """The other mutating actions answer 409 `working`; taking the task is the brake on that room, so it must not."""
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    now = time.time()
    add_conversation("aaaaaaaa-1111-2222-3333-444444444444", "running", tags={"task": TASK, "project": "demo", "branch": "task/x"},
                     created_at=time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - 600)) + ".000000Z")
    assert _post(base_url, "/api/dash/task", {"action": "note", "project": "demo", "task": TASK, "text": "x"}, token)[0] == 409
    status, body = _hold(base_url, token)
    assert status == 200 and body["ok"], body


def test_now_the_task_page_and_the_task_list_show_the_hold(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    assert _hold(base_url, token)[0] == 200
    _status, now = get_json(base_url, "/api/now", token)
    assert [(h["task"], h["who"]) for h in now["holds"]] == [(TASK, "claude")] and "doing it by hand" in now["holds"][0]["text"]
    rs._CACHE.clear()
    status, page = get_json(base_url, "/api/dash/task-page?project=demo&task=" + TASK)
    assert status == 200 and "claude" in page["taken"] and "doing it by hand" in page["taken"], page
    assert page["hold"] is False, "a hold is not a park: no 'clear' button"
    rs._CACHE.clear()
    _status, tasks = get_json(base_url, "/api/dash/tasks", token)
    row = next(t for t in (tasks.get("demo") or {}).get("open") or [] if t.get("id") == TASK)
    assert row["owner_hold"]["kind"] == "held" and "claude" in row["owner_hold"]["reason"]
    assert get_json(base_url, "/api/dash/task-holds")[1]["holds"][0]["until"] > time.time()


def test_task_dispatch_is_refused_while_the_task_is_held(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    assert rs.task_dispatch_hold("demo", TASK) == ""
    assert _hold(base_url, token)[0] == 200
    assert "claude" in rs.task_dispatch_hold("demo", TASK), "the panel's own start asks the same rule as the dispatcher"
    assert os.path.exists(os.path.join(rs.SNAP_DIR, "task-holds.json"))
