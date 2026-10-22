"""Tier 2 (2026-10-22, audit F9): a task of a project nobody listed is `stopped` with the reason `project_off` on the inbox, the projects page, the task
page and /api/now - what the dispatcher already says of it - and not `queued`. A project the owner listed is the rig's, and a pause on a listed
auto-merge project takes it out of the projects that merge by themselves. The real review-server, a stub canvas and task files on disk.
"""
from conftest import get_json
from test_task_hold_api import TASK, _post, _world

STRANGER, STRANGER_TASK = "stranger", "stranger-1-a-task"


def _stranger(tmp_path):
    root = tmp_path / "projects" / STRANGER / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    (root / (STRANGER_TASK + ".md")).write_text("---\nseverity: minor\nabout: a task\nacceptance: \"it works\"\n---\n\n# %s\n\n- [ ] one\n" % STRANGER_TASK,
                                                 encoding="utf-8")


def test_a_task_of_an_unlisted_project_is_stopped_as_project_off_everywhere_the_dispatcher_would_hold_it(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)                                           # `demo` is listed by the world
    _stranger(tmp_path)
    rs._CACHE.clear()
    status, body = get_json(base_url, "/api/inbox")
    assert status == 200
    assert [line["task"] for line in body["rig"]] == [TASK]                                              # the listed project's task is the rig's
    stopped = {line["task"]: (line["stop"], line["state"], line["next_actor"], line["reason"]["code"]) for line in body["stopped"]}
    assert stopped == {STRANGER_TASK: ("project_off", "paused", "nobody", "project_off")}
    status, rows = get_json(base_url, "/api/dash/tasks")
    assert [(r["id"], (r["stop"] or {}).get("code")) for r in rows[STRANGER]["open"]] == [(STRANGER_TASK, "project_off")]
    assert [(r["id"], r["stop"]) for r in rows["demo"]["open"]] == [(TASK, None)]
    status, projects = get_json(base_url, "/api/projects")
    assert {p["project"]: p["open"] for p in projects["projects"]} == {"demo": {"queued": 1}, STRANGER: {"paused": 1}}
    status, now = get_json(base_url, "/api/now")
    assert now["queue"]["open"] == {"queued": 1, "paused": 1}
    status, page = get_json(base_url, "/api/dash/task-page?project=%s&task=%s" % (STRANGER, STRANGER_TASK))
    assert status == 200 and page["state"] == "paused"


def test_listing_the_project_hands_its_task_to_the_rig(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    _stranger(tmp_path)
    import rigcore.common.settings as settings
    assert settings.list_project(STRANGER, "auto-review", "tier2") is True
    rs._CACHE.clear()
    status, body = get_json(base_url, "/api/inbox")
    assert sorted(line["task"] for line in body["rig"]) == sorted([TASK, STRANGER_TASK]) and body["stopped"] == []


def test_a_paused_auto_merge_project_is_not_one_that_merges_by_itself(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    import rigcore.common.settings as settings
    settings.write({"project.level": "auto-merge"}, "tier2", project="demo")
    import rigcore.panel.pageactions as pageactions
    assert pageactions.automerging_now() == {"demo"}
    status, answer = _post(base_url, "/api/dash/project", {"action": "hold", "project": "demo", "who": "owner", "indefinite": True, "why": "until I resume"}, token)
    assert status == 200, answer
    assert pageactions.automerging_now() == set()                                  # the pause stops what merges by itself
    assert _post(base_url, "/api/dash/project", {"action": "release", "project": "demo"}, token)[0] == 200
    assert pageactions.automerging_now() == {"demo"}
