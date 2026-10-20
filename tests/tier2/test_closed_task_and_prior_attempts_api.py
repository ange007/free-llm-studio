"""Tier 2: `/api/dash/tasks`'s two new fields (rig-panel-2026-09-28-a-closed-task-says-nothing-about-
what-was-done) - `done_recent` (per project, the last closed tasks with how/sha/rooms/summary) and an
open task's own `prior_attempts` one-liner - against the real review-server, fixture-backed, stub
canvas (the same harness `tests/tier2/test_review_server_api.py` already uses for this endpoint's
existing shape).
"""
import json
import os

from conftest import add_conversation, get_json


def _write_done_task(projects_root, project, task_id, outcome_lines):
    done_dir = projects_root / project / "docs" / "TASKS" / "done"
    done_dir.mkdir(parents=True, exist_ok=True)
    (done_dir / (task_id + ".md")).write_text(
        "# %s\n\nsome body\n" % task_id + "\n".join(outcome_lines) + "\n", encoding="utf-8")


def _write_open_task(projects_root, project, task_id):
    tasks_dir = projects_root / project / "docs" / "TASKS"
    tasks_dir.mkdir(parents=True, exist_ok=True)
    (tasks_dir / (task_id + ".md")).write_text(
        "---\nseverity: minor\nacceptance: \"it works\"\n---\n\n# %s\n" % task_id, encoding="utf-8")


def test_dash_tasks_api_returns_done_recent_shape(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    projects_root = tmp_path / "projects"
    _write_done_task(projects_root, "demo-proj", "pie-js-23", [
        "## Outcome (rig, 2026-09-28)", "", "- how: merged",
        "- merged commit: `abc1234567` into `master`", "- rooms: `0b043ca4`",
    ])

    status, body = get_json(base_url, "/api/dash/tasks", token)
    assert status == 200
    entry = body.get("demo-proj") or {}
    assert entry.get("done") == 1
    recent = entry.get("done_recent") or []
    assert len(recent) == 1
    row = recent[0]
    assert row["id"] == "pie-js-23"
    assert row["how"] == "merged"
    assert row["merged_sha"] == "abc1234567"
    assert row["rooms"] == ["0b043ca4"]
    assert row["closed_at"]


def test_dash_tasks_api_done_recent_falls_back_to_the_rooms_own_closing_heading(review_server_live):
    """No rig-written Outcome section at all - pie-js-18's own shape."""
    base_url, token, rs, tmp_path = review_server_live
    projects_root = tmp_path / "projects"
    _write_done_task(projects_root, "demo-proj", "pie-js-18", [
        "## Closed 2026-09-28", "", "- [x] shipped it",
    ])

    status, body = get_json(base_url, "/api/dash/tasks", token)
    assert status == 200
    row = (body.get("demo-proj") or {}).get("done_recent")[0]
    assert row["how"] == "?"
    assert "shipped it" in row["summary"]


def test_dash_tasks_api_reports_prior_attempts_for_a_task_two_rooms_have_worked(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    projects_root = tmp_path / "projects"
    _write_open_task(projects_root, "demo-proj", "pie-js-15")
    tags = {"task": "pie-js-15", "project": "demo-proj"}
    add_conversation("aaaaaaaa-0000-0000-0000-000000000001", execution_status="running", tags=tags,
                     updated_at="2026-09-27T09:00:00Z")
    add_conversation("bbbbbbbb-0000-0000-0000-000000000002", execution_status="error", tags=tags,
                     updated_at="2026-09-27T08:00:00Z")

    status, body = get_json(base_url, "/api/dash/tasks", token)
    assert status == 200
    open_items = (body.get("demo-proj") or {}).get("open") or []
    match = [item for item in open_items if item["id"] == "pie-js-15"]
    assert len(match) == 1
    item = match[0]
    # exactly one of the two rooms is "the" room shown on the row; the other is the prior attempt.
    assert item.get("prior_attempts", {}).get("n") == 1
    assert item["prior_attempts"]["last"]


def test_dash_tasks_api_reports_no_prior_attempts_for_a_task_only_one_room_has_worked(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    projects_root = tmp_path / "projects"
    _write_open_task(projects_root, "demo-proj", "pie-js-16")
    add_conversation("cccccccc-0000-0000-0000-000000000003", execution_status="running",
                     tags={"task": "pie-js-16", "project": "demo-proj"})

    status, body = get_json(base_url, "/api/dash/tasks", token)
    assert status == 200
    open_items = (body.get("demo-proj") or {}).get("open") or []
    item = [i for i in open_items if i["id"] == "pie-js-16"][0]
    assert "prior_attempts" not in item
