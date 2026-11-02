"""Tier 2: `GET /api/dash/proposed` (the Proposals page's list) and the move out of it, through the real review-server, scratch projects and a stub canvas.

The list is read-only (no token, no write, no commit) and reads the same files the task editor moves: a task moved to the queue or to rejected through
`POST /api/dash/task-edit` (the owner's commit path) is gone from the list on the very next read, and `/api/now` carries the count the top bar's badge shows.
"""

import test_panel_controls_api as controls
from conftest import get_json

IDEA, DRAFT = controls.IDEA, controls.DRAFT


def _put(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _proposed(base_url):
    status, body = get_json(base_url, "/api/dash/proposed")
    assert status == 200, body
    return body


def _ids(body, project):
    return [row["id"] for entry in body["projects"] if entry["project"] == project for row in entry["tasks"]]


def test_the_list_has_every_project_with_proposals_and_reads_only(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    root = controls._world(rs, tmp_path)
    projects = tmp_path / "projects"
    _put(projects / "other", "docs/TASKS/proposed/other-1-note.md", "---\nid: other-1-note\nsource: measurement\nseverity: major\nacceptance: \"x\"\n"
         "proposed_on: 2026-10-01\n---\n\n# Improvements after other-0-base\n\nThe note.\n")
    _put(projects / "libs" / "lib-a", "docs/TASKS/proposed/lib-1.md", "---\nid: lib-1\nseverity: minor\nacceptance: \"x\"\n---\n\n# A lib task\n")
    _put(projects / "libs" / "lib-a", "docs/TASKS/proposed/README.md", "# not a task\n")
    _put(projects / "quiet", "docs/TASKS/quiet-1.md", "---\nid: quiet-1\nseverity: minor\nacceptance: \"x\"\n---\n\n# Queued only\n")
    before = (controls._commits(root), controls._git(root, "status", "--porcelain"))
    body = _proposed(base_url)
    assert [(entry["project"], entry["count"]) for entry in body["projects"]] == [("demo", 2), ("libs/lib-a", 1), ("other", 1)], body
    assert body["total"] == 4 and body["severities"] == ["critical", "major", "moderate", "minor"] and body["stale_days"] == 30
    assert [entry["held"] for entry in body["projects"]] == [False, False, False], "a checkout on its branch, and a folder with no git, are not held"
    assert _ids(body, "demo") == [IDEA, DRAFT], "most urgent first: a draft with no known severity is last"
    rows = {row["id"]: row for entry in body["projects"] for row in entry["tasks"]}
    assert (rows[IDEA]["title"], rows[IDEA]["severity"], rows[IDEA]["summary"], rows[IDEA]["missing"], rows[IDEA]["project"]) == ("An idea", "moderate", "Maybe.", [], "demo")
    assert (rows[DRAFT]["severity"], rows[DRAFT]["severity_given"], rows[DRAFT]["missing"]) == ("", "bogus", ["acceptance", "severity"])
    assert (rows["other-1-note"]["source"], rows["other-1-note"]["proposed_on"], rows["other-1-note"]["parent"], rows["other-1-note"]["age_from"]) == (
        "measurement", "2026-10-01", "other-0-base", "proposed_on")
    assert rows["lib-1"]["project"] == "libs/lib-a" and "README" not in rows
    assert (controls._commits(root), controls._git(root, "status", "--porcelain")) == before, "a read writes nothing"


def test_a_move_to_the_queue_or_to_rejected_takes_the_task_off_the_list_and_off_the_badge(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = controls._world(rs, tmp_path)
    assert _proposed(base_url)["total"] == 2 and get_json(base_url, "/api/now")[1]["proposed"] == 2, "the badge reads the same count as the list"
    before = controls._commits(root)
    status, moved = controls._post(base_url, "/api/dash/task-edit", {"project": "demo", "task": IDEA, "to": "queue"}, token)
    assert status == 200 and moved["ok"] and moved["state"] == "queue" and moved["moved"] is True, moved
    assert (root / "docs" / "TASKS" / (IDEA + ".md")).is_file() and not (root / "docs" / "TASKS" / "proposed" / (IDEA + ".md")).exists()
    assert controls._commits(root) == before + 1 and controls._git(root, "log", "-1", "--format=%an|%s").strip() == "owner|task: %s moved proposed -> queue by the owner" % IDEA
    assert _ids(_proposed(base_url), "demo") == [DRAFT], "gone on the very next read, not after the cache's time"
    assert get_json(base_url, "/api/now")[1]["proposed"] == 1
    status, refused = controls._post(base_url, "/api/dash/task-edit", {"project": "demo", "task": DRAFT, "to": "queue"}, token)
    assert status == 400 and refused["code"] == "no_acceptance" and _ids(_proposed(base_url), "demo") == [DRAFT], "the queue refuses a draft with nothing to check"
    status, refused = controls._post(base_url, "/api/dash/task-edit", {"project": "demo", "task": DRAFT, "to": "rejected"}, token)
    assert status == 400 and refused["code"] == "need_reason" and (root / "docs" / "TASKS" / "proposed" / (DRAFT + ".md")).is_file(), "a rejection needs its reason"
    status, rejected = controls._post(base_url, "/api/dash/task-edit", {"project": "demo", "task": DRAFT, "to": "rejected", "note": "measured: not needed"}, token)
    assert status == 200 and rejected["state"] == "rejected" and (root / "docs" / "TASKS" / "rejected" / (DRAFT + ".md")).is_file()
    body = _proposed(base_url)
    assert body["total"] == 0 and body["projects"] == [] and get_json(base_url, "/api/now")[1]["proposed"] == 0


def test_a_project_held_on_no_branch_lists_its_drafts_and_refuses_every_move_at_once(review_server_live):
    # 2026-11-02: 205 of 381 drafts were in the rig's own tree, held on no branch by rig-ship: every queue and reject there failed at the commit.
    base_url, token, rs, tmp_path = review_server_live
    root = controls._world(rs, tmp_path)
    controls._git(root, "checkout", "-q", "--detach")
    rs._CACHE.pop("dash_proposed", None)
    body = _proposed(base_url)
    [entry] = [entry for entry in body["projects"] if entry["project"] == "demo"]
    assert entry["held"] is True and [(row["held"], row["ready"]) for row in entry["tasks"]] == [(True, []), (True, [])], entry
    before = (controls._commits(root), controls._git(root, "status", "--porcelain"))
    for move in ({"to": "queue"}, {"to": "queue", "anyway": True}, {"to": "rejected", "note": "obsolete"}):
        status, refused = controls._post(base_url, "/api/dash/task-edit", dict({"project": "demo", "task": IDEA}, **move), token)
        assert status == 409 and refused["code"] == "held" and "demo" in refused["error"], refused
    assert (controls._commits(root), controls._git(root, "status", "--porcelain")) == before and _ids(_proposed(base_url), "demo") == [IDEA, DRAFT]


def test_a_move_needs_the_token_the_list_does_not(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = controls._world(rs, tmp_path)
    assert controls._post(base_url, "/api/dash/task-edit", {"project": "demo", "task": IDEA, "to": "queue"})[0] == 403, "no token, no move"
    assert _ids(_proposed(base_url), "demo") == [IDEA, DRAFT] and controls._commits(root) == 1
