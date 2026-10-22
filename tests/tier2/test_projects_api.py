"""Tier 2: `GET /projects`, `GET /api/projects` and the `/tasks` redirect against the real review-server, a stub canvas and
task files on disk.

Projects is the inbox's own answer grouped by project (rigcore.panel.projects): its counts are the inbox's and the Now
page's, never a second count of the same tasks. `/tasks` is gone as a page and redirects here; `/api/tasks`, which the
bridge's sweeps read, is untouched.
"""
import http.client
import json
import os
import time
import urllib.parse
import urllib.request

from conftest import add_conversation, get_json, list_project

CID = "aaaaaaaa-1111-2222-3333-444444444444"
PANEL = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "devtools-stacks", "review-panel")


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _task(tmp_path, project, task_id, front="", body="- [ ] one\n- [ ] two\n"):
    list_project(project)
    root = tmp_path / "projects" / project / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    (root / (task_id + ".md")).write_text("---\nseverity: minor\n%s---\n\n# %s\n\n%s" % (front, task_id, body), encoding="utf-8")


def _done(tmp_path, project, task_id, how="merged", sha="abc1234567"):
    root = tmp_path / "projects" / project / "docs" / "TASKS" / "done"
    root.mkdir(parents=True, exist_ok=True)
    (root / (task_id + ".md")).write_text("# %s\n\n## Outcome (rig, 2026-10-01)\n\n- how: %s\n- merged commit: `%s` into `master`\n\nзроблено\n" % (
        task_id, how, sha), encoding="utf-8")


def _fixtures(rs, tmp_path):
    _task(tmp_path, "demo", "demo-verdict", body="- [x] one\n- [x] two\n")
    _task(tmp_path, "demo", "demo-split", front="blocked_on: \"wants a split by a person: too big\"\n")
    _task(tmp_path, "demo", "demo-running")
    _task(tmp_path, "demo", "demo-plain")
    _task(tmp_path, "other", "other-queued")
    _done(tmp_path, "demo", "demo-closed")
    _done(tmp_path, "other", "other-hand", how="closed by hand", sha="")
    now = time.time()
    add_conversation(CID, "running", tags={"task": "demo-running", "project": "demo"}, created_at=_iso(now - 3600), updated_at=_iso(now - 30))
    rs.BRIDGE_STATE = str(tmp_path / "no-bridge-state.json")


def _by_project(body):
    return {p["project"]: p for p in body["projects"]}


def test_projects_lists_every_project_with_its_open_tasks_by_state(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path)
    status, body = get_json(base_url, "/api/projects")
    assert status == 200, body
    projects = _by_project(body)
    assert set(projects) == {"demo", "other"}
    demo = projects["demo"]
    assert demo["open"] == {"needs": 2, "working": 1, "queued": 1} and demo["total"] == 4 == len(demo["tasks"])
    assert demo["running"] == ["demo-running"]
    assert {t["id"]: t["state"] for t in demo["tasks"]} == {"demo-verdict": "needs", "demo-split": "needs", "demo-running": "working", "demo-plain": "queued"}
    assert demo["last_merge"]["id"] == "demo-closed" and demo["last_merge"]["sha"] == "abc1234567"
    assert demo["oldest"]["task"] in ("demo-verdict", "demo-split") and demo["oldest"]["minutes"] >= 0
    assert [r["id"] for r in demo["closed"]["rows"]] == ["demo-closed"] and "зроблено" in demo["closed"]["rows"][0]["summary"]
    assert projects["other"]["last_merge"] is None, "closed by hand is not a merge"
    running = next(t for t in demo["tasks"] if t["id"] == "demo-running")
    assert running["room"] == CID, "a task with a room links to the room's page"


def test_the_numbers_are_the_inboxs_and_the_now_pages(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path)
    _status, projects = get_json(base_url, "/api/projects")
    _status, inbox = get_json(base_url, "/api/inbox")
    _status, now = get_json(base_url, "/api/now")
    assert (projects["count"], projects["gaveup"], projects["open"]) == (inbox["count"], inbox["gaveup"], inbox["open"])
    assert now["queue"]["open"] == projects["open"] and now["inbox"] == projects["count"]
    summed = {}
    for p in projects["projects"]:
        for state, n in p["open"].items():
            summed[state] = summed.get(state, 0) + n
    assert summed == projects["open"] and projects["tasks"] == sum(projects["open"].values())


def test_projects_is_a_page_and_tasks_redirects_to_it(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    with urllib.request.urlopen(base_url + "/projects", timeout=10) as answer:
        page = answer.read().decode("utf-8")
        assert answer.status == 200
    assert "<title>проєкти</title>" in page and "/api/projects" in page
    host = urllib.parse.urlparse(base_url).netloc
    for asked, goes_to in (("/tasks", "/projects"), ("/tasks?plain=1", "/projects?plain=1")):
        connection = http.client.HTTPConnection(host, timeout=10)
        connection.request("GET", asked)
        answer = connection.getresponse()
        assert answer.status == 302 and answer.getheader("Location") == goes_to, (asked, answer.status, answer.getheader("Location"))
        connection.close()
    assert not os.path.exists(os.path.join(PANEL, "pages", "tasks.html")), "the page it replaces is deleted"
    script = open(os.path.join(PANEL, "panel.js"), encoding="utf-8").read()
    assert '["/projects", "navProjects"]' in script and '"/tasks"' not in script


def test_the_bridges_task_list_is_still_there_for_the_sweeps_that_read_it(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path)
    status, body = get_json(base_url, "/api/tasks")
    assert status == 200 and isinstance(body, list)
