"""Tier 2 (2026-10-21, the owner): `GET /api/inbox` lists a task of a project the rig opens no room in in `stopped` with the true reason, and not in `rig`
as `queued`: the rig's own repository (`AUTODISPATCH_DENY`, what the dispatcher refuses by - `own_repo`), a project the owner paused (`project_paused`,
until they resume it; `project_held` when the pause has an end) and a task a person took by hand (`taken`). `/api/now`'s queue counts the same tasks the
same way, and a task page says the same of its task. The real review-server, a stub canvas and task files on disk.
"""
import json

from conftest import get_json
from test_task_hold_api import TASK, _hold, _post, _world

OTHER = "demo-2-another-thing"


def _two_tasks(rs, tmp_path):
    snaps = _world(rs, tmp_path)
    root = tmp_path / "projects" / "demo" / "docs" / "TASKS"
    (root / (OTHER + ".md")).write_text("---\nseverity: minor\nabout: another\nacceptance: \"it works\"\n---\n\n# %s\n\n- [ ] one\n" % OTHER, encoding="utf-8")
    rs._CACHE.clear()
    return snaps


def _lines(body, group):
    return {line["task"]: line for line in body[group]}


def test_a_task_of_the_rigs_own_repository_is_stopped_and_not_queued(review_server_live, monkeypatch):
    base_url, _token, rs, tmp_path = review_server_live
    _two_tasks(rs, tmp_path)
    status, body = get_json(base_url, "/api/inbox")
    assert status == 200 and sorted(_lines(body, "rig")) == [TASK, OTHER] and body["stopped"] == [] and body["open"] == {"queued": 2}, "an ordinary project: the rig's"
    monkeypatch.setenv("AUTODISPATCH_DENY", "demo")                 # what the dispatcher refuses by (`holds.never_dispatched`)
    rs._CACHE.clear()
    status, rows = get_json(base_url, "/api/dash/tasks")
    assert {r["id"]: (r["stop"] or {}).get("code") for r in rows["demo"]["open"]} == {OTHER: "own_repo", TASK: "own_repo"}
    status, body = get_json(base_url, "/api/inbox")
    assert body["rig"] == [] and body["cards"] == [] and body["open"] == {"paused": 2}, body
    assert {t: (line["stop"], line["state"], line["next_actor"], line["reason"]["code"]) for t, line in _lines(body, "stopped").items()} == {
        OTHER: ("own_repo", "paused", "nobody", "own_repo"), TASK: ("own_repo", "paused", "nobody", "own_repo")}
    status, now = get_json(base_url, "/api/now")
    assert now["queue"]["open"] == {"paused": 2} and now["inbox"] == 0 and now["queue"]["ready"] == []
    status, page = get_json(base_url, "/api/dash/task-page?project=demo&task=" + TASK)
    assert (page["state"], page["next_actor"], page["reason"]["code"]) == ("paused", "nobody", "own_repo")
    status, projects = get_json(base_url, "/api/projects")
    assert projects["open"] == {"paused": 2} and {t["id"]: t["stop"] for t in projects["projects"][0]["tasks"]} == {OTHER: "own_repo", TASK: "own_repo"}


def test_a_paused_project_and_a_task_taken_by_hand_are_stopped_with_their_own_reason(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _two_tasks(rs, tmp_path)
    assert _hold(base_url, token)[0] == 200                          # one task taken by hand
    rs._CACHE.clear()
    body = get_json(base_url, "/api/inbox")[1]
    assert {t: line["stop"] for t, line in _lines(body, "stopped").items()} == {TASK: "taken"} and sorted(_lines(body, "rig")) == [OTHER]
    assert "doing it by hand" in _lines(body, "stopped")[TASK]["reason"]["vars"]["why"], "the hold's own sentence"
    status, answer = _post(base_url, "/api/dash/project", {"action": "hold", "project": "demo", "who": "owner", "hours": 3, "why": "an outside agent works there"}, token)
    assert status == 200, answer
    rs._CACHE.clear()
    body = get_json(base_url, "/api/inbox")[1]
    assert {t: line["stop"] for t, line in _lines(body, "stopped").items()} == {TASK: "project_held", OTHER: "project_held"}, "the project is stopped: that says it for every task"
    assert _post(base_url, "/api/dash/project", {"action": "release", "project": "demo"}, token)[0] == 200
    status, answer = _post(base_url, "/api/dash/project", {"action": "hold", "project": "demo", "who": "owner", "indefinite": True, "why": "until I resume"}, token)
    assert status == 200, answer
    rs._CACHE.clear()
    body = get_json(base_url, "/api/inbox")[1]
    assert _lines(body, "stopped")[OTHER]["stop"] == "project_paused" and _lines(body, "stopped")[OTHER]["reason"]["code"] == "project_paused"
    assert body["open"] == {"paused": 2} and json.dumps(body["cards"]) == "[]", "nothing for the owner to do about a task they paused"
    assert _post(base_url, "/api/dash/project", {"action": "release", "project": "demo"}, token)[0] == 200
    rs._CACHE.clear()
    assert get_json(base_url, "/api/inbox")[1]["open"] == {"paused": 1, "queued": 1}, "released: the project's task is the rig's again; the taken one is still held"
